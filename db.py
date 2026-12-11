"""SQLite storage for stations, devices, latest GPS, and history.

Design for devices posting about every 5 seconds:

* Registry tables stay small (stations, devices).
* Every fix UPSERTs device_latest (O(1) fleet reads for the main app).
* Every fix also APPENDs to location_history for SQL / replay.
* A retention prune deletes history older than HISTORY_RETENTION_HOURS
  so the table does not grow forever.

At 5s cadence: 1 device ≈ 17k rows/day; 50 devices ≈ 864k rows/day.
Keep raw history short (default 48h) and move long-term storage to
Postgres/Timescale (or S3 exports) when you go to AWS.
"""

from __future__ import annotations

import json
import math
import os
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "data" / "fom.db"
SEED_PATH = ROOT / "data" / "seed.json"
SCHEMA_PATH = ROOT / "schema.sql"

# How long to keep every 5-second fix. Override with env if needed.
HISTORY_RETENTION_HOURS = int(os.environ.get("FOM_HISTORY_RETENTION_HOURS", "48"))
# Skip writing history when the fix is almost identical (saves disk).
DEDUP_METERS = float(os.environ.get("FOM_DEDUP_METERS", "3"))
DEDUP_SECONDS = float(os.environ.get("FOM_DEDUP_SECONDS", "4"))

LOCK = threading.Lock()


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOCK:
        conn = connect()
        try:
            conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
            _migrate_legacy(conn)
            conn.commit()
            _seed_if_empty(conn)
        finally:
            conn.close()


def _migrate_legacy(conn: sqlite3.Connection) -> None:
    """Move rows from the first scaffold's `locations` table if present."""
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='locations'"
    ).fetchone()
    if not row:
        return
    conn.execute(
        """
        INSERT INTO location_history (
            device_id, timestamp, lat, lon, speed, heading, fix_quality
        )
        SELECT device_id, timestamp, lat, lon, speed, heading, fix_quality
        FROM locations
        """
    )
    conn.execute(
        """
        INSERT INTO device_latest (
            device_id, timestamp, lat, lon, speed, heading, fix_quality, updated_at
        )
        SELECT device_id, timestamp, lat, lon, speed, heading, fix_quality, timestamp
        FROM locations
        WHERE id IN (
            SELECT MAX(id) FROM locations GROUP BY device_id
        )
        ON CONFLICT(device_id) DO UPDATE SET
            timestamp = excluded.timestamp,
            lat = excluded.lat,
            lon = excluded.lon,
            speed = excluded.speed,
            heading = excluded.heading,
            fix_quality = excluded.fix_quality,
            updated_at = excluded.updated_at
        WHERE excluded.timestamp >= device_latest.timestamp
        """
    )
    conn.execute("DROP TABLE locations")


