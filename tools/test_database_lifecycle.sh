#!/usr/bin/env bash
set -euo pipefail
: "${CAPSTONE_TEST_DATABASE_URL:?A disposable PostgreSQL database is required}"
uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_session_title_backfill.py
uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/{test_database_connect,test_thread_postgres,test_thread_work_execution,test_host_ledger,test_mission_origin}.py packages/capstone-control/tests/test_missions.py
