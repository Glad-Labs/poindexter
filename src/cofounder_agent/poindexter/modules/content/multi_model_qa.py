"""
Multi-Model QA: the checks behind the ``qa.*`` pipeline atoms.

Different models have different blind spots, so a draft is reviewed by fixed
rules, by a critic that is not the writer's model, and by narrower checks
(citations, topic delivery, images, web fact-check). Each ``_check_*`` /
``critic_review_once`` method returns a ``ReviewerResult``; ``qa.aggregate``
combines them.

``MultiModelQA.review()`` ran them all in one call before the atom cutover
(#355). Nothing calls it any more.
"""

import asyncio
import re
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from poindexter.modules.content.content_validator import ValidationResult, validate_content
from poindexter.services.audit_event_schemas import validate_event_details
from poindexter.services.integrations.operator_notify import notify_operator
from poindexter.services.langfuse_shim import observe  # type: ignore[attr-defined]
from poindexter.services.local_site import read_local_object
from poindexter.services.logger_config import get_logger
from poindexter.services.prompt_manager import get_prompt_manager
from poindexter.services.qa_gates_db import load_qa_gate_chain
from poindexter.utils.exception_format import describe_exception

if TYPE_CHECKING:
    import httpx

# Lifespan-bound shared httpx.AsyncClient — main.py wires this via
# set_http_client() at startup. The vision-QA paths prefer it so the
# image-download + Ollama-vision connections reuse the same pool
# across the 1-3 multi-model_qa calls per task.
http_client: "httpx.AsyncClient | None" = None


def set_http_client(client: "httpx.AsyncClient | None") -> None:
    """Wire the lifespan-bound shared httpx.AsyncClient."""
    global http_client
    http_client = client


logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Rendered-preview tiling (the ``qa.vision`` preview leg).
#
# The judge holds ONE context (pinned_llm_endpoint_num_ctx, 16384 tokens) and a
# viewport-sized tile costs ~1,280 of it (services.vision_image_budget), so the
# number of tiles a call may carry is a hard budget: past it the server rejects
# the request. That is why there is a cap at all; qa_preview_max_tiles is the
# operator's dial below it and _clamp_preview_tiles is the floor under it.
# Defaults match settings_defaults.py (test-enforced).
_PREVIEW_DEFAULT_MAX_TILES = 8
_PREVIEW_DEFAULT_MIN_SCALE = 0.6
# Context kept free of images for the prompt (~500 tokens: the rubric, the title
# and one line per tile) and the JSON verdict (~150-450), with room to spare.
_PREVIEW_CONTEXT_RESERVE_TOKENS = 3072


# ---------------------------------------------------------------------------
# Skip-type taxonomy for ``qa_reviewer_skipped`` audit events (#1181).
#
# The QaRailFullySkipped alert (driven by metrics_exporter's
# ``_QA_RAIL_SKIP_SQL`` skip-ratio gauge) exists to catch a rail that has
# silently stopped running. Two skip categories are *intentional* and must
# NOT count toward that ratio, or the alert fires on rails behaving exactly
# as designed:
#   - MASTER_FLAG_OFF: operator disabled the rail at its master flag
#     (deepeval_enabled=false etc.) — a deliberate off switch.
#   - CONDITIONAL: a structural prerequisite is absent (no research_sources,
#     empty competitor list) so the rail is non-applicable for this pass.
# Genuine breakage (MISCONFIG: import failed, judge unresolvable, SiteConfig
# wrapper raised) DOES count — that is precisely what the alert should catch,
# so it is the conservative default for any unclassified skip.
#
# This replaces the previous substring-match-on-prose filter
# (``reason NOT LIKE '%master rail flag off%'``), which was brittle: a new
# conditional skip reason string ("research_sources empty") slipped past the
# filter and drove a false-positive alert. The skip-ratio SQL filters on
# these structured values instead — see SKIP_TYPES_EXCLUDED_FROM_RATIO and
# the matching literals in services/metrics_exporter.py::_QA_RAIL_SKIP_SQL.
SKIP_TYPE_MASTER_FLAG_OFF = "master_flag_off"
SKIP_TYPE_CONDITIONAL = "conditional_skip"
SKIP_TYPE_MISCONFIG = "misconfig"

# The skip types excluded from the QA-rail skip ratio. MUST stay in sync with
# the IN (...) literals in metrics_exporter._QA_RAIL_SKIP_SQL — the drift guard
# in test_metrics_exporter asserts that SQL contains each value here.
SKIP_TYPES_EXCLUDED_FROM_RATIO = (SKIP_TYPE_MASTER_FLAG_OFF, SKIP_TYPE_CONDITIONAL)


# --- Vision-model image normalization (Glad-Labs/poindexter#563) ------------
# qwen3-vl (via Ollama) decodes JPEG and PNG but NOT WebP. The image-gen-generated
# inline images are stored as WebP on R2 (r2_upload_service converts PNG/JPEG ->
# WebP before upload), so the vision rail downloaded a WebP, the model received
# no decodable image, and _check_image_relevance returned None — which fails the
# post closed once vision_gate is required_to_pass. Convert any non-JPEG/PNG
# image to JPEG in-memory before it reaches the model; JPEG/PNG (both confirmed
# decodable) pass through untouched. This is the QA-path forward conversion that
# mirrors r2_upload_service's upload-path PNG/JPEG->WebP, and it leaves the
# published WebP on R2 untouched.
_VISION_DECODABLE_FORMATS = frozenset({"JPEG", "PNG"})


def _normalize_image_for_vision(img_bytes: bytes) -> bytes:
    """Re-encode an image the Ollama vision model can't read (e.g. WebP) to JPEG.

    Returns the original bytes unchanged when they are already a model-decodable
    format (JPEG/PNG) or when Pillow can't open them (best-effort — the rail
    degrades gracefully rather than raising mid-download).
    """
    try:
        import io

        from PIL import Image  # type: ignore[import]

        with Image.open(io.BytesIO(img_bytes)) as im:
            fmt = im.format
            if fmt in _VISION_DECODABLE_FORMATS:
                return img_bytes
            buf = io.BytesIO()
            im.convert("RGB").save(buf, format="JPEG", quality=90)
            logger.debug(
                "[VISION_QA] converted %s image (%d bytes) -> JPEG for the vision model",
                fmt, len(img_bytes),
            )
            return buf.getvalue()
    except Exception as exc:  # noqa: BLE001
        logger.debug("[VISION_QA] image normalize skipped (%s); using original bytes", exc)
        return img_bytes


