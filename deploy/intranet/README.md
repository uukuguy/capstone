# Intranet development installation

Use the root `compose.yaml` with `deploy/intranet/compose.yaml`, a private
environment file, and a distinct Compose project (`capstone-intranet`). This is
an internal development installation, not a cloud or user-trial release. It has
its own PostgreSQL, object store, operator/control secrets and runtime volumes.
Do not reuse a gateway database or another Capstone installation's data volumes.

The default profile is selected with `CAPSTONE_WORKBENCH_PRESET=intranet`.
Its model endpoint belongs to `configs/runtime/workbench-llm-profiles.json`.
The default model is `Qwen4-35B-A3B` at `http://192.168.72.69:8016/v1`.
Qwen and the other registered profiles remain selectable. Context limits come
from the selected profile. Previously submitted tasks retain their frozen model selection.
Mount a mode-0600 `connection.json` in the private gateway configuration directory;
select the server's gateway and label it `内网联调`. Do not copy local session state
or put connection tokens in this repository or browser build variables.

The App serves its API through the same origin. Set `CAPSTONE_APP_ORIGIN` and
`CAPSTONE_APP_PORT`; the API port remains host-loopback only. Set exact, source-bound
`CAPSTONE_BACKEND_IMAGE`, `CAPSTONE_GENERAL_IMAGE` and `CAPSTONE_APP_IMAGE` values.
Use `--no-build --pull never` when starting an offline image bundle. Professional
solver workers are optional under the `professional` profile and need their own
provider configuration. The default deployment starts the enterprise/native path.
The intranet overlay leaves `CAPSTONE_DOMAIN_TOOL_ORIGINS` empty by default, so
native tasks do not wait for optional solver workers that are not running.
To use those workers, enable the `professional` profile and explicitly set
`CAPSTONE_DOMAIN_TOOL_ORIGINS` in the private environment file to their worker
origins. Enabling the profile alone does not grant a connection. The root local
Compose configuration keeps its existing professional worker origins.

For an offline x86_64 host, build Linux amd64 images from the recorded commit,
save the backend, native executor, App, PostgreSQL and object-store images, and
transfer them with checksums. Prepare the App from that exact source using
`deploy/prepare_app_source.py` (same-origin `intranet-dev` identity), build its static
files, then use `App.Dockerfile` here with the shared dev-trial `Caddyfile`.
Record the full Git commit selected for the complete lane deployment in
`CAPSTONE_DEPLOYMENT_REVISION`. Set `CAPSTONE_EXECUTOR_REVISION` from the
source receipt of the selected General Pi image. Set these values again when
promoting or rolling back a component. The App reads the deployment commit
from `/api/v1/deployment-version`. The login form and workspace display the
lane and first nine Git characters only when the complete App, deployment,
backend and executor commits agree and the tree is clean. Build fingerprints
stay in the bundle receipt. Unverified and mixed sources show a status.

For the browser check, use the repository's Playwright dependency
(`npm ci --prefix packages/trajectory-workbench`) and Chrome or Playwright
Chromium on the release host. After restart, the rollout checks the visible
version against the target commit before submitting its task. A failure enters
the existing rollback sequence. The clean local-dev rebuild checks the same
component. To repeat the check independently, run
`node deploy/verify_app_version.cjs dky3-dev http://192.168.72.66:5176/ "$REV"`
with the full target commit.

Keep the deployment receipt's host/stage separate from the App's development-lane
label. Verify image identities, readiness, the default model and gateway, one real
short task and downloaded product hashes before claiming deployment acceptance.

The third-area development installation uses the explicit App label `dky3-dev`,
same-origin API, Compose project `capstone-dky3-dev`, and root
`/data/capstone-dky3-dev` on `192.168.72.66`. Prepare its App receipt with
`--environment dky3-dev`. Its database, object store, control credentials and
runtime volumes are separate from other installations. Configure its gateway
through the page; do not copy another installation's connection credentials.

### Isolated iteration and shared-workspace canary transition (`192.168.72.66`)

While users actively use `capstone-dky3-dev` on port `5173`, keep that stack
untouched and run development tests in an isolated Compose project on port
`5176` (transition project `capstone-dky3-dev-next`, root
`/data/capstone-dky3-dev-next`). After the shared-storage and execution-lane
cutover completes, port `5173` moves to `dky3-stable` (`capstone-dky3-stable`),
port `5175` hosts `dky3-canary` (`capstone-dky3-canary`) against the shared
storage stack `capstone-dky3-store`, and the isolated port `5176` test stack
assumes the `dky3-dev` role.

