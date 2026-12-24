"""
Unit tests for services/migrations/__init__.py — run_migrations().

Tests cover:
- No pool returns False
- No migration files returns True
- Already-applied migrations are skipped
- New migration is applied and recorded
- A file with neither up() nor run_migration() stops the run
- Any failure stops the run (fail closed, #697)
"""

import asyncio
import types
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def _run(coro):
    """Run an async coroutine. Uses asyncio.run() so each test gets a fresh
    event loop — works regardless of what prior tests did to the main
    thread's default loop."""
    return asyncio.run(coro)


def _make_pool(already_applied=None, fetchval_side_effect=None):
    """Build a minimal asyncpg pool mock."""
    conn = AsyncMock()
    conn.execute = AsyncMock(return_value=None)
    if fetchval_side_effect is not None:
        conn.fetchval = AsyncMock(side_effect=fetchval_side_effect)
    else:
        # Default: first call returns None (not applied), subsequent return migration id
        conn.fetchval = AsyncMock(return_value=already_applied)

    # Context manager for acquire()
    pool = MagicMock()
    pool.acquire = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=None)
    return pool, conn


def _make_db_service(pool=None):
    db = MagicMock()
    db.pool = pool
    return db


@pytest.mark.unit
class TestRunMigrationsNoDB:
    def test_no_database_service_returns_false(self):
        from poindexter.services.migrations import run_migrations

        result = _run(run_migrations(None))
        assert result is False

    def test_no_pool_returns_false(self):
        from poindexter.services.migrations import run_migrations

        db = _make_db_service(pool=None)
        result = _run(run_migrations(db))
        assert result is False


@pytest.mark.unit
class TestRunMigrationsNoFiles:
    def test_no_migration_files_returns_true(self):
        from poindexter.services.migrations import run_migrations

        pool, conn = _make_pool()
        db = _make_db_service(pool=pool)
        # Patch glob to return empty list
        with patch("poindexter.services.migrations.Path.glob", return_value=iter([])):
            result = _run(run_migrations(db))
        assert result is True

    def test_creates_tracking_table_even_when_no_files(self):
        from poindexter.services.migrations import run_migrations

        pool, conn = _make_pool()
        db = _make_db_service(pool=pool)
        with patch("poindexter.services.migrations.Path.glob", return_value=iter([])):
            _run(run_migrations(db))
        # The _MIGRATIONS_TABLE_SQL execute should have been called
        conn.execute.assert_called()


@pytest.mark.unit
class TestRunMigrationsAlreadyApplied:
    def test_already_applied_migrations_are_skipped(self):
        from poindexter.services.migrations import run_migrations

        mock_file = MagicMock(spec=Path)
        mock_file.name = "0001_initial.py"

        pool, conn = _make_pool(already_applied=42)  # fetchval returns existing id
        db = _make_db_service(pool=pool)

        with patch("poindexter.services.migrations.Path.glob", return_value=iter([mock_file])):
            result = _run(run_migrations(db))

        assert result is True
        # up() was never called (no importlib.util.spec_from_file_location call needed)


@pytest.mark.unit
class TestRunMigrationsNewMigration:
    def test_new_migration_is_applied_and_recorded(self):
        from poindexter.services.migrations import run_migrations

        mock_file = MagicMock(spec=Path)
        mock_file.name = "0001_initial.py"

        pool, conn = _make_pool(already_applied=None)  # not yet applied
        db = _make_db_service(pool=pool)

        # Build a fake migration module with up()
        mock_module = types.SimpleNamespace(up=AsyncMock(return_value=None))
        mock_spec = MagicMock()
        mock_spec.loader.exec_module = MagicMock()

        with patch("poindexter.services.migrations.Path.glob", return_value=iter([mock_file])):
            with patch(
                "poindexter.services.migrations.importlib.util.spec_from_file_location", return_value=mock_spec
            ):
                with patch(
                    "poindexter.services.migrations.importlib.util.module_from_spec", return_value=mock_module
                ):
                    result = _run(run_migrations(db))

        assert result is True
        mock_module.up.assert_awaited_once_with(pool)

    def test_migration_with_nothing_to_run_stops_the_boot(self):
        """Skipping it booted on a schema the code did not match, and left no
        schema_migrations row to show for it (poindexter#643)."""
        from poindexter.services.migrations import run_migrations

        mock_file = MagicMock(spec=Path)
        mock_file.name = "0002_no_up.py"

        pool, conn = _make_pool(already_applied=None)
        db = _make_db_service(pool=pool)

        # Module has no up() function
        mock_module = types.SimpleNamespace()
        mock_spec = MagicMock()
        mock_spec.loader.exec_module = MagicMock()

        with patch("poindexter.services.migrations.Path.glob", return_value=iter([mock_file])):
            with patch(
                "poindexter.services.migrations.importlib.util.spec_from_file_location", return_value=mock_spec
            ):
                with patch(
                    "poindexter.services.migrations.importlib.util.module_from_spec", return_value=mock_module
                ):
                    with pytest.raises(RuntimeError, match="0002_no_up.py defines neither"):
                        _run(run_migrations(db))

        assert not any("INSERT INTO schema_migrations" in str(c) for c in conn.execute.await_args_list)


