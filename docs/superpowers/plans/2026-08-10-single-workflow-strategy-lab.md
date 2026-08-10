# Single-Workflow Strategy Lab Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Consolidate the TradeCraft app into a single closed-loop workflow — ideate → create/verify via Claude Code → run a configurable batch of backtests over random date windows ending yesterday → read a full trade-ledger HTML report → learn from `params.json` tweaks and re-run the *identical* dates for an apples-to-apples A/B comparison → deploy the winner to Alpaca paper.

**Architecture:** A new `batch_runner` service fans out N independent `StrategyBacktestAdapter` runs, persisted as per-run performance ledgers plus a pinned `date-manifest.json`. A `ParameterizedStrategy` wrapper applies `params.json` overrides (RotationConfig + `max_holdings`/`sizing_pcts`) without editing strategy code. A paired A/B diff generator compares batch A vs batch B on identical start dates and emits a machine-readable verdict. The frontend collapses to 4 surfaces; legacy Builder/WFO code is deleted after grep-verified no live importers.

**Tech Stack:** FastAPI (existing), React + react-router (existing), `StrategyBacktestAdapter` (existing), `strategy-crafter` skill + harness Gallery (existing), `deployments_registry` + `alpaca_runner` (existing), pytest, watchfiles.

## Global Constraints

- **Worktree only:** All work happens in the experiment worktree `AITrader-Lab-Experiment` (branch `consolidate-single-workflow`). Do not touch `AITrader-1`.
- **Every removal is grep-gated:** before deleting any file/router/endpoint, run `grep -rn "<symbol>" backend/app frontend/src --include="*.py" --include="*.tsx" --include="*.ts"` and confirm the only hits are in code being deleted in the same task.
- **Python interpreter:** use `backend/venv/bin/python` from `backend/`. DB engine: `from app.db.database import engine` (never `create_engine`).
- **JSON safety:** every value persisted/serialized goes through `_json_safe()` (reject NaN/Infinity → `None`).
- **Re-run guarantee:** a supplied `date-manifest.json` is used verbatim — the runner must NEVER regenerate dates when a manifest is passed.
- **TDD:** write the failing test, confirm it fails, implement, confirm it passes, commit — per task.
- **Model note:** subagents use `model: "sonnet"` per CLAUDE.md.

---

### Task 1: `ParameterizedStrategy` wrapper + params contract

**Files:**
- Create: `backend/app/services/parameterized_strategy.py`
- Test: `backend/tests/test_parameterized_strategy.py`

**Interfaces:**
- Consumes: `RotationConfig`, `Strategy` from `app.services.strategy_base`.
- Produces: `class ParameterizedStrategy`:
  - `__init__(self, strategy: Strategy, params: Dict[str, Any])`
  - `get_rotation_config() -> RotationConfig`
  - `max_holdings -> int` (property)
  - `sizing_pcts -> List[float]` (property)
  - `__getattr__(self, name)` → delegates to base strategy.
  - `params` contract: keys are `RotationConfig.__dataclass_fields__` keys OR `max_holdings` OR `sizing_pcts`. Unknown keys are ignored.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_parameterized_strategy.py
import pytest
from dataclasses import replace
from app.services.strategy_base import RotationConfig, Strategy, Signal, ExitCheck
from app.services.parameterized_strategy import ParameterizedStrategy


class _Dummy(Strategy):
    def get_name(self) -> str:
        return "Dummy"
    def get_signals(self, as_of_date, engine):
        return []
    def should_exit(self, ticker, as_of_date, engine, side="long"):
        return ExitCheck()
    @property
    def max_holdings(self) -> int:
        return 5
    @property
    def sizing_pcts(self):
        return [0.30, 0.25, 0.20, 0.15, 0.10]
    def get_rotation_config(self) -> RotationConfig:
        return RotationConfig(take_profit=0.30, trailing_stop=0.20, time_stop_days=60)


def test_rotation_config_overrides():
    wrapped = ParameterizedStrategy(_Dummy(), {"take_profit": 0.45, "time_stop_days": 90})
    cfg = wrapped.get_rotation_config()
    assert cfg.take_profit == 0.45
    assert cfg.time_stop_days == 90
    # untouched fields keep base values
    assert cfg.trailing_stop == 0.20


def test_max_holdings_and_sizing_override():
    wrapped = ParameterizedStrategy(_Dummy(), {"max_holdings": 3, "sizing_pcts": [0.5, 0.3, 0.2]})
    assert wrapped.max_holdings == 3
    assert wrapped.sizing_pcts == [0.5, 0.3, 0.2]


def test_empty_params_delegates_to_base():
    wrapped = ParameterizedStrategy(_Dummy(), {})
    assert wrapped.max_holdings == 5
    assert wrapped.get_name() == "Dummy"
    assert wrapped.get_rotation_config().take_profit == 0.30


def test_unknown_params_ignored():
    wrapped = ParameterizedStrategy(_Dummy(), {"bogus_key": 123})
    assert wrapped.get_rotation_config().take_profit == 0.30
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && ./venv/bin/python -m pytest tests/test_parameterized_strategy.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.services.parameterized_strategy'`

- [ ] **Step 3: Write the implementation**

```python
# backend/app/services/parameterized_strategy.py
"""Wrap a Strategy so a params dict overrides config without editing code.

The batch runner uses this so batch B can differ from batch A purely via
`params.json` — the strategy file itself is unchanged.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Dict, List

from app.services.strategy_base import RotationConfig, Strategy

# Strategy-level knobs the wrapper recognizes beyond RotationConfig fields.
_STRATEGY_KNOBS = {"max_holdings", "sizing_pcts"}


class ParameterizedStrategy:
    """Delegates all Strategy methods to a base instance, overriding config knobs."""

    def __init__(self, strategy: Strategy, params: Dict[str, Any]):
        self._base = strategy
        self._params = params or {}

    def get_rotation_config(self) -> RotationConfig:
        cfg = self._base.get_rotation_config()
        rc_fields = RotationConfig.__dataclass_fields__
        rc_overrides = {k: v for k, v in self._params.items() if k in rc_fields}
        return replace(cfg, **rc_overrides) if rc_overrides else cfg

    @property
    def max_holdings(self) -> int:
        return self._params.get("max_holdings", self._base.max_holdings)

    @property
    def sizing_pcts(self) -> List[float]:
        return self._params.get("sizing_pcts", self._base.sizing_pcts)

    def __getattr__(self, name: str):
        # Called only when normal lookup fails; delegate everything else.
        return getattr(self._base, name)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && ./venv/bin/python -m pytest tests/test_parameterized_strategy.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/parameterized_strategy.py backend/tests/test_parameterized_strategy.py
git commit -m "feat(batch): ParameterizedStrategy wrapper for params.json overrides"
```

