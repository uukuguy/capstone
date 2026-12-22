"""Guarded rollout of prebuilt DKY3 images. Run with python -m deploy.intranet.release."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import time
import uuid

from deploy.canary_compatibility_guard import check_compose_files, check_git_diff, check_runtime

ROOT = Path(__file__).resolve().parents[2]
HOST = 'root@192.168.72.66'
PORTS = {'dky3-dev': 5176, 'dky3-canary': 5175, 'dky3-stable': 5173}
ROLES = ('general-pi', 'worker-native', 'api', 'app')
PROBE = Path(__file__).with_name('lane_probe.py').read_text()
BASE = '/data/capstone-dky3-shared'


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def validate_bundle(script, lane, revision, source):
    expected = f'revision:`{revision}`,dirty:!1,sourceId:`{source}`,environment:`{lane}`'
    require(expected in script, 'Incorrect embedded App revision, source or lane')


def check_task(data, lane, identity):
    require(data['lane'] == lane and data['identity'] == identity, 'Worker identity or lane mismatch')
    require(data['completed'] and data['steps'] and data['gateway_success'] and data['tools'] and data['answer'],
            'Task missing completion, tool, progress or answer')


def gate(lanes, run):
    for lane in lanes:
        run(lane, 'prepare')
        try:
            for action in ('switch', 'verify', 'restart', 'verify', 'probe'):
                run(lane, action)
        except BaseException:
            run(lane, 'rollback')
            run(lane, 'restored')
            raise


def git(*args):
    return subprocess.check_output(['git', '-C', ROOT, *args], timeout=30)


def source_id(revision):
    paths = json.loads(git('show', revision + ':packages/capstone-app/src/dev/sourceInputs.json'))
    return hashlib.sha256(git('ls-tree', '-z', revision, '--', *paths)).hexdigest()


def remote(script, timeout=120):
    result = subprocess.run(['ssh', '-oBatchMode=yes', HOST, 'bash -se'],
                            input='set -euo pipefail\numask 077\n' + script + '\n',
                            text=True, capture_output=True, timeout=timeout)
    # Compose errors may contain environment values. Never echo remote diagnostics.
    require(result.returncode == 0, f'Remote check failed ({result.returncode})')
    return result.stdout.strip()


@contextmanager
def lock():
    with subprocess.Popen(['ssh', '-oBatchMode=yes', HOST,
                           f'flock -n {BASE}/.capstone-release.lock sh -c "echo locked; cat >/dev/null"'],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
        try:
            require(proc.stdout.readline().strip() == 'locked', 'Deployment lock unavailable')
            yield proc
        finally:
            proc.stdin.close()


def sql(lane, statement):
    db = 'dev-5176' if lane == 'dky3-dev' else 'store'
    return remote(f"""docker exec -i capstone-dky3-{db}-postgres-1 sh -ec '
