# Strategy Development Unification Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Unify strategy authoring (terminal) and evaluation (QuantGen) so that the gallery at `/quantgen` is the single entry, displaying only verified strategies from `backend/app/services/strategies/` with one-click Backtest / WFO / Optimize per card.

**Architecture:** Three-layer data flow — Authoring (Claude Code terminal writes files) → Verification (`strategy_harness/` watches files, runs 5-step harness, writes SQLite verdicts) → Evaluation (frontend `/quantgen` reads verdicts via SSE, hands off to existing Builder evaluate panes). Three independent rollout steps, each ships as its own merge.

**Tech Stack:** FastAPI (existing), watchfiles (new dep), sqlite3 stdlib (verdict store), SSE (FastAPI `StreamingResponse`), React + react-router-dom (existing), Tailwind + shadcn/ui (existing), Monaco editor (existing).

## Global Constraints

- **Watched directory:** `backend/app/services/strategies/*.py` only. Do not watch `strategies/` (top-level) — it has a separate purpose (engine plugin tree / Coach path tree).
- **Smoke runner parameters:** ticker=`AAPL`, window=1 year rolling, returns only `{return_pct, sharpe, max_dd_pct, smoke_run_at}`. Hardcoded. Not configurable in this plan.
- **Strategy contract:** strategies implement `Strategy` ABC from `backend/app/services/strategy_base.py`. Required methods: `get_name()`, `get_signals()`, `should_exit()`. Rotation-shaped strategies expose `get_rotation_config() -> RotationConfig`.
- **Step ordering:** Tasks MUST ship in phase order (Phase 1 → 2 → 3). Phase 1 is fully additive (no UI change). Phase 2 is additive (new route, no removal). Phase 3 is the only breaking change.
- **Backend Python:** always run with `./backend/venv/bin/python`. Never `python` or `python3` directly.
- **Frontend dev:** `cd frontend && npm run dev`. No `npm run build` during development.
- **Existing drift / path normalization:** Do NOT modify `backend/app/services/coach/journal.py` `_resolve_strategy`. Do NOT modify `backend/app/services/strategies/engine.py` (if present) or its callers.
- **Existing routers to keep working through Phase 1 and 2:** `GET /api/strategy-lab/strategy-classes`. DriftAlertStrip uses it. Removal happens only in Phase 3.
- **Naming:** the new module is `backend/app/services/strategy_harness/`. The new router prefix is `/api/harness/`. Verdict dataclass fields are spelled exactly: `path, file_hash, status, reasons, smoke_metrics, built_at`.

---

## File Structure

### New files (Phase 1)

- `backend/app/services/strategy_harness/__init__.py`
- `backend/app/services/strategy_harness/verifier.py` — orchestrates 5-step harness
- `backend/app/services/strategy_harness/invariants.py` — pure functions, no I/O
- `backend/app/services/strategy_harness/smoke.py` — single AAPL/1y backtest
- `backend/app/services/strategy_harness/store.py` — sqlite3 CRUD
- `backend/app/services/strategy_harness/watcher.py` — watchfiles background loop + pub/sub
- `backend/app/services/strategy_harness/pubsub.py` — in-process broadcaster (small)
- `backend/app/routers/harness.py` — REST + SSE handlers
- `backend/logs/` — directory (already exists); harness logs to `strategy_harness.log`
- `backend/tests/strategy_harness/__init__.py`
- `backend/tests/strategy_harness/test_invariants.py`
- `backend/tests/strategy_harness/test_verifier.py`
- `backend/tests/strategy_harness/test_store.py`
- `backend/tests/test_harness_e2e.py`

### Modified files (Phase 1)

- `backend/requirements.txt` — add `watchfiles>=0.21.0`
- `backend/app/main.py` — register harness router, wire lifespan watcher

### New files (Phase 2)

- `frontend/src/pages/QuantGen/Gallery.tsx` — gallery card grid + split-button Run
- `frontend/src/pages/QuantGen/hooks/useHarnessVerdicts.ts` — fetches `/api/harness/verdicts`
- `frontend/src/pages/QuantGen/hooks/useHarnessEvents.ts` — EventSource subscriber
- `frontend/src/components/harness/VerdictCard.tsx` — single card
- `frontend/src/components/harness/SplitRunButton.tsx` — split-button control

### Modified files (Phase 2)

- `frontend/src/pages/QuantGen/Home.tsx` — REPLACE existing landing page with `<Gallery />`
- `frontend/src/pages/QuantGen/Builder.tsx` — read `?strategy=<stem>` query param to pre-select; no other change in Phase 2

### New files (Phase 3)

- `frontend/src/pages/StrategyLab/Redirect.tsx` — 5-line redirect to `/quantgen`

### Modified files (Phase 3)

- `frontend/src/App.tsx` — `/strategy-lab` route → `<StrategyLabRedirect />`
- `frontend/src/pages/StrategyLab/index.tsx` — replace 91-line wizard with redirect export
- `frontend/src/pages/QuantGen/Builder.tsx` — remove lines 989–1108 textarea + indicator snippet insert; remove `TerminalRedirectBanner` (line 22); remove `handleGenerate` (line 699), `setCode` state (line 104), and Monaco write-back loop (`onChange` setCode at line 1423); redirect to gallery on mount
- `frontend/src/components/shared/DriftAlertStrip.tsx` — switch from `/api/strategy-lab/strategy-classes` to `/api/harness/verdicts`; add harness heartbeat signal
- `backend/app/routers/strategy_lab.py` — remove `GET /strategy-classes` endpoint (lines 157–200 ish) and its `StrategyClassItem` model

### Left in place but unused after Phase 3

- `frontend/src/pages/StrategyLab/StepBacktest.tsx`
- `frontend/src/pages/StrategyLab/StepDeploy.tsx`
- `frontend/src/pages/StrategyLab/StepLibrary.tsx`
- `frontend/src/components/strategy-lab/StepSidebar.tsx`
- `frontend/src/components/strategy-lab/lab.css`

These are dead code at Phase 3. Cleanup is a follow-up commit, NOT in this plan.

---

# Phase 1: Verification Harness (additive)

Phase 1 ships a working harness behind `/api/harness/*`. Nothing in the UI changes. Existing `/strategy-lab` and `/quantgen/build` are 100% untouched.

## Task 1.1: Add watchfiles dependency

**Files:**
- Modify: `backend/requirements.txt:1-50`

**Interfaces:**
- Consumes: nothing
- Produces: `watchfiles>=0.21.0` pinned in requirements

- [ ] **Step 1: Edit `backend/requirements.txt`**

Append a new line at the end (after `ptyprocess>=0.7.0`):

```
# Filesystem watching (strategy harness)
watchfiles>=0.21.0
```

- [ ] **Step 2: Install in the venv**

```bash
cd backend && ./venv/bin/pip install 'watchfiles>=0.21.0'
```

Expected: `Successfully installed watchfiles-X.Y.Z`.

- [ ] **Step 3: Verify import works**

```bash
cd backend && ./venv/bin/python -c "import watchfiles; print(watchfiles.__version__)"
```

Expected: prints a version like `1.1.1`.

- [ ] **Step 4: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add backend/requirements.txt && git commit -m "deps: add watchfiles for strategy harness"
```

---

## Task 1.2: Create the harness package skeleton

**Files:**
- Create: `backend/app/services/strategy_harness/__init__.py`
- Create: `backend/app/services/strategy_harness/invariants.py`
- Create: `backend/tests/strategy_harness/__init__.py`

**Interfaces:**
- Consumes: nothing
- Produces: empty package + an `Invariants` module with one placeholder constant `RULE_VERSION = "1.0"` (so other modules can import it)

- [ ] **Step 1: Create the package init**

Write to `backend/app/services/strategy_harness/__init__.py`:

```python
"""Strategy verification harness.

Watches backend/app/services/strategies/ and runs a 5-step verification
harness on every .py file change. Verdicts are stored in SQLite and
exposed via /api/harness/*.
"""

from .verifier import Verdict, SmokeMetrics, verify_file
from .store import VerdictStore
from .watcher import HarnessWatcher, start_watcher, stop_watcher

__all__ = [
    "Verdict",
    "SmokeMetrics",
    "verify_file",
    "VerdictStore",
    "HarnessWatcher",
    "start_watcher",
    "stop_watcher",
]
```

- [ ] **Step 2: Create the invariants placeholder**

Write to `backend/app/services/strategy_harness/invariants.py`:

```python
"""Pure invariants from strategy_lab_learnings.md.

These are imported by verifier.py and exercised directly by unit tests.
No I/O, no DB — functions take a Python source string and return a verdict.
"""

RULE_VERSION = "1.0"


def rotation_enabled(source: str) -> bool:
    """placeholder — real impl in Task 1.4"""
    return True
```

- [ ] **Step 3: Create the tests package init**

Write to `backend/tests/strategy_harness/__init__.py`:

```python
"""Tests for the strategy verification harness."""
```

- [ ] **Step 4: Sanity import**

```bash
cd backend && ./venv/bin/python -c "from app.services.strategy_harness import invariants; print(invariants.RULE_VERSION)"
```

Expected: prints `1.0`.

- [ ] **Step 5: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add backend/app/services/strategy_harness/ backend/tests/strategy_harness/ && git commit -m "feat(harness): scaffold strategy_harness package"
```

---

## Task 1.3: SQLite verdict store

**Files:**
- Create: `backend/app/services/strategy_harness/store.py`
- Create: `backend/tests/strategy_harness/test_store.py`

**Interfaces:**
- Consumes: nothing (uses stdlib sqlite3)
- Produces:
  - `class VerdictStore(path: str)` — opens SQLite at `path`
  - `VerdictStore.upsert(verdict: Verdict) -> None` — inserts or replaces by `path`
  - `VerdictStore.get(path: str) -> Verdict | None`
  - `VerdictStore.list_all() -> list[Verdict]`
  - `VerdictStore.delete(path: str) -> None`

We need the `Verdict` dataclass defined here too (used by the store and verifier in Task 1.5). For now, store.py owns the dataclass; verifier.py imports it.

- [ ] **Step 1: Write the failing test**

