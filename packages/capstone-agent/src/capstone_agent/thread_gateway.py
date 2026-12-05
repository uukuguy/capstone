"""Application-owned, durable conversation gateway identity."""
from contextvars import ContextVar
from copy import deepcopy
from typing import Any, Callable

admission_gateway = ContextVar('thread_gateway_publication', default=None)


def publication_binding(publication, *, locked=False):
    from .thread_input_catalog import public_gateway_identity
    publication = publication or {}
    instance = publication.get('identity', {}).get('instance_id')
    connection = publication.get('connection_id')
    return {'connection_id': connection, 'instance_id': instance, 'locked': locked,
            'identity': public_gateway_identity(publication) or {}}


def historical_binding(submission):
    publication = (submission or {}).get('_native_execution', {}).get('capability', {}).get('data_gateway', {})
    return publication_binding(publication, locked=True)


def prepare_admission(binding, saved, publication):
    """Keep a locked identity or an already selected unlocked binding; update tool publication."""
    publication = deepcopy(publication or {})
    already_locked = bool(saved and saved.get('locked') is True)
    selected = publication_binding(publication, locked=already_locked)
    if already_locked:
        assert saved is not None
        if saved.get('instance_id') != selected['instance_id']:
            return None, saved, 'gateway_instance_changed'
        if saved.get('connection_id') and saved['connection_id'] != selected['connection_id']:
            return None, saved, 'gateway_instance_changed'
        selected = {**saved, 'connection_id': saved.get('connection_id') or selected['connection_id'], 'locked': True}
    elif saved and saved.get('connection_id') != selected['connection_id']:
        return None, saved, 'gateway_instance_changed'
    value = deepcopy(binding)
    if value is not None:
        publication['session_binding'] = {key: selected[key] for key in ('connection_id', 'instance_id', 'locked')}
        value['capability']['data_gateway'] = publication
    return value, selected, None


class ThreadGatewayOwner:
    _native_binding: dict[str, Any] | None
    submit_command: Callable
    def submit_gateway_command(self, command, publication):
        token = admission_gateway.set(publication)
        try:
            return self.submit_command(command)
        finally:
            admission_gateway.reset(token)

    def gateway_admission(self, saved):
        publication = admission_gateway.get()
        if publication is None:
            publication = (self._native_binding or {}).get('capability', {}).get('data_gateway', {})
        return prepare_admission(self._native_binding, saved, publication)
