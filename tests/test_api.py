import sqlite3

from fastapi.testclient import TestClient

from app.main import create_app


ADMIN = {"Authorization": "Bearer pytest-admin"}


def client_for(tmp_path, monkeypatch, token="pytest-admin"):
    monkeypatch.setenv("FOM_DB", str(tmp_path / "fom.sqlite"))
    if token is None:
        monkeypatch.delenv("FOM_ADMIN_TOKEN", raising=False)
    else:
        monkeypatch.setenv("FOM_ADMIN_TOKEN", token)
    return TestClient(create_app())


def create_key(client, name="Ada"):
    response = client.post("/admin/keys", headers=ADMIN, json={"name": name})
    assert response.status_code == 201
    return response.json()


def point(device_id="unit-1", timestamp="2026-12-11T06:00:00Z", lat=33.91, lon=-117.88):
    return {
        "device_id": device_id,
        "timestamp": timestamp,
        "lat": lat,
        "lon": lon,
        "speed": 12.5,
        "heading": 90,
        "fix_quality": 1,
    }


def test_health_needs_no_key(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    assert client.get("/health").json() == {"ok": True}


def test_create_key_shows_secret_once_and_list_hides_it(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    created = create_key(client, "  Ada   Lovelace  ")
    assert created["name"] == "Ada Lovelace"
    assert created["key"].startswith("fom_")
    assert created["key_hint"] == created["key"][:12]

    listed = client.get("/admin/keys", headers=ADMIN).json()["keys"]
    assert len(listed) == 1
    assert listed[0]["id"] == created["id"]
    assert "key" not in listed[0]
    assert "key_hash" not in listed[0]

    stored = sqlite3.connect(tmp_path / "fom.sqlite").execute(
        "SELECT key_hash FROM api_keys"
    ).fetchone()[0]
    assert created["key"] not in (tmp_path / "fom.sqlite").read_bytes().decode("utf-8", "ignore")
    assert stored != created["key"]


def test_admin_token_is_required(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    missing = client.post("/admin/keys", json={"name": "Ada"})
    assert missing.status_code == 401
    wrong = client.post(
        "/admin/keys",
        headers={"Authorization": "Bearer someone-else"},
        json={"name": "Ada"},
    )
    assert wrong.status_code == 401


def test_admin_routes_fail_when_token_is_unset(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch, token=None)
    response = client.post("/admin/keys", headers=ADMIN, json={"name": "Ada"})
    assert response.status_code == 503


def test_key_posts_and_reads_only_its_own_devices(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    ada = create_key(client, "Ada")
    ben = create_key(client, "Ben")

    posted = client.post(
        "/v1/locations",
        headers={"Authorization": f"Bearer {ada['key']}"},
        json=point(),
    )
    assert posted.status_code == 201
    body = posted.json()
    assert body["device_id"] == "unit-1"
    assert body["timestamp"] == "2026-12-11T06:00:00.000000Z"
    assert "received_at" in body

    ada_latest = client.get(
        "/v1/locations/latest",
        headers={"Authorization": f"Bearer {ada['key']}"},
    )
    assert ada_latest.status_code == 200
    assert [row["device_id"] for row in ada_latest.json()["locations"]] == ["unit-1"]

    ben_latest = client.get(
        "/v1/locations/latest",
        headers={"Authorization": f"Bearer {ben['key']}"},
    )
    assert ben_latest.json() == {"locations": []}


def test_latest_keeps_the_newest_device_time(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    ada = create_key(client)
    headers = {"Authorization": f"Bearer {ada['key']}"}
    client.post("/v1/locations", headers=headers, json=point(timestamp="2026-12-11T06:05:00Z", lat=1))
    client.post("/v1/locations", headers=headers, json=point(timestamp="2026-12-11T06:01:00Z", lat=2))
    client.post(
        "/v1/locations",
        headers=headers,
        json=point(device_id="unit-2", timestamp="2026-12-11T06:02:00Z", lat=3),
    )

    latest = client.get("/v1/locations/latest", headers=headers).json()["locations"]
    by_device = {row["device_id"]: row for row in latest}
    assert by_device["unit-1"]["lat"] == 1
    assert by_device["unit-1"]["timestamp"] == "2026-12-11T06:05:00.000000Z"
    assert by_device["unit-2"]["lat"] == 3


def test_revoked_key_is_rejected(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    ada = create_key(client)
    revoked = client.post(f"/admin/keys/{ada['id']}/revoke", headers=ADMIN)
    assert revoked.status_code == 200
    assert revoked.json()["revoked_at"] is not None

    denied = client.post(
        "/v1/locations",
        headers={"Authorization": f"Bearer {ada['key']}"},
        json=point(),
    )
    assert denied.status_code == 401
    assert client.get(
        "/v1/locations/latest",
        headers={"Authorization": f"Bearer {ada['key']}"},
    ).status_code == 401


def test_missing_and_bad_locations_are_rejected(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    ada = create_key(client)
    headers = {"Authorization": f"Bearer {ada['key']}"}

    assert client.post("/v1/locations", json=point()).status_code == 401
    assert client.post("/v1/locations", headers=headers, json={"device_id": "unit-1"}).status_code == 422

    naive = point(timestamp="2026-12-11T06:00:00")
    assert client.post("/v1/locations", headers=headers, json=naive).status_code == 422

    impossible = point()
    impossible["lat"] = 120
    assert client.post("/v1/locations", headers=headers, json=impossible).status_code == 422


def test_unknown_revoke_returns_404(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    response = client.post("/admin/keys/does-not-exist/revoke", headers=ADMIN)
    assert response.status_code == 404
