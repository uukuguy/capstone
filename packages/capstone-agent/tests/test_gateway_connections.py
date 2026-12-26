import asyncio
from contextlib import asynccontextmanager, contextmanager
import json
import stat
import threading
import time

import pytest

from capstone_agent.data_gateway_mcp import GatewayError, InitializedGatewaySession

POLICY = {'schema': 'capstone-data-gateway/2', 'resource_id': 'data-gateway',
          'namespace': 'data_gateway_', 'admission': 'trusted-service-safe-effects'}
TOKEN = 'private-token-never-public'


class Client:
    active = peak = prepares = 0
    gate = None
    urls = []

    def __init__(self, path, policy):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        self.path = path
        self.config = json.loads(path.read_text())
        self.urls.append(self.config['url'])

    def public_identity(self):
        return {'display_address': 'actual:18001'}

    async def prepare(self):
        type(self).prepares += 1
        if 'bad' in self.config['url'] or getattr(type(self), 'fail_prepare', False):
            raise RuntimeError(TOKEN)
        return {'tools': {'data_gateway_read': {}}, 'revision': 'r1',
                'server_info': {'name': 'actual-server', 'version': '1.0'}}

    @asynccontextmanager
    async def connect(self):
        cls = type(self)
        cls.active += 1
        cls.peak = max(cls.peak, cls.active)
        try:
            while cls.gate is not None and not cls.gate.is_set():
                await asyncio.sleep(.005)
            yield InitializedGatewaySession(object(), server_info={'name': 'actual-server', 'version': '1.0'})
        finally:
            cls.active -= 1


@pytest.fixture
def registry(tmp_path):
    from capstone_agent.gateway_connections import GatewayConnectionRegistry
    Client.active = Client.peak = Client.prepares = 0
    Client.gate = None
    Client.fail_prepare = False
    Client.urls = []
    item = GatewayConnectionRegistry(tmp_path / 'private', POLICY, client_factory=Client)
    yield item
    Client.gate = None
    item.close()


def entry(url='http://localhost:18001/mcp'):
    return {'url': url, 'token': TOKEN, 'name': 'User label'}


def test_session_access_does_not_change_default_or_dispose_prior_client(registry):
    first = registry.add(entry())['entries'][0]['id']
    second = registry.add(entry('http://other.example/mcp'))['entries'][1]['id']
    registry.select(first)
    original = registry.current_access
    identifier, other = registry.access_for(second)
    assert identifier == second and other is not original
    assert registry.snapshot()['selected_id'] == first
    assert registry.current_access is original
    before = Client.prepares
    assert registry.access_for(second)[1] is other
    assert Client.prepares == before
    path = original.client.path
    registry.select(second)
    assert path.exists()


def test_cached_publication_never_prepares_or_updates_gateway_state(registry):
    identifier = registry.add(entry())['entries'][0]['id']
    before = registry.snapshot()
    prepares = Client.prepares
    with pytest.raises(GatewayError, match='gateway_bound_instance_unavailable'):
        registry.publication_for({'connection_id': identifier}, cached_only=True)
    assert registry.snapshot() == before
    assert Client.prepares == prepares

    expected = registry.publication_for({'connection_id': identifier})
    before = registry.snapshot()
    prepares = Client.prepares
    assert registry.publication_for({'connection_id': identifier}, cached_only=True) == expected
    assert registry.snapshot() == before
    assert Client.prepares == prepares


def test_contract_reload_is_distinct_from_health_and_keeps_selected_access(registry):
    identifier = registry.add(entry())['entries'][0]['id']
    registry.select(identifier)
    original = registry.current_access
    before = Client.prepares
    refreshed = registry.reload_contract()
    assert Client.prepares == before + 1
    assert registry.current_access is original
    assert refreshed['selected_id'] == identifier
    assert refreshed['entries'][0]['contract']['available'] is True
    Client.fail_prepare = True
    with pytest.raises(GatewayError):
        registry.reload_contract()
    assert registry.current_access is original
    assert original.publication()['available'] is False
    assert registry.snapshot()['entries'][0]['contract']['available'] is False


