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
Devices (GPS) ──POST──► FOM server ──GET /api/fleet──► Project SLOC
                              │
                              └── later: transfer / host on AWS
```

## Data model

- **Station** — `id`, `name`, `kind` (`hospital`, `fire`, …), optional place + coords
- **Device** — unique `id` (number as string), shared `name` (`Truck 1`), `station_id`
- **Location** — `device_id`, UTC `timestamp`, `lat`, `lon`, optional `speed`, `heading`, `fix_quality`

Seed examples live in `data/seed.json` (Brea / Placentia stations and a few units).

## Run locally

```bash
python3 -m pip install -r requirements.txt
python3 server.py
```

Server: http://127.0.0.1:8787

Simulate a device (second terminal):

```bash
python3 scripts/device_simulator.py --device-id 1001 --name "Truck 1"
```

## API (for devices and the main app)

| Method | Path | Who | Purpose |
|--------|------|-----|---------|
| `POST` | `/api/devices/{id}/location` | Device | Send one GPS fix |
| `GET` | `/api/fleet` | Main app | Stations + devices with latest GPS / online flag |
| `GET` | `/api/devices` | Main app | List devices (optional `?station_id=`) |
| `GET` | `/api/devices/{id}` | Main app | One device |
| `GET` | `/api/stations` | Main app | List stations |
| `GET` | `/api/health` | Anyone | Liveness |

Example device uplink:

```bash
curl -X POST http://127.0.0.1:8787/api/devices/1001/location \
  -H 'Content-Type: application/json' \
  -d '{"lat":33.9271,"lon":-117.9067,"speed":12.5,"heading":90,"fix_quality":"gps"}'
```

A device is marked **online** if a fix arrived within the last 60 seconds.

## Status

Local scaffold: SQLite on disk (`data/fom.db`), FastAPI HTTP ingest, fleet read API for Project SLOC. Next steps toward production: MQTT ingest, Postgres/PostGIS, then AWS (or Hetzner) hosting.