def _sortable_path_mock(name: str):
    """Build a Path mock that supports < comparison (needed for sorted())."""
    m = MagicMock(spec=Path)
    m.name = name
    # Support < by comparing name strings
    m.__lt__ = lambda self, other: self.name < other.name
    m.__gt__ = lambda self, other: self.name > other.name
    m.__le__ = lambda self, other: self.name <= other.name
    m.__ge__ = lambda self, other: self.name >= other.name
    m.__eq__ = lambda self, other: self.name == getattr(other, "name", other)
    return m


@pytest.mark.unit
class TestRunMigrationsFailure:
    def test_failing_migration_halts_before_subsequent_migrations(self):
        """#697 regression: a failing migration must re-raise so subsequent
        migrations never apply and the caller can halt the process."""
        from poindexter.services.migrations import run_migrations

        file1 = _sortable_path_mock("0001_fail.py")
        file2 = _sortable_path_mock("0002_success.py")

        pool, conn = _make_pool(already_applied=None)
        db = _make_db_service(pool=pool)

        failing_module = types.SimpleNamespace(up=AsyncMock(side_effect=RuntimeError("SQL error")))
        success_module = types.SimpleNamespace(up=AsyncMock(return_value=None))

        call_count = [0]

        def fake_spec(name, path):
            return MagicMock()

        def fake_module(spec):
            call_count[0] += 1
            if call_count[0] == 1:
                return failing_module
            return success_module

        with patch("poindexter.services.migrations.Path.glob", return_value=iter([file1, file2])):
            with patch(
                "poindexter.services.migrations.importlib.util.spec_from_file_location", side_effect=fake_spec
            ):
                with patch(
                    "poindexter.services.migrations.importlib.util.module_from_spec", side_effect=fake_module
                ):
                    with pytest.raises(RuntimeError, match="SQL error"):
                        _run(run_migrations(db))

        # Second migration must NOT have been attempted
        success_module.up.assert_not_called()

    def test_outer_exception_propagates(self):
        """Top-level exception in run_migrations propagates so startup can halt."""
        from poindexter.services.migrations import run_migrations

        db = _make_db_service(pool=MagicMock())
        # Make pool.acquire raise immediately (e.g. tracking table creation fails)
        db.pool.acquire.return_value.__aenter__ = AsyncMock(side_effect=RuntimeError("pool dead"))
        db.pool.acquire.return_value.__aexit__ = AsyncMock(return_value=None)

        with pytest.raises(RuntimeError, match="pool dead"):
            _run(run_migrations(db))


@pytest.mark.unit
class TestRunMigrationsMultipleMixed:
    def test_all_applied_returns_true(self):
        """All migrations already applied — skipped — returns True."""
        from poindexter.services.migrations import run_migrations

        file1 = _sortable_path_mock("0001_initial.py")
        file2 = _sortable_path_mock("0002_indexes.py")

        pool, conn = _make_pool(already_applied=1)  # Both already applied
        db = _make_db_service(pool=pool)

        with patch("poindexter.services.migrations.Path.glob", return_value=iter([file1, file2])):
            result = _run(run_migrations(db))

        assert result is True


# ---------------------------------------------------------------------------
# get_migration_status — read-only health-endpoint surface
# ---------------------------------------------------------------------------


def _status_pool(applied_names: list[str], latest: str | None = None):
    """Mock pool whose schema_migrations table returns the given applied
    names and a chosen ``latest_applied`` filename."""
    conn = AsyncMock()
    conn.fetch = AsyncMock(
        return_value=[{"name": n} for n in applied_names],
    )
    conn.fetchval = AsyncMock(return_value=latest)
    pool = MagicMock()
    pool.acquire = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=None)
    return pool


