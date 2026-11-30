"""Publication retries transport failures without executing research again."""
import time
from hashlib import sha256
from types import SimpleNamespace

import pytest

from capstone_agent.delegated_runtime import DelegatedRuntime, PartialArtifactDelivery
from capstone_agent.pi_delegation import PiArtifactTransportUnavailable
from capstone_agent.request_intent import NodeControl


def setup_publication(monkeypatch, retain):
    from capstone_agent import native_artifact_projection as projection
    artifact = {'artifact_id': 'report'}
    monkeypatch.setattr(projection, 'project_native_artifacts', lambda *a, **kw: [artifact])
    monkeypatch.setattr(projection, 'publish_native_artifact', retain)
    runtime = DelegatedRuntime.__new__(DelegatedRuntime)
    runtime._claim = object()
    runtime._artifact_store = object()
    runtime._executor = object()
    runtime.runtime_mode = 'capstone'
    runtime._emit = lambda callback, payload: callback(payload)
    return runtime, artifact


def test_publication_recovers_same_file_after_connection_loss(monkeypatch):
    attempts, events = [], []
    content = b'verified report'
    def retain(store, executor, artifact, **kwargs):
        attempts.append(artifact)
        if len(attempts) < 3:
            raise PiArtifactTransportUnavailable('interrupted')
        return {"size_bytes": len(content), "sha256": sha256(content).hexdigest()}
    runtime, artifact = setup_publication(monkeypatch, retain)
    runtime._publish_artifacts(SimpleNamespace(task_id='task'),
        SimpleNamespace(parent_attempt_id='attempt', timeout_seconds=2), events.append,
        NodeControl(lambda: None, time.monotonic() + 2))
    assert attempts == [artifact] * 3
    assert [e.get('child_status') for e in events] == [
        'transport_interrupted', None, 'transport_restored']
    assert events[1]['event_type'] == 'native_artifact_published'
    assert events[1]['payload']['artifact'] == {
        **artifact,
        'verified_prefix': {'size_bytes': len(content), 'sha256': sha256(content).hexdigest()},
    }


@pytest.mark.parametrize('error', [OSError('identity changed'), InterruptedError('cancelled')])
def test_permanent_failure_or_user_cancel_never_publishes(monkeypatch, error):
    calls, events = [], []
    def retain(*args, **kwargs):
        calls.append(1)
        raise error
    runtime, _ = setup_publication(monkeypatch, retain)
    cancelled = isinstance(error, InterruptedError)
    with pytest.raises(InterruptedError if cancelled else PartialArtifactDelivery) as caught:
        runtime._publish_artifacts(SimpleNamespace(task_id='task'),
            SimpleNamespace(parent_attempt_id='attempt', timeout_seconds=2), events.append,
            NodeControl(lambda: None, time.monotonic() + 2))
    assert calls == [1]
    if cancelled:
        assert events == []
    else:
        assert caught.value.__cause__ is error
        assert [event['child_status'] for event in events] == ['artifact_transfer_failed']
        assert events[0]['artifact_id'] == 'report'


def test_user_can_cancel_during_transfer_recovery(monkeypatch):
    events = []
    def retain(*args, **kwargs):
        raise PiArtifactTransportUnavailable('interrupted')
    runtime, _ = setup_publication(monkeypatch, retain)
    def cancel():
        if events:
            raise InterruptedError('cancelled')
    with pytest.raises(InterruptedError):
        runtime._publish_artifacts(SimpleNamespace(task_id='task'),
            SimpleNamespace(parent_attempt_id='attempt', timeout_seconds=2), events.append,
            NodeControl(cancel, time.monotonic() + 2))
    assert len(events) == 1
    assert events[0]['child_status'] == 'transport_interrupted'
