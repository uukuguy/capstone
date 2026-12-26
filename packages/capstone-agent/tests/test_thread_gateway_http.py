from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import pytest

from capstone_agent.gateway_connections_http import register_gateway_connection_routes
from test_thread_gateway import empty_service, message, publication


@pytest.mark.parametrize('path,method,body', [
    ('', 'get', None), ('/select', 'post', {'id': 'local'}),
    ('/refresh', 'post', {}), ('/reload', 'post', {}),
])
def test_thread_gateway_without_native_executor_is_bounded_and_authorized(path, method, body):
    service, thread = empty_service()
    accesses = []
    def authorize(request):
        if request.headers.get('Authorization') != 'Bearer allowed':
            raise HTTPException(403, 'not permitted')
    def executor():
        accesses.append('executor')
        return None
    app = FastAPI()
    register_gateway_connection_routes(app, executor_provider=executor, authorize=authorize,
        can_manage_registry=lambda _: True, thread_service=service)
    url = '/api/v1/threads/' + thread + '/gateways' + path
    with TestClient(app) as client:
        request = getattr(client, method)
        kwargs = {'json': body} if method == 'post' else {}
        assert request(url, **kwargs).status_code == 403
        assert accesses == []
        response = request(url, headers={'Authorization': 'Bearer allowed'}, **kwargs)
        assert response.status_code == 503
        assert response.json()['detail']['code'] == 'gateway_connections_unavailable'
        assert service.read_thread_gateway(thread) is None


@pytest.mark.parametrize('path,method,body', [
    ('', 'get', None), ('/select', 'post', {'id': 'local'}),
    ('/refresh', 'post', {}), ('/reload', 'post', {}),
])
def test_thread_gateway_unexpected_executor_failure_is_sanitized(path, method, body):
    service, thread = empty_service()
    def executor():
        raise RuntimeError('private gateway connection detail')
    app = FastAPI()
    register_gateway_connection_routes(app, executor_provider=executor, authorize=lambda _: None,
        can_manage_registry=lambda _: True, thread_service=service)
    url = '/api/v1/threads/' + thread + '/gateways' + path
    with TestClient(app) as client:
        kwargs = {'json': body} if method == 'post' else {}
        response = getattr(client, method)(url, **kwargs)
        assert response.status_code == 503
        assert response.json()['detail']['code'] == 'gateway_connections_unavailable'
        assert 'private gateway connection detail' not in response.text


def test_host_gateway_unavailable_still_requires_operator_authorization():
    from capstone_agent.host_api import create_host_app
    from test_thread_http_api import _Ledger, WorkerRegistry
    service, thread = empty_service()
    app = create_host_app(_Ledger(), WorkerRegistry(()), operator_token='hosted-secret',
        allowed_hosts={'localhost'}, allowed_origins={'http://localhost:5173'},
        thread_open_access=False, thread_service=service, native_artifact_executor=None)
    url = '/api/v1/threads/' + thread + '/gateways'
    with TestClient(app, base_url='http://localhost', headers={'Capstone-Thread-Version':'2'}) as client:
        assert client.get(url).status_code in (401, 403)
        response = client.get(url, headers={'Authorization':'Bearer hosted-secret'})
        assert response.status_code == 503
        assert response.json()['detail']['code'] == 'gateway_connections_unavailable'


def test_account_gateway_without_executor_returns_unavailable_after_login():
    from test_user_auth_http import _make_account_app
    app, _, _, _ = _make_account_app(bootstrap_secret='init-secret')
    url = '/api/v1/threads/thr_auth_seed/gateways'
    with TestClient(app) as client:
        assert client.get(url).status_code == 401
        response = client.post('/api/v1/auth/bootstrap', json={
            'username':'admin', 'display_name':'Admin', 'password':'AdminPass123!',
            'bootstrap_secret':'init-secret',
        })
        assert response.status_code == 201
        response = client.get(url, headers={'Capstone-Thread-Version':'2'})
        assert response.status_code == 503
        assert response.json()['detail']['code'] == 'gateway_connections_unavailable'


