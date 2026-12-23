"""Application-owned, durable conversation gateway identity."""
from contextvars import ContextVar
from copy import deepcopy
import logging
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
    if isinstance(publication, dict) and publication.get('session_bound') is False:
        return None
    return publication_binding(publication, locked=True)


def execution_publication(executor, saved, registry_store=None):
    """Freeze an existing publication only. Loss of one capability cannot block an instruction."""
    from .gateway_connections_http import sync_executor_gateway_registry
    try:
        if registry_store is not None:
            sync_executor_gateway_registry(executor, registry_store)
        current = executor.thread_gateway_publication(saved, cached_only=True)
        if isinstance(current, dict) and current.get("available") is True:
            return current
        reason = "not_configured" if isinstance(current, dict) and current.get("reason") == "not_configured" else "gateway_unavailable"
    except Exception as error:
        # A failing connector may include private connection details. Record its
        # class, keep the selected source, and grant no catalog or tools.
        logging.getLogger(__name__).warning("Gateway publication unavailable. Failure type %s", type(error).__name__)
        reason = "gateway_unavailable"
    selected = saved or {}
    return {"available": False, "reason": reason, "connection_id": selected.get("connection_id"),
            "identity": {"instance_id": selected["instance_id"]} if selected.get("instance_id") else {}}


def prepare_admission(binding, saved, publication):
    """Keep a locked identity or an already selected unlocked binding; leave unbound sessions gateway-free until access."""
    publication = deepcopy(publication or {})
    already_locked = bool(saved and saved.get('locked') is True)
    selected = publication_binding(publication, locked=already_locked)
    if saved is None:
        value = deepcopy(binding)
        if value is not None:
            publication['session_bound'] = False
            publication['session_binding'] = {key: selected[key] for key in ('connection_id', 'instance_id', 'locked')}
            value['capability']['data_gateway'] = publication
        return value, None, None
    if already_locked:
        assert saved is not None
        if saved.get('instance_id') != selected['instance_id']:
            return None, saved, 'gateway_instance_changed'
        if saved.get('connection_id') and saved['connection_id'] != selected['connection_id']:
            return None, saved, 'gateway_instance_changed'
        selected = {**saved, 'connection_id': saved.get('connection_id') or selected['connection_id'], 'locked': True}
    elif saved and saved.get('connection_id') and saved['connection_id'] != selected['connection_id']:
        return None, saved, 'gateway_instance_changed'
    elif saved and not publication.get("available") and selected["instance_id"] == saved.get("instance_id"):
        selected = deepcopy(saved)
    value = deepcopy(binding)
    if value is not None:
        publication['session_bound'] = True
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
