"""Idempotently migrate general-pi SQLite gateway map and session calls into PostgreSQL."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from capstone_agent.gateway_map_pg import PostgresGatewayMapStore


def migrate_gateway_sqlite(
    dsn: str,
    *,
    sqlite_map: Path | None = None,
    sqlite_calls: Path | None = None,
) -> dict[str, object]:
    if not dsn:
        raise ValueError('PostgreSQL DSN is required (--dsn or DATABASE_URL)')
    if sqlite_map is None and sqlite_calls is None:
        raise ValueError('Specify at least one of --sqlite-map or --sqlite-calls')

    store = PostgresGatewayMapStore(dsn)
    store.initialize()

    summary: dict[str, object] = {'schema': 'capstone-gateway-map-migration/1'}
    if sqlite_map is not None:
        summary['gateway_map'] = store.import_sqlite_map(sqlite_map)
    if sqlite_calls is not None:
        summary['session_calls'] = store.import_sqlite_session_calls(sqlite_calls)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dsn', default=os.environ.get('DATABASE_URL', ''))
    parser.add_argument('--sqlite-map', type=Path, default=None)
    parser.add_argument('--sqlite-calls', type=Path, default=None)
    args = parser.parse_args()
    receipt = migrate_gateway_sqlite(
        args.dsn,
        sqlite_map=args.sqlite_map,
        sqlite_calls=args.sqlite_calls,
    )
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