To seed an isolated test stack from the live user installation without
stopping the source stack, run the one-way online snapshot helper:

```sh
deploy/intranet/clone_snapshot.sh \
  --source-project capstone-dky3-dev \
  --target-project capstone-dky3-dev-next \
  --target-env /data/capstone-dky3-dev-next/runtime.env
```

The helper blocks writes to `capstone-dky3-stable`, `capstone-dky3-store`,
`capstone-demo-local`, `capstone-intranet`, `capstone`, and any target bound
to port `5173` or running in the `stable`/`canary` lanes. Passing `--dry-run`
validates guards and prints the plan without modifying containers or data.

Start or update with the saved project name and private environment file. Never
use `down -v`. Retain the previous image/source receipt for rollback. Scope any
build-cache cleanup to Capstone-owned images; preserve images referenced by any
container and all gateway/Kubernetes resources on the host.

## Shared-Store Dual-Lane Canary Topology (`192.168.72.66`)

Target intranet layout on `192.168.72.66`:

| Compose Project | Compose File(s) | App Port | `CAPSTONE_EXECUTION_LANE` | Role |
| --- | --- | --- | --- | --- |
| `capstone-dky3-store` | `deploy/intranet/store-compose.yaml` | none | none | Shared PostgreSQL (`capstone-dky3-dev_postgres-data`) and RustFS (`capstone-dky3-dev_object-data`) |
| `capstone-dky3-stable` | `deploy/intranet/lane-compose.yaml` | `5173` | `dky3-stable` | Default user lane bound to port `5173` |
| `capstone-dky3-canary` | `deploy/intranet/lane-compose.yaml` | `5175` | `dky3-canary` | Canary lane sharing user workspaces, threads, artifacts, and gateway maps/registry |
| `capstone-dky3-dev-5176` | `compose.yaml` + `deploy/intranet/compose.yaml` | `5176` | `dky3-dev` | Isolated development stack seeded via `clone_snapshot.sh` |

Each lane sets companion navigation through `CAPSTONE_COMPANION_LANES_JSON` so
users switch directly between `dky3-stable:5173` and `dky3-canary:5175` while
keeping `?workspace=` and `?thread=`. Every lane keeps `general-pi` on
`lane-internal` only, without `DATABASE_URL` or object-store keys. Services
attached to both `shared-store` and `lane-internal` publish `*-${CAPSTONE_EXECUTION_LANE}`
DNS aliases on `lane-internal` only; `CAPSTONE_WORKER_WAKE_URL`,
`CAPSTONE_FAMILY_HEALTH_URLS`, and `CAPSTONE_THINKING_PREVIEW_ORIGIN` must use
those lane-scoped hostnames so `capstone-dky3-shared` DNS cannot route across lanes.

### Routine DKY3 rollout

Run from the repository root. Set `REV` to the full tested Git commit. Use
the existing SSH access to the intranet host. The read-only audit checks all
three lanes by default. Select a lane during a staged rollout. Include a
current attempt ID to verify task admission, progress and a saved answer.

```sh
python3 -m deploy.intranet.release audit "$REV"
python3 -m deploy.intranet.release audit "$REV" --lane dky3-stable --attempt "$ATTEMPT"
```

The following commands change running services and create test threads.
Run them only in an authorized deployment window. Prepare a verified backup
before shared-store changes. Use the existing schema review and restore
procedure for migrations. The rollout restores application images and the
lane environment only. Keep the old image tags until verification ends.

```sh
python3 -m deploy.intranet.incremental_build --lane dky3-dev --target-rev "$REV"
python3 -m deploy.intranet.release deploy-dev "$REV"
# Set DEV_ATTEMPT to the completed development attempt printed above.
python3 -m deploy.intranet.incremental_build --lane dky3-canary --target-rev "$REV"
python3 -m deploy.intranet.incremental_build --lane dky3-stable --target-rev "$REV"
python3 -m deploy.intranet.release promote "$REV" --attempt "$DEV_ATTEMPT"
```

The release command locks the rollout and checks for active work before each
change. It verifies the target, recreates the four services in dependency
order, checks them again and submits a read-only Atlas task through the
enterprise thread API. The probe leaves a labeled test thread. To run only
this test, use `probe "$REV" --lane dky3-dev`. The gate requires a successful
gateway call, a step after admission, task completion and a nonempty answer.
It reads the step and answer back through both history and execution records.
It does not assess factual accuracy. A failure stops promotion and triggers
rollback of the affected lane. If new work is active, the lock is lost, or
the saved image tags changed, the command stops. Check current work and the
printed backup path before recovery. Recheck the lane after a lost connection.

