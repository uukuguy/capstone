#!/usr/bin/env bash
set -Eeuo pipefail

# Rebuild and redeploy the local API/worker pair from the current checkout.
# Keep this as the single local Compose entry point so an old image cannot be
# reused accidentally after source changes.

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
compose_file="$repo_root/compose.yaml"
env_file="${CAPSTONE_LOCAL_ENV_FILE:-$repo_root/deploy/local.env}"
compose=(docker compose --env-file "$env_file" -f "$compose_file")

fail() {
  printf 'local rebuild failed: %s\n' "$1" >&2
  exit 1
}

app_environment="${CAPSTONE_APP_ENVIRONMENT:-local-dev}"
case "$app_environment" in
  local-dev|local-demo) ;;
  *) fail "App environment must be local-dev or local-demo" ;;
esac
export CAPSTONE_APP_ENVIRONMENT="$app_environment"
if [ "$app_environment" = local-dev ]; then
  compose+=(-f "$repo_root/deploy/local-model-profiles.compose.yaml")
fi
CAPSTONE_SOURCE_REVISION=development
if backend_head="$(git -C "$repo_root" rev-parse --verify HEAD)" &&
   backend_changes="$(git -C "$repo_root" status --porcelain --untracked-files=normal -- \
     Dockerfile .dockerignore packages configs validation tools scripts schemas third-party-notices deploy)" &&
   [ -z "$backend_changes" ]; then
  CAPSTONE_SOURCE_REVISION="$backend_head"
fi
export CAPSTONE_SOURCE_REVISION
export CAPSTONE_DEPLOYMENT_REVISION="$CAPSTONE_SOURCE_REVISION"
export CAPSTONE_EXECUTOR_REVISION="$CAPSTONE_SOURCE_REVISION"
if [ "$app_environment" = local-dev ]; then
  source_options=()
  if [ -n "${CAPSTONE_DEBUG_GATEWAY_RELEASE:-}" ]; then
    source_options+=(--gateway-release "$CAPSTONE_DEBUG_GATEWAY_RELEASE")
  fi
  python3 "$repo_root/deploy/package_debug_sources.py" --root "$repo_root" \
    --output "$repo_root/deploy/local-debug-sources" ${source_options[@]+"${source_options[@]}"}
  export CAPSTONE_BACKEND_BUILD_TARGET=local-debug
else
  export CAPSTONE_BACKEND_BUILD_TARGET=release
fi

# Check before dependency installation or Docker writes. Operators may set a
# different reserve for their build host; do not delete user data automatically.
min_free_gib="${CAPSTONE_LOCAL_MIN_FREE_GIB:-20}"
case "$min_free_gib" in
  ''|*[!0-9]*) fail "CAPSTONE_LOCAL_MIN_FREE_GIB must be a positive integer" ;;
esac
[ "$min_free_gib" -ge 1 ] && [ "$min_free_gib" -le 1048576 ] \
  || fail "CAPSTONE_LOCAL_MIN_FREE_GIB is outside the supported host capacity"
free_kib="$(df -Pk "$repo_root" | awk 'END {print $4}')"
[ "$free_kib" -ge "$((min_free_gib * 1024 * 1024))" ] \
  || fail "insufficient host disk space: $((free_kib / 1024 / 1024)) GiB available; ${min_free_gib} GiB required (CAPSTONE_LOCAL_MIN_FREE_GIB). No build was started."

command -v docker >/dev/null 2>&1 || fail "docker is not installed or not on PATH"
docker compose version >/dev/null 2>&1 || fail "Docker Compose is not available"
command -v curl >/dev/null 2>&1 || fail "curl is not installed or not on PATH"
command -v uv >/dev/null 2>&1 || fail "uv is not installed or not on PATH"
[ -f "$env_file" ] || fail "missing $env_file; copy deploy/local.env.example and fill local values"

model_source="${CAPSTONE_PYPSA_MODEL_LIBRARY_DIR:-$repo_root/.grid-agent/runtime/pypsa-models}"
model_stage="$repo_root/deploy/local-model-assets"
printf '%s\n' "==> Verifying and staging the local PyPSA model library"
if ! CAPSTONE_PYPSA_MODEL_LIBRARY_DIR="$model_source" uv run --project "$repo_root/packages/pypsa-agent" \
  python - "$model_source" "$model_stage" <<'PY'
