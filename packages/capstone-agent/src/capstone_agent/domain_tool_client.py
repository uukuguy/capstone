"""Fetch a configured Domain Pack's published tools and relay one call.

The general executor does not import a Domain Pack. Each family worker
publishes its own catalog and executes the call.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request

from .internal_http import urlopen


def _wake_token(operator_token: str) -> str:
    return hmac.new(operator_token.encode(), b'capstone-worker-wake-v1', hashlib.sha256).hexdigest()


def domain_tool_origins(value: str | None = None) -> dict[str, str]:
    configured = os.environ.get('CAPSTONE_DOMAIN_TOOL_ORIGINS', '') if value is None else value
    origins = {}
    for entry in configured.split(','):
        if not entry.strip():
            continue
        family, separator, origin = entry.partition('=')
        parsed = urlsplit(origin)
        if (not separator or not family or family in origins
                or parsed.scheme not in {'http', 'https'} or not parsed.hostname
                or parsed.username or parsed.password or parsed.path not in {'', '/'}
                or parsed.query or parsed.fragment):
            raise ValueError('domain tool origins are invalid')
        origins[family] = origin.rstrip('/')
    return origins


def _request(origin: str, path: str, token: str, *, body: bytes | None = None, timeout: float = 10):
    header = {'Authorization': 'Bearer ' + _wake_token(token)}
    if body is not None:
        header['Content-Type'] = 'application/json'
    request = Request(origin + path, data=body, method='POST' if body is not None else 'GET', headers=header)
    with urlopen(request, timeout=timeout) as response:
        raw = response.read(2 * 1024 * 1024 + 1)
        if len(raw) > 2 * 1024 * 1024:
            raise ValueError('domain tool response exceeds bounds')
        document = json.loads(raw.decode('utf-8'))
    if not isinstance(document, dict):
        raise ValueError('domain tool response is invalid')
    return document


def fetch_domain_catalog(origin: str, token: str, profile: dict):
    """Return one worker catalog, or None when that pack is not published here."""

    query = urlencode({'profile_id': profile['profile_id'], 'profile_version': profile['profile_version']})
    try:
        document = _request(origin, '/domain-tools/catalog?' + query, token)
    except (HTTPError, URLError, TimeoutError, OSError, ValueError):
        return None
    tools = document.get('tools')
    hashes = document.get('tool_hashes')
    if (document.get('schema') != 'capstone-domain-tool-catalog/1'
            or document.get('profile_id') != profile['profile_id']
            or document.get('profile_version') != profile['profile_version']
            or document.get('implementation_family') != profile['implementation_family']
            or not isinstance(tools, dict) or not isinstance(hashes, dict)
            or set(tools) != set(hashes) or not tools):
        return None
    allowed_keys = {'description', 'inputSchema', 'accepts_workspace_files'}
    for name, schema in tools.items():
        if (not isinstance(name, str) or not name or len(name) > 128
                or not isinstance(schema, dict)
                or not {'description', 'inputSchema'} <= set(schema) <= allowed_keys
                or ('accepts_workspace_files' in schema and type(schema['accepts_workspace_files']) is not bool)
                or not isinstance(schema.get('description'), str) or not schema['description']
                or not isinstance(schema.get('inputSchema'), dict)
                or not isinstance(hashes.get(name), str) or len(hashes[name]) != 64):
            return None
    return {'tools': tools, 'tool_hashes': hashes}


def load_domain_tool_catalogs(grant: dict, *, origins: dict[str, str] | None = None, token: str | None = None):
    """Load published tools for the granted packs. A missing worker omits that pack."""

    selected = origins if origins is not None else domain_tool_origins()
    secret = os.environ.get('CAPSTONE_OPERATOR_TOKEN', '') if token is None else token
    if not secret:
        return {}, {}, []
    tools, hashes, routes, mounted = {}, {}, {}, []
    for profile in grant['profiles']:
        origin = selected.get(profile['implementation_family'])
        if origin is None:
            continue
        catalog = fetch_domain_catalog(origin, secret, profile)
        if catalog is None:
            continue
        mounted.append(profile['profile_id'] + '@' + profile['profile_version'])
        for name, schema in catalog['tools'].items():
            if name in tools:
                continue
            tools[name] = schema
            hashes[name] = catalog['tool_hashes'][name]
            routes[name] = origin
    return {'tools': tools, 'tool_hashes': hashes}, routes, mounted


def invoke_domain_tool(origin: str, token: str, body: dict) -> dict:
    try:
        document = _request(origin, '/domain-tools/invoke', token, body=json.dumps(body).encode(), timeout=180)
    except (HTTPError, URLError, TimeoutError, OSError, ValueError):
        return {'ok': False, 'error': {'message': 'domain tool call failed'}}
    if document.get('ok') is True and isinstance(document.get('result'), dict):
        return document
    if document.get('ok') is False and isinstance(document.get('error'), dict):
        return document
    return {'ok': False, 'error': {'message': 'domain tool call failed'}}


def project_task_diagram(structural, catalog, model_context, references, tool_calls=(), *, focused=False):
    from .domain_tool_grant import domain_tool_grant
    from .network_diagram import normalize_network_diagram, normalize_network_projection
    from .structural_context import management_for

    token = os.environ.get('CAPSTONE_OPERATOR_TOKEN', '')
    grant = domain_tool_grant(catalog, model_context)
    management = management_for(structural)
    if not token or not grant or management is None:
        return None
    origins = domain_tool_origins(os.environ.get('CAPSTONE_FAMILY_HEALTH_URLS', ''))
    refs = tuple(ref for receipt in references for key in ('result_refs', 'evidence_refs') for ref in receipt[key])
    result_refs = {ref for receipt in references for ref in receipt['result_refs']}
    diagrams = []
    preferred_family = getattr(model_context, 'implementation_family', None)
    for family in dict.fromkeys(profile['implementation_family'] for profile in grant['profiles']):
        if family not in origins:
            continue
        origin = origins[family]
        body = {'management': management, 'references': references}
        if focused:
            body['focused'] = True
        if focused and tool_calls and result_refs:
            tools, _, _ = load_domain_tool_catalogs(
                {'profiles': [profile for profile in grant['profiles'] if profile['implementation_family'] == family]},
                origins=origins, token=token)
            published = tools.get('tools', {})
            body['tool_calls'] = [
                call for call in tool_calls
                if call['name'] in published
                and isinstance(reference := call['arguments'].get('result_ref'), str)
                and reference in result_refs
            ]
        try:
            diagram = _request(origin, '/domain-tools/task-diagram', token, body=json.dumps(body).encode(), timeout=10)
            normalized = (normalize_network_projection(diagram, admitted_refs=refs) if focused
                          else normalize_network_diagram(diagram))
            diagrams.append((family, normalized))
        except (OSError, TypeError, ValueError):
            continue
    if len(diagrams) == 1:
        return diagrams[0][1]
    if preferred_family:
        matched = [item for family, item in diagrams if family == preferred_family]
        if len(matched) == 1:
            return matched[0]
    return None


def recover_legacy_authority_inputs(receipts, grant, checkpoint):
    from .structural_context import checked_authority_references

    token = os.environ.get('CAPSTONE_OPERATOR_TOKEN', '')
    if not receipts or not grant or not token:
        return []
    origins = domain_tool_origins(os.environ.get('CAPSTONE_FAMILY_HEALTH_URLS', ''))
    families = dict.fromkeys(item['implementation_family'] for item in grant['profiles'])
    inputs = []
    for receipt in receipts:
        for family in families:
            if family not in origins:
                continue
            checkpoint()
            try:
                saved = _request(origins[family], '/domain-tools/recover', token,
                                 body=json.dumps(receipt).encode(), timeout=3)
                references = checked_authority_references(saved)
            except (OSError, ValueError):
                continue
            inputs.append({'owner': {'legacy_task': receipt['task_id']}, **references})
    checkpoint()
    return inputs