exec psql -X -qAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
BEGIN READ ONLY;
{statement}
ROLLBACK;
SQL""")


def idle(lane):
    count = sql(lane, f"""SELECT count(*) FROM capstone_thread_attempts
        WHERE execution_lane IN ('{lane}', 'default')
        AND phase IN ('accepted', 'running', 'committing', 'waiting');""")
    require(count == '0', lane + ' busy, do not restart')


def task(lane, attempt, identity, *, wait=False):
    require(re.fullmatch(r'attempt_[a-zA-Z0-9_-]+', attempt), 'Invalid attempt')
    started = remote(f"docker inspect -f '{{{{.State.StartedAt}}}}' {project(lane)}-worker-native-1")
    require(re.fullmatch(r'[0-9T:.-]+Z', started), 'Invalid Worker timestamp')
    deadline = time.monotonic() + (240 if wait else 0)
    while True:
        data = json.loads(sql(lane, f"""SELECT json_build_object(
          'lane',a.execution_lane, 'phase',a.phase, 'completed',a.phase='completed',
          'identity', max(payload->'executor_identity'->>'config_revision'),
          'tools',count(*) FILTER (WHERE payload->>'native_type'='tool_execution_end'),
          'gateway_success',count(*) FILTER (WHERE payload->>'native_type'='tool_execution_end'
              AND payload->>'is_error'='false' AND payload->>'gateway_call_trace' IS NOT NULL),
          'steps',count(*) FILTER (WHERE payload->'reader_update'->>'kind'='step'),
          'answer',bool_or(event_type='attempt_completed' AND length(payload->>'answer')>0))
          FROM capstone_thread_attempts a JOIN capstone_thread_events e USING(attempt_id)
          WHERE a.attempt_id='{attempt}' AND a.created_at >= '{started}'::timestamptz
          GROUP BY a.phase,a.execution_lane;""") or 'null')
        require(data, 'Missing attempt or attempt predates this Worker')
        if data['phase'] in ('completed', 'cancelled', 'failed', 'interrupted') or time.monotonic() >= deadline:
            break
        time.sleep(3)
    check_task(data, lane, identity)
    print(lane, attempt, 'completed', data['tools'], 'tools', data['gateway_success'],
          'gateway successes', data['steps'], 'steps', flush=True)


def project(lane):
    return 'capstone-' + lane + ('-5176' if lane == 'dky3-dev' else '')


def probe(lane, action, *args):
    command = shlex.join([action, *args])
    return remote(f"""docker exec -i {project(lane)}-api-1 /app/packages/capstone-agent/.venv/bin/python -B - {command} <<'PY'
{PROBE}
PY""")


def submit(lane, identity):
    thread, attempt = probe(lane, 'submit').splitlines()
    print(lane, thread, attempt, flush=True)
    task(lane, attempt, identity, wait=True)
    require(re.fullmatch(r'thr_[a-zA-Z0-9_-]+', thread), 'Invalid test thread')
    require(probe(lane, 'reader', thread, attempt) == 'reader verified', 'Missing public delivery')
    print(lane, 'history and execution records verified', flush=True)


def inspect_lane(lane, revision):
    name, port = project(lane), PORTS[lane]
    issues = check_runtime(name)
    require(not issues, str(issues))
    images = remote(f"""for role in general-pi worker-native api app; do
docker inspect -f '{{{{.Image}}}} {{{{index .Config.Labels "org.opencontainers.image.revision"}}}} {{{{.State.Health.Status}}}} {{{{.HostConfig.RestartPolicy.Name}}}}' {name}-$role-1
done""").splitlines()
    require(len(images) == 4 and all(line.split()[1:] == [revision, 'healthy', 'unless-stopped']
                                    for line in images), 'Revision, health or restart policy mismatch')
    require(images[1] == images[2], 'API and Worker use different images')
    origin = f'http://127.0.0.1:{port}'
    ready = json.loads(remote(f'curl -fsS --max-time 10 {origin}/health/ready'))
    require(ready['status'] == 'ready' and ready['execution_lane'] == lane, 'Wrong lane')
    version = json.loads(remote(f'curl -fsS --max-time 10 {origin}/api/v1/deployment-version'))
    require(all(version[key] == revision for key in ('revision', 'backend', 'executor')), 'Wrong service revision')
    html = remote(f'curl -fsS --max-time 10 {origin}/')
    entry = re.search(r'src="(/assets/index-[\w-]+\.js)"', html)
    require(entry and f'<title>智能体工作台 · {lane}</title>' in html, 'App entry mismatch')
    script = remote(f"""curl -fsS --max-time 30 {origin}{entry[1]} | grep -oE 'revision:.[0-9a-f]+.,dirty:!1,sourceId:.[0-9a-f]+.,environment:.dky3-[a-z]+.' | sort -u""")
    validate_bundle(script, lane, revision, source_id(revision))
    profile = remote(f"""for role in api worker-native general-pi; do
