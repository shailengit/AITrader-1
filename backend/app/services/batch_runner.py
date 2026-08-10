"""Fan out N independent backtests and persist a performance ledger.

The batch is also the "screener": each random start date is a screening date.
Re-running with the same manifest yields apples-to-apples windows.
"""
from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from app.services.date_manifest import generate_manifest, save_manifest
from app.services.parameterized_strategy import ParameterizedStrategy
from app.services.strategy_backtest_adapter import StrategyBacktestAdapter
from app.services.strategy_base import Strategy

logger = logging.getLogger(__name__)


def _json_safe(val: Any) -> Any:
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