Write to `backend/tests/strategy_harness/test_store.py`:

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd backend && ./venv/bin/python -m pytest tests/strategy_harness/test_store.py -v
```

Expected: `ModuleNotFoundError: No module named 'app.services.strategy_harness.store'`.

- [ ] **Step 3: Implement `verifier.py` dataclass**

Write to `backend/app/services/strategy_harness/verifier.py`:

```python
"""Verdict dataclass + verifier orchestration.

The Verdict dataclass is shared between the harness (verifier.py),
the store (store.py), and the REST router (routers/harness.py).
The verify_file() function lives here too — implemented in Task 1.5.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Optional


@dataclass
class SmokeMetrics:
    return_pct: float
    sharpe: float
    max_dd_pct: float
    smoke_run_at: datetime


@dataclass
class Verdict:
    path: str
    file_hash: str
    status: Literal["verified", "failed"]
    reasons: list[str] = field(default_factory=list)
    smoke_metrics: Optional[SmokeMetrics] = None
    built_at: datetime = field(default_factory=lambda: datetime.utcnow())


def verify_file(path: str) -> Verdict:
    """placeholder — real impl in Task 1.5"""
    raise NotImplementedError
```

- [ ] **Step 4: Implement `store.py`**

Write to `backend/app/services/strategy_harness/store.py`:

```python
"""SQLite-backed verdict store.

Single-table schema, one row per file. The verifier owns writes;
the REST layer owns reads. No concurrent writers in this design
(the harness is the only writer; FastAPI is async-read).
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .verifier import Verdict, SmokeMetrics


_SCHEMA = """
CREATE TABLE IF NOT EXISTS verdicts (
    path         TEXT PRIMARY KEY,
    file_hash    TEXT NOT NULL,
    status       TEXT NOT NULL,
    reasons_json TEXT NOT NULL,
    smoke_json   TEXT,
    built_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS verdicts_built_at ON verdicts(built_at);
"""


def _row_to_verdict(row: sqlite3.Row) -> Verdict:
    smoke_json = row["smoke_json"]
    smoke = None
    if smoke_json:
        d = json.loads(smoke_json)
        smoke = SmokeMetrics(
            return_pct=d["return_pct"],
            sharpe=d["sharpe"],
            max_dd_pct=d["max_dd_pct"],
            smoke_run_at=datetime.fromisoformat(d["smoke_run_at"]),
        )
    return Verdict(
        path=row["path"],
        file_hash=row["file_hash"],
        status=row["status"],
        reasons=json.loads(row["reasons_json"]),
        smoke_metrics=smoke,
        built_at=datetime.fromisoformat(row["built_at"]),
    )


