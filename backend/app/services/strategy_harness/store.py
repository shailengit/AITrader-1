"""SQLite-backed verdict store.

Single-table schema, one row per file. The verifier owns writes;
the REST layer owns reads. No concurrent writers in this design
(the harness is the only writer; FastAPI is async-read).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from .verifier import Verdict, SmokeMetrics


_SCHEMA = """
CREATE TABLE IF NOT EXISTS verdicts (
    path         TEXT PRIMARY KEY,
    file_hash    TEXT NOT NULL,
    status       TEXT NOT NULL,
    reasons_json TEXT NOT NULL,
    smoke_json   TEXT,
    built_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS verdicts_built_at ON verdicts(built_at);
"""


def _row_to_verdict(row: sqlite3.Row) -> Verdict:
    smoke_json = row["smoke_json"]
    smoke = None
    if smoke_json:
        d = json.loads(smoke_json)
        smoke = SmokeMetrics(
            return_pct=d["return_pct"],
            sharpe=d["sharpe"],
            max_dd_pct=d["max_dd_pct"],
            smoke_run_at=datetime.fromisoformat(d["smoke_run_at"]),
        )
    return Verdict(
        path=row["path"],
        file_hash=row["file_hash"],
        status=row["status"],
        reasons=json.loads(row["reasons_json"]),
        smoke_metrics=smoke,
        built_at=datetime.fromisoformat(row["built_at"]),
    )


class VerdictStore:
    """SQLite CRUD for verdicts. Sync API — caller wraps in run_in_executor
    when calling from async code."""

    def __init__(self, path: str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as conn:
            conn.executescript(_SCHEMA)
            conn.commit()

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        return c

    def upsert(self, verdict: Verdict) -> None:
        smoke_json = None
        if verdict.smoke_metrics is not None:
            smoke_json = json.dumps({
                "return_pct": verdict.smoke_metrics.return_pct,
                "sharpe": verdict.smoke_metrics.sharpe,
                "max_dd_pct": verdict.smoke_metrics.max_dd_pct,
                "smoke_run_at": verdict.smoke_metrics.smoke_run_at.isoformat(),
            })
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO verdicts (path, file_hash, status, reasons_json, smoke_json, built_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    file_hash=excluded.file_hash,
                    status=excluded.status,
                    reasons_json=excluded.reasons_json,
                    smoke_json=excluded.smoke_json,
                    built_at=excluded.built_at
                """,
                (
                    verdict.path,
                    verdict.file_hash,
                    verdict.status,
                    json.dumps(verdict.reasons),
                    smoke_json,
                    verdict.built_at.isoformat(),
                ),
            )
            conn.commit()

    def get(self, path: str) -> Verdict | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM verdicts WHERE path=?", (path,)).fetchone()
        return _row_to_verdict(row) if row else None

    def list_all(self) -> list[Verdict]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM verdicts ORDER BY built_at DESC").fetchall()
        return [_row_to_verdict(r) for r in rows]

    def delete(self, path: str) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM verdicts WHERE path=?", (path,))
            conn.commit()