def test_task_start_during_candidate_prepare_can_reject_commit_without_losing_selection(registry):
    first = registry.add(entry())['entries'][0]['id']
    second = registry.add(entry('http://other.example/mcp'))['entries'][1]['id']
    registry.select(first)
    original = registry.current_access
    paths = set(registry._paths)
    @contextmanager
    def task_guard():
        raise GatewayError('gateway_connections_busy')
        yield
    with pytest.raises(GatewayError, match='gateway_connections_busy'):
        registry.select(second, commit_guard=task_guard)
    assert registry.current_access is original
    assert registry.snapshot()['selected_id'] == first
    assert registry._paths == paths


def test_persistent_selection_and_private_public_projection(registry):
    from capstone_agent.gateway_connections import GatewayConnectionRegistry
    added = registry.add(entry())
    key = added['entries'][0]['id']
    registry.select(key)
    assert registry.current_access is not None
    assert TOKEN not in json.dumps(registry.snapshot())
    assert registry.snapshot()['entries'][0]['identity']['server_name'] == 'actual-server'
    assert registry.snapshot()['entries'][0]['identity']['available'] is True
    assert stat.S_IMODE((registry.root / 'registry.json').stat().st_mode) == 0o600
    assert stat.S_IMODE(registry.root.stat().st_mode) == 0o700
    restored = GatewayConnectionRegistry(registry.root, POLICY, client_factory=Client)
    try:
        assert restored.snapshot()['selected_id'] == key
        assert restored.current_access is None
        restored.prepare_selected()
        assert restored.current_access is not None
    finally:
        restored.close()


def test_probe_does_not_save_and_errors_never_expose_upstream(registry):
    assert registry.probe(entry())['identity']['server_name'] == 'actual-server'
    assert registry.probe(entry())['identity']['available'] is True
    assert registry.snapshot()['entries'] == []
    with pytest.raises(GatewayError, match='gateway_connection_failed'):
        registry.add(entry('http://bad.example/mcp'))
    assert TOKEN not in json.dumps(registry.snapshot())
    with pytest.raises(GatewayError, match='gateway_authentication_failed'):
        registry.probe({'url': 'http://new.example/mcp'})


def test_failed_selection_or_save_preserves_old_access(registry, monkeypatch):
    first = registry.add(entry())['entries'][0]['id']
    registry.select(first)
    previous = registry.current_access
    other = registry.add(entry('http://localhost:18003/mcp'))['entries'][1]['id']
    Client.fail_prepare = True
    with pytest.raises(GatewayError, match='gateway_connection_failed'):
        registry.select(other)
    assert registry.current_access is previous
    assert registry.snapshot()['selected_id'] == first
    Client.fail_prepare = False
    monkeypatch.setattr(registry, '_persist', lambda value: (_ for _ in ()).throw(OSError(TOKEN)))
    with pytest.raises(GatewayError, match='gateway_registry_unavailable'):
        registry.select(other)
    assert registry.current_access is previous
    assert registry.snapshot()['selected_id'] == first


def test_refresh_completion_and_readmission_are_one_transition(registry, monkeypatch):
    registry.add(entry())
    finalizing, resume, done = threading.Event(), threading.Event(), threading.Event()
    complete = registry._finish_check
    attempts = []

    def finish(item, ticket, future):
        attempts.append(item['id'])
        finalizing.set()
        resume.wait(10)
        complete(item, ticket, future)
        done.set()

    monkeypatch.setattr(registry, '_finish_check', finish)
    try:
        registry.refresh()
        assert finalizing.wait(5)
        assert registry.snapshot()['checking']
        assert registry.refresh()['checking']  # Coalesce while finalization owns the slot.
        assert len(attempts) == 1
        resume.set()
        assert done.wait(5)
        assert not registry.snapshot()['checking']
        done.clear()
        registry.refresh()
        assert done.wait(5)
        assert attempts == [registry.snapshot()['entries'][0]['id']] * 2
    finally:
        resume.set()


