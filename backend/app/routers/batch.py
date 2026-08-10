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
                  capital=req.capital, manifest=req.manifest, out_dir=tempfile.mkdtemp(prefix="tc_ab_a_"))
    b = run_batch(strategy, req.params_b, req.end_date, len(req.manifest),
                  capital=req.capital, manifest=req.manifest, out_dir=tempfile.mkdtemp(prefix="tc_ab_b_"))
    pairs = pair_by_start_date(a["runs"], b["runs"])
    deltas = compute_deltas(pairs)
    v = verdict(deltas)
    return {
        "ab_diff_html": render_html(deltas, a["runs"], b["runs"]),
        "ab_diff_json": render_json(deltas, v),
        "report_a": a["out_dir"], "report_b": b["out_dir"],
    }
