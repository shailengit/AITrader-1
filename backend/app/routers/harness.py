"""REST + SSE surface for the strategy harness."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.services.strategy_harness.pubsub import bus
from app.services.strategy_harness.store import VerdictStore
from app.services.strategy_harness.verifier import Verdict, verify_file
from app.services.strategy_harness.watcher import start_watcher


router = APIRouter(prefix="/api/harness", tags=["Strategy Harness"])


# ── Helpers ────────────────────────────────────────────────────────────

_STRATEGIES_DIR = (
    Path(__file__).resolve().parent.parent / "services" / "strategies"
)
_VERDICT_DB_PATH = (
    Path(__file__).resolve().parent.parent / "logs" / "strategy_harness.sqlite"
)
_VERDICT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def _store() -> VerdictStore:
    return VerdictStore(str(_VERDICT_DB_PATH))


def _watcher():
    return start_watcher(str(_STRATEGIES_DIR), _store())


def _verdict_to_dict(v: Verdict) -> dict[str, Any]:
    d: dict[str, Any] = {
        "path": v.path,
        "file_hash": v.file_hash,
        "status": v.status,
        "reasons": list(v.reasons),
        "built_at": v.built_at.isoformat(),
    }
    if v.smoke_metrics is not None:
        d["smoke_metrics"] = {
            "return_pct": v.smoke_metrics.return_pct,
            "sharpe": v.smoke_metrics.sharpe,
            "max_dd_pct": v.smoke_metrics.max_dd_pct,
            "smoke_run_at": v.smoke_metrics.smoke_run_at.isoformat(),
        }
    else:
        d["smoke_metrics"] = None
    return d


# ── Endpoints ──────────────────────────────────────────────────────────

@router.get("/verdicts")
def list_verdicts():
    """All current verdicts. The frontend gallery calls this on mount."""
    return [_verdict_to_dict(v) for v in _store().list_all()]


@router.post("/reverify/{path:path}")
def reverify(path: str):
    """Re-run the harness on a named file."""
    if not Path(path).is_absolute():
        path = str((_STRATEGIES_DIR / path).resolve())
    if not Path(path).exists():
        raise HTTPException(status_code=404, detail=f"file not found: {path}")
    v = verify_file(path)
    _store().upsert(v)
    bus.publish({"type": "verdict_changed", "path": v.path, "status": v.status})
    return _verdict_to_dict(v)


@router.get("/events")
async def stream_events():
    """Server-Sent Events. Emits `verdict_changed` events from the bus."""
    queue = bus.subscribe()

    async def gen():
        try:
            yield "event: ready\ndata: {}\n\n"
            while True:
                evt = await asyncio.to_thread(queue.get)
                payload = json.dumps(evt)
                yield f"event: {evt.get('type', 'message')}\ndata: {payload}\n\n"
        finally:
            bus.unsubscribe(queue)

    return StreamingResponse(gen(), media_type="text/event-stream")


@router.get("/status")
def harness_status():
    """Heartbeat for the Command Center drift strip."""
    w = _watcher()
    return {
        "running": w.running,
        "last_event_at": w.last_event_at.isoformat() if w.last_event_at else None,
        "files_watched": w.files_watched,
    }