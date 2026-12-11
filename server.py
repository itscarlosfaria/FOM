"""FOM server — collect device GPS and expose it to the main app.

Devices report location here. Project SLOC (and later AWS) read the
fleet snapshot from /api/fleet.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import db

OFFLINE_AFTER_SECONDS = 60


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title="FOM",
    description="Fleet Operations Manager — device GPS ingest and app API",
    version="0.1.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class LocationIn(BaseModel):
    """GPS packet from a device (matches SAMPLEL message format)."""

    timestamp: Optional[str] = None
    lat: float
    lon: float
    speed: Optional[float] = None
    heading: Optional[float] = None
    fix_quality: Optional[str] = Field(default=None, examples=["gps"])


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


def with_online(device: dict) -> dict:
    out = dict(device)
    last = parse_ts(device.get("last_seen"))
    if last is None:
        out["online"] = False
    else:
        age = (datetime.now(timezone.utc) - last).total_seconds()
        out["online"] = age <= OFFLINE_AFTER_SECONDS
        out["age_seconds"] = round(age, 1)
    return out


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "service": "FOM"}


@app.get("/api/stations")
def stations() -> list[dict]:
    """Stations devices belong to (hospitals, fire houses, etc.)."""
    return db.list_stations()


@app.get("/api/devices")
def devices(station_id: Optional[str] = None) -> list[dict]:
    """All devices, optionally filtered by station, with latest GPS."""
    return [with_online(d) for d in db.list_devices(station_id)]


@app.get("/api/devices/{device_id}")
def device(device_id: str) -> dict:
    found = db.get_device(device_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Unknown device.")
    return with_online(found)


@app.post("/api/devices/{device_id}/location")
def report_location(device_id: str, body: LocationIn) -> dict:
    """Device uplink: unique ID + GPS. Name/station are already registered."""
    if not db.device_exists(device_id):
        raise HTTPException(status_code=404, detail="Unknown device.")

    timestamp = body.timestamp or utc_now()
    if parse_ts(timestamp) is None:
        raise HTTPException(status_code=400, detail="Bad timestamp.")

    location_id = db.insert_location(
        device_id=device_id,
        timestamp=timestamp,
        lat=body.lat,
        lon=body.lon,
        speed=body.speed,
        heading=body.heading,
        fix_quality=body.fix_quality,
    )
    print(
        f"gps {device_id} -> ({body.lat}, {body.lon}) "
        f"speed={body.speed} heading={body.heading}"
    )
    return {"ok": True, "id": location_id, "device_id": device_id}


@app.get("/api/fleet")
def fleet() -> dict:
    """Snapshot for the main app (Project SLOC): stations + live devices."""
    device_rows = [with_online(d) for d in db.list_devices()]
    return {
        "updated_at": utc_now(),
        "stations": db.list_stations(),
        "devices": device_rows,
    }


if __name__ == "__main__":
    import uvicorn

    db.init_db()
    print("FOM server at http://127.0.0.1:8787")
    print("  POST /api/devices/{id}/location  — device GPS ingest")
    print("  GET  /api/fleet                  — main app snapshot")
    uvicorn.run(app, host="127.0.0.1", port=8787)
