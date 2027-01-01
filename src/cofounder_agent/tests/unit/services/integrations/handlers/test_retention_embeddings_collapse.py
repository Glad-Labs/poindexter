"""Tests for the embeddings_collapse retention handler."""

from __future__ import annotations

import json
from typing import Any

import pytest

# ---------------------------------------------------------------------------
# Helpers — minimal asyncpg pool substitute
# ---------------------------------------------------------------------------


def _vec(direction: str, jitter: float = 0.0, dim: int = 8) -> list[float]:
    """Two distinguishable direction vectors for k-means tests."""
    base = [0.0] * dim
    if direction == "A":
        base[0] = 1.0 + jitter
        base[1] = jitter * 0.1
    else:  # "B"
        base[dim - 1] = 1.0 + jitter
        base[dim - 2] = jitter * 0.1
    return base


def _vec_str(v: list[float]) -> str:
    return "[" + ",".join(repr(float(x)) for x in v) + "]"


def _embedding_row(
    row_id: int,
    source_id: str,
    vector: list[float],
    *,
    preview: str | None = None,
) -> dict[str, Any]:
    return {
        "id": row_id,
        "source_id": source_id,
        "text_preview": preview or f"preview for {source_id}",
        "metadata": json.dumps({"origin": "test"}),
        "embedding": _vec_str(vector),
        "embedding_model": "nomic-embed-text",
        "writer": "test",
        "origin_path": None,
    }


class _TxCtx:
    def __init__(self, conn: _RecordingConn):
        self.conn = conn

    async def __aenter__(self):
        self.conn.in_tx = True
        self.conn.tx_deletes = []
        self.conn.tx_inserts = []
        return None

    async def __aexit__(self, exc_type, exc, tb):
        if exc_type is not None:
            self.conn.tx_deletes = []
            self.conn.tx_inserts = []
        else:
            self.conn.pool.inserted.extend(self.conn.tx_inserts)
            self.conn.pool.deleted_ids.extend(self.conn.tx_deletes)
        self.conn.in_tx = False
        return False


class _RecordingConn:
    def __init__(self, pool: FakePool):
        self.pool = pool
        self.in_tx = False
        self.tx_inserts: list[dict[str, Any]] = []
        self.tx_deletes: list[int] = []

    def transaction(self) -> _TxCtx:
        return _TxCtx(self)

    async def fetch(self, query: str, *args: Any) -> list[dict[str, Any]]:
        self.pool.last_fetch_query = query
        self.pool.last_fetch_args = args
        if "FROM embeddings" in query and "source_table = $1" in query:
            return list(self.pool.candidate_rows)
        return []

    async def fetchrow(self, query: str, *args: Any) -> Any:
        if "INSERT INTO embeddings" in query:
            self.pool.insert_attempts += 1
            if self.pool.fail_insert:
                raise RuntimeError("simulated insert failure")
            rec = {
                "source_table": args[0],
                "source_id": args[1],
                "content_hash": args[2],
                "text_preview": args[3],
                "embedding_model": args[4],
                "embedding": args[5],
                "metadata": args[6],
                "id": 9000 + self.pool.insert_attempts,
            }
            self.tx_inserts.append(rec)
            return {"id": rec["id"]}
        return None

    async def fetchval(self, query: str, *args: Any) -> Any:
        if "SELECT 1 FROM embeddings" in query:
            if self.pool.fail_verify:
                return None
            row_id = args[0]
            return 1 if any(r["id"] == row_id for r in self.tx_inserts) else None
        return None

    async def execute(self, query: str, *args: Any) -> str:
        if "DELETE FROM embeddings" in query:
            self.tx_deletes.append(args[0])
            return "DELETE 1"
        return "OK"


class _AcquireCtx:
    def __init__(self, pool: FakePool):
        self.pool = pool

    async def __aenter__(self) -> _RecordingConn:
        return _RecordingConn(self.pool)

    async def __aexit__(self, *_: Any) -> None:
        return None


class FakePool:
    def __init__(
        self,
        *,
        candidate_rows: list[dict[str, Any]] | None = None,
        fail_verify: bool = False,
        fail_insert: bool = False,
    ):
        self.candidate_rows = list(candidate_rows or [])
        self.fail_verify = fail_verify
        self.fail_insert = fail_insert
        self.inserted: list[dict[str, Any]] = []
        self.deleted_ids: list[int] = []
        self.insert_attempts = 0
        self.last_fetch_query: str = ""
        self.last_fetch_args: tuple[Any, ...] = ()

    def acquire(self) -> _AcquireCtx:
        return _AcquireCtx(self)