docker exec {name}-$role-1 python -c 'import os,json,hashlib
d=json.load(open(os.environ["CAPSTONE_WORKBENCH_LLM_PROFILES"]))
p=next(p for p in d["profiles"] if p["id"]==d["defaults"]["intranet"])
print(hashlib.sha256(json.dumps(p,sort_keys=True).encode()).hexdigest())'
done""").splitlines()
    require(len(profile) == 3 and len(set(profile)) == 1, 'Model profile mismatch')
    data = json.loads(probe(lane, 'inspect'))
    print(lane, revision[:9], 'catalog', data['catalog'][-2:], 'config', data['identity'][:12], flush=True)
    return dict(identity=data['identity'], common=[images[:3], profile[0], data['catalog']], images=images)


def installed_guard():
    with tempfile.TemporaryDirectory() as directory:
        paths = []
        for filename in ('store-compose.yaml', 'lane-compose.yaml'):
            path = Path(directory) / filename
            path.write_text(remote(f'cat {BASE}/compose/{filename}') + '\n')
            paths.append(path)
        require(not check_compose_files(*paths), 'Installed Compose guard failed')


def compose(lane):
    name = project(lane)
    files = remote(f"""docker inspect -f '{{{{index .Config.Labels "com.docker.compose.project.config_files"}}}}' {name}-general-pi-1""").split(',')
    allowed = {f'{BASE}/compose/{item}.yaml' for item in
               ('compose', 'intranet', 'lane-compose', 'llm-profiles-override')}
    require(files and all(path in allowed or re.fullmatch(
        f'/data/{name}/work-runtime-[a-f0-9]+[.]yaml', path) for path in files), 'Unknown Compose overlay')
    return shlex.join(['/usr/local/bin/docker-compose', '-p', name, '--env-file', f'/data/{name}/runtime.env',
                       *[arg for file in files for arg in ('-f', file)]])


def image_names(lane, revision):
    tag = revision[:9]
    return [f'capstone-intranet-native:{tag}', f'capstone-intranet-backend:{tag}',
            f'capstone-intranet-backend:{tag}', f'capstone-{lane}-app:{tag}']


def images(lane, revision):
    ids = remote(f"""for image in {' '.join(image_names(lane, revision))}; do
docker image inspect -f '{{{{.Id}}}} {{{{index .Config.Labels "org.opencontainers.image.revision"}}}}' "$image"
done""").splitlines()
    require(len(ids) == 4 and all(row.split()[1] == revision for row in ids), 'Image label mismatch')
    return [row.split()[0] for row in ids]


def current(lane):
    revision = remote(f"""docker inspect -f '{{{{index .Config.Labels "org.opencontainers.image.revision"}}}}' {project(lane)}-api-1""")
    require(re.fullmatch('[0-9a-f]{40}', revision), 'Missing source label')
    return revision


def assert_same(actual, reference):
    require(actual['common'] == reference['common'], 'Backend, executor, model or gateway differs from reference')


class Rollout:
    def __init__(self, target, lease, reference=None):
        self.target = target
        self.lease = lease
        self.reference = reference

    def prepare(self, lane):
        self.old = current(lane)
        require(self.old != self.target, 'Already deployed. Use audit or probe.')
        require(not check_git_diff(self.old, self.target), 'SQL compatibility check failed')
        self.previous = inspect_lane(lane, self.old)
        self.before = images(lane, self.old)
        require(self.before == [row.split()[0] for row in self.previous['images']], 'Rollback tags changed')
        self.after = images(lane, self.target)
        if self.reference:
            require(self.after[:3] == [row.split()[0] for row in self.reference['images'][:3]],
                    'Images differ from verified development images')
        self.command = compose(lane)
        self.env = f'/data/{project(lane)}/runtime.env'
        self.backup = self.env + '.before-' + uuid.uuid4().hex
        idle(lane)
        remote(f'{self.command} config --quiet && cp -p {self.env} {self.backup}')
        print(lane, 'rollback file', self.backup, flush=True)

    def change(self, lane, action):
        restore = action == 'rollback'
        revision = self.old if restore else self.target
        require(images(lane, revision) == (self.before if restore else self.after), 'Image tags changed')
        native, backend, _, app = image_names(lane, revision)
        update = ''
        if action == 'switch':
            update = f"""cmp -s {self.env} {self.backup}
