"""Make the large downloads in an image build resume in the NEXT build.

The deploy pass has a time limit, so a dependency rebuild on a slow link gets
cancelled. A BuildKit cache mount keeps every file that finished, but neither
Poetry nor Playwright keeps part of one: each writes to a temp file and starts
the next attempt at byte 0. One file that needs longer than a pass then never
arrives. On 2026-12-23 the 187 MB torch wheel came in at 0.1-0.16 MB/s (20-30
minutes) against a 15-minute pass, and four passes in a row threw it away.

Here a download goes to ``<name>.part`` in the cache mount, continues from the
bytes already there (HTTP Range), and gets its real name only once its content
checks out: the lock file's hash for a wheel, the zip's own CRCs for a browser.
A partial file is therefore never seen as a complete one.

    python resumable_downloads.py poetry install --no-root ...
    python resumable_downloads.py playwright <mirror dir in a cache mount> chromium

Build-time only: the Dockerfiles bind-mount this file for the step that uses it,
so it is not in the image. It needs what Poetry already installs (``requests``)
and nothing from this repo.
"""

from __future__ import annotations

import fcntl
import functools
import hashlib
import http.server
import os
import re
import subprocess
import sys
import threading
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

_CHUNK = 1 << 16
_TIMEOUT = (15, 60)  # connect, and silence between reads; never a total
PLAYWRIGHT_CDN = "https://cdn.playwright.dev"


def _say(message: str) -> None:
    print(f"[resumable] {message}", flush=True)


def _append_rest(get: Callable[..., Any], url: str, part: Path) -> None:
    """Append what ``part`` still lacks. A cut-off call leaves a longer part."""
    have = part.stat().st_size if part.exists() else 0
    headers = {"Accept-Encoding": "identity"}
    if have:
        headers["Range"] = f"bytes={have}-"
    with get(url, stream=True, headers=headers, timeout=_TIMEOUT) as response:
        if have and response.status_code == 416:
            return  # nothing past what we hold: complete, or wrong and rejected by verify
        response.raise_for_status()
        resuming = have > 0 and response.status_code == 206
        if resuming:
            _say(f"{part.stem}: continuing at {have / 1e6:.1f} MB")
        with part.open("ab" if resuming else "wb") as out:
            for chunk in response.iter_content(_CHUNK):
                out.write(chunk)


def fetch(get: Callable[..., Any], url: str, dest: Path, verify: Callable[[Path], bool]) -> None:
    """Download ``url`` to ``dest``, continuing an earlier attempt's bytes.

    ``get`` is ``requests.get`` or alike, and must return a 416 rather than
    raise it. The lock is for builds running in parallel on one shared cache
    mount: without it two of them would append to the same part.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    with dest.with_name(dest.name + ".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if dest.exists():
            return  # another build finished it while this one waited
        while True:
            have = part.stat().st_size if part.exists() else 0
            try:
                _append_rest(get, url, part)
                break
            except OSError as exc:  # every requests exception is one
                # A dropped connection: go on from here, not in the next build.
                # Only while tries bring bytes, so a refusal still fails at once.
                got = part.stat().st_size if part.exists() else 0
                if got <= have:
                    raise
                _say(f"{dest.name}: cut off at {got / 1e6:.1f} MB ({type(exc).__name__}), reconnecting")
        if not verify(part):
            # Resuming a bad part would fail the same way in every later build.
            part.unlink(missing_ok=True)
            raise RuntimeError(f"{url}: the download failed its content check and was discarded")
        os.replace(part, dest)


def matches_a_hash(path: Path, known: set[str]) -> bool:
    """True when ``path`` has one of ``known`` (``sha256:...``), or none are known."""
    for algorithm in {k.partition(":")[0] for k in known}:
        with path.open("rb") as f:
            if f"{algorithm}:{hashlib.file_digest(f, algorithm).hexdigest()}" in known:
                return True
    return not known


def is_intact_zip(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path) as z:
            return z.testzip() is None
    except zipfile.BadZipFile:
        return False


def run_poetry(argv: list[str]) -> int:
    from poetry.console.application import main
    from poetry.installation.executor import Executor

    def download_archive(self: Any, operation: Any, url: str, dest: Path) -> None:
        known = {f["hash"] for f in operation.package.files if f["file"] == dest.name}
        get = functools.partial(self._authenticator.get, raise_for_status=False)
        fetch(get, url, dest, functools.partial(matches_a_hash, known=known))

    # A private method, so a Poetry bump could rename it. Setting an attribute
    # nobody calls would drop the resume silently; fail the build instead.
    if not callable(getattr(Executor, "_download_archive", None)):
        raise SystemExit("poetry's Executor._download_archive is gone; update resumable_downloads.py")
    Executor._download_archive = download_archive  # type: ignore[method-assign]
    sys.argv = ["poetry", *argv]
    return main()


def run_playwright(mirror: Path, browsers: list[str]) -> int:
    """Fill ``mirror`` from Playwright's CDN, then install the browsers from it.

    ``PLAYWRIGHT_DOWNLOAD_HOST`` is Playwright's own setting for a mirror, so
    unpacking and bookkeeping stay Playwright's.
    """
    import requests

    playwright = [sys.executable, "-m", "playwright", "install"]
    listing = subprocess.run(  # noqa: S603 - fixed argv
        [*playwright, "--dry-run", *browsers], check=True, text=True, stdout=subprocess.PIPE,
        env={**os.environ, "PLAYWRIGHT_DOWNLOAD_HOST": PLAYWRIGHT_CDN},
    ).stdout
    urls = re.findall(r"^\s*Download url:\s*(\S+)", listing, re.M)
    if not urls:
        raise SystemExit(f"no download url in `playwright install --dry-run`:\n{listing}")
    for url in urls:
        fetch(requests.get, url, mirror / urlsplit(url).path.lstrip("/"), is_intact_zip)

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(mirror))
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        host = f"http://127.0.0.1:{server.server_address[1]}"
        return subprocess.run(  # noqa: S603 - fixed argv
            [*playwright, *browsers], check=False,
            env={**os.environ, "PLAYWRIGHT_DOWNLOAD_HOST": host},
        ).returncode


if __name__ == "__main__":
    tool, *rest = sys.argv[1:]
    if tool == "poetry":
        raise SystemExit(run_poetry(rest))
    if tool == "playwright":
        raise SystemExit(run_playwright(Path(rest[0]), rest[1:]))
    raise SystemExit(f"unknown tool {tool!r}")