### Canary Compatibility Gate

Before deploying or upgrading `dky3-canary` against an active `dky3-stable`
instance, run:

```sh
python3 deploy/canary_compatibility_guard.py \
  --check-compose \
  --base <stable-commit> \
  --head <canary-commit>
```

The guard rejects `DROP TABLE`, `DROP COLUMN`, `RENAME COLUMN`, table renames,
type changes, direct `SET NOT NULL`, and any compose change that leaks DB/S3
access to `general-pi` or uses non-external store volumes.

Keep `CAPSTONE_AUTONOMOUS_WORK: "1"` in the executor environment for development,
canary and stable. The guard rejects a missing or disabled value in the split
stack. Run the guard against the installed lane file with `--lane-compose`.
Use the same Compose project, environment file and overlays as the deployment.
Check the running executor after each change before promoting the next lane.

```sh
docker compose exec -T general-pi sh -ec 'test "$CAPSTONE_AUTONOMOUS_WORK" = 1'
```

The Worker caches the executor identity at startup. A change to autonomous
work changes that identity. When the lane is idle, update general-pi, wait
for readiness, then restart worker-native and api in that lane. A healthy
Worker with an old identity can still fail admission with HTTP 400.
Use the deployment Docker context to run the following gate for each project.
It checks health, the effective flag and startup order. Startup order is a
conservative check after a rollout. Also verify a task reaches completion.

```sh
python3 deploy/canary_compatibility_guard.py --runtime-project capstone-dky3-canary
python3 deploy/canary_compatibility_guard.py --runtime-project capstone-dky3-stable
python3 deploy/canary_compatibility_guard.py --runtime-project capstone-dky3-dev-5176
```

An aligned task can display the instance prior even when step reporting is
disabled. Verify a subsequent step in a separate development thread that uses
tools. Build the App for each lane with its own environment receipt.

### Cutover Procedure (`dky3-dev:5173` -> `dky3-stable:5173` + `dky3-canary:5175`)

1. Seed the isolated `:5176` stack with `deploy/intranet/clone_snapshot.sh` and verify on `:5176`.
2. Stop the single-stack `capstone-dky3-dev` (`5173`) service cleanly without deleting volumes:
   `docker compose -p capstone-dky3-dev stop`
3. Start `capstone-dky3-store` pointing `CAPSTONE_POSTGRES_VOLUME` and
   `CAPSTONE_OBJECT_VOLUME` to `capstone-dky3-dev_postgres-data` and
   `capstone-dky3-dev_object-data`:
   `docker compose --env-file /data/capstone-dky3-store/runtime.env -p capstone-dky3-store -f deploy/intranet/store-compose.yaml up -d --no-build --pull never`
4. Run the idempotent SQLite-to-PostgreSQL gateway migration for historical map/call data:
   `DATABASE_URL=... python3 tools/migrate_gateway_sqlite_to_pg.py --workspace enterprise --receipts-dir /var/lib/docker/volumes/capstone-dky3-dev_general-pi-receipts/_data`
5. Start `capstone-dky3-stable` on port `5173`:
   `docker compose --env-file /data/capstone-dky3-stable/runtime.env -p capstone-dky3-stable -f deploy/intranet/lane-compose.yaml up -d --no-build --pull never`
6. Verify `:5173` readiness (`/health/ready`), existing workspaces/threads, and gateway access, then start `capstone-dky3-canary` on port `5175`:
   `docker compose --env-file /data/capstone-dky3-canary/runtime.env -p capstone-dky3-canary -f deploy/intranet/lane-compose.yaml up -d --no-build --pull never`

Rollback: stop `capstone-dky3-canary` and `capstone-dky3-stable` (`docker compose -p ... stop`), stop `capstone-dky3-store`, and restart `capstone-dky3-dev` (`docker compose -p capstone-dky3-dev start`) against the same preserved volumes (only additive schema columns exist if the compatibility guard passed).

## Persistent Skills and MCP

