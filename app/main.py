"""HTTP API for creating keys and receiving live locations."""

import math
import re
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field, field_validator

from app import db
from app.auth import admin_token, bearer_token, secrets_match

DEVICE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}")


class KeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("name is required")
        return cleaned


class LocationIn(BaseModel):
    device_id: str
    timestamp: str
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    speed: float | None = Field(default=None, ge=0, le=200)
    heading: float | None = Field(default=None, ge=0, le=360)
    fix_quality: int | None = Field(default=None, ge=0, le=9)

    @field_validator("device_id")
    @classmethod
    def clean_device_id(cls, value: str) -> str:
        cleaned = value.strip()
        if DEVICE_ID.fullmatch(cleaned) is None:
            raise ValueError("device_id must be 1–80 letters, numbers, or . _ : -")
        return cleaned

    @field_validator("lat", "lon", "speed", "heading")
    @classmethod
    def finite_number(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("must be a finite number")
        return value

    @field_validator("timestamp")
    @classmethod
    def utc_timestamp(cls, value: str) -> str:
        text = value.strip()
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("timestamp must be ISO-8601") from exc
        if parsed.tzinfo is None:
            raise ValueError("timestamp must include a timezone")
        moment = parsed.astimezone(timezone.utc)
        return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond:06d}Z"

    @field_validator("heading")
    @classmethod
    def normalize_heading(cls, value: float | None) -> float | None:
        if value == 360:
            return 0
        return value


def create_app() -> FastAPI:
    path = db.db_path()
    db.init_db(path)
    app = FastAPI(
        title="FOM",
        version="0.1.0",
        description="Live location intake. You create an API key for a person. Their device sends points with that key, and the key can read only its own devices.",
    )
    app.state.db_path = path

    def database() -> Path:
        return app.state.db_path

    def require_admin(authorization: str | None = Header(default=None)) -> None:
        expected = admin_token()
        if not expected:
            raise HTTPException(status_code=503, detail="Admin token is not configured.")
        presented = bearer_token(authorization)
        if presented is None or not secrets_match(presented, expected):
            raise HTTPException(status_code=401, detail="Admin token required.")

    def require_key(
        authorization: str | None = Header(default=None),
        path: Path = Depends(database),
    ):
        presented = bearer_token(authorization)
        if presented is None:
            raise HTTPException(status_code=401, detail="API key required.")
        row = db.active_key(path, presented)
        if row is None:
            raise HTTPException(status_code=401, detail="Invalid API key.")
        return row

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.post("/admin/keys", status_code=201)
    def create_key(
        body: KeyCreate,
        path: Path = Depends(database),
        _: None = Depends(require_admin),
    ):
        return db.create_key(path, body.name)

    @app.get("/admin/keys")
    def list_keys(
        path: Path = Depends(database),
        _: None = Depends(require_admin),
    ):
        return {"keys": db.list_keys(path)}

    @app.post("/admin/keys/{key_id}/revoke")
    def revoke_key(
        key_id: str,
        path: Path = Depends(database),
        _: None = Depends(require_admin),
    ):
        if len(key_id) > 64:
            raise HTTPException(status_code=404, detail="Unknown key.")
        record = db.revoke_key(path, key_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Unknown key.")
        return record

    @app.post("/v1/locations", status_code=201)
    def post_location(
        body: LocationIn,
        path: Path = Depends(database),
        key=Depends(require_key),
    ):
        return db.insert_location(path, key["id"], body.model_dump())

    @app.get("/v1/locations/latest")
    def get_latest(
        path: Path = Depends(database),
        key=Depends(require_key),
    ):
        return {"locations": db.latest_locations(path, key["id"])}

    return app