---

### Task 2: Date-manifest generation

**Files:**
- Create: `backend/app/services/date_manifest.py`
- Test: `backend/tests/test_date_manifest.py`

**Interfaces:**
- Consumes: nothing internal.
- Produces:
  - `generate_manifest(n: int, end_date: str, min_window_days: int = 365, start_floor: str = "2018-01-01", seed: Optional[int] = None) -> List[str]` — returns `n` start dates, uniformly random in `[start_floor, end_date - min_window_days]`, sorted ascending. Deterministic for a given `seed`.
  - `load_manifest(path: Union[str, Path]) -> List[str]`
  - `save_manifest(path: Union[str, Path], dates: List[str]) -> None` — writes JSON `{"seed": ..., "start_dates": [...]}`.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_date_manifest.py
import json
from pathlib import Path
from app.services.date_manifest import generate_manifest, load_manifest, save_manifest


def test_deterministic_with_seed():
    a = generate_manifest(10, "2025-12-31", min_window_days=365, seed=42)
    b = generate_manifest(10, "2025-12-31", min_window_days=365, seed=42)
    assert a == b


def test_respects_min_window_and_floor():
    dates = generate_manifest(10, "2025-12-31", min_window_days=365, start_floor="2020-01-01", seed=7)
    assert len(dates) == 10
    assert all("2020-01-01" <= d <= "2024-12-31" for d in dates)  # end - 365d
    assert dates == sorted(dates)


def test_save_and_load_roundtrip(tmp_path):
    p = tmp_path / "manifest.json"
    dates = generate_manifest(5, "2025-12-31", min_window_days=365, seed=1)
    save_manifest(p, dates, seed=1)
    assert load_manifest(p) == dates
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && ./venv/bin/python -m pytest tests/test_date_manifest.py -v`
Expected: FAIL — module not found.

- [ ] **Step 3: Write the implementation**

```python
# backend/app/services/date_manifest.py
"""Generate and persist the pinned list of backtest start dates.

The manifest makes a batch B apples-to-apples with batch A: when a manifest
is supplied, the runner reuses those exact dates instead of regenerating.
"""
from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path
from typing import List, Optional, Union


def _parse(d: str) -> date:
    return date.fromisoformat(d)


def generate_manifest(
    n: int,
    end_date: str,
    min_window_days: int = 365,
    start_floor: str = "2018-01-01",
    seed: Optional[int] = None,
) -> List[str]:
    rng = random.Random(seed)
    end = _parse(end_date)
    floor = _parse(start_floor)
    latest_start = end - timedelta(days=min_window_days)
    if latest_start < floor:
        raise ValueError("min_window_days makes the valid start range empty")
    span_days = (latest_start - floor).days
    starts = sorted(
        floor + timedelta(days=rng.randint(0, span_days)) for _ in range(n)
    )
    return [d.isoformat() for d in starts]


def save_manifest(path: Union[str, Path], dates: List[str], seed: Optional[int] = None) -> None:
    Path(path).write_text(
        json.dumps({"seed": seed, "start_dates": dates}, indent=2), encoding="utf-8"
    )


def load_manifest(path: Union[str, Path]) -> List[str]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data["start_dates"]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && ./venv/bin/python -m pytest tests/test_date_manifest.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/date_manifest.py backend/tests/test_date_manifest.py
git commit -m "feat(batch): seeded, reproducible date-manifest generator"
```

---

### Task 3: Batch runner (fan-out, isolation, ledger persistence)

**Files:**
- Create: `backend/app/services/batch_runner.py`
- Test: `backend/tests/test_batch_runner.py`

**Interfaces:**
- Consumes: `StrategyBacktestAdapter`, `ParameterizedStrategy`, `generate_manifest`/`load_manifest` (Tasks 1-2).
- Produces:
  - `run_batch(strategy: Strategy, params: Dict[str, Any], end_date: str, n: int, capital: float = 100_000.0, manifest: Optional[List[str]] = None, seed: Optional[int] = None, out_dir: Union[str, Path]) -> Dict[str, Any]`
  - Returns `{"runs": [ { "start_date", "end_date", "status": "ok"|"error", "summary": {...}, "trades": [...], "daily_equity": [...] } ], "manifest": [...], "out_dir": str }`.
  - When `manifest is None`, generates it (n, seed). When provided, uses it verbatim (never regenerates).
  - Persists `out_dir/performance-ledger.json` = `{ "runs": [ {start_date, end_date, status, summary, trades} ] }`.
  - Per-run isolation: a throwing window is recorded with `status: "error"` and `summary: None`; the batch continues.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_batch_runner.py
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && ./venv/bin/python -m pytest tests/test_batch_runner.py -v`
Expected: FAIL — module not found.

- [ ] **Step 3: Write the implementation**

```python
# backend/app/services/batch_runner.py
"""Fan out N independent backtests and persist a performance ledger.

The batch is also the "screener": each random start date is a screening date.
Re-running with the same manifest yields apples-to-apples windows.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from app.services.date_manifest import generate_manifest, save_manifest
from app.services.parameterized_strategy import ParameterizedStrategy
from app.services.strategy_backtest_adapter import StrategyBacktestAdapter
from app.services.strategy_base import Strategy

logger = logging.getLogger(__name__)


def _json_safe(val: Any) -> Any:
    import math
    if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
        return None
    if isinstance(val, dict):
        return {k: _json_safe(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_json_safe(v) for v in val]
    return val


def run_batch(
    strategy: Strategy,
    params: Dict[str, Any],
    end_date: str,
    n: int,
    capital: float = 100_000.0,
    manifest: Optional[List[str]] = None,
    seed: Optional[int] = None,
    out_dir: Union[str, Path] = "runs",
) -> Dict[str, Any]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    if manifest is None:
        manifest = generate_manifest(n, end_date, seed=seed)
        save_manifest(out / "date-manifest.json", manifest, seed=seed)
    else:
        manifest = list(manifest)

    wrapped = ParameterizedStrategy(strategy, params)
    adapter = StrategyBacktestAdapter(wrapped)

    runs: List[Dict[str, Any]] = []
    for start in manifest:
        try:
            res = adapter.run(as_of=start, end=end_date, capital=capital)
            runs.append({
                "start_date": start,
                "end_date": end_date,
                "status": "ok",
                "summary": _json_safe(res.get("summary")),
                "trades": _json_safe(res.get("trades", [])),
                "daily_equity": _json_safe(res.get("daily_equity", [])),
            })
        except Exception as e:  # per-run isolation
            logger.warning("run failed for %s: %s", start, e)
            runs.append({"start_date": start, "end_date": end_date,
                         "status": "error", "summary": None,
                         "trades": [], "daily_equity": []})

    ledger = {"runs": runs, "manifest": manifest, "params": _json_safe(params)}
    (out / "performance-ledger.json").write_text(
        json.dumps(ledger, indent=2), encoding="utf-8")

    return {"runs": runs, "manifest": manifest, "out_dir": str(out)}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && ./venv/bin/python -m pytest tests/test_batch_runner.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/batch_runner.py backend/tests/test_batch_runner.py
git commit -m "feat(batch): batch runner with per-run isolation and ledger persistence"
```

