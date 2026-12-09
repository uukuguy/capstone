#!/usr/bin/env bash
set -euo pipefail
: "${CAPSTONE_TEST_DATABASE_URL:?A disposable PostgreSQL database is required}"
make install-pi
uv run --project packages/pandapower-application pyright \
  packages/capstone-agent/src/capstone_agent/failure_delivery.py \
  packages/capstone-agent/src/capstone_agent/general_pi_executor.py \
  packages/capstone-agent/src/capstone_agent/general_pi_server.py \
  packages/capstone-agent/src/capstone_agent/delegated_runtime.py \
  packages/capstone-agent/src/capstone_agent/harness.py
uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/{test_attempt_failure_delivery,test_delegated_runtime,test_general_pi_executor,test_general_pi_native,test_general_pi_server,test_native_owned_execution,test_thread_resources,test_thread_http_api}.py
node --test packages/capstone-agent/tests/fixtures/tool-composition.test.mjs
