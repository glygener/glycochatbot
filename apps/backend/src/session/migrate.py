"""Bring the database schema up to date.

    python -m session.migrate           apply every missing update
    python -m session.migrate --check   change nothing; exit code 3 if updates are missing
"""

import argparse
import logging
import sys

import pg8000.dbapi

from session.db import connect_direct
from session.migrations import LATEST, MIGRATIONS, apply_migrations, current_version

PENDING = 3


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="only report what is missing")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    # Long timeout: counting tokens of many old messages can keep a statement waiting.
    def connect():
        return connect_direct(timeout=600)

    try:
        with connect() as conn:
            version = current_version(conn)
    except pg8000.dbapi.DatabaseError as exc:
        # 28P01 wrong password, 28000 unknown user
        if exc.args and isinstance(exc.args[0], dict) and exc.args[0].get("C") in ("28P01", "28000"):
            print("The database does not accept the login of .env. If it was made with another one,"
                  " run scripts/set_db_login.sh.", file=sys.stderr)
            return 1
        raise
    print(f"Database schema version {version}, app needs {LATEST}.")
    if version > LATEST:
        print("The database is newer than this app; nothing was changed.", file=sys.stderr)
        return 1
    if args.check:
        for number, name, _ in MIGRATIONS:
            if number > version:
                print(f"  missing {number:03d}: {name}")
        return PENDING if version < LATEST else 0
    done = apply_migrations(connect)
    print(f"Applied {len(done)} update(s)." if done else "Already up to date.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
