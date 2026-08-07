"""Verifier orchestration tests.

We mock smoke.run_smoke because the real smoke touches the DB.
"""

from datetime import datetime, timezone
from unittest.mock import patch

from app.services.strategy_harness.verifier import verify_file, Verdict, SmokeMetrics


GOOD_SOURCE = '''
class MyStrategy:
    def get_name(self):
        return "My Strategy"

    def get_signals(self, d, e):
        return []

    def should_exit(self, t, d, e, side="long"):
        from app.services.strategy_base import ExitCheck
        return ExitCheck()

    def get_rotation_config(self):
        from app.services.strategy_base import RotationConfig
        return RotationConfig(take_profit=0.30, time_stop_days=60, min_hold_days=14)

    def holding_score(self, t, d, h, st):
        if h.ret > 0.10:
            return 0.8
        if h.ret < -0.05:
            return 0.1
        return 0.5
'''

BROKEN_SOURCE = '''
class MyStrategy:
    def get_name(self):
        return "Broken"
    def get_signals(self, d, e):
        return []
    def should_exit(self, t, d, e, side="long"):
        return None
    def holding_score(self, t, d, h, st):
        return 1.0
    def get_rotation_config(self):
        from app.services.strategy_base import RotationConfig
        return RotationConfig(take_profit=999.0, time_stop_days=9999, min_hold_days=3)
'''


def _write(tmp, src):
    p = tmp / "strategy.py"
    p.write_text(src)
    return str(p)


def test_verify_file_returns_verified_for_good_source(tmp_path):
    p = _write(tmp_path, GOOD_SOURCE)
    with patch("app.services.strategy_harness.smoke.run_smoke",
               return_value=SmokeMetrics(
                   return_pct=12.3, sharpe=0.9, max_dd_pct=-7.5,
                   smoke_run_at=datetime(2026, 8, 7, tzinfo=timezone.utc),
               )):
        v = verify_file(p)
    assert v.status == "verified"
    assert v.reasons == []
    assert v.smoke_metrics is not None
    assert v.smoke_metrics.return_pct == 12.3
    assert v.file_hash  # sha256 hex


def test_verify_file_returns_failed_when_holding_static(tmp_path):
    src = GOOD_SOURCE.replace(
        "        if h.ret > 0.10:\n            return 0.8\n        if h.ret < -0.05:\n            return 0.1\n        return 0.5",
        "        return 1.0",
    )
    p = _write(tmp_path, src)
    with patch("app.services.strategy_harness.smoke.run_smoke", return_value=None):
        v = verify_file(p)
    assert v.status == "failed"
    assert any("holding_score" in r for r in v.reasons)


def test_verify_file_returns_failed_when_risk_bounds_violated(tmp_path):
    p = _write(tmp_path, BROKEN_SOURCE)
    with patch("app.services.strategy_harness.smoke.run_smoke", return_value=None):
        v = verify_file(p)
    assert v.status == "failed"
    assert any("TAKE_PROFIT" in r for r in v.reasons)
    assert any("TIME_STOP_DAYS" in r for r in v.reasons)
    assert any("MIN_HOLD_DAYS" in r for r in v.reasons)


def test_verify_file_syntax_error_marks_failed(tmp_path):
    p = _write(tmp_path, "def nope(:\n  pass\n")
    v = verify_file(p)
    assert v.status == "failed"
    assert any("syntax" in r.lower() for r in v.reasons)


def test_verify_file_smoke_failure_keeps_verified(tmp_path):
    """Per spec: smoke failure does NOT take down the verdict."""
    p = _write(tmp_path, GOOD_SOURCE)
    with patch("app.services.strategy_harness.smoke.run_smoke", return_value=None):
        v = verify_file(p)
    assert v.status == "verified"
    assert v.smoke_metrics is None