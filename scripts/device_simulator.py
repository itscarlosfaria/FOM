#!/usr/bin/env python3
"""Simulate a FOM device sending GPS updates to the server.

Usage:
  python3 scripts/device_simulator.py
  python3 scripts/device_simulator.py --device-id 1001 --name "Truck 1"
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

DEFAULT_URL = "http://127.0.0.1:8787"
# Near Brea Station 1
HOME_LAT = 33.9271765
HOME_LNG = -117.9067385


def post_location(base_url: str, device_id: str, lat: float, lon: float) -> dict:
    payload = {
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "lat": round(lat, 6),
        "lon": round(lon, 6),
        "speed": round(random.uniform(0, 45), 1),
        "heading": round(random.uniform(0, 359), 1),
        "fix_quality": "gps",
    }
    raw = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        f"{base_url}/api/devices/{device_id}/location",
        data=raw,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Simulate a FOM GPS device")
    parser.add_argument("--base-url", default=DEFAULT_URL)
    parser.add_argument("--device-id", default="1001", help="Unique device ID")
    parser.add_argument("--name", default="Truck 1", help="Friendly label for logs")
    parser.add_argument("--every", type=float, default=2.0, help="Seconds between fixes")
    args = parser.parse_args()

    lat, lon = HOME_LAT, HOME_LNG
    print(f"Simulating {args.name} (id={args.device_id}) -> {args.base_url}")
    print("Press Ctrl+C to stop.")

    try:
        while True:
            lat += random.uniform(-0.0004, 0.0004)
            lon += random.uniform(-0.0004, 0.0004)
            try:
                result = post_location(args.base_url, args.device_id, lat, lon)
                print(
                    f"[TX] {args.name} id={args.device_id} "
                    f"gps=({lat:.6f}, {lon:.6f}) ok={result.get('ok')}"
                )
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", errors="replace")
                print(f"[ERR] HTTP {exc.code}: {body}", file=sys.stderr)
            except urllib.error.URLError as exc:
                print(f"[ERR] {exc.reason} — is the FOM server running?", file=sys.stderr)
            time.sleep(args.every)
    except KeyboardInterrupt:
        print("\nStopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