def _make_row(*, source_table: str = "claude_sessions", **config_overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {
        "source_table": source_table,
        "age_days": 90,
        "cluster_size": 2,
        "summary_provider": "joined_preview",  # avoid LLM in unit tests
        "summary_timeout_s": 30,
        **config_overrides,
    }
    return {"name": f"embeddings.collapse.{source_table}", "config": config}


# ---------------------------------------------------------------------------
# Handler contract tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_missing_source_table_raises():
    from poindexter.services.integrations.handlers.retention_embeddings_collapse import (
        embeddings_collapse,
    )

    pool = FakePool()
    row: dict[str, Any] = {"name": "embeddings.collapse.test", "config": {}}
    with pytest.raises((ValueError, KeyError)):
        await embeddings_collapse(None, site_config=None, row=row, pool=pool)


@pytest.mark.asyncio
async def test_insufficient_candidates_returns_zeros():
    """A single candidate row is not clustered — clustering needs >= 2."""
    from poindexter.services.integrations.handlers.retention_embeddings_collapse import (
        embeddings_collapse,
    )

    pool = FakePool(candidate_rows=[_embedding_row(1, "s1", _vec("A"))])
    row = _make_row(source_table="claude_sessions")
    result = await embeddings_collapse(None, site_config=None, row=row, pool=pool)

    assert result["deleted"] == 0
    assert result["summarized"] == 0
    assert result["clusters"] == 0
    assert result["source_table"] == "claude_sessions"
    assert pool.insert_attempts == 0


@pytest.mark.asyncio
async def test_empty_candidates_returns_zeros():
    from poindexter.services.integrations.handlers.retention_embeddings_collapse import (
        embeddings_collapse,
    )

    pool = FakePool(candidate_rows=[])
    row = _make_row(source_table="brain")
    result = await embeddings_collapse(None, site_config=None, row=row, pool=pool)

    assert result["deleted"] == 0
    assert result["summarized"] == 0
    assert result["clusters"] == 0


@pytest.mark.asyncio
async def test_two_clusters_writes_summaries_and_deletes_originals():
    """8 rows in two clear directions, cluster_size=4 (target rows/cluster)
    → 8 // 4 = 2 clusters → 2 summary writes + 8 deletes."""
    from poindexter.services.integrations.handlers.retention_embeddings_collapse import (
        embeddings_collapse,
    )

    low = [_embedding_row(i, f"low-{i}", _vec("A", jitter=i * 0.001)) for i in range(4)]
    high = [_embedding_row(10 + i, f"high-{i}", _vec("B", jitter=i * 0.001)) for i in range(4)]
    pool = FakePool(candidate_rows=low + high)
    row = _make_row(source_table="claude_sessions", cluster_size=4)

    result = await embeddings_collapse(None, site_config=None, row=row, pool=pool)

    assert result["summarized"] == 2
    assert result["deleted"] == 8
    assert result["clusters"] == 2
    assert result["source_table"] == "claude_sessions"
    assert result["batch_size"] == 500  # default, not overridden in _make_row
    assert len(pool.inserted) == 2
    for summary in pool.inserted:
        meta = json.loads(summary["metadata"])
        assert meta["is_summary"] is True
        assert meta["collapsed_count"] >= 2


@pytest.mark.asyncio
async def test_cluster_count_scales_with_volume_not_capped_at_cluster_size():
    """poindexter regression: cluster COUNT must grow with the candidate
    pool for a fixed cluster_size, not clamp at cluster_size forever.

    40 rows (20 low + 20 high), cluster_size=4 → expect ~10 clusters
    (40 // 4), never the old buggy behaviour of capping at cluster_size=4
    total clusters regardless of how many rows exist.
    """
    from poindexter.services.integrations.handlers.retention_embeddings_collapse import (
        embeddings_collapse,
    )

    low = [_embedding_row(i, f"low-{i}", _vec("A", jitter=i * 0.0001)) for i in range(20)]
    high = [_embedding_row(100 + i, f"high-{i}", _vec("B", jitter=i * 0.0001)) for i in range(20)]
    pool = FakePool(candidate_rows=low + high)
    row = _make_row(source_table="claude_sessions", cluster_size=4)

    result = await embeddings_collapse(None, site_config=None, row=row, pool=pool)

    assert result["clusters"] > 4  # old formula would have clamped to 4
    assert result["deleted"] == 40
    # every original row must have landed in exactly one surviving summary
    assert sum(
        json.loads(s["metadata"])["collapsed_count"] for s in pool.inserted
    ) == 40


@pytest.mark.asyncio
async def test_batch_size_limits_candidate_fetch():
    """config.batch_size must reach the SQL LIMIT clause, and the returned
    dict must echo it back for observability."""
    from poindexter.services.integrations.handlers.retention_embeddings_collapse import (
        embeddings_collapse,
    )

    low = [_embedding_row(i, f"low-{i}", _vec("A", jitter=i * 0.001)) for i in range(4)]
    high = [_embedding_row(10 + i, f"high-{i}", _vec("B", jitter=i * 0.001)) for i in range(4)]
    pool = FakePool(candidate_rows=low + high)
    row = _make_row(source_table="claude_sessions", cluster_size=4, batch_size=250)

    result = await embeddings_collapse(None, site_config=None, row=row, pool=pool)

    assert result["batch_size"] == 250
    assert pool.last_fetch_args[-1] == 250
    assert "LIMIT $3" in pool.last_fetch_query


@pytest.mark.asyncio
async def test_batch_size_defaults_when_unset():
    from poindexter.services.integrations.handlers.retention_embeddings_collapse import (
        _DEFAULT_BATCH_SIZE,
        embeddings_collapse,
    )

    pool = FakePool(candidate_rows=[])
    row = _make_row(source_table="claude_sessions", cluster_size=4)
    row["config"].pop("batch_size", None)

    result = await embeddings_collapse(None, site_config=None, row=row, pool=pool)

    assert result["batch_size"] == _DEFAULT_BATCH_SIZE


# ---------------------------------------------------------------------------
# _choose_cluster_count — pure function
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("n", "cluster_size", "expected"),
    [
        (0, 8, 0),
        (1, 8, 2),  # caller never invokes with n<2; floors at 2 if it did
        (8, 8, 2),  # small pool floors at 2, matching prior small-N behaviour
        (16, 8, 2),
        (40, 4, 10),  # scales with volume — the regression this whole fix is for
        (4000, 8, 500),
        (10, 0, 10),  # degenerate cluster_size=0 clamps to 1 (no ZeroDivisionError)
    ],
)
def test_choose_cluster_count(n, cluster_size, expected):
    from poindexter.services.integrations.handlers.retention_embeddings_collapse import (
        _choose_cluster_count,
    )

    assert _choose_cluster_count(n, cluster_size) == expected


