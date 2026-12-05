#!/usr/bin/env bash
set -Eeuo pipefail

# Clone a running Capstone installation snapshot one-way into an isolated target.
# Source containers stay online; target compute stops during the restore.

usage() {
  cat <<'EOF'
Usage: clone_snapshot.sh --source-project <name> --target-project <name> --target-env <file> [options]

Options:
  --source-project <name>   Source Docker Compose project name
  --target-project <name>   Target Docker Compose project name (never production/trial)
  --source-env <file>       Optional source env file (defaults to inspecting source containers)
  --target-env <file>       Required target env file
  --compose-dir <dir>       Repository directory containing compose.yaml (default: repo root)
  --skip-sqlite             Skip copying general-pi SQLite receipts
  --allow-dev-target        Allow capstone-dky3-dev after cutover when it does not serve port 5173
  --dry-run                 Validate guards and print the clone plan without changing anything
  -h, --help                Show this help text
EOF
}

fail() {
  printf 'clone_snapshot failed: %s\n' "$1" >&2
  exit "${2:-1}"
}

valid_project_name() {
  [[ "$1" =~ ^[a-z0-9][a-z0-9_-]{0,63}$ ]]
}

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source_project=""
target_project=""
source_env=""
target_env=""
compose_dir="$repo_root"
skip_sqlite=0
allow_dev_target=0
dry_run=0

while [ "$#" -gt 0 ]; do
  case "$1" in
    --source-project)
      [ "$#" -ge 2 ] || fail "Missing value for --source-project"
      source_project="$2"
      shift 2
      ;;
    --target-project)
      [ "$#" -ge 2 ] || fail "Missing value for --target-project"
      target_project="$2"
      shift 2
      ;;
    --source-env)
      [ "$#" -ge 2 ] || fail "Missing value for --source-env"
      source_env="$2"
      shift 2
      ;;
    --target-env)
      [ "$#" -ge 2 ] || fail "Missing value for --target-env"
      target_env="$2"
      shift 2
      ;;
    --compose-dir)
      [ "$#" -ge 2 ] || fail "Missing value for --compose-dir"
      compose_dir="$2"
      shift 2
      ;;
    --skip-sqlite)
      skip_sqlite=1
      shift
      ;;
    --allow-dev-target)
      allow_dev_target=1
      shift
      ;;
    --dry-run)
      dry_run=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      fail "Unknown argument: $1"
      ;;
  esac
done

[ -n "$source_project" ] || fail "Specify --source-project"
[ -n "$target_project" ] || fail "Specify --target-project"
[ -n "$target_env" ] || fail "Specify --target-env"

valid_project_name "$source_project" || fail "Source project name is invalid: $source_project" 2
valid_project_name "$target_project" || fail "Target project name is invalid: $target_project" 2

if [ "$source_project" = "$target_project" ]; then
  fail "Source and target projects must differ: $target_project" 2
fi

case "$target_project" in
  capstone|capstone-dky3-stable|capstone-dky3-store|capstone-intranet|capstone-demo-local)
    fail "Refusing to overwrite protected installation: $target_project" 2
    ;;
  capstone-dky3-dev)
    if [ "$allow_dev_target" != "1" ]; then
      fail "Refusing to overwrite capstone-dky3-dev without --allow-dev-target" 2
    fi
    ;;
esac

[ -f "$target_env" ] || fail "Target env file does not exist: $target_env"
if [ -n "$source_env" ] && [ ! -f "$source_env" ]; then
  fail "Source env file does not exist: $source_env"
fi

# Block writes to any env file or running app bound to user-trial port 5173.
if grep -Eq '^[[:space:]]*CAPSTONE_APP_PORT=5173([[:space:]]|$)' "$target_env"; then
  fail "Refusing to overwrite a target configured for user port 5173" 2
fi
if grep -Eq '^[[:space:]]*CAPSTONE_EXECUTION_LANE=(stable|canary)([[:space:]]|$)' "$target_env"; then
  fail "Refusing to overwrite a stable or canary execution lane" 2
fi

read_env_value() {
  local file_path="$1"
  local key="$2"
  python3 - "$file_path" "$key" <<'PY'
import sys
path, target_key = sys.argv[1], sys.argv[2]
with open(path, encoding="utf-8") as handle:
    for raw in handle:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() == target_key:
            print(v.strip().strip('"').strip("'"))
            break
PY
}

if [ "$dry_run" = "1" ]; then
  printf 'DRY-RUN OK\n'
  printf '  source_project: %s\n' "$source_project"
  printf '  target_project: %s\n' "$target_project"
  printf '  target_env:     %s\n' "$target_env"
  printf '  skip_sqlite:    %s\n' "$skip_sqlite"
  exit 0
