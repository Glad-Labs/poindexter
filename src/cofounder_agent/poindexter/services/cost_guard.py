"""Cost Guard — pre-call budget enforcement for LLM provider plugins.

Reinstated for the OpenAICompatProvider plugin (Glad-Labs/poindexter#132).
Earlier deleted in commit 5eb26b51 along with a 22K-line dead-code sweep
because no live call site invoked it; the new ``OpenAICompatProvider``
gives us a real consumer again — every cloud-OAI call routes through
``CostGuard.preflight()`` before the SDK fires, and ``record()`` after.

Design:

- **Local backends** (``localhost``, ``127.0.0.1``, ``host.docker.internal``)
  short-circuit to "allowed, $0" — the guard contract is uniform across
  providers but the budget impact for self-hosted vLLM / llama.cpp /
  LocalAI is zero dollars.
- **Cloud backends** estimate cost from a per-model rate table (or the
  caller's pre-computed estimate) and raise :class:`CostGuardExhausted`
  if a request would push the running daily/monthly spend over the limit.
- **Post-call** :meth:`record` writes the actual cost to ``cost_logs``
  using the existing schema. The dispatcher can also feed cost back in
  if the provider returned a billable value in its response.

The guard MUST NOT silently fall back to a different provider on
exhaustion — see ``feedback_no_silent_defaults`` and the LLM-provider
policy. Callers catch :class:`CostGuardExhausted` and decide what to do
(usually: surface the error and stop).

Settings (read from app_settings via ``SiteConfig``):

- ``daily_spend_limit_usd`` (default ``2.00``) — API axis, hard cap
- ``monthly_spend_limit_usd`` (default ``100.00``) — API axis, hard cap
- ``cost_throttle_daily_budget_usd`` (default ``3.00``) — TOTAL axis
  (paid API + measured electricity). Owned by ``services.spend_throttle``;
  the soft alert here rents it as the ceiling for its total-axis check so
  both consumers of the total axis measure against the same budget.
- ``cost_alert_threshold_pct`` (default ``80.0``) — soft-alert trip point,
  as a percentage of the TOTAL-axis budget above

Per-model rate table lives in ``services.cost_lookup`` (LiteLLM-backed
post-#199, 2,600+ provider/model combos). This module looks up by
model name and falls back to a conservative ``DEFAULT_COST_PER_1K``
($0.005/1K) if LiteLLM doesn't know the model and it isn't a local
Ollama route.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from poindexter.services import cost_ledger
from poindexter.services.cost_ledger import SpendBreakdown
from poindexter.utils.findings import emit_finding

logger = logging.getLogger(__name__)


# Conservative cost-per-1K-tokens fallback for cloud models we don't have
# a rate row for. Pinned to GPT-4o-mini-equivalent so an unrecognized
# OpenRouter / Together model doesn't slip through under-budgeted.
_FALLBACK_RATE_PER_1K = {"input": 0.0005, "output": 0.0015}

# Providers that have a real cloud-rate column. Unknown providers
# (e.g. ``ollama``) report zero so a misclassified self-hosted call
# can't accidentally trip the budget.
_KNOWN_CLOUD_PROVIDERS = frozenset({"gemini", "openai", "anthropic", "openrouter"})


# Data-center inference energy per 1K tokens, in WATT-HOURS (Wh) — NOT
# USD prices. The numeric magnitudes (0.1-4.0) only make sense as Wh;
# real USD-per-1K rates are 1-3 orders of magnitude smaller (gpt-4o
# input is ~$0.0025/1K). The 2026-05-08 services audit (Overlap 3) once
# flagged this as a hardcoded price dict that drifts from cost_lookup —
# that finding was a misread and has been corrected. USD pricing lives
# in a separate path: ``_get_rate()`` reads
# ``plugin.llm_provider.<provider>.[model.<model>.]cost_per_1k_<dir>_usd``
# and falls back to ``_FALLBACK_RATE_PER_1K``. The dict below is read
# only by ``_get_energy_per_1k_wh()`` → ``estimate_cloud_kwh()``.
#
# These are rough estimates synthesized from public research (Patterson
# et al., Hugging Face efficiency benchmarks, vendor sustainability
# reports) plus parameter-count scaling — vendors don't publish per-call
# energy. Operators can override per-model via app_settings:
#   plugin.llm_provider.<provider>.model.<model>.energy_per_1k_wh
# or per-provider:
#   plugin.llm_provider.<provider>.energy_per_1k_wh
#
# Used to power the "is Ollama actually cheaper *and* greener than this
# cloud SKU?" comparison Matt watches on the cost dashboard.
_FALLBACK_ENERGY_WH_PER_1K = 1.0  # generic small/medium model, in Wh/1K-tokens
_DEFAULT_CLOUD_ENERGY_WH_PER_1K: dict[str, dict[str, float]] = {
    "gemini": {
        "gemini-2.5-flash": 0.3,
        "gemini-2.5-flash-lite": 0.15,
        "gemini-2.5-pro": 2.0,
        "text-embedding-004": 0.1,
        "gemini-embedding-2-preview": 0.15,
    },
    "anthropic": {
        # Numbers track Anthropic's published model size hierarchy.
        "claude-haiku-4-5": 0.4,
        "claude-3-5-haiku": 0.4,
        "claude-sonnet-4-6": 1.5,
        "claude-3-5-sonnet": 1.5,
        "claude-opus-4-7": 4.0,
        "claude-opus-4-6": 4.0,
        "claude-3-opus": 4.0,
    },
    "openai": {
        "gpt-4o-mini": 0.4,
        "gpt-4o": 2.0,
        "gpt-4-turbo": 3.0,
        "gpt-3.5-turbo": 0.3,
        "text-embedding-3-small": 0.1,
        "text-embedding-3-large": 0.2,
        "text-embedding-ada-002": 0.15,
    },
    "openrouter": {},  # routed; per-model lookup falls through to fallback
}


# Local backends report zero dollars regardless of model. Match by host
# substring rather than full equality so ``http://host.docker.internal:8080/v1``
# and ``http://127.0.0.1:11434`` both resolve correctly.
_LOCAL_HOST_HINTS = (
    "localhost",
    "127.0.0.1",
    "host.docker.internal",
    "0.0.0.0",  # nosec B104  # matched against hostnames in URLs (allowlist), not bound to (see Glad-Labs/poindexter#305)
)


class CostGuardExhausted(RuntimeError):
    """Raised when a pre-call budget check fails.

    Carries the reason + the budget snapshot so log/alert sites can
    surface useful context without re-querying. Callers MUST NOT catch
    this and silently retry against a different paid provider — fall
    back to a free local provider explicitly via the router policy, or
    surface the error to the operator.
    """

    def __init__(
        self,
        reason: str,
        *,
        scope: str = "daily",
        spent_usd: float = 0.0,
        limit_usd: float = 0.0,
        provider: str | None = None,
        model: str | None = None,
        estimated_cost_usd: float | None = None,
    ):
        super().__init__(reason)
        self.reason = reason
        self.scope = scope
        self.spent_usd = spent_usd
        self.limit_usd = limit_usd
        self.provider = provider
        self.model = model
        # ``estimated_cost_usd`` is the cost of the call that would
        # have been made if the guard hadn't refused. Surfaced for
        # alerting / logging — callers historically expected this on
        # the per-provider exception variants, so promote it to the
        # canonical class.
        self.estimated_cost_usd = (
            float(estimated_cost_usd) if estimated_cost_usd is not None else 0.0
        )


@dataclass
class CostEstimate:
    """Pre-call cost estimate. ``is_local=True`` skips budget enforcement."""

    estimated_usd: float
    is_local: bool
    model: str
    provider: str


def is_local_base_url(base_url: str | None) -> bool:
    """Return True when ``base_url`` points at a self-hosted backend.

    Self-hosted = zero dollar cost; the guard still wraps the call so
    the contract is uniform but never blocks.
    """
    if not base_url:
        return False
    lower = base_url.lower()
    return any(hint in lower for hint in _LOCAL_HOST_HINTS)


_DEFAULT_DAILY_API_LIMIT_USD = 2.0
_DEFAULT_MONTHLY_API_LIMIT_USD = 100.0


def api_spend_limits(site_config: Any) -> dict[str, float]:
    """Return the caps on paid model calls, as the guard itself reads them."""
    guard = CostGuard(site_config=site_config)
    return {
        "daily_api_limit_usd": guard._limit("daily_spend_limit_usd", _DEFAULT_DAILY_API_LIMIT_USD),
        "monthly_api_limit_usd": guard._limit(
            "monthly_spend_limit_usd", _DEFAULT_MONTHLY_API_LIMIT_USD
        ),
    }


class CostGuard:
    """Daily/monthly spend enforcement for LLM provider plugins.

    Constructed once per worker (or once per request — both are fine,
    state lives in the DB). The guard owns no in-memory budget state of
    its own; every preflight() does a fresh DB read so multiple workers
    can't race past the cap by holding stale local counters.
    """

    def __init__(
        self,
        *,
        site_config: Any | None = None,
        pool: Any | None = None,
    ):
        self._site_config = site_config
        self._pool = pool

    # ------------------------------------------------------------------
    # Limit lookups
    # ------------------------------------------------------------------

    def _limit(self, key: str, default: float) -> float:
        """Read a numeric limit from site_config; fall back to ``default``.

        Numeric coercion is lenient — a malformed app_settings row falls
        through to the default rather than crashing the call path.
        """
        if self._site_config is None:
            return default
        try:
            raw = self._site_config.get(key, str(default))
            return float(raw)
        except (TypeError, ValueError):
            logger.warning("[COST_GUARD] non-numeric setting %r — using default %s", key, default)
            return default

    # ------------------------------------------------------------------
    # Spend lookups
    # ------------------------------------------------------------------

    async def _breakdown(
        self, window: cost_ledger.Window, *, strict: bool = False
    ) -> SpendBreakdown:
        """Read the spend breakdown for ``window`` from the single ledger seam.

        ``cost_ledger.get_spend`` owns the api-vs-electricity split (and the
        api-axis predicate); renting it means the cap and the operator
        dashboards read the SAME meter — the cost_guard cap can never drift from
        the ledger. Returns api / electricity / total for the window:

        - the hard cap keys on ``api_usd`` (genuinely-paid cloud — local rows
          are ``$0`` by the P1 write invariant, electricity excluded by axis),
          measured against the API-axis caps ``daily_spend_limit_usd`` /
          ``monthly_spend_limit_usd``,
        - the soft alert keys on ``total_usd`` (both axes), measured against the
          TOTAL-axis ceiling ``cost_throttle_daily_budget_usd``.

        Each quantity is compared to its OWN axis's budget. Measuring
        ``total_usd`` against an API-axis cap conflates the two and reads
        measured electricity as if it were paid inference — that mismatch is
        what made the soft alert fire on nearly every day with a paid call
        (Glad-Labs/poindexter#912).

        ``strict=True`` re-raises on a ledger read error so the enforcement path
        fails CLOSED (budget unverifiable → refuse) rather than silently reading
        ``$0`` and admitting unbounded spend. ``pool=None`` (no DB wired) → a
        zeroed breakdown.
        """
        if self._pool is None:
            return SpendBreakdown()
        return await cost_ledger.get_spend(
            self._pool, window=window, strict=strict, site_config=self._site_config,
        )

    async def _daily_breakdown(self, *, strict: bool = False) -> SpendBreakdown:
        return await self._breakdown("day", strict=strict)

    async def _monthly_breakdown(self, *, strict: bool = False) -> SpendBreakdown:
        return await self._breakdown("month", strict=strict)

    async def get_daily_spend(self, *, strict: bool = False) -> float:
        """Genuinely-paid cloud spend today (the ledger's api axis)."""
        return (await self._daily_breakdown(strict=strict)).api_usd

    async def get_monthly_spend(self, *, strict: bool = False) -> float:
        """Genuinely-paid cloud spend this month (the ledger's api axis)."""
        return (await self._monthly_breakdown(strict=strict)).api_usd

    # ------------------------------------------------------------------
    # Soft alert — total axis vs the throttle budget, advisory
    # ------------------------------------------------------------------

    def _emit_soft_alert(
        self,
        *,
        daily_total: float,
        daily_api: float,
        estimate: float,
        api_limit: float,
        provider: str | None = None,
        model: str | None = None,
    ) -> None:
        """Advisory both-axes budget alert — log + finding, NEVER blocks.

        Fires when projected daily **total** spend (paid API + measured
        electricity + this call's estimate) reaches ``cost_alert_threshold_pct``
        of the **total-axis** budget ``cost_throttle_daily_budget_usd``.

        The ceiling is deliberately NOT ``daily_spend_limit_usd``: that key is
        the API-only hard cap, and measured electricity alone runs most of the
        way through it before a single paid call happens, so keying the total
        against it made this alert fire on essentially every day with cloud
        spend while the enforced axis sat far under its cap
        (Glad-Labs/poindexter#912). ``cost_throttle_daily_budget_usd`` is the
        ceiling ``services.spend_throttle`` (P3) already defers new work at, so
        the alert now warns about crossing the same line the throttle enforces —
        it is the early signal for that mechanism, not for the hard cap.

        Both axes are named explicitly in the alert so a reader can tell which
        one moved: API spend against the API cap, total against the throttle
        budget. Emits a ``cost_budget_alert`` finding at ``severity='warn'``
        (routine → Discord, not a Telegram page) with a stable ``dedup_key`` so
        the findings dispatcher can cool it down. Purely advisory: the caller
        never blocks on it (the hard cap gates on ``api_usd`` separately).

        ``api_limit`` is passed in by the caller (it already read the key for
        the hard gate) and is used for the API-axis context line only — never
        as the trip threshold.
        """
        # Total-axis ceiling, rented from spend_throttle. ``<= 0`` disables the
        # axis, the same escape-hatch convention the throttle itself uses.
        # Deliberately does NOT consult ``cost_throttle_enabled``: turning the
        # throttle off stops the deferral, not the observability. Silence this
        # alert with the budget key, not the throttle's master switch.
        total_budget = self._limit("cost_throttle_daily_budget_usd", 3.0)
        if total_budget <= 0:
            return
        alert_pct = self._limit("cost_alert_threshold_pct", 80.0) / 100.0
        projected = daily_total + estimate
        if projected < total_budget * alert_pct:
            return

        pct = 100.0 * projected / total_budget
        api_pct = (100.0 * daily_api / api_limit) if api_limit > 0 else 0.0
        suffix = f" (provider={provider} model={model})" if provider else ""
        logger.warning(
            "[COST_GUARD] approaching daily THROTTLE budget (%.1f%%): total "
            "$%.4f + $%.4f vs $%.2f; API axis $%.4f vs $%.2f cap (%.1f%%)%s",
            pct, daily_total, estimate, total_budget,
            daily_api, api_limit, api_pct, suffix,
        )
        emit_finding(
            source="cost_guard",
            kind="cost_budget_alert",
            severity="warn",
            title=(
                f"daily total spend at {pct:.0f}% of throttle budget "
                f"(${projected:.2f} of ${total_budget:.2f}); "
                f"API ${daily_api:.2f} of ${api_limit:.2f}"
            ),
            body=(
                "## Daily budget alert\n\n"
                "Two separate axes, two separate ceilings — this alert is about "
                "the **total** axis:\n\n"
                "**Total axis** (paid API + measured electricity) vs the "
                "throttle budget `cost_throttle_daily_budget_usd`:\n"
                f"- Spent so far: `${daily_total:.4f}`\n"
                f"- This call's estimate: `${estimate:.4f}`\n"
                f"- Projected: `${projected:.4f}` / `${total_budget:.2f}` "
                f"(**{pct:.0f}%**)\n\n"
                "**API axis** (genuinely-paid cloud only) vs the hard cap "
                "`daily_spend_limit_usd`:\n"
                f"- Spent so far: `${daily_api:.4f}` / `${api_limit:.2f}` "
                f"({api_pct:.0f}%)\n\n"
                "Advisory only — nothing is blocked. The hard cap gates on the "
                "API axis and has NOT been exceeded. Crossing the total-axis "
                "budget is what `spend_throttle` acts on: it defers claiming "
                "NEW pipeline work while in-flight tasks finish. Measured "
                "electricity accrues whether or not the pipeline runs, so a "
                "high total with a low API figure means idle draw, not spend."
            ),
            dedup_key="cost_budget_alert:daily",
            extra={
                "daily_total_usd": round(daily_total, 4),
                "daily_api_usd": round(daily_api, 4),
                "estimate_usd": round(estimate, 4),
                "projected_usd": round(projected, 4),
                "total_budget_usd": round(total_budget, 4),
                "api_limit_usd": round(api_limit, 4),
                "pct_of_total_budget": round(pct, 1),
                "pct_of_api_cap": round(api_pct, 1),
                "provider": provider,
                "model": model,
            },
        )

    # ------------------------------------------------------------------
    # Estimation
    # ------------------------------------------------------------------
    #
    # The ``estimate / preflight / record`` triplet below predates the
    # ``estimate_cost / check_budget / record_usage`` helpers further
    # down. All four production LLM providers now use the helpers — the
    # triplet stays as the lowest-level surface (caller-supplied
    # base_url + rate_table) for ad-hoc callers and as the unit-test
    # baseline for budget arithmetic. Don't add new production callers
    # without a strong reason.

    def estimate(
        self,
        *,
        provider: str,
        model: str,
        base_url: str | None,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        rate_table: dict[str, dict[str, float]] | None = None,
    ) -> CostEstimate:
        """Estimate the dollar cost of an upcoming call.

        Local backends always cost $0 regardless of model. Cloud backends
        look up the model in ``rate_table`` (caller-supplied, falls back
        to ``_FALLBACK_RATE_PER_1K`` if missing) and multiply by the
        token estimates. Embedding calls usually pass
        ``completion_tokens=0`` — the input-side rate covers the
        embedding cost.
        """
        if is_local_base_url(base_url):
            return CostEstimate(
                estimated_usd=0.0, is_local=True, model=model, provider=provider,
            )

        rates = (rate_table or {}).get(model) or _FALLBACK_RATE_PER_1K
        in_cost = (prompt_tokens / 1000.0) * float(rates.get("input", 0.0))
        out_cost = (completion_tokens / 1000.0) * float(rates.get("output", 0.0))
        return CostEstimate(
            estimated_usd=in_cost + out_cost,
            is_local=False,
            model=model,
            provider=provider,
        )

    # ------------------------------------------------------------------
    # Preflight + record
    # ------------------------------------------------------------------

    async def preflight(self, estimate: CostEstimate) -> None:
        """Raise :class:`CostGuardExhausted` if the call would blow the budget.

        Local-backend estimates short-circuit immediately. Cloud
        estimates compare ``current_spend + estimate.estimated_usd``
        against the daily and monthly limits.
        """
        if estimate.is_local:
            return

        daily_limit = self._limit("daily_spend_limit_usd", _DEFAULT_DAILY_API_LIMIT_USD)
        monthly_limit = self._limit("monthly_spend_limit_usd", _DEFAULT_MONTHLY_API_LIMIT_USD)

        # Enforcement path: read the ledger STRICT so a cost_logs read failure
        # fails closed (raises) instead of silently reading $0 and admitting
        # unbounded cloud spend (the fail-open bug).
        try:
            daily_bd = await self._daily_breakdown(strict=True)
            monthly_bd = await self._monthly_breakdown(strict=True)
        except CostGuardExhausted:
            raise
        except Exception as e:
            raise CostGuardExhausted(
                f"Cost-guard spend read failed; failing closed "
                f"(budget unverifiable): {e}",
                scope="unknown",
                spent_usd=0.0,
                limit_usd=0.0,
            ) from e

        # Hard cap keys on the API axis (genuinely-paid cloud). Local rows are $0
        # by the P1 write invariant; measured electricity has its own ceiling (P3).
        daily_api = daily_bd.api_usd
        monthly_api = monthly_bd.api_usd

        if monthly_api + estimate.estimated_usd > monthly_limit:
            raise CostGuardExhausted(
                f"Monthly spend cap reached: ${monthly_api:.4f} + "
                f"${estimate.estimated_usd:.4f} > ${monthly_limit:.2f}",
                scope="monthly",
                spent_usd=monthly_api,
                limit_usd=monthly_limit,
            )

        if daily_api + estimate.estimated_usd > daily_limit:
            raise CostGuardExhausted(
                f"Daily spend cap reached: ${daily_api:.4f} + "
                f"${estimate.estimated_usd:.4f} > ${daily_limit:.2f}",
                scope="daily",
                spent_usd=daily_api,
                limit_usd=daily_limit,
            )

        # Soft alert — total axis (total_usd) against the TOTAL-axis throttle
        # budget, not the API cap above; advisory (log + finding), never blocks.
        self._emit_soft_alert(
            daily_total=daily_bd.total_usd,
            daily_api=daily_api,
            estimate=estimate.estimated_usd,
            api_limit=daily_limit,
        )

    async def record(
        self,
        *,
        provider: str,
        model: str,
        cost_usd: float,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        phase: str = "llm_call",
        task_id: str | None = None,
        success: bool = True,
        duration_ms: int | None = None,
        electricity_kwh: float | None = None,
    ) -> None:
        """Persist the actual cost of a completed LLM call.

        Best-effort — a failed insert never bubbles out of the call path.
        The pipeline already logs to cost_logs via admin_db.log_cost from
        higher layers; this method is the cheap-path for plugins that
        want to record cost without taking a dependency on the admin
        service.

        ``electricity_kwh`` lets callers attribute energy alongside
        dollars on the same cost_logs row — kept nullable so older
        callers and dollar-only paths keep working unchanged.
        """
        if self._pool is None:
            return
        try:
            await self._pool.execute(
                """
                INSERT INTO cost_logs (
                    task_id, phase, model, provider,
                    input_tokens, output_tokens, total_tokens,
                    cost_usd, duration_ms, success,
                    electricity_kwh,
                    created_at, updated_at
                )
                VALUES (
                    $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, NOW(), NOW()
                )
                """,
                task_id, phase, model, provider,
                int(prompt_tokens), int(completion_tokens),
                int(prompt_tokens + completion_tokens),
                float(cost_usd), duration_ms, success,
                float(electricity_kwh) if electricity_kwh is not None else None,
            )
        except Exception as e:
            logger.warning("[COST_GUARD] cost_logs insert failed: %s", e)
            # Mirror the failure into audit_log so the alert pipeline
            # can fire when the budget tracker (and now also the
            # electricity_kwh dashboard) starts undercounting. Best-
            # effort emission — never let an audit-log error mask the
            # original cost-write failure (internal tracker finding 3).
            try:
                from poindexter.services.audit_log import audit_log_bg  # noqa: PLC0415
                audit_log_bg(
                    "cost_log_write_failed",
                    "cost_guard",
                    {
                        "provider": provider,
                        "model": model,
                        "phase": phase,
                        "cost_usd": float(cost_usd),
                        "error": str(e)[:300],
                        "error_type": type(e).__name__,
                    },
                    task_id=task_id,
                    severity="error",
                )
            except Exception as audit_exc:
                logger.debug(
                    "audit_log_bg(cost_log_write_failed) emit failed: %s",
                    audit_exc,
                )

    # ------------------------------------------------------------------
    # High-level helpers used by LLM provider plugins
    # ------------------------------------------------------------------
    #
    # The ``estimate`` / ``preflight`` / ``record`` triplet above is the
    # low-level surface — it takes a ``base_url`` and a caller-supplied
    # ``rate_table``, which is the right shape for the OpenAI-compat
    # provider where the same code targets vLLM (free) and OpenRouter
    # (cloud) interchangeably.
    #
    # Native cloud providers (Gemini, Anthropic) don't have a meaningful
    # ``base_url`` and source their rates from app_settings, not a
    # caller-built dict. The methods below paper over that — same
    # plugin-side ergonomics, same DB writes, just resolved differently.
    # New plugins that target a single cloud provider should use these.

    def _get_rate(self, provider: str, model: str, direction: str) -> float:
        """Resolve cost-per-1K-tokens for a provider/model/direction.

        Lookup order:
        1. Per-model override:
           ``plugin.llm_provider.<provider>.model.<model>.cost_per_1k_<direction>_usd``
        2. Provider default:
           ``plugin.llm_provider.<provider>.cost_per_1k_<direction>_usd``
        3. Built-in fallback (``_FALLBACK_RATE_PER_1K``) for known cloud
           providers; ``0.0`` for unknown ones.

        Returning ``0.0`` for unknown providers is intentional —
        misclassifying a local backend (e.g. an Ollama call routed via
        a stale provider name) shouldn't trip the budget guard. Real
        cloud providers must be in ``_KNOWN_CLOUD_PROVIDERS``.
        """
        if direction not in ("input", "output"):
            return 0.0

        per_model_key = (
            f"plugin.llm_provider.{provider}.model.{model}"
            f".cost_per_1k_{direction}_usd"
        )
        provider_key = (
            f"plugin.llm_provider.{provider}.cost_per_1k_{direction}_usd"
        )

        if self._site_config is not None:
            for key in (per_model_key, provider_key):
                try:
                    raw = self._site_config.get(key, "")
                except Exception:
                    raw = ""
                if raw:
                    try:
                        return float(raw)
                    except (TypeError, ValueError):
                        logger.warning(
                            "[COST_GUARD] non-numeric rate setting %r — skipping",
                            key,
                        )

        if provider in _KNOWN_CLOUD_PROVIDERS:
            return float(_FALLBACK_RATE_PER_1K.get(direction, 0.0))
        return 0.0

    async def estimate_cost(
        self,
        *,
        provider: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
    ) -> float:
        """Compute the dollar cost of a hypothetical call from token counts.

        Pure function over ``_get_rate`` — async only so plugins can
        ``await`` it uniformly with the budget check that follows.
        """
        in_rate = self._get_rate(provider, model, "input")
        out_rate = self._get_rate(provider, model, "output")
        in_cost = (max(0, int(prompt_tokens)) / 1000.0) * in_rate
        out_cost = (max(0, int(completion_tokens)) / 1000.0) * out_rate
        return in_cost + out_cost

    # ------------------------------------------------------------------
    # Electricity tracking — eco / grid-impact axis
    # ------------------------------------------------------------------
    #
    # Two tracks:
    #
    # - **Local providers (Ollama):** measure GPU power × call duration.
    #   ``estimate_local_kwh`` returns the kWh consumed by THIS call, and
    #   ``record_usage`` converts kWh → dollars via electricity_rate_kwh
    #   so the dashboard shows comparable $ for both axes.
    #
    # - **Cloud providers (Gemini, Anthropic, OpenAI*):** estimate
    #   data-center inference energy from per-model Wh/1K-token figures
    #   (``_DEFAULT_CLOUD_ENERGY_WH_PER_1K`` + app_settings overrides).
    #   The dollar cost is the API spend, not the electricity — but the
    #   kWh column lets us compare "Ollama on the 5090 vs Anthropic in
    #   us-east-1" on energy as well as dollars.

    def _get_energy_per_1k_wh(self, provider: str, model: str) -> float:
        """Resolve data-center inference energy in Wh per 1K tokens.

        Lookup order:
        1. Per-model override:
           ``plugin.llm_provider.<provider>.model.<model>.energy_per_1k_wh``
        2. Provider default override:
           ``plugin.llm_provider.<provider>.energy_per_1k_wh``
        3. Built-in default for the (provider, model) pair.
        4. ``_FALLBACK_ENERGY_WH_PER_1K`` for known cloud providers; 0.0
           for everything else (local backends pay zero on this axis).
        """
        per_model_key = (
            f"plugin.llm_provider.{provider}.model.{model}.energy_per_1k_wh"
        )
        provider_key = f"plugin.llm_provider.{provider}.energy_per_1k_wh"

        if self._site_config is not None:
            for key in (per_model_key, provider_key):
                try:
                    raw = self._site_config.get(key, "")
                except Exception:
                    raw = ""
                if raw:
                    try:
                        return float(raw)
                    except (TypeError, ValueError):
                        logger.warning(
                            "[COST_GUARD] non-numeric energy setting %r — skipping",
                            key,
                        )

        provider_defaults = _DEFAULT_CLOUD_ENERGY_WH_PER_1K.get(provider, {})
        if model in provider_defaults:
            return float(provider_defaults[model])

        if provider in _KNOWN_CLOUD_PROVIDERS:
            return _FALLBACK_ENERGY_WH_PER_1K
        return 0.0

    async def estimate_cloud_kwh(
        self,
        *,
        provider: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
    ) -> float:
        """Cloud-side energy estimate in kWh for an LLM call.

        Treats input and output tokens as equivalent on the energy
        axis — most published research collapses them, and the
        compute split (prefill vs decode) is provider-internal.
        """
        wh_per_1k = self._get_energy_per_1k_wh(provider, model)
        total_tokens = max(0, int(prompt_tokens)) + max(0, int(completion_tokens))
        return (total_tokens / 1000.0) * wh_per_1k / 1000.0

    def estimate_local_kwh(self, *, duration_ms: int | None) -> float:
        """Local-side energy estimate in kWh from GPU power × duration.

        Reads ``gpu_power_watts`` from app_settings (auto-refreshed
        daily by ``UpdateUtilityRatesJob`` from nvidia-smi). Defaults
        to 450 W if unset — conservative for an RTX 5090 under load.
        Returns 0.0 when duration is unknown rather than guessing.
        """
        if not duration_ms or duration_ms <= 0:
            return 0.0
        watts = self._limit("gpu_power_watts", 450.0)
        seconds = float(duration_ms) / 1000.0
        return (watts * seconds) / 3_600_000.0

    def _electricity_rate_kwh(self) -> float:
        """Read ``electricity_rate_kwh`` from app_settings (USD/kWh).

        Defaults to the EIA 2024 residential US average ($0.16/kWh)
        when the value hasn't been refreshed yet. ``UpdateUtilityRatesJob``
        keeps this current via the EIA API on a 24h cadence.
        """
        return self._limit("electricity_rate_kwh", 0.16)

    def kwh_to_usd(self, kwh: float) -> float:
        """Convert energy to dollar cost at the current electricity rate."""
        return float(kwh) * self._electricity_rate_kwh()

    async def check_budget(
        self,
        *,
        provider: str,
        model: str,
        estimated_cost_usd: float,
    ) -> None:
        """Raise :class:`CostGuardExhausted` if a call at this cost would
        exceed the daily or monthly cap.

        Three checks, in order — the first that trips wins:
        - ``daily_estimate``: the estimate alone > daily limit
          (a single call this expensive can't ever fit).
        - ``daily``: current daily spend + estimate > daily limit.
        - ``monthly``: current monthly spend + estimate > monthly limit.

        The exception carries ``provider`` and ``model`` so the
        dispatcher's fallback logic can attribute the block to a
        specific paid provider and route to a free one without
        re-parsing the message.
        """
        estimated = float(estimated_cost_usd or 0.0)
        if estimated <= 0.0:
            return

        daily_limit = self._limit("daily_spend_limit_usd", _DEFAULT_DAILY_API_LIMIT_USD)
        monthly_limit = self._limit("monthly_spend_limit_usd", _DEFAULT_MONTHLY_API_LIMIT_USD)

        if daily_limit > 0 and estimated > daily_limit:
            raise CostGuardExhausted(
                f"Estimated call cost ${estimated:.4f} exceeds daily cap "
                f"${daily_limit:.2f} on its own — refusing.",
                scope="daily_estimate",
                spent_usd=0.0,
                limit_usd=daily_limit,
                provider=provider,
                model=model,
            )

        # Enforcement path: read STRICT so a cost_logs query failure fails
        # CLOSED (raises) instead of silently reading $0 and admitting
        # unbounded cloud spend — the same fail-open bug preflight() already
        # guards against (audit M4). check_budget is the helper the cloud
        # providers + dispatcher use, so it must share the fail-closed posture.
        try:
            daily_bd = await self._daily_breakdown(strict=True)
        except CostGuardExhausted:
            raise
        except Exception as e:
            raise CostGuardExhausted(
                f"Cost-guard daily-spend read failed; failing closed "
                f"(budget unverifiable): {e}",
                scope="unknown",
                spent_usd=0.0,
                limit_usd=daily_limit,
                provider=provider,
                model=model,
            ) from e
        daily_api = daily_bd.api_usd
        if daily_limit > 0 and (daily_api + estimated) > daily_limit:
            raise CostGuardExhausted(
                f"Daily spend cap reached: ${daily_api:.4f} + ${estimated:.4f} "
                f"> ${daily_limit:.2f}",
                scope="daily",
                spent_usd=daily_api,
                limit_usd=daily_limit,
                provider=provider,
                model=model,
            )

        try:
            monthly_bd = await self._monthly_breakdown(strict=True)
        except CostGuardExhausted:
            raise
        except Exception as e:
            raise CostGuardExhausted(
                f"Cost-guard monthly-spend read failed; failing closed "
                f"(budget unverifiable): {e}",
                scope="unknown",
                spent_usd=0.0,
                limit_usd=monthly_limit,
                provider=provider,
                model=model,
            ) from e
        monthly_api = monthly_bd.api_usd
        if monthly_limit > 0 and (monthly_api + estimated) > monthly_limit:
            raise CostGuardExhausted(
                f"Monthly spend cap reached: ${monthly_api:.4f} + "
                f"${estimated:.4f} > ${monthly_limit:.2f}",
                scope="monthly",
                spent_usd=monthly_api,
                limit_usd=monthly_limit,
                provider=provider,
                model=model,
            )

        # Soft alert — total axis (total_usd) against the TOTAL-axis throttle
        # budget, not the API cap above; advisory (log + finding), never blocks.
        self._emit_soft_alert(
            daily_total=daily_bd.total_usd,
            daily_api=daily_api,
            estimate=estimated,
            api_limit=daily_limit,
            provider=provider,
            model=model,
        )

    async def record_usage(
        self,
        *,
        provider: str,
        model: str,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        cost_usd: float | None = None,
        phase: str = "llm_call",
        task_id: str | None = None,
        success: bool = True,
        duration_ms: int | None = None,
        electricity_kwh: float | None = None,
        is_local: bool = False,
    ) -> float:
        """Plugin-friendly wrapper around :meth:`record`.

        Differs from ``record`` in three ways:
        - ``cost_usd`` is optional. When ``None``, it is filled in by
          :meth:`estimate_cost` for cloud providers or by
          ``kwh_to_usd(electricity_kwh)`` for local providers — every
          row in cost_logs gets a real dollar figure.
        - ``electricity_kwh`` is optional. When ``None``, it is filled
          in by :meth:`estimate_cloud_kwh` for cloud providers or
          :meth:`estimate_local_kwh` for local ones. Either axis can
          be supplied if the caller has measured numbers.
        - ``is_local=True`` switches the auto-estimate to the
          power×duration path. Cloud providers leave it ``False``.
        - Returns the persisted dollar cost so callers can log it
          without re-querying.
        """
        if electricity_kwh is None:
            if is_local:
                electricity_kwh = self.estimate_local_kwh(duration_ms=duration_ms)
            else:
                electricity_kwh = await self.estimate_cloud_kwh(
                    provider=provider,
                    model=model,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                )

        if cost_usd is None:
            if is_local:
                # Local cost on the API axis is $0 — electricity is tracked via
                # electricity_kwh (attribution) + the brain's measured rows (the
                # bill). Do NOT bill per-call electricity onto cost_usd
                # (cost-control attribution spec, P1 invariant).
                cost_usd = 0.0
            else:
                cost_usd = await self.estimate_cost(
                    provider=provider,
                    model=model,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                )
        await self.record(
            provider=provider,
            model=model,
            cost_usd=float(cost_usd),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            phase=phase,
            task_id=task_id,
            success=success,
            duration_ms=duration_ms,
            electricity_kwh=electricity_kwh,
        )
        return float(cost_usd)