@pytest.mark.unit
class TestGetMigrationStatus:
    """Read-only snapshot consumed by /api/health and the brain probe.

    Brain's ``migration_drift_probe`` reads this block to detect schema
    drift. Before the helper landed, every probe cycle emitted
    ``probe.migration_drift_unknown`` audit events that the brain's
    triage LLM then mistook for an "outdated worker build" on every
    unrelated incident — see ``feedback_verify_brain_triage_before_acting``.
    """

    def test_returns_error_when_pool_unavailable(self):
        from poindexter.services.migrations import get_migration_status

        result = _run(get_migration_status(None))
        assert "error" in result
        assert "pool unavailable" in result["error"]

    def test_clean_state_reports_zero_pending(self):
        from poindexter.services.migrations import get_migration_status

        # Two files on disk; both recorded as applied → 0 pending.
        f1 = MagicMock(name="20260520_171234_a.py")
        f1.name = "20260520_171234_a.py"
        f2 = MagicMock(name="20260520_171235_b.py")
        f2.name = "20260520_171235_b.py"
        pool = _status_pool(
            applied_names=["20260520_171234_a.py", "20260520_171235_b.py"],
            latest="20260520_171235_b.py",
        )
        with patch("poindexter.services.migrations.Path.glob", return_value=iter([f1, f2])):
            result = _run(get_migration_status(pool))
        assert result == {
            "applied": 2,
            "pending": 0,
            "latest_applied": "20260520_171235_b.py",
            "pending_files": [],
        }

    def test_pending_files_surface_in_status(self):
        from poindexter.services.migrations import get_migration_status

        # Two on disk; only one applied → 1 pending. This is the case
        # the brain probe is built to detect.
        f1 = MagicMock()
        f1.name = "20260520_171234_a.py"
        f2 = MagicMock()
        f2.name = "20260520_171235_b.py"
        pool = _status_pool(
            applied_names=["20260520_171234_a.py"],
            latest="20260520_171234_a.py",
        )
        with patch("poindexter.services.migrations.Path.glob", return_value=iter([f1, f2])):
            result = _run(get_migration_status(pool))
        assert result["applied"] == 1
        assert result["pending"] == 1
        assert result["pending_files"] == ["20260520_171235_b.py"]
        assert result["latest_applied"] == "20260520_171234_a.py"

    def test_excludes_init_py_from_on_disk_list(self):
        """__init__.py is the runner module, not a migration."""
        from poindexter.services.migrations import get_migration_status

        init = MagicMock()
        init.name = "__init__.py"
        real = MagicMock()
        real.name = "20260520_171234_real.py"
        pool = _status_pool(
            applied_names=["20260520_171234_real.py"],
            latest="20260520_171234_real.py",
        )
        with patch(
            "poindexter.services.migrations.Path.glob",
            return_value=iter([init, real]),
        ):
            result = _run(get_migration_status(pool))
        # __init__.py should NOT be counted as pending even though it
        # has no schema_migrations row.
        assert result["pending"] == 0
        assert result["applied"] == 1

    def test_missing_schema_migrations_table_treated_as_zero_applied(self):
        """Fresh DB before runner initializes the table — graceful degrade."""
        from poindexter.services.migrations import get_migration_status

        conn = AsyncMock()
        conn.fetch = AsyncMock(side_effect=Exception("table does not exist"))
        conn.fetchval = AsyncMock(side_effect=Exception("table does not exist"))
        pool = MagicMock()
        pool.acquire = MagicMock()
        pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
        pool.acquire.return_value.__aexit__ = AsyncMock(return_value=None)

        f = MagicMock()
        f.name = "20260520_171234_a.py"
        with patch("poindexter.services.migrations.Path.glob", return_value=iter([f])):
            result = _run(get_migration_status(pool))
        # Nothing applied (table doesn't exist yet); 1 pending; no
        # exception out of the health check.
        assert result["applied"] == 0
        assert result["pending"] == 1
        assert result["latest_applied"] is None
        # The "error" key is reserved for pool-level / hard failures.
        # A missing table is "everything is pending" and IS valid state.
        assert "error" not in result

    def test_unexpected_exception_becomes_error_dict(self):
        """Health endpoint must never raise — turn anything weird into {'error': ...}."""
        from poindexter.services.migrations import get_migration_status

        pool = MagicMock()
        pool.acquire = MagicMock(side_effect=RuntimeError("pool exploded"))
        result = _run(get_migration_status(pool))
        assert "error" in result
        assert "RuntimeError" in result["error"]
