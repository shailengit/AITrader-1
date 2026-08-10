import os
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

STRATEGY_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "app", "services", "strategies", "daily_golden_cross.py")


@patch("app.routers.deploy.deploy_strategy")
def test_deploy_paper_endpoint_shape(mock_deploy):
    mock_deploy.return_value = None
    resp = client.post("/api/deploy/paper", json={
        "strategy_path": os.path.realpath(STRATEGY_PATH),
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["mode"] == "paper"
    assert mock_deploy.called


def test_deploy_paper_rejects_non_py_path():
    resp = client.post("/api/deploy/paper", json={
        "strategy_path": "/etc/passwd",
    })
    assert resp.status_code == 400


def test_deploy_paper_rejects_missing_file():
    resp = client.post("/api/deploy/paper", json={
        "strategy_path": "/tmp/nonexistent.py",
    })
    assert resp.status_code in (400, 404)
