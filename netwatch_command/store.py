from __future__ import annotations

from dataclasses import dataclass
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
CREATE TABLE IF NOT EXISTS alert_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at TEXT NOT NULL,
    target_type TEXT NOT NULL,
    name TEXT NOT NULL,
    address TEXT NOT NULL,
    previous_status TEXT NOT NULL,
    new_status TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('incident', 'recovery')),
    detail TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_alert_events_recent
ON alert_events(occurred_at DESC);
'''

HEALTHY_STATUSES = frozenset({"ONLINE", "HEALTHY"})
VALID_STATUSES = {
    "device": frozenset({"ONLINE", "OFFLINE"}),
    "service": frozenset({"ONLINE", "OFFLINE"}),
    "container": frozenset(
        {
            "HEALTHY",
            "DEGRADED",
            "STARTING",
            "UNHEALTHY",
            "RESTARTING",
            "STOPPED",
            "UNKNOWN",
        }
    ),
}


@dataclass(frozen=True)
class AlertEvent:
    occurred_at: str
    target_type: str
    name: str
    address: str
    previous_status: str
    new_status: str
    kind: str
    detail: str


def connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def save_result(con: sqlite3.Connection, result: CheckResult) -> AlertEvent | None:
    valid_statuses = VALID_STATUSES.get(result.target_type)
    if valid_statuses is None or result.status not in valid_statuses:
        raise ValueError(
            f"invalid status {result.status!r} for target type {result.target_type!r}"
        )

    try:
        if con.in_transaction:
            # Existing callers may already own a transaction. A no-op write
            # acquires the same reserved writer lock before state lookup.
            con.execute("UPDATE check_results SET id = id WHERE 0")
        else:
            con.execute("BEGIN IMMEDIATE")
        previous = con.execute(
            '''
            SELECT status
            FROM check_results
            WHERE target_type = ? AND name = ?
              AND (target_type = 'container' OR address = ?)
            ORDER BY id DESC
            LIMIT 1
            ''',
            (result.target_type, result.name, result.address),
        ).fetchone()
        con.execute(
            '''
            INSERT INTO check_results (
                checked_at, target_type, name, address, status, latency_ms, detail
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ''',
            (
                result.checked_at,
                result.target_type,
                result.name,
                result.address,
                result.status,
                result.latency_ms,
                result.detail,
            ),
        )
        alert = None
        if previous is not None and previous["status"] != result.status:
            previous_status = previous["status"]
            is_recovery = (
                previous_status not in HEALTHY_STATUSES
                and result.status in HEALTHY_STATUSES
            )
            alert = AlertEvent(
                occurred_at=result.checked_at,
                target_type=result.target_type,
                name=result.name,
                address=result.address,
                previous_status=previous_status,
                new_status=result.status,
                kind="recovery" if is_recovery else "incident",
                detail=result.detail,
            )
            con.execute(
                '''
                INSERT INTO alert_events (
                    occurred_at, target_type, name, address, previous_status,
                    new_status, kind, detail
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (
                    alert.occurred_at,
                    alert.target_type,
                    alert.name,
                    alert.address,
                    alert.previous_status,
                    alert.new_status,
                    alert.kind,
                    alert.detail,
                ),
            )
        con.commit()
        return alert
    except BaseException:
        con.rollback()
        raise


def recent_alerts(con: sqlite3.Connection, limit: int = 100) -> list[dict]:
    rows = con.execute(
        '''
        SELECT occurred_at, target_type, name, address, previous_status,
               new_status, kind, detail
        FROM alert_events
        ORDER BY id DESC
        LIMIT ?
        ''',
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]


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
