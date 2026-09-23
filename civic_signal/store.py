"""Local snapshot storage. A future refresh job can call save_snapshot again."""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any


DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "311.sqlite3"


def save_snapshot(path: Path, metadata: dict[str, Any], counts: list[tuple[date, int]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE IF NOT EXISTS snapshot (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        connection.execute("CREATE TABLE IF NOT EXISTS daily (day TEXT PRIMARY KEY, requests INTEGER NOT NULL)")
        connection.execute("DELETE FROM daily")
        connection.executemany(
            "INSERT INTO daily(day, requests) VALUES (?, ?)",
            [(day.isoformat(), count) for day, count in counts],
        )
        connection.execute(
            "INSERT OR REPLACE INTO snapshot(key, value) VALUES ('metadata', ?)",
            (json.dumps(metadata),),
        )


def load_snapshot(path: Path = DEFAULT_DB) -> tuple[dict[str, Any], list[tuple[date, int]]]:
    if not path.exists():
        raise FileNotFoundError("No local data yet. Run: python -m civic_signal sync")
    with sqlite3.connect(path) as connection:
        row = connection.execute("SELECT value FROM snapshot WHERE key = 'metadata'").fetchone()
        if row is None:
            raise ValueError("Snapshot metadata is missing; run sync again")
        metadata = json.loads(row[0])
        counts = [
            (date.fromisoformat(day), int(count))
            for day, count in connection.execute("SELECT day, requests FROM daily ORDER BY day")
        ]
    return metadata, counts
