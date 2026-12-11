"""SQLite storage for stations, devices, and GPS locations."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "data" / "fom.db"
SEED_PATH = ROOT / "data" / "seed.json"

LOCK = threading.Lock()


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOCK:
        conn = connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS stations (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    place TEXT,
                    lat REAL,
                    lng REAL
                );

                CREATE TABLE IF NOT EXISTS devices (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    station_id TEXT NOT NULL,
                    FOREIGN KEY (station_id) REFERENCES stations(id)
                );

                CREATE TABLE IF NOT EXISTS locations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    lat REAL NOT NULL,
                    lon REAL NOT NULL,
                    speed REAL,
                    heading REAL,
                    fix_quality TEXT,
                    FOREIGN KEY (device_id) REFERENCES devices(id)
                );

                CREATE INDEX IF NOT EXISTS idx_locations_device_time
                    ON locations(device_id, timestamp DESC);
                """
            )
            conn.commit()
            _seed_if_empty(conn)
        finally:
            conn.close()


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
            loc.timestamp AS last_seen,
            loc.lat,
            loc.lon,
            loc.speed,
            loc.heading,
            loc.fix_quality
        FROM devices d
        JOIN stations s ON s.id = d.station_id
        LEFT JOIN locations loc ON loc.id = (
            SELECT l.id FROM locations l
            WHERE l.device_id = d.id
            ORDER BY l.timestamp DESC, l.id DESC
            LIMIT 1
        )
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
    devices = [
        d for d in list_devices() if d["id"] == device_id
    ]
    return devices[0] if devices else None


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


def insert_location(
    device_id: str,
    timestamp: str,
    lat: float,
    lon: float,
    speed: float | None = None,
    heading: float | None = None,
    fix_quality: str | None = None,
) -> int:
    with LOCK:
        conn = connect()
        try:
            cur = conn.execute(
                """
                INSERT INTO locations (
                    device_id, timestamp, lat, lon, speed, heading, fix_quality
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (device_id, timestamp, lat, lon, speed, heading, fix_quality),
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()
