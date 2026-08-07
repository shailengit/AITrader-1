"""Verdict dataclass + 5-step verifier.

Steps (per docs/superpowers/specs/2026-08-07-strategy-unification-design.md):
  1. syntax: ast.parse(path)
  2. import: importlib spec_from_file_location + exec_module
  3. smoke: run_smoke(path) — failure leaves status='verified' but metrics=None
  4. invariants: holding_score_dynamic
  5. invariants: risk_bounds_violations
"""

from __future__ import annotations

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