fi

command -v docker >/dev/null 2>&1 || fail "docker is not installed"
docker compose version >/dev/null 2>&1 || fail "docker compose is not available"
command -v python3 >/dev/null 2>&1 || fail "python3 is not installed"

compose_files=(-f "$compose_dir/compose.yaml")
if [ -f "$compose_dir/deploy/intranet/compose.yaml" ]; then
  compose_files+=(-f "$compose_dir/deploy/intranet/compose.yaml")
fi

target_compose=(docker compose -p "$target_project" --env-file "$target_env" "${compose_files[@]}")

find_container() {
  local project="$1"
  local service="$2"
  docker ps -a --filter "label=com.docker.compose.project=${project}" \
    --filter "label=com.docker.compose.service=${service}" \
    --format '{{.ID}}' | head -n 1
}

container_env() {
  local cid="$1"
  local key="$2"
  docker inspect -f "{{range .Config.Env}}{{println .}}{{end}}" "$cid" | python3 - "$key" <<'PY'
import sys
target_key = sys.argv[1]
for raw in sys.stdin:
    line = raw.rstrip("\n")
    if "=" in line:
        k, v = line.split("=", 1)
        if k == target_key:
            print(v)
            break
PY
}

target_app_cid="$(find_container "$target_project" "app")"
if [ -n "$target_app_cid" ]; then
  if docker port "$target_app_cid" 2>/dev/null | grep -q ':5173$'; then
    fail "Refusing to overwrite target project bound to host port 5173: $target_project" 2
  fi
fi

src_pg="$(find_container "$source_project" "postgres")"
dst_pg="$(find_container "$target_project" "postgres")"
src_obj="$(find_container "$source_project" "objects")"
dst_obj="$(find_container "$target_project" "objects")"
src_api="$(find_container "$source_project" "api")"
dst_api="$(find_container "$target_project" "api")"

[ -n "$src_pg" ] || fail "Source postgres container not found for project $source_project"
[ -n "$dst_pg" ] || fail "Target postgres container not found for project $target_project"
[ -n "$src_obj" ] || fail "Source objects container not found for project $source_project"
[ -n "$dst_obj" ] || fail "Target objects container not found for project $target_project"

tmp_dir="$(mktemp -d "${TMPDIR:-/tmp}/capstone-clone.XXXXXX")"
chmod 700 "$tmp_dir"
cleanup() {
  rm -rf "$tmp_dir"
}
trap cleanup EXIT

printf '==> Stopping target compute services (%s)\n' "$target_project"
compute_services=()
for svc in api worker worker-pypsa worker-native general-pi; do
  if [ -n "$(find_container "$target_project" "$svc")" ]; then
    compute_services+=("$svc")
  fi
done
if [ "${#compute_services[@]}" -gt 0 ]; then
  "${target_compose[@]}" stop "${compute_services[@]}"
fi

printf '==> Streaming PostgreSQL snapshot from %s (source stays online)\n' "$source_project"
dump_file="$tmp_dir/capstone.dump"
touch "$dump_file"
chmod 600 "$dump_file"
docker exec "$src_pg" pg_dump --format=custom --no-owner --no-privileges -U capstone -d capstone >"$dump_file"

printf '==> Restoring PostgreSQL snapshot into %s\n' "$target_project"
docker exec -i "$dst_pg" psql -U capstone -d postgres -v ON_ERROR_STOP=1 <<'SQL'
SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'capstone' AND pid <> pg_backend_pid();
DROP DATABASE IF EXISTS capstone;
CREATE DATABASE capstone OWNER capstone;
SQL
docker exec -i "$dst_pg" pg_restore --no-owner --no-privileges -U capstone -d capstone <"$dump_file"

printf '==> Mirroring object store bucket from %s to %s\n' "$source_project" "$target_project"
src_bucket=""
src_s3_key=""
src_s3_secret=""
if [ -n "$source_env" ]; then
  src_bucket="$(read_env_value "$source_env" "CAPSTONE_ARTIFACT_BUCKET")"
  src_s3_key="$(read_env_value "$source_env" "S3_ACCESS_KEY")"
  src_s3_secret="$(read_env_value "$source_env" "S3_SECRET_KEY")"
fi
if [ -z "$src_s3_key" ] && [ -n "$src_api" ]; then
  src_bucket="${src_bucket:-$(container_env "$src_api" "CAPSTONE_ARTIFACT_BUCKET")}"
  src_s3_key="$(container_env "$src_api" "AWS_ACCESS_KEY_ID")"
  src_s3_secret="$(container_env "$src_api" "AWS_SECRET_ACCESS_KEY")"
