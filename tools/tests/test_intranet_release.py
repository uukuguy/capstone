import pytest

from deploy.intranet.release import gate, validate_bundle, check_task


def test_reader_requires_step_and_answer_for_this_attempt_on_both_routes(monkeypatch):
    from deploy.intranet import lane_probe

    def page(path):
        cursor = 'after=4' in path or 'before=4' in path
        reader = {'reader_update': {'kind': 'step'}}
        event = dict(attempt_id='other' if broken in path else 'attempt_a',
                     event_type='runtime_event', payload=reader)
        if not cursor:
            event = dict(attempt_id='attempt_a', event_type='attempt_completed', payload={'answer': 'ok'})
        return dict(thread_id='thr_a', events=[event], has_more=not cursor,
                    next_after=4, next_before_event_seq=4)

    monkeypatch.setattr(lane_probe, 'call', page)
    for broken in ('/history', '/records'):
        with pytest.raises(RuntimeError):
            lane_probe.verify_reader('thr_a', 'attempt_a')
    broken = 'none'
    lane_probe.verify_reader('thr_a', 'attempt_a')


@pytest.mark.parametrize('body', ['{"verdict":"ok"}', '答复格式异常，无法确认正式正文。', ' <capstone-work>{}', '  '])
def test_reader_rejects_internal_or_failed_delivery(monkeypatch, body):
    from deploy.intranet import lane_probe

    monkeypatch.setattr(lane_probe, 'call', lambda path: dict(thread_id='thr_a', has_more=False, events=[
        dict(attempt_id='a', event_type='runtime_event', payload={'reader_update': {'kind': 'step'}}),
        dict(attempt_id='a', event_type='attempt_completed', payload={'answer': body}),
    ]))
    with pytest.raises(RuntimeError, match='Unusable'):
        lane_probe.verify_reader('thr_a', 'a')


def test_visible_revision_must_pass_before_a_live_task(monkeypatch):
    from deploy.intranet import release

    target = '7' * 40
    lease = type('Lease', (), {'poll': lambda self: None})()
    rollout = release.Rollout(target, lease)
    rollout.live = {'identity': 'worker'}
    calls = []

    def reject(args, **options):
        assert args[1].endswith('deploy/verify_app_version.cjs')
        assert args[2:] == ['dky3-dev', 'http://192.168.72.66:5176/', target]
        assert options['check']
        raise RuntimeError('Wrong visible version')

    monkeypatch.setattr(release.subprocess, 'run', reject)
    monkeypatch.setattr(release, 'submit', lambda *args: calls.append(args))
    with pytest.raises(RuntimeError, match='Wrong visible version'):
        rollout('dky3-dev', 'probe')
    assert not calls


def test_wrong_bundle_despite_correct_title():
    identity = 'revision:`abc`,dirty:!1,sourceId:`xyz`,environment:`dky3-dev`'
    validate_bundle(identity, 'dky3-dev', 'abc', 'xyz')
    for wrong in ['dky3-dev', 'abc', 'xyz', '!1']:
        with pytest.raises(RuntimeError):
            validate_bundle(identity.replace(wrong, 'other'), 'dky3-dev', 'abc', 'xyz')


@pytest.mark.parametrize('field', ['lane', 'identity', 'completed', 'steps', 'tools', 'gateway_success', 'answer'])
def test_incomplete_or_wrong_attempt_blocks_acceptance(field):
    data = dict(lane='stable', identity='new', completed=True, steps=2, tools=1, gateway_success=1, answer=True)
    check_task(data, 'stable', 'new')
    data[field] = False
    with pytest.raises(RuntimeError):
        check_task(data, 'stable', 'new')


def test_abort_before_stable_and_restore_on_failed_post_restart_probe():
    calls = []

    def run(lane, action):
        calls.append((lane, action))
        if action == 'probe':
            raise RuntimeError('invalid_task')

    with pytest.raises(RuntimeError, match='invalid_task'):
        gate(['canary', 'stable'], run)
    assert calls == [('canary', action) for action in
                     ('prepare', 'switch', 'verify', 'restart', 'verify', 'probe', 'rollback', 'restored')]


def test_busy_does_not_switch_or_rollback():
    actions = []

    def run(lane, action):
        actions.append(action)
        raise RuntimeError('busy')

    with pytest.raises(RuntimeError, match='busy'):
        gate(['canary'], run)
    assert actions == ['prepare']


def test_failed_switch_restores_environment_and_orders_services(monkeypatch, tmp_path):
    import subprocess
    from deploy.intranet import release

    lane = 'dky3-canary'
    env = tmp_path / 'runtime.env'
    backup = tmp_path / 'snapshot'
    original = 'OTHER_SETTING=keep\nCAPSTONE_APP_IMAGE=previous\n'
    env.write_text(original)
    backup.write_text(original)
    rollout = release.Rollout('b' * 40, None)
    rollout.old = 'a' * 40
    rollout.before = rollout.after = ['image']
    rollout.env, rollout.backup = str(env), str(backup)
    rollout.command = 'compose'
    monkeypatch.setattr(release, 'images', lambda *args: ['image'])
    monkeypatch.setattr(release, 'idle', lambda lane: None)
    commands = []

    def local(script, timeout):
        shell = """set -euo pipefail
compose() {
    if [[ $1 == up ]]; then echo "${!#}"; fi
}
"""
        result = subprocess.run(['bash', '-se'], input=shell + script, capture_output=True,
                                text=True, check=True, cwd=tmp_path)
        commands.append(result.stdout.splitlines())

    monkeypatch.setattr(release, 'remote', local)
    rollout.change(lane, 'switch')
    assert env.read_text().startswith('OTHER_SETTING=keep\n')
    assert 'CAPSTONE_APP_IMAGE=capstone-dky3-canary-app:bbbbbbbbb\n' in env.read_text()
    rollout.change(lane, 'rollback')
    assert env.read_text() == original
    assert commands == [list(release.ROLES)] * 2


def test_failed_restore_never_claims_recovery_or_touches_stable():
    actions = []

    def run(lane, action):
        actions.append((lane, action))
        if action in ('verify', 'rollback'):
            raise RuntimeError(action)

    with pytest.raises(RuntimeError, match='rollback'):
        gate(['canary', 'stable'], run)
    assert actions[-1] == ('canary', 'rollback')
    assert not any(lane == 'stable' for lane, _ in actions)


def test_healthy_canary_completes_before_stable():
    calls = []
    gate(['canary', 'stable'], lambda lane, action: calls.append((lane, action)))
    assert calls == [(lane, action) for lane in ('canary', 'stable') for action in
                     ('prepare', 'switch', 'verify', 'restart', 'verify', 'probe')]
