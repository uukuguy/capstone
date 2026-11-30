#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
: "${CAPSTONE_TEST_DATABASE_URL:?A disposable PostgreSQL database is required}"
export PYTHONPATH=.
uv run --project packages/capstone-agent pytest \
  packages/capstone-agent/tests/test_worker_interruption_products.py \
  packages/capstone-agent/tests/test_continuation_file_capacity.py \
  packages/capstone-agent/tests/test_incremental_artifacts.py \
  packages/capstone-agent/tests/test_incremental_artifact_cancellation.py \
  packages/capstone-agent/tests/test_native_artifact_projection.py \
  packages/capstone-agent/tests/test_terminal_transition.py \
  packages/capstone-agent/tests/test_thread_postgres.py \
  packages/capstone-agent/tests/test_enterprise_normal_chat.py \
  packages/capstone-agent/tests/test_enterprise_context.py \
  packages/capstone-agent/tests/test_thread_attempts.py \
  packages/capstone-agent/tests/test_attempt_lease_deadline.py \
  packages/capstone-agent/tests/test_intent_decision_persistence.py \
  packages/capstone-agent/tests/test_attempt_failure_delivery.py \
  packages/capstone-agent/tests/test_artifact_transfer_recovery.py \
  packages/capstone-agent/tests/test_harness.py \
  packages/capstone-agent/tests/test_main_chain_context.py::test_verified_native_receipt_reaches_same_work_without_text_refs \
  packages/capstone-agent/tests/test_thread_work_execution.py \
  packages/capstone-agent/tests/test_thread_worker.py \
  packages/capstone-agent/tests/test_thread_recovery_reaper.py \
  packages/capstone-agent/tests/test_instruction_queue.py \
  packages/capstone-agent/tests/test_goal_mode.py \
  packages/capstone-agent/tests/test_session_goal_plan.py \
  packages/capstone-agent/tests/test_mission_continuation.py \
  packages/capstone-agent/tests/test_mission_origin.py \
  packages/capstone-agent/tests/test_pi_delegation.py \
  packages/capstone-agent/tests/test_delegated_runtime.py \
  tools/tests/test_ci_worker_interruption.py -q
npm run check --prefix packages/capstone-app
npm test --prefix packages/capstone-app -- src/CapstoneAssistantThread.test.tsx src/ThreadWorkExecution.test.tsx src/threadWorkProtocol.test.ts
git diff --check