# Inline-image URL extraction — shared so _check_image_relevance (which
# assesses the images) and the qa.vision atom (which decides "were there images
# to assess?" for the deliberate-pass vs fail-open split) agree on what counts
# as an inline image. http(s) only: relative/data URIs aren't downloadable by
# the vision rail.
_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\((https?://[^)\s]+)\)")
_HTML_IMAGE_RE = re.compile(r"<img[^>]+src=['\"](https?://[^'\"]+)['\"]")


def extract_inline_image_urls(content: str) -> list[str]:
    """Ordered, de-duplicated inline image URLs (markdown + HTML, http(s) only)."""
    urls: list[str] = []
    for u in _MD_IMAGE_RE.findall(content or "") + _HTML_IMAGE_RE.findall(content or ""):
        if u not in urls:
            urls.append(u)
    return urls


# ---------------------------------------------------------------------------
# Rendered-text penalty for the image-relevance rail
# ---------------------------------------------------------------------------
# The relevance judge scores SUBJECT match and is structurally blind to
# rendered-text garbage: on task 243f3123 (2026-09-23) a hero whose top ~40% was
# a nonsense headline reading "TYMENEITUR" scored 95, and the judge's own
# feedback cited the gibberish as "its title" — i.e. it read fake lettering as
# evidence the image was well-composed. Text in these images is ALWAYS a defect:
# the image negative prompt already carries "text, words, letters, numbers,
# watermark, signature, logo", so anything legible (or legible-shaped) is
# something the generator was told not to draw. Garbled pseudo-text is the
# dominant failure mode of the local diffusion models.
#
# So the rail asks the vision model for a second, independent number per image —
# what share of the frame the text occupies — and subtracts a penalty that
# scales with it. Proportional on purpose: a stray glyph in a corner must not
# tank an otherwise good illustration, while a banner across the top must.
#
# The coverage figure is MEASURED where possible (2026-09-23): an image of a
# kind whose text policy is ``forbidden`` is OCR-scanned by
# ``services/image_text_scan.py`` and the share of the frame its text boxes
# cover replaces the judge's eyeballed estimate. An LLM guessing what fraction
# of a frame is text is strictly worse than measuring the boxes. The judge's
# number remains the fallback when a scan is unavailable, and an image whose
# kind EXPECTS text (a chart, a dashboard screenshot, the composed brand hero)
# takes no text penalty at all — its text is its content.
_TEXT_PENALTY_MAX_DEFAULT = 60
_TEXT_IGNORE_COVERAGE_DEFAULT = 5
_TEXT_FULL_PENALTY_COVERAGE_DEFAULT = 40
# Seeded in settings_defaults.py; this is only the read-failure fallback.
_VISION_PASS_THRESHOLD_DEFAULT = 60

#: Where an image's text-coverage figure came from (surfaced in feedback).
_COVERAGE_MEASURED = "measured"
_COVERAGE_JUDGED = "judged"
_COVERAGE_EXEMPT = "exempt"


def _float_setting(raw: Any, default: float) -> float:
    """Coerce an app_settings value to float, keeping a deliberate ``0``.

    ``float(raw or default)`` is the idiom everywhere else in this file, but it
    collapses ``0`` / ``"0"`` onto the default — which matters for the text
    thresholds, where 0 is a real operator choice. Only ``None`` and a blank
    string fall back.
    """
    if raw is None:
        return float(default)
    text = str(raw).strip()
    if not text:
        return float(default)
    # A malformed value RAISES on purpose: the caller's config-read block
    # catches it, logs loud, and leaves the whole vision check on its safe
    # defaults. Quietly substituting the default here would hide a broken key.
    return float(text)


def normalize_text_coverage(raw: Any) -> float | None:
    """Coerce one ``text_coverage`` entry to a 0-100 percentage, or None.

    ``None`` means "no usable estimate" — a missing entry, a null, prose, or a
    NaN. The caller must treat that as *no signal*, never as a clean frame:
    inventing a 0 from an unreadable answer is how a rail reports coverage it
    never had. Models answer ``40`` and ``"40%"`` about equally often, so the
    percent sign is not a reason to drop the reading; out-of-range values are
    clamped rather than discarded.
    """
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, str):
        raw = raw.strip().rstrip("%").strip()
    try:
        pct = float(raw)
    except (TypeError, ValueError):
        return None
    if pct != pct:  # NaN
        return None
    return max(0.0, min(100.0, pct))


def text_coverage_penalty(
    # Deliberately `Any`: this value comes straight out of an LLM's JSON, so a
    # string, a null or a missing entry are all realistic. The body decides
    # what is usable rather than the type checker pretending it is a float.
    coverage_pct: Any,
    *,
    max_penalty: float = _TEXT_PENALTY_MAX_DEFAULT,
    ignore_pct: float = _TEXT_IGNORE_COVERAGE_DEFAULT,
    full_pct: float = _TEXT_FULL_PENALTY_COVERAGE_DEFAULT,
) -> float:
    """Points to subtract from an image's relevance score for rendered text.

    Linear ramp between two operator-tunable thresholds:

    - ``coverage_pct <= ignore_pct`` → 0. A few pixels of noise in a corner is
      an artifact nobody sees at hero size; penalising it would just add false
      negatives to an advisory rail.
    - ``coverage_pct >= full_pct`` → ``max_penalty``. A headline band or a
      block of fake copy makes the image unusable regardless of how good the
      composition underneath it is.
    - in between → proportional.

    Defensive about the input because it comes from an LLM: a non-numeric or
    negative estimate yields 0 (no penalty invented from a bad reading), and
    anything above 100 is clamped. ``full_pct <= ignore_pct`` (a nonsense
    operator config) degrades to a step function at ``ignore_pct`` rather than
    dividing by zero.
    """
    pct = normalize_text_coverage(coverage_pct)
    if pct is None:
        return 0.0
    ignore = max(0.0, float(ignore_pct))
    full = float(full_pct)
    if pct <= ignore:
        return 0.0
    if full <= ignore:
        return max(0.0, float(max_penalty))
    ramp = min(1.0, (pct - ignore) / (full - ignore))
    return max(0.0, float(max_penalty)) * ramp


def _images_to_score(
    content: str, featured_image_url: str | None, max_images: int
) -> list[str]:
    """Ordered, de-duplicated image URLs for the qa.vision relevance call.

    The featured/hero image is scored under the same
    ``image_relevance`` / ``vision_gate`` reviewer as the inline images.
    It *leads* the list so it always survives the ``max_images`` cap — a
    post with N>=max_images inline images would otherwise push the hero
    past the truncation and leave it unscored, which is the gap this
    closes. A hero that also appears inline is scored once (lead slot).
    Empty/whitespace ``featured_image_url`` → inline-only (backcompat).
    """
    urls: list[str] = []
    featured = (featured_image_url or "").strip()
    if featured:
        urls.append(featured)
    for u in extract_inline_image_urls(content):
        if u not in urls:
            urls.append(u)
    return urls[:max_images]


@dataclass
class ReviewerResult:
    """Result from a single reviewer.

    ``advisory`` (#399): when True, the reviewer's ``approved=False``
    must NOT cause the overall pass/fail decision to flip. The score is
    still factored into the weighted average so trend tracking works,
    but the gate's veto bit is ignored. Set when a ``qa_gates`` row has
    ``required_to_pass=False``.
    """
    reviewer: str  # "ollama_qa", "anthropic_critic", "validator"
    approved: bool
    score: float
    feedback: str
    provider: str  # "ollama", "anthropic", "programmatic"
    advisory: bool = False
    # ``not_applicable`` (poindexter#1051): the rail RAN and had nothing to
    # judge — a post with no external URLs for citation_verifier, a task with
    # no topic for topic_delivery. That is a pass, and it must satisfy
    # ``required_to_pass`` honestly rather than by absence, because the
    # aggregate reads an absent required rail as a veto. It carries NO score
    # into the weighted mean: a vacuous 100 would read as coverage the rail
    # never actually provided. Distinct from the fail-open contract (degraded
    # = no review at all + a finding), which is for rails that COULD NOT run.
    not_applicable: bool = False
    # Rule category -> how many times it fired, warnings and criticals alike.
    # Set by the programmatic validator, whose feedback carries only totals.
    rules_fired: dict[str, int] | None = None


@dataclass
class MultiModelResult:
    """Aggregated result from all reviewers."""
    approved: bool
    final_score: float
    reviews: list[ReviewerResult] = field(default_factory=list)
    validation: ValidationResult | None = None
    cost_log: dict | None = None

    @property
    def summary(self) -> str:
        lines = [f"Score: {self.final_score:.0f}/100 ({'APPROVED' if self.approved else 'REJECTED'})"]
        for r in self.reviews:
            status = "pass" if r.approved else "FAIL"
            lines.append(f"  {r.reviewer} ({r.provider}): {r.score:.0f} [{status}] — {r.feedback[:80]}")
        if self.validation and self.validation.issues:
            lines.append(f"  Validator: {self.validation.critical_count} critical, {self.validation.warning_count} warnings")
        return "\n".join(lines)

    def format_feedback_text(self, max_chars: int = 4000) -> str:
        """Human-readable critique text for the approval UI (GH-86).

        Lands in ``pipeline_versions.qa_feedback`` /
        ``content_tasks.qa_feedback`` so approvers can see *why* the post
        scored Q85 vs Q88 instead of just the number.
        """
        header = (
            f"Final score: {self.final_score:.0f}/100 "
            f"({'APPROVED' if self.approved else 'REJECTED'})"
        )
        lines = [header]
        for r in self.reviews:
            status = "pass" if r.approved else "FAIL"
            fb = (r.feedback or "").strip() or "(no feedback)"
            lines.append(
                f"- {r.reviewer} [{r.provider}] {r.score:.0f}/100 {status}: {fb}"
            )
        if self.validation and self.validation.issues:
            for issue in self.validation.issues[:10]:
                lines.append(
                    f"- validator[{issue.severity}] {issue.category}: {issue.description}"
                )
        text = "\n".join(lines)
        if len(text) > max_chars:
            text = text[: max_chars - 20].rstrip() + "\n...(truncated)"
        return text


def format_qa_feedback_from_reviews(
    qa_reviews: list[dict],
    final_score: float | None = None,
    approved: bool | None = None,
    max_chars: int = 4000,
    per_reviewer_max_chars: int = 200,
) -> str:
    """Format serialized qa_reviews into reviewer-facing text (GH-86).

    Mirrors :meth:`MultiModelResult.format_feedback_text` for callers
    that only hold the serialized dicts (e.g. when finalize reads the
    ``qa_reviews`` list from context without reconstructing the full
    :class:`MultiModelResult`).

    Reviewers are sorted by ascending ``score`` (not ``approved`` —
    advisory reviewers always report ``approved=True`` regardless of
    their own verdict, so score is the only severity signal that works
    across both hard-gate and advisory reviewers) and each reviewer's
    feedback text is capped individually at ``per_reviewer_max_chars``,
    so every reviewer that ran always gets at least a line. A low-scoring
    reviewer can no longer be silently dropped by a handful of verbose
    reviewers ahead of it in the whole-blob ``max_chars`` truncation
    (2026-07-13 incident: ``content_originality`` flagged a near-duplicate
    post but its line was truncated away behind earlier reviewers).
    """
    if not qa_reviews:
        return ""
    dict_reviews = [r for r in qa_reviews if isinstance(r, dict)]

    def _score(r: dict) -> float:
        try:
            return float(r.get("score", 0))
        except (TypeError, ValueError):
            return 0.0

    dict_reviews.sort(key=_score)

    lines: list[str] = []
    if final_score is not None:
        status_str = (
            "APPROVED" if approved
            else "REJECTED" if approved is False
            else ""
        )
        suffix = f" ({status_str})" if status_str else ""
        lines.append(f"Final score: {float(final_score):.0f}/100{suffix}")
    for r in dict_reviews:
        reviewer = r.get("reviewer", "unknown")
        provider = r.get("provider", "?")
        score = _score(r)
        status = "pass" if r.get("approved") else "FAIL"
        fb = (r.get("feedback") or "").strip() or "(no feedback)"
        if len(fb) > per_reviewer_max_chars:
            fb = fb[:per_reviewer_max_chars].rstrip() + "…"
        lines.append(
            f"- {reviewer} [{provider}] {score:.0f}/100 {status}: {fb}"
        )
    text = "\n".join(lines)
    if len(text) > max_chars:
        text = text[: max_chars - 20].rstrip() + "\n...(truncated)"
    return text


# Appended to the critic's content window when the article is longer than
# ``qa_review_content_max_chars``. The marker says in full what it means: the
# article CONTINUES past this point, so the cutoff must never be judged as
# unfinished content. The qa.review prompt itself must NOT mention it. It did
# until 2026-12-24, and the judge vetoed short, complete drafts for "ending
# with" a marker that existed only in its own instructions.
#
# Before the marker existed the critic saw a bare ``content[:8000]`` slice — a complete 13K-char draft presented as prose
# cut mid-word at char 8000, and the judge (correctly, per its own rubric)
# rejected it as unfinished with the score capped at 25. That artifact, not
# content quality, drove most "truncation" vetoes of 2026-07/08
# (Glad-Labs/poindexter#985; the 2026-06-29 approval collapse coincided with
# average draft length crossing the old 8000-char window).
REVIEW_EXCERPT_MARKER = (
    "[REVIEW EXCERPT ENDS — the full article continues beyond this review "
    "window; judge only the text shown and do NOT treat this cutoff as an "
    "unfinished or truncated ending]"
)


def quotes_found_in(quotes: Any, content: str) -> list[str]:
    """The entries of ``quotes`` whose words appear, in order, in ``content``.

    Compares words only, so a quote that lost its ``**`` or changed a curly
    apostrophe still counts. Anything but a list of strings gives ``[]``.
    """
    def words(text: str) -> str:
        return " " + " ".join(re.findall(r"[^\W_]+", text.lower())) + " "

    haystack = words(content)
    return [
        q.strip() for q in (quotes if isinstance(quotes, list) else [])
        if isinstance(q, str) and words(q).strip() and words(q) in haystack
    ]


def build_review_excerpt(content: str, max_chars: int) -> tuple[str, bool]:
    """Bound ``content`` to the critic's review window without lying to it.

    Returns ``(text, was_excerpted)``. Short content passes through
    untouched. Longer content is cut at the last paragraph boundary inside
    the window (falling back to a hard cut when no boundary lands in the
    back 40%) and the :data:`REVIEW_EXCERPT_MARKER` is appended so the
    judge knows the article continues — a mid-word slice with no marker
    reads as truncated prose and triggers the rubric's unfinished-content
    auto-reject on perfectly complete drafts.
    """
    text = content or ""
    if max_chars <= 0 or len(text) <= max_chars:
        return text, False
    window = text[:max_chars]
    boundary = window.rfind("\n\n")
    if boundary < int(max_chars * 0.6):
        boundary = max_chars
    excerpt = window[:boundary].rstrip()
    return excerpt + "\n\n" + REVIEW_EXCERPT_MARKER, True


# Writer-family pins the critic must stay DISTINCT from. `_resolve_critic_model`
# historically guarded only against ``pipeline_writer_model``, which left the
# SATELLITE writer paths uncovered: on 2026-08-07 ``pipeline_critic_model`` and
# ``writer_self_review_model`` were both ``gemma-4-31B-it-qat``, so the judge
# graded text its own model had just produced — and approved a self-review
# deliberation dump at 95/100 that a different judge had scored 25 on the same
# shape a week earlier (Glad-Labs/poindexter#1000).
_WRITER_FAMILY_PINS: tuple[str, ...] = (
    "pipeline_writer_model",
    "pipeline_local_writer_model",
    "writer_self_review_model",
    "qa_rewrite_model",
)

# Process-local dedup so the collision finding fires once per
# (critic, colliding-pin) pair rather than once per review.
_CRITIC_COLLISIONS_SEEN: set[tuple[str, str]] = set()


class MultiModelQA:
    """Multi-model quality assurance for content pipeline.

    Model assignments are configurable via app_settings:
      pipeline_critic_model = "anthropic/claude-haiku-4-5"
      pipeline_factcheck_model = "programmatic"
    Change at runtime via OpenClaw or the settings API.
    """

    def __init__(
        self,
        pool=None,
        settings_service=None,
        *,
        site_config: Any,
        platform: Any = None,
    ):
        self.pool = pool
        self.settings = settings_service
        # DI (#272): SiteConfig is keyword-required — the module-global
        # singleton + lifespan-rebind shim were deleted in Phase 2. Every
        # construction site threads a real, populated instance.
        self._site_config = site_config
        # Seam 1 Wave 3c-ii (Glad-Labs/poindexter#667): content's
        # capability-scoped kernel handle, threaded from the qa.* atoms'
        # ``state['platform']``. The reviewer-skip/failure surfacing + the
        # qa_pass/critic-fallback audit rows route through ``platform.audit``
        # instead of importing ``services.audit_log``. ``None`` when the
        # constructing path didn't supply one (substrate preview-QA, tests) —
        # the surfacing then drops quietly, mirroring the old best-effort
        # ``audit_log_bg`` no-global-logger drop.
        self._platform = platform

    def _surface_reviewer_failure(self, reviewer: str, exc: Exception) -> None:
        """Loud-skip helper for QA-rail reviewers per ``feedback_no_silent_defaults``.

        Used by every reviewer wrapper that catches ``Exception`` and returns
        ``None`` (skip). The QA chain is intentionally tolerant to per-reviewer
        failures — it still completes without that rail's signal — but a silent
        skip masks regressions (a removed dep, a judge model that 502'd, a
        graph-wiring bug). Two surfaces fire: a ``WARNING`` log with traceback,
        and an ``audit_log`` row (``event_type='qa_reviewer_failure'``,
        ``severity='warning'``) the QA Rails dashboard's "Reviewer Skips" panel
        projects. No ``notify_operator`` — six rails throwing periodically would
        page Discord too often; the dashboard's volume threshold handles that.
        """
        logger.warning(
            "[MULTI_QA] reviewer=%s skipped due to %s: %s — failure is "
            "loudly logged + audit_log'd; QA chain continues without "
            "this rail's signal. Investigate or set "
            "qa_gates.<name>.enabled=false until repaired.",
            reviewer, type(exc).__name__, exc,
            exc_info=exc,
        )
        try:
            if self._platform is not None:
                self._platform.audit.write_bg(
                    "qa_reviewer_failure",
                    source="multi_model_qa",
                    details={
                        "reviewer": reviewer,
                        "exception_type": type(exc).__name__,
                        "exception_message": str(exc)[:500],
                    },
                    severity="warning",
                )
        except Exception:
            # silent-ok: observability guard — write_bg is fire-and-forget and the
            # QA chain must never break on a telemetry write; guards handle access too.
            pass

    def _surface_reviewer_skip(
        self, reviewer: str, reason: str, details: dict | None = None,
        *, skip_type: str = SKIP_TYPE_MISCONFIG,
    ) -> None:
        """Loud-skip helper for non-exception silent skips per ``feedback_no_silent_defaults``.

        Used by every reviewer wrapper that returns ``None`` without raising —
        typically a missing prerequisite (no research_sources, empty competitor
        list, judge model unresolvable, master rail flag off). Emits
        ``audit_log.event_type='qa_reviewer_skipped'`` (``severity='info'``) so
        the operator sees skip volume on the QA Rails dashboard without paging.
        Tone-matched to ``_surface_reviewer_failure`` (warning, because a thrown
        exception is genuinely broken vs. a structural skip behaving as
        designed). Logged at DEBUG so high-volume skips don't drown out warnings
        — but never silent (``feedback_no_silent_defaults``).

        ``skip_type`` classifies the skip for the QaRailFullySkipped alert
        (#1181). ``SKIP_TYPE_MASTER_FLAG_OFF`` and ``SKIP_TYPE_CONDITIONAL`` are
        intentional skips excluded from the skip-ratio gauge; the default
        ``SKIP_TYPE_MISCONFIG`` (genuine breakage) counts so the alert can fire.
        Emitted as a structured ``details['skip_type']`` so the skip-ratio SQL
        filters on a stable field, not on prose substrings that drift.
        """
        logger.debug(
            "[MULTI_QA] reviewer=%s skipped (%s): %s — audit_log'd as "
            "qa_reviewer_skipped so the operator dashboard can show "
            "the skip rate", reviewer, skip_type, reason,
        )
        try:
            if self._platform is not None:
                self._platform.audit.write_bg(
                    "qa_reviewer_skipped",
                    source="multi_model_qa",
                    details={
                        "reviewer": reviewer,
                        "reason": reason[:200],
                        "skip_type": skip_type,
                        **(details or {}),
                    },
                    severity="info",
                )
        except Exception as e:
            # The code whose job is making gate-skips visible must not hide its
            # OWN failure — a swallowed audit write here means a skipped gate
            # leaves no operator-visible trace at all (#2127). Log it; the audit
            # write itself is best-effort so we don't re-raise into the pipeline.
            logger.warning(
                "[MULTI_QA] qa_reviewer_skipped audit write failed for "
                "reviewer=%s (%s) — this skip may be invisible on the QA "
                "dashboard", reviewer, e,
            )

    async def _load_gate_states(self) -> dict[str, tuple[bool, bool]]:
        """Return ``{gate_name: (enabled, required_to_pass)}`` from ``qa_gates``.

        Returns ``{}`` when the chain is empty (no pool, missing table,
        fresh checkout). Callers fall back to the legacy "every gate
        runs as required" behavior in that case so existing tests + new
        installs keep working without setup. Gate-name lookup is by the
        slug seeded in migration 0094: ``programmatic_validator``,
        ``llm_critic``, ``url_verifier``, ``consistency``,
        ``web_factcheck``, ``vision_gate``.
        """
        chain = await load_qa_gate_chain(self.pool, only_enabled=False)
        return {g.name: (g.enabled, g.required_to_pass) for g in chain}

    @staticmethod
    def _gate_enabled(states: dict[str, tuple[bool, bool]], name: str) -> bool:
        """True when the named gate is enabled — or absent (legacy default)."""
        if name not in states:
            return True
        return states[name][0]

    @staticmethod
    def _mark_advisory_if_configured(
        review: ReviewerResult | None,
        states: dict[str, tuple[bool, bool]],
        name: str,
    ) -> ReviewerResult | None:
        """Flip a ReviewerResult to advisory when ``qa_gates.required_to_pass=False``.

        Advisory mode (#399): the gate still runs and its score still
        feeds the weighted average, but its ``approved=False`` must not
        cause the overall pass/fail decision to flip. We:

        - set ``advisory=True`` so ``_reviewer_vetoes`` ignores the veto bit
        - rewrite ``approved=True`` so downstream consumers that only read
          the bool (``format_feedback_text``, ``MultiModelResult.summary``,
          legacy callers) see the post as passing this gate
        - prepend ``[advisory]`` to the feedback so operators see what
          actually happened in the audit log

        A gate name absent from ``states`` leaves the review UNCHANGED —
        i.e. required. That makes ``states={}`` mean "every rail is a hard
        gate", which is only safe when there's genuinely no DB. The qa.*
        atoms therefore obtain ``states`` via ``resolve_gate_states``,
        which raises ``GateStatesUnavailable`` instead of returning ``{}``
        when a live pool fails the qa_gates read (2026-07-02 latent-path
        fix; feedback_no_silent_defaults).
        """
        if review is None:
            return None
        if name not in states:
            return review
        _enabled, required = states[name]
        if required:
            return review
        original_passed = review.approved
        review.advisory = True
        review.approved = True
        prefix = "[advisory]"
        if prefix not in review.feedback:
            status = "passed" if original_passed else "failed"
            review.feedback = (
                f"{prefix} ({status}, not required_to_pass) {review.feedback}"
            )
        return review

    def _warn_on_critic_collision(self, critic_model: str, *, site: str) -> None:
        """Emit a ``critic_model_collision`` finding when the resolved critic
        equals any writer-family pin — adversarial QA has degenerated into
        self-review on that path and the operator should hear about it
        (Glad-Labs/poindexter#1000, ``feedback_flag_quality_downgrades``)."""
        try:
            cfg = self._site_config
            if cfg is None:
                return
            # bare-model: normalizes spelling for the writer/critic family-collision check
            norm = critic_model.strip().removeprefix("ollama/").lower()
            for key in _WRITER_FAMILY_PINS:
                # bare-model: same normalization as the critic model above
                pin = (cfg.get(key, "") or "").strip().removeprefix("ollama/").lower()
                if not pin or pin != norm:
                    continue
                if (norm, key) in _CRITIC_COLLISIONS_SEEN:
                    continue
                _CRITIC_COLLISIONS_SEEN.add((norm, key))
                from poindexter.utils.findings import emit_finding

                emit_finding(
                    source="modules.content.multi_model_qa",
                    kind="critic_model_collision",
                    title=(
                        f"QA critic and {key} are the same model "
                        f"({critic_model!r}) — adversarial QA is now self-review"
                    ),
                    body=(
                        f"`pipeline_critic_model` resolved to {critic_model!r}, "
                        f"which is also `{key}`. The critic pin exists so the "
                        f"judge never grades its own model's output; when they "
                        f"match, the reviewer is measurably blind to that "
                        f"producer's failure modes (poindexter#1000: a "
                        f"self-review deliberation dump scored 95/100 from the "
                        f"colliding judge and 25/100 from a different one). "
                        f"Repoint one of the two, then re-run `poindexter "
                        f"model-eval run --slot critic` to confirm the judge "
                        f"still discriminates."
                    ),
                    severity="warn",
                    dedup_key=f"critic_model_collision:{norm}:{key}",
                    extra={"critic_model": critic_model, "collides_with": key,
                           "site": site},
                )
        except Exception:  # noqa: BLE001 — observability never breaks QA
            # silent-ok: the collision warning is advisory
            pass

    async def _resolve_critic_model(
        self,
        *,
        setting_key: str,
        site: str,
    ) -> str:
        """Resolve the critic model + fallback chain.

        Order:
        0. ``pipeline_critic_model`` — the dedicated adversarial-critic
           model. Kept DISTINCT from the writer (which resolves
           ``pipeline_writer_model``), so the critic never reviews its OWN
           model's output and adversarial QA collapses (2026-06-09 fix —
           this setting was previously set-but-never-read).
        1. ``app_settings[setting_key]`` — per-call-site fallback (e.g.
           ``qa_fallback_critic_model``). Only used if ``pipeline_critic_model``
           is empty.
        2. Raise — per feedback_no_silent_defaults.md, missing config is a
           configuration bug, not a quiet fallback. The ``cost_tier.standard``
           indirection was removed in favour of the per-step pin.

        NB: resolution happens INSIDE the critic call (not threaded through
        ``review()`` as a ``model_override``).
        """
        # 0. Dedicated critic model — keeps the critic a DIFFERENT model
        #    from the writer (which resolves pipeline_writer_model).
        #
        #    Two settings paths: SettingsService (async, FastAPI process) and
        #    SiteConfig (sync in-memory cache, Prefect subprocess).  The Prefect
        #    worker never runs main.py's lifespan, so service_container["settings"]
        #    is None there — fall back to self._site_config which build_container
        #    always populates with all non-secret app_settings rows.
        dedicated: str | None = None
        try:
            if self.settings is not None:
                dedicated = await self.settings.get("pipeline_critic_model")
            elif self._site_config is not None:
                dedicated = self._site_config.get("pipeline_critic_model")
        except Exception:  # noqa: BLE001 — settings hiccup → fall through
            dedicated = None
        if dedicated:
            self._warn_on_critic_collision(dedicated, site=site)
            return dedicated
        # 1. Per-call-site fallback (e.g. qa_fallback_critic_model).
        fallback: str | None = None
        try:
            if self.settings is not None:
                fallback = await self.settings.get(setting_key)
            elif self._site_config is not None:
                fallback = self._site_config.get(setting_key)
        except Exception:
            fallback = None
        if fallback:
            # The judge silently changing identity is how the 2026-06-29
            # approval collapse ran unnoticed for 5+ weeks — announce the
            # engagement per feedback_flag_quality_downgrades
            # (Glad-Labs/poindexter#985). Daily dedup keeps it one finding
            # per engaged model, not one per review.
            try:
                from poindexter.utils.findings import emit_finding

                emit_finding(
                    source="modules.content.multi_model_qa",
                    kind="critic_fallback_engaged",
                    title=(
                        f"QA critic ({site}) running on the FALLBACK model "
                        f"{fallback!r}"
                    ),
                    body=(
                        f"pipeline_critic_model is empty, so the {site} "
                        f"reviewer resolved {setting_key}={fallback!r}. "
                        f"Reviews still run, but the judge identity changed "
                        f"without a calibration pass — run `poindexter "
                        f"model-eval run --slot critic` to baseline it, or "
                        f"set pipeline_critic_model explicitly."
                    ),
                    severity="warn",
                    dedup_key=f"critic_fallback_engaged:{site}:{fallback}",
                    extra={"site": site, "fallback_model": fallback},
                )
            except Exception:  # noqa: BLE001 — announcement is best-effort
                # silent-ok: the finding is observability, never load-bearing
                pass
            return fallback
        await notify_operator(
            f"qa critic ({site}): pipeline_critic_model is empty "
            f"AND {setting_key} is empty — review failed",
            critical=True,
        )
        raise RuntimeError(
            f"qa critic ({site}): no critic model — set "
            f"pipeline_critic_model or {setting_key}"
        )

    async def review(
        self,
        title: str,
        content: str,
        topic: str = "",
        research_sources: str | None = None,
        preview_url: str | None = None,
    ) -> MultiModelResult:
        """
        Run content through multiple reviewers and aggregate results.

        Args:
            title: Post title
            content: Post body
            topic: Original topic (used for context)
            research_sources: Optional research corpus the writer consulted.
                When provided, the critic grounds factual claims against this
                corpus instead of relying solely on its own (possibly stale)
                training data. Pass the same research_context string produced
                by ResearchService.build_context() during generation.
            preview_url: Optional URL where the post renders as it would
                appear to readers (e.g. /preview/{hash}). When provided and
                qa_preview_screenshot_enabled is true, a new reviewer
                captures a screenshot of the rendered page and feeds it
                to the vision model for a final "yup looks good" layout
                sanity check. Without it, or with the flag off, the
                reviewer is skipped.

        Returns MultiModelResult with approval decision and individual reviews.
        """
        reviews: list[ReviewerResult] = []

        # #399: Load the declarative qa_gates chain. Empty dict means no
        # gate rows exist (fresh checkout / pool=None) → fall back to the
        # legacy "every gate runs as required" behavior. With rows present,
        # ``enabled=False`` skips the gate entirely (no LLM call) and
        # ``required_to_pass=False`` marks the result as advisory so the
        # overall pass/fail decision ignores its veto bit.
        gate_states = await self._load_gate_states()

        # 1. Programmatic validation (always runs, fast, deterministic)
        # #272 Phase-2d: validate_content requires an explicit site_config.
        validation = validate_content(
            title, content, topic, site_config=self._site_config,
        )
        validator_review = ReviewerResult(
            reviewer="programmatic_validator",
            approved=validation.passed,
            score=100.0 - validation.score_penalty,
            feedback="; ".join(i.description[:60] for i in validation.issues[:3]) or "No issues found",
            provider="programmatic",
        )
        # Advisory programmatic_validator (required_to_pass=False) must not
        # short-circuit-reject the post on critical issues either — it just
        # leaves an audit trail. Apply the mark BEFORE the early-return
        # branch below so the rejection path sees approved=True.
        self._mark_advisory_if_configured(
            validator_review, gate_states, "programmatic_validator",
        )
        reviews.append(validator_review)

        # If programmatic validator finds critical issues, check whether they
        # are ONLY known_wrong_fact issues. Those get a second chance via web
        # fact-check — the validator's regex might be stale while the web has
        # the truth. All other critical categories reject immediately.
        _fact_only_rejection = (
            not validation.passed
            and all(
                i.severity != "critical" or i.category == "known_wrong_fact"
                for i in validation.issues
            )
        )
        # #399: when the qa_gates row marks programmatic_validator as
        # advisory (required_to_pass=False), the immediate-rejection
        # short-circuit must NOT fire. The validator score still feeds
        # the weighted average, but the rest of the chain still runs so
        # the operator gets a full audit instead of a single-line reject.
        if not validation.passed and not _fact_only_rejection and not validator_review.advisory:
            logger.warning("[MULTI_QA] Programmatic validator rejected: %d critical issues", validation.critical_count)
            return MultiModelResult(
                approved=False,
                final_score=max(0, 100 - validation.score_penalty),
                reviews=reviews,
                validation=validation,
            )
        if _fact_only_rejection:
            logger.info(
                "[MULTI_QA] Validator flagged known_wrong_fact only — deferring to web fact-check"
            )

        # 1b. Citation verifier — HTTP HEAD every external URL in the content
        # (GH#54 / internal tracker Phase 6). Dead links + insufficient citation
        # count feed the weighted average as a new reviewer. Behind a
        # DB-configurable flag so it can be silenced per-niche if needed.
        citation_review = await self._check_citations(content)
        if citation_review is not None:
            reviews.append(citation_review)

        # 2. Cross-model review using a DIFFERENT provider than the writer.
        # Model is resolved from app_settings.pipeline_critic_model inside
        # _review_with_ollama (the critic pin — distinct from the writer). No
        # model_override threaded here; _review_with_ollama owns the resolution.
        # #399: skip the LLM call entirely when qa_gates row "llm_critic"
        # is enabled=False — log INFO so the operator can see what ran.
        qa_cost_log = None
        critic_skipped = False
        if not self._gate_enabled(gate_states, "llm_critic"):
            logger.info("[MULTI_QA] Skipped gate 'llm_critic' (qa_gates.enabled=False)")
            critic_skipped = True
        else:
            cross_result = await self._review_with_cloud_model(
                title, content, topic,
                research_sources=research_sources,
            )
            if cross_result:
                cross_review, qa_cost_log = cross_result
                self._mark_advisory_if_configured(
                    cross_review, gate_states, "llm_critic",
                )
                reviews.append(cross_review)
            else:
                critic_skipped = True
                logger.warning("[MULTI_QA] Cross-model review skipped — score will reflect validator only")

        # 2b. Topic-delivery gate — catches bait-and-switch titles where the
        # body doesn't deliver what the topic promised. ADVISORY as seeded
        # (qa_gates.topic_delivery.required_to_pass=false): it scores and its
        # feedback is surfaced, but it does NOT veto — only programmatic_
        # validator + llm_critic are hard rejectors (#2125). Graduate it to a
        # hard gate via qa_gates.topic_delivery.required_to_pass=true.
        topic_review = await self._check_topic_delivery(topic, content)
        if topic_review is not None:
            reviews.append(topic_review)

        # 2c. Internal-consistency gate — catches cross-section contradictions
        # where one section recommends something another section forbids.
        # NOT a hard binary gate: Ollama critics hallucinate contradictions
        # (confusing section headers for claims, etc.). We feed the gate's
        # score into the weighted average so real contradictions still
        # tank the final score, but a single flaky report won't veto a
        # post that otherwise scored 85+. A hard veto only fires if the
        # gate's own score is unambiguously low (< 50).
        # When the consistency gate fires, the content_router_service
        # rewrite loop intercepts and retries the draft with targeted
        # fixes before finalizing the reject/approve decision.
        # #399: gate name "consistency" controls this block.
        if not self._gate_enabled(gate_states, "consistency"):
            logger.info("[MULTI_QA] Skipped gate 'consistency' (qa_gates.enabled=False)")
        else:
            consistency_review = await self._check_internal_consistency(content)
            if consistency_review is not None:
                self._mark_advisory_if_configured(
                    consistency_review, gate_states, "consistency",
                )
                reviews.append(consistency_review)

        # 2d. Image relevance gate — checks whether inline images
        # actually match the content they're next to. Catches the
        # "a close-up image of a busy server room" stock-photo-for-a-
        # FastAPI-post pattern Matt flagged on 2026-04-11. Behind a
        # flag because it requires a vision-capable Ollama model.
        # #399: gate name "vision_gate" controls this block.
        if not self._gate_enabled(gate_states, "vision_gate"):
            logger.info("[MULTI_QA] Skipped gate 'vision_gate' (qa_gates.enabled=False)")
        else:
            image_review = await self._check_image_relevance(title, topic, content)
            if image_review is not None:
                self._mark_advisory_if_configured(
                    image_review, gate_states, "vision_gate",
                )
                reviews.append(image_review)

        # 2e. Web fact-check gate — uses DuckDuckGo to verify claims
        # that the LLM critic or validator flagged. Catches training-
        # cutoff false positives: if the web confirms a claim about a
        # post-cutoff product, the gate overrides the rejection.
        # #399: gate name "web_factcheck" controls this block. Both the
        # qa_gates row AND the legacy app_settings flag must allow it
        # (defense in depth — operators may have toggled either off).
        web_fc_enabled = True
        if self.settings:
            web_fc_enabled = (await self.settings.get("qa_web_factcheck_enabled") or "true").lower() != "false"
        if not self._gate_enabled(gate_states, "web_factcheck"):
            logger.info("[MULTI_QA] Skipped gate 'web_factcheck' (qa_gates.enabled=False)")
        elif web_fc_enabled:
            web_review = await self._web_fact_check(title, topic, content, reviews)
            if web_review is not None:
                self._mark_advisory_if_configured(
                    web_review, gate_states, "web_factcheck",
                )
                reviews.append(web_review)

        # 2f. URL verification gate — checks cited links actually resolve (#214)
        # Not a hard gate — dead links are critical (block), but having good
        # citations is rewarded with a score bonus (carrot, not stick).
        # #399: gate name "url_verifier" controls this block.
        if not self._gate_enabled(gate_states, "url_verifier"):
            logger.info("[MULTI_QA] Skipped gate 'url_verifier' (qa_gates.enabled=False)")
        else:
            try:
                from poindexter.modules.content.content_validator import verify_content_urls
                url_issues = await verify_content_urls(
                    content, site_config=self._site_config,
                )
                dead_links = [i for i in url_issues if i.category == "dead_link"]

                if dead_links:
                    # Dead links set approved=False on this review, BUT the
                    # url_verifier gate is seeded ADVISORY (qa_gates.url_verifier
                    # .required_to_pass=false), so _mark_advisory_if_configured
                    # flips it back to approved and it does NOT block publish
                    # (#2125). To make dead links actually block, graduate the
                    # gate via qa_gates.url_verifier.required_to_pass=true.
                    url_review = ReviewerResult(
                        reviewer="url_verifier",
                        approved=False,
                        score=max(0, 100 - len(dead_links) * 20),
                        feedback="; ".join(i.description[:60] for i in dead_links[:3]),
                        provider="programmatic",
                    )
                    self._mark_advisory_if_configured(url_review, gate_states, "url_verifier")
                    reviews.append(url_review)
                    logger.warning("[MULTI_QA] URL verifier: %d dead links found", len(dead_links))
                else:
                    # Count verified external citations — bonus scoring.
                    # "Internal" domains (the operator's own site) are excluded
                    # from the citation count. Read site_domain from site_config
                    # so forked Poindexter installs filter their own domain, not
                    # Glad Labs' — prevents a fork's self-links from being
                    # counted as "external citations" and inflating the score.
                    import re as _re
                    from urllib.parse import urlparse as _urlparse
                    _internal_domains: set[str] = {"localhost"}
                    try:
                        _site_domain = (
                        self._platform.config.get("site_domain", "") if self._platform else ""
                    ).lower().strip()
                        if _site_domain:
                            _internal_domains.add(_site_domain)
                            _internal_domains.add(f"www.{_site_domain}")
                    except Exception as exc:
                        logger.warning(
                            "[MULTI_QA] internal-domain resolution failed; "
                            "using localhost-only fallback: %s", exc,
                        )
                    _ext_urls = [
                        m.group(2) for m in _re.finditer(r'\[([^\]]*)\]\((https?://[^)]+)\)', content)
                        if _urlparse(m.group(2)).netloc.lower() not in _internal_domains
                    ]
                    citation_count = len(_ext_urls)
                    # Reward: +5 per verified citation, max +15
                    citation_bonus = min(15, citation_count * 5)
                    url_score = min(100, 80 + citation_bonus)
                    url_review = ReviewerResult(
                        reviewer="url_verifier",
                        approved=True,
                        score=url_score,
                        feedback=f"{citation_count} verified external citations (+{citation_bonus} bonus)" if citation_count else "No external citations (no penalty, but citations encouraged)",
                        provider="programmatic",
                    )
                    self._mark_advisory_if_configured(url_review, gate_states, "url_verifier")
                    reviews.append(url_review)
                    if citation_count:
                        logger.info("[MULTI_QA] URL verifier: %d verified citations (+%d bonus)", citation_count, citation_bonus)
            except Exception as e:
                logger.warning("[MULTI_QA] URL verification skipped: %s", e)

        # 2g. DeepEval brand-fabrication rail — first production wire-in
        # of DeepEval (sub-issue 1 of glad-labs-stack#329). Runs a
        # DeepEval BaseMetric that wraps content_validator's fabrication
        # pattern sets. Advisory by default — score feeds the weighted
        # average but never vetoes publish. The metric is duplicative
        # with programmatic_validator at this stage; the goal is to
        # exercise the deepeval call-path so the heavier follow-ups
        # (G-Eval, FaithfulnessMetric) reuse the same plumbing.
        # #399: gate name "deepeval_brand_fabrication".
        if not self._gate_enabled(gate_states, "deepeval_brand_fabrication"):
            logger.info(
                "[MULTI_QA] Skipped gate 'deepeval_brand_fabrication' (qa_gates.enabled=False)",
            )
        else:
            deepeval_review = self._check_deepeval_brand(content, topic)
            if deepeval_review is not None:
                self._mark_advisory_if_configured(
                    deepeval_review, gate_states, "deepeval_brand_fabrication",
                )
                reviews.append(deepeval_review)

        # 2g.2. DeepEval G-Eval (LLM-judge) — sub-issue 1 of #329.
        # Uses the configured judge model to grade the post against
        # ``deepeval_g_eval_criterion`` (default: groundedness +
        # internal consistency + no invented facts). Advisory by
        # default — operator can promote it to required via the
        # qa_gates row.
        if not self._gate_enabled(gate_states, "deepeval_g_eval"):
            logger.info(
                "[MULTI_QA] Skipped gate 'deepeval_g_eval' (qa_gates.enabled=False)",
            )
        else:
            ge_review = await self._check_deepeval_g_eval(content, topic)
            if ge_review is not None:
                self._mark_advisory_if_configured(
                    ge_review, gate_states, "deepeval_g_eval",
                )
                reviews.append(ge_review)

        # 2g.3. DeepEval Faithfulness — only fires when research_sources
        # is non-empty. Splits the corpus into paragraph chunks and
        # asks the judge whether every claim in the post is attributable
        # to one of them. Advisory by default.
        if not self._gate_enabled(gate_states, "deepeval_faithfulness"):
            logger.info(
                "[MULTI_QA] Skipped gate 'deepeval_faithfulness' (qa_gates.enabled=False)",
            )
        else:
            ff_review = await self._check_deepeval_faithfulness(
                content, research_sources,
            )
            if ff_review is not None:
                self._mark_advisory_if_configured(
                    ff_review, gate_states, "deepeval_faithfulness",
                )
                reviews.append(ff_review)

        # 2g.4. Guardrails-AI brand-fabrication rail — sub-issue 3 of #329.
        # Same regex patterns as content_validator + the deepeval brand
        # rail, but routed through guardrails-ai's Validator/Guard
        # framework. Cross-framework signal: the two agreeing/disagreeing
        # on a draft is itself a correlation-drift indicator.
        if not self._gate_enabled(gate_states, "guardrails_brand"):
            logger.info(
                "[MULTI_QA] Skipped gate 'guardrails_brand' (qa_gates.enabled=False)",
            )
        else:
            gr_brand_review = await self._check_guardrails_brand(content)
            if gr_brand_review is not None:
                self._mark_advisory_if_configured(
                    gr_brand_review, gate_states, "guardrails_brand",
                )
                reviews.append(gr_brand_review)

        # 2g.5. Guardrails-AI competitor-mention rail — flags when
        # operator-listed competitor brand names appear in the post.
        # Skipped entirely when guardrails_competitor_list is empty
        # (no list = no enforcement). Fills a gap DeepEval doesn't.
        if not self._gate_enabled(gate_states, "guardrails_competitor"):
            logger.info(
                "[MULTI_QA] Skipped gate 'guardrails_competitor' (qa_gates.enabled=False)",
            )
        else:
            gr_comp_review = await self._check_guardrails_competitor(content)
            if gr_comp_review is not None:
                self._mark_advisory_if_configured(
                    gr_comp_review, gate_states, "guardrails_competitor",
                )
                reviews.append(gr_comp_review)

        # 2g.6. Ragas — sub-issue 2 of #329. Single reviewer averaging
        # faithfulness + answer_relevancy + context_precision into one
        # ReviewerResult; per-metric breakdown lives in the feedback
        # string. Default-disabled (ragas_enabled=false) because each
        # call costs ~6K judge tokens — operators opt in once they
        # care about RAG quality trend lines.
        if not self._gate_enabled(gate_states, "ragas_eval"):
            logger.info(
                "[MULTI_QA] Skipped gate 'ragas_eval' (qa_gates.enabled=False)",
            )
        else:
            ragas_review = await self._check_ragas_eval(
                content, topic, research_sources,
            )
            if ragas_review is not None:
                self._mark_advisory_if_configured(
                    ragas_review, gate_states, "ragas_eval",
                )
                reviews.append(ragas_review)

        # 2h. Rendered-preview gate — the final "yup looks good"
        # sanity check. Screenshots the post's /preview/{hash} URL
        # via Playwright-chromium and feeds the PNG to the vision
        # model to catch layout breaks, missing CSS, overflowing
        # tables, broken images, mangled HTML — the stuff that no
        # text-only QA can see. Opt-in via qa_preview_screenshot_enabled.
        # Skipped entirely if preview_url is None.
        if preview_url:
            preview_review = await self._check_rendered_preview(
                title, topic, preview_url
            )
            if preview_review is not None:
                reviews.append(preview_review)

        # 3. Aggregate scores — weights configurable via app_settings
        validator_weight = 0.4
        critic_weight = 0.6
        gate_weight = 0.3  # topic-delivery + internal-consistency gates
        approval_threshold: float = 70
        if self.settings:
            validator_weight = float(await self.settings.get("qa_validator_weight") or 0.4)
            critic_weight = float(await self.settings.get("qa_critic_weight") or 0.6)
            gate_weight = float(await self.settings.get("qa_gate_weight") or 0.3)
            approval_threshold = float(await self.settings.get("qa_final_score_threshold") or 70)

        scored_reviews = [r for r in reviews if r.score > 0]
        if scored_reviews:
            weights = {
                "programmatic": validator_weight,
                "anthropic": critic_weight,
                "google": critic_weight,
                "ollama": critic_weight,
                "consistency_gate": gate_weight,
                "vision_gate": gate_weight,
                "web_factcheck": gate_weight,
                "url_verifier": gate_weight,
            }
            total_weight = sum(weights.get(r.provider, 0.5) for r in scored_reviews)
            final_score = sum(
                r.score * weights.get(r.provider, 0.5) for r in scored_reviews
            ) / total_weight if total_weight > 0 else 0
        else:
            final_score = validator_review.score

        # GH-91: apply a direct penalty to the final QA score per validator
        # warning. Previously warnings only dragged the validator's own
        # sub-score (weight 0.4), which meant 9 `unlinked_citation`
        # warnings shaved ~11 pts off the weighted average — not enough
        # to cross the Q70 threshold when the critic scored 85. By
        # penalizing the final score directly, 9 warnings now cost
        # ~27 pts at the default 3/warning rate, dropping a Q85 post
        # into Q58 reject territory. Configurable per-site via
        # `content_validator_warning_qa_penalty` (default 3).
        warning_count = validation.warning_count if validation else 0
        if warning_count > 0:
            per_warning_penalty = 3
            if self.settings:
                with suppress(ValueError, TypeError):
                    _raw = await self.settings.get(
                        "content_validator_warning_qa_penalty"
                    )
                    if _raw is not None:
                        per_warning_penalty = int(_raw)
            if per_warning_penalty > 0:
                total_penalty = warning_count * per_warning_penalty
                final_score = max(0.0, final_score - total_penalty)
                logger.info(
                    "[MULTI_QA] Applied warning penalty: %d warnings × %d pts = -%d "
                    "(final_score now %.1f)",
                    warning_count, per_warning_penalty, total_penalty, final_score,
                )

        # Hard-gate pass check — the consistency gate is treated as advisory
        # unless its own score is unambiguously low (< 50). The topic-delivery
        # gate stays binary because title/body mismatch is usually clear-cut.
        consistency_veto_threshold = 50.0
        if self.settings:
            with suppress(ValueError, TypeError):
                consistency_veto_threshold = float(
                    await self.settings.get("qa_consistency_veto_threshold") or 50
                )

        def _reviewer_vetoes(r: ReviewerResult) -> bool:
            if r.approved:
                return False
            # #399: advisory gates (qa_gates.required_to_pass=False) never veto.
            # Their score still feeds the weighted average for trend tracking,
            # but a failing run cannot flip the overall pass/fail decision.
            if r.advisory:
                return False
            if r.reviewer == "internal_consistency":
                return r.score > 0 and r.score < consistency_veto_threshold
            return True

        all_passed = not any(_reviewer_vetoes(r) for r in reviews)
        if critic_skipped:
            # Validator-only: use its raw score, don't pretend cross-model passed
            final_score = validator_review.score

        # If the validator had a fact-only rejection, check whether the web
        # fact-check gate rescued it. If web verified the claims (approved=True),
        # override the validator's rejection. If not, hard reject.
        if _fact_only_rejection:
            web_fc = next((r for r in reviews if r.reviewer == "web_factcheck"), None)
            if web_fc and web_fc.approved:
                logger.info("[MULTI_QA] Web fact-check overrides known_wrong_fact rejection")
                # Restore validator approval since web confirmed the facts
                validator_review.approved = True
                all_passed = not any(_reviewer_vetoes(r) for r in reviews)
            else:
                logger.warning("[MULTI_QA] Web fact-check did NOT verify — upholding rejection")
                all_passed = False

        approved = all_passed and final_score >= approval_threshold

        result = MultiModelResult(
            approved=approved,
            final_score=final_score,
            reviews=reviews,
            validation=validation,
            cost_log=qa_cost_log,
        )

        # Bump qa_gates run counters so the operator dashboard stops
        # showing every gate as last_run_at=NEVER. Best-effort — never
        # fail the chain because telemetry write hiccupped.
        try:
            from poindexter.services.qa_gates_db_writer import record_chain_run
            await record_chain_run(self.pool, reviews)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[MULTI_QA] qa_gates counter update skipped: %s", exc)

        # One audit row per QA pass with the full reviewer breakdown.
        # Powers the QA-rails Grafana dashboard (panels query
        # audit_log WHERE event_type='qa_pass_completed' and project
        # the JSON details column). Best-effort — telemetry writes
        # never break the chain.
        try:
            # Seam 1 Wave 3c-ii (#667) — audit through the capability handle.
            if self._platform is not None:
                self._platform.audit.write_bg(
                    "qa_pass_completed",
                    source="multi_model_qa",
                    details=validate_event_details(
                        "qa_pass_completed",
                        {
                            "approved": bool(approved),
                            "final_score": round(float(final_score), 2),
                            "approval_threshold": float(approval_threshold),
                            "reviewer_count": len(reviews),
                            "reviews": [
                                {
                                    "reviewer": r.reviewer,
                                    "provider": r.provider,
                                    "approved": bool(r.approved),
                                    "score": round(float(r.score), 2),
                                    "advisory": bool(getattr(r, "advisory", False)),
                                    "not_applicable": bool(getattr(r, "not_applicable", False)),
                                    # First 200 chars of feedback for debugging;
                                    # full feedback stays in process logs.
                                    "feedback_preview": (r.feedback or "")[:200],
                                }
                                for r in reviews
                            ],
                        },
                    ),
                    severity="info" if approved else "warning",
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("[MULTI_QA] qa_pass_completed audit skipped: %s", exc)

        logger.info("[MULTI_QA] %s — %s", title[:50], result.summary.split("\n")[0])
        return result

    async def _review_with_cloud_model(
        self,
        title: str,
        content: str,
        topic: str,
        model_override: str | None = None,
        research_sources: str | None = None,
    ):
        """Review content using local Ollama. Paid cloud APIs removed (Ollama-only policy)."""
        # Try Ollama (free, local)
        ollama_result = await self._review_with_ollama(
            title, content, topic, model_override, research_sources=research_sources,
        )
        if ollama_result is not None:
            return ollama_result

        # Try a fallback model if the primary returned empty/failed.
        # Cost-tier API (Lane B sweep) — operator-tuned. The
        # qa_fallback_critic_model setting remains the per-call-site
        # backstop; if both are missing, _resolve_critic_model raises
        # via notify_operator per feedback_no_silent_defaults.md.
        # The try/except here ensures a missing-settings RuntimeError
        # degrades the critic to a skip rather than halting the pipeline
        # (the primary path already fires notify_operator — no need for
        # a second halt on the same misconfiguration).
        try:
            fallback_model = (
                await self._resolve_critic_model(
                    setting_key="qa_fallback_critic_model",
                    site="critic_fallback",
                )
            # bare-model: normalizes spelling for the model_override != fallback_model check
            ).removeprefix("ollama/")
        except Exception as _cfg_exc:
            logger.warning(
                "[MULTI_QA] critic fallback config error — skipping review: %s", _cfg_exc,
            )
            return None
        if model_override != fallback_model:
            logger.warning(
                "[MULTI_QA] Primary critic %s failed (empty response or error), falling back to %s",
                model_override, fallback_model,
            )
            # Loud audit event — makes critic fallback visible on the
            # /pipeline dashboard. Without this, a thinking-mode critic
            # that eats its own token budget silently degrades every
            # run and nobody notices.
            try:
                # Seam 1 Wave 3c-ii (#667) — audit through the capability handle.
                if self._platform is not None:
                    self._platform.audit.write_bg(
                        "critic_fallback",
                        source="multi_model_qa",
                        details={
                            "configured_critic": model_override or "default",
                            "fallback_critic": fallback_model,
                            "reason": "primary_returned_empty_or_errored",
                            "stage": "cross_model_qa",
                        },
                        severity="warning",
                    )
            except Exception as _exc:
                logger.warning("critic_fallback audit failed: %s", _exc)
            fallback_result = await self._review_with_ollama(
                title, content, topic,
                model_override=fallback_model,
                research_sources=research_sources,
            )
            if fallback_result is not None:
                return fallback_result

        logger.info("[MULTI_QA] All QA models unavailable — skipping review")
        return None

    async def _dispatch_llm(
        self,
        prompt: str,
        model: str,
        *,
        temperature: float,
        max_tokens: int,
        timeout_s: float,
        phase: str,
    ):
        """Route one text prompt through the LiteLLM dispatcher (fail-soft).

        The single LLM-transport seam for the critic + the topic-delivery /
        internal-consistency gates — the text twin of
        ``_dispatch_vision_message`` (poindexter#828, retiring the last
        concrete-OllamaClient bypass). Dispatching lands the call in
        ``cost_logs`` (incl. ``electricity_kwh`` attribution for local
        models), Langfuse, the per-model ``api_base`` overrides (GPU-pinned
        instances), and the reentrant ``gpu.lock("ollama")`` serialisation.

        Goes through the ``platform.dispatch`` capability handle (Seam 1,
        poindexter#667) — NOT a direct ``services`` import — so content
        stays on the right side of the module-purity boundary, matching
        ``_dispatch_vision_message`` / ``media_qa`` / ``ai_content_generator``.
        Every graph_def-path construction (the qa.* atoms) threads a
        ``platform`` handle via ``state['platform']``; the only platform-less
        construction is the substrate preview-QA path, which runs the vision
        gate, not the critic/text gates.

        Returns the provider ``Completion``, or ``None`` when the pool /
        platform handle is missing or the dispatch failed — callers treat
        ``None`` as "skip this reviewer" per the QA chain's fail-soft
        contract.
        """
        if self.pool is None or self._platform is None:
            logger.warning(
                "[MULTI_QA] %s: no pool/platform handle — cannot dispatch "
                "LLM call", phase,
            )
            return None
        messages = [{"role": "user", "content": prompt}]
        try:
            return await self._platform.dispatch.complete(
                pool=self.pool, messages=messages, model=model,
                tier="standard", phase=phase,
                temperature=temperature, max_tokens=max_tokens,
                timeout_s=timeout_s,
            )
        except Exception as exc:  # noqa: BLE001 — QA rails are fail-soft
            logger.warning(
                "[MULTI_QA] %s dispatch failed (non-critical): %s", phase, exc,
            )
            return None

    async def critic_review_once(
        self,
        *,
        title: str,
        content: str,
        topic: str,
        model: str | None = None,
        research_sources: str | None = None,
    ) -> "ReviewerResult | None":
        """Run ONE critic review and return its verdict — the public seam
        for judge calibration (Glad-Labs/poindexter#985).

        Delegates to the exact production critic path
        (:meth:`_review_with_ollama` — same prompt pack, review window,
        parse, and score-over-boolean approval rule), so a calibration run
        measures what the pipeline will actually do. ``model`` overrides
        the configured ``pipeline_critic_model`` for candidate-judge
        scoring; ``None`` uses the live resolution chain.
        ``research_sources`` is the corpus the writer consulted: pass it, or
        the calibration cannot see a judge mistake SOURCES text for the
        article. Exported via
        ``modules.content.api`` for the substrate model-eval loop.
        """
        result = await self._review_with_ollama(
            title, content, topic, model_override=model,
            research_sources=research_sources,
        )
        if result is None:
            return None
        review, _cost_log = result
        return review

    async def _review_with_ollama(
        self,
        title: str,
        content: str,
        topic: str,
        model_override: str | None = None,
        research_sources: str | None = None,
    ) -> tuple[ReviewerResult, dict] | None:
        """Review content with the local-default critic via the dispatcher.

        Model resolved via ``_resolve_critic_model`` —
        operators tune ``app_settings.pipeline_critic_model`` to
        switch the critic without code edits.

        Routed through ``_dispatch_llm`` (poindexter#828). The prior "v2.3
        deliberate non-migration" onto the concrete OllamaClient existed for
        electricity attribution + the health short-circuit, both of which the
        dispatcher now provides (``cost_logs.electricity_kwh`` via
        ``cost_guard.estimate_local_kwh``; a downed Ollama fails fast with a
        connection error instead of hanging).

        Returns a ``(review, cost_log)`` tuple on success, or ``None`` if
        the model was unreachable / returned unparseable output. The
        caller (``_review_with_cloud_model``) passes the tuple straight
        through and its outer caller unpacks to ``cross_review,
        qa_cost_log = cross_result``. The tuple's ``cost_log`` is advisory
        caller metadata — the authoritative cost row is written by the
        dispatcher itself.
        """
        import json
        import re
        import time

        try:
            # Build the sources block if the caller passed a research corpus,
            # capped by qa_review_sources_max_chars. The cap was a literal 4000
            # until 2026-10-09, which cut the corpus before its later sources:
            # a judge then reads a cited source as "not in SOURCES", and it
            # cannot tell absent from cut off. 12000 chars (~3K tokens) still
            # fits the 16384-token review window beside a whole draft.
            sources_block = ""
            # Evidence only: the writer-only sections (posts to link, citation
            # guidance) read as requirements to a judge — research_service.judge_evidence.
            from poindexter.services.research_service import judge_evidence

            research_sources = judge_evidence(research_sources)
            if research_sources:
                trimmed = research_sources.strip()
                sources_cap = (
                    self._platform.config.get_int("qa_review_sources_max_chars", 12000)
                    if self._platform else 12000
                )
                if len(trimmed) > sources_cap:
                    trimmed = (
                        trimmed[:sources_cap]
                        + "\n\n[...SOURCES truncated for prompt length: a claim may be "
                        "backed by a source cut off here, so absence below this line "
                        "is not evidence of fabrication...]"
                    )
                sources_block = f"<sources>\n{trimmed}\n</sources>\n\n"
            # Review window (Glad-Labs/poindexter#985). Sized so a normal
            # draft fits WHOLE (p99 observed is ~18K chars ≈ 5K tokens,
            # comfortably inside the 16384-token qa_review context window
            # alongside prompt + sources + output). When content still
            # exceeds it, cut at a paragraph boundary and append the
            # self-explaining excerpt marker — never hand the judge a
            # bare mid-word slice of a complete article.
            max_chars = self._review_window_chars()
            review_content, was_excerpted = build_review_excerpt(content, max_chars)
            if was_excerpted:
                logger.info(
                    "[MULTI_QA] critic reviewing a %d-char excerpt of a "
                    "%d-char article (qa_review_content_max_chars=%d)",
                    len(review_content), len(content), max_chars,
                )
            prompt = get_prompt_manager().get_prompt(
                "qa.review",
                title=title,
                topic=topic or title,
                content=review_content,
                current_date=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                sources_block=sources_block,
            )

            # Critic model pin. Operators tune app_settings.pipeline_critic_model
            # — no code edit per niche. The qa_fallback_critic_model setting
            # remains as last-ditch backstop per feedback_no_silent_defaults.md:
            # an empty pin fails loudly via notify_operator before falling back.
            thinking_max = 8000  # Thinking models need budget for reasoning + actual review output
            standard_max = 1500
            temperature = 0.3
            if self.settings:
                thinking_max = int(await self.settings.get("qa_thinking_model_max_tokens") or thinking_max)
                standard_max = int(await self.settings.get("qa_standard_max_tokens") or standard_max)
                temperature = float(await self.settings.get("qa_temperature") or temperature)
            if model_override:
                resolved_model = model_override
            else:
                resolved_model = await self._resolve_critic_model(
                    setting_key="qa_fallback_critic_model",
                    site="critic",
                )
            # bare-model: recorded as the review's "model" below (identity)
            ollama_model = resolved_model.removeprefix("ollama/")
            from poindexter.services.llm_providers.thinking_models import (
                is_thinking_model as _is_thinking_model,
            )
            from poindexter.services.llm_providers.thinking_models import (
                resolve_thinking_substrings,
            )
            _is_thinking = _is_thinking_model(
                ollama_model, substrings=resolve_thinking_substrings(self._site_config)
            )
            max_tok = thinking_max if _is_thinking else standard_max
            # Critic timeout — thinking models (glm-4.7, qwen3:30b) can
            # legitimately take ~60s for a 1500-token review, so the 90s
            # default gives headroom without risking a multi-minute hang.
            # DB-tunable like the gate twin (qa_gate_timeout_seconds).
            timeout_s = (
                self._platform.config.get_int("qa_critic_timeout_seconds", 90)
                if self._platform else 90
            )
            started = time.monotonic()
            completion = await self._dispatch_llm(
                prompt,
                ollama_model,
                temperature=temperature,
                max_tokens=max_tok,
                timeout_s=float(timeout_s),
                phase="qa_review",
            )
            if completion is None:
                return None

            text = getattr(completion, "text", "") or ""
            if not text:
                logger.warning("[MULTI_QA] critic returned empty response")
                return None

            # Parse JSON response
            json_match = text
            if "```" in text:
                match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
                if match:
                    json_match = match.group(1)

            try:
                data = json.loads(json_match)
            except json.JSONDecodeError:
                match = re.search(r"\{[^{}]*\"approved\"[^{}]*\}", text)
                if match:
                    data = json.loads(match.group(0))
                else:
                    logger.warning("[MULTI_QA] Ollama response was not valid JSON: %s", text[:200])
                    return None

            # Advisory caller metadata only — the authoritative cost_logs row
            # (incl. electricity_kwh for local calls) is written by the
            # dispatcher inside _dispatch_llm.
            out_tokens = int(getattr(completion, "completion_tokens", 0) or 0)
            duration_s = time.monotonic() - started
            cost_log = {
                "provider": "dispatcher", "model": ollama_model,
                "input_tokens": int(getattr(completion, "prompt_tokens", 0) or 0),
                "output_tokens": out_tokens,
                "cost_usd": 0.0, "phase": "qa_review",
                "duration_seconds": round(duration_s, 2),
            }
            logger.info(
                "[MULTI_QA] critic review: model=%s, tokens=%d, %.1fs",
                ollama_model, out_tokens, duration_s,
            )

            score = float(data.get("quality_score", 0))
            # Trust the score over the LLM's boolean — models often say
            # approved=false even with high scores due to minor nitpicks
            approved = score >= 70 or data.get("approved", False)
            feedback = data.get("feedback", "No feedback")
            # Quote the leftovers for the rewriter, but only text the article
            # really holds: until 2026-12-24 this critic vetoed good drafts by
            # "quoting" its own prompt and the scraped sources.
            leftovers = quotes_found_in(data.get("leftovers"), content)
            if leftovers and not approved:
                quoted = "; ".join(f'"{q}"' for q in leftovers)
                feedback = f"{feedback} Leftover text to remove: {quoted}"
            review = ReviewerResult(
                reviewer="ollama_critic",
                approved=approved,
                score=score,
                feedback=feedback,
                provider="ollama",
            )
            return review, cost_log

        except Exception as e:
            logger.warning("[MULTI_QA] critic review failed (non-critical): %s", e)
            return None

    async def _run_gate_prompt(
        self,
        prompt: str,
        reviewer_name: str,
        pass_key: str,
    ) -> ReviewerResult | None:
        """Retry wrapper over ``_run_gate_prompt_once`` (poindexter#1012).

        At the rail level ``None`` is honest fail-open — but when the gate
        is ``required_to_pass``, that None becomes a ``missing_required``
        TERMINAL reject at qa.aggregate, so a one-shot infra flake (Ollama
        cold-load under VRAM pressure, an empty completion, unparseable
        JSON) used to burn a full pipeline re-run. One short-backoff retry
        turns transient contention into latency instead of absence; a
        genuinely down model still returns None and the aggregate-level
        machinery takes over.
        """
        result = await self._run_gate_prompt_once(prompt, reviewer_name, pass_key)
        if result is not None:
            return result
        backoff = (
            self._platform.config.get_int("qa_gate_retry_backoff_seconds", 2)
            if self._platform else 2
        )
        logger.info(
            "[MULTI_QA] %s gate produced no result — retrying once in %ss",
            reviewer_name, backoff,
        )
        await asyncio.sleep(float(backoff))
        return await self._run_gate_prompt_once(prompt, reviewer_name, pass_key)

    async def _run_gate_prompt_once(
        self,
        prompt: str,
        reviewer_name: str,
        pass_key: str,
    ) -> ReviewerResult | None:
        """Shared plumbing for the topic-delivery and consistency gates.

        Runs a JSON-returning gate prompt through ``_dispatch_llm``
        (poindexter#828 — same dispatcher path as the main critic), parses
        the result, and turns it into a ReviewerResult with
        provider='consistency_gate'. Returns None if the model is
        unreachable or returns unparseable output — in that case the gate
        is silently skipped and does not block approval.
        """
        import json
        import re

        try:
            # Cost-tier API (Lane B sweep). Gates use the standard tier
            # since they're fast/cheap critic prompts. The
            # qa_fallback_critic_model setting remains the operator's
            # explicit per-call-site override; if both the tier mapping
            # AND the fallback are unset, notify_operator + raise per
            # feedback_no_silent_defaults.md.
            temperature = 0.2
            if self.settings:
                temperature = float(
                    await self.settings.get("qa_temperature") or temperature
                )
            resolved_model = await self._resolve_critic_model(
                setting_key="qa_fallback_critic_model",
                site=f"gate:{reviewer_name}",
            )

            _gate_max = self._platform.config.get_int("qa_gate_max_tokens", 600) if self._platform else 600
            _gate_timeout = self._platform.config.get_int("qa_gate_timeout_seconds", 60) if self._platform else 60
            completion = await self._dispatch_llm(
                prompt,
                resolved_model,
                temperature=temperature,
                max_tokens=_gate_max,
                timeout_s=float(_gate_timeout),
                phase=f"qa_gate_{reviewer_name}",
            )
            if completion is None:
                return None

            text = getattr(completion, "text", "") or ""
            if not text:
                # completion itself isn't None (a dispatch failure already
                # logged inside _dispatch_llm) — this is the model
                # responding successfully with blank content, a distinct
                # failure mode with no signal anywhere else (poindexter#2127:
                # "a crashed gate looks like a disabled/passing gate").
                logger.warning(
                    "[MULTI_QA] %s: model returned empty text — gate skipped",
                    reviewer_name,
                )
                return None

            json_text = text
            if "```" in text:
                m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
                if m:
                    json_text = m.group(1)

            try:
                data = json.loads(json_text)
            except json.JSONDecodeError:
                m = re.search(r"\{[^{}]*\}", text, re.DOTALL)
                if not m:
                    logger.warning(
                        "[MULTI_QA] %s returned unparseable JSON: %s",
                        reviewer_name, text[:200],
                    )
                    return None
                try:
                    data = json.loads(m.group(0))
                except json.JSONDecodeError:
                    logger.warning(
                        "[MULTI_QA] %s: extracted JSON candidate still "
                        "unparseable: %s",
                        reviewer_name, m.group(0)[:200],
                    )
                    return None

            passed = bool(data.get(pass_key, False))
            score = float(data.get("score", 0))
            if reviewer_name == "topic_delivery":
                feedback = str(data.get("reason", ""))[:300]
            else:  # internal_consistency
                contradictions = data.get("contradictions") or []
                if isinstance(contradictions, list) and contradictions:
                    feedback = "Contradictions: " + "; ".join(
                        str(c)[:80] for c in contradictions[:3]
                    )
                else:
                    feedback = str(data.get("reason", "No contradictions found"))[:300]

            return ReviewerResult(
                reviewer=reviewer_name,
                approved=passed,
                score=score,
                feedback=feedback or ("passed" if passed else "failed"),
                provider="consistency_gate",
            )
        except Exception as e:
            logger.warning("[MULTI_QA] %s gate failed (non-critical): %s", reviewer_name, e)
            return None

    def _check_deepeval_brand(
        self, content: str, topic: str,
    ) -> ReviewerResult | None:
        """Run the DeepEval BrandFabricationMetric and return a ReviewerResult.

        Sync because the underlying metric is pure-CPU regex matching —
        no async I/O. Wraps ``deepeval_rails.evaluate_brand_fabrication``
        which is already error-swallowing (returns ``(True, 1.0, reason)``
        on import or runtime failure). Returns ``None`` only if the
        deepeval rail is globally disabled via ``deepeval_enabled=false``.

        Score mapping: deepeval returns 0.0–1.0 where 1.0 is clean.
        We rescale to 0–100 to match the rest of the QA reviewers.
        """
        try:
            from poindexter.services import deepeval_rails
        except ImportError as exc:
            # Module itself missing — should never happen since
            # services/deepeval_rails.py ships with the worker.
            self._surface_reviewer_skip(
                "deepeval_brand_fabrication",
                "services.deepeval_rails import failed — module missing",
                {"exception_type": type(exc).__name__},
            )
            return None

        # Operator gate. Default false in deepeval_rails.is_enabled, but
        # the migration seeds app_settings.deepeval_enabled='true' so
        # this is on out-of-the-box. If the operator turns it off, skip.
        try:
            if not deepeval_rails.is_enabled(self._site_config):
                self._surface_reviewer_skip(
                    "deepeval_brand_fabrication",
                    "deepeval_enabled=false (master rail flag off)",
                    skip_type=SKIP_TYPE_MASTER_FLAG_OFF,
                )
                return None
        except Exception as exc:
            # site_config missing is fine — the rail's is_enabled
            # already returns False in that case, but we double-check.
            self._surface_reviewer_skip(
                "deepeval_brand_fabrication",
                "is_enabled(site_config) raised — SiteConfig wrapper broken",
                {"exception_type": type(exc).__name__,
                 "exception_message": str(exc)[:200]},
            )
            return None

        passed, score_unit, reason = deepeval_rails.evaluate_brand_fabrication(
            content, topic,
        )
        if score_unit is None:
            # The rail measured nothing (poindexter#876) — deepeval missing, or
            # the metric raised. Record NO review rather than rescale a
            # fabricated 1.0 into a perfect 100. The rail already emitted a
            # qa_rail_degraded finding, and None is this method's established
            # "no review" signal, which qa.deepeval already drops.
            logger.warning(
                "[MULTI_QA] deepeval_brand_fabrication did not measure (%s) — "
                "no review recorded", reason,
            )
            return None
        # Convert 0.0–1.0 to 0–100. Brand metric is binary today (0 or 1),
        # but we rescale generally so future metrics (G-Eval, Faithfulness)
        # that return graded 0.0–1.0 scores fit the same shape.
        score_100 = round(float(score_unit) * 100.0, 1)
        return ReviewerResult(
            reviewer="deepeval_brand_fabrication",
            approved=bool(passed),
            score=score_100,
            feedback=reason or "",
            provider="deepeval",
        )

    async def _check_deepeval_g_eval(
        self, content: str, topic: str,
    ) -> ReviewerResult | None:
        """Run DeepEval's G-Eval (LLM-judge) and return a ReviewerResult.

        Async because the judge model issues an LLM call. As of
        poindexter#826 ``deepeval_rails.evaluate_g_eval`` is async
        (``a_measure``) and the judge dispatches through the LiteLLM
        dispatcher on this event loop via ``pool`` — no worker thread.

        Returns ``None`` if the rail is globally disabled. Threshold +
        criterion + judge model are pulled from app_settings so operators
        can tune without a code change; when the criterion setting is
        unset, ``evaluate_g_eval`` resolves the default rubric from the
        SKILL.md catalog (``qa.deepeval_g_eval_criterion``).
        """
        try:
            from poindexter.services import deepeval_rails
        except ImportError as exc:
            self._surface_reviewer_skip(
                "deepeval_g_eval",
                "services.deepeval_rails import failed — module missing",
                {"exception_type": type(exc).__name__},
            )
            return None
        try:
            if not deepeval_rails.is_enabled(self._site_config):
                self._surface_reviewer_skip(
                    "deepeval_g_eval",
                    "deepeval_enabled=false (master rail flag off)",
                    skip_type=SKIP_TYPE_MASTER_FLAG_OFF,
                )
                return None
        except Exception as exc:
            self._surface_reviewer_skip(
                "deepeval_g_eval",
                "is_enabled(site_config) raised — SiteConfig wrapper broken",
                {"exception_type": type(exc).__name__,
                 "exception_message": str(exc)[:200]},
            )
            return None

        threshold = 0.7
        # None → evaluate_g_eval resolves qa.deepeval_g_eval_criterion from
        # the SKILL.md catalog; the app_settings override below still wins.
        criterion: str | None = None
        try:
            judge_model = await deepeval_rails._resolve_judge_model(self._site_config)
        except ValueError as e:
            # 2026-05-12: the resolver now fails loud (raises) when no
            # judge model is configured. For this rail specifically the
            # right response is "skip + log warning" (the rail is
            # advisory; we don't want a missing judge to brick the whole
            # pipeline). 2026-05-27: also audit_log the skip so the
            # operator dashboard's reviewer-skips panel surfaces the
            # misconfig as a recurring info row instead of letting it
            # vanish into Loki logs.
            logger.warning(
                "[deepeval_g_eval] judge model unresolvable, skipping rail: %s",
                e,
            )
            self._surface_reviewer_skip(
                "deepeval_g_eval",
                "judge_model unresolvable — fix deepeval_judge_model",
                {"exception_message": str(e)[:200]},
            )
            return None
        if self.settings:
            try:
                raw = await self.settings.get("deepeval_threshold_g_eval")
                if raw is not None:
                    threshold = float(raw)
            except (TypeError, ValueError) as exc:
                # poindexter#455 — bad value in DB; log it so the operator
                # can fix the row instead of wondering why the threshold
                # silently stayed at the default.
                logger.warning(
                    "[deepeval_g_eval] deepeval_threshold_g_eval=%r is not "
                    "numeric (%s) — using default %.3f",
                    raw, exc, threshold,
                )
            try:
                raw_c = await self.settings.get("deepeval_g_eval_criterion")
                if raw_c is not None and str(raw_c).strip():
                    criterion = str(raw_c).strip()
            except Exception as exc:
                logger.warning(
                    "[deepeval_g_eval] deepeval_g_eval_criterion read failed: "
                    "%s: %s — using default criterion",
                    type(exc).__name__, exc,
                )

        try:
            passed, score_unit, reason = await deepeval_rails.evaluate_g_eval(
                content,
                topic,
                criterion=criterion,
                judge_model=judge_model,
                threshold=threshold,
                # SiteConfig (sync .get), NOT the async settings_service:
                # deepeval_rails calls .get()/.get_bool() synchronously
                # throughout, and a coroutine here silently degrades
                # judge_json_mode_supported to its fallback (stack#3519).
                site_config=self._site_config,
                pool=self.pool,
            )
        except Exception as exc:
            self._surface_reviewer_failure("deepeval_g_eval", exc)
            return None

        if score_unit is None:
            # Did not measure (poindexter#876) — no review, not a fake 100.
            logger.warning(
                "[MULTI_QA] deepeval_g_eval did not measure (%s) — no review "
                "recorded", reason,
            )
            return None
        score_100 = round(float(score_unit) * 100.0, 1)
        return ReviewerResult(
            reviewer="deepeval_g_eval",
            approved=bool(passed),
            score=score_100,
            feedback=reason or "",
            provider="deepeval",
        )

    async def _check_deepeval_faithfulness(
        self, content: str, research_sources: str | None,
    ) -> ReviewerResult | None:
        """Run DeepEval's FaithfulnessMetric against the research bundle.

        Splits ``research_sources`` (the same corpus the writer was given)
        into paragraph-level snippets and asks the judge whether every
        claim in ``content`` is attributable to one of them. Returns
        ``None`` when the rail is disabled or there is no research
        corpus to ground against — the metric cannot run without context.
        """
        from poindexter.services.research_service import judge_evidence

        research_sources = judge_evidence(research_sources)
        try:
            from poindexter.services import deepeval_rails
        except ImportError as exc:
            self._surface_reviewer_skip(
                "deepeval_faithfulness",
                "services.deepeval_rails import failed — module missing",
                {"exception_type": type(exc).__name__},
            )
            return None
        try:
            if not deepeval_rails.is_enabled(self._site_config):
                self._surface_reviewer_skip(
                    "deepeval_faithfulness",
                    "deepeval_enabled=false (master rail flag off)",
                    skip_type=SKIP_TYPE_MASTER_FLAG_OFF,
                )
                return None
        except Exception as exc:
            self._surface_reviewer_skip(
                "deepeval_faithfulness",
                "is_enabled(site_config) raised — SiteConfig wrapper broken",
                {"exception_type": type(exc).__name__,
                 "exception_message": str(exc)[:200]},
            )
            return None

        if not research_sources or not research_sources.strip():
            # Nothing to ground against. The brand-fabrication rail
            # still catches the regex-detectable fabrications. 2026-05-27:
            # surface this as a skip event so the operator dashboard
            # can show the rail's actual run rate — until now this was
            # the dominant silent-skip path (the dev_diary niche never
            # populates research_sources, so faithfulness was effectively
            # off for half the pipeline without anyone noticing).
            self._surface_reviewer_skip(
                "deepeval_faithfulness",
                "research_sources empty — faithfulness needs a corpus "
                "to ground claims against",
                skip_type=SKIP_TYPE_CONDITIONAL,
            )
            return None

        threshold = 0.8
        try:
            judge_model = await deepeval_rails._resolve_judge_model(self._site_config)
        except ValueError as e:
            # See _check_deepeval_g_eval — same fail-loud-but-skip-rail
            # contract. The rail is advisory; a missing judge model is
            # a misconfig that should surface via WARNING log, not a
            # pipeline crash.
            logger.warning(
                "[deepeval_faithfulness] judge model unresolvable, "
                "skipping rail: %s", e,
            )
            self._surface_reviewer_skip(
                "deepeval_faithfulness",
                "judge_model unresolvable — fix deepeval_judge_model",
                {"exception_message": str(e)[:200]},
            )
            return None
        if self.settings:
            try:
                raw = await self.settings.get("deepeval_threshold_faithfulness")
                if raw is not None:
                    threshold = float(raw)
            except (TypeError, ValueError) as exc:
                # poindexter#455 — symmetric to the g_eval threshold read
                # above. Bad value in DB; surface it so the operator can
                # fix the row instead of wondering why the threshold
                # silently stayed at the default.
                logger.warning(
                    "[deepeval_faithfulness] deepeval_threshold_faithfulness=%r "
                    "is not numeric (%s) — using default %.3f",
                    raw, exc, threshold,
                )

        # Paragraph-level chunks keep the metric's per-claim attribution
        # tractable (a single 5KB blob makes the judge punt).
        chunks = [
            p.strip() for p in research_sources.split("\n\n") if p.strip()
        ]
        if not chunks:
            self._surface_reviewer_skip(
                "deepeval_faithfulness",
                "research_sources contained no non-empty paragraph chunks",
                skip_type=SKIP_TYPE_CONDITIONAL,
            )
            return None

        try:
            passed, score_unit, reason = await deepeval_rails.evaluate_faithfulness(
                content,
                chunks,
                judge_model=judge_model,
                threshold=threshold,
                # SiteConfig (sync .get), NOT the async settings_service:
                # deepeval_rails calls .get()/.get_bool() synchronously
                # throughout, and a coroutine here silently degrades
                # judge_json_mode_supported to its fallback (stack#3519).
                site_config=self._site_config,
                pool=self.pool,
            )
        except Exception as exc:
            self._surface_reviewer_failure("deepeval_faithfulness", exc)
            return None

        if score_unit is None:
            # Did not measure (poindexter#876) — no review, not a fake 100.
            # Includes the benign "no-context" case: without retrieval context
            # the metric genuinely cannot run, so it is absent rather than
            # perfect.
            logger.warning(
                "[MULTI_QA] deepeval_faithfulness did not measure (%s) — no "
                "review recorded", reason,
            )
            return None
        score_100 = round(float(score_unit) * 100.0, 1)
        return ReviewerResult(
            reviewer="deepeval_faithfulness",
            approved=bool(passed),
            score=score_100,
            feedback=reason or "",
            provider="deepeval",
        )

    async def _check_guardrails_brand(
        self, content: str,
    ) -> ReviewerResult | None:
        """Run the native brand-fabrication rail.

        Parallel signal to ``_check_deepeval_brand`` — same patterns
        but a separate, dependency-free reimplementation (the
        ``guardrails-ai`` framework was dropped after CVE-2026-45758;
        ``services/guardrails_rails`` now owns the logic natively). The
        two agreeing/disagreeing on a draft is itself a learnable signal
        (correlation drift = one of the rail wrappers has a bug).

        Returns ``None`` when the rail is globally disabled via
        ``app_settings.guardrails_enabled=false``. Pure-CPU regex
        matching, so we wrap in ``asyncio.to_thread`` only as a
        defensive measure — the call typically returns in <1ms.
        """
        from poindexter.services import guardrails_rails
        try:
            if not guardrails_rails.is_enabled(self._site_config):
                self._surface_reviewer_skip(
                    "guardrails_brand",
                    "guardrails_enabled=false (master rail flag off)",
                    skip_type=SKIP_TYPE_MASTER_FLAG_OFF,
                )
                return None
        except Exception as exc:
            self._surface_reviewer_skip(
                "guardrails_brand",
                "is_enabled(site_config) raised — SiteConfig wrapper broken",
                {"exception_type": type(exc).__name__,
                 "exception_message": str(exc)[:200]},
            )
            return None

        try:
            ok, reason = await asyncio.to_thread(
                guardrails_rails.run_brand_guard, content,
            )
        except Exception as exc:
            self._surface_reviewer_failure("guardrails_brand", exc)
            return None

        return ReviewerResult(
            reviewer="guardrails_brand",
            approved=bool(ok),
            score=100.0 if ok else 0.0,
            feedback=(reason or "")[:300] if not ok else "no fabrication",
            provider="guardrails",
        )

    async def _check_ragas_eval(
        self, content: str, topic: str, research_sources: str | None,
    ) -> ReviewerResult | None:
        """Run Ragas faithfulness + answer_relevancy + context_precision.

        Single ReviewerResult averages the three sub-scores; the
        feedback string carries the per-metric breakdown so operators
        can correlate trends.

        Default-off (``ragas_enabled=false``) because each call costs
        ~6K judge-model tokens. When enabled, runs on every QA pass —
        operators with a tighter budget should sample (mark the qa_gate
        as ``required_to_pass=false`` and intercept with a lower-cost
        reviewer first, or only enable on auto-publish candidates).

        Returns ``None`` when:
        - ragas_enabled=false
        - research_sources is empty (Ragas needs context to evaluate)
        - the ragas import chain is broken (surfaced as a misconfig skip
          naming the dependency incompat — poindexter#839)
        - Ragas itself errors (judge unreachable, etc — surfaced as a
          qa_reviewer_failure)
        """
        from poindexter.services.research_service import judge_evidence

        research_sources = judge_evidence(research_sources)
        try:
            from poindexter.services import ragas_eval
        except ImportError as exc:
            self._surface_reviewer_skip(
                "ragas_eval",
                "services.ragas_eval import failed — module missing",
                {"exception_type": type(exc).__name__},
            )
            return None
        try:
            if not ragas_eval.is_enabled(self._site_config):
                self._surface_reviewer_skip(
                    "ragas_eval",
                    "ragas_enabled=false (master rail flag off — opt-in "
                    "because each call costs ~6K judge tokens)",
                    skip_type=SKIP_TYPE_MASTER_FLAG_OFF,
                )
                return None
        except Exception as exc:
            self._surface_reviewer_skip(
                "ragas_eval",
                "is_enabled(site_config) raised — SiteConfig wrapper broken",
                {"exception_type": type(exc).__name__,
                 "exception_message": str(exc)[:200]},
            )
            return None

        if not research_sources or not research_sources.strip():
            self._surface_reviewer_skip(
                "ragas_eval",
                "research_sources empty — Ragas needs a corpus to "
                "compute faithfulness + context_precision",
                skip_type=SKIP_TYPE_CONDITIONAL,
            )
            return None

        chunks = [
            p.strip() for p in research_sources.split("\n\n") if p.strip()
        ]
        if not chunks:
            self._surface_reviewer_skip(
                "ragas_eval",
                "research_sources contained no non-empty paragraph chunks",
                skip_type=SKIP_TYPE_CONDITIONAL,
            )
            return None

        try:
            scores = await ragas_eval.evaluate_sample(
                topic=topic,
                generated_content=content,
                retrieved_contexts=chunks,
                site_config=self._site_config,
                pool=self.pool,
            )
        except ImportError as exc:
            # poindexter#839: ragas 0.4.3 + langchain-community 0.4.2 broke
            # the ragas import chain for 12 days and the failure surfaced as
            # the misleading all-sentinel "judge or embedding backend likely
            # unreachable" skip. Name the true cause; the default misconfig
            # skip_type keeps it counting toward the QaRailFullySkipped
            # ratio so a dead import chain pages instead of idling as noise.
            self._surface_reviewer_skip(
                "ragas_eval",
                f"ragas import broken (dependency incompat): {str(exc)[:200]}",
            )
            return None
        except Exception as exc:
            self._surface_reviewer_failure("ragas_eval", exc)
            return None

        # Drop any -1.0 sentinels (per-metric Ragas failure) before
        # averaging — averaging in a sentinel would slam the result
        # to 0 and surface as a hard veto.
        valid = {k: v for k, v in scores.items() if v >= 0}
        if not valid:
            # All three Ragas sub-metrics returned -1.0 — typically
            # means the judge model was unreachable or the embedding
            # backend failed. ragas_eval already logs a WARNING with
            # the exc; surface the skip event so the dashboard panel
            # shows the rate.
            self._surface_reviewer_skip(
                "ragas_eval",
                "all Ragas sub-metrics returned -1.0 — judge or "
                "embedding backend likely unreachable",
            )
            return None

        avg = sum(valid.values()) / len(valid)
        score_100 = round(float(avg) * 100.0, 1)
        breakdown = ", ".join(
            f"{k}={v:.2f}" for k, v in sorted(valid.items())
        )
        if "faithfulness" not in scores:
            # Deliberately skipped on a long draft (it would overflow the
            # judge window) — say so, so the absence doesn't read as a gap.
            breakdown += "; faithfulness skipped (draft over ragas_faithfulness_max_draft_chars)"
        return ReviewerResult(
            reviewer="ragas_eval",
            approved=avg >= 0.6,  # Ragas threshold; configurable downstream
            score=score_100,
            feedback=breakdown,
            provider="ragas",
        )

    async def _check_guardrails_competitor(
        self, content: str,
    ) -> ReviewerResult | None:
        """Run the native competitor-mention rail.

        Reads the competitor list from
        ``app_settings.guardrails_competitor_list`` (CSV). Empty list →
        skip entirely (no operator-configured list, no enforcement).

        This is a real brand-protection gap that DeepEval's content
        rails don't cover — accidental mentions of named competitors
        in branded posts. Operator seeds the list once; every post
        thereafter gets the check for free. Dependency-free word-boundary
        regex (the ``guardrails-ai`` wrapper was dropped after
        CVE-2026-45758; ``services/guardrails_rails`` owns it natively).
        """
        from poindexter.services import guardrails_rails
        try:
            if not guardrails_rails.is_enabled(self._site_config):
                self._surface_reviewer_skip(
                    "guardrails_competitor",
                    "guardrails_enabled=false (master rail flag off)",
                    skip_type=SKIP_TYPE_MASTER_FLAG_OFF,
                )
                return None
        except Exception as exc:
            self._surface_reviewer_skip(
                "guardrails_competitor",
                "is_enabled(site_config) raised — SiteConfig wrapper broken",
                {"exception_type": type(exc).__name__,
                 "exception_message": str(exc)[:200]},
            )
            return None

        competitors = guardrails_rails._resolve_competitors(self._site_config)
        if not competitors:
            # No list configured — no enforcement (matches the rail's
            # own behavior, but skip the thread hop entirely). 2026-05-27:
            # surface the skip so the operator notices they haven't
            # seeded `guardrails_competitor_list` yet — the rail is
            # effectively dormant until they do.
            self._surface_reviewer_skip(
                "guardrails_competitor",
                "guardrails_competitor_list empty — no competitors to "
                "enforce against. Seed the CSV in app_settings to enable.",
                skip_type=SKIP_TYPE_CONDITIONAL,
            )
            return None

        try:
            ok, reason = await asyncio.to_thread(
                guardrails_rails.run_competitor_guard, content, competitors,
            )
        except Exception as exc:
            self._surface_reviewer_failure("guardrails_competitor", exc)
            return None

        return ReviewerResult(
            reviewer="guardrails_competitor",
            approved=bool(ok),
            score=100.0 if ok else 0.0,
            feedback=(reason or "")[:300] if not ok else "no competitor mentions",
            provider="guardrails",
        )

    async def _check_citations(self, content: str) -> ReviewerResult | None:
        """Verify every external URL cited in ``content`` resolves + enforce
        a minimum-citation floor. Part of Phase 6 / GH#54 source-verified
        pipeline. Returns a ReviewerResult with approval=False if dead-link
        ratio exceeds ``qa_citation_max_dead_ratio`` (default 0.30) or the
        citation count is below ``qa_citation_min_count`` (default 0, i.e.
        disabled unless an operator opts in). Returns None when the feature
        is flagged off entirely via ``qa_citation_verify_enabled=false``.

        All behaviors are DB-configurable per the project's app_settings
        pattern — operators can soften the gate per-niche if a niche has
        fewer natural citation targets.
        """
        # Feature flag — default on.
        enabled = True
        if self.settings:
            val = await self.settings.get("qa_citation_verify_enabled")
            if val is not None:
                enabled = str(val).lower() not in ("false", "0", "no")
        if not enabled:
            return None

        max_dead_ratio = 0.30
        min_count = 0
        timeout_s = 8.0
        concurrency = 5
        site_url = None
        if self.settings:
            # poindexter#455 — bad values in DB used to be silently
            # swallowed here, so an operator typo (e.g. trailing comma)
            # would leave the citation gate running at the default
            # threshold without any signal in the logs. Symmetric to the
            # deepeval_threshold_g_eval / _faithfulness reads.
            try:
                raw = await self.settings.get("qa_citation_max_dead_ratio")
                if raw is not None:
                    max_dead_ratio = float(raw)
            except (TypeError, ValueError) as exc:
                logger.warning(
                    "[citations] qa_citation_max_dead_ratio=%r is not "
                    "numeric (%s) — using default %.3f",
                    raw, exc, max_dead_ratio,
                )
            try:
                raw = await self.settings.get("qa_citation_min_count")
                if raw is not None:
                    min_count = int(raw)
            except (TypeError, ValueError) as exc:
                logger.warning(
                    "[citations] qa_citation_min_count=%r is not an "
                    "integer (%s) — using default %d",
                    raw, exc, min_count,
                )
            try:
                raw = await self.settings.get("qa_citation_timeout_seconds")
                if raw is not None:
                    timeout_s = float(raw)
            except (TypeError, ValueError) as exc:
                logger.warning(
                    "[citations] qa_citation_timeout_seconds=%r is not "
                    "numeric (%s) — using default %.3f",
                    raw, exc, timeout_s,
                )
            site_url = await self.settings.get("site_url") or None

        try:
            from poindexter.services.citation_verifier import (
                CitationVerifier,
                verdict_from_report,
            )
            report = await CitationVerifier(
                site_config=self._site_config
            ).verify_citations(
                content,
                site_url=site_url,
                timeout_s=timeout_s,
                concurrency=concurrency,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "[MULTI_QA] citation_verifier raised (non-fatal): %s", exc,
            )
            return None

        passed, reason = await verdict_from_report(
            report, max_dead_ratio=max_dead_ratio, min_citations=min_count,
        )
        # Score: 100 when alive + >=min, linearly scaled down with dead ratio.
        # Skip (None → neutral score=85) when there were no external URLs
        # and min_count=0 — a citation-free post isn't penalized if the
        # operator didn't require citations.
        if report.unique_urls == 0:
            if min_count == 0:
                # poindexter#1051: the rail RAN and had nothing to verify, which
                # is a pass. Returning None here read as ABSENCE to the
                # aggregate's required-gate guard, which vetoed clean drafts
                # with "missing_required:citation_verifier" — a data post with
                # no external URLs sat in awaiting_approval for five days
                # carrying a reject verdict and a 95 score. Scoreless, so the
                # honest pass cannot inflate the mean either.
                logger.info(
                    "[MULTI_QA] citation_verifier: N/A (no external URLs, "
                    "qa_citation_min_count=0)",
                )
                return ReviewerResult(
                    reviewer="citation_verifier",
                    approved=True,
                    score=0.0,
                    feedback=(
                        "No external citations to verify, and "
                        "qa_citation_min_count=0 requires none."
                    ),
                    provider="http_head",
                    not_applicable=True,
                )
            score = 0.0
        else:
            score = max(0.0, 100.0 * (1.0 - report.dead_ratio))
        logger.info(
            "[MULTI_QA] citation_verifier: %s (%d urls, %d dead, %.0f%% alive)",
            "PASS" if passed else "FAIL",
            report.unique_urls, len(report.dead),
            100.0 * (1.0 - report.dead_ratio),
        )
        return ReviewerResult(
            reviewer="citation_verifier",
            approved=passed,
            score=float(score),
            feedback=reason,
            provider="http_head",
        )

    def _review_window_chars(self) -> int:
        """How much of an article a judge is shown (``qa_review_content_max_chars``)."""
        if self._platform is None:
            return 24000
        return self._platform.config.get_int("qa_review_content_max_chars", 24000)

    def _article_for_judge(self, content: str) -> str:
        """The article as a gate's judge sees it: whole, unless it is very long.

        A judge asked what an article lacks must see all of it. Topic delivery
        read ``content[:6000]`` and consistency ``content[:10000]`` until
        2026-12-26. Replaying 14 topic-delivery vetoes with the whole article
        overturned 5, among them two "Top 12" lists it had called four items
        long, and no passing article got worse.
        """
        return build_review_excerpt(content, self._review_window_chars())[0]

    async def _check_topic_delivery(
        self, topic: str, content: str
    ) -> ReviewerResult | None:
        """Gate: does the content deliver what the topic promised?

        Catches bait-and-switch titles (e.g. "11 indie hackers" with no
        hackers named in the body). Returns None if Ollama is unavailable.
        """
        if not topic or not topic.strip():
            # poindexter#1051 — same shape as citation_verifier above: no topic
            # means nothing to check delivery AGAINST, which is a pass, not the
            # absence that the required-gate guard turns into a veto.
            return ReviewerResult(
                reviewer="topic_delivery",
                approved=True,
                score=0.0,
                feedback="No topic recorded for this task — nothing to check delivery against.",
                provider="ollama",
                not_applicable=True,
            )
        article = self._article_for_judge(content)
        prompt = get_prompt_manager().get_prompt(
            "qa.topic_delivery",
            topic=topic.strip(),
            content=article,
            # Packs written before 2026-12-26 name the article ``{opening}``.
            opening=article,
        )
        return await self._run_gate_prompt(
            prompt, reviewer_name="topic_delivery", pass_key="delivers"
        )

    async def _check_internal_consistency(
        self, content: str
    ) -> ReviewerResult | None:
        """Gate: does the article contradict itself across sections?

        Catches cases where section 1 says "no React" and section 3 says
        "use Next.js" without acknowledging the switch. Returns None if
        Ollama is unavailable.
        """
        if not content or not content.strip():
            return None
        prompt = get_prompt_manager().get_prompt(
            "qa.consistency", content=self._article_for_judge(content),
        )
        return await self._run_gate_prompt(
            prompt, reviewer_name="internal_consistency", pass_key="consistent"
        )

    async def _maybe_bump_vision_thinking_budget(self, model: str, base: int) -> int:
        """Raise the vision output-token budget for thinking vision models.

        qwen3-vl (and kin) emit a long ``<think>`` trace that shares the
        ``num_predict`` budget with the JSON scores. At the 1024 base the trace
        exhausts the budget before the scores are emitted, so
        ``_check_image_relevance`` / ``_check_rendered_preview`` return ``None``
        and ``qa.vision`` falsely pages "vision model unavailable" — even though
        the model ran fine (it acquired the GPU and spent thousands of tokens;
        vision_scorer_unavailable RCA 2026-07-12). Mirror the text critic's
        thinking-aware budget: a thinking vision model gets at least
        ``qa_vision_thinking_num_predict`` (default 8000) output tokens.
        Non-thinking vision models keep ``base``; an already-larger ``base`` is
        never lowered (``max``).
        """
        from poindexter.services.llm_providers.thinking_models import (
            is_thinking_model,
            resolve_thinking_substrings,
        )

        if not is_thinking_model(
            model, substrings=resolve_thinking_substrings(self._site_config)
        ):
            return base
        thinking = 8000
        if self.settings:
            try:
                thinking = int(
                    await self.settings.get("qa_vision_thinking_num_predict") or 8000
                )
            except Exception as exc:  # noqa: BLE001 — degrade to default, never raise
                logger.warning(
                    "[multi_model_qa] qa_vision_thinking_num_predict read failed "
                    "(%s: %s) — using default %d",
                    type(exc).__name__, exc, thinking,
                )
        return max(base, thinking)

    async def _vision_complete(
        self,
        *,
        prompt: str,
        images_b64: list[str],
        model: str,
        num_predict: int,
        phase: str,
        mime: str = "image/jpeg",
        timeout_s: float = 150.0,
    ) -> str | None:
        """Run one multimodal vision call through the LiteLLM dispatcher.

        Routes the vision rail through the SAME ``dispatch_complete`` path as
        every other LLM call, so it lands in ``cost_logs`` + Langfuse and picks
        up the per-model ``model_api_base_overrides`` (the GPU-pinned instance)
        for free — no bespoke httpx/URL plumbing. Images are passed as
        OpenAI-multimodal ``image_url`` data URIs; LiteLLM translates them to
        Ollama's native ``images`` array. A single-image call goes out on the
        model's own ``ollama/`` route (``/api/generate``). Several images in one
        message would NOT all arrive there or on ``/api/chat``: Ollama 0.32.1 drops
        every second one, silently, so ``LiteLLMProvider`` sends a multi-image call
        one image per message over ``/api/chat`` (``route_multi_image_for_ollama``;
        the pin is still looked up under ``model``). Callers may pass as many
        images as the judge's context holds, in page order; the rendered-preview
        leg passes up to ``qa_preview_max_tiles``. Neither route needs an
        explicit ``think`` flag for qwen3-vl (verified).
        ``dispatch_complete`` additionally holds the
        reentrant ``gpu.lock("ollama")``, serialising the call against writer /
        media renders — the eviction the #2075 GPU pin was chasing.

        Goes through the ``platform.dispatch`` capability seam (Seam 1, #667) —
        NOT a direct ``services`` import — so content stays on the right side of
        the module-purity boundary, matching ``media_qa`` / ``ai_content_generator``.

        Returns the response text, or ``None`` on any failure (fail-soft — a
        vision-QA infra miss must never block a pipeline run).
        """
        if self.pool is None or self._platform is None:
            # Shippable (WARNING, not DEBUG): if we reached a vision dispatch the
            # caller already decided to score real images, so a missing dispatch
            # handle is operator-actionable — and the old DEBUG line never
            # reached Loki, which made this exact failure invisible and let the
            # atom mis-page it as "vision model unavailable"
            # (vision_scorer_unavailable RCA 2026-07-12). Name the absent handle
            # so the page's "check [VISION_QA] logs" lands on a specific cause.
            missing = "pool" if self.pool is None else "platform"
            logger.warning(
                "[VISION_QA] cannot dispatch vision call for phase=%s: %s handle "
                "is None (dispatch seam not threaded to this run)",
                phase, missing,
            )
            return None

        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        for b64 in images_b64:
            content.append({
                "type": "image_url",
                "image_url": {"url": f"data:{mime};base64,{b64}"},
            })
        messages = [{"role": "user", "content": content}]
        try:
            completion = await self._platform.dispatch.complete(
                pool=self.pool, messages=messages, model=model,
                tier="standard", phase=phase,
                temperature=0.2, max_tokens=num_predict, timeout_s=timeout_s,
            )
        except Exception as exc:  # noqa: BLE001 — vision QA is fail-soft
            logger.warning(
                "[VISION_QA] dispatch vision call failed (non-critical): %s", exc,
            )
            return None
        return (getattr(completion, "text", "") or "").strip()

    @observe(as_type="generation", name="multi_model_qa._check_image_relevance")
    async def _check_image_relevance(
        self, title: str, topic: str, content: str,
        featured_image_url: str | None = None,
    ) -> ReviewerResult | None:
        """Gate: do the images actually match what the article is about?

        Extracts up to N image URLs — the featured/hero image (when supplied)
        plus the inline images from the content — downloads them, and asks
        a vision-capable Ollama model (qwen3-vl:30b-a3b-instruct by default) whether each
        image is relevant to the content and topic. The featured image leads the
        set so it always survives the ``qa_vision_max_images`` cap. Returns
        None when disabled (default), when no images are present, or when
        the vision model is unavailable.

        Text coverage per image comes from ``_resolve_text_coverage``: MEASURED
        by the shared OCR scanner for kinds where text is forbidden, the judge's
        estimate when that scan is unavailable, and exempt (no penalty) for
        kinds whose text is their content.

        The model returns TWO numbers per image: a relevance score, and the
        share of the frame covered by rendered text. Text is always a defect
        here (the generator is told to draw none), so the coverage estimate is
        converted to a proportional deduction by ``text_coverage_penalty`` and
        subtracted from that image's relevance score before the average decides
        pass/fail. Without it the rail credited garbled headlines as evidence of
        good composition — see that function's comment.

        Settings:
            qa_vision_check_enabled    — default "false" (opt-in; vision
                                         inference is ~10s per image)
            qa_vision_model            — default "qwen3-vl:30b-a3b-instruct"
            qa_vision_max_images       — default 3
            qa_vision_pass_threshold   — default 60 (min per-image score
                                         the gate considers "relevant")
            qa_vision_text_penalty_max — default 60 (points subtracted when
                                         rendered text dominates the frame)
            qa_vision_text_ignore_coverage_pct
                                       — default 5 (text at or below this
                                         share of the frame is a negligible
                                         artifact; no penalty)
            qa_vision_text_full_penalty_pct
                                       — default 40 (at or above this share
                                         the full penalty applies)
        """
        import base64

        # Feature flag
        enabled = False
        # poindexter#716 — no hardcoded fallback; qa_vision_model is seeded in
        # settings_defaults.py so the DB always has a value. Empty means the
        # operator deliberately cleared the key — treat as "no model".
        model = ""
        max_images = 3
        pass_threshold = _VISION_PASS_THRESHOLD_DEFAULT
        # qwen3-vl emits a long <think> trace even with think=False, and that
        # trace shares the num_predict budget with the JSON answer — at 400 the
        # JSON was getting truncated ('{"scores":[30],...,"overall":' cut off)
        # or the content came back empty, so the rail returned None on perfectly
        # good images (#563). 1024 leaves room for thinking + the small JSON;
        # tunable per vision model via qa_vision_num_predict.
        num_predict = 1024
        # Rendered-text penalty knobs — see text_coverage_penalty() for why a
        # relevance-only verdict credits gibberish headlines as "the title".
        text_penalty_max = float(_TEXT_PENALTY_MAX_DEFAULT)
        text_ignore_pct = float(_TEXT_IGNORE_COVERAGE_DEFAULT)
        text_full_pct = float(_TEXT_FULL_PENALTY_COVERAGE_DEFAULT)
        if self.settings:
            try:
                enabled = str(
                    await self.settings.get("qa_vision_check_enabled") or "false"
                ).lower() == "true"
                model = (
                    await self.settings.get("qa_vision_model") or ""
                )
                # bare-model: logged as extra["model"] below (identity)
                model = model.removeprefix("ollama/")
                max_images = int(
                    await self.settings.get("qa_vision_max_images") or 3
                )
                # Explicit blank-check, not `or 60`: a deliberately configured
                # 0 ("pass anything relevant at all") must survive the read.
                pass_threshold = int(_float_setting(
                    await self.settings.get("qa_vision_pass_threshold"),
                    _VISION_PASS_THRESHOLD_DEFAULT,
                ))
                num_predict = int(
                    await self.settings.get("qa_vision_num_predict") or 1024
                )
                # NB: `or default` would silently turn an operator's
                # deliberate 0 into the default, and 0 is meaningful on all
                # three of these ("penalise any text at all", "never penalise").
                # Only an unset/blank key falls back.
                text_penalty_max = _float_setting(
                    await self.settings.get("qa_vision_text_penalty_max"),
                    _TEXT_PENALTY_MAX_DEFAULT,
                )
                text_ignore_pct = _float_setting(
                    await self.settings.get("qa_vision_text_ignore_coverage_pct"),
                    _TEXT_IGNORE_COVERAGE_DEFAULT,
                )
                text_full_pct = _float_setting(
                    await self.settings.get("qa_vision_text_full_penalty_pct"),
                    _TEXT_FULL_PENALTY_COVERAGE_DEFAULT,
                )
            except Exception as exc:
                # poindexter#455 — used to silently swallow this. If
                # qa_vision_check_enabled was set to true in DB but the
                # read raised, vision QA was disabled with no signal.
                # Now log loud so the operator knows their config-read
                # is broken; values stay at their safe defaults.
                logger.warning(
                    "[multi_model_qa] qa_vision config read failed: %s: %s — "
                    "vision check stays disabled with defaults "
                    "(model=%s, max_images=%d, pass_threshold=%d)",
                    type(exc).__name__, exc, model, max_images, pass_threshold,
                )

        if not enabled:
            return None
        if not model:
            # poindexter#716: no vision model configured (qa_vision_model unset)
            # — skip silently rather than sending a request with an empty model.
            logger.debug("[multi_model_qa] qa_vision_model not set; vision check skipped")
            return None
        if not content or not content.strip():
            return None

        # Featured/hero image (leads) + inline markdown / HTML images
        # (shared extractor — keeps qa.vision's "were there images?" check in
        # lockstep). Cap at max_images so a 10-image article doesn't blow up
        # inference budget; the hero leads so the cap never drops it.
        urls = _images_to_score(content, featured_image_url, max_images)
        if not urls:
            return None

        try:
            import httpx
        except Exception:  # silent-ok: httpx optional-import guard — vision QA degrades to skip
            return None

        # Download each image and base64-encode it for the Ollama chat API.
        encoded_images: list[tuple[str, str]] = []
        # The same normalized bytes, positionally aligned, for the OCR scan.
        image_bytes: list[bytes] = []

        async def _download_loop(client: "httpx.AsyncClient") -> None:
            for url in urls:
                try:
                    # storage_provider=local images are read from the local
                    # folder: their browser-facing URL doesn't reach the worker
                    # from inside the flow container.
                    img_bytes = (
                        await read_local_object(url, self._site_config)
                        if self._site_config is not None
                        else None
                    )
                    if img_bytes is None:
                        resp = await client.get(
                            url, timeout=httpx.Timeout(15.0, connect=5.0),
                        )
                        if resp.status_code != 200:
                            continue
                        img_bytes = resp.content
                    if not img_bytes or len(img_bytes) > 8 * 1024 * 1024:
                        continue  # skip empty or oversized (>8MB)
                    # The vision model can't decode WebP (the image-gen->R2 inline
                    # image format); convert to JPEG so it actually sees the
                    # image instead of returning an empty/"no image" verdict
                    # (Glad-Labs/poindexter#563).
                    img_bytes = _normalize_image_for_vision(img_bytes)
                    encoded_images.append(
                        (url, base64.b64encode(img_bytes).decode("ascii"))
                    )
                    image_bytes.append(img_bytes)
                except Exception as e:
                    logger.warning(
                        "[VISION_QA] image download failed for %s: %s",
                        url[:60], e,
                    )

        try:
            if http_client is not None:
                await _download_loop(http_client)
            else:
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(15.0, connect=5.0)
                ) as client:
                    await _download_loop(client)
        except Exception as e:
            logger.warning("[VISION_QA] image download client error: %s", e)
            return None

        if not encoded_images:
            logger.warning(
                "[VISION_QA] no images could be fetched/decoded from %d url(s) "
                "— no image-relevance verdict", len(urls),
            )
            return None

        # Build a context snippet from the content (first ~1500 chars + title).
        content_snippet = content[:1500]
        prompt = get_prompt_manager().get_prompt(
            "qa.vision_image_relevance",
            title=title,
            topic=topic,
            content_snippet=content_snippet,
        )

        # One vision call PER IMAGE via the LiteLLM dispatcher (images are
        # already normalized to JPEG above). It used to be one message carrying
        # every image, with scores[i] / reasons[i] / text_coverage[i] mapped back
        # by position — but the judge does not reliably keep image order: the
        # featured image received a reason describing the first inline image and
        # a 30 it didn't earn (poindexter#1078). A call per image makes the
        # mapping impossible to get wrong; at qa_vision_max_images (3) on the
        # instruct judge that is a few seconds more per post. The per-image
        # answers are reassembled into the arrays the code below already reads.
        # qwen3-vl's <think> trace shares num_predict with the JSON scores;
        # give thinking vision models a larger budget so the scores survive
        # instead of being truncated into a false "unavailable" (RCA 2026-07-12).
        num_predict = await self._maybe_bump_vision_thinking_budget(model, num_predict)
        per_image: list[dict[str, Any] | None] = []
        for _url, b64 in encoded_images:
            text = await self._vision_complete(
                prompt=prompt,
                images_b64=[b64],
                model=model,
                num_predict=num_predict,
                phase="qa_vision_image_relevance",
                mime="image/jpeg",
            )
            per_image.append(_parse_vision_relevance_json(text) if text else None)
        if not any(per_image):
            logger.warning(
                "[VISION_QA] vision model returned no usable verdict for any of "
                "%d image(s) — no image-relevance verdict (see the dispatch "
                "warning above for the underlying cause)", len(encoded_images),
            )
            return None
        parsed = _merge_per_image_verdicts(per_image)

        scores_list = parsed.get("scores") or []
        reasons_list = parsed.get("reasons") or []
        coverage_list = parsed.get("text_coverage")
        overall = parsed.get("overall")
        if not isinstance(scores_list, list) or not scores_list:
            logger.warning(
                "[VISION_QA] vision response parsed but had no usable 'scores' "
                "array (keys=%s) — no verdict", sorted(parsed.keys()),
            )
            return None
        # Keep the ORIGINAL index alongside each score: text_coverage[i] and
        # reasons[i] are positional, so dropping a non-numeric entry without
        # remembering where it was would silently shift every later image's
        # penalty onto the wrong picture.
        scored: list[tuple[int, float]] = []
        for i, s in enumerate(scores_list):
            if isinstance(s, bool) or not isinstance(s, (int, float)):
                continue
            scored.append((i, float(s)))
        if not scored:
            logger.warning(
                "[VISION_QA] vision 'scores' array held no numeric values "
                "(%r) — no verdict", scores_list,
            )
            return None

        # Rendered-text deduction. The judge scores SUBJECT relevance and is
        # blind to text garbage — it has credited a nonsense headline as "its
        # title" and scored the image 95 (task 243f3123, 2026-09-23). Text in a
        # generated illustration is unintended by construction (the negative
        # prompt bans it), so any coverage deducts, proportionally to how much
        # of the frame it eats.
        if (
            not isinstance(coverage_list, list)
            and len(scored) == 1
            and normalize_text_coverage(coverage_list) is not None
        ):
            # A single-image post often comes back with a bare number instead
            # of a one-element array. Unambiguous, so accept it rather than
            # discarding the signal and paging about a missing array. Only a
            # READABLE scalar counts — an unusable one leaves the signal absent
            # so the finding still fires.
            coverage_list = [coverage_list]
        have_coverage_signal = isinstance(coverage_list, list) and bool(coverage_list)
        penalties: dict[int, float] = {}
        coverages: dict[int, float | None] = {}
        coverage_sources: dict[int, str] = {}
        needs_judged: list[int] = []
        # Shared across this call's images: once the scanner is known down,
        # the remaining images skip straight to the judge's estimate instead
        # of each burning the scan's full retry budget.
        scan_state: dict[str, Any] = {}
        for i, _raw in scored:
            judged = (
                coverage_list[i]
                if have_coverage_signal and i < len(coverage_list)
                else None
            )
            url_i = encoded_images[i][0] if i < len(encoded_images) else ""
            bytes_i = image_bytes[i] if i < len(image_bytes) else None
            cov, source = await self._resolve_text_coverage(
                url_i, bytes_i, judged, scan_state=scan_state,
            )
            coverage_sources[i] = source
            if source == _COVERAGE_JUDGED:
                needs_judged.append(i)
            coverages[i] = normalize_text_coverage(cov)
            penalties[i] = text_coverage_penalty(
                cov,
                max_penalty=text_penalty_max,
                ignore_pct=text_ignore_pct,
                full_pct=text_full_pct,
            )
        if not have_coverage_signal and needs_judged:
            # The prompt asks for this array. Its absence, for an image the
            # OCR scan could not measure, means that image is scored
            # relevance-only — the exact blind spot this deduction exists to
            # close — and nothing downstream would ever say so. Page it rather
            # than let the signal go dark behind a green 95.
            logger.warning(
                "[VISION_QA] vision response carried no 'text_coverage' array "
                "(keys=%s, model=%s) — scoring relevance only; rendered-text "
                "garbage will NOT be penalised on this run",
                sorted(parsed.keys()), model,
            )
            try:
                from poindexter.utils.findings import emit_finding

                emit_finding(
                    source="multi_model_qa",
                    kind="vision_text_signal_missing",
                    title=(
                        f"qa.vision: {model} returned no text_coverage — "
                        "rendered-text penalty is inert"
                    ),
                    body=(
                        "The qa.vision_image_relevance response parsed but had no "
                        f"'text_coverage' array (keys={sorted(parsed.keys())}). The "
                        "image-relevance rail is scoring subject relevance only, so "
                        "an image whose frame is dominated by gibberish lettering "
                        "can score in the 90s again. Check that the "
                        "qa.vision_image_relevance prompt still asks for "
                        "text_coverage (SKILL.md pack, or a Langfuse override if "
                        f"langfuse_prompt_overrides_enabled is on) and that {model} "
                        "can follow it."
                    ),
                    severity="warn",
                    dedup_key=f"vision_text_signal_missing:{model}",
                    extra={"surface": "qa_vision", "model": model},
                )
            except Exception as exc:  # noqa: BLE001 — finding emission must not gate QA
                logger.warning("[VISION_QA] finding emission failed: %s", exc)

        penalized = [max(0.0, raw - penalties[i]) for i, raw in scored]
        avg_score = sum(penalized) / len(penalized)
        if overall is None or isinstance(overall, bool) or not isinstance(overall, (int, float)):
            overall = avg_score
        elif any(p > 0 for p in penalties.values()):
            # The model's own `overall` was formed from the same text-blind
            # reading as the per-image scores, so it must not be allowed to
            # carry a penalised image back over the line. Text can only lower
            # the number; a model that was already harsher keeps its verdict.
            overall = min(float(overall), avg_score)
        overall = float(overall)

        # Build feedback with per-image detail (urls get truncated)
        parts: list[str] = []
        for i, (url, _b64) in enumerate(encoded_images):
            s = scores_list[i] if i < len(scores_list) else "?"
            r = reasons_list[i] if i < len(reasons_list) else ""
            pen = penalties.get(i, 0.0)
            pen_note = ""
            if pen > 0:
                pen_note = (
                    f" (-{pen:.0f} text {coverages.get(i) or 0:.0f}% of frame, "
                    f"{coverage_sources.get(i, _COVERAGE_JUDGED)})"
                )
            parts.append(f"[{s}]{pen_note} {url[-40:]}: {str(r)[:80]}")
        feedback = f"Vision QA avg={avg_score:.0f}, overall={overall:.0f}. " + "; ".join(parts[:3])

        # Approval: the text-penalised average per-image score must clear the
        # threshold.
        passed = avg_score >= pass_threshold

        return ReviewerResult(
            reviewer="image_relevance",
            approved=passed,
            score=overall,
            feedback=feedback[:500],
            provider="vision_gate",
        )

    async def _resolve_text_coverage(
        self, url: str, image: bytes | None, judged: Any,
        *, scan_state: dict[str, Any] | None = None,
    ) -> tuple[Any, str]:
        """This image's text coverage for the penalty, and where it came from.

        * The URL's provider kind EXPECTS text (chart / screenshot / composed
          brand hero) → ``(0, "exempt")``: its text is the content, and the
          judge's estimate of it is not a defect to deduct.
        * Text is FORBIDDEN for the kind → OCR-scan the pixels and use the
          measured share of the frame the text boxes cover.
        * Otherwise — scan unavailable or disabled, kind not applicable (stock)
          or unknown — the judge's estimate, exactly as #3973 shipped it.

        Never raises: a scanner fault costs the measurement, never the rail.
        Only a MEASURED scan replaces the estimate; ``unavailable`` falls back
        rather than reading as a clean 0. ``scan_state`` (one dict per rail
        call) remembers an unavailable scanner so later images don't retry it.
        """
        from poindexter.services import image_text_scan as its

        try:
            kind = its.infer_image_kind_from_url(url)
            policy = its.policy_for_kind(kind, self._site_config)
            if policy == its.POLICY_EXPECTED:
                return 0.0, _COVERAGE_EXEMPT
            state = scan_state if scan_state is not None else {}
            if policy == its.POLICY_FORBIDDEN and image and not state.get("down"):
                scan = await its.scan_image_text(
                    image, kind=kind, site_config=self._site_config,
                )
                if scan.measured and scan.coverage_pct is not None:
                    return scan.coverage_pct, _COVERAGE_MEASURED
                if scan.status == its.STATUS_UNAVAILABLE:
                    state["down"] = True
                logger.info(
                    "[VISION_QA] text scan %s for %s (%s) — using the judge's "
                    "coverage estimate", scan.status, url[-60:], scan.reason,
                )
        except Exception as exc:  # noqa: BLE001 — see docstring
            logger.warning(
                "[VISION_QA] text-coverage measurement failed for %s: %s — "
                "using the judge's estimate", url[-60:], exc,
            )
        return judged, _COVERAGE_JUDGED

    async def _clamp_preview_tiles(self, wanted: int, tile_width: int, tile_height: int) -> int:
        """``wanted`` tiles, or fewer if the judge's context cannot hold that many.

        ``qa_preview_max_tiles`` is a preference; the pinned judge's context
        (``pinned_llm_endpoint_num_ctx``) is a fact. A request that overruns it
        fails outright, so an operator who raises the cap (or shrinks the context)
        gets fewer tiles and a warning instead of a dark leg. Fails open to
        ``wanted``: this guard must never be the reason there is no verdict.
        """
        wanted = max(1, wanted)
        try:
            from poindexter.services.llm_providers.dispatcher import pinned_endpoint_num_ctx
            from poindexter.services.vision_image_budget import tiles_that_fit

            context = await pinned_endpoint_num_ctx(self.pool, site_config=self._site_config)
            if not context:
                return wanted  # pinning is off; the call's context is per-phase and unknown here
            fits = tiles_that_fit(
                context, _PREVIEW_CONTEXT_RESERVE_TOKENS, tile_width, tile_height,
            )
        except Exception as exc:  # noqa: BLE001 — a guard must not gate the verdict
            logger.warning(
                "[PREVIEW_QA] could not check the tile budget against the judge's "
                "context (%s); sending %d tile(s) as configured",
                describe_exception(exc), wanted,
            )
            return wanted
        if wanted > fits:
            logger.warning(
                "[PREVIEW_QA] qa_preview_max_tiles=%d does not fit the judge's %d-token "
                "context at %dx%d per tile; sending %d tile(s). Lower qa_preview_max_tiles "
                "or raise pinned_llm_endpoint_num_ctx (check the 3090's VRAM headroom first).",
                wanted, context, tile_width, tile_height, fits,
            )
        return min(wanted, fits)

    async def _check_rendered_preview(
        self, title: str, topic: str, preview_url: str
    ) -> ReviewerResult | None:
        """Legacy shape of :meth:`_check_rendered_preview_outcome`: the review or None.

        Kept for :meth:`review` (the pre-#355 monolith), which screenshots a
        URL. The live ``qa.vision`` leg calls the outcome method with the
        in-flight draft's HTML, and reports why there is no review.
        """
        review, _status, _detail = await self._check_rendered_preview_outcome(
            title, topic, preview_url=preview_url,
        )
        return review

    @observe(as_type="generation", name="multi_model_qa._check_rendered_preview")
    async def _check_rendered_preview_outcome(
        self,
        title: str,
        topic: str,
        *,
        preview_url: str | None = None,
        preview_html: str | None = None,
    ) -> tuple[ReviewerResult | None, str, str]:
        """Gate: does the rendered preview page look like a real blog post?

        Screenshots the preview page in headless chromium and sends the PNG to
        the vision model for a holistic layout/quality check. Catches issues
        that no text-only QA can see: overflowing tables, missing CSS, broken
        images, empty sections, mangled blockquotes, and general "this looks
        amateur" vibes.

        Give it ``preview_html`` (a document from
        ``services.preview_page.render_preview_page``) to screenshot a page
        rendered in-process; that is how ``qa.vision`` screenshots the in-flight
        draft, which is not in the database yet. ``preview_url`` navigates to a
        served page instead (the legacy :meth:`review` path).

        Returns ``(review, status, detail)``:

        - ``"reviewed"``: ``review`` is set.
        - ``"disabled"``: ``qa_preview_screenshot_enabled`` is off, or there is
          no settings service to read it from. Not a fault.
        - ``"failed"``: the leg is on but produced no verdict. ``detail`` names
          the cause (config unreadable, no vision model, nothing to render, the
          screenshot failed, or the model's answer was empty or unparseable).
          These used to share a bare ``None`` with "disabled", which is how
          the leg sat dark for months behind a dead URL with nobody told
          (``docs/architecture/preview-links.md``).

        The judge is shown the page as TILES, not as one image. A full-page
        screenshot of a long draft is millions of pixels tall, and the judge's
        image encoder reads at most ~4.2 megapixels per image, so a 1280x13141
        page reached it at half scale: 16 px text became 8 px and the model read
        the banner ``IN_PROGRESS | Q: 82`` as ``TL_PROJECTS | 0:30``. Its verdict
        on that page was "placeholder hero, missing images" in 12 of 20 runs, and
        neither was true. Viewport-sized tiles arrive at native scale (see
        ``services.preview_screenshot.plan_tiles`` and
        ``docs/architecture/preview-links.md``).

        Settings:
            qa_preview_screenshot_enabled  — default "false"
            qa_preview_vision_model        — default "qwen3-vl:30b-a3b-instruct"
            qa_preview_pass_threshold      — default 70 (min score)
            qa_preview_viewport_width      — default 1280
            qa_preview_viewport_height     — default 1024 (also the tile height)
            qa_preview_max_tiles           — most tiles sent in one call
            qa_preview_min_scale           — smallest scale a tall page is shrunk to
        """
        import base64
        import json
        import re

        if not self.settings:
            return None, "disabled", "no settings service to read qa_preview_screenshot_enabled from"

        # poindexter#716 — no hardcoded fallback; qa_preview_vision_model is
        # seeded in settings_defaults.py so the DB always has a value.
        # Same thinking-budget headroom as the image-relevance leg (shared knob);
        # qwen3-vl's <think> trace would otherwise truncate the JSON verdict (#563).
        try:
            enabled = str(
                await self.settings.get("qa_preview_screenshot_enabled") or "false"
            ).lower() == "true"
            model = await self.settings.get("qa_preview_vision_model") or ""
            pass_threshold = int(
                await self.settings.get("qa_preview_pass_threshold") or 70
            )
            viewport_width = int(
                await self.settings.get("qa_preview_viewport_width") or 1280
            )
            viewport_height = int(
                await self.settings.get("qa_preview_viewport_height") or 1024
            )
            max_tiles = int(
                await self.settings.get("qa_preview_max_tiles") or _PREVIEW_DEFAULT_MAX_TILES
            )
            min_scale = float(
                await self.settings.get("qa_preview_min_scale") or _PREVIEW_DEFAULT_MIN_SCALE
            )
            num_predict = int(
                await self.settings.get("qa_vision_num_predict") or 1024
            )
        except Exception as exc:
            # poindexter#455 — symmetric to the qa_vision config-read warning.
            # The operator may have set qa_preview_screenshot_enabled=true and
            # the read raised; say so instead of reading as "switched off".
            logger.warning(
                "[multi_model_qa] qa_preview config read failed: %s — "
                "no rendered-preview verdict this run",
                describe_exception(exc),
            )
            return None, "failed", f"qa_preview config read failed: {describe_exception(exc)}"

        if not enabled:
            return None, "disabled", "qa_preview_screenshot_enabled is off"
        if not (preview_html or preview_url):
            return None, "failed", "nothing to render: no preview_html or preview_url given"
        if not model:
            # poindexter#716: enabled, but no vision model to judge with.
            return None, "failed", "qa_preview_vision_model is not set"

        try:
            from poindexter.services.preview_screenshot import (
                PageTile,
                PreviewScreenshotError,
                TiledScreenshot,
                capture_html_tiles,
                capture_preview_screenshot,
                describe_page_facts,
                measured_issues,
                png_dimensions,
            )
        except Exception as e:
            from poindexter.utils.findings import emit_finding

            emit_finding(
                source="multi_model_qa",
                kind="preview_screenshot_service_unavailable",
                title="Preview-screenshot service import failed — vision QA skipped",
                body=(
                    f"services.preview_screenshot import failed: {describe_exception(e)}. Preview "
                    "screenshot QA is skipped for this task (returns None, "
                    "non-blocking)."
                ),
                dedup_key="preview_screenshot_service_unavailable",
            )
            return None, "failed", f"services.preview_screenshot import failed: {describe_exception(e)}"

        shot: TiledScreenshot
        if preview_html:
            max_tiles = await self._clamp_preview_tiles(max_tiles, viewport_width, viewport_height)
            try:
                shot = await capture_html_tiles(
                    preview_html,
                    viewport_width=viewport_width,
                    viewport_height=viewport_height,
                    max_tiles=max_tiles,
                    min_scale=min_scale,
                )
            except PreviewScreenshotError as exc:
                return None, "failed", f"screenshot of the rendered draft failed: {exc}"
        else:
            # Legacy review() path: a served page as ONE full-page image.
            png_bytes = await capture_preview_screenshot(
                preview_url or "",
                viewport_width=viewport_width,
                viewport_height=viewport_height,
                full_page=True,
            )
            if not png_bytes:
                return None, "failed", (
                    f"screenshot of {preview_url} failed; the [preview_screenshot] "
                    "warning in the worker log names the cause"
                )
            width, height = png_dimensions(png_bytes) or (viewport_width, viewport_height)
            shot = TiledScreenshot(
                tiles=(PageTile(png=png_bytes, top=0, bottom=height, width=width, height=height),),
                page_width=width, page_height=height, scale=1.0, complete=True,
            )

        logger.info(
            "[PREVIEW_QA] judging %d tile(s) of a %dx%d page (scale %.2f, %s)",
            len(shot.tiles), shot.page_width, shot.page_height, shot.scale,
            "whole page" if shot.complete else "sampled",
        )
        tile_guide = "\n".join(
            f"Tile {n}: page rows {tile.top}-{tile.bottom}"
            for n, tile in enumerate(shot.tiles, start=1)
        )
        prompt = get_prompt_manager().get_prompt(
            "qa.vision_preview_screenshot",
            title=title,
            topic=topic,
            tile_count=len(shot.tiles),
            tile_guide=tile_guide,
            page_facts=describe_page_facts(shot.facts),
        )

        # Preview tiles (PNG) scored via the LiteLLM dispatcher — same
        # cost/trace/GPU-lock/api_base-override benefits as the image-relevance
        # leg. Longer timeout: several tiles are a heavier prompt than one image.
        # Same thinking-budget headroom as the image-relevance leg — qwen3-vl's
        # <think> trace would otherwise truncate the JSON verdict (RCA 2026-07-12).
        num_predict = await self._maybe_bump_vision_thinking_budget(model, num_predict)
        text = await self._vision_complete(
            prompt=prompt,
            images_b64=[base64.b64encode(tile.png).decode("ascii") for tile in shot.tiles],
            model=model,
            num_predict=num_predict,
            phase="qa_vision_preview",
            mime="image/png",
            timeout_s=200.0,
        )
        if not text:
            return None, "failed", (
                f"vision model {model} returned no text for the screenshot; the "
                "[VISION_QA] lines in the worker log name the cause"
            )

        # Parse JSON
        json_text = text
        if "```" in text:
            m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
            if m:
                json_text = m.group(1)
        try:
            parsed = json.loads(json_text)
        except json.JSONDecodeError:
            m = re.search(r"\{[^{}]*\"score\".*?\}", text, re.DOTALL)
            if not m:
                logger.warning("[PREVIEW_QA] unparseable response: %s", text[:200])
                return None, "failed", f"unparseable vision verdict: {text[:120]!r}"
            try:
                parsed = json.loads(m.group(0))
            except json.JSONDecodeError:
                return None, "failed", f"unparseable vision verdict: {text[:120]!r}"

        try:
            score = float(parsed.get("score", 0))
        except Exception as exc:
            logger.warning("[PREVIEW_QA] score coercion failed; skipping preview verdict: %s", exc)
            return None, "failed", f"vision verdict score was not a number: {describe_exception(exc)}"
        issues = parsed.get("issues") or []
        if not isinstance(issues, list):
            issues = [str(issues)]
        passed = score >= pass_threshold and (
            bool(parsed.get("approved", True)) if "approved" in parsed else True
        )
        # What the browser measured is not left to the judge. Shown broken-image icons
        # and asked pointedly, tile by tile, it answered "no broken image" on every one
        # of 32 runs over 8 real drafts with a dead image, and hunting instead made it
        # flag every clean page. A failed image or sideways overflow is a serious visual
        # defect by the rubric itself, so it is an objection whatever the judge said:
        # listed first, the score capped under the pass line, the review not approved.
        measured = measured_issues(shot.facts)
        if measured:
            issues = [*measured, *issues]
            score = min(score, float(pass_threshold) - 1)
            passed = False

        feedback_parts = [f"Preview screenshot QA: {int(score)}/100"]
        if not shot.complete:
            # A verdict that saw only part of the page says so.
            feedback_parts.append(
                f"sampled {len(shot.tiles)} tiles of a {shot.page_height}px page"
            )
        if issues:
            feedback_parts.append(
                "Issues: " + "; ".join(str(i)[:60] for i in issues[:3])
            )
        feedback = " — ".join(feedback_parts)[:500]

        return ReviewerResult(
            reviewer="rendered_preview",
            approved=passed,
            score=score,
            feedback=feedback,
            provider="vision_gate",
        ), "reviewed", ""

    async def _web_fact_check(
        self,
        title: str,
        topic: str,
        content: str,
        existing_reviews: list[ReviewerResult],
    ) -> ReviewerResult | None:
        """Legacy shape of :meth:`_web_fact_check_outcome` — the review or None."""
        review, _status, _detail = await self._web_fact_check_outcome(
            title, topic, content, existing_reviews,
        )
        return review

    async def _web_fact_check_outcome(
        self,
        title: str,  # noqa: ARG002 — reserved for future title-level grounding
        topic: str,  # noqa: ARG002 — reserved for future topic-level grounding
        content: str,
        existing_reviews: list[ReviewerResult],
    ) -> tuple[ReviewerResult | None, str, str]:
        """Web-grounded fact check for claims the LLM critic can't verify.

        Extracts product names, version numbers, and spec claims from the
        content, runs a quick DuckDuckGo search, and checks whether the
        web corroborates or contradicts them. This is the fix for the
        training-cutoff problem: local models reject "RTX 5090 has 32GB
        VRAM" because they were trained before release, but a web search
        confirms it in seconds.

        Returns ``(review, status, detail)``. ``status`` is ``"reviewed"``
        (review set), ``"no_claims"`` (nothing checkable in the draft) or
        ``"failed"`` (the check raised; ``detail`` names why). The two
        review-less outcomes used to share a bare ``None``, so a broken search
        read exactly like a post with nothing to check (poindexter#1062).
        """
        import re

        try:
            from poindexter.services.web_research import WebResearcher

            # Fact-check heuristics — DB-tunable via qa_web_factcheck_*; the
            # literals are the fallback when the app_settings row is unset.
            _sc = self._site_config
            fc_max_claims = _sc.get_int("qa_web_factcheck_max_claims", 3)
            fc_num_results = _sc.get_int("qa_web_factcheck_num_results", 3)
            fc_snippet_chars = _sc.get_int("qa_web_factcheck_snippet_chars", 500)
            fc_min_term_len = _sc.get_int("qa_web_factcheck_min_term_len", 2)
            fc_match_ratio = _sc.get_float("qa_web_factcheck_match_ratio", 0.6)

            # Extract product/hardware claims worth verifying.
            # Look for patterns like "RTX 5090", "Llama 4", version numbers,
            # and spec claims (e.g., "32GB VRAM", "192GB/s bandwidth").
            product_patterns = [
                # GPU/hardware: "RTX 5090", "RX 9070", "M4 Ultra"
                r"\b(?:RTX|GTX|RX|Arc|M\d)\s*\d{3,5}(?:\s*(?:Ti|XT|Super|Ultra|Max|Pro))?\b",
                # Specific spec claims: "32GB VRAM", "256-bit bus"
                r"\b\d+\s*(?:GB|TB|MHz|GHz)\s+(?:VRAM|RAM|memory|DDR\w*|GDDR\w*|bandwidth|bus)\b",
                # Software versions: "Python 3.14", "Node.js 24", "CUDA 13"
                r"\b(?:Python|Node\.?js?|CUDA|PyTorch|TensorFlow|Docker|Kubernetes)\s+\d+(?:\.\d+)*\b",
                # LLM models: "Llama 4", "Gemma 3", "Qwen 3.5"
                r"\b(?:Llama|Gemma|Qwen|Mistral|Phi|DeepSeek|Command R)\s*\d+(?:\.\d+)*\b",
            ]

            claims = set()
            clean = re.sub(r"<[^>]+>", "", content)
            for pat in product_patterns:
                for m in re.finditer(pat, clean, re.IGNORECASE):
                    claims.add(m.group(0).strip())

            if not claims:
                logger.debug("[WEB_FACTCHECK] No product/spec claims found, skipping")
                return None, "no_claims", ""

            # Also check if any reviewer flagged uncertain/fabrication concerns
            critic_concerned = any(
                not r.approved or r.score < 75
                for r in existing_reviews
                if r.provider == "ollama"
            )

            # Limit to the most important claims to keep searches fast.
            claims_list = sorted(claims)[:fc_max_claims]
            logger.info(
                "[WEB_FACTCHECK] Verifying %d claims: %s (critic_concerned=%s)",
                len(claims_list), claims_list, critic_concerned,
            )

            researcher = WebResearcher(site_config=self._site_config)
            verified = 0
            contradicted = 0
            evidence_lines = []

            for claim in claims_list:
                # Build a focused search query
                query = f"{claim} specs official"
                results = await researcher.search(query, num_results=fc_num_results)
                if not results:
                    evidence_lines.append(f"  {claim}: no web results found")
                    continue

                # Check if any result's content/snippet mentions the claim
                combined_text = " ".join(
                    (r.get("snippet", "") + " " + r.get("content", ""))[:fc_snippet_chars]
                    for r in results
                ).lower()
                claim_lower = claim.lower()

                # Extract the key terms from the claim for fuzzy matching
                claim_terms = [t for t in re.split(r"\s+", claim_lower) if len(t) > fc_min_term_len]
                matches = sum(1 for t in claim_terms if t in combined_text)
                match_ratio = matches / len(claim_terms) if claim_terms else 0

                if match_ratio >= fc_match_ratio:
                    verified += 1
                    evidence_lines.append(f"  {claim}: VERIFIED (web confirms)")
                else:
                    # Not necessarily contradicted — might just be too niche
                    evidence_lines.append(f"  {claim}: unverified (weak web signal)")

            total = len(claims_list)
            if total == 0:
                return None, "no_claims", ""

            score = 100 * verified / total if total > 0 else 50
            # Boost score if nothing was actively contradicted
            if contradicted == 0 and score < 70:
                score = max(score, 60)  # "inconclusive" floor

            passed = score >= 50
            evidence_str = "\n".join(evidence_lines)
            feedback = (
                f"Web fact-check: {verified}/{total} claims verified, "
                f"{contradicted} contradicted.\n{evidence_str}"
            )[:500]

            logger.info(
                "[WEB_FACTCHECK] Result: %d/%d verified, score=%.0f, passed=%s",
                verified, total, score, passed,
            )

            return ReviewerResult(
                reviewer="web_factcheck",
                approved=passed,
                score=score,
                feedback=feedback,
                provider="web_factcheck",
            ), "reviewed", ""

        except Exception as e:
            logger.warning("[WEB_FACTCHECK] Failed (non-fatal): %s", e)
            return None, "failed", f"{type(e).__name__}: {e}"

    # _review_with_gemini removed — Ollama-only policy


def _parse_vision_relevance_json(text: str) -> dict[str, Any] | None:
    """The judge's JSON object from a (possibly fenced) response, or None."""
    import json
    import re

    json_text = text
    if "```" in text:
        m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
        if m:
            json_text = m.group(1)
    try:
        parsed = json.loads(json_text)
    except json.JSONDecodeError:
        m = re.search(r"\{[^{}]*\"scores\".*?\}", text, re.DOTALL)
        if not m:
            logger.warning("[VISION_QA] unparseable response: %s", text[:200])
            return None
        try:
            parsed = json.loads(m.group(0))
        except json.JSONDecodeError:
            return None
    return parsed if isinstance(parsed, dict) else None


def _merge_per_image_verdicts(per_image: list[dict[str, Any] | None]) -> dict[str, Any]:
    """Reassemble one-image verdicts into the positional arrays the rail reads.

    Index i is image i by construction — each verdict came from a call that
    saw only that image. A failed call leaves a None score at its index, which
    the scorer skips while keeping every other image on its own index.

    ``text_coverage`` keeps the single-call contract: an image's value counts
    as present when it is a list or a READABLE scalar, and the key exists only
    when some image has one — so a judge that ignores the field (or answers
    "could not tell") still trips the missing-signal finding. ``overall`` is
    the mean of the per-image ``overall`` values, so a judge stricter than the
    penalised average still keeps its verdict.
    """
    def first(value: Any) -> Any:
        return value[0] if isinstance(value, list) and value else value

    def coverage(p: dict[str, Any] | None) -> tuple[bool, Any]:
        if not p or "text_coverage" not in p:
            return False, None
        raw = p["text_coverage"]
        if isinstance(raw, list):
            return bool(raw), first(raw)
        return normalize_text_coverage(raw) is not None, raw

    merged: dict[str, Any] = {
        "scores": [first(p.get("scores")) if p else None for p in per_image],
        "reasons": [str(first(p.get("reasons")) or "") if p else "" for p in per_image],
    }
    overalls = [
        float(p["overall"]) for p in per_image
        if p and isinstance(p.get("overall"), (int, float))
        and not isinstance(p.get("overall"), bool)
    ]
    merged["overall"] = sum(overalls) / len(overalls) if overalls else None
    covs = [coverage(p) for p in per_image]
    if any(present for present, _ in covs):
        merged["text_coverage"] = [value if present else None for present, value in covs]
    return merged
