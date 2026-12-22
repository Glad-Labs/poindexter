"""
Input Validation Middleware

Automatically validates and sanitizes all incoming requests.
Provides request size limits, content-type validation, and payload inspection.
"""

import json
from collections.abc import Callable

from fastapi import HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import ClientDisconnect
from starlette.responses import JSONResponse, Response

from poindexter.services.logger_config import get_logger

logger = get_logger(__name__)


class InputValidationMiddleware(BaseHTTPMiddleware):
    """
    Middleware for validating all incoming requests.

    Checks:
    - Request body size limits
    - Content-Type validation
    - JSON payload structure
    - Request header validation

    Scope-path policy (CVE-2026-48710 "BadHost"):
    Path-driven gating decisions (skip-validation list, secure-endpoint
    content-type enforcement) read ``request.scope["path"]`` — the raw
    ASGI path the server routed against. ``request.url.path`` is
    reconstructed from the Host header and can be shifted by a crafted
    ``Host: target/skip-prefix``. URL-shape checks (length / null bytes /
    traversal patterns) on ``request.url.path`` / ``request.url.query``
    are kept as-is — they are hardening rules applied to whatever the
    re-parsed URL looks like, not security gates that an attacker would
    benefit from shifting.
    """

    # Maximum request body size (10MB)
    MAX_BODY_SIZE = 10 * 1024 * 1024

    # Allowed content types for non-GET requests
    ALLOWED_CONTENT_TYPES = {
        "application/json",
        "application/x-www-form-urlencoded",
        "multipart/form-data",
    }

    # Routes that skip validation (health checks, etc.)
    SKIP_VALIDATION_PATHS = {
        "/api/health",
        "/dev/tasks",
        "/api/public/tasks",
        "/api/tasks/metrics",
        "/api/tasks/metrics/summary",
        "/docs",
        "/redoc",
        "/openapi.json",
    }

    async def dispatch(self, request: Request, call_next: Callable) -> Response:  # type: ignore[override]
        """Process incoming request with validation"""

        # CVE-2026-48710 ("BadHost"): use the raw ASGI scope path for any
        # path-driven gating decision. ``request.url.path`` is reconstructed
        # from the Host header and can be shifted by a crafted
        # ``Host: target/skip-prefix`` so the reconstructed path looks like
        # one of SKIP_VALIDATION_PATHS while the ASGI router still
        # dispatches a non-skip handler.
        path = request.scope["path"]

        # Skip validation for WebSocket connections (upgrade requests).
        # WebSocket handshakes use the HTTP Upgrade mechanism.
        if request.headers.get("upgrade", "").lower() == "websocket":
            return await call_next(request)

        # Skip validation for certain paths
        if path in self.SKIP_VALIDATION_PATHS:
            return await call_next(request)

        # Only the validation steps sit inside the ``try``. The route runs
        # after it, outside. Until 2026-12-22 ``call_next`` was inside too, so
        # this middleware answered for every exception a route raised: an
        # upstream ``ConnectTimeout`` in ``/api/logs`` came back as
        # ``400 Invalid request: ConnectTimeout`` under the log line "Request
        # validation middleware error", and a route's own ``ValueError`` had
        # its message sent to the caller as the 400's ``detail``. A server
        # fault must reach ``utils/exception_handlers.py`` and be a 500.
        try:
            # Validate request headers
            self._validate_headers(request)

            # Validate request body for non-GET/HEAD requests
            if request.method not in ["GET", "HEAD"]:
                await self._validate_body(request)

            # Validate URL path and query parameters
            self._validate_url(request)

        except HTTPException:
            # Re-raise HTTP exceptions
            raise
        except ClientDisconnect:
            # The caller hung up while the body was being read. Nobody is
            # left to answer and nothing is wrong on this side.
            logger.info(f"Client disconnected before the request body arrived: {path}")
            return Response(status_code=status.HTTP_400_BAD_REQUEST)
        except ValueError as e:
            # Return 400 for validation errors
            logger.warning(f"Request validation error: {e!s}", exc_info=True)
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"detail": str(e)},
            )
        except Exception as e:
            # A validation step itself failed in a way it does not expect.
            # ``path`` is attacker-controlled content: logged, never
            # interpreted.
            logger.error(
                f"Request validation middleware error for {path}: {type(e).__name__}: {e!s}",
                exc_info=True,
            )
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"detail": f"Invalid request: {type(e).__name__}"},
            )

        return await call_next(request)

    def _validate_headers(self, request: Request) -> None:
        """Validate request headers"""

        # Check for required headers in secure endpoints — gate on the raw
        # ASGI scope path (CVE-2026-48710), not the Host-reconstructed URL.
        if request.scope["path"].startswith("/api/") and request.method not in ["GET", "HEAD"]:
            # Validate Content-Type
            content_type = request.headers.get("content-type", "")

            # Skip validation for multipart (handled by FastAPI)
            if not content_type.startswith("multipart/form-data"):
                mime_type = content_type.split(";")[0].strip()

                if mime_type and mime_type not in self.ALLOWED_CONTENT_TYPES:
                    raise ValueError(
                        f"Invalid Content-Type: {mime_type}. "
                        f"Allowed: {', '.join(self.ALLOWED_CONTENT_TYPES)}"
                    )

        # Check for suspicious headers
        suspicious_headers = [
            "x-forwarded-for",
            "x-original-url",
            "x-rewrite-url",
        ]

        for header in suspicious_headers:
            value = request.headers.get(header, "")
            if value and len(value) > 1000:
                raise ValueError(f"Header {header} value is too long")

    async def _validate_body(self, request: Request) -> None:
        """Validate request body based on headers only.

        NOTE: We do NOT read the request body here because doing so consumes
        the stream, making it unavailable for the actual handler.
        Body validation will be handled by FastAPI/Pydantic in the endpoint handlers.
        """

        # Check Content-Length header only (does not consume stream)
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                length = int(content_length)
                if length > self.MAX_BODY_SIZE:
                    raise ValueError(
                        f"Request body exceeds maximum size of {self.MAX_BODY_SIZE} bytes"
                    )
            except ValueError as e:
                if "exceeds maximum" in str(e):
                    raise
                raise ValueError("Invalid Content-Length header") from e

        # Validate Content-Type header (does not consume stream)
        content_type = request.headers.get("content-type", "")
        if "application/json" in content_type:
            # Basic check that content-type is present
            # JSON validation will be done by FastAPI's built-in JSON parser
            pass

        # Validation complete - do NOT read body as it would consume the stream

    def _validate_url(self, request: Request) -> None:
        """Validate URL path and query parameters"""

        # Check path length
        if len(request.url.path) > 2048:
            raise ValueError("Request path is too long")

        # Check for null bytes in path
        if "\x00" in request.url.path:
            raise ValueError("Invalid character in request path")

        # Check query string length
        if request.url.query:
            if len(request.url.query) > 4096:
                raise ValueError("Query string is too long")

            # Check for null bytes in query
            if "\x00" in request.url.query:
                raise ValueError("Invalid character in query string")

        # Check for suspicious path patterns
        suspicious_patterns = [
            "../",  # Path traversal
            "..\\",  # Windows path traversal
            "%00",  # Null byte encoding
            "\\x00",  # Hex null byte
        ]

        full_path = str(request.url)
        for pattern in suspicious_patterns:
            if pattern in full_path:
                raise ValueError(f"Suspicious pattern detected in request: {pattern}")


