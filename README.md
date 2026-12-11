# FOM

**Fleet Operations Manager** — this is where the server lives.

FOM collects live data from field devices and serves it to the main app ([Project SLOC](https://github.com/itscarlosfaria/ProjectSLOC)). Data is managed here before moving to another platform such as **AWS**.

## How it fits together

| Piece | Role |
|-------|------|
| **Device** | Hardware box on a vehicle. Has a unique ID number, a shared name (e.g. `Truck 1`), and GPS. |
| **Station** | Home base the device belongs to (hospital, fire station, etc.). |
| **FOM server** | Receives GPS from devices; exposes a fleet snapshot for the main app. |
| **Main app** | Project SLOC — map / dispatch UI that reads from FOM. |

```
Devices (GPS ~every 5s) ──POST──► FOM server ──GET /api/fleet──► Project SLOC
                                       │
                                       ├── SQLite: registry + latest + history
                                       └── later: Postgres/Timescale on AWS
```

## Handling GPS every 5 seconds

At 5 seconds per fix:

| Fleet size | Rows / day (raw) | Rows / 48h |
|------------|------------------|------------|
| 1 device   | ~17,280          | ~34k       |
| 20 devices | ~345,600         | ~690k      |
| 50 devices | ~864,000         | ~1.7M      |

You do **not** want the live map to scan that history on every refresh. Split the write:

1. **Registry** (`stations`, `devices`) — small, rarely changes. Unique IDs and names live here.
2. **Latest** (`device_latest`) — **one row per device**. Every POST upserts it. `/api/fleet` reads only this.
3. **History** (`location_history`) — append trail for SQL, replay, and debugging. **Pruned** on a timer (default **48 hours**).
4. **Dedupe** — if a vehicle barely moved within a few seconds, skip writing another history row (latest still updates).

That is the backend pattern: hot path stays tiny; cold path is capped. On AWS, swap SQLite history for **Postgres + TimescaleDB** (hypertable + retention policy) without changing the API shape.

Schema is in [`schema.sql`](schema.sql). Tunables:

| Env var | Default | Meaning |
|---------|---------|---------|
| `FOM_HISTORY_RETENTION_HOURS` | `48` | Delete older history rows |
| `FOM_DEDUP_METERS` | `3` | Min movement to keep a history row |
| `FOM_DEDUP_SECONDS` | `4` | Min gap to keep a history row when parked |

## Data model

- **Station** — `id`, `name`, `kind` (`hospital`, `fire`, …), optional place + coords
- **Device** — unique `id` (number as string), shared `name` (`Truck 1`), `station_id`
- **device_latest** — current fix used by the main app
- **location_history** — time-series trail (SQL-friendly, retained briefly)

Seed examples: `data/seed.json`. Database file: `data/fom.db` (created on first run).

## Run locally

```bash
python3 -m pip install -r requirements.txt
python3 server.py
```

Server: http://127.0.0.1:8787

Simulate a device posting about every 5 seconds:

```bash
python3 scripts/device_simulator.py --device-id 1001 --name "Truck 1" --every 5
```

## SQL (interpret the data yourself)

Interactive shell:

```bash
python3 scripts/sql_query.py
```

One-shot:

```bash
python3 scripts/sql_query.py "SELECT * FROM v_fleet"
python3 scripts/sql_query.py "SELECT device_id, COUNT(*) AS fixes FROM location_history GROUP BY device_id"
python3 scripts/sql_query.py "SELECT * FROM location_history WHERE device_id = '1001' ORDER BY timestamp DESC LIMIT 20"
```

Or HTTP:

```bash
curl -s http://127.0.0.1:8787/api/db/stats
curl -s -X POST http://127.0.0.1:8787/api/db/sql \
  -H 'Content-Type: application/json' \
  -d '{"sql":"SELECT * FROM v_fleet"}'
```

You can also open the file directly: `sqlite3 data/fom.db`.

## API

| Method | Path | Who | Purpose |
|--------|------|-----|---------|
| `POST` | `/api/devices/{id}/location` | Device | Send one GPS fix |
| `GET` | `/api/fleet` | Main app | Stations + latest device GPS / online |
| `GET` | `/api/devices` | Main app | List devices (optional `?station_id=`) |
| `GET` | `/api/devices/{id}` | Main app | One device |
| `GET` | `/api/devices/{id}/history` | Main app / debug | Recent trail |
| `GET` | `/api/stations` | Main app | List stations |
| `GET` | `/api/db/stats` | You | Row counts + retention settings |
| `POST` | `/api/db/sql` | You | Read-only SQL |
| `GET` | `/api/health` | Anyone | Liveness |

Example device uplink:

```bash
curl -X POST http://127.0.0.1:8787/api/devices/1001/location \
  -H 'Content-Type: application/json' \
  -d '{"lat":33.9271,"lon":-117.9067,"speed":12.5,"heading":90,"fix_quality":"gps"}'
```

A device is **online** if a fix arrived within the last 60 seconds.

## Status

Local scaffold with SQLite (WAL), FastAPI ingest, latest/history split, retention prune, and SQL access. Next production step: MQTT ingest + Postgres/PostGIS/Timescale on AWS (or Hetzner), keeping the same API.