@pytest.mark.parametrize('replacement', ['remove', 'different', 'same_again'])
def test_retired_recovery_never_writes_back_to_reused_id(registry, monkeypatch, replacement):
    identifier = registry.add(entry())['entries'][0]['id']
    registered = registry.export_document()
    registered['selected_id'] = identifier
    registered['revision'] += 1
    registry.sync_document(registered)
    started, resume, stale_done = threading.Event(), threading.Event(), threading.Event()
    fresh_done = threading.Event()
    prepare = registry._prepare
    finish = registry._finish_check
    held = []

    def pause(config):
        access = prepare(config)
        if not held:
            held.append(access)
            started.set()
            resume.wait(10)
        return access

    def signal(item, ticket, future):
        finish(item, ticket, future)
        if future is stale:
            stale_done.set()
        else:
            fresh_done.set()

    monkeypatch.setattr(registry, '_prepare', pause)
    monkeypatch.setattr(registry, '_finish_check', signal)
    stale = None
    try:
        registry.refresh()
        assert started.wait(5)
        stale = registry._checks[identifier]
        changed = registry.export_document()
        changed['revision'] += 1
        if replacement == 'different':
            changed['entries'][0]['connection']['url'] = 'http://second.example/mcp'
        else:
            changed['entries'] = []
            changed.pop('selected_id')
        registry.sync_document(changed)
        if replacement == 'same_again':
            registry.sync_document({**registered, 'revision': changed['revision'] + 1})
        if replacement != 'remove':
            assert fresh_done.wait(5)
            assert registry.current_access.client.config['url'] == (
                'http://second.example/mcp' if replacement == 'different' else entry()['url'])
        before, selected = registry.snapshot(), registry.current_access
        assert selected is not held[0]
        resume.set()
        assert stale_done.wait(5)
        assert registry.current_access is selected
        assert registry.snapshot() == before
        assert not held[0].client.path.exists()
        if replacement == 'remove':
            assert selected is None and identifier not in registry._health
    finally:
        resume.set()


def test_refresh_nonblocking_deduplicated_bounded_initialize_only(registry):
    for port in range(18001, 18006):
        registry.add(entry(f'http://localhost:{port}/mcp'))
    prepares = Client.prepares
    Client.gate = threading.Event()
    before = time.monotonic()
    assert registry.refresh()['checking'] is True
    assert time.monotonic() - before < .2
    registry.refresh()
    deadline = time.monotonic() + 2
    while Client.active < 3 and time.monotonic() < deadline:
        time.sleep(.01)
    assert Client.active == Client.peak == 3
    Client.gate.set()
    while registry.snapshot()['checking'] and time.monotonic() < deadline:
        time.sleep(.01)
    assert not registry.snapshot()['checking']
    assert Client.prepares == prepares
    assert all(item['status'] == 'connected' for item in registry.snapshot()['entries'])


def test_duplicate_canonical_url_and_known_credential_reuse(registry):
    registry.add(entry('http://LOCALHOST:80/mcp'))
    assert registry.probe({'url': 'http://localhost/mcp'})['identity']
    with pytest.raises(GatewayError, match='gateway_connection_duplicate'):
        registry.add(entry('http://localhost/mcp'))


@pytest.mark.parametrize('selected_only', [False, True])
def test_published_instance_identity_rejects_alias_without_other_probes(registry, monkeypatch, selected_only):
    original = Client.prepare
    instance = {'schema_version': 1, 'instance_id': 'real-instance', 'instance_name': 'Actual instance',
                'environment': {'id': 'local', 'label': 'Local'}, 'offline': False,
                'data_source': {'label': 'Source'}}
    async def prepare(client):
        return {**await original(client), 'instance': instance}
    monkeypatch.setattr(Client, 'prepare', prepare)
    first = registry.add(entry())['entries'][0]['id']
    if selected_only:
        registry.select(first)
        # The retained selected publication remains authoritative when health
        # has not yet observed an identity (for example, after a refresh).
        registry._health.clear()
    before = Client.prepares
    with pytest.raises(GatewayError, match='^gateway_connection_duplicate$'):
        registry.add(entry('http://127.0.0.1:18001/mcp'))
    assert Client.prepares == before + 1
    assert len(registry.snapshot()['entries']) == 1


def test_distinct_published_instances_allow_same_port_alias(registry, monkeypatch):
    original = Client.prepare
    async def prepare(client):
        instance = {'schema_version': 1, 'instance_id': client.config['url'], 'instance_name': 'Actual instance',
                    'environment': {'id': 'local', 'label': 'Local'}, 'offline': False,
                    'data_source': {'label': 'Source'}}
        return {**await original(client), 'instance': instance}
    monkeypatch.setattr(Client, 'prepare', prepare)
    registry.add(entry())
    assert len(registry.add(entry('http://127.0.0.1:18001/mcp'))['entries']) == 2