@pytest.mark.parametrize('stage,may_manage', [('local', True), ('cloud-development', False), ('user-trial', False)])
def test_open_thread_selection_scopes_hosted_anonymous_default_changes(monkeypatch, stage, may_manage):
    from capstone_agent.host_api import create_host_app
    from test_thread_http_api import _Ledger, WorkerRegistry

    monkeypatch.setenv('CAPSTONE_DEPLOYMENT_STAGE', stage)
    service, thread = empty_service()
    calls = []

    class Executor:
        default = 'one'

        def gateway_connections(self):
            return {'schema': 'capstone-gateway-connections/1', 'revision': 1,
                    'checking': False, 'selected_id': self.default,
                    'entries': [{'id': name, 'label': name, 'url': f'http://{name}.example/mcp',
                                 'status': 'connected'} for name in ('one', 'two')]}

        def thread_gateway_publication(self, binding=None, *, refresh=False):
            identifier = (binding or {}).get('connection_id') or self.default
            return publication(identifier, 'instance-' + identifier)

        def control_gateway_connections(self, action, document):
            calls.append(action)
            if action == 'select':
                self.default = document['id']
            return self.gateway_connections()

    executor = Executor()
    app = create_host_app(_Ledger(), WorkerRegistry(()), operator_token='hosted-secret',
        allowed_hosts={'localhost'}, allowed_origins={'http://localhost:5173'},
        thread_open_access=True, thread_service=service, native_artifact_executor=executor)
    with TestClient(app, base_url='http://localhost', headers={'Capstone-Thread-Version':'2'}) as client:
        session = client.post(f'/api/v1/threads/{thread}/gateways/select', json={'id': 'two'})
        assert session.status_code == 200 and session.json()['selected_id'] == 'two'
        assert service.read_thread_gateway(thread)['connection_id'] == 'two'
        default = client.get('/api/v1/workspace/gateways').json()['selected_id']
        assert default == 'one'
        assert calls == []
        for action, body in [('refresh', {}), ('reload', {}), ('select', {'id':'one'})]:
            response = client.post('/api/v1/workspace/gateways/' + action, json=body)
            assert response.status_code == (200 if may_manage else 403)
        before = len(calls)
        result = client.post('/api/v1/workspace/gateways/select', json={'id':'two'},
                             headers={'Authorization': 'Bearer hosted-secret'})
        assert result.status_code == 200
        assert len(calls) == before + 1 and executor.default == 'two'


