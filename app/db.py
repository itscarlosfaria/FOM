"""SQLite storage for API keys and location points."""

import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.auth import hash_key, key_hint, new_secret

SCHEMA = """
CREATE TABLE IF NOT EXISTS api_keys (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    key_hash TEXT NOT NULL UNIQUE,
    key_hint TEXT NOT NULL,
    created_at TEXT NOT NULL,
    revoked_at TEXT
);

CREATE TABLE IF NOT EXISTS locations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key_id TEXT NOT NULL REFERENCES api_keys(id),
    device_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    received_at TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    speed REAL,
    heading REAL,
    fix_quality INTEGER
);

CREATE INDEX IF NOT EXISTS locations_by_key_device
ON locations (key_id, device_id, timestamp);
"""


def db_path() -> Path:
    configured = os.environ.get("FOM_DB")
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parent.parent / "data" / "fom.sqlite"


def utc_now() -> str:
    return _format_utc(datetime.now(timezone.utc))


def _format_utc(moment: datetime) -> str:
    moment = moment.astimezone(timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond:06d}Z"


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(path: Path) -> None:
    with connect(path) as conn:
        conn.executescript(SCHEMA)


def create_key(path: Path, name: str) -> dict:
    secret = new_secret()
    record = {
        "id": str(uuid.uuid4()),
        "name": name,
        "key": secret,
        "key_hint": key_hint(secret),
        "created_at": utc_now(),
        "revoked_at": None,
    }
    with connect(path) as conn:
        conn.execute(
            """
            INSERT INTO api_keys (id, name, key_hash, key_hint, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                record["id"],
                record["name"],
                hash_key(secret),
                record["key_hint"],
                record["created_at"],
            ),
        )
    return record


def list_keys(path: Path) -> list[dict]:
    with connect(path) as conn:
        rows = conn.execute(
            """
            SELECT id, name, key_hint, created_at, revoked_at
            FROM api_keys
            ORDER BY created_at, id
            """
        ).fetchall()
    return [_public_key(row) for row in rows]


def revoke_key(path: Path, key_id: str) -> dict | None:
    with connect(path) as conn:
        row = conn.execute(
            "SELECT id, name, key_hint, created_at, revoked_at FROM api_keys WHERE id = ?",
            (key_id,),
        ).fetchone()
        if row is None:
            return None
        if row["revoked_at"] is None:
            revoked_at = utc_now()
            conn.execute(
                "UPDATE api_keys SET revoked_at = ? WHERE id = ?",
                (revoked_at, key_id),
            )
            return {**_public_key(row), "revoked_at": revoked_at}
        return _public_key(row)


def active_key(path: Path, secret: str) -> sqlite3.Row | None:
    with connect(path) as conn:
        row = conn.execute(
            """
            SELECT id, name, key_hint, created_at, revoked_at
            FROM api_keys
            WHERE key_hash = ? AND revoked_at IS NULL
            """,
            (hash_key(secret),),
        ).fetchone()
    return row


def insert_location(path: Path, key_id: str, point: dict) -> dict:
    received_at = utc_now()
    with connect(path) as conn:
        conn.execute(
            """
            INSERT INTO locations (
                key_id, device_id, timestamp, received_at,
                lat, lon, speed, heading, fix_quality
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                key_id,
                point["device_id"],
                point["timestamp"],
                received_at,
                point["lat"],
                point["lon"],
                point["speed"],
                point["heading"],
                point["fix_quality"],
            ),
        )
    return {**point, "received_at": received_at}


def latest_locations(path: Path, key_id: str) -> list[dict]:
    with connect(path) as conn:
        rows = conn.execute(
            """
            SELECT device_id, timestamp, lat, lon, speed, heading,
                   fix_quality, received_at
            FROM (
                SELECT device_id, timestamp, lat, lon, speed, heading,
                       fix_quality, received_at,
                       ROW_NUMBER() OVER (
                           PARTITION BY device_id
                           ORDER BY timestamp DESC, id DESC
                       ) AS rn
                FROM locations
                WHERE key_id = ?
            )
            WHERE rn = 1
            ORDER BY device_id
            """,
            (key_id,),
        ).fetchall()
    return [_location(row) for row in rows]


def _public_key(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "key_hint": row["key_hint"],
        "created_at": row["created_at"],
        "revoked_at": row["revoked_at"],
    }


def _location(row: sqlite3.Row) -> dict:
    return {
        "device_id": row["device_id"],
        "timestamp": row["timestamp"],
        "lat": row["lat"],
        "lon": row["lon"],
        "speed": row["speed"],
        "heading": row["heading"],
        "fix_quality": row["fix_quality"],
        "received_at": row["received_at"],
    }