def test_seeds_transport_rewrite_and_live_private_path(tmp_path):
    from capstone_agent.gateway_connections import GatewayConnectionRegistry
    seed = {'id': 'local', 'label': 'Known', 'connection': {
        'name': 'Known', 'transport': 'streamable-http', 'url': 'http://localhost:18001/mcp',
        'headers': {'Authorization': 'Bearer ' + TOKEN}}}
    item = GatewayConnectionRegistry(tmp_path, POLICY, seeds=[seed], client_factory=Client,
                                     transport_host='host.docker.internal')
    try:
        item.select('local')
        assert item.current_access.client.config['url'] == 'http://host.docker.internal:18001/mcp'
        assert item.current_access.client.config['origin_authority'] == 'localhost:18001'
        assert item.current_access.client.path.exists()
        assert item.snapshot()['entries'][0]['url'] == seed['connection']['url']
        assert TOKEN not in json.dumps(item.snapshot())
    finally:
        item.close()
    assert not list(tmp_path.glob('.connection-*'))


def test_health_publishes_only_real_checked_instance_even_offline(registry, monkeypatch):
    registry.add(entry())
    instance = {'schema_version': 1, 'instance_id': 'real-id', 'instance_name': 'Published name',
                'environment': {'id': 'local', 'label': 'Local'}, 'offline': True,
                'data_source': {'label': 'Saved source'}, 'secret': TOKEN}
    @asynccontextmanager
    async def initialize(client):
        yield InitializedGatewaySession(object(), server_info={'name': 'Actual', 'version': '2', 'secret': TOKEN},
                                        instance_identity=instance)
    monkeypatch.setattr(Client, 'connect', initialize)
    registry.refresh()
    deadline = time.monotonic() + 2
    while registry.snapshot()['checking'] and time.monotonic() < deadline:
        time.sleep(.01)
    record = registry.snapshot()['entries'][0]
    assert record['status'] == 'connected'
    assert record['identity']['instance_name'] == 'Published name'
    assert record['identity']['offline'] is True
    assert record['identity']['available'] is True
    assert TOKEN not in json.dumps(record)


def test_close_skips_queued_health_probes(tmp_path):
    from capstone_agent.gateway_connections import GatewayConnectionRegistry
    seeds = [{'id': f'local-{i}', 'label': str(i), 'connection': {
        'transport': 'streamable-http', 'url': f'http://localhost:{18001+i}/mcp',
        'headers': {'Authorization': 'Bearer ' + TOKEN}}} for i in range(8)]
    started = []
    class Slow(Client):
        @asynccontextmanager
        async def connect(self):
            started.append(self.config['url'])
            await asyncio.sleep(.06)
            yield InitializedGatewaySession(object())
    item = GatewayConnectionRegistry(tmp_path, POLICY, seeds=seeds, client_factory=Slow)
    item.refresh()
    deadline = time.monotonic() + 2
    while not started and time.monotonic() < deadline:
        time.sleep(.001)
    item.close()
    assert len(started) <= 3


def test_protected_seed_rotates_same_id_preserving_selection_and_custom_entries(tmp_path):
    from capstone_agent.gateway_connections import GatewayConnectionRegistry
    def seed(token, label):
        return {'id': 'local', 'label': label, 'connection': {
            'transport': 'streamable-http', 'url': 'http://localhost:18001/mcp',
            'headers': {'Authorization': 'Bearer ' + token}}}
    previous = GatewayConnectionRegistry(tmp_path, POLICY, seeds=[seed(TOKEN, 'Before')], client_factory=Client)
    previous.select('local')
    custom = previous.add(entry('http://custom.example/mcp'))['entries'][1]
    previous.close()
    rotated = GatewayConnectionRegistry(tmp_path, POLICY, seeds=[seed('rotated-private-token', 'After')], client_factory=Client)
    try:
        rotated.prepare_selected()
        assert rotated.current_access.client.config['headers']['Authorization'] == 'Bearer rotated-private-token'
        assert rotated.snapshot()['selected_id'] == 'local'
        assert rotated.snapshot()['entries'][0]['label'] == 'After'
        assert rotated.snapshot()['entries'][1]['id'] == custom['id']
        assert rotated.snapshot()['entries'][1]['url'] == custom['url']
    finally:
        rotated.close()
    with pytest.raises(GatewayError, match='gateway_connection_duplicate'):
        GatewayConnectionRegistry(tmp_path, POLICY, seeds=[{**seed(TOKEN, 'Conflict'), 'id': 'other'}], client_factory=Client)