fi
[ -n "$src_s3_key" ] || src_s3_key="$(container_env "$src_obj" "RUSTFS_ACCESS_KEY")"
[ -n "$src_s3_secret" ] || src_s3_secret="$(container_env "$src_obj" "RUSTFS_SECRET_KEY")"
src_bucket="${src_bucket:-capstone-private}"

dst_bucket="$(read_env_value "$target_env" "CAPSTONE_ARTIFACT_BUCKET")"
dst_bucket="${dst_bucket:-capstone-private}"
dst_s3_key="$(read_env_value "$target_env" "S3_ACCESS_KEY")"
dst_s3_secret="$(read_env_value "$target_env" "S3_SECRET_KEY")"
[ -n "$dst_s3_key" ] || dst_s3_key="$(container_env "$dst_obj" "RUSTFS_ACCESS_KEY")"
[ -n "$dst_s3_secret" ] || dst_s3_secret="$(container_env "$dst_obj" "RUSTFS_SECRET_KEY")"

[ -n "$src_s3_key" ] && [ -n "$src_s3_secret" ] || fail "Source S3 credentials unavailable"
[ -n "$dst_s3_key" ] && [ -n "$dst_s3_secret" ] || fail "Target S3 credentials unavailable"

src_net="$(docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{println $k}}{{end}}' "$src_obj" | grep -E '_default$' | head -n 1 || true)"
[ -n "$src_net" ] || src_net="$(docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{println $k}}{{end}}' "$src_obj" | head -n 1)"
dst_net="$(docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{println $k}}{{end}}' "$dst_obj" | grep -E '_default$' | head -n 1 || true)"
[ -n "$dst_net" ] || dst_net="$(docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{println $k}}{{end}}' "$dst_obj" | head -n 1)"

mirror_image=""
if [ -n "$dst_api" ]; then
  mirror_image="$(docker inspect -f '{{.Config.Image}}' "$dst_api")"
elif [ -n "$src_api" ]; then
  mirror_image="$(docker inspect -f '{{.Config.Image}}' "$src_api")"
fi
[ -n "$mirror_image" ] || fail "No backend image available to run S3 mirror"

