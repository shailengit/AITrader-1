"""Tests for the SQLite verdict store."""
import os
import tempfile
from datetime import datetime, timezone

from app.services.strategy_harness.store import VerdictStore
from app.services.strategy_harness.verifier import Verdict, SmokeMetrics


def _tmp_store():
    fd, path = tempfile.mkstemp(suffix=".sqlite")
    os.close(fd)
    os.unlink(path)  # let store create it
    return VerdictStore(path), path


def test_upsert_and_get_roundtrip():
    store, path = _tmp_store()
    try:
        v = Verdict(
            path="backend/app/services/strategies/foo.py",
            file_hash="abc123",
            status="verified",
            reasons=[],
            smoke_metrics=SmokeMetrics(
                return_pct=12.3, sharpe=0.9, max_dd_pct=-7.5,
                smoke_run_at=datetime(2026, 8, 7, tzinfo=timezone.utc),
            ),
            built_at=datetime(2026, 8, 7, tzinfo=timezone.utc),
        )
        store.upsert(v)
        got = store.get("backend/app/services/strategies/foo.py")
        assert got is not None
        assert got.file_hash == "abc123"
        assert got.status == "verified"
        assert got.reasons == []
        assert got.smoke_metrics is not None
        assert got.smoke_metrics.return_pct == 12.3
        assert got.smoke_metrics.sharpe == 0.9
        assert got.smoke_metrics.max_dd_pct == -7.5
    finally:
        os.unlink(path)


def test_list_all_returns_every_row():
    store, path = _tmp_store()
    try:
        for stem in ("a", "b", "c"):
            store.upsert(Verdict(
                path=f"backend/app/services/strategies/{stem}.py",
                file_hash=stem * 4,
                status="verified",
                reasons=[],
                smoke_metrics=None,
                built_at=datetime(2026, 8, 7, tzinfo=timezone.utc),
            ))
        all_v = store.list_all()
        assert len(all_v) == 3
        assert {v.path for v in all_v} == {
            "backend/app/services/strategies/a.py",
            "backend/app/services/strategies/b.py",
            "backend/app/services/strategies/c.py",
        }
    finally:
        os.unlink(path)


def test_upsert_replaces_existing():
    store, path = _tmp_store()
    try:
        p = "backend/app/services/strategies/x.py"
        store.upsert(Verdict(
            path=p, file_hash="h1", status="verified",
            reasons=[], smoke_metrics=None,
            built_at=datetime(2026, 8, 7, tzinfo=timezone.utc),
        ))
        store.upsert(Verdict(
            path=p, file_hash="h2", status="failed",
            reasons=["TAKE_PROFIT = 999.0"], smoke_metrics=None,
            built_at=datetime(2026, 8, 7, tzinfo=timezone.utc),
        ))
        got = store.get(p)
        assert got is not None
        assert got.file_hash == "h2"
        assert got.status == "failed"
        assert got.reasons == ["TAKE_PROFIT = 999.0"]
    finally:
        os.unlink(path)


def test_delete_removes_row():
    store, path = _tmp_store()
    try:
        p = "backend/app/services/strategies/y.py"
        store.upsert(Verdict(
            path=p, file_hash="h", status="verified",
            reasons=[], smoke_metrics=None,
            built_at=datetime(2026, 8, 7, tzinfo=timezone.utc),
        ))
        store.delete(p)
        assert store.get(p) is None
    finally:
        os.unlink(path)