def test_session_selection_stays_scoped_and_locks_after_gateway_access():
    from capstone_agent.pi_delegation import HOST_VERIFIED_GATEWAY_EVENT
    service, thread = empty_service()
    class Executor:
        default = 'one'
        calls = []
        controls = []
        unavailable = None
        def gateway_connections(self):
            return {'schema':'capstone-gateway-connections/1','revision':1,'checking':False,'selected_id':self.default,
                    'entries':[{'id':name,'label':name,'url':'http://'+name+'.example/mcp','status':'connected'} for name in ('one','two')]}
        def thread_gateway_publication(self, binding=None, *, refresh=False):
            name = (binding or {}).get('connection_id') or self.default
            self.calls.append((name,refresh))
            if name == self.unavailable:
                from capstone_agent.pi_delegation import PiHTTPFailure
                raise PiHTTPFailure(503, 'gateway_transport_failed')
            return publication(name, 'instance-'+name)
        def control_gateway_connections(self, action, document):
            self.controls.append((action, dict(document)))
            if action == 'select':
                self.default = document['id']
            return self.gateway_connections()
    executor = Executor()
    app = FastAPI()
    def authorize(request):
        if request.headers.get('Authorization') != 'Bearer operator':
            raise HTTPException(401)
    register_gateway_connection_routes(app, executor_provider=lambda:executor, authorize=authorize, can_manage_registry=lambda _: True, thread_service=service)
    base = '/api/v1/threads/'+thread+'/gateways'
    with TestClient(app) as client:
        assert client.get(base).status_code == 401
        client.headers['Authorization']='Bearer operator'
        initial = client.get(base).json()
        assert initial['default_id'] == 'one' and 'selected_id' not in initial
        assert service.read_thread_gateway(thread) is None
        assert executor.calls == []
        selected = client.post(base+'/select',json={'id':'two'})
        assert selected.status_code == 200
        assert selected.json()['selected_id'] == 'two'
        assert selected.json()['default_id'] == 'one'
        assert selected.json()['locked'] is False
        assert next(item for item in selected.json()['entries'] if item['id']=='two')['identity']['available'] is True
        assert executor.default == 'one'
        assert executor.controls == []
        receipt1 = service.submit_gateway_command(message(thread), publication('two','instance-two'))
        assert receipt1.status == 'accepted'
        busy = client.post(base+'/select', json={'id':'one'})
        assert busy.status_code == 409 and busy.json()['detail']['code'] == 'gateway_connection_busy'
        claim = service.claim_attempt('worker-one', lease_seconds=30)
        assert claim is not None
        service.finish_attempt(claim, phase='completed', payload={'answer': 'ordinary'})
        unlocked = client.get(base).json()
        assert unlocked['locked'] is False and unlocked['selected_id'] == 'two'
        count = len(executor.calls)
        switched = client.post(base+'/select',json={'id':'one'})
        assert switched.status_code == 200
        assert switched.json()['selected_id'] == 'one'
        assert executor.default == 'one'
        assert ('one', True) in executor.calls[count:]
        assert client.post(base+'/refresh',json={}).status_code == 200
        assert executor.calls[-1] == ('one',True)
        confirmed = client.get(base).json()
        assert confirmed['default_id'] == confirmed['selected_id'] == 'one'
        assert service.read_thread_gateway(thread)['connection_id'] == 'one'
        assert executor.calls[-1] == ('one', False)
        executor.unavailable = 'two'
        failed = client.post(base+'/select', json={'id':'two'})
        assert failed.status_code == 503
        assert failed.json()['detail']['code'] == 'gateway_transport_failed'
        assert service.read_thread_gateway(thread)['connection_id'] == 'one'
        assert executor.default == 'one'
        work_id = receipt1.target['id']
        expected_rev = service.snapshot(thread).works[0]['revision']
        assert service.submit_gateway_command(message(thread, 'two', expected=expected_rev, work_id=work_id), publication('one', 'instance-one')).status == 'accepted'
        gw_claim = service.claim_attempt('worker-gw', lease_seconds=30)
        assert gw_claim is not None
        service.append_runtime_event(gw_claim, event_type='runtime_event', payload={'gateway_event_provenance': HOST_VERIFIED_GATEWAY_EVENT})
        service.finish_attempt(gw_claim, phase='completed', payload={'answer': 'gw done'})
        locked_snap = client.get(base).json()
        assert locked_snap['locked'] is True
        rejected = client.post(base+'/select', json={'id':'two'})
        assert rejected.status_code == 409
        assert rejected.json()['detail']['code'] == 'gateway_session_locked'