@pytest.mark.asyncio
async def test_policy_row_prompt_template_reaches_llm_summarizer(monkeypatch):
    """poindexter#829: the per-policy-row ``config.prompt_template`` must be
    threaded through to ``build_summary_text_via_llm`` (where an explicit
    template wins over the ``memory.collapse_old_embeddings.summary``
    catalog default)."""
    from unittest.mock import AsyncMock

    from poindexter.services.integrations.handlers import retention_embeddings_collapse as mod

    low = [_embedding_row(i, f"low-{i}", _vec("A", jitter=i * 0.001)) for i in range(4)]
    pool = FakePool(candidate_rows=low)
    row = _make_row(
        source_table="claude_sessions",
        cluster_size=2,
        summary_provider="ollama",
        summary_model="test-model",
        prompt_template="POLICY ROW TEMPLATE: {n} {source_table} {joined}",
    )

    llm_mock = AsyncMock(return_value="an llm summary")
    monkeypatch.setattr(mod, "build_summary_text_via_llm", llm_mock)

    result = await mod.embeddings_collapse(None, site_config=None, row=row, pool=pool)

    assert result["summarized"] >= 1
    assert llm_mock.await_count >= 1
    for call in llm_mock.await_args_list:
        assert call.kwargs["prompt_template"] == (
            "POLICY ROW TEMPLATE: {n} {source_table} {joined}"
        )


