#!/usr/bin/env python3
"""Create a CRM user.

  python scripts/create_crm_user.py --email you@example.com --password '...' --role admin
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

from db.store import SessionStore
from db.url import resolve_database_url


async def _main(email: str, password: str, role: str) -> None:
    load_dotenv()
    database_url = resolve_database_url()
    if not database_url:
        raise SystemExit("DATABASE_URL or POSTGRES_* is required")
    store = await SessionStore.create(database_url)
    try:
        user = await store.create_crm_user(email=email, password=password, role=role)
        print(f"Created CRM {user.role} {user.email} ({user.id})")
    finally:
        await store.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Create a CRM user")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--role", choices=("admin", "manager"), default="admin")
    args = parser.parse_args(argv)
    asyncio.run(_main(args.email, args.password, args.role))


if __name__ == "__main__":
    main()
