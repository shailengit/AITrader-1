import pytest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


@patch("app.routers.deploy.deploy_strategy")
def test_deploy_paper_endpoint_shape(mock_deploy):
    mock_deploy.return_value = None
    resp = client.post("/api/deploy/paper", json={
        "strategy_module": "app.services.strategies.daily_golden_cross",
        "class_name": "DailyGoldenCrossRotation",
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["strategy"] == "DailyGoldenCrossRotation"
    assert body["mode"] == "paper"
    assert mock_deploy.called


def test_deploy_paper_refuses_unsafe_module():
    resp = client.post("/api/deploy/paper", json={
        "strategy_module": "os",
        "class_name": "system",
    })
    assert resp.status_code == 400