tmp=$(mktemp {self.env}.XXXXXX)
cp -p {self.backup} "$tmp"
awk '!/^CAPSTONE_(BACKEND_IMAGE|GENERAL_IMAGE|APP_IMAGE|DEPLOYMENT_REVISION|EXECUTOR_REVISION)=/' {self.backup} > "$tmp"
printf '%s\\n' CAPSTONE_BACKEND_IMAGE={backend} CAPSTONE_GENERAL_IMAGE={native} CAPSTONE_APP_IMAGE={app} CAPSTONE_DEPLOYMENT_REVISION={revision} CAPSTONE_EXECUTOR_REVISION={revision} >> "$tmp"
mv "$tmp" {self.env}"""
        elif restore:
            update = f'cp -p {self.backup} {self.env}'
        if restore:
            print(lane, 'restoring', revision, flush=True)
        idle(lane)
        remote(f"""{update}
{self.command} config --quiet
for role in general-pi worker-native api app; do
    {self.command} up -d --no-build --pull never --no-deps --force-recreate --wait --wait-timeout 100 "$role" </dev/null
done""", timeout=520)

    def __call__(self, lane, action):
        print(lane, action, flush=True)
        require(self.lease.poll() is None, 'Release lock lost')
        if action == 'prepare':
            self.prepare(lane)
        elif action in ('switch', 'restart', 'rollback'):
            self.change(lane, action)
        elif action == 'restored':
            require(inspect_lane(lane, self.old) == self.previous, 'Rollback verification failed')
        elif action == 'verify':
            self.live = inspect_lane(lane, self.target)
            require(self.after == [row.split()[0] for row in self.live['images']], 'Wrong active image')
            if self.reference:
                assert_same(self.live, self.reference)
            require(self.live['common'][1:] == self.previous['common'][1:], 'Model or gateway drift')
        elif action == 'probe':
            subprocess.run(
                ['node', str(ROOT / 'deploy/verify_app_version.cjs'), lane,
                 f'http://{HOST.split("@")[-1]}:{PORTS[lane]}/', self.target],
                cwd=ROOT, check=True, timeout=75,
            )
            submit(lane, self.live['identity'])
        else:
            raise ValueError(action)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('audit', 'probe', 'deploy-dev', 'promote'))
    parser.add_argument('revision')
    parser.add_argument('--lane', choices=PORTS)
    parser.add_argument('--attempt', help='Check an existing task on one lane')
    args = parser.parse_args()
    require(re.fullmatch('[a-f0-9]{9,40}', args.revision), 'Select an exact commit')
    revision = git('rev-parse', '--verify', args.revision + '^{commit}').decode().strip()
    os.environ['DOCKER_HOST'] = 'ssh://' + HOST
    os.environ.pop('DOCKER_CONTEXT', None)
    installed_guard()
    if args.action in ('audit', 'probe'):
        require(not args.attempt or (args.lane and args.action == 'audit'), 'Use audit --lane with --attempt')
        require(args.action != 'probe' or args.lane, 'Select one lane for a test thread')
        reference = None
        for lane in ([args.lane] if args.lane else PORTS):
            live = inspect_lane(lane, revision)
            if reference:
                assert_same(live, reference)
            reference = live
            if args.attempt:
                task(lane, args.attempt, live['identity'])
            if args.action == 'probe':
                submit(lane, live['identity'])
        return
    require(not args.lane, 'Deployment order is fixed')
    with lock() as lease:
        if args.action == 'deploy-dev':
            require(not args.attempt, 'Unexpected prior attempt')
            gate(['dky3-dev'], Rollout(revision, lease))
        else:
            require(args.attempt, 'Provide the verified development attempt')
            dev = inspect_lane('dky3-dev', revision)
            task('dky3-dev', args.attempt, dev['identity'])
            lanes = ['dky3-canary', 'dky3-stable']
            if current('dky3-canary') == revision:
                canary = inspect_lane('dky3-canary', revision)
                assert_same(canary, dev)
                submit('dky3-canary', canary['identity'])
                lanes.remove('dky3-canary')
            gate(lanes, Rollout(revision, lease, dev))


if __name__ == '__main__':
    main()
