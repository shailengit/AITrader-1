from __future__ import annotations

import os
import tempfile
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from app.services.batch_runner import run_batch
from app.services.paired_ab_diff import (
    pair_by_start_date, compute_deltas, verdict, render_html, render_json,
)
from app.services.run_viewer_generator import REPORTS_DIR
from app.services.strategy_loader import load_strategy_from_path

router = APIRouter(prefix="/batch", tags=["Batch Backtest"])


class RunRequest(BaseModel):
    strategy_path: str
    params: Dict[str, Any] = {}
    n: int = 100
    end_date: str
    capital: float = 100_000.0
    seed: Optional[int] = None
    out_dir: Optional[str] = None


class AbRequest(BaseModel):
    strategy_path: str
    params_a: Dict[str, Any]
    params_b: Dict[str, Any]
    manifest: List[str]
    end_date: str
    capital: float = 100_000.0


def load_strategy(strategy_path: str):
    strategy = load_strategy_from_path(strategy_path)
    if strategy is None:
        raise HTTPException(status_code=404, detail=f"no Strategy subclass found at {strategy_path}")
    return strategy


@router.post("/run")
async def batch_run(req: RunRequest):
    strategy = load_strategy(req.strategy_path)
    out_dir = req.out_dir or tempfile.mkdtemp(prefix="tc_batch_")
    result = run_batch(strategy, req.params, req.end_date, req.n,
                       capital=req.capital, seed=req.seed, out_dir=out_dir)
    return {"out_dir": result["out_dir"], "runs": result["runs"], "manifest": result["manifest"]}


@router.get("/report")
async def get_report(path: str):
    """Serve a generated run-viewer HTML report (guarded to the reports dir)."""
    real = os.path.realpath(path)
    allowed = os.path.realpath(REPORTS_DIR)
    if not real.startswith(allowed) or not real.endswith(".html") or not os.path.exists(real):
        raise HTTPException(status_code=404, detail="report not found")
    return HTMLResponse(open(real, encoding="utf-8").read())


@router.post("/ab")
async def batch_ab(req: AbRequest):
    strategy = load_strategy(req.strategy_path)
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
