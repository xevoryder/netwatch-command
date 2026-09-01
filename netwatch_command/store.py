from __future__ import annotations

from pathlib import Path
import re
import sqlite3
from .checks import CheckResult

_HERMES_SANDBOX_NAME = re.compile(r"hermes-[0-9a-f]{8}")

SCHEMA = '''
CREATE TABLE IF NOT EXISTS check_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    checked_at TEXT NOT NULL,
    target_type TEXT NOT NULL,
    name TEXT NOT NULL,
    address TEXT NOT NULL,
    status TEXT NOT NULL,
    latency_ms REAL,
    detail TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_check_results_latest
ON check_results(name, checked_at DESC);
'''


def connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def save_result(con: sqlite3.Connection, result: CheckResult) -> None:
    con.execute(
        '''
        INSERT INTO check_results (checked_at, target_type, name, address, status, latency_ms, detail)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ''',
        (result.checked_at, result.target_type, result.name, result.address, result.status, result.latency_ms, result.detail),
    )
    con.commit()


def latest_results(con: sqlite3.Connection) -> list[dict]:
    rows = con.execute(
        '''
        SELECT checked_at, target_type, name, address, status, latency_ms, detail
        FROM check_results
        WHERE id IN (
            SELECT MAX(id)
            FROM check_results
            GROUP BY target_type, name,
                CASE WHEN target_type = 'container' THEN '' ELSE address END
        )
        ORDER BY target_type, name
        '''
    ).fetchall()
    return [
        dict(row)
        for row in rows
        if not (
            row["target_type"] == "container"
            and _HERMES_SANDBOX_NAME.fullmatch(row["name"])
        )
    ]