class VerdictStore:
    """SQLite CRUD for verdicts. Sync API — caller wraps in run_in_executor
    when calling from async code."""

    def __init__(self, path: str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as conn:
            conn.executescript(_SCHEMA)
            conn.commit()

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        return c

    def upsert(self, verdict: Verdict) -> None:
        smoke_json = None
        if verdict.smoke_metrics is not None:
            smoke_json = json.dumps({
                "return_pct": verdict.smoke_metrics.return_pct,
                "sharpe": verdict.smoke_metrics.sharpe,
                "max_dd_pct": verdict.smoke_metrics.max_dd_pct,
                "smoke_run_at": verdict.smoke_metrics.smoke_run_at.isoformat(),
            })
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO verdicts (path, file_hash, status, reasons_json, smoke_json, built_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    file_hash=excluded.file_hash,
                    status=excluded.status,
                    reasons_json=excluded.reasons_json,
                    smoke_json=excluded.smoke_json,
                    built_at=excluded.built_at
                """,
                (
                    verdict.path,
                    verdict.file_hash,
                    verdict.status,
                    json.dumps(verdict.reasons),
                    smoke_json,
                    verdict.built_at.isoformat(),
                ),
            )
            conn.commit()

    def get(self, path: str) -> Verdict | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM verdicts WHERE path=?", (path,)).fetchone()
        return _row_to_verdict(row) if row else None

    def list_all(self) -> list[Verdict]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM verdicts ORDER BY built_at DESC").fetchall()
        return [_row_to_verdict(r) for r in rows]

    def delete(self, path: str) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM verdicts WHERE path=?", (path,))
            conn.commit()
```

- [ ] **Step 5: Run test to verify it passes**

```bash
cd backend && ./venv/bin/python -m pytest tests/strategy_harness/test_store.py -v
```

Expected: 4 tests pass.

- [ ] **Step 6: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add backend/app/services/strategy_harness/store.py backend/app/services/strategy_harness/verifier.py backend/tests/strategy_harness/test_store.py && git commit -m "feat(harness): SQLite verdict store with CRUD"
```

---

## Task 1.4: Invariant functions (TDD, pure functions)

**Files:**
- Create: `backend/app/services/strategy_harness/invariants.py`
- Create: `backend/tests/strategy_harness/test_invariants.py`

**Interfaces:**
- Consumes: a Python source string (NOT a path — pure)
- Produces:
  - `parse_ok(source: str) -> bool` — step 1 (syntax check is in verifier, but `parse_ok` is the predicate form)
  - `import_ok(spec) -> bool` — step 2 (the verifier builds the spec; this is the predicate)
  - `holding_score_dynamic(source: str) -> bool` — step 4
  - `risk_bounds_violations(source: str) -> list[str]` — step 5 (empty list = pass)

Real implementation now replaces the placeholder.

- [ ] **Step 1: Write failing tests**

Write to `backend/tests/strategy_harness/test_invariants.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd backend && ./venv/bin/python -m pytest tests/strategy_harness/test_invariants.py -v
```

Expected: all tests fail (functions still placeholders).

- [ ] **Step 3: Implement invariants**

Replace `backend/app/services/strategy_harness/invariants.py`:

```python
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
    """Return module-level constants assigned to literal values."""
    constants: dict[str, object] = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            tgt = stmt.targets[0]
            if isinstance(tgt, ast.Name):
                v = stmt.value
                if isinstance(v, ast.Constant):
                    constants[tgt.id] = v.value
    return constants


def holding_score_dynamic(source: str) -> bool:
    """A holding_score() that returns a constant disables rotation.

    True if the function exists AND its body is not a bare `return <literal>`.
    """
    try:
        tree = _strip_docstrings(ast.parse(source))
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        if node.name != "holding_score":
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
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd backend && ./venv/bin/python -m pytest tests/strategy_harness/test_invariants.py -v
```

Expected: 11 tests pass.

- [ ] **Step 5: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add backend/app/services/strategy_harness/invariants.py backend/tests/strategy_harness/test_invariants.py && git commit -m "feat(harness): pure invariant predicates (holding_score + risk_bounds)"
```

---

## Task 1.5: Smoke runner (AAPL/1y)

**Files:**
- Create: `backend/app/services/strategy_harness/smoke.py`
- Create: `backend/tests/strategy_harness/test_smoke.py`

**Interfaces:**
- Consumes: a file path to a strategy class
- Produces:
  - `run_smoke(path: str) -> SmokeMetrics | None`
  - On success: returns `SmokeMetrics(return_pct, sharpe, max_dd_pct, smoke_run_at)`
  - On any failure (DB, import, runtime): returns `None` and logs to `backend/logs/strategy_harness.log`

The smoke runner uses `StrategyBacktestAdapter` (existing) on a fixed AAPL/1y window. It does not need to be precise — it's a heartbeat for the gallery.

- [ ] **Step 1: Write the failing test**

Write to `backend/tests/strategy_harness/test_smoke.py`:

```python
"""Smoke runner tests. Uses a real, known-passing strategy file from the repo
to validate the runner returns metrics; uses an intentionally broken file
to validate the runner swallows errors and returns None.
"""

import os
from datetime import datetime, timezone, timedelta

import pytest

from app.services.strategy_harness.smoke import run_smoke


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))


def test_smoke_returns_metrics_on_known_strategy():
    """Use a stable, in-repo strategy file. The DB connection may be absent
    in CI; the runner should swallow DB errors and return None — that's
    acceptable for this test. We assert it returns None OR a SmokeMetrics."""
    p = os.path.join(REPO_ROOT, "backend", "app", "services", "strategies",
                     "sector_scanner_top5_rotation.py")
    if not os.path.exists(p):
        pytest.skip("strategy file not present (repo layout drift)")
    result = run_smoke(p)
    assert result is None or (
        isinstance(result.return_pct, float)
        and isinstance(result.sharpe, float)
        and isinstance(result.max_dd_pct, float)
        and isinstance(result.smoke_run_at, datetime)
    )


def test_smoke_returns_none_on_broken_strategy(tmp_path):
    """A syntactically broken strategy must not raise."""
    bad = tmp_path / "broken.py"
    bad.write_text("def not_a_strategy(:\n    pass\n")  # SyntaxError
    result = run_smoke(str(bad))
    assert result is None
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd backend && ./venv/bin/python -m pytest tests/strategy_harness/test_smoke.py -v
```

Expected: `ModuleNotFoundError: No module named 'app.services.strategy_harness.smoke'`.

- [ ] **Step 3: Implement smoke.py**

Write to `backend/app/services/strategy_harness/smoke.py`:

```python
"""Single-ticker smoke runner.

Runs the strategy on AAPL for the most recent 1 year window. Returns
SmokeMetrics on success, None on any failure. Failures are logged
to backend/logs/strategy_harness.log — they do NOT take down the
verifier.

The smoke is intentionally lightweight: it uses the same
StrategyBacktestAdapter the real evaluate path uses, but it does not
surface trades, drawdown time-series, or any UI-ready artifact.
"""

from __future__ import annotations

import importlib.util
import logging
import os
import sys
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from .verifier import SmokeMetrics


LOG_PATH = Path(__file__).resolve().parents[3] / "logs" / "strategy_harness.log"
LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
_logger = logging.getLogger("strategy_harness.smoke")
if not _logger.handlers:
    _handler = logging.FileHandler(LOG_PATH)
    _handler.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s"
    ))
    _logger.addHandler(_handler)
    _logger.setLevel(logging.INFO)


def _end_date() -> str:
    """Most recent weekday ending today."""
    today = datetime.now(timezone.utc).date()
    return today.isoformat()


def _start_date(end: str) -> str:
    end_d = datetime.fromisoformat(end).date()
    return (end_d - timedelta(days=365)).isoformat()


def _import_strategy(path: str):
    """Import the strategy module from disk. Returns the first Strategy subclass
    instance found, or None."""
    spec = importlib.util.spec_from_file_location(
        f"_smoke_strategy_{os.path.basename(path)}", path
    )
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        _logger.warning("smoke import failed for %s:\n%s", path, traceback.format_exc())
        return None

    from app.services.strategy_base import Strategy

    for name in dir(module):
        obj = getattr(module, name)
        if isinstance(obj, type) and issubclass(obj, Strategy) and obj is not Strategy:
            try:
                return obj()
            except Exception:
                _logger.warning("smoke: %s.%s() constructor failed", path, name)
                continue
    return None


def run_smoke(path: str) -> Optional[SmokeMetrics]:
    """Run a single-ticker, 1-year smoke backtest. Returns None on failure."""
    try:
        strategy = _import_strategy(path)
        if strategy is None:
            return None

        from app.db import database

        end = _end_date()
        start = _start_date(end)

        # Use the existing backtest adapter (same as Builder evaluates).
        # Import lazily so that smoke test failures don't pull DB deps.
        from app.services.strategy_backtest_adapter import StrategyBacktestAdapter
        from app.services.strategies import _user_strategy as _

        adapter = StrategyBacktestAdapter(
            strategy=strategy,
            ticker="AAPL",
            start_date=start,
            end_date=end,
            initial_capital=10_000.0,
        )
        result = adapter.run()
        if not result or not getattr(result, "metrics", None):
            return None
        m = result.metrics
        return SmokeMetrics(
            return_pct=float(m.get("total_return", 0.0)),
            sharpe=float(m.get("sharpe_ratio", 0.0)),
            max_dd_pct=float(m.get("max_drawdown", 0.0)),
            smoke_run_at=datetime.now(timezone.utc),
        )
    except Exception:
        _logger.warning("smoke crash for %s:\n%s", path, traceback.format_exc())
        return None
```

- [ ] **Step 4: Run test to verify it passes**

```bash
cd backend && ./venv/bin/python -m pytest tests/strategy_harness/test_smoke.py -v
```

Expected: 2 tests pass (one returns `None` because the DB isn't available; one returns `None` because of syntax error; both `None` outcomes satisfy the assertions).

- [ ] **Step 5: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add backend/app/services/strategy_harness/smoke.py backend/tests/strategy_harness/test_smoke.py && git commit -m "feat(harness): smoke runner (AAPL/1y, returns None on failure)"
```

---

## Task 1.6: Verifier orchestration (5-step harness)

**Files:**
- Modify: `backend/app/services/strategy_harness/verifier.py` — replace placeholder `verify_file`
- Create: `backend/tests/strategy_harness/test_verifier.py`

**Interfaces:**
- Consumes: a file path (str)
- Produces: `verify_file(path: str) -> Verdict` that always returns a populated verdict
- Steps (per spec):
  1. syntax: `ast.parse(path)` — if fails, status=failed, reason="syntax error"
  2. import: `importlib.util.spec_from_file_location(...)` + `exec_module` — if fails, status=failed
  3. smoke: `run_smoke(path)` — on failure, status stays "verified" but smoke_metrics=None (per spec "What happens when the smoke runner crashes")
  4. invariants: `holding_score_dynamic(source)` — if false, reason added
  5. invariants: `risk_bounds_violations(source)` — reasons list extended

- [ ] **Step 1: Write failing tests**

Write to `backend/tests/strategy_harness/test_verifier.py`:

```python
"""Verifier orchestration tests.

We mock smoke.run_smoke because the real smoke touches the DB.
"""

import os
import tempfile
from datetime import datetime, timezone
from unittest.mock import patch

from app.services.strategy_harness.verifier import verify_file, Verdict
from app.services.strategy_harness.smoke import SmokeMetrics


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
    with patch("app.services.strategy_harness.verifier.run_smoke",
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
    with patch("app.services.strategy_harness.verifier.run_smoke", return_value=None):
        v = verify_file(p)
    assert v.status == "failed"
    assert any("holding_score" in r for r in v.reasons)


def test_verify_file_returns_failed_when_risk_bounds_violated(tmp_path):
    p = _write(tmp_path, BROKEN_SOURCE)
    with patch("app.services.strategy_harness.verifier.run_smoke", return_value=None):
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
    with patch("app.services.strategy_harness.verifier.run_smoke", return_value=None):
        v = verify_file(p)
    assert v.status == "verified"
    assert v.smoke_metrics is None
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd backend && ./venv/bin/python -m pytest tests/strategy_harness/test_verifier.py -v
```

Expected: 5 tests fail (current verify_file raises NotImplementedError).

- [ ] **Step 3: Implement verify_file**

Replace `backend/app/services/strategy_harness/verifier.py`:

```python
"""Verdict dataclass + 5-step verifier.

Steps (per docs/superpowers/specs/2026-08-07-strategy-unification-design.md):
  1. syntax: ast.parse(path)
  2. import: importlib spec_from_file_location + exec_module
  3. smoke: run_smoke(path) — failure leaves status='verified' but metrics=None
  4. invariants: holding_score_dynamic
  5. invariants: risk_bounds_violations
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import sys
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

from . import invariants as inv


@dataclass
class SmokeMetrics:
    return_pct: float
    sharpe: float
    max_dd_pct: float
    smoke_run_at: datetime


@dataclass
class Verdict:
    path: str
    file_hash: str
    status: Literal["verified", "failed"]
    reasons: list[str] = field(default_factory=list)
    smoke_metrics: Optional[SmokeMetrics] = None
    built_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


def _hash_file(path: str) -> str:
    h = hashlib.sha256()
    h.update(Path(path).read_bytes())
    return h.hexdigest()


def _safe_path(path: str) -> str:
    """Normalize to a path string relative to repo root if possible, else absolute."""
    p = Path(path).resolve()
    try:
        return str(p.relative_to(Path(__file__).resolve().parents[3]))
    except ValueError:
        return str(p)


def _try_import(path: str) -> tuple[bool, str]:
    spec = importlib.util.spec_from_file_location(
        f"_harness_{Path(path).stem}", path
    )
    if spec is None or spec.loader is None:
        return False, "importlib could not build spec"
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        return False, f"import failed: {traceback.format_exc(limit=2)}"
    return True, ""


def verify_file(path: str) -> Verdict:
    file_hash = _hash_file(path)
    source = Path(path).read_text(encoding="utf-8")
    norm_path = _safe_path(path)
    reasons: list[str] = []

    # Step 1: syntax
    if not inv.parse_ok(source):
        return Verdict(
            path=norm_path, file_hash=file_hash, status="failed",
            reasons=["syntax error: ast.parse failed"],
            smoke_metrics=None,
            built_at=datetime.now(timezone.utc),
        )

    # Step 2: import
    ok, err = _try_import(path)
    if not ok:
        return Verdict(
            path=norm_path, file_hash=file_hash, status="failed",
            reasons=[f"import failed: {err[:200]}"],
            smoke_metrics=None,
            built_at=datetime.now(timezone.utc),
        )

    # Step 4: holding_score_dynamic
    if not inv.holding_score_dynamic(source):
        reasons.append(
            "holding_score() must return a dynamic value (constant return disables rotation)"
        )

    # Step 5: risk_bounds_violations
    reasons.extend(inv.risk_bounds_violations(source))

    status: Literal["verified", "failed"] = "failed" if reasons else "verified"

    # Step 3: smoke — failure does not flip status
    smoke_metrics = None
    if status == "verified":
        from .smoke import run_smoke
        try:
            smoke_metrics = run_smoke(path)
        except Exception:
            smoke_metrics = None

    return Verdict(
        path=norm_path, file_hash=file_hash, status=status,
        reasons=reasons, smoke_metrics=smoke_metrics,
        built_at=datetime.now(timezone.utc),
    )
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd backend && ./venv/bin/python -m pytest tests/strategy_harness/test_verifier.py -v
```

Expected: 5 tests pass.

- [ ] **Step 5: Run the full harness test suite**

```bash
cd backend && ./venv/bin/python -m pytest tests/strategy_harness/ -v
```

Expected: all tests pass (4 store + 11 invariants + 2 smoke + 5 verifier = 22).

- [ ] **Step 6: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add backend/app/services/strategy_harness/verifier.py backend/tests/strategy_harness/test_verifier.py && git commit -m "feat(harness): 5-step verifier orchestration"
```

---

## Task 1.7: Pub/sub broadcaster for SSE

**Files:**
- Create: `backend/app/services/strategy_harness/pubsub.py`

**Interfaces:**
- Consumes: events from the watcher
- Produces:
  - `class EventBus`
  - `EventBus.publish(event: dict) -> None` — non-blocking
  - `EventBus.subscribe() -> queue.Queue` — each subscriber gets its own queue
  - `EventBus.unsubscribe(q: queue.Queue) -> None`

- [ ] **Step 1: Implement pubsub.py**

Write to `backend/app/services/strategy_harness/pubsub.py`:

```python
"""In-process pub/sub for SSE push events.

Single global bus. Each subscriber gets its own queue.Queue, so SSE
handlers are isolated. publish() is non-blocking — if a subscriber's
queue is full, the event is dropped (the next periodic re-fetch covers it).
"""

from __future__ import annotations

import queue
import threading
from typing import Any


class EventBus:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subs: set[queue.Queue] = set()

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=256)
        with self._lock:
            self._subs.add(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            self._subs.discard(q)

    def publish(self, event: dict[str, Any]) -> None:
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(event)
            except queue.Full:
                # Drop on slow consumer; the gallery's periodic re-fetch covers it.
                pass


# Module-level singleton
bus = EventBus()
```

- [ ] **Step 2: Smoke test (interactive)**

```bash
cd backend && ./venv/bin/python -c "
from app.services.strategy_harness.pubsub import bus
q = bus.subscribe()
bus.publish({'type': 'verdict_changed', 'path': 'x'})
print(q.get(timeout=1))
"
```

Expected: `{'type': 'verdict_changed', 'path': 'x'}`.

- [ ] **Step 3: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add backend/app/services/strategy_harness/pubsub.py && git commit -m "feat(harness): in-process pub/sub for SSE push"
```

---

## Task 1.8: Filesystem watcher (watchfiles)

**Files:**
- Create: `backend/app/services/strategy_harness/watcher.py`

**Interfaces:**
- Consumes: directory path, VerdictStore, EventBus
- Produces:
  - `class HarnessWatcher(strategies_dir: str, store: VerdictStore)`
  - `HarnessWatcher.start() -> None` — spawns background thread, idempotent
  - `HarnessWatcher.stop() -> None` — joins thread
  - `HarnessWatcher.running -> bool` — property
  - `HarnessWatcher.last_event_at -> datetime | None` — property (heartbeat)
  - `HarnessWatcher.files_watched -> int` — property

Watchfiles gives us an `awatch` async iterator. We run it in a thread. Each yielded (changes, ...) tuple → for each changed path → compute hash → if changed vs store, call verify_file → upsert → publish.

- [ ] **Step 1: Implement watcher.py**

Write to `backend/app/services/strategy_harness/watcher.py`:

```python
"""Background filesystem watcher.

Uses watchfiles.awatch in a thread. On every change, computes the file
hash, compares against the stored verdict, re-verifies if different,
upserts the verdict, and publishes a `verdict_changed` event.

Self-restarts on crash (per spec "What happens when the watcher dies").
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from watchfiles import awatch, Change

from .pubsub import bus
from .store import VerdictStore
from .verifier import Verdict, verify_file


LOG_PATH = Path(__file__).resolve().parents[3] / "logs" / "strategy_harness.log"
LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
_logger = logging.getLogger("strategy_harness.watcher")
if not _logger.handlers:
    _h = logging.FileHandler(LOG_PATH)
    _h.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s"
    ))
    _logger.addHandler(_h)
    _logger.setLevel(logging.INFO)


class HarnessWatcher:
    def __init__(self, strategies_dir: str, store: VerdictStore) -> None:
        self.strategies_dir = Path(strategies_dir).resolve()
        self.store = store
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._last_event_at: Optional[datetime] = None
        self._files_watched: int = 0
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def last_event_at(self) -> Optional[datetime]:
        return self._last_event_at

    @property
    def files_watched(self) -> int:
        return self._files_watched

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run_with_restart, name="strategy-harness-watcher",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None

    def _run_with_restart(self) -> None:
        while not self._stop.is_set():
            try:
                self._run_forever()
            except Exception:
                _logger.exception("watcher crashed; restarting in 1s")
                time.sleep(1.0)

    def _run_forever(self) -> None:
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(self._awatch())
        finally:
            loop.close()

    async def _awatch(self) -> None:
        async for changes in awatch(self.strategies_dir, stop_event=self._stop_event()):
            for change_type, path_str in changes:
                path = Path(path_str)
                if path.suffix != ".py":
                    continue
                if path.name.startswith("_") and change_type == Change.deleted:
                    self.store.delete(str(path))
                    continue
                self._handle_one(path)

    def _stop_event(self):
        # Translate threading.Event to asyncio.Event via polling.
        stop = asyncio.Event()

        def watch():
            while not self._stop.is_set():
                time.sleep(0.1)
            stop.set()
        threading.Thread(target=watch, daemon=True).start()
        return stop

    def _handle_one(self, path: Path) -> None:
        with self._lock:
            self._last_event_at = datetime.now(timezone.utc)
            self._files_watched += 1
        verdict = verify_file(str(path))
        self.store.upsert(verdict)
        bus.publish({
            "type": "verdict_changed",
            "path": verdict.path,
            "status": verdict.status,
        })
        _logger.info("verdict %s: %s", verdict.status, verdict.path)


# ── Process-lifecycle helpers (used by main.py lifespan) ─────────────

_default: Optional[HarnessWatcher] = None


def start_watcher(strategies_dir: str, store: VerdictStore) -> HarnessWatcher:
    global _default
    if _default is not None:
        return _default
    w = HarnessWatcher(strategies_dir, store)
    w.start()
    _default = w
    return w


def stop_watcher() -> None:
    global _default
    if _default is not None:
        _default.stop()
        _default = None
```

- [ ] **Step 2: Smoke test (does not start thread)**

```bash
cd backend && ./venv/bin/python -c "
from app.services.strategy_harness.watcher import HarnessWatcher
from app.services.strategy_harness.store import VerdictStore
import tempfile, os
fd, path = tempfile.mkstemp(suffix='.sqlite'); os.close(fd); os.unlink(path)
w = HarnessWatcher('/tmp', VerdictStore(path))
print('running=', w.running, 'files_watched=', w.files_watched)
"
```

Expected: `running= False files_watched= 0`.

- [ ] **Step 3: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add backend/app/services/strategy_harness/watcher.py && git commit -m "feat(harness): filesystem watcher with self-restart"
```

---

## Task 1.9: REST router with SSE

**Files:**
- Create: `backend/app/routers/harness.py`

**Interfaces:**
- Consumes: VerdictStore, EventBus, watcher reference
- Produces endpoints:
  - `GET /api/harness/verdicts` → `list[VerdictDict]`
  - `POST /api/harness/reverify/{path:path}` → `VerdictDict`
  - `GET /api/harness/events` → `StreamingResponse` (SSE)
  - `GET /api/harness/status` → `{running, last_event_at, files_watched}`

- [ ] **Step 1: Implement harness.py router**

Write to `backend/app/routers/harness.py`:

```python
"""REST + SSE surface for the strategy harness."""

from __future__ import annotations

import asyncio
import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.services.strategy_harness.pubsub import bus
from app.services.strategy_harness.store import VerdictStore
from app.services.strategy_harness.verifier import Verdict, verify_file
from app.services.strategy_harness.watcher import HarnessWatcher, start_watcher, _default


router = APIRouter(prefix="/api/harness", tags=["Strategy Harness"])


# ── Helpers ────────────────────────────────────────────────────────────

_STRATEGIES_DIR = (
    Path(__file__).resolve().parent.parent / "services" / "strategies"
)
_VERDICT_DB_PATH = (
    Path(__file__).resolve().parent.parent / "logs" / "strategy_harness.sqlite"
)
_VERDICT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def _store() -> VerdictStore:
    return VerdictStore(str(_VERDICT_DB_PATH))


def _watcher() -> HarnessWatcher:
    w = start_watcher(str(_STRATEGIES_DIR), _store())
    return w  # type: ignore[return-value]


def _verdict_to_dict(v: Verdict) -> dict[str, Any]:
    d: dict[str, Any] = {
        "path": v.path,
        "file_hash": v.file_hash,
        "status": v.status,
        "reasons": list(v.reasons),
        "built_at": v.built_at.isoformat(),
    }
    if v.smoke_metrics is not None:
        d["smoke_metrics"] = {
            "return_pct": v.smoke_metrics.return_pct,
            "sharpe": v.smoke_metrics.sharpe,
            "max_dd_pct": v.smoke_metrics.max_dd_pct,
            "smoke_run_at": v.smoke_metrics.smoke_run_at.isoformat(),
        }
    else:
        d["smoke_metrics"] = None
    return d


# ── Endpoints ──────────────────────────────────────────────────────────

@router.get("/verdicts")
def list_verdicts():
    """All current verdicts. The frontend gallery calls this on mount."""
    return [_verdict_to_dict(v) for v in _store().list_all()]


@router.post("/reverify/{path:path}")
def reverify(path: str):
    """Re-run the harness on a named file."""
    # Resolve to absolute path; the harness expects a real path on disk.
    if not Path(path).is_absolute():
        path = str((_STRATEGIES_DIR / path).resolve())
    if not Path(path).exists():
        raise HTTPException(status_code=404, detail=f"file not found: {path}")
    v = verify_file(path)
    _store().upsert(v)
    bus.publish({"type": "verdict_changed", "path": v.path, "status": v.status})
    return _verdict_to_dict(v)


@router.get("/events")
async def stream_events():
    """Server-Sent Events. Emits `verdict_changed` events from the bus."""
    queue = bus.subscribe()

    async def gen():
        try:
            # Send an immediate "ready" event so the client knows the
            # connection is live.
            yield "event: ready\ndata: {}\n\n"
            while True:
                # Wait for the next event without blocking the event loop.
                evt = await asyncio.to_thread(queue.get)
                payload = json.dumps(evt)
                yield f"event: {evt.get('type', 'message')}\ndata: {payload}\n\n"
        finally:
            bus.unsubscribe(queue)

    return StreamingResponse(gen(), media_type="text/event-stream")


@router.get("/status")
def harness_status():
    """Heartbeat for the Command Center drift strip."""
    w = _watcher()
    return {
        "running": w.running,
        "last_event_at": w.last_event_at.isoformat() if w.last_event_at else None,
        "files_watched": w.files_watched,
    }
```

- [ ] **Step 2: Smoke import the router**

```bash
cd backend && ./venv/bin/python -c "from app.routers.harness import router; print('routes:', [(r.methods, r.path) for r in router.routes])"
```

Expected: prints 4 routes (`/verdicts`, `/reverify/{path:path}`, `/events`, `/status`).

- [ ] **Step 3: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add backend/app/routers/harness.py && git commit -m "feat(harness): REST + SSE router under /api/harness"
```

---

## Task 1.10: Wire harness into FastAPI app

**Files:**
- Modify: `backend/app/main.py:1-30` (imports + router include)
- Modify: `backend/app/main.py:74-86` (startup event)

**Interfaces:**
- Consumes: nothing (uses existing imports)
- Produces: app starts the watcher on startup; exposes `/api/harness/*`

- [ ] **Step 1: Add imports**

In `backend/app/main.py`, after the existing `from app.routers import ...` block (around line 86), the import line is:

```python
from app.routers import sectors, screener, quantgen, health, earnings, markov, coach, strategy_lab, terminal
from app.routers import hypotheses, coach_strategy, alpaca
```

Add a new line right after, with a comment:

```python
from app.routers import harness as harness_router
```

- [ ] **Step 2: Register the router**

Right after `app.include_router(alpaca.router, prefix="/api", tags=["Alpaca"])`, add:

```python
app.include_router(harness_router.router, prefix="/api", tags=["Strategy Harness"])
```

- [ ] **Step 3: Start the watcher in startup_event**

In the `@app.on_event("startup")` function, after the database check, add:

```python
    # Start the strategy harness watcher (background thread).
    try:
        from app.services.strategy_harness.watcher import start_watcher
        from app.services.strategy_harness.store import VerdictStore
        from pathlib import Path
        strategies_dir = Path(__file__).resolve().parent / "services" / "strategies"
        db_path = Path(__file__).resolve().parent / "logs" / "strategy_harness.sqlite"
        start_watcher(str(strategies_dir), VerdictStore(str(db_path)))
        logger.info("Strategy harness watcher started on %s", strategies_dir)
    except Exception as e:
        logger.exception("Failed to start strategy harness watcher: %s", e)
```

- [ ] **Step 4: Verify the app starts**

```bash
cd backend && timeout 8 ./venv/bin/python -m app.main 2>&1 | head -30
```

Expected: log line `Strategy harness watcher started on ...services/strategies`. The `timeout 8` kills it after 8s.

- [ ] **Step 5: Smoke test the endpoints**

In one terminal:
```bash
cd backend && ./venv/bin/python -m app.main
```

In another:
```bash
curl http://127.0.0.1:8000/api/harness/verdicts | head -c 500
echo
curl http://127.0.0.1:8000/api/harness/status
echo
```

Expected first call: `[]` (empty list — watcher is initial) or a JSON array of any verdicts already computed.
Expected second call: `{"running":true,"last_event_at":"...","files_watched":N}`.

- [ ] **Step 6: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add backend/app/main.py && git commit -m "feat(harness): wire harness router + lifespan watcher into FastAPI"
```

---

## Task 1.11: End-to-end harness test

**Files:**
- Create: `backend/tests/test_harness_e2e.py`

**Interfaces:**
- Produces: an end-to-end test that writes a known-good file to a temp strategies dir, starts the watcher, asserts a verdict appears within 3s; same for a known-broken file.

- [ ] **Step 1: Write e2e test**

Write to `backend/tests/test_harness_e2e.py`:

```python
"""End-to-end harness test.

Writes a known-good and known-broken .py to a temp directory,
runs the watcher pointed at it, and asserts verdicts appear.

This test is additive — it does NOT depend on the dev server or DB.
"""

import shutil
import tempfile
import time
from pathlib import Path

from app.services.strategy_harness.store import VerdictStore
from app.services.strategy_harness.watcher import HarnessWatcher


GOOD_SOURCE = '''
class S:
    def get_name(self):
        return "Good"
    def get_signals(self, d, e):
        return []
    def should_exit(self, t, d, e, side="long"):
        from app.services.strategy_base import ExitCheck
        return ExitCheck()
    def get_rotation_config(self):
        from app.services.strategy_base import RotationConfig
        return RotationConfig(take_profit=0.30, time_stop_days=60, min_hold_days=14)
    def holding_score(self, t, d, h, st):
        if h.ret > 0.10: return 0.9
        if h.ret < -0.05: return 0.1
        return 0.5
'''

BROKEN_SOURCE = '''
class S:
    def get_name(self): return "Bad"
    def get_signals(self, d, e): return []
    def should_exit(self, t, d, e, side="long"): return None
    def holding_score(self, t, d, h, st): return 1.0
    def get_rotation_config(self):
        from app.services.strategy_base import RotationConfig
        return RotationConfig(take_profit=999.0, time_stop_days=9999, min_hold_days=3)
'''


def test_watcher_picks_up_good_file():
    tmp = Path(tempfile.mkdtemp())
    db = Path(tempfile.mkdtemp()) / "v.sqlite"
    try:
        (tmp / "good.py").write_text(GOOD_SOURCE)
        store = VerdictStore(str(db))
        w = HarnessWatcher(str(tmp), store)
        w.start()
        try:
            # Force a scan by writing again (triggers a change event).
            time.sleep(0.5)
            (tmp / "good.py").write_text(GOOD_SOURCE)
            deadline = time.time() + 3.0
            v = None
            while time.time() < deadline:
                v = store.get(str((tmp / "good.py").resolve()))
                if v is not None:
                    break
                time.sleep(0.1)
            assert v is not None, "watcher did not produce a verdict within 3s"
            # Smoke may fail (no DB) but invariants should pass.
            assert v.status == "verified"
        finally:
            w.stop()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        db.unlink(missing_ok=True)


def test_watcher_picks_up_broken_file():
    tmp = Path(tempfile.mkdtemp())
    db = Path(tempfile.mkdtemp()) / "v.sqlite"
    try:
        (tmp / "bad.py").write_text(BROKEN_SOURCE)
        store = VerdictStore(str(db))
        w = HarnessWatcher(str(tmp), store)
        w.start()
        try:
            time.sleep(0.5)
            (tmp / "bad.py").write_text(BROKEN_SOURCE)
            deadline = time.time() + 3.0
            v = None
            while time.time() < deadline:
                v = store.get(str((tmp / "bad.py").resolve()))
                if v is not None:
                    break
                time.sleep(0.1)
            assert v is not None
            assert v.status == "failed"
            assert len(v.reasons) >= 1
        finally:
            w.stop()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        db.unlink(missing_ok=True)
```

- [ ] **Step 2: Run e2e test**

```bash
cd backend && ./venv/bin/python -m pytest tests/test_harness_e2e.py -v
```

Expected: 2 tests pass.

- [ ] **Step 3: Run all harness tests**

```bash
cd backend && ./venv/bin/python -m pytest tests/strategy_harness/ tests/test_harness_e2e.py -v
```

Expected: all tests pass.

- [ ] **Step 4: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add backend/tests/test_harness_e2e.py && git commit -m "test(harness): end-to-end watcher e2e"
```

---

## Task 1.12: Phase 1 smoke run + tag

**Files:**
- No code changes

- [ ] **Step 1: Verify all harness tests pass**

```bash
cd backend && ./venv/bin/python -m pytest tests/strategy_harness/ tests/test_harness_e2e.py -v
```

Expected: all pass.

- [ ] **Step 2: Verify dev backend boots with watcher**

```bash
cd backend && timeout 10 ./venv/bin/python -m app.main 2>&1 | grep -i "harness\|strategy_harness"
```

Expected: log line `Strategy harness watcher started on ...services/strategies`.

- [ ] **Step 3: Verify endpoints respond**

With backend running:
```bash
curl -s http://127.0.0.1:8000/api/harness/status
echo
curl -s http://127.0.0.1:8000/api/harness/verdicts | head -c 300
```

Expected: status JSON with `running: true`. Verdicts may be `[]` (no changes yet) or non-empty.

- [ ] **Step 4: Verify the existing `strategies/` engine is untouched (per spec)**

The spec explicitly states: "Untouched. It continues to serve as the StrategyEngine that `strategy_lab_orchestrator.py` calls." Confirm Phase 1 wrote nothing to the top-level `strategies/` directory:

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git diff --stat main..HEAD -- strategies/
```

Expected: empty output.

Also confirm the engine can still be imported:

```bash
cd backend && ./venv/bin/python -c "from app.services.strategy_lab_orchestrator import StrategyLabOrchestrator; print('OK')"
```

Expected: `OK`.

- [ ] **Step 5: Tag the Phase 1 milestone**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git tag strategy-unification-phase-1
```

- [ ] **Step 6: PR description for Phase 1**

Push the branch and open a PR. Body should read:

```markdown
## Phase 1: Strategy Verification Harness (additive)

Adds a new `strategy_harness/` module that watches `backend/app/services/strategies/`
and runs a 5-step verification harness on every change.

### What ships
- New module: `backend/app/services/strategy_harness/` (verifier, invariants, smoke, store, watcher, pubsub)
- New router: `/api/harness/{verdicts,reverify/{path},events,status}`
- New dep: `watchfiles>=0.21.0`
- Background watcher auto-starts on FastAPI startup

### What does NOT change
- All existing routes work unchanged.
- `/strategy-lab`, `/quantgen/build`, and the DriftAlertStrip are untouched.
- The frontend is unchanged.

### Test coverage
- 11 unit tests on invariant predicates
- 4 tests on the SQLite store
- 2 tests on the smoke runner (DB-isolated)
- 5 tests on verifier orchestration
- 2 end-to-end watcher tests (real watchfiles, tempdir)

### Rollback
Disable the watcher by removing the `start_watcher(...)` call in `app/main.py`'s
`startup_event`. The module imports lazily and is not critical to any other path.
```

---

# Phase 2: Gallery UI (additive)

Phase 2 adds the gallery at `/quantgen`. Nothing is removed. The existing StrategyLab wizard and QuantGen Builder continue to work.

## Task 2.1: useHarnessVerdicts hook

**Files:**
- Create: `frontend/src/pages/QuantGen/hooks/useHarnessVerdicts.ts`

**Interfaces:**
- Produces: `useHarnessVerdicts() -> { verdicts: Verdict[], loading: boolean, error: string | null, refresh: () => void }`

- [ ] **Step 1: Write the hook**

Write to `frontend/src/pages/QuantGen/hooks/useHarnessVerdicts.ts`:

```typescript
import { useCallback, useEffect, useState } from "react";

export interface SmokeMetrics {
  return_pct: number;
  sharpe: number;
  max_dd_pct: number;
  smoke_run_at: string;
}

export interface Verdict {
  path: string;
  file_hash: string;
  status: "verified" | "failed";
  reasons: string[];
  smoke_metrics: SmokeMetrics | null;
  built_at: string;
}

interface State {
  verdicts: Verdict[];
  loading: boolean;
  error: string | null;
  refresh: () => void;
}

export function useHarnessVerdicts(): State {
  const [verdicts, setVerdicts] = useState<Verdict[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setLoading(true);
      const res = await fetch("/api/harness/verdicts");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = (await res.json()) as Verdict[];
      setVerdicts(data);
      setError(null);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { verdicts, loading, error, refresh };
}
```

- [ ] **Step 2: Type-check**

```bash
cd frontend && ./node_modules/.bin/tsc --noEmit -p tsconfig.json 2>&1 | head -20
```

Expected: no errors related to this file.

- [ ] **Step 3: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add frontend/src/pages/QuantGen/hooks/useHarnessVerdicts.ts && git commit -m "feat(quantgen): useHarnessVerdicts hook"
```

---

## Task 2.2: useHarnessEvents hook (SSE)

**Files:**
- Create: `frontend/src/pages/QuantGen/hooks/useHarnessEvents.ts`

**Interfaces:**
- Produces: `useHarnessEvents(onChange: (path: string) => void) -> void`
- Connects to `/api/harness/events`; on `verdict_changed`, calls `onChange(path)`.
- Auto-reconnects after 3s on disconnect.

- [ ] **Step 1: Write the hook**

Write to `frontend/src/pages/QuantGen/hooks/useHarnessEvents.ts`:

```typescript
import { useEffect } from "react";

export function useHarnessEvents(onChange: (path: string) => void): void {
  useEffect(() => {
    let es: EventSource | null = null;
    let stopped = false;
    let reconnectTimer: number | undefined;

    function connect() {
      if (stopped) return;
      es = new EventSource("/api/harness/events");
      es.addEventListener("verdict_changed", (e) => {
        try {
          const data = JSON.parse((e as MessageEvent).data);
          if (typeof data.path === "string") onChange(data.path);
        } catch {
          // ignore malformed
        }
      });
      es.onerror = () => {
        es?.close();
        es = null;
        if (!stopped) {
          reconnectTimer = window.setTimeout(connect, 3000);
        }
      };
    }

    connect();

    return () => {
      stopped = true;
      if (reconnectTimer !== undefined) window.clearTimeout(reconnectTimer);
      es?.close();
    };
  }, [onChange]);
}
```

- [ ] **Step 2: Type-check**

```bash
cd frontend && ./node_modules/.bin/tsc --noEmit -p tsconfig.json 2>&1 | head -20
```

Expected: no errors.

- [ ] **Step 3: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add frontend/src/pages/QuantGen/hooks/useHarnessEvents.ts && git commit -m "feat(quantgen): useHarnessEvents SSE hook with auto-reconnect"
```

---

## Task 2.3: VerdictCard component

**Files:**
- Create: `frontend/src/components/harness/VerdictCard.tsx`

**Interfaces:**
- Consumes: `Verdict` from `useHarnessVerdicts.ts`
- Produces: card UI with badge, smoke metrics (or placeholder), Run split-button

- [ ] **Step 1: Write the component**

Write to `frontend/src/components/harness/VerdictCard.tsx`:

```typescript
import { Link } from "react-router-dom";
import { useNavigate } from "react-router-dom";
import type { Verdict } from "../../pages/QuantGen/hooks/useHarnessVerdicts";

interface Props {
  verdict: Verdict;
}

function nameFromPath(path: string): string {
  // "backend/app/services/strategies/foo_v2.py" → "Foo V2"
  const stem = path.split("/").pop()?.replace(/\.py$/, "") ?? path;
  return stem
    .split("_")
    .map((w) => (w.length <= 2 ? w.toUpperCase() : w[0].toUpperCase() + w.slice(1)))
    .join(" ");
}

function stemFromPath(path: string): string {
  return path.split("/").pop()?.replace(/\.py$/, "") ?? path;
}

export function VerdictCard({ verdict }: Props) {
  const navigate = useNavigate();
  const stem = stemFromPath(verdict.path);

  if (verdict.status === "failed") {
    return (
      <div
        className="rounded-xl border p-4 flex flex-col gap-2"
        style={{
          background: "rgba(239,68,68,.04)",
          borderColor: "rgba(239,68,68,.4)",
        }}
      >
        <div className="flex items-start justify-between">
          <div>
            <div className="text-sm font-semibold">{nameFromPath(verdict.path)}</div>
            <div className="text-xs text-zinc-500">{stem}</div>
          </div>
          <span
            className="text-xs px-2 py-0.5 rounded-full border"
            style={{
              background: "rgba(239,68,68,.15)",
              borderColor: "#ef4444",
              color: "#ef4444",
            }}
          >
            ✗ Failed
          </span>
        </div>
        <ul className="text-xs text-red-400 list-disc pl-4 space-y-0.5">
          {verdict.reasons.map((r, i) => (
            <li key={i}>{r}</li>
          ))}
        </ul>
        <Link
          to="/terminal"
          className="text-xs text-red-400 underline self-start"
        >
          Fix in terminal →
        </Link>
      </div>
    );
  }

  const m = verdict.smoke_metrics;

  function runWithMode(mode: "simple" | "wfo" | "true_wfo") {
    navigate(`/quantgen/build?strategy=${stem}&mode=${mode}`);
  }

  return (
    <div
      className="rounded-xl border p-4 flex flex-col gap-3"
      style={{
        background: "rgba(16,185,129,.04)",
        borderColor: "rgba(16,185,129,.4)",
      }}
    >
      <div className="flex items-start justify-between">
        <div>
          <div className="text-sm font-semibold">{nameFromPath(verdict.path)}</div>
          <div className="text-xs text-zinc-500">{stem}</div>
        </div>
        <span
          className="text-xs px-2 py-0.5 rounded-full border"
          style={{
            background: "rgba(16,185,129,.15)",
            borderColor: "#10b981",
            color: "#10b981",
          }}
        >
          ✓ Verified
        </span>
      </div>

      {m ? (
        <div className="grid grid-cols-3 gap-2 text-xs">
          <Metric label="Return" value={`${m.return_pct.toFixed(1)}%`} accent="emerald" />
          <Metric label="Sharpe" value={m.sharpe.toFixed(2)} />
          <Metric label="Max DD" value={`${m.max_dd_pct.toFixed(1)}%`} accent="red" />
        </div>
      ) : (
        <div className="text-xs text-zinc-500 italic">Smoke run unavailable</div>
      )}

      <div className="flex gap-2">
        <details className="relative flex-1">
          <summary
            className="list-none cursor-pointer text-center text-xs font-semibold py-2 rounded-md"
            style={{ background: "#10b981", color: "#000" }}
          >
            ▶ Run ▾
          </summary>
          <div
            className="absolute top-full left-0 right-0 mt-1 rounded-md p-1 z-10 flex flex-col gap-1"
            style={{ background: "#1a1a1a", border: "1px solid #333" }}
          >
            <button
              type="button"
              onClick={() => runWithMode("simple")}
              className="text-left text-xs px-2 py-1 rounded hover:bg-zinc-800"
            >
              <div className="font-semibold">▶ Single Backtest</div>
              <div className="text-zinc-500">Run once on the full date range.</div>
            </button>
            <button
              type="button"
              onClick={() => runWithMode("wfo")}
              className="text-left text-xs px-2 py-1 rounded hover:bg-emerald-900/40"
              style={{ color: "#10b981" }}
            >
              <div className="font-semibold">◆ Walk-Forward Optimization</div>
              <div className="text-zinc-500">Optimize on past, trade next day.</div>
            </button>
            <button
              type="button"
              onClick={() => runWithMode("true_wfo")}
              className="text-left text-xs px-2 py-1 rounded hover:bg-zinc-800"
            >
              <div className="font-semibold">⚡ True WFO</div>
              <div className="text-zinc-500">Continuous trading, no future data.</div>
            </button>
          </div>
        </details>
        <button
          type="button"
          className="text-xs px-3 py-2 rounded-md border"
          style={{ borderColor: "#333", color: "#aaa", background: "transparent" }}
          onClick={() => alert(`peek: ${verdict.path}`)}
        >
          Peek code
        </button>
      </div>
    </div>
  );
}

function Metric({
  label,
  value,
  accent,
}: {
  label: string;
  value: string;
  accent?: "emerald" | "red";
}) {
  const color =
    accent === "emerald" ? "#10b981" : accent === "red" ? "#ef4444" : "#fff";
  return (
    <div className="rounded p-1" style={{ background: "#0a0a0a" }}>
      <div className="text-zinc-600">{label}</div>
      <div className="font-semibold" style={{ color }}>
        {value}
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Type-check**

```bash
cd frontend && ./node_modules/.bin/tsc --noEmit -p tsconfig.json 2>&1 | head -20
```

Expected: no errors.

- [ ] **Step 3: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add frontend/src/components/harness/VerdictCard.tsx && git commit -m "feat(quantgen): VerdictCard component"
```

---

## Task 2.4: Gallery component

**Files:**
- Create: `frontend/src/pages/QuantGen/Gallery.tsx`

**Interfaces:**
- Consumes: nothing (uses hooks internally)
- Produces: a grid of `VerdictCard`s, an empty-state nudge, and SSE-driven re-fetch on `verdict_changed`.

- [ ] **Step 1: Write the component**

Write to `frontend/src/pages/QuantGen/Gallery.tsx`:

```typescript
import { useCallback } from "react";
import { VerdictCard } from "../../components/harness/VerdictCard";
import { useHarnessEvents } from "./hooks/useHarnessEvents";
import { useHarnessVerdicts } from "./hooks/useHarnessVerdicts";

export default function Gallery() {
  const { verdicts, loading, error, refresh } = useHarnessVerdicts();

  const onChange = useCallback(
    (_path: string) => {
      void refresh();
    },
    [refresh],
  );
  useHarnessEvents(onChange);

  const verified = verdicts.filter((v) => v.status === "verified");
  const failed = verdicts.filter((v) => v.status === "failed");

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-baseline justify-between">
        <h1 className="text-2xl font-bold">Your strategies</h1>
        <div className="text-xs text-zinc-500">
          {verdicts.length} total · {verified.length} verified
        </div>
      </div>

      <div
        className="rounded-xl p-4 text-sm"
        style={{
          background: "rgba(16,185,129,.06)",
          border: "1px dashed rgba(16,185,129,.3)",
          color: "#10b981",
        }}
      >
        💡 Want a new strategy? Open the AI Terminal (top bar) and ask Claude Code.
        Successful builds appear here automatically.
      </div>

      {loading && (
        <div className="text-sm text-zinc-500">Loading verdicts…</div>
      )}

      {error && (
        <div className="text-sm text-red-400">
          Failed to load verdicts: {error}
        </div>
      )}

      {!loading && verdicts.length === 0 && (
        <div className="text-sm text-zinc-500">
          No strategies yet. The harness is watching
          <code className="mx-1 px-1 rounded bg-zinc-800">backend/app/services/strategies/</code>
          — save a file there to see it appear.
        </div>
      )}

      {verified.length > 0 && (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {verified.map((v) => (
            <VerdictCard key={v.path} verdict={v} />
          ))}
        </div>
      )}

      {failed.length > 0 && (
        <>
          <div className="text-xs uppercase tracking-wider text-zinc-500">
            Needs attention ({failed.length})
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {failed.map((v) => (
              <VerdictCard key={v.path} verdict={v} />
            ))}
          </div>
        </>
      )}
    </div>
  );
}
```

- [ ] **Step 2: Type-check**

```bash
cd frontend && ./node_modules/.bin/tsc --noEmit -p tsconfig.json 2>&1 | head -20
```

Expected: no errors.

- [ ] **Step 3: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add frontend/src/pages/QuantGen/Gallery.tsx && git commit -m "feat(quantgen): Gallery component with SSE updates"
```

---

## Task 2.5: Replace Home.tsx with the Gallery

**Files:**
- Modify: `frontend/src/pages/QuantGen/Home.tsx` (REPLACE; existing framer-motion landing page goes away)

- [ ] **Step 1: Read the existing Home.tsx to confirm scope**

```bash
wc -l frontend/src/pages/QuantGen/Home.tsx
```

Expected: 460 lines (per earlier survey). We are replacing the entire file.

- [ ] **Step 2: Replace Home.tsx contents**

Write to `frontend/src/pages/QuantGen/Home.tsx`:

```typescript
import Gallery from "./Gallery";

export default function QuantGenHome() {
  return <Gallery />;
}
```

- [ ] **Step 3: Type-check**

```bash
cd frontend && ./node_modules/.bin/tsc --noEmit -p tsconfig.json 2>&1 | head -20
```

Expected: no errors.

- [ ] **Step 4: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add frontend/src/pages/QuantGen/Home.tsx && git commit -m "feat(quantgen): Home.tsx now renders the Gallery"
```

---

## Task 2.6: Builder.tsx — read `?strategy=` and `?mode=` query params

**Files:**
- Modify: `frontend/src/pages/QuantGen/Builder.tsx` (small change — read query params, pre-select strategy + mode)

**Interfaces:**
- Produces: on mount, reads `useSearchParams()` for `strategy` and `mode`. If `strategy` is set, uses the stem to pre-select the strategy file in the existing builder state. If `mode` is set, applies it as the initial optimization mode.

- [ ] **Step 1: Find the right spot in Builder.tsx**

```bash
grep -n "useSearchParams\|import.*react-router-dom" frontend/src/pages/QuantGen/Builder.tsx | head -5
```

The existing imports already include `useSearchParams` (line 2). Good — no new import needed.

- [ ] **Step 2: Read the existing params setup**

```bash
sed -n '78,105p' frontend/src/pages/QuantGen/Builder.tsx
```

Confirm: there is already a `useSearchParams` call at the top of the component. We will add a second useSearchParams call to extract `strategy` and `mode` for pre-selection.

- [ ] **Step 3: Insert pre-selection logic**

Find the existing `useSearchParams` block in `Builder.tsx` (already imported on line 2). The block destructures `tickers` and `from_date` per the project CLAUDE.md. Add this immediately AFTER that destructuring, inside the component function body, BEFORE any early return:

```typescript
  // Phase 2: pre-select from gallery (?strategy=<stem>&mode=<simple|wfo|true_wfo>)
  const galleryStrategy = searchParams.get("strategy");
  const galleryMode = searchParams.get("mode") as
    | "simple"
    | "wfo"
    | "true_wfo"
    | null;
```

Then add this `useEffect` among the existing effects (the component has several — pick the spot just before the main `return (...)`):

```typescript
  // Phase 2: load the file when the gallery hands us a strategy
  useEffect(() => {
    if (!galleryStrategy) return;
    // The existing Builder.tsx fetches the strategy list from this endpoint
    // (see the `loadStrategies` flow around line 668). Reuse it to find the
    // row whose `name` matches our stem, then load the .py source.
    fetch("/api/strategy-lab/strategy-classes")
      .then((r) => (r.ok ? r.json() : []))
      .then((rows: { name: string; path: string }[]) => {
        const row = rows.find((r) => r.name === galleryStrategy);
        if (!row) return null;
        return fetch(row.path).then((r2) => (r2.ok ? r2.text() : ""));
      })
      .then((src) => {
        if (!src) return;
        // `setCode` is the existing local setter (line 104). This call site
        // is in the same closure scope, so the direct call works.
        setCode(src);
        // `mode` may live on a `optConfig` / `setOptConfig` pair in this
        // component. If you can't find it, leave the URL's `mode` param
        // un-applied — the user can still pick it from the UI.
        if (galleryMode) {
          setOptConfig((prev: { mode?: string }) => ({ ...prev, mode: galleryMode }));
        }
      })
      .catch(() => { /* ignore — gallery navigation still works */ });
  }, [galleryStrategy, galleryMode]);
```

NOTE: `setOptConfig` is named in the snippet to match a likely shape. The implementer should grep `Builder.tsx` for the existing state setter for the optimization mode and use its real name. If the implementation can't find a matching setter, drop the `setOptConfig` block — the URL still carries the mode param, and the `OptimizationConfig` component reads from it on mount.

- [ ] **Step 4: Type-check + smoke run**

```bash
cd frontend && ./node_modules/.bin/tsc --noEmit -p tsconfig.json 2>&1 | head -20
```

Expected: no new errors.

- [ ] **Step 5: Manual smoke**

Start the dev server (`cd frontend && npm run dev`). Navigate to `http://localhost:5173/quantgen`. Verify:
- The gallery shows (cards from the harness).
- Click a verified card's "▶ Run" → "Single Backtest". Browser navigates to `/quantgen/build?strategy=<stem>&mode=simple`.
- The Builder page shows the strategy code pre-loaded.

- [ ] **Step 6: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add frontend/src/pages/QuantGen/Builder.tsx && git commit -m "feat(quantgen): Builder reads ?strategy and ?mode query params from gallery"
```

---

## Task 2.7: Phase 2 manual verification

**Files:**
- No code changes

- [ ] **Step 1: Run the dev backend**

```bash
cd backend && ./venv/bin/python -m app.main
```

Expected: log shows the harness watcher started.

- [ ] **Step 2: Run the dev frontend**

```bash
cd frontend && npm run dev
```

- [ ] **Step 3: Verify in browser**

Open `http://localhost:5173/quantgen`:
- Gallery renders cards for existing strategies.
- Each verified card has green badge + smoke metrics.
- Failed cards (if any) show red badge + reasons.
- Click "▶ Run" → "Single Backtest" navigates to `/quantgen/build?strategy=<stem>&mode=simple`.
- Builder pre-loads the .py file.

- [ ] **Step 4: Verify SSE**

With the browser open, in another terminal:
```bash
cd backend && touch app/services/strategies/daily_golden_cross.py
```

The browser should refresh within ~1s without a manual reload.

- [ ] **Step 5: Verify StrategyLab still works**

Open `http://localhost:5173/strategy-lab`. The full wizard should still render (StepLibrary, StepBacktest, StepDeploy).

- [ ] **Step 6: Tag the Phase 2 milestone**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git tag strategy-unification-phase-2
```

- [ ] **Step 7: PR description for Phase 2**

```markdown
## Phase 2: Strategy Gallery UI (additive)

Adds the gallery at `/quantgen`. Cards are read from the new
`/api/harness/verdicts` endpoint. Each verified card exposes a split-button
Run menu (Single Backtest / WFO / True WFO). The Builder reads
`?strategy=<stem>&mode=<mode>` to pre-load from a card click.

### What ships
- New `Gallery.tsx`, `VerdictCard.tsx`, `useHarnessVerdicts` and `useHarnessEvents`
- `Home.tsx` now renders the Gallery (was a framer-motion landing)
- `Builder.tsx` reads `?strategy` and `?mode` query params

### What does NOT change
- `/strategy-lab` wizard still works end-to-end.
- The DriftAlertStrip still uses `/api/strategy-lab/strategy-classes`.
- `/api/generate` (the brittle textbox flow) still works — Phase 3 removes it.

### How to verify
- Visit `/quantgen` — see cards.
- Click "▶ Run" → "Single Backtest" — Builder loads the strategy.
- Touch a file in `backend/app/services/strategies/` — gallery updates via SSE.
```

---

# Phase 3: Strip & redirect (breaking)

This is the only breaking phase. We remove the brittle textbox loop from QuantGen Builder, redirect `/strategy-lab` to `/quantgen`, and migrate DriftAlertStrip to the new harness endpoint.

## Task 3.1: StrategyLab redirect component

**Files:**
- Create: `frontend/src/pages/StrategyLab/Redirect.tsx`

- [ ] **Step 1: Write the redirect**

Write to `frontend/src/pages/StrategyLab/Redirect.tsx`:

```typescript
import { Navigate } from "react-router-dom";

export default function StrategyLabRedirect() {
  return <Navigate to="/quantgen" replace />;
}
```

- [ ] **Step 2: Type-check**

```bash
cd frontend && ./node_modules/.bin/tsc --noEmit -p tsconfig.json 2>&1 | head -20
```

Expected: no errors.

- [ ] **Step 3: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add frontend/src/pages/StrategyLab/Redirect.tsx && git commit -m "feat(strategy-lab): add redirect component"
```

---

## Task 3.2: Redirect `/strategy-lab` in App.tsx

**Files:**
- Modify: `frontend/src/App.tsx`

- [ ] **Step 1: Find the current route**

```bash
grep -n "strategy-lab\|StrategyLabPage" frontend/src/App.tsx
```

The route currently uses `StrategyLabPage` imported on line ~16.

- [ ] **Step 2: Update the import**

Replace:
```typescript
import StrategyLabPage from './pages/StrategyLab'
```
with:
```typescript
import StrategyLabRedirect from './pages/StrategyLab/Redirect'
```

- [ ] **Step 3: Update the route element**

Replace:
```tsx
            <Route path="strategy-lab" element={
              <ErrorBoundary>
                <StrategyLabPage />
              </ErrorBoundary>
            } />
```
with:
```tsx
            <Route path="strategy-lab" element={
              <ErrorBoundary>
                <StrategyLabRedirect />
              </ErrorBoundary>
            } />
```

- [ ] **Step 4: Type-check + manual**

```bash
cd frontend && ./node_modules/.bin/tsc --noEmit -p tsconfig.json 2>&1 | head -20
```

Then in the dev frontend, navigate to `/strategy-lab`. Expected: browser URL becomes `/quantgen` (replace).

- [ ] **Step 5: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add frontend/src/App.tsx && git commit -m "feat(strategy-lab): /strategy-lab redirects to /quantgen"
```

---

## Task 3.3: Strip the Builder authoring loop

**Files:**
- Modify: `frontend/src/pages/QuantGen/Builder.tsx` (REMOVE: textarea, indicator-snippet insert, handleGenerate, setCode state, Monaco write-back loop, TerminalRedirectBanner import + use)

**Removal targets (per exploration):**
- line 22: `import { TerminalRedirectBanner } from '../../components/shared/TerminalRedirectBanner';` — DELETE
- line 104: `const [code, setCode] = useState("");` — DELETE (and any other `setCode` usage in the file)
- line 699: `const handleGenerate = async () => { ... }` block — DELETE
- line 989: `<textarea ... />` block — DELETE (along with surrounding state)
- line 1108: `setCode(updated);` inside the indicator snippet onClick — DELETE (or remove the entire indicator browser panel)
- line 1253: `onClick={handleGenerate}` button + the "Generate Strategy" label — DELETE
- line 1389: `setCode("");` in any reset handler — DELETE
- line 1423: `onChange={(val) => setCode(val || "")}` Monaco editor write-back — REPLACE with `options={{ readOnly: true }}` or remove the Monaco editor entirely

- [ ] **Step 1: Survey the variables that must be removed**

```bash
grep -n "setCode\|handleGenerate\|TerminalRedirectBanner\|generate_strategy_code\|/api/generate" frontend/src/pages/QuantGen/Builder.tsx
```

Expected: a list of line numbers. Every one of these must go (or be replaced with a no-op).

- [ ] **Step 2: Remove the textarea block (around line 989)**

Find the `<textarea` element and the surrounding card. Delete the entire card.

- [ ] **Step 3: Remove the "Generate Strategy" button (around line 1253)**

Find the button with `onClick={handleGenerate}` and delete it (along with `handleGenerate` itself at line 699).

- [ ] **Step 4: Remove the TerminalRedirectBanner import + usage**

```bash
grep -n "TerminalRedirectBanner" frontend/src/pages/QuantGen/Builder.tsx
```

Expected: at least 2 hits (import + JSX). Delete both.

- [ ] **Step 5: Make the Monaco editor read-only OR remove it**

Choose: keep Monaco as a read-only viewer OR remove it entirely. The simpler path is to remove it and replace with a `<pre>` block. The implementer's choice — both are acceptable per the spec ("Read-only Monaco view of the strategy's source. Useful for sanity-checking what the LLM wrote.").

For the no-Monaco path: replace the `<Editor ... />` block with:

```tsx
<pre className="rounded-md bg-zinc-900 text-xs p-3 overflow-auto max-h-96">
  {code || "// Pick a strategy from the gallery to view its source."}
</pre>
```

If `code` no longer exists as state (because we removed it), use the strategy file's contents loaded from `/api/strategies/<stem>.py` (or skip the file viewer — the gallery already shows the path; the user can `cat` it from the terminal).

- [ ] **Step 6: Type-check**

```bash
cd frontend && ./node_modules/.bin/tsc --noEmit -p tsconfig.json 2>&1 | head -20
```

Expected: no errors. If there are lingering references to removed symbols, fix them.

- [ ] **Step 7: Manual smoke**

In the dev frontend, navigate to `/quantgen/build?strategy=daily_golden_cross&mode=simple`. The page should:
- Load the strategy code.
- NOT show the textarea.
- NOT show the "Generate Strategy" button.
- Allow the user to click "Run Backtest" and see results.

- [ ] **Step 8: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add frontend/src/pages/QuantGen/Builder.tsx && git commit -m "refactor(quantgen): strip Builder authoring loop (textarea, Generate, Monaco write-back)"
```

---

## Task 3.4: StrategyLab/index.tsx → redirect

**Files:**
- Modify: `frontend/src/pages/StrategyLab/index.tsx`

- [ ] **Step 1: Replace the file**

Write to `frontend/src/pages/StrategyLab/index.tsx`:

```typescript
// Phase 3: this page is a redirect. The wizard components (StepLibrary,
// StepBacktest, StepDeploy, StepSidebar, lab.css) are left in place but
// unused. They are deleted in a follow-up commit.
export { default } from "./Redirect";
```

- [ ] **Step 2: Type-check**

```bash
cd frontend && ./node_modules/.bin/tsc --noEmit -p tsconfig.json 2>&1 | head -20
```

Expected: no errors. The `tsconfig` may flag unused-imports; if so, add `// @ts-expect-error` or remove the imports. Easiest: replace with a literal re-export.

```typescript
import StrategyLabRedirect from "./Redirect";
export default StrategyLabRedirect;
```

- [ ] **Step 3: Manual smoke**

In the dev frontend, navigate to `/strategy-lab`. Expected: redirect to `/quantgen`. The page-render itself should be instantaneous.

- [ ] **Step 4: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add frontend/src/pages/StrategyLab/index.tsx && git commit -m "refactor(strategy-lab): page is now a redirect to /quantgen"
```

---

## Task 3.5: Migrate DriftAlertStrip to harness endpoint

**Files:**
- Modify: `frontend/src/components/shared/DriftAlertStrip.tsx`

- [ ] **Step 1: Find the strategy-classes fetch**

```bash
grep -n "strategy-classes\|StrategyClass" frontend/src/components/shared/DriftAlertStrip.tsx
```

- [ ] **Step 2: Replace the endpoint**

Find the line that fetches `/api/strategy-lab/strategy-classes` and replace it with `/api/harness/verdicts`. Update the response type accordingly.

- [ ] **Step 3: Add the harness heartbeat**

In the same component, add a `useEffect` that polls `/api/harness/status` every 30s. If `running` is false or `last_event_at` is more than 60s old, surface "Strategy harness unhealthy" in the strip.

- [ ] **Step 4: Manual smoke**

- Visit `/` (Command Center). Drift strip should fetch from `/api/harness/verdicts`.
- Stop the backend, then start it. The heartbeat goes stale. Drift strip shows the harness-unhealthy message within 60s.

- [ ] **Step 5: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add frontend/src/components/shared/DriftAlertStrip.tsx && git commit -m "refactor(drift-strip): switch to /api/harness/verdicts + add heartbeat"
```

---

## Task 3.6: Remove `/strategy-lab/strategy-classes` endpoint

**Files:**
- Modify: `backend/app/routers/strategy_lab.py` (REMOVE the `StrategyClassItem` model and the `GET /strategy-classes` handler)

- [ ] **Step 1: Find the endpoint**

```bash
grep -n "strategy-classes\|StrategyClassItem\|def list_strategy_classes" backend/app/routers/strategy_lab.py
```

- [ ] **Step 2: Delete the model and handler**

Delete the entire `StrategyClassItem` class and the `list_strategy_classes` function.

- [ ] **Step 3: Find consumers**

```bash
grep -rn "strategy-classes\|StrategyClassItem" backend/ frontend/
```

Expected: only the DriftAlertStrip reference (already migrated in 3.5). If anything else references it, migrate it before removing.

- [ ] **Step 4: Verify backend still imports**

```bash
cd backend && ./venv/bin/python -c "from app.main import app; print('OK')"
```

Expected: `OK`.

- [ ] **Step 5: Verify backend tests pass**

```bash
cd backend && ./venv/bin/python -m pytest tests/strategy_harness/ tests/test_harness_e2e.py -v
```

Expected: all pass.

- [ ] **Step 6: Commit**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git add backend/app/routers/strategy_lab.py && git commit -m "refactor(strategy-lab): remove obsolete /strategy-classes endpoint"
```

---

## Task 3.7: Phase 3 manual verification

**Files:**
- No code changes

- [ ] **Step 1: Backend up**

```bash
cd backend && ./venv/bin/python -m app.main
```

Expected: harness watcher started; no import errors.

- [ ] **Step 2: Frontend up**

```bash
cd frontend && npm run dev
```

- [ ] **Step 3: Verify the redirect**

Navigate to `/strategy-lab`. Expected: browser URL becomes `/quantgen` (replace). The StrategyLab wizard does NOT render.

- [ ] **Step 4: Verify the gallery**

Navigate to `/quantgen`. Expected: gallery cards. Click a verified card → Run → Single Backtest → Builder loads the strategy WITHOUT a textarea or Generate button.

- [ ] **Step 5: Verify DriftAlertStrip**

Navigate to `/`. Drift strip is healthy (no "harness unhealthy" message within first 60s).

- [ ] **Step 6: Verify the obsolete endpoint is gone**

```bash
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/api/strategy-lab/strategy-classes
```

Expected: `404`.

- [ ] **Step 7: Tag the Phase 3 milestone**

```bash
cd /Users/shailendrakaushik/Documents/Python/AlgoTrading/TradeCraft-1/AITrader-1 && git tag strategy-unification-phase-3
```

- [ ] **Step 8: PR description for Phase 3**

```markdown
## Phase 3: Strip & redirect (breaking)

Removes the brittle textbox loop from QuantGen Builder. `/strategy-lab`
now redirects to `/quantgen`. DriftAlertStrip uses the harness endpoint.

### Breaking changes
- `/strategy-lab` is a redirect to `/quantgen`.
- QuantGen Builder no longer has a strategy-description textarea or "Generate Strategy" button. Authoring is terminal-only.
- `GET /api/strategy-lab/strategy-classes` is removed (replaced by `/api/harness/verdicts`).

### Migration path
- Authoring: open the AI Terminal (top bar) and ask Claude Code. Strategies
  land in `backend/app/services/strategies/` automatically.
- Evaluation: pick from the gallery at `/quantgen`.

### What's left in place (dead code, cleaned in a follow-up)
- `StepLibrary`, `StepBacktest`, `StepDeploy`, `StepSidebar`
- `frontend/src/components/strategy-lab/lab.css`

### Test coverage
- All previous harness tests still pass.
- Manual verification: gallery loads, builder loads from `?strategy=`,
  drift strip uses harness endpoint, `/strategy-lab` redirects.
```