from __future__ import annotations

import os
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.services.deployments_registry import deploy_strategy
from app.services.strategy_loader import load_strategy_from_path

router = APIRouter(prefix="/deploy", tags=["Deploy"])

_STRATEGIES_DIR = os.path.join(os.path.dirname(__file__), "..", "services", "strategies")


def get_session():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


class DeployRequest(BaseModel):
    strategy_path: str
    params: Dict[str, Any] = {}
    metrics_snapshot: Optional[Dict[str, Any]] = None


@router.post("/paper")
async def deploy_paper(req: DeployRequest, db: Session = Depends(get_session)):
    # Refuse paths outside the strategies dir.
    real = os.path.realpath(req.strategy_path)
    allowed = os.path.realpath(_STRATEGIES_DIR)
    if not real.startswith(allowed) or not req.strategy_path.endswith(".py"):
        raise HTTPException(status_code=400, detail="strategy_path must be a .py file under app/services/strategies")
    strategy = load_strategy_from_path(req.strategy_path)
    if strategy is None:
        raise HTTPException(status_code=404, detail=f"no Strategy subclass found at {req.strategy_path}")
    deploy_strategy(
        strategy_path=req.strategy_path,
        params=req.params,
        metrics_snapshot=req.metrics_snapshot or {},
        db=db,
    )
    return {"ok": True, "strategy": strategy.get_name(), "mode": "paper", "path": req.strategy_path}
