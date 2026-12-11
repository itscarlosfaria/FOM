# FOM

**Fleet Operations Manager** — this is where the server lives.

FOM collects live GPS from field devices and serves it to the main app ([Project SLOC](https://github.com/itscarlosfaria/ProjectSLOC)). Data is managed here before moving to another platform such as **AWS**.

```
Devices (GPS ~every 5s) ──POST──► FOM ──GET /api/fleet──► Project SLOC
```

## Quick start

```bash
git clone https://github.com/itscarlosfaria/FOM.git
cd FOM
git checkout cursor/fom-server-scaffold-0b4c
python3 -m pip install -r requirements.txt
python3 server.py
```

Server: http://127.0.0.1:8787

Simulate a device:

```bash
python3 scripts/device_simulator.py --device-id 1001 --name "Truck 1" --every 5
```

## Switching computers / full updates

See **[HANDOFF.md](HANDOFF.md)** for the active branch, database layout, SQL usage, API list, and done-vs-next checklist.
