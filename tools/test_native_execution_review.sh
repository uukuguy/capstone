#!/usr/bin/env bash
set -euo pipefail
: "${CAPSTONE_TEST_DATABASE_URL:?A disposable PostgreSQL database is required}"
make install-pi
uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/{test_delegated_runtime,test_general_pi_executor,test_general_pi_native,test_general_pi_server,test_thread_resources,test_thread_http_api}.py
node --test packages/capstone-agent/tests/fixtures/tool-composition.test.mjs