Installed packages and receipts use the separate `managed-resources` volume.
Do not delete it on update. Local Compose selects the `local` permission profile;
the intranet overlay selects `intranet`, which permits use and denies management.
Skills/MCP management is temporarily disabled in intranet deployments. The settings
entry is disabled, and API/model management actions are blocked by the executor.
`CAPSTONE_INTRANET_RESOURCE_MANAGEMENT_ENABLED` defaults to `0` for both API and
executor. Future enablement requires this deployment switch and policy grants;
existing installed resources retain their use permissions. Local management stays enabled.
Resource installation does not grant network access or business authority.

Before first startup, initialize the private, directory-mounted policy:

```sh
python3 deploy/prepare_resource_policy.py --directory .capstone-agent/resource-policy
```

Set `CAPSTONE_RESOURCE_POLICY_DIR` for a different deployment-owned policy directory.
The helper preserves an existing policy. Each later operation rereads this file;
operators can revoke actions without rebuilding the image. Keep the directory
private. Never copy provider credentials into resource packages or manifests.

The workbench Settings menu offers Skills/MCP management. A Git source must use
an exact commit. Remote MCP discovers and pins the actual publication. Installed,
enabled and load-verified states are separate. Preinstall draft/publication changes
do not update another deployment. Referenced package versions remain after uninstall.

Locked dependency installation supports root `requirements.txt` with exact Python
pins and npm lockfiles. Python uses binary wheels and does not resolve undeclared
transitive dependencies; npm lifecycle scripts are disabled. Unsupported formats
fail explicitly. Local MCP receives its private dependency environment. Skill load
returns the environment required to run its bundled Python scripts; it does not
change the task's system Python packages.

For authenticated resources, set `CAPSTONE_RESOURCE_SECRET_BINDINGS_FILE` to a
protected file inside the existing private policy mount. Its schema is
`capstone-managed-resource-bindings/1`. Each `secret:reference` binds exactly one
workspace, resource ID, source URL and resource kind. Header/environment values
come from separate absolute protected files. Both the configuration and value
files must be owned by the executor UID, have no group/world access, and use no
symlink path components. Never put secret values in resource requests or manifests.
Remote MCP receives selected headers; local MCP receives selected environment
values. Missing or mismatched bindings fail before connection. Rotated bindings
apply to later calls without changing historical receipts.

After publishing a preinstall manifest, an authorized executor operator can export
the exact packages for offline deployment:

```sh
python -m capstone_agent.managed_resource_bundle export /private-output/resources.tar --workspace enterprise
python -m capstone_agent.managed_resource_bundle apply /private-input/resources.tar --workspace enterprise
```

These commands run inside the protected native executor, with its permission
configuration and mounted operator input/output directories. The intranet default
still denies management; an operator must explicitly configure the required grants.
The standalone command does not change the running firewall and does not permit
remote acquisition. Remote MCP still requires live target verification through a
network-enabled runtime. Bundle files contain references, never credential values;
bind credentials separately at the destination. Package ABI compatibility and real
loading are checked again. Existing resource overrides require an explicit JSON
map passed with `--expected-versions`. A partial multi-resource application retains
earlier verified installs and records no successful deployment receipt.

### Incremental Source-Only Build (`192.168.72.66`)

When upgrading an intranet lane between commits whose dependency inputs
(`Dockerfile`, `deploy/general-pi.Dockerfile` dependency prefixes, `pyproject.toml`,
`uv.lock`, `package-lock.json`, and pinned runtime locks) are unchanged, avoid
exporting and transferring multi-gigabyte image tarballs:

```sh
python3 -m deploy.intranet.incremental_build \
  --host root@192.168.72.66 \
  --target-rev HEAD \
  --lane dky3-dev
```

The helper verifies dependency-input equivalence via `git diff`, transfers only the
compressed source archive and a fresh lane-specific `dist/`. Development builds
`capstone-intranet-backend:<short>`, `capstone-intranet-native:<short>`, and
`capstone-<lane>-app:<short>` offline over the host's existing `linux/amd64` base
images without modifying running containers, and executes the read-only isolated
`general-pi` readiness preflight (`uid 10000:10000`). If any dependency input
changed, it rejects incremental mode with exit code `2` so operators fall back to a
full dependency build.

The executor can replay a change to its two Python source lists only when all
old entries remain in order and the kernel list follows the source marker.
The policy JSON files can share a COPY when each keeps its original path.
Changes to an install command, stage, destination, wildcard or dependency
still require a full build. Check the executor module hashes against the
selected revision after the build.

Canary and stable reuse the exact backend and executor images running on
5176. Each gets its own App build even when only backend files changed.