def test_global_default_update_guides_unbound_sessions_without_moving_bound_sessions():
    current, thread = empty_service()
    bound, bound_thread = empty_service()
    fresh, fresh_thread = empty_service()
    from capstone_agent.thread_gateway import publication_binding
    bound.select_thread_gateway(bound_thread, publication_binding(publication('remote', 'instance-remote')))
    class Executor:
        default = 'remote'
        controls = []
        def gateway_connections(self):
            return {'schema':'capstone-gateway-connections/1','revision':2,'checking':False,'selected_id':self.default,
                    'entries':[{'id':'remote','label':'三区研发','url':'http://remote.example/mcp','status':'disconnected','error':'gateway_timeout'},
                               {'id':'local','label':'本机联调','url':'http://local.example/mcp','status':'connected'}]}
        def thread_gateway_publication(self, binding=None, *, refresh=False):
            name = (binding or {}).get('connection_id') or self.default
            return publication(name, 'instance-'+name)
        def control_gateway_connections(self, action, document):
            self.controls.append((action, dict(document)))
            self.default = document['id']
            return self.gateway_connections()
    executor = Executor()
    def client_for(service):
        app = FastAPI()
        register_gateway_connection_routes(app, executor_provider=lambda: executor, authorize=lambda request: None, can_manage_registry=lambda _: True, thread_service=service)
        return TestClient(app)
    with client_for(current) as client, client_for(bound) as kept, client_for(fresh) as later:
        unbound = client.get('/api/v1/threads/'+thread+'/gateways').json()
        assert unbound['default_id'] == 'remote' and 'selected_id' not in unbound
        selected = client.post('/api/v1/threads/'+thread+'/gateways/select', json={'id':'local'})
        assert selected.status_code == 200
        assert selected.json()['selected_id'] == 'local'
        assert selected.json()['default_id'] == 'remote'
        assert executor.controls == []
        still_default = later.get('/api/v1/threads/'+fresh_thread+'/gateways').json()
        assert still_default['default_id'] == 'remote' and 'selected_id' not in still_default
        updated_default = client.post('/api/v1/workspace/gateways/select', json={'id':'local'})
        assert updated_default.status_code == 200 and updated_default.json()['selected_id'] == 'local'
        opened = later.get('/api/v1/threads/'+fresh_thread+'/gateways').json()
        assert opened['default_id'] == 'local' and 'selected_id' not in opened
        assert fresh.read_thread_gateway(fresh_thread) is None
        assert next(item for item in opened['entries'] if item['id']=='local')['label'] == '本机联调'
        preserved = kept.get('/api/v1/threads/'+bound_thread+'/gateways').json()
        assert preserved['selected_id'] == 'remote'
        assert bound.read_thread_gateway(bound_thread)['connection_id'] == 'remote'


@pytest.mark.parametrize('selected', [False, True])
def test_busy_registry_keeps_the_session_and_the_default(selected):
    service, thread = empty_service()
    class Executor:
        default = 'remote'
        def gateway_connections(self):
            return {'schema':'capstone-gateway-connections/1','revision':2,'checking':False,'selected_id':self.default,
                    'entries':[{'id':'remote','label':'三区研发','url':'http://remote.example/mcp','status':'connected'},
                               {'id':'local','label':'本机联调','url':'http://local.example/mcp','status':'connected'}]}
        def thread_gateway_publication(self, binding=None, *, refresh=False):
            name = (binding or {}).get('connection_id') or self.default
            return publication(name, 'instance-'+name)
        def control_gateway_connections(self, action, document):
            from capstone_agent.pi_delegation import PiHTTPFailure
            raise PiHTTPFailure(409, 'gateway_connections_busy')
    executor = Executor()
    app = FastAPI()
    register_gateway_connection_routes(app, executor_provider=lambda: executor, authorize=lambda request: None, can_manage_registry=lambda _: True, thread_service=service)
    base = '/api/v1/threads/'+thread+'/gateways'
    with TestClient(app) as client:
        ws_failed = client.post('/api/v1/workspace/gateways/select', json={'id':'local'})
        assert ws_failed.status_code == 409
        assert ws_failed.json()['detail']['code'] == 'gateway_connections_busy'
        if selected:
            assert client.post(base+'/select', json={'id': 'remote'}).status_code == 200
        before = service.read_thread_gateway(thread)
        assert service.submit_gateway_command(message(thread), publication('remote', 'instance-remote')).status == 'accepted'
        thread_busy = client.post(base+'/select', json={'id':'local'})
        assert thread_busy.status_code == 409
        assert thread_busy.json()['detail']['code'] == 'gateway_connection_busy'
        assert executor.default == 'remote'
        assert service.read_thread_gateway(thread) == before
        current = client.get(base).json()
        assert current['default_id'] == 'remote'
        if selected:
            assert current['selected_id'] == before['connection_id'] == 'remote'
        else:
            assert before is None and 'selected_id' not in current


