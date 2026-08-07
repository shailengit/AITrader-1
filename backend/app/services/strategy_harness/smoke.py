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
    """Run a single-ticker, 1-year smoke backtest. Returns None on failure.

    Note: per the plan, this is a smoke. The StrategyBacktestAdapter runs
    against the full SP1500 universe, not a single ticker — the strategy
    itself picks tickers from get_signals(). We let the adapter pick whatever
    it picks and just surface the summary metrics.
    """
    try:
        strategy = _import_strategy(path)
        if strategy is None:
            return None

        end = _end_date()
        start = _start_date(end)

        from app.services.strategy_backtest_adapter import StrategyBacktestAdapter

        adapter = StrategyBacktestAdapter(strategy=strategy)
        result = adapter.run(as_of=start, end=end, capital=10_000.0)
        summary = result.get("summary") if result else None
        if not summary:
            return None
        return SmokeMetrics(
            return_pct=float(summary.get("total_return_pct", 0.0)),
            sharpe=float(summary.get("sharpe_ratio", 0.0)),
            max_dd_pct=float(summary.get("max_drawdown_pct", 0.0)),
            smoke_run_at=datetime.now(timezone.utc),
        )
    except Exception:
        _logger.warning("smoke crash for %s:\n%s", path, traceback.format_exc())
        return None