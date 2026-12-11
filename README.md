# FOM

This repository is the home for the **FOM server**.

## Purpose

FOM is where application data is managed and prepared before it is transferred to another platform, such as **AWS**.

Use this repo for:

- Server application code and configuration
- Data management workflows (ingest, store, transform, validate)
- Staging and packaging data for export to cloud platforms (for example AWS)

## Status

The first ingest is live locations. You create an API key for a person. Their device sends points with that key, and the key can read only its own devices. The secret is shown once. The database stores a hash of it.

Further pipelines, and packaging this data for AWS, come after this.

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export FOM_ADMIN_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8780
```

The database file is `data/fom.sqlite`. Set `FOM_DB` to put it somewhere else.

## Create a key

On the machine that holds the database:

```bash
python -m app.cli create-key "Ada"
```

Or over HTTP, with the admin token:

```bash
curl -s -X POST http://127.0.0.1:8780/admin/keys \
  -H "Authorization: Bearer $FOM_ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name":"Ada"}'
```

The response includes `key`. Store it then. Listing keys returns the name, id, and a short hint, not the secret.

```bash
python -m app.cli list
python -m app.cli revoke <id>
```

## Send and read locations

```bash
curl -s -X POST http://127.0.0.1:8780/v1/locations \
  -H "Authorization: Bearer fom_the_key_you_created" \
  -H "Content-Type: application/json" \
  -d '{
    "device_id": "unit-1",
    "timestamp": "2026-12-11T06:00:00Z",
    "lat": 33.91688,
    "lon": -117.889,
    "speed": 12.5,
    "heading": 90,
    "fix_quality": 1
  }'
```

`timestamp` is ISO-8601 and must include a timezone. `speed`, `heading`, and `fix_quality` can be omitted.

```bash
curl -s http://127.0.0.1:8780/v1/locations/latest \
  -H "Authorization: Bearer fom_the_key_you_created"
```

That returns the newest point per device for this key. Newest means the latest device timestamp, so a delayed point does not overwrite a newer fix.

A revoked key is rejected on both routes.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```
