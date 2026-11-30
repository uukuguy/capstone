from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import pytest

from capstone_agent.network_policy_http import register_network_policy_routes


@pytest.mark.parametrize('stage,anonymous_can_change', [
    ('local', True), ('cloud-development', False), ('user-trial', False),
])
def test_open_workbench_only_grants_global_policy_changes_locally(monkeypatch, stage, anonymous_can_change):
    from capstone_agent.host_api import create_host_app
    from test_thread_http_api import _Ledger, WorkerRegistry, _service

    monkeypatch.setenv('CAPSTONE_DEPLOYMENT_STAGE', stage)
    calls = []

    class Executor:
        def network_policy(self):
            return {'external_access': False, 'enforced': True}

        def set_network_policy(self, enabled):
            calls.append(enabled)
            return {'external_access': enabled, 'enforced': True}

    app = create_host_app(_Ledger(), WorkerRegistry(()), operator_token='hosted-secret',
        allowed_hosts={'localhost'}, allowed_origins={'http://localhost:5173'},
        thread_service=_service(), thread_open_access=True, native_artifact_executor=Executor())
    with TestClient(app, base_url='http://localhost') as client:
        path = '/api/v1/network-policy'
        assert client.get(path).json()['can_change'] is anonymous_can_change
        response = client.post(path, json={'external_access': True})
        assert response.status_code == (200 if anonymous_can_change else 403)
        assert calls == ([True] if anonymous_can_change else [])
        headers = {'Authorization': 'Bearer hosted-secret'}
        assert client.get(path, headers=headers).json()['can_change'] is True
        assert client.post(path, headers=headers, json={'external_access': False}).status_code == 200
        assert calls[-1] is False


def test_application_switch_uses_executor_confirmed_state():
    class Executor:
        enabled = False
        def network_policy(self):
            return {'external_access': self.enabled, 'enforced': True}
        def set_network_policy(self, enabled):
            self.enabled = enabled
            return self.network_policy()
    app = FastAPI()
    executor = Executor()
    register_network_policy_routes(app, executor_provider=lambda: executor, authorize=lambda _: None, can_change=lambda _: True)
    client = TestClient(app)
    path = '/api/v1/network-policy'
    assert client.get(path).json()['external_access'] is False
    assert client.post(path, json={'external_access': True}).json()['external_access'] is True
    assert client.post(path, json={'external_access': 'false'}).status_code == 400
    assert executor.enabled is True
    assert client.post(path, json={'external_access': False}).json()['external_access'] is False


def test_unavailable_is_not_reported_as_enforced_off():
    app = FastAPI()
    register_network_policy_routes(app, executor_provider=lambda: None, authorize=lambda _: None, can_change=lambda _: True)
    assert TestClient(app).get('/api/v1/network-policy').status_code == 503


def test_scripted_demo_cannot_read_or_change_global_policy():
    def deny(_):
        raise HTTPException(403, 'not permitted')
    app = FastAPI()
    register_network_policy_routes(app, executor_provider=lambda: None, authorize=deny, can_change=lambda _: False)
    client = TestClient(app)
    assert client.get('/api/v1/network-policy').status_code == 403
    assert client.post('/api/v1/network-policy', json={'external_access': True}).status_code == 403
