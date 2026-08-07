"""Pure invariants from strategy_lab_learnings.md.

These are imported by verifier.py and exercised directly by unit tests.
No I/O, no DB — functions take a Python source string and return a verdict.
"""

from __future__ import annotations

import ast

RULE_VERSION = "1.0"

# Constants per strategy_lab_learnings.md "Critical rotation rules":
# TAKE_PROFIT must be enabled (e.g. 0.30) — setting to 999.0 means winners
# never get locked in. TIME_STOP_DAYS must be reasonable (e.g. 60-120) —
# setting to 9999 means stale positions held forever. MIN_HOLD_DAYS
# should be >= 7 to prevent excessive churn.
_TAKE_PROFIT_MIN = 0.01
_TAKE_PROFIT_MAX = 0.95
_TIME_STOP_DAYS_MAX = 365
_MIN_HOLD_DAYS_MIN = 7


def _strip_docstrings(tree: ast.AST) -> ast.AST:
    """Remove docstring nodes so they don't pollute constant-finding."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if (body and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                node.body = body[1:] or [ast.Pass()]
    return tree


def _find_module_constants(tree: ast.Module) -> dict[str, object]:
    """Return module-level constants assigned to literal values.

    Also looks inside the `get_rotation_config()` method's return value
    for keyword arguments matching TAKE_PROFIT / TIME_STOP_DAYS / MIN_HOLD_DAYS.
    Real strategies in this repo put those values in `RotationConfig(...)`
    inside the method, not as module-level constants — we still want to
    catch them.
    """
    constants: dict[str, object] = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            tgt = stmt.targets[0]
            if isinstance(tgt, ast.Name):
                v = stmt.value
                if isinstance(v, ast.Constant):
                    constants[tgt.id] = v.value
        elif isinstance(stmt, ast.ClassDef):
            for item in stmt.body:
                if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if item.name != "get_rotation_config":
                    continue
                # Look inside the function body for a `return RotationConfig(...)`
                for sub in ast.walk(item):
                    if not isinstance(sub, ast.Return):
                        continue
                    call = sub.value
                    if not isinstance(call, ast.Call):
                        continue
                    for kw in call.keywords:
                        if kw.arg in ("take_profit", "TAKE_PROFIT"):
                            if isinstance(kw.value, ast.Constant):
                                constants["TAKE_PROFIT"] = kw.value.value
                        elif kw.arg in ("time_stop_days", "TIME_STOP_DAYS"):
                            if isinstance(kw.value, ast.Constant):
                                constants["TIME_STOP_DAYS"] = kw.value.value
                        elif kw.arg in ("min_hold_days", "MIN_HOLD_DAYS"):
                            if isinstance(kw.value, ast.Constant):
                                constants["MIN_HOLD_DAYS"] = kw.value.value
    return constants


def holding_score_dynamic(source: str) -> bool:
    """A score_holding() (or holding_score()) that returns a constant disables rotation.

    Per the actual Strategy contract in app/services/strategy_base.py, the
    canonical method is `score_holding`. The legacy learnings doc called
    it `holding_score` — we accept both.

    True if the function exists AND its body is not a bare `return <literal>`.
    """
    try:
        tree = _strip_docstrings(ast.parse(source))
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        if node.name not in ("score_holding", "holding_score"):
            continue
        # If body is exactly `return <constant>`, it's static.
        body = node.body
        if len(body) == 1 and isinstance(body[0], ast.Return):
            ret = body[0].value
            if isinstance(ret, ast.Constant):
                return False
        return True
    return False


def risk_bounds_violations(source: str) -> list[str]:
    """Return a list of human-readable violation strings."""
    try:
        tree = _strip_docstrings(ast.parse(source))
    except SyntaxError:
        return ["source did not parse"]
    if not isinstance(tree, ast.Module):
        return []

    reasons: list[str] = []
    consts = _find_module_constants(tree)

    tp = consts.get("TAKE_PROFIT")
    if isinstance(tp, (int, float)):
        if tp < _TAKE_PROFIT_MIN or tp > _TAKE_PROFIT_MAX:
            reasons.append(
                f"TAKE_PROFIT must be between {_TAKE_PROFIT_MIN} and {_TAKE_PROFIT_MAX} (got {tp})"
            )

    ts = consts.get("TIME_STOP_DAYS")
    if isinstance(ts, int):
        if ts > _TIME_STOP_DAYS_MAX:
            reasons.append(
                f"TIME_STOP_DAYS must be <= {_TIME_STOP_DAYS_MAX} (got {ts})"
            )

    mh = consts.get("MIN_HOLD_DAYS")
    if isinstance(mh, int):
        if mh < _MIN_HOLD_DAYS_MIN:
            reasons.append(
                f"MIN_HOLD_DAYS must be >= {_MIN_HOLD_DAYS_MIN} (got {mh})"
            )

    return reasons


def parse_ok(source: str) -> bool:
    """Step 1 predicate. ast.parse is the canonical syntax check."""
    try:
        ast.parse(source)
        return True
    except SyntaxError:
        return False


def import_ok(spec) -> bool:
    """Step 2 predicate. spec is an importlib.util.ModuleSpec from
    importlib.util.spec_from_file_location; the verifier has already
    invoked spec.loader.exec_module and caught exceptions.
    """
    return spec is not None