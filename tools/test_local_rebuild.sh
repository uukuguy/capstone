#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT
mkdir -p "$scratch/bin"
: > "$scratch/local.env"

cat > "$scratch/bin/docker" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$CAPSTONE_TEST_CALLS"
case "$*" in
  *' config --format json') printf '{"services":{"general-pi":{"volumes":[{"type":"bind","source":"%s","target":"/run/capstone-private/resource-policy","read_only":true}]}}}\n' "$CAPSTONE_TEST_POLICY_DIR" ;;
  *' build api '*) printf 'backend revision %s\n' "${CAPSTONE_SOURCE_REVISION:-missing}" >> "$CAPSTONE_TEST_CALLS" ;;
  *' port api 8766') printf '127.0.0.1:8767\n' ;;
  *' ps -q api') printf 'api-container\n' ;;
  *' ps -q worker-pypsa') printf 'worker-pypsa-container\n' ;;
  *' ps -q worker-native') printf 'worker-native-container\n' ;;
  *' ps -q worker') printf 'worker-container\n' ;;
  'inspect -f {{.Image}} api-container'|'inspect -f {{.Image}} worker-container'|'inspect -f {{.Image}} worker-pypsa-container'|'inspect -f {{.Image}} worker-native-container')
    printf 'sha256:same-image\n' ;;
esac
SH
cat > "$scratch/bin/git" <<'SH'
#!/usr/bin/env bash
printf 'git %s\n' "$*" >> "$CAPSTONE_TEST_CALLS"
case "$3" in
  rev-parse) printf '%s\n' 0123456789012345678901234567890123456789 ;;
  status) printf '%s' "${CAPSTONE_TEST_BACKEND_DIRTY:-}" ;;
  worktree)
    if [ "${4:-}" = add ]; then
      mkdir -p "$6/packages/capstone-app"
      mkdir -p "$6/.git"
    fi
    ;;
  checkout|clean) ;;
esac
SH
cat > "$scratch/bin/npm" <<'SH'
#!/usr/bin/env bash
printf 'npm %s (env=%s)\n' "$*" "${CAPSTONE_LOCAL_ENV_FILE:-}" >> "$CAPSTONE_TEST_CALLS"
: > "$CAPSTONE_TEST_APP_STARTED"
SH
cat > "$scratch/bin/lsof" <<'SH'
#!/usr/bin/env bash
if [ -n "${CAPSTONE_TEST_STALE_PID:-}" ] && kill -0 "$CAPSTONE_TEST_STALE_PID" 2>/dev/null; then
  printf '%s\n' "$CAPSTONE_TEST_STALE_PID"
fi
exit 0
SH
export CAPSTONE_TEST_REAL_PS="$(command -v ps)"
cat > "$scratch/bin/ps" <<'SH'
#!/usr/bin/env bash
if [ -n "${CAPSTONE_TEST_STALE_PID:-}" ] && [ "${2:-}" = "$CAPSTONE_TEST_STALE_PID" ]; then
  case "$*" in
    *command=*) printf 'node /stale/worktree/packages/capstone-app/node_modules/.bin/vite --port 5174\n'; exit 0 ;;
    *ppid=*) printf '1\n'; exit 0 ;;
  esac
fi
exec "$CAPSTONE_TEST_REAL_PS" "$@"
SH
cat > "$scratch/bin/node" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$CAPSTONE_TEST_CALLS"
exit "${CAPSTONE_TEST_BADGE_EXIT:-0}"
SH
chmod +x "$scratch/bin/node" "$scratch/bin/npm" "$scratch/bin/lsof" "$scratch/bin/ps"
cat > "$scratch/bin/curl" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$CAPSTONE_TEST_CALLS"
case "$*" in
  *'/__capstone-build')
    if [ -n "${CAPSTONE_TEST_STALE_PID:-}" ] && [ ! -f "$CAPSTONE_TEST_APP_STARTED" ]; then
      printf '{"environment":"local-dev","repositoryRevision":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","dirty":false}\n'
    else
      printf '{"environment":"%s","repositoryRevision":"0123456789012345678901234567890123456789","dirty":false}\n' "${CAPSTONE_TEST_APP_ENVIRONMENT:-local-dev}"
    fi
    ;;
  *'127.0.0.1:5174/')
    if [ -n "${CAPSTONE_TEST_STALE_PID:-}" ] && [ ! -f "$CAPSTONE_TEST_APP_STARTED" ]; then
      if kill -0 "$CAPSTONE_TEST_STALE_PID" 2>/dev/null; then
        exit 0
      fi
      exit 7
    fi
    exit 0
    ;;