@pytest.mark.asyncio
async def test_no_prompt_template_config_passes_none_to_llm_summarizer(monkeypatch):
    """Without a per-policy-row override the handler passes None — the
    catalog default resolves downstream in build_summary_text_via_llm."""
    from unittest.mock import AsyncMock

    from poindexter.services.integrations.handlers import retention_embeddings_collapse as mod

    low = [_embedding_row(i, f"low-{i}", _vec("A", jitter=i * 0.001)) for i in range(4)]
    pool = FakePool(candidate_rows=low)
    row = _make_row(
        source_table="claude_sessions",
        cluster_size=2,
        summary_provider="ollama",
        summary_model="test-model",
    )

    llm_mock = AsyncMock(return_value="an llm summary")
    monkeypatch.setattr(mod, "build_summary_text_via_llm", llm_mock)

    await mod.embeddings_collapse(None, site_config=None, row=row, pool=pool)

    assert llm_mock.await_count >= 1
    for call in llm_mock.await_args_list:
        assert call.kwargs["prompt_template"] is None


@pytest.mark.asyncio
async def test_transaction_rollback_on_verify_failure_leaves_rows():
    """Verify failure inside the transaction must roll back — no committed writes."""
    from poindexter.services.integrations.handlers.retention_embeddings_collapse import (
        embeddings_collapse,
    )

    low = [_embedding_row(i, f"low-{i}", _vec("A", jitter=i * 0.001)) for i in range(3)]
    high = [_embedding_row(10 + i, f"high-{i}", _vec("B", jitter=i * 0.001)) for i in range(3)]
    pool = FakePool(candidate_rows=low + high, fail_verify=True)
    row = _make_row(source_table="claude_sessions", cluster_size=2)

    result = await embeddings_collapse(None, site_config=None, row=row, pool=pool)

    assert pool.insert_attempts >= 1
    assert pool.inserted == []
    assert pool.deleted_ids == []
    assert result["deleted"] == 0
    assert result["summarized"] == 0


# ---------------------------------------------------------------------------
# Pure function tests
# ---------------------------------------------------------------------------


def test_kmeans_separates_two_obvious_clusters():
    from poindexter.services.integrations.handlers.retention_embeddings_collapse import (
        kmeans_cluster,
    )

    low = [_vec("A", jitter=i * 0.001) for i in range(5)]
    high = [_vec("B", jitter=i * 0.001) for i in range(5)]
    assignments, centroids = kmeans_cluster(low + high, 2)

    assert len(assignments) == 10
    assert len(set(assignments[:5])) == 1
    assert len(set(assignments[5:])) == 1
    assert assignments[0] != assignments[5]
    assert len(centroids) == 2


def test_kmeans_centroid_is_the_unit_mean_of_its_members():
    import math

    from poindexter.services.integrations.handlers.retention_embeddings_collapse import (
        kmeans_cluster,
    )

    _, centroids = kmeans_cluster([[1.0, 0.0], [0.0, 1.0]], 1)

    assert centroids[0] == pytest.approx([math.sqrt(0.5), math.sqrt(0.5)])


@pytest.mark.asyncio
async def test_grouping_runs_off_the_event_loop(monkeypatch):
    """Inline, it froze the whole worker for over a minute every morning."""
    import threading

    from poindexter.services.integrations.handlers import (
        retention_embeddings_collapse as mod,
    )

    ran_on: list[int] = []
    real = mod.kmeans_cluster

    def spy(vectors, k):
        ran_on.append(threading.get_ident())
        return real(vectors, k)

    monkeypatch.setattr(mod, "kmeans_cluster", spy)
    rows = [_embedding_row(i, f"s{i}", _vec("A", jitter=i * 0.01)) for i in range(4)]
    await mod.embeddings_collapse(
        None, site_config=None, row=_make_row(), pool=FakePool(candidate_rows=rows),
    )

    assert len(ran_on) == 1
    assert ran_on[0] != threading.get_ident()


def test_build_summary_text_truncates_long_preview():
    from poindexter.services.integrations.handlers.retention_embeddings_collapse import (
        build_summary_text,
    )

    long_preview = "x" * 400
    result = build_summary_text([long_preview, "short"], chars_per_member=50)
    parts = result.split(" | ")
    assert len(parts) == 2
    assert parts[0].endswith("...")
    assert len(parts[0]) <= 53  # 50 + "..."


# ---------------------------------------------------------------------------
# build_summary_text_via_llm — dispatcher routing (poindexter#827 sweep)
# ---------------------------------------------------------------------------


