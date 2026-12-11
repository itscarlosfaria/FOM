#!/usr/bin/env python3
"""Run SQL against the FOM SQLite database.

Examples:
  python3 scripts/sql_query.py "SELECT * FROM v_fleet"
  python3 scripts/sql_query.py "SELECT device_id, COUNT(*) FROM location_history GROUP BY device_id"
  python3 scripts/sql_query.py   # opens an interactive prompt
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import db  # noqa: E402


def print_result(columns: list[str], rows: list[list]) -> None:
    if not columns:
        print("(no rows)")
        return
    widths = [len(c) for c in columns]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(str(cell)))
    header = " | ".join(c.ljust(widths[i]) for i, c in enumerate(columns))
    print(header)
    print("-+-".join("-" * w for w in widths))
    for row in rows:
        print(" | ".join(str(cell).ljust(widths[i]) for i, cell in enumerate(row)))
    print(f"\n{len(rows)} row(s)")


def run_one(sql: str) -> int:
    db.init_db()
    try:
        result = db.run_sql(sql, limit=500)
    except (ValueError, sqlite3.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print_result(result["columns"], result["rows"])
    return 0


def interactive() -> int:
    db.init_db()
    print(f"FOM SQL shell — {db.DB_PATH}")
    print("Read-only: SELECT / WITH / EXPLAIN / PRAGMA. Type quit to exit.")
    while True:
        try:
            sql = input("fom> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not sql:
            continue
        if sql.lower() in {"quit", "exit", "q"}:
            return 0
        try:
            result = db.run_sql(sql, limit=500)
            print_result(result["columns"], result["rows"])
        except (ValueError, sqlite3.Error) as exc:
            print(f"error: {exc}", file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser(description="Query the FOM SQLite database")
    parser.add_argument("sql", nargs="?", help="SQL to run (omit for interactive)")
    args = parser.parse_args()
    if args.sql:
        return run_one(args.sql)
    return interactive()


if __name__ == "__main__":
    raise SystemExit(main())
