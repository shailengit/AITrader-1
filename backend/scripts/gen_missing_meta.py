"""Run a backtest for strategies that lack a .meta.json and write their sidecar.

Usage (from backend/):
    ./venv/bin/python scripts/gen_missing_meta.py

Generates .meta.json for GoldenCrossRotationOriginal and SimpleEMACross so they
show perf metrics in the Strategy Lab Library. phase3e2e4V20220607 is excluded.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.strategy_backtest_adapter import StrategyBacktestAdapter

# Shorter range keeps the run practical; the goal is to surface real metrics
# rather than "no data", not to maximize statistical significance.
AS_OF = "2024-01-01"
END = "2026-06-01"
CAPITAL = 100_000.0

STRATEGIES_DIR = Path(__file__).resolve().parent.parent / "app" / "services" / "strategies"

# (module, class) pairs to generate meta for
TARGETS = [
    ("golden_cross_rotation_original", "GoldenCrossRotationOriginal"),
    ("simple_ema_cross", "SimpleEMACross"),
]


def main() -> int:
    from app.services.strategy_base import Strategy

    for module_name, class_name in TARGETS:
        mod = __import__(f"app.services.strategies.{module_name}", fromlist=[class_name])
        cls = getattr(mod, class_name)
        if not (isinstance(cls, type) and issubclass(cls, Strategy)):
            print(f"SKIP {class_name}: not a Strategy subclass")
            continue

        print(f"Running backtest {class_name} {AS_OF} -> {END} ...", flush=True)
        strategy = cls()
        adapter = StrategyBacktestAdapter(strategy)
        result = adapter.run(as_of=AS_OF, end=END, capital=CAPITAL)
        summary = result["summary"]
        trades = result["trades"]

        meta = {
            "cagr_pct": summary.get("cagr_pct", 0.0),
            "sharpe_ratio": summary.get("sharpe_ratio", 0.0),
            "total_return_pct": summary.get("total_return_pct", 0.0),
            "win_rate": summary.get("win_rate", 0.0),
            "max_drawdown_pct": summary.get("max_drawdown_pct", 0.0),
            "total_trades": len(trades),
            "last_backtest": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        }
        meta_path = STRATEGIES_DIR / f"{module_name}.meta.json"
        meta_path.write_text(json.dumps(meta, indent=2) + "\n")
        print(f"Wrote {meta_path}")
        print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
