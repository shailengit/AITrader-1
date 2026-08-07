"""Unit tests for the pure invariant predicates.

We feed each predicate a synthetic Python source string and assert
pass/fail. No filesystem, no DB, no network.
"""

from app.services.strategy_harness import invariants as inv


# ── holding_score_dynamic ─────────────────────────────────────────────

def test_holding_score_dynamic_true_when_branching():
    src = """
class S:
    def holding_score(self, t, d, h, st):
        if h.ret > 0.10:
            return 0.8
        if h.ret < -0.05:
            return 0.1
        return 0.5
"""
    assert inv.holding_score_dynamic(src) is True


def test_holding_score_dynamic_false_when_constant_return():
    src = """
class S:
    def holding_score(self, t, d, h, st):
        return 1.0
"""
    assert inv.holding_score_dynamic(src) is False


def test_holding_score_dynamic_false_when_missing():
    src = """
class S:
    def get_signals(self, d, e):
        return []
"""
    # No holding_score defined → cannot rotate → fail
    assert inv.holding_score_dynamic(src) is False


def test_holding_score_dynamic_true_with_ternary():
    src = """
class S:
    def holding_score(self, t, d, h, st):
        return 0.9 if h.ret > 0 else 0.2
"""
    assert inv.holding_score_dynamic(src) is True


# ── risk_bounds_violations ────────────────────────────────────────────

def test_risk_bounds_clean_source():
    src = """
TAKE_PROFIT = 0.30
TIME_STOP_DAYS = 60
MIN_HOLD_DAYS = 14
"""
    assert inv.risk_bounds_violations(src) == []


def test_risk_bounds_take_profit_too_high():
    src = "TAKE_PROFIT = 999.0"
    reasons = inv.risk_bounds_violations(src)
    assert any("TAKE_PROFIT" in r for r in reasons)


def test_risk_bounds_time_stop_too_long():
    src = "TIME_STOP_DAYS = 9999"
    reasons = inv.risk_bounds_violations(src)
    assert any("TIME_STOP_DAYS" in r for r in reasons)


def test_risk_bounds_min_hold_too_short():
    src = "MIN_HOLD_DAYS = 3"
    reasons = inv.risk_bounds_violations(src)
    assert any("MIN_HOLD_DAYS" in r for r in reasons)


def test_risk_bounds_collects_multiple_failures():
    src = """
TAKE_PROFIT = 999.0
TIME_STOP_DAYS = 9999
MIN_HOLD_DAYS = 3
"""
    reasons = inv.risk_bounds_violations(src)
    assert len(reasons) == 3


def test_risk_bounds_ignores_when_constant_not_defined():
    # No constants → empty list (the strategy might use other names)
    src = "class S: pass"
    assert inv.risk_bounds_violations(src) == []


def test_risk_bounds_zero_take_profit_is_rejected():
    """Setting TAKE_PROFIT = 0 disables take-profit. The plan says
    'enabled (e.g. 0.30) — setting to 999.0 means winners never get locked in'.
    Zero has the same effect, so we reject it too."""
    src = "TAKE_PROFIT = 0"
    reasons = inv.risk_bounds_violations(src)
    assert any("TAKE_PROFIT" in r for r in reasons)