def test_selected_startup_outage_recovers_in_background_once(tmp_path):
    from capstone_agent.gateway_connections import GatewayConnectionRegistry
    previous = GatewayConnectionRegistry(tmp_path, POLICY, client_factory=Client)
    selected = previous.add(entry())['entries'][0]['id']
    previous.select(selected)
    previous.close()
    restored = GatewayConnectionRegistry(tmp_path, POLICY, client_factory=Client)
    try:
        Client.fail_prepare = True
        with pytest.raises(GatewayError):
            restored.prepare_selected()
        assert restored.current_access is None
        revision = restored.snapshot()['revision']
        restored.refresh()
        deadline = time.monotonic() + 2
        while restored.snapshot()['checking'] and time.monotonic() < deadline:
            time.sleep(.005)
        assert restored.current_access is None
        failed = restored.snapshot()['entries'][0]
        assert failed['status'] == 'disconnected'
        assert failed['error'] == 'gateway_connection_failed'
        assert TOKEN not in json.dumps(failed)
        Client.fail_prepare = False
        prepares = Client.prepares
        restored.refresh()
        deadline = time.monotonic() + 2
        while restored.snapshot()['checking'] and time.monotonic() < deadline:
            time.sleep(.005)
        assert restored.current_access is not None
        assert restored.current_access.catalog['revision'] == 'r1'
        assert Client.prepares == prepares + 1
        assert restored.snapshot()['revision'] == revision
        restored.refresh()
        while restored.snapshot()['checking'] and time.monotonic() < deadline:
            time.sleep(.005)
        assert Client.prepares == prepares + 1
        retained = restored.current_access
        @asynccontextmanager
        async def unavailable(client):
            raise RuntimeError(TOKEN)
            yield
        original = Client.connect
        Client.connect = unavailable
        try:
            restored.refresh()
            while restored.snapshot()['checking'] and time.monotonic() < deadline:
                time.sleep(.005)
            assert restored.current_access is retained
        finally:
            Client.connect = original
    finally:
        Client.fail_prepare = False
        restored.close()


def test_background_recovery_cannot_replace_new_selection_and_releases_candidate(tmp_path):
    from capstone_agent.gateway_connections import GatewayConnectionRegistry
    initial = GatewayConnectionRegistry(tmp_path, POLICY, client_factory=Client)
    first = initial.add(entry())['entries'][0]['id']
    second = initial.add(entry('http://localhost:18003/mcp'))['entries'][1]['id']
    initial.select(first)
    initial.close()
    gate, started = threading.Event(), threading.Event()
    class Recovering(Client):
        async def prepare(self):
            if ':18001/' in self.config['url']:
                started.set()
                while not gate.is_set():
                    await asyncio.sleep(.005)
            return await super().prepare()
    restored = GatewayConnectionRegistry(tmp_path, POLICY, client_factory=Recovering)
    try:
        restored.refresh()
        assert started.wait(1)
        assert restored.snapshot()['checking']
        restored.select(second)
        revision = restored.snapshot()['revision']
        retained = restored.current_access
        gate.set()
        deadline = time.monotonic() + 2
        while restored.snapshot()['checking'] and time.monotonic() < deadline:
            time.sleep(.005)
        assert restored.current_access is retained
        assert restored.snapshot()['selected_id'] == second
        assert restored.snapshot()['revision'] == revision
        assert len(list(tmp_path.glob('.connection-*'))) == 1
    finally:
        gate.set()
        restored.close()


def test_health_and_admission_timeouts_are_bounded_and_sanitized(registry, monkeypatch):
    import capstone_agent.gateway_connections as module
    assert module.HEALTH_TIMEOUT_SECONDS == 3
    assert module.ADMISSION_TIMEOUT_SECONDS == 5
    registry.add(entry())
    monkeypatch.setattr(module, 'HEALTH_TIMEOUT_SECONDS', .01)
    monkeypatch.setattr(module, 'ADMISSION_TIMEOUT_SECONDS', .01)
    @asynccontextmanager
    async def hanging_connect(client):
        await asyncio.Event().wait()
        yield
    monkeypatch.setattr(Client, 'connect', hanging_connect)
    registry.refresh()
    deadline = time.monotonic() + 1
    while registry.snapshot()['checking'] and time.monotonic() < deadline:
        time.sleep(.005)
    assert not registry.snapshot()['checking']
    record = registry.snapshot()['entries'][0]
    assert record['status'] == 'disconnected'
    assert record['error'] == 'gateway_timeout'
    async def hanging_prepare(client):
        await asyncio.Event().wait()
    monkeypatch.setattr(Client, 'prepare', hanging_prepare)
    before = time.monotonic()
    with pytest.raises(GatewayError, match='^gateway_timeout$'):
        registry.probe(entry('http://other.example/mcp'))
    assert time.monotonic() - before < 1


