#!/usr/bin/env bash
set -euo pipefail
: "${CAPSTONE_TEST_DATABASE_URL:?A disposable PostgreSQL database is required}"
uv run --project packages/grid-simulator python -m pytest -q packages/grid-simulator/tests/test_context_scope.py packages/grid-simulator/tests/test_contexts.py
uv run --project packages/pandapower-application python -m pytest -q packages/capability-agent-kernel/tests/application/test_turns.py packages/pandapower-domain-pack/tests/test_answer_policy.py packages/pandapower-domain-pack/tests/test_tool_service.py
uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_main_chain_context.py
uv run --project packages/pandapower-application python -m pytest -q packages/pandapower-application/tests/test_domain_execution_lifecycle.py packages/pandapower-application/tests/analysis/test_turns.py