class PayloadInspectionMiddleware(BaseHTTPMiddleware):
    """
    Middleware for inspecting and logging request payloads for security purposes.
    Can detect suspicious patterns and log them for analysis.
    """

    # Log payloads for these paths for analysis
    MONITORED_PATHS = {
        "/api/tasks",
        "/api/webhooks",
        "/api/content",
    }

    async def dispatch(self, request: Request, call_next: Callable) -> Response:  # type: ignore[override]
        """
        Pass through without payload inspection.

        NOTE: InputValidationMiddleware already validates requests.
        This middleware is kept for future logging needs but currently disabled.
        Also skips WebSocket upgrade requests.
        """
        # Skip WebSocket connections
        if request.headers.get("upgrade", "").lower() == "websocket":
            return await call_next(request)

        # Skip all inspection - InputValidationMiddleware handles validation
        response = await call_next(request)
        return response

    def _check_payload(self, payload: dict, path: str) -> None:
        """Check payload for suspicious patterns"""

        import re

        # Convert to string for pattern matching
        payload_str = json.dumps(payload)

        # Check for SQL injection patterns with word boundaries
        # Only flag if SQL keywords appear with suspicious context
        # (e.g., "SELECT * FROM", not just the word in text)
        sql_injection_patterns = [
            r"(?i)\bUNION\s+SELECT\b",  # UNION SELECT
            r"(?i)\bSELECT\s+\*\s+FROM\b",  # SELECT * FROM
            r"(?i)\bDROP\s+(TABLE|DATABASE)\b",  # DROP TABLE/DATABASE
            r"(?i)\bDELETE\s+FROM\b",  # DELETE FROM
            r"(?i)--\s*['\"]",  # SQL comment with quote
            r"(?i);\s*(DROP|DELETE|TRUNCATE)\b",  # ; DROP/DELETE
            r"(?i)\bOR\s+['\"]?\d+['\"]?\s*=\s*['\"]?\d+['\"]?",  # OR 1=1 type
        ]

        has_sql_injection = False
        for pattern in sql_injection_patterns:
            if re.search(pattern, payload_str):
                has_sql_injection = True
                break

        if has_sql_injection:
            logger.warning(f"Suspicious SQL pattern detected in {path}")

        # Check for XSS patterns (these are less likely to be false positives)
        xss_patterns = [
            r"<\s*script[^>]*>",  # <script tag
            r"javascript\s*:",  # javascript: protocol
            r"on(load|error|click|mouseover|focus)\s*=",  # Event handlers
            r"<\s*iframe[^>]*>",  # <iframe tag
        ]

        for pattern in xss_patterns:
            if re.search(pattern, payload_str, re.IGNORECASE):
                logger.warning(f"Suspicious XSS pattern detected in {path}")
                break
