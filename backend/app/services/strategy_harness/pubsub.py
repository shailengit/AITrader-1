"""In-process pub/sub for SSE push events.

Single global bus. Each subscriber gets its own queue.Queue, so SSE
handlers are isolated. publish() is non-blocking — if a subscriber's
queue is full, the event is dropped (the next periodic re-fetch covers it).
"""

from __future__ import annotations

import queue
import threading
from typing import Any


class EventBus:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subs: set[queue.Queue] = set()

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=256)
        with self._lock:
            self._subs.add(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            self._subs.discard(q)

    def publish(self, event: dict[str, Any]) -> None:
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(event)
            except queue.Full:
                # Drop on slow consumer; the gallery's periodic re-fetch covers it.
                pass


# Module-level singleton
bus = EventBus()