src_obj_ip="$(docker inspect -f "{{(index .NetworkSettings.Networks \"${src_net}\").IPAddress}}" "$src_obj")"
dst_obj_ip="$(docker inspect -f "{{(index .NetworkSettings.Networks \"${dst_net}\").IPAddress}}" "$dst_obj")"

docker run --rm --network "$src_net" \
  -e SRC_ENDPOINT="http://${src_obj_ip}:9000" \
  -e DST_ENDPOINT="http://${dst_obj_ip}:9000" \
  -e SRC_KEY="$src_s3_key" -e SRC_SECRET="$src_s3_secret" -e SRC_BUCKET="$src_bucket" \
  -e DST_KEY="$dst_s3_key" -e DST_SECRET="$dst_s3_secret" -e DST_BUCKET="$dst_bucket" \
  --entrypoint /bin/sh "$mirror_image" -c '
    /app/packages/capstone-agent/.venv/bin/python - <<PY
import os, boto3
src = boto3.client("s3", endpoint_url=os.environ["SRC_ENDPOINT"],
                   aws_access_key_id=os.environ["SRC_KEY"],
                   aws_secret_access_key=os.environ["SRC_SECRET"], region_name="us-east-1")
dst = boto3.client("s3", endpoint_url=os.environ["DST_ENDPOINT"],
                   aws_access_key_id=os.environ["DST_KEY"],
                   aws_secret_access_key=os.environ["DST_SECRET"], region_name="us-east-1")
try:
    dst.head_bucket(Bucket=os.environ["DST_BUCKET"])
except Exception:
    dst.create_bucket(Bucket=os.environ["DST_BUCKET"])
paginator = src.get_paginator("list_objects_v2")
copied = 0
for page in paginator.paginate(Bucket=os.environ["SRC_BUCKET"]):
    for obj in page.get("Contents", []):
        key = obj["Key"]
        body = src.get_object(Bucket=os.environ["SRC_BUCKET"], Key=key)
        dst.put_object(Bucket=os.environ["DST_BUCKET"], Key=key, Body=body["Body"].read(),
                       ContentType=body.get("ContentType", "application/octet-stream"))
        copied += 1
print(f"Objects mirrored: {copied}")
PY
' || {
  # Fallback if source and target use isolated Docker networks: stage via tmp_dir.
  printf '    Connecting via host temporary staging for isolated Docker networks\n'
  stage_obj="$tmp_dir/objects"
  mkdir -p "$stage_obj"
  docker run --rm --network "$src_net" -v "$stage_obj:/stage" \
    -e SRC_ENDPOINT="http://${src_obj_ip}:9000" \
    -e SRC_KEY="$src_s3_key" -e SRC_SECRET="$src_s3_secret" -e SRC_BUCKET="$src_bucket" \
    --entrypoint /app/packages/capstone-agent/.venv/bin/python "$mirror_image" -c '
import json, os, pathlib, boto3
src = boto3.client("s3", endpoint_url=os.environ["SRC_ENDPOINT"],
                   aws_access_key_id=os.environ["SRC_KEY"],
                   aws_secret_access_key=os.environ["SRC_SECRET"], region_name="us-east-1")
root = pathlib.Path("/stage")
manifest = []
for page in src.get_paginator("list_objects_v2").paginate(Bucket=os.environ["SRC_BUCKET"]):
    for idx, obj in enumerate(page.get("Contents", []), start=len(manifest)):
        key = obj["Key"]
        resp = src.get_object(Bucket=os.environ["SRC_BUCKET"], Key=key)
        blob = root / f"blob-{idx}"
        blob.write_bytes(resp["Body"].read())
        manifest.append({"key": key, "blob": blob.name, "mime": resp.get("ContentType", "application/octet-stream")})
(root / "manifest.json").write_text(json.dumps(manifest))
print(f"Objects exported: {len(manifest)}")
'
  docker run --rm --network "$dst_net" -v "$stage_obj:/stage:ro" \
    -e DST_ENDPOINT="http://${dst_obj_ip}:9000" \
    -e DST_KEY="$dst_s3_key" -e DST_SECRET="$dst_s3_secret" -e DST_BUCKET="$dst_bucket" \
    --entrypoint /app/packages/capstone-agent/.venv/bin/python "$mirror_image" -c '
import json, os, pathlib, boto3
dst = boto3.client("s3", endpoint_url=os.environ["DST_ENDPOINT"],
                   aws_access_key_id=os.environ["DST_KEY"],
                   aws_secret_access_key=os.environ["DST_SECRET"], region_name="us-east-1")
try:
    dst.head_bucket(Bucket=os.environ["DST_BUCKET"])
except Exception:
    dst.create_bucket(Bucket=os.environ["DST_BUCKET"])
root = pathlib.Path("/stage")
manifest = json.loads((root / "manifest.json").read_text())
for item in manifest:
    dst.put_object(Bucket=os.environ["DST_BUCKET"], Key=item["key"],
                   Body=(root / item["blob"]).read_bytes(), ContentType=item["mime"])
print(f"Objects imported: {len(manifest)}")
'
}

if [ "$skip_sqlite" != "1" ]; then
  src_pi="$(find_container "$source_project" "general-pi")"
  dst_pi="$(find_container "$target_project" "general-pi")"
  if [ -n "$src_pi" ] && [ -n "$dst_pi" ]; then
    printf '==> Backing up general-pi SQLite receipts from %s\n' "$source_project"
    sqlite_stage="$tmp_dir/sqlite"
    mkdir -p "$sqlite_stage"
    for db_name in gateway-map.sqlite3 gateway-session-calls.sqlite3; do
      if docker exec "$src_pi" test -f "/var/lib/general-pi/receipts/${db_name}"; then
        docker exec "$src_pi" python -c "
import sqlite3
src = sqlite3.connect('/var/lib/general-pi/receipts/${db_name}', timeout=10)
dst = sqlite3.connect('/tmp/${db_name}.clone')
src.backup(dst)
dst.close()
src.close()
"
        docker cp "${src_pi}:/tmp/${db_name}.clone" "${sqlite_stage}/${db_name}"
        docker exec "$src_pi" rm -f "/tmp/${db_name}.clone"
      fi
    done
    # Populate target general-pi volume via temporary helper container using the same volumes.
    dst_receipts_vol="$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/var/lib/general-pi/receipts"}}{{.Name}}{{end}}{{end}}' "$dst_pi")"
    if [ -n "$dst_receipts_vol" ]; then
      docker run --rm -v "${dst_receipts_vol}:/receipts" -v "${sqlite_stage}:/src:ro" \
        --entrypoint /bin/sh "$mirror_image" -c '
          for f in gateway-map.sqlite3 gateway-session-calls.sqlite3; do
            if [ -f "/src/$f" ]; then
              cp "/src/$f" "/receipts/$f"
              chmod 644 "/receipts/$f"
              echo "Copied $f"
            fi
          done
        '
    fi
  fi
fi

if [ "${#compute_services[@]}" -gt 0 ]; then
  printf '==> Starting target compute services (%s)\n' "$target_project"
  "${target_compose[@]}" start "${compute_services[@]}"
fi

printf '==> Snapshot clone finished\n'
printf '    source: %s\n' "$source_project"
printf '    target: %s\n' "$target_project"