def test_new_session_read_returns_registered_gateway_without_live_reload():
    service, thread = empty_service()
    class Executor:
        calls = []
        def gateway_connections(self):
            return {'schema':'capstone-gateway-connections/1','revision':4,'checking':False,'selected_id':'remote',
                    'entries':[{'id':'remote','label':'三区研发','url':'http://remote.example/mcp','status':'disconnected','error':'gateway_timeout'},
                               {'id':'local','label':'本机联调','url':'http://local.example/mcp','status':'connected'}]}
        def thread_gateway_publication(self, binding=None, *, refresh=False):
            self.calls.append(refresh)
            from capstone_agent.pi_delegation import PiHTTPFailure
            raise PiHTTPFailure(503, 'gateway_timeout')
    executor = Executor()
    app = FastAPI()
    register_gateway_connection_routes(app, executor_provider=lambda: executor, authorize=lambda request: None, can_manage_registry=lambda _: True, thread_service=service)
    base = '/api/v1/threads/' + thread + '/gateways'
    with TestClient(app) as client:
        body = client.get(base).json()
        assert body['default_id'] == 'remote' and 'selected_id' not in body
        assert body['locked'] is False
        remote = next(item for item in body['entries'] if item['id'] == 'remote')
        assert remote['label'] == '三区研发' and remote['status'] == 'disconnected' and remote['error'] == 'gateway_timeout'
        assert executor.calls == []
        failed = client.post(base + '/refresh', json={})
        assert failed.status_code == 503 and failed.json()['detail']['code'] == 'gateway_timeout'
        assert executor.calls == [True]


@pytest.mark.parametrize("pinned", [True, False])
def test_message_can_proceed_without_granting_a_missing_gateway(pinned):
    from capstone_agent.host_api import create_host_app
    from capstone_agent.thread_gateway import publication_binding
    from test_thread_http_api import _Ledger, WorkerRegistry
    from capstone_agent.pi_delegation import PiHTTPFailure

    service, thread = empty_service()
    if pinned:
        service.select_thread_gateway(thread, publication_binding(publication()))
        service.lock_thread_gateway(thread)
    prior = service.read_thread_gateway(thread)
    reads = []

    class Offline:
        def thread_gateway_publication(self, binding=None, *, refresh=False, cached_only=False):
            reads.append((binding, refresh, cached_only))
            raise PiHTTPFailure(503, 'gateway_timeout')

    app = create_host_app(_Ledger(), WorkerRegistry(()), operator_token='hosted-secret',
        allowed_hosts={'localhost'}, allowed_origins={'http://localhost:5173'},
        thread_open_access=True, thread_service=service, native_artifact_executor=Offline())
    with TestClient(app, base_url='http://localhost', headers={'Capstone-Thread-Version':'2'}) as client:
        url = '/api/v1/threads/' + thread + '/commands'
        response = client.post(url, json=message(thread))
        assert response.status_code == 202 and response.json()["status"] == "accepted"
        assert reads == [(prior, False, True)]
        first = service.claim_attempt('first', 30)
        frozen = first.submission['_native_execution']['capability']['data_gateway']
        assert frozen['available'] is False and "catalog" not in frozen
        assert frozen['session_binding']['instance_id'] == ('instance-one' if pinned else None)
        assert frozen['session_binding']['locked'] == pinned
        assert "hosted-secret" not in str(first.submission)
        service.finish_attempt(first, phase='completed', payload={'answer': 'Done'})
        work = service.snapshot(thread).works[0]
        second = client.post(url, json=message(thread, 'two', work['revision'], work['work_id']))
        assert second.status_code == 202 and second.json()["status"] == "accepted"
        if pinned:
            assert service.read_thread_gateway(thread) == prior
