import pytest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app
from app.routers.batch import load_strategy

client = TestClient(app)


def test_load_strategy_refuses_path_traversal():
    with pytest.raises(ValueError):
        load_strategy("app.services.strategies", "../../etc/passwd")


def test_load_strategy_refuses_non_whitelisted_module():
    with pytest.raises(ValueError):
        load_strategy("os", "system")


@patch("app.routers.batch.run_batch")
def test_batch_run_endpoint_shapes_response(mock_run_batch):
    mock_run_batch.return_value = {
        "out_dir": "/tmp/fake",
        "runs": [{"start_date": "2020-01-15", "status": "ok", "summary": {"total_trades": 1}, "trades": [], "daily_equity": []}],
        "manifest": ["2020-01-15"],
    }
    resp = client.post("/api/batch/run", json={
        "strategy_module": "app.services.strategies.daily_golden_cross",
        "class_name": "DailyGoldenCrossRotation",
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
        "strategy_module": "app.services.strategies.daily_golden_cross",
        "class_name": "DailyGoldenCrossRotation",
        "params_a": {}, "params_b": {"take_profit": 0.40},
        "manifest": ["2020-01-15"], "end_date": "2024-12-31", "capital": 100000,
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["ab_diff_json"]["verdict"] in ("IMPROVED", "NO_IMPROVEMENT")
    assert "ab_diff_html" in body
