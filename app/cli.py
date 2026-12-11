"""Local commands for the machine that holds the database.

    python -m app.cli create-key "Ada"
    python -m app.cli list
    python -m app.cli revoke <id>
"""

import argparse
import sys

from app.db import create_key, db_path, init_db, list_keys, revoke_key


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)

    create = commands.add_parser("create-key", help="Create an API key and print it once")
    create.add_argument("name", help="Who this key is for")

    commands.add_parser("list", help="List keys without their secrets")

    revoke = commands.add_parser("revoke", help="Revoke a key by id")
    revoke.add_argument("key_id")

    args = parser.parse_args(argv)
    path = db_path()
    init_db(path)

    if args.command == "create-key":
        name = " ".join(args.name.split())
        if not name:
            print("name is required", file=sys.stderr)
            return 1
        record = create_key(path, name)
        print(f"Created key for {record['name']}")
        print(f"id:   {record['id']}")
        print(f"hint: {record['key_hint']}")
        print(f"key:  {record['key']}")
        print("Store this key now. It cannot be shown again.")
        return 0

    if args.command == "list":
        rows = list_keys(path)
        if not rows:
            print("No keys yet.")
            return 0
        for row in rows:
            state = "revoked" if row["revoked_at"] else "active"
            print(f"{row['id']}  {state:<7}  {row['key_hint']}  {row['name']}")
        return 0

    record = revoke_key(path, args.key_id)
    if record is None:
        print("Unknown key.", file=sys.stderr)
        return 1
    print(f"Revoked {record['id']} ({record['name']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
