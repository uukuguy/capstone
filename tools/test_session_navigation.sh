#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
PYTHONPATH=. uv run --project packages/pandapower-application python -m pytest tools/tests/test_ci_session_navigation.py -q
uv run --project packages/capstone-agent python -m pytest packages/capstone-agent/tests/test_attempt_records.py \
  packages/capstone-agent/tests/test_thread_postgres.py -k 'conversation_view_pages or conversation_cursor' -q
npm run check --prefix packages/capstone-app
npm test --prefix packages/capstone-app -- \
  src/SessionNavigation.test.tsx src/SessionCleanup.test.tsx \
  src/WorkspaceSessionEntry.test.tsx src/workspaceSessionCache.test.tsx \
  src/durableSessionPins.test.ts src/sessionPinsPersistence.test.ts \
  src/ThreadWorkEntry.test.tsx src/ThreadWorkExecution.test.tsx \
  src/ThreadLiveEntry.test.tsx src/ThreadWorkspace.test.tsx \
  src/WorkspaceConnectionStatus.test.tsx src/ControlGoals.test.tsx \
  src/threadProjectionStore.test.ts src/CapstoneAssistantThread.test.tsx src/ProcessCallTrace.test.tsx \
  src/threadClient.test.ts src/threadHttpTransport.test.ts
git diff --check