from pathlib import Path
import shutil
import sys

from pypsa_model_authority.model_library import list_official_examples, verified_asset_path

source = Path(sys.argv[1])
stage = Path(sys.argv[2])
stage.mkdir(parents=True, exist_ok=True)
for entry in list_official_examples():
    source_path = verified_asset_path(entry.catalog_id, root=source)
    shutil.copy2(source_path, stage / source_path.name)
PY
then
  fail "local PyPSA model library is missing or invalid at $model_source; run make install-pypsa-models"
fi

sgai_source="${CAPSTONE_SGAI_MODEL_SOURCE_DIR:-$repo_root/.grid-agent/runtime/sgai-models}"
sgai_stage="$repo_root/deploy/local-sgai-models"
mkdir -p "$sgai_stage"
rm -f "$sgai_stage"/*.json
if [ -f "$sgai_source/manifest.json" ]; then
  printf '%s\n' "==> Verifying and staging local SGAI preset cases"
  if ! CAPSTONE_GRID_MODEL_LIBRARY_DIR="$sgai_source" uv run --no-sync --project "$repo_root/packages/grid-simulator" \
    python - "$sgai_source" "$sgai_stage" <<'PY'
from pathlib import Path
import shutil
import sys

from grid_simulator.model_catalog import load_external_model_catalog

source = Path(sys.argv[1]).resolve()
stage = Path(sys.argv[2]).resolve()
rows = load_external_model_catalog(source)
if rows:
    shutil.copy2(source / "manifest.json", stage / "manifest.json")
    for row in rows:
        asset = Path(row["asset_path"])
        shutil.copy2(asset, stage / asset.name)
    print(f"Staged {len(rows)} SGAI preset cases")
PY
  then
    fail "local SGAI preset library is invalid at $sgai_source; re-run deploy/stage_sgai_presets.py"
  fi
fi

printf '%s\n' "==> Validating local Compose configuration"
"${compose[@]}" config --quiet
"${compose[@]}" config --format json | python3 "$repo_root/deploy/prepare_resource_policy.py" --compose-config-stdin

build_options=()
build_environment=(env)
# Build containers need a container-reachable proxy, not host loopback.
# Docker's predefined proxy args do not become runtime image ENV values.
if [ -n "${CAPSTONE_LOCAL_BUILD_PROXY:-}" ]; then
  build_environment+=("HTTP_PROXY=$CAPSTONE_LOCAL_BUILD_PROXY" "HTTPS_PROXY=$CAPSTONE_LOCAL_BUILD_PROXY"
    "http_proxy=$CAPSTONE_LOCAL_BUILD_PROXY" "https_proxy=$CAPSTONE_LOCAL_BUILD_PROXY")
  build_options+=(--build-arg HTTP_PROXY --build-arg HTTPS_PROXY --build-arg http_proxy --build-arg https_proxy)
fi
build_args=(build ${build_options[@]+"${build_options[@]}"} api worker worker-pypsa worker-native objects-init)
if [ "${CAPSTONE_LOCAL_PULL:-0}" = "1" ]; then
  build_args=(build --pull ${build_options[@]+"${build_options[@]}"} api worker worker-pypsa worker-native objects-init)
fi
printf '%s\n' "==> Building API and worker from the current checkout"
"${build_environment[@]}" "${compose[@]}" "${build_args[@]}"
"${build_environment[@]}" "${compose[@]}" build ${build_options[@]+"${build_options[@]}"} general-pi

printf '%s\n' "==> Preserving local runtime records before container replacement"
uv run --project "$repo_root/packages/capstone-agent" python \
  "$repo_root/deploy/preserve_local_runtime.py" "$compose_file" "$env_file" \
  "$repo_root/.capstone-agent/runtime-migration" \
  || fail "runtime records could not be preserved; containers were not replaced"

printf '%s\n' "==> Starting dependencies and replacing API/worker containers"
"${compose[@]}" up --no-build --force-recreate --wait -d \
  postgres objects objects-init general-pi api worker worker-pypsa worker-native

api_binding="$("${compose[@]}" port api 8766 | head -n 1)"
[ -n "$api_binding" ] || fail "Compose did not publish the API port"
api_origin="http://${api_binding}"
curl -fsS "$api_origin/health/ready" >/dev/null \
  || fail "API readiness check failed at $api_origin/health/ready"

api_container="$("${compose[@]}" ps -q api)"
worker_container="$("${compose[@]}" ps -q worker)"
worker_pypsa_container="$("${compose[@]}" ps -q worker-pypsa)"
worker_native_container="$("${compose[@]}" ps -q worker-native)"
[ -n "$api_container" ] && [ -n "$worker_container" ] && [ -n "$worker_pypsa_container" ] \
  || fail "API or worker container is not running"
api_image="$(docker inspect -f '{{.Image}}' "$api_container")"
worker_image="$(docker inspect -f '{{.Image}}' "$worker_container")"
worker_pypsa_image="$(docker inspect -f '{{.Image}}' "$worker_pypsa_container")"
worker_native_image="$(docker inspect -f '{{.Image}}' "$worker_native_container")"
[ "$api_image" = "$worker_image" ] && [ "$api_image" = "$worker_pypsa_image" ] && [ "$api_image" = "$worker_native_image" ] \
  || fail "API and workers are running different image revisions"

app_host="${CAPSTONE_APP_HOST:-0.0.0.0}"
app_port="${CAPSTONE_APP_PORT:-5174}"
app_probe_origin="http://127.0.0.1:${app_port}"
app_public_host="${CAPSTONE_APP_PUBLIC_HOST:-}"
if [ -z "$app_public_host" ]; then
  if [ "$app_host" = "0.0.0.0" ]; then
    if command -v ipconfig >/dev/null 2>&1; then
      for interface in en0 en1; do
        app_public_host="$(ipconfig getifaddr "$interface" 2>/dev/null || true)"
        [ -n "$app_public_host" ] && break
      done
    elif command -v hostname >/dev/null 2>&1; then
      app_public_host="$(hostname -I 2>/dev/null | awk '{print $1}' || true)"
    fi
  else
    app_public_host="$app_host"
  fi
fi
app_public_host="${app_public_host:-127.0.0.1}"
app_origin="http://${app_public_host}:${app_port}"
app_state_dir="${CAPSTONE_LOCAL_APP_STATE_DIR:-$repo_root/.capstone-agent}"
app_checkout_dir="$repo_root"
app_state="already running"

stop_stale_capstone_vite() {
  local pids=()
  if [ -f "$app_state_dir/app-dev.pid" ]; then
    local saved_pid
    saved_pid="$(tr -d '[:space:]' < "$app_state_dir/app-dev.pid" 2>/dev/null || true)"
    case "$saved_pid" in
      ''|*[!0-9]*) ;;
      *) pids+=("$saved_pid") ;;
    esac
  fi
  if command -v lsof >/dev/null 2>&1; then
    while IFS= read -r listener_pid; do
      case "$listener_pid" in
        ''|*[!0-9]*) ;;
        *) pids+=("$listener_pid") ;;
      esac
    done < <(lsof -tiTCP:"$app_port" -sTCP:LISTEN 2>/dev/null || true)
  fi
  local seen=" "
  local pid cmd parent_pid parent_cmd
  for pid in ${pids[@]+"${pids[@]}"}; do
    case "$seen" in
      *" $pid "*) continue ;;
    esac
    seen="${seen}${pid} "
    cmd="$(ps -p "$pid" -o command= 2>/dev/null || true)"
    case "$cmd" in
      *capstone-app*vite*|*vite*capstone-app*|*npm*capstone-app*)
        parent_pid="$(ps -p "$pid" -o ppid= 2>/dev/null | tr -d '[:space:]' || true)"
        kill "$pid" 2>/dev/null || true
        if [ -n "$parent_pid" ] && [ "$parent_pid" != "1" ]; then
          parent_cmd="$(ps -p "$parent_pid" -o command= 2>/dev/null || true)"
          case "$parent_cmd" in
            *npm*dev*|*capstone-app*) kill "$parent_pid" 2>/dev/null || true ;;
          esac
        fi
        ;;
    esac
  done
  for _ in $(seq 1 20); do
    if ! curl -fsS "$app_probe_origin/" >/dev/null 2>&1; then
      return 0
    fi
    sleep 0.5
  done
  fail "could not stop stale Vite process on port $app_port; stop it manually and retry"
}

sync_pinned_app_checkout() {
  local target_dir="$1"
  local target_rev="$2"
  mkdir -p "$app_state_dir"
  if [ -e "$target_dir/.git" ]; then
    local current_rev dirty_state
    current_rev="$(git -C "$target_dir" rev-parse --verify HEAD 2>/dev/null || true)"
    dirty_state="$(git -C "$target_dir" status --porcelain 2>/dev/null || true)"
    if [ "$current_rev" != "$target_rev" ] || [ -n "$dirty_state" ]; then
      git -C "$target_dir" checkout --force --detach "$target_rev" >/dev/null 2>&1 \
        || fail "could not update pinned App checkout to $target_rev"
      git -C "$target_dir" clean -fdx -e packages/capstone-app/node_modules >/dev/null 2>&1 || true
    fi
  else
    rm -rf "$target_dir"
    git -C "$repo_root" worktree prune >/dev/null 2>&1 || true
    git -C "$repo_root" worktree add --detach "$target_dir" "$target_rev" >/dev/null 2>&1 \
      || fail "could not create pinned App worktree at $target_rev"
  fi
  local src_modules="$repo_root/packages/capstone-app/node_modules"
  local dst_modules="$target_dir/packages/capstone-app/node_modules"
  local lock_file="$target_dir/packages/capstone-app/package-lock.json"
  if [ -d "$src_modules" ] && [ -f "$lock_file" ]; then
    local want_sha have_sha=""
    want_sha="$(python3 -c 'import hashlib, pathlib, sys; print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())' "$lock_file")"
    if [ -f "$dst_modules/.capstone-lock-sha" ]; then
      have_sha="$(cat "$dst_modules/.capstone-lock-sha" 2>/dev/null || true)"
    fi
    if [ "$want_sha" != "$have_sha" ] || [ ! -d "$dst_modules" ]; then
      rm -rf "$dst_modules"
      if ! cp -cRp "$src_modules" "$dst_modules" 2>/dev/null; then
        cp -a --reflink=auto "$src_modules" "$dst_modules" 2>/dev/null || cp -a "$src_modules" "$dst_modules"
      fi
      printf '%s\n' "$want_sha" > "$dst_modules/.capstone-lock-sha"
    fi
  fi
}

if [ "${CAPSTONE_START_APP:-1}" = "1" ]; then
  use_pinned_app=0
  if [ "$app_environment" = local-dev ] && [ "$CAPSTONE_SOURCE_REVISION" != development ] && [ "${CAPSTONE_APP_LIVE:-0}" != "1" ]; then
    app_checkout_dir="$app_state_dir/local-dev-app"
    use_pinned_app=1
  fi
  need_start_app=0
  if ! curl -fsS "$app_probe_origin/" >/dev/null 2>&1; then
    need_start_app=1
    app_state="started by rebuild"
  elif [ "$app_environment" = local-dev ]; then
    current_checkout="$(cat "$app_state_dir/app-dev.checkout" 2>/dev/null || true)"
    if ! curl -fsS "$app_probe_origin/__capstone-build" | python3 -c '
import json, sys
build = json.load(sys.stdin)
want_env, want_rev, want_checkout, cur_checkout = sys.argv[1:5]
if build.get("environment") != want_env:
    raise SystemExit(1)
if cur_checkout != want_checkout:
    raise SystemExit(1)
if want_rev != "development":
    if build.get("dirty") is not False:
        raise SystemExit(1)
    if (build.get("repositoryRevision") or build.get("revision")) != want_rev:
        raise SystemExit(1)
' "$app_environment" "$CAPSTONE_SOURCE_REVISION" "$app_checkout_dir" "$current_checkout"; then
      printf '%s\n' "==> Replacing stale local-dev Vite process with verified checkout ($app_checkout_dir)"
      stop_stale_capstone_vite
      need_start_app=1
      app_state="restarted by rebuild"
    fi
  fi
  if [ "$use_pinned_app" = "1" ]; then
    sync_pinned_app_checkout "$app_checkout_dir" "$CAPSTONE_SOURCE_REVISION"
  fi
  if [ "$need_start_app" = "1" ]; then
    command -v npm >/dev/null 2>&1 || fail "npm is required to start the App"
    mkdir -p "$app_state_dir"
    app_command=(npm run dev --prefix "$app_checkout_dir/packages/capstone-app" --
      --host "$app_host" --port "$app_port")
    command -v python3 >/dev/null 2>&1 || fail "python3 is required to detach the App process"
    CAPSTONE_LOCAL_ENV_FILE="$env_file" CAPSTONE_APP_ENVIRONMENT="$app_environment" \
      python3 - "$app_state_dir/app-dev.pid" "$app_state_dir/app-dev.log" "$app_checkout_dir" -- \
      "${app_command[@]}" <<'PY'
import os
import sys

pid_path, log_path, working_dir = sys.argv[1:4]
command = sys.argv[5:]
if not command:
    raise SystemExit("missing detached App command")

first_child = os.fork()
if first_child:
    _, status = os.waitpid(first_child, 0)
    raise SystemExit(os.waitstatus_to_exitcode(status))

os.setsid()
second_child = os.fork()
if second_child:
    with open(pid_path, "w", encoding="ascii") as handle:
        handle.write(f"{second_child}\n")
    os._exit(0)

os.chdir(working_dir)
log_fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
os.dup2(log_fd, 1)
os.dup2(log_fd, 2)
null_fd = os.open(os.devnull, os.O_RDONLY)
os.dup2(null_fd, 0)
os.close(log_fd)
os.close(null_fd)
os.execvp(command[0], command)
PY
    app_pid="$(cat "$app_state_dir/app-dev.pid")"
    [ -n "$app_pid" ] || fail "detached App process did not report a PID"
    printf '%s\n' "$app_checkout_dir" > "$app_state_dir/app-dev.checkout"
    ready=0
    for _ in $(seq 1 30); do
      if curl -fsS "$app_probe_origin/" >/dev/null 2>&1; then
        ready=1
        break
      fi
      sleep 1
    done
    [ "$ready" = "1" ] || fail "App did not become ready; see $app_state_dir/app-dev.log"
  fi
  if ! curl -fsS "$app_probe_origin/__capstone-build" | python3 -c '
import json, sys
build = json.load(sys.stdin)
if build.get("environment") != sys.argv[1]:
    raise SystemExit(1)
' "$app_environment"; then
    fail "App environment differs from the selected local environment; restart its Vite process"
  fi
  if [ "$app_environment" = local-dev ] && [ "$CAPSTONE_SOURCE_REVISION" != development ]; then
    node "$repo_root/deploy/verify_app_version.cjs" "$app_environment" "$app_probe_origin/" "$CAPSTONE_SOURCE_REVISION" \
      || fail "The App does not show the verified source revision"
  fi
fi

printf '%s\n' "==> Local deployment is ready"
printf '    API:    %s\n' "$api_origin"
printf '    App:    %s/ (%s)\n' "$app_origin" "$app_state"
printf '    Image:  %s\n' "$api_image"
printf '%s\n' "    Foreground App alternative: make capstone-app-dev"

# Run only after readiness/identity/App checks. Maintenance must never turn a
# healthy deployment into a failed deployment. This is not a global Docker prune.
case "${CAPSTONE_LOCAL_CACHE_CLEANUP:-1}" in
  0) printf '%s\n' "==> Capstone cache maintenance skipped (CAPSTONE_LOCAL_CACHE_CLEANUP=0)" ;;
  1)
    cache_state_dir="$repo_root/.capstone-agent"
    cache_log="$cache_state_dir/cache-maintenance-$(date +%Y%m%d-%H%M%S)-$$.log"
    printf '%s\n' "==> Maintaining only proven Capstone unused images/build cache"
    if mkdir -p "$cache_state_dir" && python3 "$repo_root/deploy/cleanup_local_build_cache.py" \
      --apply >"$cache_log" 2>&1; then
      printf '    Cache maintenance finished or skipped behind its lock. Receipt: %s\n' "$cache_log"
    else
      printf 'WARNING: Capstone cache maintenance failed; deployment remains healthy. Receipt: %s\n' "$cache_log" >&2
    fi
    ;;
  *) printf '%s\n' "WARNING: Invalid CAPSTONE_LOCAL_CACHE_CLEANUP (use 0 or 1); maintenance skipped, deployment remains healthy." >&2 ;;
esac
