import pytest
from unittest.mock import patch
from app.services.batch_runner import run_batch
from app.services.strategy_base import Strategy


class _RaisesStrategy(Strategy):
    def get_name(self): return "Raises"
    def get_signals(self, as_of_date, engine): raise RuntimeError("boom")
    def should_exit(self, ticker, as_of_date, engine, side="long"): return None
    @property
    def max_holdings(self): return 5
    @property
    def sizing_pcts(self): return [1.0]


@patch("app.services.batch_runner.StrategyBacktestAdapter")
def test_run_batch_persists_ledger_and_returns_manifest(MockAdapter, tmp_path):
    def fake_run(as_of, end, capital, max_holdings=None, **kw):
        return {"trades": [], "daily_equity": [], "summary": {"total_trades": 0}}
    MockAdapter.return_value.run.side_effect = fake_run

    manifest = ["2020-01-15", "2021-06-01"]
    result = run_batch(_RaisesStrategy(), {}, "2025-12-31", n=2,
                       manifest=manifest, out_dir=str(tmp_path))
    assert result["manifest"] == manifest
    assert len(result["runs"]) == 2
    ledger = (tmp_path / "performance-ledger.json").read_text()
    assert '"start_date": "2020-01-15"' in ledger


@patch("app.services.batch_runner.StrategyBacktestAdapter")
def test_run_batch_uses_manifest_verbatim(MockAdapter, tmp_path):
    calls = []
    def fake_run(as_of, end, capital, max_holdings=None, **kw):
        calls.append(as_of); return {"trades": [], "daily_equity": [], "summary": {"total_trades": 0}}
    MockAdapter.return_value.run.side_effect = fake_run
    manifest = ["2022-03-03"]
    run_batch(_RaisesStrategy(), {}, "2025-12-31", n=1, manifest=manifest, out_dir=str(tmp_path))
    assert calls == ["2022-03-03"]


@patch("app.services.batch_runner.StrategyBacktestAdapter")
def test_run_batch_isolates_failures(MockAdapter, tmp_path):
    def fake_run(as_of, end, capital, max_holdings=None, **kw):
        if as_of == "2020-01-15":
            raise RuntimeError("bad window")
        return {"trades": [], "daily_equity": [], "summary": {"total_trades": 1}}
    MockAdapter.return_value.run.side_effect = fake_run
    result = run_batch(_RaisesStrategy(), {}, "2025-12-31", n=2,
                       manifest=["2020-01-15", "2021-06-01"], out_dir=str(tmp_path))
    statuses = {r["start_date"]: r["status"] for r in result["runs"]}
    assert statuses["2020-01-15"] == "error"
    assert statuses["2021-06-01"] == "ok"
