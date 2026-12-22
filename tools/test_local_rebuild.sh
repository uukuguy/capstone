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
case "$3" in
  rev-parse) printf '%s\n' 0123456789012345678901234567890123456789 ;;
  status) printf '%s' "${CAPSTONE_TEST_BACKEND_DIRTY:-}" ;;
esac
SH
cat > "$scratch/bin/node" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$CAPSTONE_TEST_CALLS"
exit "${CAPSTONE_TEST_BADGE_EXIT:-0}"
SH
chmod +x "$scratch/bin/node"
cat > "$scratch/bin/curl" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$CAPSTONE_TEST_CALLS"
case "$*" in
  *'/__capstone-build') printf '{"environment":"%s"}\n' "${CAPSTONE_TEST_APP_ENVIRONMENT:-local-dev}" ;;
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
PATH="$scratch/bin:$PATH" "$repo_root/deploy/rebuild_local.sh" > "$scratch/output"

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

echo 'local-rebuild: ok'
