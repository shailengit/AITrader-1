import os
from unittest.mock import patch
from fastapi.testclient import TestClient
from fastapi import HTTPException
from app.main import app
from app.routers.batch import load_strategy

client = TestClient(app)

STRATEGY_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "app", "services", "strategies", "daily_golden_cross.py")


def test_load_strategy_returns_none_for_bad_path():
    import pytest
    with pytest.raises(HTTPException):
        load_strategy("/nonexistent/path.py")


@patch("app.routers.batch.run_batch")
def test_batch_run_endpoint_shapes_response(mock_run_batch):
    mock_run_batch.return_value = {
        "out_dir": "/tmp/fake",
        "runs": [{"start_date": "2020-01-15", "status": "ok", "summary": {"total_trades": 1}, "trades": [], "daily_equity": []}],
        "manifest": ["2020-01-15"],
    }
    resp = client.post("/api/batch/run", json={
        "strategy_path": os.path.realpath(STRATEGY_PATH),
        "params": {"take_profit": 0.40},
        "n": 1, "end_date": "2024-12-31", "capital": 100000, "seed": 1,
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["manifest"] == ["2020-01-15"]
    assert len(body["runs"]) == 1


@patch("app.routers.batch.run_batch")
def test_batch_ab_endpoint_shapes_response(mock_run_batch):
    mock_run_batch.side_effect = [
        {"out_dir": "/tmp/a", "runs": [
            {"start_date": "2020-01-15", "summary": {"total_return": 10.0, "sharpe": 1.2}, "trades": [], "daily_equity": []}]},
        {"out_dir": "/tmp/b", "runs": [
            {"start_date": "2020-01-15", "summary": {"total_return": 14.0, "sharpe": 1.5}, "trades": [], "daily_equity": []}]},
    ]
    resp = client.post("/api/batch/ab", json={
        "strategy_path": os.path.realpath(STRATEGY_PATH),
        "params_a": {}, "params_b": {"take_profit": 0.40},
        "manifest": ["2020-01-15"], "end_date": "2024-12-31", "capital": 100000,
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["ab_diff_json"]["verdict"] in ("IMPROVED", "NO_IMPROVEMENT")
    assert "ab_diff_html" in body
