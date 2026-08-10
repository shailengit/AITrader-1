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
