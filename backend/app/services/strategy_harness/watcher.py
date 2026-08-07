"""Background filesystem watcher.

Uses watchfiles.awatch in a thread. On every change, computes the file
hash, compares against the stored verdict, re-verifies if different,
upserts the verdict, and publishes a `verdict_changed` event.

Self-restarts on crash (per spec "What happens when the watcher dies").
"""

from __future__ import annotations

import asyncio
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from watchfiles import awatch, Change

from .pubsub import bus
from .store import VerdictStore
from .verifier import verify_file


LOG_PATH = Path(__file__).resolve().parents[3] / "logs" / "strategy_harness.log"
LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
_logger = logging.getLogger("strategy_harness.watcher")
if not _logger.handlers:
    _h = logging.FileHandler(LOG_PATH)
    _h.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s"
    ))
    _logger.addHandler(_h)
    _logger.setLevel(logging.INFO)


class HarnessWatcher:
    def __init__(self, strategies_dir: str, store: VerdictStore) -> None:
        self.strategies_dir = Path(strategies_dir).resolve()
        self.store = store
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._stop_async: Optional[asyncio.Event] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._last_event_at: Optional[datetime] = None
        self._files_watched: int = 0
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def last_event_at(self) -> Optional[datetime]:
        return self._last_event_at

    @property
    def files_watched(self) -> int:
        return self._files_watched

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run_with_restart, name="strategy-harness-watcher",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._stop_async is not None:
            # Trigger the asyncio loop to exit
            try:
                self._stop_async.set()
            except RuntimeError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None

    def _run_with_restart(self) -> None:
        while not self._stop.is_set():
            try:
                self._run_forever()
            except Exception:
                _logger.exception("watcher crashed; restarting in 1s")
                threading.Event().wait(1.0)

    def _run_forever(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            loop.run_until_complete(self._awatch())
        finally:
            self._loop = None
            loop.close()

    async def _awatch(self) -> None:
        stop_async = asyncio.Event()
        self._stop_async = stop_async

        # Bridge: when the threading stop fires, signal the asyncio loop.
        def bridge():
            self._stop.wait()
            loop = self._loop
            if loop is not None:
                try:
                    loop.call_soon_threadsafe(stop_async.set)
                except Exception:
                    pass
        threading.Thread(target=bridge, daemon=True).start()

        # Initial scan: process all existing .py files on startup so the
        # gallery isn't empty when the watcher boots.
        for existing in sorted(self.strategies_dir.glob("*.py")):
            if existing.name.startswith("_"):
                continue
            self._handle_one(existing)

        async for changes in awatch(self.strategies_dir, stop_event=stop_async):
            for change_type, path_str in changes:
                path = Path(path_str)
                if path.suffix != ".py":
                    continue
                if path.name.startswith("_") and change_type == Change.deleted:
                    self.store.delete(str(path))
                    continue
                self._handle_one(path)

    def _handle_one(self, path: Path) -> None:
        with self._lock:
            self._last_event_at = datetime.now(timezone.utc)
            self._files_watched += 1
        verdict = verify_file(str(path))
        self.store.upsert(verdict)
        bus.publish({
            "type": "verdict_changed",
            "path": verdict.path,
            "status": verdict.status,
        })
        _logger.info("verdict %s: %s", verdict.status, verdict.path)


# ── Process-lifecycle helpers (used by main.py lifespan) ─────────────

_default: Optional[HarnessWatcher] = None


def start_watcher(strategies_dir: str, store: VerdictStore) -> HarnessWatcher:
    global _default
    if _default is not None:
        return _default
    w = HarnessWatcher(strategies_dir, store)
    w.start()
    _default = w
    return w


def stop_watcher() -> None:
    global _default
    if _default is not None:
        _default.stop()
        _default = None