class TestSummaryViaLLMDispatch:
    """The collapse summarizer routes through dispatch_complete — the
    direct-OllamaClient path it replaces was a dispatcher bypass."""

    @pytest.mark.asyncio
    async def test_dispatches_with_pool(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch

        from poindexter.services.integrations.handlers.retention_embeddings_collapse import (
            build_summary_text_via_llm,
        )

        dispatch_mock = AsyncMock(
            return_value=SimpleNamespace(text="A dense factual summary."),
        )
        with patch(
            "poindexter.services.llm_providers.dispatcher.dispatch_complete", dispatch_mock,
        ):
            out = await build_summary_text_via_llm(
                ["preview one", "preview two"],
                source_table="brain",
                model="gemma3:12b",
                timeout_s=30,
                pool="POOL",
            )

        assert out == "A dense factual summary."
        kwargs = dispatch_mock.call_args.kwargs
        assert kwargs["pool"] == "POOL"
        assert kwargs["model"] == "gemma3:12b"
        assert kwargs["phase"] == "retention_embeddings_collapse"

    @pytest.mark.asyncio
    async def test_no_pool_skips_llm(self):
        from unittest.mock import AsyncMock, patch

        from poindexter.services.integrations.handlers.retention_embeddings_collapse import (
            build_summary_text_via_llm,
        )

        dispatch_mock = AsyncMock()
        with patch(
            "poindexter.services.llm_providers.dispatcher.dispatch_complete", dispatch_mock,
        ):
            out = await build_summary_text_via_llm(
                ["preview"], source_table="brain", model="m", timeout_s=30,
            )

        assert out is None
        dispatch_mock.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_dispatch_error_returns_none(self):
        from unittest.mock import AsyncMock, patch

        from poindexter.services.integrations.handlers.retention_embeddings_collapse import (
            build_summary_text_via_llm,
        )

        with patch(
            "poindexter.services.llm_providers.dispatcher.dispatch_complete",
            AsyncMock(side_effect=RuntimeError("provider down")),
        ):
            out = await build_summary_text_via_llm(
                ["preview"], source_table="brain", model="m", timeout_s=30,
                pool="POOL",
            )

        assert out is None


@pytest.mark.asyncio
async def test_summary_model_falls_back_to_the_memory_summarizer_setting(monkeypatch):
    """No model name lives in code (2026-10-09: a literal ``phi4:14b`` default
    kept this job on phi4 after the memory summarizer moved). A policy without
    ``summary_model`` uses ``memory_compression_summary_model``."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from poindexter.services.integrations.handlers import retention_embeddings_collapse as mod

    low = [_embedding_row(i, f"low-{i}", _vec("A", jitter=i * 0.001)) for i in range(4)]
    pool = FakePool(candidate_rows=low)
    row = _make_row(source_table="claude_sessions", cluster_size=2, summary_provider="ollama")
    sc = SimpleNamespace(get=lambda k, d="": {"memory_compression_summary_model": "ollama/judge"}.get(k, d))
    llm_mock = AsyncMock(return_value="an llm summary")
    monkeypatch.setattr(mod, "build_summary_text_via_llm", llm_mock)

    await mod.embeddings_collapse(None, site_config=sc, row=row, pool=pool)

    assert llm_mock.await_count >= 1
    assert all(c.kwargs["model"] == "ollama/judge" for c in llm_mock.await_args_list)


@pytest.mark.asyncio
async def test_no_model_anywhere_refuses_to_run_and_deletes_nothing(monkeypatch):
    """An LLM policy with no model used to fall back to the joined-preview
    heuristic and delete the raw rows behind it. It now refuses to run."""
    from unittest.mock import AsyncMock

    from poindexter.services.integrations.handlers import retention_embeddings_collapse as mod

    low = [_embedding_row(i, f"low-{i}", _vec("A", jitter=i * 0.001)) for i in range(4)]
    pool = FakePool(candidate_rows=low)
    row = _make_row(source_table="claude_sessions", cluster_size=2, summary_provider="ollama")
    llm_mock = AsyncMock(return_value="an llm summary")
    monkeypatch.setattr(mod, "build_summary_text_via_llm", llm_mock)

    with pytest.raises(mod.SummaryUnavailable, match="no summary model"):
        await mod.embeddings_collapse(None, site_config=None, row=row, pool=pool)

    llm_mock.assert_not_awaited()
    assert pool.inserted == []
    assert pool.deleted_ids == []


def _two_clusters() -> list[dict[str, Any]]:
    low = [_embedding_row(i, f"low-{i}", _vec("A", jitter=i * 0.001)) for i in range(4)]
    high = [_embedding_row(10 + i, f"high-{i}", _vec("B", jitter=i * 0.001)) for i in range(4)]
    return low + high


@pytest.mark.asyncio
async def test_a_failed_summary_deletes_nothing_and_fails_the_policy(monkeypatch):
    """2026-12-19: the summary model was not installed after a restore. Every
    call failed, the handler wrote 74 joined-preview rows and DELETED 1,499
    vectors behind them. No summary must mean no deletion, and the run must
    fail so the policy's ``last_error`` says why."""
    from unittest.mock import AsyncMock

    from poindexter.services.integrations.handlers import retention_embeddings_collapse as mod

    pool = FakePool(candidate_rows=_two_clusters())
    row = _make_row(
        source_table="claude_sessions", cluster_size=4,
        summary_provider="ollama", summary_model="ollama/not-installed",
    )
    llm_mock = AsyncMock(return_value=None)
    monkeypatch.setattr(mod, "build_summary_text_via_llm", llm_mock)

    with pytest.raises(mod.SummaryUnavailable, match="Nothing was deleted"):
        await mod.embeddings_collapse(None, site_config=None, row=row, pool=pool)

    assert llm_mock.await_count == 2
    assert pool.insert_attempts == 0
    assert pool.inserted == []
    assert pool.deleted_ids == []


@pytest.mark.asyncio
async def test_one_failed_summary_leaves_only_that_cluster(monkeypatch):
    from unittest.mock import AsyncMock

    from poindexter.services.integrations.handlers import retention_embeddings_collapse as mod

    pool = FakePool(candidate_rows=_two_clusters())
    row = _make_row(
        source_table="claude_sessions", cluster_size=4,
        summary_provider="ollama", summary_model="ollama/judge",
    )
    llm_mock = AsyncMock(side_effect=[None, "a real summary"])
    monkeypatch.setattr(mod, "build_summary_text_via_llm", llm_mock)

    result = await mod.embeddings_collapse(None, site_config=None, row=row, pool=pool)

    assert result["summarized"] == 1
    assert result["summary_failures"] == 1
    assert result["deleted"] == 4
    assert len(pool.inserted) == 1
    assert pool.inserted[0]["text_preview"] == "a real summary"
    # The four deleted rows are one whole cluster; the other is untouched.
    deleted = set(pool.deleted_ids)
    assert deleted in ({0, 1, 2, 3}, {10, 11, 12, 13})


@pytest.mark.asyncio
async def test_a_run_stops_after_consecutive_failed_summaries(monkeypatch):
    """Each failed call waits out the model timeout; a dead model must not
    cost one timeout per cluster for the whole batch."""
    from unittest.mock import AsyncMock

    from poindexter.services.integrations.handlers import retention_embeddings_collapse as mod

    def _axis(axis: int, jitter: float) -> list[float]:
        v = [0.0] * 8
        v[axis] = 1.0 + jitter
        return v

    # Six pairs on six different axes: six clusters of two.
    rows = [
        _embedding_row(axis * 10 + i, f"axis{axis}-{i}", _axis(axis, i * 0.001))
        for axis in range(6)
        for i in range(2)
    ]
    pool = FakePool(candidate_rows=rows)
    row = _make_row(
        source_table="claude_sessions", cluster_size=2,
        summary_provider="ollama", summary_model="ollama/down",
        max_consecutive_summary_failures=2,
    )
    llm_mock = AsyncMock(return_value=None)
    monkeypatch.setattr(mod, "build_summary_text_via_llm", llm_mock)

    with pytest.raises(mod.SummaryUnavailable):
        await mod.embeddings_collapse(None, site_config=None, row=row, pool=pool)

    assert llm_mock.await_count == 2
    assert pool.deleted_ids == []


@pytest.mark.asyncio
async def test_the_heuristic_still_runs_when_the_policy_names_it():
    """``summary_provider=joined_preview`` is an operator choosing the lossy
    summary; that path is unchanged."""
    from poindexter.services.integrations.handlers.retention_embeddings_collapse import (
        embeddings_collapse,
    )

    pool = FakePool(candidate_rows=_two_clusters())
    row = _make_row(source_table="claude_sessions", cluster_size=4)

    result = await embeddings_collapse(None, site_config=None, row=row, pool=pool)

    assert result["summarized"] == 2
    assert result["deleted"] == 8
    assert result["summary_failures"] == 0
