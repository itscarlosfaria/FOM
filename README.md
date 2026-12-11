# FOM — Fleet Operations Manager

**Source of truth:** [github.com/itscarlosfaria/FOM](https://github.com/itscarlosfaria/FOM)

This repo is the **server home**. Field devices send GPS here. The main app ([Project SLOC](https://github.com/itscarlosfaria/ProjectSLOC)) reads the live fleet from here. Data is managed in FOM before we move hosting to something like **AWS**.

Use this README when switching computers so you can pick up in the same place.

---

## Switch computers (do this first)

```bash
git clone https://github.com/itscarlosfaria/FOM.git
cd FOM
git fetch origin
git checkout cursor/fom-server-scaffold-0b4c   # current work branch
python3 -m pip install -r requirements.txt
python3 server.py
```

Then open http://127.0.0.1:8787/api/health — you should see `{"ok":true,"service":"FOM"}`.

| Branch | Role |
|--------|------|
| `main` | Early README only (behind the scaffold) |
| `cursor/fom-server-scaffold-0b4c` | **Active work** — server, SQLite DB, SQL tools, simulator |
| PR | https://github.com/itscarlosfaria/FOM/pull/2 |

Related app (separate repo):

```bash
git clone https://github.com/itscarlosfaria/ProjectSLOC.git
cd "ProjectSLOC/Project SLOC"
python3 server.py   # http://127.0.0.1:8765
```

---

## What we are building

```
Devices (unique ID + name + GPS, ~every 5s)
        │
        │  POST /api/devices/{id}/location
        ▼
   FOM server  (this repo)
        │  SQLite: registry + latest + history
        │  GET /api/fleet
        ▼
   Project SLOC (main map / dispatch app)
        │
        └── later: same API shape on AWS (Postgres / Timescale)
```

| Concept | Meaning |
|---------|---------|
| **Device** | Hardware on a vehicle. Unique ID (e.g. `1001`), shared name both sides know (e.g. `Truck 1`), GPS. |
| **Station** | Home base: hospital, fire station, etc. Each device belongs to one. |
| **FOM** | Collects device data, stores it, serves the main app. |
| **Main app** | Project SLOC — consumes `/api/fleet`. |

---

## Repo map

| Path | What it is |
|------|------------|
| `server.py` | FastAPI app — GPS ingest + fleet/SQL APIs |
| `db.py` | SQLite access, upsert latest, history, prune, SQL runner |
| `schema.sql` | Tables, indexes, `v_fleet` view — open this to understand the DB |
| `data/seed.json` | Starter stations + devices (loaded if DB is empty) |
| `data/fom.db` | Local database file (**created on first run**, gitignored) |
| `scripts/device_simulator.py` | Fake device posting GPS every 5s |
| `scripts/sql_query.py` | Read-only SQL shell against `fom.db` |
| `requirements.txt` | `fastapi`, `uvicorn` |

---

## Database (SQL-friendly)

SQLite file: `data/fom.db` (WAL mode).

### Tables

1. **`stations`** — registry of hospitals / fire houses / etc.
2. **`devices`** — unique IDs + names + `station_id`
3. **`device_latest`** — **one row per device** (what the live map reads)
4. **`location_history`** — append-only GPS trail for SQL / replay

View: **`v_fleet`** — devices joined to station + latest GPS.

### Why this split (5-second posts)

Raw math at one fix / 5 seconds:

| Fleet | Rows / day | Rows / 48h |
|-------|------------|------------|
| 1 device | ~17k | ~34k |
| 20 devices | ~346k | ~690k |
| 50 devices | ~864k | ~1.7M |

Backend rules:

1. Every POST **upserts** `device_latest` (live path stays tiny).
2. Every POST **may append** `location_history` (skipped if barely moved / too soon — parked dedupe).
3. Background **prune** deletes history older than **48 hours** (default).
4. Main app never scans full history for the map — only `/api/fleet` / `device_latest`.

| Env var | Default | Meaning |
|---------|---------|---------|
| `FOM_HISTORY_RETENTION_HOURS` | `48` | Drop older history |
| `FOM_DEDUP_METERS` | `3` | Min move to keep a history row |
| `FOM_DEDUP_SECONDS` | `4` | Min gap when almost still |

On AWS later: keep this API; swap history storage to **Postgres + TimescaleDB**.

### Seeded devices (from `data/seed.json`)

| Device ID | Name | Station |
|-----------|------|---------|
| `1001` | Truck 1 | Brea Station 1 |
| `1002` | Truck 2 | Brea Station 1 |
| `2001` | Medic 3 | Brea Station 3 |
| `3001` | Ambulance 7 | UCI Health Placentia-Linda |

---

## Run on any machine

### 1. Server

```bash
cd FOM
python3 -m pip install -r requirements.txt
python3 server.py
```

- API base: http://127.0.0.1:8787  
- Auto-creates `data/fom.db` and seeds stations/devices if empty.

### 2. Simulate a live device (second terminal)

```bash
python3 scripts/device_simulator.py --device-id 1001 --name "Truck 1" --every 5
```

### 3. Quick checks

```bash
curl -s http://127.0.0.1:8787/api/health
curl -s http://127.0.0.1:8787/api/fleet
curl -s http://127.0.0.1:8787/api/db/stats
```

POST one GPS fix by hand:

```bash
curl -X POST http://127.0.0.1:8787/api/devices/1001/location \
  -H 'Content-Type: application/json' \
  -d '{"lat":33.9271,"lon":-117.9067,"speed":12.5,"heading":90,"fix_quality":"gps"}'
```

A device is **online** if a fix arrived within the last **60 seconds**.

---

## SQL on any machine

```bash
python3 scripts/sql_query.py
# or one-shot:
python3 scripts/sql_query.py "SELECT * FROM v_fleet"
python3 scripts/sql_query.py "SELECT device_id, COUNT(*) AS fixes FROM location_history GROUP BY device_id"
python3 scripts/sql_query.py "SELECT * FROM location_history WHERE device_id = '1001' ORDER BY timestamp DESC LIMIT 20"
```

HTTP (server must be running):

```bash
curl -s -X POST http://127.0.0.1:8787/api/db/sql \
  -H 'Content-Type: application/json' \
  -d '{"sql":"SELECT * FROM v_fleet"}'
```

Or: `sqlite3 data/fom.db`

---

## API reference

| Method | Path | Who | Purpose |
|--------|------|-----|---------|
| `POST` | `/api/devices/{id}/location` | Device | Send one GPS fix |
| `GET` | `/api/fleet` | Main app | Stations + latest GPS / online |
| `GET` | `/api/devices` | Main app | List devices (`?station_id=` optional) |
| `GET` | `/api/devices/{id}` | Main app | One device |
| `GET` | `/api/devices/{id}/history` | Debug / trails | Recent history points |
| `GET` | `/api/stations` | Main app | List stations |
| `GET` | `/api/db/stats` | You | Row counts + retention settings |
| `POST` | `/api/db/sql` | You | Read-only SQL |
| `GET` | `/api/health` | Anyone | Liveness |

---

## What’s done vs next

### Done on `cursor/fom-server-scaffold-0b4c`

- [x] FastAPI server on port **8787**
- [x] Stations + named devices with unique IDs
- [x] GPS ingest endpoint
- [x] SQLite schema: registry / latest / history
- [x] Retention prune + parked-vehicle history dedupe
- [x] Fleet snapshot for Project SLOC (`/api/fleet`)
- [x] SQL CLI + read-only SQL API
- [x] Device simulator (~5s cadence)
- [x] Seed data (Brea / Placentia examples)

### Next (when ready)

- [ ] Wire Project SLOC to poll `/api/fleet` instead of only its local `state.json`
- [ ] MQTT ingest from real Pi / cellular devices (Soracom Beam)
- [ ] Postgres + PostGIS / Timescale on cloud (Hetzner → AWS)
- [ ] Auth between devices, FOM, and the main app

---

## Git habit (keep machines in sync)

1. Work on `cursor/fom-server-scaffold-0b4c` (or a new `cursor/...-0b4c` branch).
2. Commit with a clear message.
3. `git push -u origin <branch>`.
4. On the other computer: `git fetch` + `git checkout` / `git pull` that branch.
5. Do **not** commit `data/fom.db` — it is local runtime data (see `.gitignore`).

Open PR: https://github.com/itscarlosfaria/FOM/pull/2