esac
SH
# This is a shell orchestration test. Model digest checks have their own
# Authority tests; do not require a developer's installed model library here.
cat > "$scratch/bin/uv" <<'SH'
#!/usr/bin/env bash
printf 'uv %s\n' "$*" >> "$CAPSTONE_TEST_CALLS"
case "$*" in
  *preserve_local_runtime.py*) exit "${CAPSTONE_TEST_PRESERVE_EXIT:-0}" ;;
esac
cat > "$CAPSTONE_TEST_STAGE_SCRIPT"
exit "${CAPSTONE_TEST_STAGE_EXIT:-0}"
SH
# Source packaging has its own verification. This test checks the rebuild
# sequence on CI, where the local data-gateway release is absent.
export CAPSTONE_TEST_REAL_PYTHON="$(command -v python3)"
cat > "$scratch/bin/python3" <<'SH'
#!/usr/bin/env bash
case "$1" in
  */package_debug_sources.py)
    printf '%s\n' "$*" >> "$CAPSTONE_TEST_CALLS"
    exit 0 ;;
esac
exec "$CAPSTONE_TEST_REAL_PYTHON" "$@"
SH
chmod +x "$scratch/bin/docker" "$scratch/bin/curl" "$scratch/bin/uv" "$scratch/bin/python3" "$scratch/bin/git"

export CAPSTONE_TEST_CALLS="$scratch/calls"
export CAPSTONE_TEST_STAGE_SCRIPT="$scratch/stage.py"
export CAPSTONE_TEST_POLICY_DIR="$scratch/policy"
export CAPSTONE_LOCAL_ENV_FILE="$scratch/local.env"
export CAPSTONE_LOCAL_APP_STATE_DIR="$scratch/app-state"
export CAPSTONE_TEST_APP_STARTED="$scratch/app-started"
mkdir -p "$CAPSTONE_LOCAL_APP_STATE_DIR"
printf '%s\n' "$CAPSTONE_LOCAL_APP_STATE_DIR/local-dev-app" > "$CAPSTONE_LOCAL_APP_STATE_DIR/app-dev.checkout"
PATH="$scratch/bin:$PATH" "$repo_root/deploy/rebuild_local.sh" > "$scratch/output"

grep -Eq 'git -C .* worktree add --detach .*local-dev-app 0123456789012345678901234567890123456789' "$CAPSTONE_TEST_CALLS"
grep -Eq 'package_debug_sources.py.*--output .*local-debug-sources' "$CAPSTONE_TEST_CALLS"
grep -Eq -- '--env-file .* config --quiet' "$CAPSTONE_TEST_CALLS"
grep -Eq -- '--env-file .* build api' "$CAPSTONE_TEST_CALLS"
grep -Fxq 'backend revision 0123456789012345678901234567890123456789' "$CAPSTONE_TEST_CALLS"
grep -Eq -- '--env-file .* up --no-build --force-recreate --wait -d' "$CAPSTONE_TEST_CALLS"
grep -Eq -- 'http://127.0.0.1:8767/health/ready' "$CAPSTONE_TEST_CALLS"
grep -Eq 'App:.*http://.*:5174/' "$scratch/output"
grep -Eq 'uv run --project .*packages/pypsa-agent python - ' "$CAPSTONE_TEST_CALLS"
grep -Eq 'verified_asset_path\(entry.catalog_id, root=source\)' "$CAPSTONE_TEST_STAGE_SCRIPT"
grep -Eq '/__capstone-build' "$CAPSTONE_TEST_CALLS"
grep -Eq 'preserve_local_runtime.py' "$CAPSTONE_TEST_CALLS"
grep -Fq 'verify_app_version.cjs local-dev http://127.0.0.1:5174/ 0123456789012345678901234567890123456789' "$CAPSTONE_TEST_CALLS"

if CAPSTONE_TEST_BADGE_EXIT=1 PATH="$scratch/bin:$PATH" "$repo_root/deploy/rebuild_local.sh" > "$scratch/output" 2>&1; then
  echo 'local rebuild accepted the wrong visible revision' >&2
  exit 1
fi
grep -Fq 'The App does not show the verified source revision' "$scratch/output"
! grep -Fq 'Local deployment is ready' "$scratch/output"

# A failed preservation must retain the old containers.
: > "$CAPSTONE_TEST_CALLS"
if CAPSTONE_TEST_PRESERVE_EXIT=1 PATH="$scratch/bin:$PATH" "$repo_root/deploy/rebuild_local.sh" > "$scratch/output" 2>&1; then
  echo 'local rebuild replaced containers after preservation failed' >&2
  exit 1
fi
if grep -Eq 'up --no-build' "$CAPSTONE_TEST_CALLS"; then
  echo 'local rebuild continued after preservation failed' >&2
  exit 1
