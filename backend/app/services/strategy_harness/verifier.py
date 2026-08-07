"""Verdict dataclass + verifier orchestration.

The Verdict dataclass is shared between the harness (verifier.py),
the store (store.py), and the REST router (routers/harness.py).
The verify_file() function lives here too — implemented in Task 1.6.
"""

from __future__ import annotations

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
    """placeholder — real impl in Task 1.6"""
    raise NotImplementedError