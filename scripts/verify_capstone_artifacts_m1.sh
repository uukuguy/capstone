#!/usr/bin/env bash
set -euo pipefail

if [ -x "packages/capstone-agent/.venv/bin/pytest" ]; then
  PYTEST_BIN="packages/capstone-agent/.venv/bin/pytest"
elif [ -x "/Users/sujiangwen/sandbox/SGAI/capstone/packages/capstone-agent/.venv/bin/pytest" ]; then
  PYTEST_BIN="/Users/sujiangwen/sandbox/SGAI/capstone/packages/capstone-agent/.venv/bin/pytest"
else
  PYTEST_BIN="python3 -m pytest"
fi

echo "[1/5] Upstream manifest & WASM check..."
node --test services/capstone-artifacts/scripts/verify-upstream.test.mjs

echo "[2/5] Plugin RBAC & zero-egress guard tests..."
node --test services/capstone-artifacts/capstone-plugin/capstone-auth-plugin.test.mjs

echo "[3/5] Pure-IP isolation, CSP & embed shell tests..."
node --test services/capstone-artifacts/capstone-host/test/isolation.test.ts

echo "[4/5] Agent ArtifactStore, HTTP RBAC & canary compatibility..."
PYTHONPATH=packages/capstone-agent/src:. $PYTEST_BIN \
  packages/capstone-agent/tests/test_artifacts_store.py \
  packages/capstone-agent/tests/test_artifacts_http.py \
  tools/tests/test_artifacts_ci_scope.py -q
python3 deploy/canary_compatibility_guard.py

echo "[5/5] App coexistence tab, lazy-loading & typecheck..."
npm --prefix packages/capstone-app test -- ArtifactStudioWorkspace.test.tsx ThreadProductsWorkspace.test.tsx
npm --prefix packages/capstone-app run check

echo "M1_GATE_OK"
