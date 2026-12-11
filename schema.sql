-- FOM database schema (SQLite locally; same ideas map to Postgres/Timescale on AWS)
--
-- Split the problem into three layers:
--   1. Registry  — stations + devices (small, rarely change)
--   2. Latest    — one row per device (what the live map reads every few seconds)
--   3. History   — append-only GPS trail (grows fast; prune / downsample)

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS stations (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,          -- hospital, fire, police, ...
    place TEXT,
    lat REAL,
    lng REAL
);

-- Device registry: unique ID the hardware knows, shared name humans know.
CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY,         -- unique ID number as text, e.g. '1001'
    name TEXT NOT NULL,          -- 'Truck 1'
    station_id TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    FOREIGN KEY (station_id) REFERENCES stations(id)
);

-- Hot path for the main app: always one current fix per device.
CREATE TABLE IF NOT EXISTS device_latest (
    device_id TEXT PRIMARY KEY,
    timestamp TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    speed REAL,
    heading REAL,
    fix_quality TEXT,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (device_id) REFERENCES devices(id)
);

-- Cold / analytical path: every accepted fix (until retention deletes it).
CREATE TABLE IF NOT EXISTS location_history (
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

CREATE INDEX IF NOT EXISTS idx_history_device_time
    ON location_history(device_id, timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_history_timestamp
    ON location_history(timestamp);

-- Useful views for ad-hoc SQL
CREATE VIEW IF NOT EXISTS v_fleet AS
SELECT
    d.id AS device_id,
    d.name AS device_name,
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
LEFT JOIN device_latest l ON l.device_id = d.id;
