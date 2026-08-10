from __future__ import annotations

import importlib
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.services.deployments_registry import deploy_strategy

router = APIRouter(prefix="/deploy", tags=["Deploy"])

_ALLOWED_PREFIX = "app.services.strategies."


def get_session():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


class DeployRequest(BaseModel):
    strategy_module: str
    class_name: str
    params: Dict[str, Any] = {}
    metrics_snapshot: Optional[Dict[str, Any]] = None


@router.post("/paper")
async def deploy_paper(req: DeployRequest, db: Session = Depends(get_session)):
    if not req.strategy_module.startswith(_ALLOWED_PREFIX) or ".." in req.strategy_module:
        raise HTTPException(status_code=400, detail="strategy_module must live under app.services.strategies")
    mod = importlib.import_module(req.strategy_module)
    # The alpaca_runner loads the active strategy by filesystem path
    # (spec_from_file_location), so persist the module's .py path.
    strategy_path = mod.__file__
    deploy_strategy(
        strategy_path=strategy_path,
        params=req.params,
        metrics_snapshot=req.metrics_snapshot or {},
        db=db,
    )
    return {"ok": True, "strategy": req.class_name, "mode": "paper", "path": strategy_path}