@pytest.mark.parametrize('url', ['http://x/?token=secret', 'http://user:secret@x', 'file:///tmp/a', 'http://x/#a'])
def test_rejects_unsafe_addresses(registry, url):
    with pytest.raises(GatewayError, match='gateway_connection_input_invalid'):
        registry.probe(entry(url))


def test_empty_selection_remains_unavailable_on_later_messages(registry):
    from capstone_agent.thread_gateway import publication_binding

    empty = registry.publication_for()
    assert empty == {"available": False, "reason": "not_configured"}
    selection = publication_binding(empty)
    assert registry.publication_for(selection, cached_only=True) == empty
    assert registry.publication_for(selection, refresh=True) == empty
    assert Client.prepares == 0


def test_health_refresh_auto_aligns_selected_and_session_access_on_version_change(tmp_path):
    from capstone_agent.gateway_connections import GatewayConnectionRegistry

    versions = {
        'http://localhost:18001/mcp': {
            'revision': 'r38',
            'server_version': '1.0',
            'source_sha256': 'a' * 64,
            'tools': {'data_gateway_list_national_grid_cases': {'kinds': ['branch']}},
        },
        'http://localhost:18002/mcp': {
            'revision': 'r38-b',
            'server_version': '1.0',
            'source_sha256': 'c' * 64,
            'tools': {'data_gateway_read': {}},
        },
    }
    prepares = 0

    class EvolvingClient(Client):
        def _spec(self):
            return versions[self.config['url']]

        def _instance(self):
            spec = self._spec()
            return {
                'schema_version': 1,
                'instance_id': 'inst-' + self.config['url'],
                'instance_name': 'Live',
                'environment': {'id': 'local', 'label': 'Local'},
                'offline': False,
                'data_source': {'label': 'Source'},
                'source_sha256': spec['source_sha256'],
            }

        async def prepare(self):
            nonlocal prepares
            prepares += 1
            spec = self._spec()
            return {
                'tools': dict(spec['tools']),
                'revision': spec['revision'],
                'server_info': {'name': 'actual-server', 'version': spec['server_version']},
                'instance': self._instance(),
            }

        @asynccontextmanager
        async def connect(self):
            spec = self._spec()
            yield InitializedGatewaySession(
                object(),
                server_info={'name': 'actual-server', 'version': spec['server_version']},
                instance_identity=self._instance(),
            )

    reg = GatewayConnectionRegistry(tmp_path / 'private', POLICY, client_factory=EvolvingClient)
    try:
        first = reg.add(entry('http://localhost:18001/mcp'))['entries'][0]['id']
        second = reg.add(entry('http://localhost:18002/mcp'))['entries'][1]['id']
        reg.select(first)
        original_selected = reg.current_access
        _, original_second = reg.access_for(second)
        assert original_selected.catalog['revision'] == 'r38'
        assert original_second.catalog['revision'] == 'r38-b'

        # Unchanged gateway refresh does not reload contracts.
        before = prepares
        reg.refresh()
        deadline = time.monotonic() + 2
        while reg.snapshot()['checking'] and time.monotonic() < deadline:
            time.sleep(.01)
        assert prepares == before

        # Gateway upgrades from r38 to r39 in place: periodic refresh auto-aligns both accesses.
        versions['http://localhost:18001/mcp'].update(
            revision='r39',
            server_version='1.1',
            source_sha256='b' * 64,
            tools={'data_gateway_list_national_grid_cases': {'kinds': ['branch', 'station_equivalent']}},
        )
        versions['http://localhost:18002/mcp'].update(revision='r39-b', server_version='2.0')
        reg.refresh()
        deadline = time.monotonic() + 2
        while reg.snapshot()['checking'] and time.monotonic() < deadline:
            time.sleep(.01)

        assert reg.current_access is original_selected
        assert original_selected.catalog['revision'] == 'r39'
        assert original_selected.catalog['tools']['data_gateway_list_national_grid_cases']['kinds'] == ['branch', 'station_equivalent']
        assert original_second.catalog['revision'] == 'r39-b'
        snap = reg.snapshot()
        assert snap['entries'][0]['contract']['revision'] == 'r39'
        assert snap['entries'][0]['identity']['server_version'] == '1.1'
        assert snap['entries'][1]['identity']['server_version'] == '2.0'
    finally:
        reg.close()