fi

# Skipping the App does not require or probe its metadata.
: > "$CAPSTONE_TEST_CALLS"
CAPSTONE_TEST_BACKEND_DIRTY=' M Dockerfile' CAPSTONE_START_APP=0 PATH="$scratch/bin:$PATH" "$repo_root/deploy/rebuild_local.sh" > "$scratch/output"
grep -Fxq 'backend revision development' "$CAPSTONE_TEST_CALLS"
if grep -Eq '/__capstone-build' "$CAPSTONE_TEST_CALLS"; then
  echo 'local rebuild probed an App that was explicitly skipped' >&2
  exit 1
fi

CAPSTONE_APP_ENVIRONMENT=local-demo CAPSTONE_TEST_APP_ENVIRONMENT=local-demo PATH="$scratch/bin:$PATH" "$repo_root/deploy/rebuild_local.sh" > "$scratch/output"
if CAPSTONE_APP_ENVIRONMENT=local-demo PATH="$scratch/bin:$PATH" "$repo_root/deploy/rebuild_local.sh" > "$scratch/output" 2>&1; then
  echo 'local rebuild reused an App from another environment' >&2
  exit 1
fi
grep -Eq 'App environment differs' "$scratch/output"
: > "$CAPSTONE_TEST_CALLS"
if CAPSTONE_APP_ENVIRONMENT=cloud-demo PATH="$scratch/bin:$PATH" "$repo_root/deploy/rebuild_local.sh" > "$scratch/output" 2>&1; then
  echo 'local rebuild accepted a cloud environment label' >&2
  exit 1
fi
if grep -Eq 'build api|up --no-build' "$CAPSTONE_TEST_CALLS"; then
  echo 'local rebuild changed containers before rejecting its environment' >&2
  exit 1
fi

# A staging failure must stop the rebuild before Compose validates or builds.
: > "$CAPSTONE_TEST_CALLS"
if CAPSTONE_TEST_STAGE_EXIT=1 PATH="$scratch/bin:$PATH" "$repo_root/deploy/rebuild_local.sh" > "$scratch/output" 2>&1; then
  echo 'local rebuild accepted a failed model library check' >&2
  exit 1
fi
grep -Eq 'local PyPSA model library is missing or invalid' "$scratch/output"
if grep -Eq 'config --quiet|build api|up --no-build' "$CAPSTONE_TEST_CALLS"; then
  echo 'local rebuild continued after a failed model library check' >&2
  exit 1
fi

# A stale Vite process reporting an older revision is automatically replaced with the pinned checkout.
: > "$CAPSTONE_TEST_CALLS"
rm -f "$CAPSTONE_TEST_APP_STARTED"
sleep 60 &
stale_pid=$!
trap 'kill "$stale_pid" 2>/dev/null || true; rm -rf "$scratch"' EXIT
CAPSTONE_TEST_STALE_PID="$stale_pid" PATH="$scratch/bin:$PATH" "$repo_root/deploy/rebuild_local.sh" > "$scratch/output"
if kill -0 "$stale_pid" 2>/dev/null; then
  echo 'local rebuild did not terminate the stale Vite process' >&2
  exit 1
fi
grep -Eq 'Replacing stale local-dev Vite process with verified checkout' "$scratch/output"
grep -Eq "npm run dev --prefix .*local-dev-app/packages/capstone-app .*\\(env=$scratch/local.env\\)" "$CAPSTONE_TEST_CALLS"
grep -Eq 'App:.*restarted by rebuild' "$scratch/output"

# CAPSTONE_APP_LIVE=1 opts out of the pinned checkout and restarts Vite from the live repo.
: > "$CAPSTONE_TEST_CALLS"
rm -f "$CAPSTONE_TEST_APP_STARTED"
sleep 60 &
live_stale_pid=$!
trap 'kill "$stale_pid" "$live_stale_pid" 2>/dev/null || true; rm -rf "$scratch"' EXIT
CAPSTONE_APP_LIVE=1 CAPSTONE_TEST_STALE_PID="$live_stale_pid" PATH="$scratch/bin:$PATH" "$repo_root/deploy/rebuild_local.sh" > "$scratch/output"
if grep -Eq 'worktree add' "$CAPSTONE_TEST_CALLS"; then
  echo 'CAPSTONE_APP_LIVE=1 should not create a pinned worktree' >&2
  exit 1
fi
grep -Fq "npm run dev --prefix $repo_root/packages/capstone-app" "$CAPSTONE_TEST_CALLS"
[ "$(cat "$CAPSTONE_LOCAL_APP_STATE_DIR/app-dev.checkout")" = "$repo_root" ]

echo 'local-rebuild: ok'