---

### Task 4: Trade ledger `entry_reason` capture

**Files:**
- Modify: `backend/app/services/strategy_backtest_adapter.py` (BUY trade record ~line 429)
- Test: `backend/tests/test_trade_entry_reason.py`

**Interfaces:**
- Consumes: existing BUY trade append block in the adapter.
- Produces: BUY trade records now include `entry_reason` (e.g. `"rank 1/5 (score 0.92)"`), derived from the candidate's rank in `top_n` at buy time. SELL records already carry `exit_reason`.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_trade_entry_reason.py
import pytest
from unittest.mock import patch, MagicMock


@patch("app.services.strategy_backtest_adapter.db_engine")
def test_buy_trade_has_entry_reason(mock_db):
    # Build a tiny 3-day sim on SPY calendar so the buy path runs once.
    import pandas as pd
    from app.services.strategy_backtest_adapter import StrategyBacktestAdapter
    from app.services.strategy_base import Strategy, Signal, ExitCheck, RotationConfig

    spy_df = pd.DataFrame({"Date": pd.to_datetime(["2023-01-03", "2023-01-04", "2023-01-05"]),
                           "Close": [100.0, 101.0, 102.0]})
    mock_db.connect.return_value.__enter__.return_value.execute.return_value.fetchall.return_value = []

    class _TwoSig(Strategy):
        def get_name(self): return "TwoSig"
        def get_signals(self, as_of_date, engine):
            return [Signal(ticker="AAPL", score=0.9, price=100.0),
                    Signal(ticker="MSFT", score=0.8, price=200.0)]
        def should_exit(self, ticker, as_of_date, engine, side="long"):
            return ExitCheck()
        @property
        def max_holdings(self): return 2
        @property
        def sizing_pcts(self): return [0.6, 0.4]

        # Precompute to avoid per-day DB signal calls in the test.
        def precompute_signals(self, all_dates, engine):
            return {}

    with patch("pandas.read_sql", return_value=spy_df):
        adapter = StrategyBacktestAdapter(_TwoSig())
        res = adapter.run(as_of="2023-01-03", end="2023-01-05", capital=100_000)
    buys = [t for t in res["trades"] if t.get("side") == "BUY"]
    assert len(buys) >= 1
    assert buys[0]["entry_reason"].startswith("rank ")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && ./venv/bin/python -m pytest tests/test_trade_entry_reason.py -v`
Expected: FAIL — `KeyError: 'entry_reason'` (record lacks the key).

- [ ] **Step 3: Write the minimal change**

In `backend/app/services/strategy_backtest_adapter.py`, find the BUY append block (around line 429) which looks like:

```python
                            trades.append({
                                "ticker": c["ticker"], "side": "BUY",
                                "entry_date": current_date, "exit_date": "",
                                ...
```

Add an `entry_reason` key derived from the candidate's rank among `top_n`. Right before the append, compute the rank:

```python
                                rank = top_tickers_order.get(c["ticker"])
                                rank_str = f"rank {rank}/{len(top_n)} (score {round(c['score'], 2)})"
```

and add `"entry_reason": rank_str,` inside the BUY dict. (Define `top_tickers_order = {t: i+1 for i, t in enumerate(top_tickers)}` where `top_tickers` is the ordered set already built earlier in the same block.) If a rank cannot be derived, fall back to `"rank n/a"`.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && ./venv/bin/python -m pytest tests/test_trade_entry_reason.py -v`
Expected: PASS. Then run the existing adapter tests to confirm no regression:
`cd backend && ./venv/bin/python -m pytest tests/ -k "adapter or backtest" -q`

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/strategy_backtest_adapter.py backend/tests/test_trade_entry_reason.py
git commit -m "feat(backtest): capture entry_reason on BUY trades for the trade ledger"
```

---

### Task 5: Upgrade the HTML report with a full trade ledger

**Files:**
- Modify: `backend/app/services/run_viewer_generator.py` (add full trade ledger section; keep existing top winners/losers + exit breakdown)
- Test: `backend/tests/test_run_viewer_trade_ledger.py`

**Interfaces:**
- Consumes: existing `_build_detail_row(exp)` per-run detail builder; experiment dicts with a `trades` list (from `performance-ledger.json` runs).
- Produces: each run's detail row renders a **complete, sortable trade table** — columns: Ticker, Side, Entry Date, Exit Date, Entry Price, Exit Price, Return %, P&L $, Exit Reason, Entry Reason. Empty/zero-trade runs render "No trades" without crashing.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_run_viewer_trade_ledger.py
from app.services.run_viewer_generator import _build_detail_row


def test_detail_row_renders_full_trade_ledger():
    exp = {
        "key": "run-1",
        "status": "ok",
        "kpis": {"total_trades": 2, "exit_reasons": {"Time Stop": 1}},
        "summary": {"total_trades": 2},
        "trades": [
            {"ticker": "AAPL", "side": "BUY", "entry_date": "2023-04-12",
             "exit_date": "", "entry_price": 165.2, "exit_price": None,
             "return_pct": None, "pnl_dollars": None, "exit_reason": "",
             "entry_reason": "rank 2/5"},
            {"ticker": "AAPL", "side": "SELL", "entry_date": "2023-04-12",
             "exit_date": "2023-08-30", "entry_price": 165.2, "exit_price": 181.4,
             "return_pct": 9.8, "pnl_dollars": 4860.0, "exit_reason": "Time Stop",
             "entry_reason": "rank 2/5"},
        ],
    }
    html = _build_detail_row(exp)
    assert "Trade Ledger" in html
    assert "AAPL" in html
    assert "Time Stop" in html


def test_detail_row_empty_trades_no_crash():
    exp = {"key": "run-2", "status": "ok", "kpis": {"total_trades": 0},
           "summary": {"total_trades": 0}, "trades": []}
    html = _build_detail_row(exp)
    assert "No trades" in html
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && ./venv/bin/python -m pytest tests/test_run_viewer_trade_ledger.py -v`
Expected: FAIL — current output lacks "Trade Ledger" / a full table.

- [ ] **Step 3: Implement**

In `backend/app/services/run_viewer_generator.py`, inside `_build_detail_row`, after the existing exit-reason + top winners/losers blocks, append a full ledger section. Use the existing `_escape_html` helper. Guard each cell with `_json_safe`/`_escape_html` and render `None` as `—`.

```python
    # Full trade ledger
    trades = exp.get("trades", []) or []
    ledger_rows = ""
    for t in trades:
        ledger_rows += (
            "<tr>"
            f"<td>{_escape_html(t.get('ticker', ''))}</td>"
            f"<td>{_escape_html(t.get('side', ''))}</td>"
            f"<td>{_escape_html(t.get('entry_date', '') or '—')}</td>"
            f"<td>{_escape_html(t.get('exit_date', '') or '—')}</td>"
            f"<td>{t.get('entry_price') if t.get('entry_price') is not None else '—'}</td>"
            f"<td>{t.get('exit_price') if t.get('exit_price') is not None else '—'}</td>"
            f"<td>{t.get('return_pct') if t.get('return_pct') is not None else '—'}</td>"
            f"<td>{t.get('pnl_dollars') if t.get('pnl_dollars') is not None else '—'}</td>"
            f"<td>{_escape_html(t.get('exit_reason', '') or '—')}</td>"
            f"<td>{_escape_html(t.get('entry_reason', '') or '—')}</td>"
            "</tr>"
        )
    if ledger_rows:
        ledger_html = (
            '<div class="ledger"><h4>Trade Ledger</h4>'
            '<table class="ledger-table"><thead><tr>'
            "<th>Ticker</th><th>Side</th><th>Entry</th><th>Exit</th>"
            "<th>Entry $</th><th>Exit $</th><th>Return %</th><th>P&L $</th>"
            "<th>Exit Reason</th><th>Entry Reason</th>"
            "</tr></thead><tbody>" + ledger_rows + "</tbody></table></div>"
        )
    else:
        ledger_html = '<div class="ledger"><h4>Trade Ledger</h4><p>No trades</p></div>'
    detail_html += ledger_html
```

Ensure `_build_detail_row` returns a string that includes `detail_html` with this appended. Add a small `.ledger-table { width:100%; border-collapse:collapse; font-size:12px; }` CSS rule to the inline stylesheet so the table is readable.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && ./venv/bin/python -m pytest tests/test_run_viewer_trade_ledger.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/run_viewer_generator.py backend/tests/test_run_viewer_trade_ledger.py
git commit -m "feat(report): render full per-run trade ledger in run viewer"
```

---

### Task 6: Paired A/B diff generator

**Files:**
- Create: `backend/app/services/paired_ab_diff.py`
- Test: `backend/tests/test_paired_ab_diff.py`

**Interfaces:**
- Consumes: two batch ledgers (each a list of `{"start_date", "summary": {...}}`; summary fields `total_return`, `sharpe`, `max_drawdown`, `win_rate`, `profit_factor`).
- Produces:
  - `pair_by_start_date(runs_a: List[Dict], runs_b: List[Dict]) -> List[Tuple[Dict, Dict]]` — pairs runs with identical `start_date`.
  - `compute_deltas(pairs) -> List[Dict]` — per window `{start_date, before, after, delta}` for `total_return` (and pass-through of other metrics).
  - `verdict(deltas, metric="total_return") -> str` — `"IMPROVED"` if mean delta > 0 else `"NO_IMPROVEMENT"`.
  - `render_html(deltas, runs_a, runs_b) -> str` — self-contained HTML: per-window Δ table + aggregate summary + helped/hurt tally.
  - `render_json(deltas, verdict_str) -> dict` — machine-readable for the agent.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_paired_ab_diff.py
from app.services.paired_ab_diff import pair_by_start_date, compute_deltas, verdict, render_json

A = [
    {"start_date": "2020-01-15", "summary": {"total_return": 10.0, "sharpe": 1.2}},
    {"start_date": "2021-06-01", "summary": {"total_return": 5.0, "sharpe": 0.9}},
]
B = [
    {"start_date": "2020-01-15", "summary": {"total_return": 14.0, "sharpe": 1.5}},
    {"start_date": "2021-06-01", "summary": {"total_return": 3.0, "sharpe": 0.7}},
]


def test_pair_by_start_date_1to1():
    pairs = pair_by_start_date(A, B)
    assert len(pairs) == 2
    assert all(p[0]["start_date"] == p[1]["start_date"] for p in pairs)


def test_compute_deltas_and_verdict():
    deltas = compute_deltas(pair_by_start_date(A, B))
    assert deltas[0]["delta"] == 4.0
    assert verdict(deltas) == "IMPROVED"  # mean delta = (4.0 + -2.0)/2 = 1.0 > 0


def test_verdict_no_improvement():
    flat = [{"start_date": "2020-01-15", "delta": -1.0},
            {"start_date": "2021-06-01", "delta": 0.5}]
    assert verdict(flat) == "NO_IMPROVEMENT"  # mean delta = -0.25


def test_render_json_shape():
    deltas = compute_deltas(pair_by_start_date(A, B))
    j = render_json(deltas, verdict(deltas))
    assert j["verdict"] in ("IMPROVED", "NO_IMPROVEMENT")
    assert "mean_delta" in j
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && ./venv/bin/python -m pytest tests/test_paired_ab_diff.py -v`
Expected: FAIL — module not found.

- [ ] **Step 3: Write the implementation**

```python
# backend/app/services/paired_ab_diff.py
"""Compare two batches (identical start dates) to judge a params change."""
from __future__ import annotations

import json
from typing import Dict, List, Tuple

_METRICS = ("total_return", "sharpe", "max_drawdown", "win_rate", "profit_factor")


def pair_by_start_date(runs_a: List[Dict], runs_b: List[Dict]) -> List[Tuple[Dict, Dict]]:
    by_date_b = {r["start_date"]: r for r in runs_b}
    pairs = []
    for ra in runs_a:
        rb = by_date_b.get(ra["start_date"])
        if rb is not None:
            pairs.append((ra, rb))
    return pairs


def _num(summary: Dict, key: str) -> float:
    v = summary.get(key)
    return float(v) if isinstance(v, (int, float)) else 0.0


def compute_deltas(pairs: List[Tuple[Dict, Dict]]) -> List[Dict]:
    out = []
    for ra, rb in pairs:
        row = {"start_date": ra["start_date"]}
        for m in _METRICS:
            before = _num(ra["summary"], m)
            after = _num(rb["summary"], m)
            row[m] = {"before": before, "after": after, "delta": round(after - before, 4)}
        out.append(row)
    return out


def verdict(deltas: List[Dict], metric: str = "total_return") -> str:
    vals = [d[metric]["delta"] for d in deltas]
    mean = sum(vals) / len(vals) if vals else 0.0
    return "IMPROVED" if mean > 0 else "NO_IMPROVEMENT"


def _escape(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def render_html(deltas: List[Dict], runs_a: List[Dict], runs_b: List[Dict]) -> str:
    v = verdict(deltas)
    helped = sum(1 for d in deltas if d["total_return"]["delta"] > 0)
    hurt = sum(1 for d in deltas if d["total_return"]["delta"] < 0)
    mean_delta = sum(d["total_return"]["delta"] for d in deltas) / len(deltas) if deltas else 0.0
    rows = ""
    for d in deltas:
        r = d["total_return"]
        color = "#10B981" if r["delta"] > 0 else "#EF4444"
        rows += (
            f"<tr><td>{_escape(d['start_date'])}</td>"
            f"<td>{r['before']:.2f}%</td><td>{r['after']:.2f}%</td>"
            f"<td style='color:{color}'>{r['delta']:+.2f}%</td></tr>"
        )
    badge = "✅ IMPROVED" if v == "IMPROVED" else "❌ NO IMPROVEMENT"
    return f"""<!doctype html><html><head><meta charset="utf-8">
<title>Paired A/B Diff</title><style>
body{{font-family:-apple-system,sans-serif;background:#0a0a0a;color:#fff;padding:24px;}}
table{{border-collapse:collapse;width:100%;font-size:13px;}}
td,th{{border:1px solid #2a2a2a;padding:6px 10px;text-align:left;}}
h1{{font-size:22px;}}</style></head><body>
<h1>Paired A/B Diff <span>{badge}</span></h1>
<p>Windows: {len(deltas)} · Helped: {helped} · Hurt: {hurt} · Mean return Δ: {mean_delta:+.2f}%</p>
<table><thead><tr><th>Start</th><th>Before</th><th>After</th><th>Δ</th></tr></thead>
<tbody>{rows}</tbody></table></body></html>"""


def render_json(deltas: List[Dict], verdict_str: str) -> Dict:
    return {
        "verdict": verdict_str,
        "windows": len(deltas),
        "mean_delta": round(sum(d["total_return"]["delta"] for d in deltas) / len(deltas), 4) if deltas else 0.0,
        "deltas": deltas,
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && ./venv/bin/python -m pytest tests/test_paired_ab_diff.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/paired_ab_diff.py backend/tests/test_paired_ab_diff.py
git commit -m "feat(batch): paired A/B diff generator with honest verdict"
```

---

### Task 7: Batch + A/B API endpoints

**Files:**
- Create: `backend/app/routers/batch.py`
- Modify: `backend/app/main.py` (include router)
- Test: `backend/tests/test_batch_api.py`

**Interfaces:**
- Consumes: `run_batch`, `pair_by_start_date`, `compute_deltas`, `verdict`, `render_html`, `render_json`, `ParameterizedStrategy`-loading helper.
- Produces (FastAPI):
  - `POST /api/batch/run` — body `{strategy_module, class_name, params, n, end_date, capital, seed, out_dir}` → `{out_dir, runs, manifest}`.
  - `POST /api/batch/ab` — body `{strategy_module, class_name, params_a, params_b, manifest, end_date, capital}` → `{ab_diff_html, ab_diff_json, report_a, report_b}`.
  - Helper `load_strategy(strategy_module, class_name) -> Strategy` — dynamic import guarded (only import from `app.services.strategies.*`, refuse `../`).

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_batch_api.py
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_load_strategy_refuses_path_traversal():
    from app.routers.batch import load_strategy
    import pytest
    with pytest.raises(ValueError):
        load_strategy("app.services.strategies", "../../etc/passwd")


def test_batch_run_endpoint_shapes_response():
    resp = client.post("/api/batch/run", json={
        "strategy_module": "app.services.strategies.daily_golden_cross",
        "class_name": "DailyGoldenCross",
        "params": {"take_profit": 0.40},
        "n": 1, "end_date": "2024-12-31", "capital": 100000, "seed": 1,
        "out_dir": "/tmp/tc_batch_test",
    })
    assert resp.status_code == 200
    body = resp.json()
    assert "manifest" in body and len(body["manifest"]) == 1
    assert "runs" in body
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && ./venv/bin/python -m pytest tests/test_batch_api.py -v`
Expected: FAIL — `ModuleNotFoundError: app.routers.batch` / 404 on route.

- [ ] **Step 3: Write the implementation**

```python
# backend/app/routers/batch.py
from __future__ import annotations

import importlib
import tempfile
from typing import Any, Dict, List, Optional
from fastapi import APIRouter
from pydantic import BaseModel

from app.services.batch_runner import run_batch
from app.services.paired_ab_diff import (
    pair_by_start_date, compute_deltas, verdict, render_html, render_json,
)

router = APIRouter(prefix="/batch", tags=["Batch Backtest"])

_ALLOWED_PREFIX = "app.services.strategies."


class RunRequest(BaseModel):
    strategy_module: str
    class_name: str
    params: Dict[str, Any] = {}
    n: int = 100
    end_date: str
    capital: float = 100_000.0
    seed: Optional[int] = None
    out_dir: Optional[str] = None


class AbRequest(BaseModel):
    strategy_module: str
    class_name: str
    params_a: Dict[str, Any]
    params_b: Dict[str, Any]
    manifest: List[str]
    end_date: str
    capital: float = 100_000.0


def load_strategy(strategy_module: str, class_name: str):
    if not strategy_module.startswith(_ALLOWED_PREFIX) or ".." in strategy_module:
        raise ValueError("strategy_module must live under app.services.strategies")
    mod = importlib.import_module(strategy_module)
    cls = getattr(mod, class_name)
    return cls()


@router.post("/run")
async def batch_run(req: RunRequest):
    strategy = load_strategy(req.strategy_module, req.class_name)
    out_dir = req.out_dir or tempfile.mkdtemp(prefix="tc_batch_")
    result = run_batch(strategy, req.params, req.end_date, req.n,
                       capital=req.capital, seed=req.seed, out_dir=out_dir)
    return {"out_dir": result["out_dir"], "runs": result["runs"], "manifest": result["manifest"]}


@router.post("/ab")
async def batch_ab(req: AbRequest):
    strategy = load_strategy(req.strategy_module, req.class_name)
    a = run_batch(strategy, req.params_a, req.end_date, len(req.manifest),
                  capital=req.capital, manifest=req.manifest, out_dir="/tmp/tc_ab_a")
    b = run_batch(strategy, req.params_b, req.end_date, len(req.manifest),
                  capital=req.capital, manifest=req.manifest, out_dir="/tmp/tc_ab_b")
    pairs = pair_by_start_date(a["runs"], b["runs"])
    deltas = compute_deltas(pairs)
    v = verdict(deltas)
    return {
        "ab_diff_html": render_html(deltas, a["runs"], b["runs"]),
        "ab_diff_json": render_json(deltas, v),
        "report_a": a["out_dir"], "report_b": b["out_dir"],
    }
```

In `backend/app/main.py`, add the import and mount:

```python
from app.routers import ... , batch
app.include_router(batch.router, prefix="/api", tags=["Batch Backtest"])
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && ./venv/bin/python -m pytest tests/test_batch_api.py -v`
Expected: PASS. If `daily_golden_cross.DailyGoldenCross` class name differs, adjust the test to the real class name (`DailyGoldenCross` vs `GoldenCrossRotationV2` — check `backend/app/services/strategies/daily_golden_cross.py`).

- [ ] **Step 5: Commit**

```bash
git add backend/app/routers/batch.py backend/app/main.py backend/tests/test_batch_api.py
git commit -m "feat(api): batch run + A/B endpoints"
```

---

### Task 8: Deploy-to-paper endpoint

**Files:**
- Create: `backend/app/routers/deploy.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_deploy_api.py`

**Interfaces:**
- Consumes: `deployments_registry` (`set_active_deployment` or equivalent — verify actual function name first), `alpaca_runner`.
- Produces: `POST /api/deploy/paper` — body `{strategy_module, class_name}` → registers the strategy as the active paper deployment and returns `{ok: true, strategy: <name>}`. Refuses live (non-paper) deploys in this experiment.

- [ ] **Step 1: Verify the existing registry API**

Run: `grep -n "def \|class " backend/app/services/deployments_registry.py`
Confirm the exact function used to set the active deployment (e.g. `set_active_deployment(db, strategy_path)`). Read `backend/app/services/alpaca_runner.py` for how it loads the active strategy (`_load_active_strategy_class`). Record the real signatures here and use them in Steps 2-3.

- [ ] **Step 2: Write the failing test**

```python
# backend/tests/test_deploy_api.py
from fastapi.testclient import TestClient
from app.main import app
client = TestClient(app)


def test_deploy_paper_endpoint_shape():
    resp = client.post("/api/deploy/paper", json={
        "strategy_module": "app.services.strategies.daily_golden_cross",
        "class_name": "DailyGoldenCross",
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["strategy"]
```

- [ ] **Step 3: Run test to verify it fails**

Run: `cd backend && ./venv/bin/python -m pytest tests/test_deploy_api.py -v`
Expected: FAIL — route not found.

- [ ] **Step 4: Implement**

```python
# backend/app/routers/deploy.py
from __future__ import annotations
from typing import Any, Dict
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.services.deployments_registry import set_active_deployment  # use the real name from Step 1

router = APIRouter(prefix="/deploy", tags=["Deploy"])


def get_session():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


class DeployRequest(BaseModel):
    strategy_module: str
    class_name: str


@router.post("/paper")
async def deploy_paper(req: DeployRequest, db: Session = Depends(get_session)):
    # Build the strategy file path the registry expects (match alpaca_runner's resolution).
    path = f"{req.strategy_module}.{req.class_name}"
    set_active_deployment(db, strategy_path=path)
    return {"ok": True, "strategy": req.class_name, "mode": "paper"}
```

Mount in `main.py` alongside the other routers. (Adjust `set_active_deployment` call to the registry's real signature discovered in Step 1.)

- [ ] **Step 5: Run test to verify it passes**

Run: `cd backend && ./venv/bin/python -m pytest tests/test_deploy_api.py -v`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/app/routers/deploy.py backend/app/main.py backend/tests/test_deploy_api.py
git commit -m "feat(api): deploy-verified-strategy-to-paper endpoint"
```

---

### Task 9: Frontend — Strategy Lab single page

**Files:**
- Create: `frontend/src/pages/StrategyLab/index.tsx` (real page; replaces `Redirect.tsx`)
- Create: `frontend/src/lib/batch.ts` (typed API client)
- Modify: `frontend/src/App.tsx` (route `strategy-lab` → real page; remove old redirect import)
- Modify: `frontend/src/components/layout/Layout.tsx` (page title; nav)
- Test: `frontend/src/pages/StrategyLab/__tests__/index.test.tsx` (basic render)

**Interfaces:**
- Consumes: `GET /api/harness/verdicts` (existing gallery data), `POST /api/batch/run`, `POST /api/batch/ab`, `POST /api/deploy/paper`.
- Produces: a page with: harness Gallery (reuse `QuantGen/Gallery` or its `VerdictCard` list), a **Run Batch** panel (n, seed, min window, params editor, "Run"), a **Run A/B** button that opens the diff HTML, a **Deploy to Paper** button per verified strategy.

- [ ] **Step 1: Write a minimal render test**

```tsx
// frontend/src/pages/StrategyLab/__tests__/index.test.tsx
import { render, screen } from "@testing-library/react";
import StrategyLab from "../index";
import { MemoryRouter } from "react-router-dom";

test("renders Strategy Lab header and Run Batch controls", () => {
  render(
    <MemoryRouter>
      <StrategyLab />
    </MemoryRouter>
  );
  expect(screen.getByText(/Run Batch/i)).toBeInTheDocument();
  expect(screen.getByText(/Deploy to Paper/i)).toBeInTheDocument();
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npm test -- StrategyLab`
Expected: FAIL — page doesn't exist yet.

- [ ] **Step 3: Implement `frontend/src/lib/batch.ts`**

```ts
// frontend/src/lib/batch.ts
export interface BatchRunParams {
  strategy_module: string;
  class_name: string;
  params: Record<string, unknown>;
  n: number;
  end_date: string;
  capital?: number;
  seed?: number | null;
}

export interface AbParams {
  strategy_module: string;
  class_name: string;
  params_a: Record<string, unknown>;
  params_b: Record<string, unknown>;
  manifest: string[];
  end_date: string;
  capital?: number;
}

export async function runBatch(body: BatchRunParams) {
  const res = await fetch("/api/batch/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return res.json();
}

export async function runAb(body: AbParams) {
  const res = await fetch("/api/batch/ab", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return res.json();
}

export async function deployPaper(strategy_module: string, class_name: string) {
  const res = await fetch("/api/deploy/paper", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ strategy_module, class_name }),
  });
  return res.json();
}
```

- [ ] **Step 4: Implement the page**

`frontend/src/pages/StrategyLab/index.tsx`: a controlled component with:
- Reuse the harness Gallery (import `VerdictCard` + `useHarnessVerdicts` from `../QuantGen`/`components/harness`, or embed the gallery) to list verified strategies.
- A **Run Batch** panel: inputs for N, seed, params.json (textarea), and a Run button → `runBatch(...)` → shows returned `manifest` count and a link to the ledger.
- An **A/B** panel: two params.json textareas → `runAb(...)` → opens the returned `ab_diff_html` in a new tab (`const blob = new Blob([html], {type:'text/html'}); window.open(URL.createObjectURL(blob))`).
- Per strategy row: a **Deploy to Paper** button → `deployPaper(...)` → shows confirmation.
- Keep it consistent with the existing Tailwind/shadcn patterns (use existing `Button` component).

- [ ] **Step 5: Wire the route in `App.tsx`**

Change `import StrategyLabRedirect from './pages/StrategyLab/Redirect'` → `import StrategyLab from './pages/StrategyLab'`, and the route element from `<StrategyLabRedirect />` to `<StrategyLab />`. Update `Layout.tsx` title for `/strategy-lab`.

- [ ] **Step 6: Run tests**

Run: `cd frontend && npm test -- StrategyLab`
Expected: PASS. Then `npm run build` to ensure the route + imports compile.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/pages/StrategyLab frontend/src/lib/batch.ts frontend/src/App.tsx frontend/src/components/layout/Layout.tsx
git commit -m "feat(strategy-lab): single workflow page with batch, A/B, and deploy"
```

---

### Task 10: Frontend cuts — 4-surface navigation

**Files:**
- Modify: `frontend/src/pages/CommandCenter.tsx` (collapse nav grid; add Coach + Markov panels; fold Hypotheses; remove Earnings/StrategyLab-as-separate-card)
- Modify: `frontend/src/App.tsx` (remove/comment Markov, Earnings, Hypotheses, Welcome routes; keep coach route or fold)
- Delete: `frontend/src/pages/Welcome.tsx`
- Modify: `frontend/src/components/layout/Layout.tsx` (pageTitles, AI Terminal nav)

**Interfaces:**
- Consumes: existing panels/components (`Coach` index, `Markov` index, `HypothesisBacklogCard`).
- Produces: navigation with 4 destinations: Command Center `/`, Strategy Lab `/strategy-lab`, AI Terminal (floating), Coach (panel or `/coach`). `/markov`, `/earnings`, `/hypotheses`, `/welcome` no longer top-level (routes may remain reachable by URL for a transition period but are removed from nav).

- [ ] **Step 1: Grep-gate the cuts**

Run:
```bash
grep -rn "pages/Welcome" frontend/src --include="*.tsx" --include="*.ts"
grep -rn "Welcome\b" frontend/src --include="*.tsx"
grep -rn "/markov\|/earnings\|/hypotheses" frontend/src --include="*.tsx" --include="*.ts" | grep -v "pageTitles"
```
Record which references must be updated (e.g. CommandCenter `NAV_TOOLS`, TerminalHost `NAV_ITEMS`, Layout `pageTitles`) vs removed. No live importer of `Welcome.tsx` outside `App.tsx` is expected.

- [ ] **Step 2: Collapse `CommandCenter.tsx` nav**

Replace the 8-item `NAV_TOOLS` grid with 3 primary destinations (Strategy Lab, Coach, AI Terminal) and demote Markov/Earnings/Hypotheses to a compact "Other" list (or remove). Keep the regime, live P&L, hypothesis-backlog cards; add a Coach summary panel (reuse `Coach/index` KPIs or a trimmed card).

- [ ] **Step 3: Trim routes in `App.tsx`**

- Remove the `Welcome` import + route.
- Keep `/coach` reachable; keep `/markov`, `/earnings`, `/hypotheses` routes only if panels embed them; otherwise remove the routes and delete their page folders after grep confirms nothing else imports them.
- Ensure `/strategy-lab` now points at the real page (Task 9).

- [ ] **Step 4: Delete dead files after grep**

```bash
rm frontend/src/pages/Welcome.tsx
rm -r frontend/src/pages/Markov          # if nothing imports it
rm frontend/src/pages/EarningsCalendar.tsx  # if nothing imports it
rm -r frontend/src/pages/Hypotheses.tsx
rm frontend/src/pages/StrategyLab/Redirect.tsx
rm frontend/src/pages/StrategyLab/StepBacktest.tsx
rm frontend/src/pages/StrategyLab/StepLibrary.tsx
rm frontend/src/pages/StrategyLab/StepDeploy.tsx
```
Re-run the grep-gate after each deletion to confirm no broken imports.

- [ ] **Step 5: Update nav surfaces**

In `TerminalHost.tsx` `NAV_ITEMS` and `Layout.tsx` `pageTitles`, reduce to the 4 surfaces. Keep the floating terminal available on every page.

- [ ] **Step 6: Verify build**

Run: `cd frontend && npm run build`
Expected: builds cleanly (no dangling imports from deleted pages).

- [ ] **Step 7: Commit**

```bash
git add -A frontend/src
git commit -m "refactor(ui): collapse to 4-surface navigation, delete dead pages"
```

---

### Task 11: Backend legacy cuts (grep-gated)

**Files:**
- Delete (after grep): `backend/app/services/strategy_runner.py`, `continuous_wfo.py`, `wfo_historical.py`, `wfo_metrics.py`, `optimization_runner.py`, `true_wfo_implementation.py`, `indicator_extractor.py`, `indicator_detector.py`, `signal_extractor.py`
- Delete (after grep): `backend/app/routers/strategy_lab.py` **if and only if** its endpoints are unreferenced by the live frontend; otherwise leave it.
- Modify: `backend/app/routers/quantgen.py` — remove legacy `/run`, `/optimize`, `/strategy-catalog`, `/strategies` list/save/delete handlers and `STRATEGY_CATALOG_DIR`.

**Interfaces:**
- Consumes: nothing (this task removes things).
- Produces: a leaner backend; `/api/harness/*` and `/api/batch/*` are the strategy-development surface.

- [ ] **Step 1: Grep-gate every removal candidate**

For each candidate module, run and record:
```bash
grep -rn "from app.services.strategy_runner\|import strategy_runner\|app.services.continuous_wfo\|app.services.wfo_historical\|app.services.wfo_metrics\|app.services.optimization_runner\|app.services.true_wfo_implementation\|app.services.indicator_extractor\|app.services.indicator_detector\|app.services.signal_extractor" backend/app --include="*.py"
grep -rn "strategy_lab" backend/app/routers/*.py backend/app/main.py frontend/src --include="*.py" --include="*.ts" --include="*.tsx"
grep -rn "strategy-catalog\|/api/optimize\|quantgen/run" frontend/src --include="*.tsx" --include="*.ts"
```
Only delete a module whose only importers are other modules being deleted in this same task. Record the grep results in the task notes.

- [ ] **Step 2: Delete confirmed-orphan backend services**

```bash
cd backend/app/services
rm -f strategy_runner.py continuous_wfo.py wfo_historical.py wfo_metrics.py \
      optimization_runner.py true_wfo_implementation.py \
      indicator_extractor.py indicator_detector.py signal_extractor.py
```

- [ ] **Step 3: Remove legacy quantgen handlers**

Edit `backend/app/routers/quantgen.py`:
- Delete `STRATEGY_CATALOG_DIR` constant.
- Delete the `list_strategies`, `save_strategy`, `get_strategy`, `delete_strategy`, `list_strategy_catalog` handlers and the legacy `/run` + `/optimize` handlers.
- Keep the harness-facing + `/latest-date` + indicator-catalog handlers.

- [ ] **Step 4: Handle `strategy_lab.py` per grep result**

If Step 1 shows no live importer, delete `backend/app/routers/strategy_lab.py` and remove its mount from `main.py`. If it still holds the deploy path, migrate that one endpoint to `deploy.py` (Task 8) first, then delete.

- [ ] **Step 5: Import-sweep to confirm clean**

Run: `cd backend && ./venv/bin/python -c "from app.main import app; print('ok', len(app.routes))"`
Expected: prints `ok` with no ImportError. Run full test suite: `cd backend && ./venv/bin/python -m pytest tests/ -q`
Expected: all remaining tests pass.

- [ ] **Step 6: Commit**

```bash
git add -A backend/app
git commit -m "chore(backend): remove legacy Builder/WFO machinery (grep-verified orphaned)"
```

---

### Task 12: End-to-end verification + documentation

**Files:**
- Create: `backend/scripts/run_ab_experiment.py` (sample script driving `run_batch` + A/B for one strategy)
- Create: `docs/superpowers/plans/2026-08-10-single-workflow-strategy-lab.md` (this plan) — already exists
- Modify: `CLAUDE.md` (document the new batch/A-B workflow + how the terminal uses the strategy-crafter skill)

**Interfaces:**
- Consumes: all prior tasks.
- Produces: a reproducible end-to-end script + docs.

- [ ] **Step 1: Write the end-to-end sample script**

```python
# backend/scripts/run_ab_experiment.py
"""Smoke test: batch A (default) vs batch B (params tweak) on identical dates."""
import json, sys, tempfile
sys.path.insert(0, "..")  # so `app` imports resolve when run from backend/
from app.services.batch_runner import run_batch
from app.services.strategies.daily_golden_cross import DailyGoldenCross
from app.services.paired_ab_diff import pair_by_start_date, compute_deltas, verdict

END = "2024-12-31"
out = tempfile.mkdtemp(prefix="tc_ab_")
manifest = ["2020-01-15", "2021-06-01", "2022-03-03"]

a = run_batch(DailyGoldenCross(), {}, END, n=3, manifest=manifest, out_dir=out + "/a")
b = run_batch(DailyGoldenCross(), {"take_profit": 0.40, "trailing_stop": 0.25}, END,
              n=3, manifest=manifest, out_dir=out + "/b")
deltas = compute_deltas(pair_by_start_date(a["runs"], b["runs"]))
print("VERDICT:", verdict(deltas))
print("mean delta:", sum(d["total_return"]["delta"] for d in deltas) / len(deltas))
```

- [ ] **Step 2: Run it**

Run: `cd backend && ./venv/bin/python scripts/run_ab_experiment.py`
Expected: prints `VERDICT: ...` and a numeric mean delta. (Class name `DailyGoldenCross` — correct to the real class in `daily_golden_cross.py` if needed.)

- [ ] **Step 3: Document in CLAUDE.md**

Add a section "Closed-Loop Batch Experimentation" describing: run a batch, read the ledger/report, edit `params.json`, re-run the same manifest, judge via the A/B diff, deploy via the button. Note the manifest determinism guarantee and that the batch doubles as the screener.

- [ ] **Step 4: Commit**

```bash
git add backend/scripts/run_ab_experiment.py CLAUDE.md
git commit -m "docs: closed-loop batch experiment workflow + smoke script"
```

---

## Self-Review

**Spec coverage:**
- Worktree (§2) → created before planning.
- 4 surfaces (§3) → Tasks 9, 10.
- Hard cuts (§4) → Tasks 10 (frontend), 11 (backend).
- Batch runner + manifest + params (§5.1-5.3) → Tasks 1, 2, 3.
- Report trade ledger (§5.4) → Tasks 4, 5.
- Paired A/B + rejection rule (§5.5) → Task 6.
- Deploy button (§5.6) → Tasks 8, 9.
- Error handling/tests (§7) → per-task TDD + Task 12 smoke.

**Placeholders:** none — every task has concrete code/tests. One named step ("Step 1" in Task 8) requires reading the real registry signature before writing code; that's an explicit verification step, not a placeholder.

**Type consistency:** `ParameterizedStrategy(strategy, params)` produced in Task 1 and consumed in Task 3 (same signature). `run_batch(strategy, params, end_date, n, ...)` produced in Task 3, consumed in Tasks 7 and 12 (same). `pair_by_start_date/compute_deltas/verdict/render_html/render_json` produced in Task 6, consumed in Tasks 7 and 12. Trade dict gains `entry_reason` in Task 4, read in Task 5. `/api/batch/run`, `/api/batch/ab`, `/api/deploy/paper` produced in Tasks 7-8, consumed by the frontend in Task 9. Consistent.

**Risk notes for the executor:**
- Task 4's adapter edit is the most invasive — re-run the full adapter/backtest test suite afterward.
- Task 7/12 reference a real strategy class name (`DailyGoldenCross`) — confirm it against `backend/app/services/strategies/daily_golden_cross.py`; adjust test/script if the class differs.
- Task 11 is deletion-heavy; the grep-gate is mandatory and must be recorded.