def test_health_refresh_auto_recovers_after_transient_contract_error(registry):
    identifier = registry.add(entry())['entries'][0]['id']
    registry.select(identifier)
    Client.fail_prepare = True
    with pytest.raises(GatewayError):
        registry.reload_contract()
    assert registry.snapshot()['entries'][0]['contract']['available'] is False

    Client.fail_prepare = False
    registry.refresh()
    deadline = time.monotonic() + 2
    while registry.snapshot()['checking'] and time.monotonic() < deadline:
        time.sleep(.01)
    assert registry.snapshot()['entries'][0]['contract']['available'] is True


def test_progressive_gateway_without_catalog_server_info_reloads_only_on_real_drift(tmp_path):
    from capstone_agent.gateway_connections import GatewayConnectionRegistry

    state = {'pub_rev': 'pub-r38', 'source_sha256': 'a' * 64, 'revision': 'rev-r38'}
    prepares = 0

    class ProgressiveClient(Client):
        def _instance(self):
            return {
                'schema_version': 1,
                'instance_id': 'inst-progressive',
                'instance_name': '本机联调',
                'environment': {'id': 'local', 'label': '本机联调'},
                'offline': False,
                'data_source': {'label': '国调总线'},
                'source_sha256': state['source_sha256'],
            }

        def _progressive_declaration(self, session):
            return {'version': '1', 'publication_revision': state['pub_rev'], 'access_view_id': 'v1'}

        async def prepare(self):
            nonlocal prepares
            prepares += 1
            # Mirrors DataGatewayMcp._prepare_progressive, which omits server_info.
            return {
                'tools': {'data_gateway_list_national_grid_cases': {}},
                'revision': state['revision'],
                'instance': self._instance(),
                'progressive': self._progressive_declaration(None),
            }

        @asynccontextmanager
        async def connect(self):
            yield InitializedGatewaySession(
                object(),
                server_info={'name': 'sgai-grid-data-gateway', 'version': '1.1.0'},
                instance_identity=self._instance(),
            )

    reg = GatewayConnectionRegistry(tmp_path / 'private', POLICY, client_factory=ProgressiveClient)
    try:
        identifier = reg.add(entry('http://localhost:18001/mcp'))['entries'][0]['id']
        reg.select(identifier)
        before = prepares

        # Unchanged progressive gateway: zero reloads, server_info preserved.
        reg.refresh()
        deadline = time.monotonic() + 2
        while reg.snapshot()['checking'] and time.monotonic() < deadline:
            time.sleep(.01)
        assert prepares == before
        snap = reg.snapshot()
        assert snap['entries'][0]['identity']['server_name'] == 'sgai-grid-data-gateway'
        assert snap['entries'][0]['identity']['server_version'] == '1.1.0'

        # Publication revision upgrades: reloads exactly once and keeps server_info.
        state.update(pub_rev='pub-r39', source_sha256='b' * 64, revision='rev-r39')
        reg.refresh()
        deadline = time.monotonic() + 2
        while reg.snapshot()['checking'] and time.monotonic() < deadline:
            time.sleep(.01)
        assert prepares == before + 1
        snap = reg.snapshot()
        assert snap['entries'][0]['contract']['revision'] == 'rev-r39'
        assert snap['entries'][0]['identity']['server_name'] == 'sgai-grid-data-gateway'
        assert snap['entries'][0]['identity']['server_version'] == '1.1.0'

        # Subsequent unchanged tick: zero reloads again.
        reg.refresh()
        deadline = time.monotonic() + 2
        while reg.snapshot()['checking'] and time.monotonic() < deadline:
            time.sleep(.01)
        assert prepares == before + 1
    finally:
        reg.close()
