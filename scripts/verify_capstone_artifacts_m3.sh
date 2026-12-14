#!/usr/bin/env bash
set -euo pipefail

if [ -x "packages/capstone-agent/.venv/bin/pytest" ]; then
  PYTEST_BIN="packages/capstone-agent/.venv/bin/pytest"
elif [ -x "/Users/sujiangwen/sandbox/SGAI/capstone/packages/capstone-agent/.venv/bin/pytest" ]; then
  PYTEST_BIN="/Users/sujiangwen/sandbox/SGAI/capstone/packages/capstone-agent/.venv/bin/pytest"
else
  PYTEST_BIN="python3 -m pytest"
fi

echo "[1/6] Upstream manifest & WASM check..."
node --test services/capstone-artifacts/scripts/verify-upstream.test.mjs

echo "[2/6] Plugin RBAC & zero-egress guard tests..."
node --test services/capstone-artifacts/capstone-plugin/capstone-auth-plugin.test.mjs

echo "[3/6] Pure-IP isolation, CSP & M2/M3 embed bridge tests..."
node --test services/capstone-artifacts/capstone-host/test/isolation.test.ts services/capstone-artifacts/capstone-host/test/importer.test.ts

echo "[4/6] Agent ArtifactStore, HTTP M2/M3 routes, authoritative sources & canary compatibility..."
PYTHONPATH=packages/capstone-agent/src:. $PYTEST_BIN \
  packages/capstone-agent/tests/test_artifacts_store.py \
  packages/capstone-agent/tests/test_artifacts_http.py \
  packages/capstone-agent/tests/test_artifacts_sources.py \
  tools/tests/test_artifacts_ci_scope.py -q
python3 deploy/canary_compatibility_guard.py

echo "[5/6] Governed general-pi capstone-artifacts skill & docs link checks..."
test -f configs/runtime/general-pi/skills/capstone-artifacts/SKILL.md
python3 tools/ci_scope.py --base dev --head HEAD --check-docs

echo "[6/6] App M2/M3 studio, sources drawer, copilot scene, md image, state-B collapse & typecheck..."
npm --prefix packages/capstone-app test -- \
  ArtifactSourcesDrawer.test.tsx \
  ArtifactStudioWorkspace.test.tsx \
  ArtifactCopilotScene.test.tsx \
  ThreadProductsWorkspace.test.tsx \
  NativeArtifactsWorkspace.test.tsx \
  ProductPreviewStage.test.tsx \
  ThreadWorkspace.test.tsx \
  ThreadWorkAdapter.tabs.test.tsx
npm --prefix packages/capstone-app run check

echo "M3_GATE_OK"
