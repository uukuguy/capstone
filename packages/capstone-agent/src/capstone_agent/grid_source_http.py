"""Authenticated App routes for source displays; never agent calculation tools."""
import hashlib
import json
import threading
import time

import httpx
from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool

from .gateway_discovery_map import bootstrap_directory_observation, directory_facts
from .grid_source_topology import GridSourceError, REQUEST_BYTES, PAGE_BYTES, checked_topology_request
from .pi_delegation import PiHTTPFailure
from .grid_electrical_view import ElectricalViewError, checked_electrical_request


_BOOTSTRAP_CACHE_LIMIT = 512
_PROFILE_POPULATED_TTL = 60.0
_PROFILE_EMPTY_TTL = 30.0


def register_grid_source_routes(app, *, executor_provider, authorize, thread_service=None,
                               gateway_map_store=None, alignment_card_store=None,
                               gateway_dossier_store=None, authorize_knowledge=None):
    knowledge_auth = authorize_knowledge or authorize
    bootstrap_lock = threading.Lock()
    bootstrap_checked: dict[tuple[str, str, str, str], str] = {}
    profile_cache: dict[tuple[str, str], tuple[float, dict | None]] = {}
    directory_cache: dict[tuple[str, str, str, str], tuple[float, dict]] = {}
    def session_binding(request):
        thread_id = request.path_params.get('thread_id') if request is not None else None
        if thread_id is None:
            return None
        if thread_service is None:
            raise HTTPException(503, 'thread_service_unavailable')
        saved = thread_service.read_thread_gateway(thread_id)
        publication = executor_provider().thread_gateway_publication(saved)
        return {'connection_id': publication.get('connection_id'), 'instance_id': publication.get('identity', {}).get('instance_id')}

    async def electrical_invoke(operation, document=None, *, request=None):
        if operation != 'models':
            try:
                document = checked_electrical_request(operation, document)
            except ElectricalViewError as error:
                raise HTTPException(error.status, error.detail()) from None
        method = getattr(executor_provider(), 'grid_electrical_' + operation, None)
        if not callable(method):
            error = ElectricalViewError('grid_electrical_unavailable')
            raise HTTPException(error.status, error.detail())
        try:
            binding = await run_in_threadpool(session_binding, request)
            result = (await run_in_threadpool(executor_provider().session_grid_source, binding, 'electrical_'+operation, document)
                      if binding is not None else await run_in_threadpool(method, *([] if document is None else [document])))
            if not isinstance(result, dict) or len(json.dumps(result, allow_nan=False).encode()) > PAGE_BYTES:
                raise ValueError()
            return result
        except PiHTTPFailure as cause:
            error = ElectricalViewError(cause.diagnostic['protocol_code'])
            raise HTTPException(error.status, error.detail()) from None
        except ElectricalViewError as error:
            raise HTTPException(error.status, error.detail()) from None
        except (httpx.HTTPError, ValueError, RuntimeError, OSError, TimeoutError):
            error = ElectricalViewError('grid_electrical_observation_unavailable')
            raise HTTPException(error.status, error.detail()) from None

    async def invoke(name, *arguments, request=None):
        executor = executor_provider()
        method = getattr(executor, name, None)
        if not callable(method):
            raise HTTPException(503, 'grid_source_unavailable')
        try:
            binding = await run_in_threadpool(session_binding, request)
            result = (await run_in_threadpool(executor.session_grid_source, binding, name.removeprefix('grid_source_'), arguments[0] if arguments else None)
                      if binding is not None else await run_in_threadpool(method, *arguments))
            if not isinstance(result, dict) or len(json.dumps(result, allow_nan=False).encode()) > PAGE_BYTES:
                raise ValueError()
            return result
        except PiHTTPFailure as error:
            code = error.diagnostic['protocol_code']
            status = 409 if code == 'grid_source_view_changed' else 400 if code == 'grid_source_request_invalid' else 503
            raise HTTPException(status, code if code.startswith('grid_source_') else 'grid_source_unavailable') from None
        except (httpx.HTTPError, ValueError, RuntimeError, OSError, TimeoutError):
            raise HTTPException(503, 'grid_source_unavailable') from None

    async def body(request):
        data = bytearray()
        async for part in request.stream():
            data.extend(part)
            if len(data) > REQUEST_BYTES:
                raise HTTPException(400, 'grid_source_request_invalid')
        try:
            value = json.loads(data)
            if not isinstance(value, dict):
                raise ValueError()
            return value
        except (ValueError, UnicodeDecodeError):
            raise HTTPException(400, 'grid_source_request_invalid') from None

    async def electrical_body(request):
        try:
            return await body(request)
        except HTTPException:
            error = ElectricalViewError('grid_electrical_request_invalid')
            raise HTTPException(error.status, error.detail()) from None

    @app.get('/api/v1/grid-sources')
    async def catalog(request: Request):
        authorize(request)
        return await invoke('grid_source_catalog', request=request)

    @app.get('/api/v1/grid-sources/data-gateway/scopes')
    async def scopes(request: Request):
        authorize(request)
        return await invoke('grid_source_scopes', request=request)

    @app.post('/api/v1/grid-sources/data-gateway/resolve-scope')
    async def resolve(request: Request):
        authorize(request)
        return await invoke('grid_source_resolve_scope', await body(request), request=request)

    @app.post('/api/v1/grid-sources/data-gateway/topology')
    async def topology(request: Request):
        authorize(request)
        try:
            document = checked_topology_request(await body(request))
        except GridSourceError:
            raise HTTPException(400, 'grid_source_request_invalid') from None
        return await invoke('grid_source_topology', document, request=request)

    @app.get('/api/v1/grid-sources/data-gateway/electrical/models')
    async def electrical_models(request: Request):
        authorize(request)
        return await electrical_invoke('models', request=request)

    @app.post('/api/v1/grid-sources/data-gateway/electrical/open')
    async def electrical_open(request: Request):
        authorize(request)
        return await electrical_invoke('open', await electrical_body(request), request=request)

    @app.post('/api/v1/grid-sources/data-gateway/electrical/read')
    async def electrical_read(request: Request):
        authorize(request)
        return await electrical_invoke('read', await electrical_body(request), request=request)

    @app.post('/api/v1/grid-sources/data-gateway/electrical/job')
    async def electrical_job(request: Request):
        authorize(request)
        return await electrical_invoke('job', await electrical_body(request), request=request)

    @app.get('/api/v1/threads/{thread_id}/gateway-map')
    async def discovery_map(request: Request, after: int = 0, limit: int = 100):
        authorize(request)
        if not 0 <= after < 2**63 or not 1 <= limit <= 100:
            raise HTTPException(400, 'gateway_map_invalid_page')
        if gateway_map_store is not None:
            map_store = gateway_map_store
            def read_pg():
                thread_id = request.path_params.get('thread_id')
                saved = thread_service.read_thread_gateway(thread_id) if (thread_service is not None and thread_id) else None
                if saved and saved.get('connection_id') and saved.get('instance_id'):
                    binding = {'connection_id': saved['connection_id'], 'instance_id': saved['instance_id']}
                else:
                    binding = session_binding(request)
                ws = request.state.workspace_name
                page = map_store.page(ws, binding, after, limit)
                if after == 0 and binding and binding.get('connection_id') and binding.get('instance_id'):
                    if _ensure_atlas_bootstrap(ws, binding):
                        page = map_store.page(ws, binding, after, limit)
                return page
            try:
                return await run_in_threadpool(read_pg)
            except (PiHTTPFailure, httpx.HTTPError, RuntimeError, OSError, TimeoutError, ValueError):
                raise HTTPException(503, 'gateway_map_unavailable') from None
        binding = await run_in_threadpool(session_binding, request)
        args = {'workspace': request.state.workspace_name, 'after': after, 'limit': limit}
        try:
            return await run_in_threadpool(executor_provider().session_grid_source, binding, 'discovery_map', args)
        except (PiHTTPFailure, httpx.HTTPError, RuntimeError, OSError, TimeoutError):
            raise HTTPException(503, 'gateway_map_unavailable') from None

    def card_binding(request):
        thread_id = request.path_params.get('thread_id')
        saved = thread_service.read_thread_gateway(thread_id) if (thread_service is not None and thread_id) else None
        if saved and saved.get('connection_id') and saved.get('instance_id'):
            return {'connection_id': saved['connection_id'], 'instance_id': saved['instance_id']}
        binding = session_binding(request)
        if not binding or not binding.get('connection_id') or not binding.get('instance_id'):
            raise HTTPException(409, 'alignment_cards_gateway_unbound')
        return binding

    async def card_call(request, operation):
        authorize(request)
        store = alignment_card_store
        if store is None:
            raise HTTPException(503, 'alignment_cards_unavailable')
        try:
            return await run_in_threadpool(operation, store, request.state.workspace_name, await run_in_threadpool(card_binding, request))
        except HTTPException:
            raise
        except (PiHTTPFailure, httpx.HTTPError, RuntimeError, OSError, TimeoutError):
            raise HTTPException(503, 'alignment_cards_unavailable') from None
        except ValueError:
            raise HTTPException(400, 'alignment_card_invalid') from None

    @app.get('/api/v1/threads/{thread_id}/alignment-cards')
    async def list_alignment_cards(request: Request):
        return {'cards': await card_call(request, lambda store, ws, binding: store.list(ws, binding))}

    @app.post('/api/v1/threads/{thread_id}/alignment-cards')
    async def save_alignment_card(request: Request):
        from .alignment_memory import checked_card_candidate
        raw = await request.body()
        if len(raw) > 16384:
            raise HTTPException(413, 'alignment_card_too_large')
        try:
            candidate = checked_card_candidate(json.loads(raw))
        except (ValueError, UnicodeError):
            authorize(request)
            raise HTTPException(400, 'alignment_card_invalid') from None
        if candidate['source']['thread_id'] != request.path_params.get('thread_id'):
            authorize(request)
            raise HTTPException(400, 'alignment_card_invalid')
        return {'card': await card_call(request, lambda store, ws, binding: store.save(ws, binding, candidate))}

    @app.delete('/api/v1/threads/{thread_id}/alignment-cards/{card_id}')
    async def delete_alignment_card(request: Request, card_id: str):
        deleted = await card_call(request, lambda store, ws, binding: store.delete(ws, binding, card_id))
        if not deleted:
            raise HTTPException(404, 'alignment_card_not_found')
        return {'deleted': card_id}

    def knowledge_binding(connection_id: str | None, instance_id: str | None, request: Request) -> dict[str, str]:
        if connection_id is not None or instance_id is not None:
            if (not isinstance(connection_id, str) or not isinstance(instance_id, str)
                    or not 0 < len(connection_id) <= 256 or not 0 < len(instance_id) <= 256
                    or any(ord(c) < 32 or ord(c) == 127 for c in connection_id + instance_id)):
                raise HTTPException(400, 'gateway_knowledge_invalid_binding')
            return {'connection_id': connection_id, 'instance_id': instance_id}
        binding = session_binding(request)
        if not binding or not binding.get('connection_id') or not binding.get('instance_id'):
            raise HTTPException(409, 'gateway_knowledge_unbound')
        return {'connection_id': str(binding['connection_id']), 'instance_id': str(binding['instance_id'])}

    @app.get('/api/v1/gateway-knowledge/map')
    async def external_gateway_map(
        request: Request,
        connection_id: str | None = None,
        instance_id: str | None = None,
        after: int = 0,
        limit: int = 100,
    ):
        knowledge_auth(request)
        if not 0 <= after < 2**63 or not 1 <= limit <= 100:
            raise HTTPException(400, 'gateway_map_invalid_page')
        binding = await run_in_threadpool(knowledge_binding, connection_id, instance_id, request)
        ws = request.state.workspace_name
        if gateway_map_store is not None:
            def _read_map_page(store):
                page = store.page(ws, binding, after, limit)
                if after == 0 and _ensure_atlas_bootstrap(ws, binding):
                    page = store.page(ws, binding, after, limit)
                return page
            try:
                return await run_in_threadpool(_read_map_page, gateway_map_store)
            except (PiHTTPFailure, httpx.HTTPError, RuntimeError, OSError, TimeoutError, ValueError):
                raise HTTPException(503, 'gateway_map_unavailable') from None
        args = {'workspace': ws, 'after': after, 'limit': limit}
        try:
            return await run_in_threadpool(executor_provider().session_grid_source, binding, 'discovery_map', args)
        except (PiHTTPFailure, httpx.HTTPError, RuntimeError, OSError, TimeoutError):
            raise HTTPException(503, 'gateway_map_unavailable') from None

    @app.get('/api/v1/gateway-knowledge/alignment-cards')
    async def external_alignment_cards(
        request: Request,
        connection_id: str | None = None,
        instance_id: str | None = None,
    ):
        knowledge_auth(request)
        if alignment_card_store is None:
            raise HTTPException(503, 'alignment_cards_unavailable')
        binding = await run_in_threadpool(knowledge_binding, connection_id, instance_id, request)
        try:
            cards = await run_in_threadpool(alignment_card_store.list, request.state.workspace_name, binding)
            return {'cards': cards}
        except (PiHTTPFailure, httpx.HTTPError, RuntimeError, OSError, TimeoutError):
            raise HTTPException(503, 'alignment_cards_unavailable') from None
        except ValueError:
            raise HTTPException(400, 'alignment_card_invalid') from None

    @app.delete('/api/v1/gateway-knowledge/alignment-cards/{card_id}')
    async def delete_external_alignment_card(
        request: Request,
        card_id: str,
        connection_id: str | None = None,
        instance_id: str | None = None,
    ):
        knowledge_auth(request)
        if alignment_card_store is None:
            raise HTTPException(503, 'alignment_cards_unavailable')
        binding = await run_in_threadpool(knowledge_binding, connection_id, instance_id, request)
        try:
            deleted = await run_in_threadpool(alignment_card_store.delete, request.state.workspace_name, binding, card_id)
        except ValueError:
            raise HTTPException(400, 'alignment_card_invalid') from None
        if not deleted:
            raise HTTPException(404, 'alignment_card_not_found')
        return {'deleted': card_id}

    def _read_directory(binding, source, revision, profile):
        key = (binding['connection_id'], binding['instance_id'], source or '', revision or '')
        now = time.monotonic()
        with bootstrap_lock:
            cached = directory_cache.get(key)
        if cached and now < cached[0] and matches(profile, cached[1]):
            return cached[1]
        try:
            facts = executor_provider().session_grid_source(binding, 'directory_facts', None)
        except Exception:
            return {}
        if (not isinstance(facts, dict) or (source and facts.get('source_instance') != source)
                or (revision and facts.get('catalog_revision') != revision)
                or not matches(profile, facts) or not bootstrap_directory_observation(facts)):
            return {}
        with bootstrap_lock:
            if len(directory_cache) >= _BOOTSTRAP_CACHE_LIMIT:
                directory_cache.clear()
            directory_cache[key] = (now + _PROFILE_POPULATED_TTL, facts)
        return facts

    def _ensure_atlas_bootstrap(
        ws: str,
        binding: dict[str, str],
        *,
        active_source_instance: str | None = None,
        directory: dict | None = None,
    ) -> bool:
        if gateway_map_store is None or not binding.get('connection_id') or not binding.get('instance_id'):
            return False
        if directory is None:
            profile, directory = snapshot(binding)
            active_source_instance = (profile or {}).get('source_instance')
        observation = bootstrap_directory_observation(directory)
        if not observation:
            return False
        content, receipt = observation
        key = (ws, binding['connection_id'], binding['instance_id'], active_source_instance or '')
        digest = receipt['output_sha256']
        with bootstrap_lock:
            if bootstrap_checked.get(key) == digest:
                return False
        try:
            gateway_map_store.observe(ws, binding, content, receipt)
        except Exception:
            return False
        with bootstrap_lock:
            if len(bootstrap_checked) >= _BOOTSTRAP_CACHE_LIMIT:
                bootstrap_checked.clear()
            bootstrap_checked[key] = digest
        return True

    def _read_instance_profile(binding: dict[str, str]) -> dict | None:
        if not binding.get('connection_id') or not binding.get('instance_id'):
            return None
        cache_key = (str(binding['connection_id']), str(binding['instance_id']))
        now = time.monotonic()
        with bootstrap_lock:
            cached = profile_cache.get(cache_key)
        if cached is not None and now < cached[0]:
            return cached[1]
        profile = None
        try:
            executor = executor_provider()
            if hasattr(executor, 'session_grid_source'):
                from .gateway_instance_dossier import normalize_instance_profile
                raw_profile = executor.session_grid_source(binding, 'instance_profile', None)
                profile = normalize_instance_profile(raw_profile)
                if raw_profile and (not profile or profile.get('instance_id', binding['instance_id']) != binding['instance_id']):
                    return {}  # A conflicting response is not a legacy, unscoped publication.
        except PiHTTPFailure as error:
            if error.diagnostic['protocol_code'] in (
                'grid_source_response_invalid', 'gateway_instance_changed', 'gateway_bound_instance_unavailable',
            ):
                return {}
            profile = None
        except Exception:
            profile = None
        ttl = _PROFILE_POPULATED_TTL if profile is not None else _PROFILE_EMPTY_TTL
        with bootstrap_lock:
            if len(profile_cache) >= _BOOTSTRAP_CACHE_LIMIT:
                profile_cache.clear()
            profile_cache[cache_key] = (now + ttl, profile)
        return profile

    def matches(profile, facts):
        return all(not (profile or {}).get(k) or profile[k] == facts.get(k)
                   for k in ('provider_id', 'schema_fingerprint'))

    def snapshot(binding):
        profile = _read_instance_profile(binding)
        if profile == {}:
            return {}, {}
        directory = _read_directory(binding, (profile or {}).get('source_instance'),
                                    (profile or {}).get('catalog_revision'), profile)
        return profile, directory

    def verified(profile, directory):
        return bool(profile and profile.get('instance_id') and profile.get('source_instance')
                    and profile.get('catalog_revision') and isinstance(directory.get('object_types'), list)
                    and any(isinstance(row, dict) and row.get('object_type') for row in directory['object_types']))

    def warm():
        # Read metadata only. No default selection, workspace writes or business calls.
        executor = executor_provider()
        registry = executor.gateway_connections()
        if registry.get('checking'):
            time.sleep(1)
            registry = executor.gateway_connections()
        entries = registry.get('entries', [])
        ready = 0
        for entry in entries:
            if not isinstance(entry, dict) or entry.get('status') != 'connected' or not isinstance(entry.get('identity'), dict):
                continue
            instance = (entry.get('identity') or {}).get('instance_id')
            if not instance or not entry.get('id'):
                continue
            binding = {'connection_id': entry['id'], 'instance_id': instance}
            profile, directory = snapshot(binding)
            if verified(profile, directory):
                ready += 1
        return ready

    def seed(ws, binding, source_instance, data_catalog_revision=None, schema_fingerprint=None):
        # Prior recall is called by the executor. Never call back into it here.
        source = source_instance
        key = (binding['connection_id'], binding['instance_id'])
        with bootstrap_lock:
            cached = profile_cache.get(key)
            if not cached or cached[0] <= time.monotonic() or not cached[1]:
                return
            profile = cached[1]
            if not source or profile.get('source_instance') != source or profile.get('instance_id') != key[1]:
                return
            revision = profile.get('catalog_revision')
            if ((data_catalog_revision and revision != data_catalog_revision)
                    or (schema_fingerprint and profile.get('schema_fingerprint') != schema_fingerprint)):
                return
            if not isinstance(revision, str) or not revision:
                return
            facts = directory_cache.get((*key, source, revision))
            if (not facts or facts[0] <= time.monotonic() or not verified(profile, facts[1])
                    or not matches(profile, facts[1])):
                return
        _ensure_atlas_bootstrap(ws, binding, active_source_instance=source, directory=facts[1])

    def _filter_active_source_graph(
        nodes: list[dict],
        edges: list[dict],
        active_source_instance: str | None,
    ) -> tuple[list[dict], list[dict]]:
        """Isolate Atlas/map projection to the current single active source when present."""
        if not active_source_instance:
            return nodes, edges
        scoped_nodes = [
            n for n in nodes
            if isinstance(n, dict) and isinstance(n.get('identity'), list)
            and n['identity'] and str(n['identity'][0]) == active_source_instance
        ]
        kept_ids = {n['id'] for n in scoped_nodes if n.get('id')}
        scoped_edges = [
            e for e in edges
            if isinstance(e, dict) and e.get('source') in kept_ids and e.get('target') in kept_ids
        ]
        return scoped_nodes, scoped_edges

    def _read_all_map_items(
        ws: str,
        binding: dict[str, str],
        *,
        bootstrap: bool = True,
        active_source_instance: str | None = None,
        directory: dict | None = None,
    ) -> tuple[list[dict], list[dict]]:
        if gateway_map_store is None:
            return [], []
        def read_graph(store):
            all_items = getattr(store, 'all_items', None)
            if callable(all_items):
                graph = all_items(ws, binding, limit=2500)
                if not isinstance(graph, (tuple, list)) or len(graph) != 2:
                    raise ValueError("invalid gateway graph")
                return graph[0], graph[1]
            page = store.page(ws, binding, 0, 100)
            return page.get('nodes', []), page.get('edges', [])

        nodes, edges = read_graph(gateway_map_store)
        if bootstrap and _ensure_atlas_bootstrap(ws, binding, active_source_instance=active_source_instance,
                                                 directory=directory):
            nodes, edges = read_graph(gateway_map_store)
        return _filter_active_source_graph(list(nodes), list(edges), active_source_instance)

    def _build_atlas_overview(nodes: list[dict], edges: list[dict], recipes: list[dict]) -> dict:
        by_id: dict[str, dict] = {}
        type_entries: dict[str, dict] = {}
        object_counts: dict[str, int] = {}
        metric_counts: dict[str, int] = {}
        recipe_counts: dict[str, int] = {}
        for r in recipes:
            for anchor in (r.get('entity_anchors') or ()):
                if isinstance(anchor, dict) and anchor.get('object_type'):
                    ot = str(anchor['object_type'])
                    recipe_counts[ot] = recipe_counts.get(ot, 0) + 1
        for node in nodes:
            if not isinstance(node, dict) or not node.get('id'):
                continue
            by_id[node['id']] = node
            kind = node.get('kind')
            ident = node['identity'] if isinstance(node.get('identity'), list) else []
            if kind == 'object_type' and len(ident) >= 2:
                otype = str(ident[1])
                type_entries[otype] = {
                    'id': node['id'],
                    'object_type': otype,
                    'label': str(node.get('label') or otype),
                    'source_table': str(node.get('source_table') or ''),
                    'description': str(node.get('description') or ''),
                    'relations': [],
                }
            elif kind == 'object' and len(ident) >= 2:
                otype = str(ident[1])
                object_counts[otype] = object_counts.get(otype, 0) + 1
            elif kind == 'metric' and len(ident) >= 2:
                otype = str(ident[1])
                metric_counts[otype] = metric_counts.get(otype, 0) + 1

        total_type_relations = 0
        for edge in edges:
            if not isinstance(edge, dict) or edge.get('kind') != 'type_relation':
                continue
            src = by_id.get(str(edge.get('source') or ''))
            tgt = by_id.get(str(edge.get('target') or ''))
            if not src or not tgt:
                continue
            s_ident = src['identity'] if isinstance(src.get('identity'), list) else []
            t_ident = tgt['identity'] if isinstance(tgt.get('identity'), list) else []
            if len(s_ident) >= 2 and len(t_ident) >= 2:
                s_type = str(s_ident[1])
                entry = type_entries.get(s_type)
                if entry is not None:
                    entry['relations'].append({
                        'relation': str(edge.get('relation') or ''),
                        'target_type': str(t_ident[1]),
                        'target_label': str(tgt.get('label') or t_ident[1]),
                        'field': str(edge.get('field') or ''),
                    })
                    total_type_relations += 1

        domains = []
        explored = 0
        for otype, entry in type_entries.items():
            obj_n = object_counts.get(otype, 0)
            met_n = metric_counts.get(otype, 0)
            rcp_n = recipe_counts.get(otype, 0)
            if obj_n > 0 or met_n > 0 or rcp_n > 0:
                explored += 1
            domains.append({
                'object_type': otype,
                'label': entry['label'],
                'source_table': entry['source_table'],
                'description': entry['description'],
                'objects_count': obj_n,
                'metrics_count': met_n,
                'recipes_count': rcp_n,
                'relations': entry['relations'][:12],
            })
        domains.sort(key=lambda d: (-(d['recipes_count'] * 10 + d['objects_count'] + d['metrics_count']), -len(d['relations']), d['label']))
        return {
            'total_object_types': len(domains),
            'explored_object_types': explored,
            'total_type_relations': total_type_relations,
            'object_types': domains[:200],
        }

    def _directory_overview(facts, nodes, edges, recipes):
        # Only the current resource defines membership, labels and type relations.
        observation = bootstrap_directory_observation(facts)
        graph = directory_facts(observation[0]) if observation else None
        types = [n for n in (graph or {}).get('nodes', []) if n['kind'] == 'object_type']
        codes = {n['identity'][1] for n in types}
        evidence = [n for n in nodes if n.get('kind') in ('object', 'metric')]
        current = _build_atlas_overview(types + evidence, (graph or {}).get('edges', []), recipes)
        additional = [n for n in nodes if n.get('kind') == 'object_type'
                      and isinstance(n.get('identity'), list) and len(n['identity']) >= 2
                      and n['identity'][1] not in codes]
        extras = _build_atlas_overview(additional + evidence, edges, recipes)
        return {
            **current, 'directory_available': bool(types),
            'workspace_only_count': extras['total_object_types'],
            'workspace_only_types': extras['object_types'],
        }

    def _map_summary_counts(ws: str, binding: dict[str, str], *, nodes_edges: tuple[list[dict], list[dict]] | None = None) -> dict[str, int]:
        counts = {'objects': 0, 'metrics': 0, 'object_types': 0, 'edges': 0}
        if gateway_map_store is None:
            return counts
        nodes, edges = nodes_edges if nodes_edges is not None else _read_all_map_items(ws, binding)
        counts['edges'] = len(edges)
        for node in nodes:
            if not isinstance(node, dict):
                continue
            k = node.get('kind')
            if k == 'object':
                counts['objects'] += 1
            elif k == 'metric':
                counts['metrics'] += 1
            elif k == 'object_type':
                counts['object_types'] += 1
        return counts

    @app.get('/api/v1/gateway-knowledge/summary')
    async def external_knowledge_summary(
        request: Request,
        connection_id: str | None = None,
        instance_id: str | None = None,
    ):
        knowledge_auth(request)
        binding = await run_in_threadpool(knowledge_binding, connection_id, instance_id, request)
        ws = request.state.workspace_name

        def _read_summary():
            instance_profile = _read_instance_profile(binding)
            active_src = instance_profile.get('source_instance') if isinstance(instance_profile, dict) else None
            nodes, edges = _read_all_map_items(ws, binding, active_source_instance=active_src)
            map_counts = _map_summary_counts(ws, binding, nodes_edges=(nodes, edges))
            dossier_counts = (
                gateway_dossier_store.counts(ws, binding)
                if gateway_dossier_store is not None else {'recipes': 0, 'quirks': 0}
            )
            card_count = len(alignment_card_store.list(ws, binding)) if alignment_card_store is not None else 0
            return {
                'schema': 'capstone-gateway-knowledge-summary/1',
                'connection_id': binding['connection_id'],
                'instance_id': binding['instance_id'],
                'counts': {**map_counts, **dossier_counts, 'cards': card_count},
            }

        try:
            return await run_in_threadpool(_read_summary)
        except (PiHTTPFailure, httpx.HTTPError, RuntimeError, OSError, TimeoutError, ValueError):
            raise HTTPException(503, 'gateway_knowledge_unavailable') from None

    @app.get('/api/v1/gateway-knowledge/dossier')
    async def external_knowledge_dossier(
        request: Request,
        connection_id: str | None = None,
        instance_id: str | None = None,
        catalog_revision: str | None = None,
        limit: int = 100,
    ):
        knowledge_auth(request)
        binding = await run_in_threadpool(knowledge_binding, connection_id, instance_id, request)
        ws = request.state.workspace_name

        def _read_dossier():
            instance_profile, directory = snapshot(binding)
            active_src = (instance_profile or {}).get('source_instance')
            active_src = active_src or directory.get('source_instance')
            nodes, edges = _read_all_map_items(ws, binding, active_source_instance=active_src, directory=directory)
            map_counts = _map_summary_counts(ws, binding, nodes_edges=(nodes, edges))
            items = (
                gateway_dossier_store.list_items(
                    ws, binding, current_catalog_revision=catalog_revision, limit=limit
                )
                if gateway_dossier_store is not None else {'recipes': [], 'quirks': []}
            )
            from .gateway_instance_dossier import experience_scope, experience_current
            scope = experience_scope(instance_profile)
            items = {kind: [item if instance_profile != {} and experience_current(item, **scope)
                            else {**item, 'status': 'needs_revalidation'} for item in values]
                     for kind, values in items.items()}
            cards = alignment_card_store.list(ws, binding) if alignment_card_store is not None else []
            atlas = _directory_overview(directory, nodes, edges, items['recipes'])
            return {
                'schema': 'capstone-gateway-dossier/1',
                'connection_id': binding['connection_id'],
                'instance_id': binding['instance_id'],
                'catalog_revision': catalog_revision or '',
                'summary': {
                    **map_counts,
                    'recipes': len(items['recipes']),
                    'quirks': len(items['quirks']),
                    'cards': len(cards),
                },
                'atlas': atlas,
                'initialization': ({
                    'status': 'ready',
                    'digest': hashlib.sha256(json.dumps([instance_profile, directory], sort_keys=True,
                                                         separators=(',', ':')).encode()).hexdigest(),
                } if verified(instance_profile, directory) and atlas['directory_available']
                   else {'status': 'unavailable'}),
                **({'instance_profile': instance_profile} if instance_profile else {}),
                'recipes': items['recipes'],
                'quirks': items['quirks'],
                'cards': cards,
            }

        try:
            return await run_in_threadpool(_read_dossier)
        except (PiHTTPFailure, httpx.HTTPError, RuntimeError, OSError, TimeoutError, ValueError):
            raise HTTPException(503, 'gateway_knowledge_unavailable') from None

    @app.patch('/api/v1/gateway-knowledge/dossier/{kind}/{item_id}')
    async def patch_dossier_item(
        request: Request,
        kind: str,
        item_id: str,
        connection_id: str | None = None,
        instance_id: str | None = None,
    ):
        knowledge_auth(request)
        if gateway_dossier_store is None:
            raise HTTPException(503, 'gateway_dossier_unavailable')
        if kind not in ('recipe', 'quirk'):
            raise HTTPException(400, 'gateway_dossier_invalid_kind')
        raw = await request.body()
        if len(raw) > 8192:
            raise HTTPException(413, 'gateway_dossier_patch_too_large')
        try:
            patch = json.loads(raw)
            if not isinstance(patch, dict) or set(patch) - {'pinned', 'user_note', 'status'}:
                raise ValueError()
        except (ValueError, UnicodeDecodeError):
            raise HTTPException(400, 'gateway_dossier_patch_invalid') from None
        binding = await run_in_threadpool(knowledge_binding, connection_id, instance_id, request)
        try:
            updated = await run_in_threadpool(
                gateway_dossier_store.update_item, request.state.workspace_name, binding, kind, item_id, patch
            )
        except ValueError:
            raise HTTPException(400, 'gateway_dossier_patch_invalid') from None
        if updated is None:
            raise HTTPException(404, 'gateway_dossier_item_not_found')
        return {'item': updated}

    @app.delete('/api/v1/gateway-knowledge/dossier/{kind}/{item_id}')
    async def delete_dossier_item(
        request: Request,
        kind: str,
        item_id: str,
        connection_id: str | None = None,
        instance_id: str | None = None,
    ):
        knowledge_auth(request)
        if gateway_dossier_store is None:
            raise HTTPException(503, 'gateway_dossier_unavailable')
        if kind not in ('recipe', 'quirk'):
            raise HTTPException(400, 'gateway_dossier_invalid_kind')
        binding = await run_in_threadpool(knowledge_binding, connection_id, instance_id, request)
        deleted = await run_in_threadpool(
            gateway_dossier_store.delete_item, request.state.workspace_name, binding, kind, item_id
        )
        if not deleted:
            raise HTTPException(404, 'gateway_dossier_item_not_found')
        return {'deleted': item_id}

    @app.post('/api/v1/gateway-knowledge/dossier/recipe/{item_id}/proposal')
    async def export_recipe_proposal(
        request: Request,
        item_id: str,
        connection_id: str | None = None,
        instance_id: str | None = None,
        catalog_revision: str | None = None,
    ):
        knowledge_auth(request)
        if gateway_dossier_store is None:
            raise HTTPException(503, 'gateway_dossier_unavailable')
        binding = await run_in_threadpool(knowledge_binding, connection_id, instance_id, request)
        ws = request.state.workspace_name

        def _build(store):
            from .gateway_instance_dossier import build_slice_view_proposal
            items = store.list_items(ws, binding, current_catalog_revision=catalog_revision)
            recipe = next((r for r in items['recipes'] if r.get('id') == item_id), None)
            if recipe is None:
                return None
            return build_slice_view_proposal(ws, binding, recipe, items['quirks'], catalog_revision=catalog_revision)

        proposal = await run_in_threadpool(_build, gateway_dossier_store)
        if proposal is None:
            raise HTTPException(404, 'gateway_dossier_item_not_found')
        return proposal

    @app.get('/api/v1/gateway-knowledge/recall')
    async def external_knowledge_recall(
        request: Request,
        q: str,
        connection_id: str | None = None,
        instance_id: str | None = None,
        catalog_revision: str | None = None,
    ):
        knowledge_auth(request)
        if not isinstance(q, str) or not q.strip() or len(q) > 2048 or any(ord(c) < 32 or ord(c) == 127 for c in q):
            raise HTTPException(400, 'gateway_knowledge_invalid_query')
        binding = await run_in_threadpool(knowledge_binding, connection_id, instance_id, request)
        ws = request.state.workspace_name

        def _recall_sync():
            instance_profile = _read_instance_profile(binding)
            if instance_profile == {}:
                raise ValueError("Invalid gateway profile")
            active_src = instance_profile.get('source_instance') if isinstance(instance_profile, dict) else None
            nodes, edges = _read_all_map_items(ws, binding, active_source_instance=active_src)
            cards = alignment_card_store.list(ws, binding) if alignment_card_store is not None else []
            dossier_items = (
                gateway_dossier_store.list_items(ws, binding, current_catalog_revision=catalog_revision)
                if gateway_dossier_store is not None else {'recipes': [], 'quirks': []}
            )
            from .alignment_memory import recall_prior
            from .gateway_instance_dossier import experience_scope
            recalled = recall_prior(
                nodes, edges, cards, q,
                recipes=dossier_items['recipes'], quirks=dossier_items['quirks'],
                **experience_scope(instance_profile),
            )
            return {
                'schema': 'capstone-gateway-knowledge-recall/1',
                'connection_id': binding['connection_id'],
                'instance_id': binding['instance_id'],
                **recalled,
            }

        try:
            return await run_in_threadpool(_recall_sync)
        except (PiHTTPFailure, httpx.HTTPError, RuntimeError, OSError, TimeoutError, ValueError):
            raise HTTPException(503, 'gateway_knowledge_unavailable') from None

    @app.post('/api/v1/threads/{thread_id}/grid-sources/data-gateway/cases')
    async def national_cases(request: Request):
        authorize(request)
        query = await body(request)
        try:
            binding = await run_in_threadpool(session_binding, request)
            if not binding or not binding.get('instance_id'):
                raise HTTPException(409, 'gateway_bound_instance_unavailable')
            result = await run_in_threadpool(
                executor_provider().session_grid_source, binding, 'national_cases', query
            )
            if not isinstance(result, dict) or len(json.dumps(result, allow_nan=False).encode()) > PAGE_BYTES:
                raise ValueError()
            return result
        except HTTPException:
            raise
        except PiHTTPFailure as cause:
            code = cause.diagnostic.get('protocol_code', '')
            if code == 'gateway_connection_input_invalid':
                raise HTTPException(400, 'gateway_connection_input_invalid') from None
            if code == 'gateway_bound_instance_unavailable':
                raise HTTPException(409, 'gateway_bound_instance_unavailable') from None
            raise HTTPException(503, 'grid_cases_unavailable') from None
        except (httpx.HTTPError, ValueError, RuntimeError, OSError, TimeoutError):
            raise HTTPException(503, 'grid_cases_unavailable') from None

    @app.post('/api/v1/threads/{thread_id}/grid-sources/data-gateway/cases/execute')
    async def national_case_execute(request: Request):
        authorize(request)
        payload = await body(request)
        try:
            binding = await run_in_threadpool(session_binding, request)
            if not binding or not binding.get('connection_id') or not binding.get('instance_id'):
                raise HTTPException(409, 'gateway_bound_instance_unavailable')
            thread_id = request.path_params.get('thread_id')
            exec_args = {**payload, 'thread_id': thread_id}
            result = await run_in_threadpool(
                executor_provider().session_grid_source, binding, 'national_case_execute', exec_args
            )
            if not isinstance(result, dict) or len(json.dumps(result, allow_nan=False).encode()) > PAGE_BYTES:
                raise ValueError()
            return result
        except HTTPException:
            raise
        except PiHTTPFailure as cause:
            code = cause.diagnostic.get('protocol_code', '')
            if code == 'gateway_connection_input_invalid':
                raise HTTPException(400, 'grid_case_execute_invalid') from None
            raise HTTPException(503, 'grid_case_execute_unavailable') from None
        except (httpx.HTTPError, ValueError, RuntimeError, OSError, TimeoutError):
            raise HTTPException(503, 'grid_case_execute_unavailable') from None

    if thread_service is not None:
        for route in list(app.routes):
            if getattr(route, 'path', '').startswith('/api/v1/grid-sources'):
                app.add_api_route(route.path.replace('/api/v1/grid-sources', '/api/v1/threads/{thread_id}/grid-sources', 1),
                                  route.endpoint, methods=list(route.methods), name='session_'+route.name)

    return warm, seed