def _seed_if_empty(conn: sqlite3.Connection) -> None:
    count = conn.execute("SELECT COUNT(*) AS n FROM stations").fetchone()["n"]
    if count:
        return
    seed = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    for station in seed["stations"]:
        conn.execute(
            """
            INSERT INTO stations (id, name, kind, place, lat, lng)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                station["id"],
                station["name"],
                station["kind"],
                station.get("place"),
                station.get("lat"),
                station.get("lng"),
            ),
        )
    for device in seed["devices"]:
        conn.execute(
            """
            INSERT INTO devices (id, name, station_id)
            VALUES (?, ?, ?)
            """,
            (device["id"], device["name"], device["station_id"]),
        )
    conn.commit()


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        ts = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts


def approx_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Cheap distance estimate good enough for GPS dedupe (~111km per degree)."""
    dlat = (lat2 - lat1) * 111_000
    dlng = (lon2 - lon1) * 111_000 * max(0.2, abs(math.cos(math.radians(lat1))))
    return (dlat * dlat + dlng * dlng) ** 0.5


def list_stations() -> list[dict]:
    with LOCK:
        conn = connect()
        try:
            rows = conn.execute(
                "SELECT id, name, kind, place, lat, lng FROM stations ORDER BY name"
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()


def list_devices(station_id: str | None = None) -> list[dict]:
    query = """
        SELECT
            d.id,
            d.name,
            d.station_id,
            s.name AS station_name,
            s.kind AS station_kind,
            l.timestamp AS last_seen,
            l.lat,
            l.lon,
            l.speed,
            l.heading,
            l.fix_quality
        FROM devices d
        JOIN stations s ON s.id = d.station_id
        LEFT JOIN device_latest l ON l.device_id = d.id
    """
    params: tuple = ()
    if station_id:
        query += " WHERE d.station_id = ?"
        params = (station_id,)
    query += " ORDER BY d.name"

    with LOCK:
        conn = connect()
        try:
            rows = conn.execute(query, params).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()


def get_device(device_id: str) -> dict | None:
    with LOCK:
        conn = connect()
        try:
            row = conn.execute(
                """
                SELECT
                    d.id,
                    d.name,
                    d.station_id,
                    s.name AS station_name,
                    s.kind AS station_kind,
                    l.timestamp AS last_seen,
                    l.lat,
                    l.lon,
                    l.speed,
                    l.heading,
                    l.fix_quality
                FROM devices d
                JOIN stations s ON s.id = d.station_id
                LEFT JOIN device_latest l ON l.device_id = d.id
                WHERE d.id = ?
                """,
                (device_id,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()


def device_exists(device_id: str) -> bool:
    with LOCK:
        conn = connect()
        try:
            row = conn.execute(
                "SELECT 1 FROM devices WHERE id = ?", (device_id,)
            ).fetchone()
            return row is not None
        finally:
            conn.close()


def _should_store_history(
    conn: sqlite3.Connection,
    device_id: str,
    timestamp: str,
    lat: float,
    lon: float,
) -> bool:
    """Drop near-duplicate fixes so parked vehicles do not flood history."""
    prev = conn.execute(
        """
        SELECT timestamp, lat, lon
        FROM location_history
        WHERE device_id = ?
        ORDER BY timestamp DESC, id DESC
        LIMIT 1
        """,
        (device_id,),
    ).fetchone()
    if prev is None:
        return True
    prev_ts = parse_ts(prev["timestamp"])
    cur_ts = parse_ts(timestamp)
    if prev_ts and cur_ts:
        age = (cur_ts - prev_ts).total_seconds()
        if age < DEDUP_SECONDS and approx_meters(prev["lat"], prev["lon"], lat, lon) < DEDUP_METERS:
            return False
    return True


def insert_location(
    device_id: str,
    timestamp: str,
    lat: float,
    lon: float,
    speed: float | None = None,
    heading: float | None = None,
    fix_quality: str | None = None,
) -> dict:
    """Write latest (always) + history (unless near-duplicate)."""
    updated_at = utc_now()
    with LOCK:
        conn = connect()
        try:
            conn.execute(
                """
                INSERT INTO device_latest (
                    device_id, timestamp, lat, lon, speed, heading, fix_quality, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(device_id) DO UPDATE SET
                    timestamp = excluded.timestamp,
                    lat = excluded.lat,
                    lon = excluded.lon,
                    speed = excluded.speed,
                    heading = excluded.heading,
                    fix_quality = excluded.fix_quality,
                    updated_at = excluded.updated_at
                """,
                (device_id, timestamp, lat, lon, speed, heading, fix_quality, updated_at),
            )

            history_id = None
            stored_history = _should_store_history(conn, device_id, timestamp, lat, lon)
            if stored_history:
                cur = conn.execute(
                    """
                    INSERT INTO location_history (
                        device_id, timestamp, lat, lon, speed, heading, fix_quality
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (device_id, timestamp, lat, lon, speed, heading, fix_quality),
                )
                history_id = int(cur.lastrowid)

            conn.commit()
            return {
                "history_id": history_id,
                "stored_history": stored_history,
                "device_id": device_id,
            }
        finally:
            conn.close()


def list_history(
    device_id: str,
    *,
    since: str | None = None,
    limit: int = 500,
) -> list[dict]:
    limit = max(1, min(limit, 5000))
    query = """
        SELECT id, device_id, timestamp, lat, lon, speed, heading, fix_quality
        FROM location_history
        WHERE device_id = ?
    """
    params: list = [device_id]
    if since:
        query += " AND timestamp >= ?"
        params.append(since)
    query += " ORDER BY timestamp DESC, id DESC LIMIT ?"
    params.append(limit)

    with LOCK:
        conn = connect()
        try:
            rows = conn.execute(query, params).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()


def prune_history(now: datetime | None = None) -> int:
    """Delete history older than HISTORY_RETENTION_HOURS. Returns rows removed."""
    now = now or datetime.now(timezone.utc)
    cutoff = (now - timedelta(hours=HISTORY_RETENTION_HOURS)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    with LOCK:
        conn = connect()
        try:
            cur = conn.execute(
                "DELETE FROM location_history WHERE timestamp < ?",
                (cutoff,),
            )
            deleted = cur.rowcount
            conn.commit()
            # Reclaim disk occasionally after large deletes.
            if deleted > 1000:
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            return int(deleted)
        finally:
            conn.close()


def db_stats() -> dict:
    with LOCK:
        conn = connect()
        try:
            stations = conn.execute("SELECT COUNT(*) AS n FROM stations").fetchone()["n"]
            devices = conn.execute("SELECT COUNT(*) AS n FROM devices").fetchone()["n"]
            latest = conn.execute("SELECT COUNT(*) AS n FROM device_latest").fetchone()["n"]
            history = conn.execute(
                "SELECT COUNT(*) AS n FROM location_history"
            ).fetchone()["n"]
            oldest = conn.execute(
                "SELECT MIN(timestamp) AS t FROM location_history"
            ).fetchone()["t"]
            newest = conn.execute(
                "SELECT MAX(timestamp) AS t FROM location_history"
            ).fetchone()["t"]
            return {
                "path": str(DB_PATH),
                "stations": stations,
                "devices": devices,
                "device_latest_rows": latest,
                "location_history_rows": history,
                "history_oldest": oldest,
                "history_newest": newest,
                "history_retention_hours": HISTORY_RETENTION_HOURS,
                "dedup_meters": DEDUP_METERS,
                "dedup_seconds": DEDUP_SECONDS,
            }
        finally:
            conn.close()


def run_sql(sql: str, limit: int = 200) -> dict:
    """Run a read-only SQL statement for exploration. Writes are rejected."""
    stripped = sql.strip().rstrip(";").strip()
    if not stripped:
        raise ValueError("Empty SQL.")
    first = stripped.split(None, 1)[0].upper()
    if first not in {"SELECT", "WITH", "EXPLAIN", "PRAGMA"}:
        raise ValueError("Only read-only SQL is allowed (SELECT / WITH / EXPLAIN / PRAGMA).")
    if first == "PRAGMA" and "WAL_CHECKPOINT" in stripped.upper():
        raise ValueError("That PRAGMA is not allowed here.")

    with LOCK:
        conn = connect()
        try:
            cur = conn.execute(stripped)
            if cur.description is None:
                return {"columns": [], "rows": []}
            columns = [col[0] for col in cur.description]
            rows = []
            for i, row in enumerate(cur):
                if i >= limit:
                    break
                rows.append([row[c] for c in columns])
            return {"columns": columns, "rows": rows, "row_count": len(rows)}
        finally:
            conn.close()
