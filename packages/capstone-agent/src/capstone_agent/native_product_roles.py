"""Application product hints and verified render delivery, never Authority evidence."""
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
from hashlib import sha256

from .product_delivery_policy import (
    admit_input_binding,
    admit_publish_role,
    select_unique_primary_index,
    settle_multi_slot_delivery,
)

ROLES = ('primary', 'support', 'reproduction')
MAX_PRIMARY_SLOTS = 4
_DELIVERABLE_SLOT_RE = re.compile(r'^[A-Za-z0-9_\-\u4e00-\u9fff]{1,64}$')
_PATH_POLICY = json.loads((Path(__file__).parent / 'resources/product-path-policy.json').read_text())
_SCRATCH_SUFFIXES = frozenset(str(item).lower() for item in _PATH_POLICY.get('scratch_suffixes', ()))
_SCRATCH_NAME_PREFIXES = tuple(str(item).lower() for item in _PATH_POLICY.get('scratch_name_prefixes', ()))
_SCRATCH_ROOTS = frozenset(str(item).lower() for item in _PATH_POLICY.get('scratch_roots', ()))
_UNDECLARED_INTERMEDIATE_TABLE_SUFFIXES = frozenset({'.csv', '.tsv', '.xlsx'})


class PresentationDeliveries:
    """Actual render requests require matching saved bytes, not model prose."""
    def __init__(self):
        self.calls = {}
        self.sources = {}

    def observe(self, event):
        if event.get('toolName') != 'agent_presentations':
            return
        call = event.get('toolCallId')
        if event.get('type') == 'tool_execution_start':
            args = event.get('args', {})
            document = args.get('document', {}) if isinstance(args, dict) else {}
            if not isinstance(document, dict) or args.get('operation') != 'render':
                return
            source = next(((key, document[key]) for key in ('spec', 'bundle')
                if isinstance(document.get(key), str)), None)
            if source is None or not isinstance(call, str):
                return
            request = {'call': call, 'output': document.get('output'),
                'pdf': document.get('pdf') is not False, 'receipt': None}
            self.calls[call] = source
            self.sources[source] = request
        elif event.get('type') == 'tool_execution_end' and call in self.calls:
            request = self.sources[self.calls[call]]
            if request['call'] != call:
                return
            result = event.get('result', {})
            details = result.get('details', {}) if isinstance(result, dict) else {}
            if (event.get('isError') is not True and result.get('isError') is not True
                    and isinstance(details, dict) and details.get('ok') is True):
                request['receipt'] = details.get('result')

    def confirmed(self, artifacts):
        saved = {item.get('metadata', {}).get('path'): item.get('metadata', {}).get('sha256')
            for item in artifacts if isinstance(item.get('metadata'), dict)}
        for request in self.sources.values():
            receipt = request['receipt']
            if (not isinstance(receipt, dict) or receipt.get('schema') != 'capstone-presentation-library-render/1'
                    or receipt.get('output') != request['output']
                    or not isinstance(receipt.get('output_sha256'), str)
                    or saved.get(receipt.get('output')) != receipt['output_sha256']):
                return False
            if request['pdf']:
                pdf = receipt.get('pdf')
                if (not isinstance(pdf, dict) or pdf.get('status') != 'ready'
                        or not isinstance(pdf.get('sha256'), str)
                        or saved.get(pdf.get('path')) != pdf['sha256']):
                    return False
        return True


def publishable_product_path(path):
    parts = PurePosixPath(path).parts
    return bool(parts) and not (
        any((_PATH_POLICY['exclude_hidden_parts'] and part.startswith('.'))
            or part in _PATH_POLICY['excluded_parts'] for part in parts)
        or PurePosixPath(path).suffix.lower() in _PATH_POLICY['excluded_suffixes']
        or parts[0] in _PATH_POLICY['excluded_roots'])


def is_scratch_product_path(path: str | PurePosixPath) -> bool:
    """Classify working scripts and temporary scratch paths mechanically."""
    raw = path if isinstance(path, str) else path.as_posix()
    posix = PurePosixPath(raw.replace('\\', '/'))
    parts = [part.lower() for part in posix.parts if part not in ('', '.', '/')]
    if not parts:
        return False
    if any(part in _SCRATCH_ROOTS for part in parts[:-1]):
        return True
    lower_name = posix.name.lower()
    if any(lower_name.startswith(prefix) for prefix in _SCRATCH_NAME_PREFIXES):
        return True
    return posix.suffix.lower() in _SCRATCH_SUFFIXES


def _normalize_product_path(raw_path: object) -> str | None:
    """Validate and normalize a relative POSIX product path."""
    as_posix = getattr(raw_path, 'as_posix', None)
    if callable(as_posix):
        raw = as_posix()
    elif isinstance(raw_path, str):
        raw = raw_path
    else:
        return None
    if not isinstance(raw, str) or not raw or raw.endswith('/') or '\\' in raw or any(ord(c) < 32 for c in raw):
        return None
    posix = PurePosixPath(raw)
    if posix.is_absolute() or not posix.parts or '..' in posix.parts:
        return None
    return posix.as_posix()


def normalize_deliverable_slot(raw: object) -> str | None:
    """Validate an optional logical deliverable slot identifier."""
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    if not cleaned or not _DELIVERABLE_SLOT_RE.fullmatch(cleaned):
        return None
    return cleaned


def verify_input_binding(
    *,
    expected_version: int | str | None,
    actual_version: int | str | None,
    expected_sha256: str | None,
    actual_sha256: str | None,
) -> bool:
    """Enforce verified Lean input-binding policy before advancing calculation/delivery."""
    rev_ok = (
        expected_version is not None
        and actual_version is not None
        and str(expected_version) == str(actual_version)
    )
    dig_ok = (
        isinstance(expected_sha256, str)
        and isinstance(actual_sha256, str)
        and len(expected_sha256) == 64
        and expected_sha256.lower() == actual_sha256.lower()
    )
    return admit_input_binding(rev_ok, dig_ok) == 'allow'


def verify_multi_slot_delivery(
    required_slots: int,
    artifacts: list[dict],
) -> tuple[str, dict[str, object]]:
    """Enforce verified Lean multi-slot settlement; duplicate digests cannot satisfy two slots."""
    verified_slots: set[str] = set()
    digests_by_slot: dict[str, str] = {}
    for item in artifacts:
        if not isinstance(item, dict):
            continue
        if item.get('source_status') != 'completed' or item.get('presentation_role') != 'primary':
            continue
        digest = item.get('sha256')
        size_bytes = item.get('size_bytes')
        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or type(size_bytes) is not int
            or size_bytes <= 0
        ):
            continue
        slot = normalize_deliverable_slot(item.get('deliverable_slot')) or 'default'
        verified_slots.add(slot)
        digests_by_slot[slot] = digest.lower()
    distinct_digests = len(set(digests_by_slot.values())) == len(digests_by_slot)
    settlement = settle_multi_slot_delivery(
        required_slots=required_slots,
        verified_distinct_slots=len(verified_slots),
        distinct_digests=distinct_digests,
    )
    return settlement, {
        'required_slots': required_slots,
        'verified_slots': sorted(verified_slots),
        'distinct_digests': distinct_digests,
    }


def resolve_workspace_product_roles(
    files: list[dict],
    declared_roles: dict[str, str],
    *,
    source_status: str,
    requires_table_delivery: bool = False,
    manifest_present: bool = False,
    declared_slots: dict[str, str] | None = None,
) -> dict[str, str | None]:
    """Resolve publishable workspace paths and roles via the verified Lean policy."""
    valid_declared: dict[str, str] = {}
    valid_slots: dict[str, str] = {}
    raw_slots = declared_slots or {}
    admitted_explicit_slots: list[str] = []
    for raw_key, role in declared_roles.items():
        if role not in ROLES:
            continue
        norm_key = _normalize_product_path(raw_key)
        if norm_key is None or not publishable_product_path(norm_key):
            continue
        valid_declared[norm_key] = role
        slot = normalize_deliverable_slot(raw_slots.get(raw_key) if raw_key in raw_slots else raw_slots.get(norm_key))
        if slot is not None and role == 'primary':
            if slot not in admitted_explicit_slots and len(admitted_explicit_slots) < MAX_PRIMARY_SLOTS:
                admitted_explicit_slots.append(slot)
            if slot in admitted_explicit_slots:
                valid_slots[norm_key] = slot
    declared_order = {path: index for index, path in enumerate(valid_declared)}
    has_declared = bool(valid_declared)
    entries: list[tuple[str, bool, bool, str, dict]] = []
    seen: set[str] = set()
    for item in files:
        if not isinstance(item, dict):
            continue
        path = _normalize_product_path(item.get('path'))
        if path is None or path in seen or not publishable_product_path(path):
            continue
        seen.add(path)
        raw_role = valid_declared.get(path)
        is_declared = raw_role in ROLES
        is_scratch = is_scratch_product_path(path) or (
            not is_declared
            and has_declared
            and PurePosixPath(path).suffix.lower() in _UNDECLARED_INTERMEDIATE_TABLE_SUFFIXES
        )
        if is_declared and raw_role is not None:
            requested_role = raw_role
        elif not has_declared and not manifest_present and not is_scratch:
            requested_role = 'primary'
        else:
            requested_role = 'none'
        entries.append((path, is_declared, is_scratch, requested_role, item))

    candidates_by_slot: dict[str, list[dict]] = {}
    for index, (path, is_declared, is_scratch, requested_role, item) in enumerate(entries):
        if admit_publish_role(is_declared, is_scratch, source_status, requested_role, False) == 'primary':
            raw_size = item.get('size_bytes')
            size_bytes = raw_size if isinstance(raw_size, int) and not isinstance(raw_size, bool) else 0
            if not has_declared and not manifest_present:
                declared_index = 0
            else:
                raw_declared_idx = item.get('declared_index')
                declared_index = (
                    raw_declared_idx
                    if isinstance(raw_declared_idx, int) and not isinstance(raw_declared_idx, bool)
                    else declared_order.get(path, index)
                )
            slot = valid_slots.get(path, 'default')
            candidates_by_slot.setdefault(slot, []).append({
                'path': path,
                'size_bytes': size_bytes,
                'declared_index': declared_index,
            })

    winner_by_slot: dict[str, str] = {}
    for slot, slot_candidates in candidates_by_slot.items():
        winner_index = select_unique_primary_index(
            slot_candidates,
            requires_table_delivery=requires_table_delivery,
        )
        if winner_index is not None:
            winner_by_slot[slot] = slot_candidates[winner_index]['path']

    resolved: dict[str, str | None] = {}
    for path, is_declared, is_scratch, requested_role, _ in entries:
        slot = valid_slots.get(path, 'default')
        winner_path = winner_by_slot.get(slot)
        has_primary_already = winner_path is not None and path != winner_path
        admitted = admit_publish_role(
            is_declared,
            is_scratch,
            source_status,
            requested_role,
            has_primary_already,
        )
        if admitted == 'reject':
            continue
        resolved[path] = None if admitted == 'none' else admitted
    return resolved


def read_product_roles_and_slots(workspace) -> tuple[dict[str, str], dict[str, str]]:
    """Read declared product roles and optional logical deliverable slots."""
    try:
        fd = os.open(workspace / '.capstone-products.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > 65536:
                return {}, {}
            document = json.loads(source.read(65537))
        if (not isinstance(document, dict) or document.get('schema') != 'capstone-workspace-products/1'
                or not isinstance(document.get('products'), list) or len(document['products']) > 128):
            return {}, {}
    except (OSError, ValueError):
        return {}, {}
    roles: dict[str, str] = {}
    slots: dict[str, str] = {}
    for item in document['products']:
        if not isinstance(item, dict):
            continue
        path, role = item.get('path'), item.get('role')
        if (not isinstance(path, str) or not path or len(path.encode()) > 1024
                or role not in ROLES or '\\' in path or any(ord(c) < 32 for c in path)
                or PurePosixPath(path).is_absolute() or '..' in PurePosixPath(path).parts
                or str(PurePosixPath(path)) != path):
            continue
        roles[path] = role
        slot = normalize_deliverable_slot(item.get('slot'))
        if slot is not None:
            slots[path] = slot
    return roles, slots


def read_product_roles(workspace):
    """Ignore invalid hints. Collection still verifies each actual file."""
    roles, _ = read_product_roles_and_slots(workspace)
    return roles


def file_artifact_id(path, digest):
    return 'file-' + sha256(path.encode()).hexdigest()[:16] + '-' + digest


def delivery_presentation(view, *, task_id, attempt_id, owner):
    """Derive presentation only from an exact committed terminal checkpoint."""
    from .native_research_bridge import _committed_cycle_checkpoint
    prefix = 'runtime.checkpoint.' + sha256(task_id.encode()).hexdigest()[:20] + '.'
    notes = (view.get('state') or {}).get('notes', [])
    for note in reversed(notes):
        if not note.get('note_id', '').startswith(prefix):
            continue
        saved = _committed_cycle_checkpoint({'ref': note['note_id'], 'revision': view['research_revision']},
            owner=owner, task_id=task_id, attempt_id=attempt_id, view=view)
        state = saved['snapshot']
        if state.get('phase') not in {'done', 'limited'} or state.get('pending_action') is not None:
            return None
        if saved.get('status') != state['phase'] or not isinstance(state.get('delivery_products'), list):
            return None
        core = {path for objective in state.get('objectives', []) for path in objective.get('product_paths', [])}
        products = []
        for selected in state['delivery_products']:
            path, ref = selected.get('path'), selected.get('ref')
            product = next((p for p in saved.get('products', []) if p.get('path') == path and p.get('ref') == ref), None)
            if (product is None or product.get('status') != 'ready' or product.get('attempt_id') != attempt_id
                    or not isinstance(path, str) or not publishable_product_path(path)
                    or '\\' in path or PurePosixPath(path).is_absolute() or '..' in PurePosixPath(path).parts
                    or str(PurePosixPath(path)) != path):
                continue
            digest, size = product.get('sha256'), product.get('bytes')
            if not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest) or type(size) is not int or size < 1:
                continue
            expected = 'workspace-product:' + sha256(json.dumps([path, digest, size], ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
            if ref != expected or not any(p.get('path') == path and p.get('ref') == ref for p in state.get('active_products', [])):
                continue
            products.append({'path': path, 'host_artifact_id': file_artifact_id(path, digest), 'sha256': digest,
                'size_bytes': size, 'presentation_role': 'primary' if path in core else 'support'})
        limitations = state.get('limitations', [])
        if not isinstance(limitations, list) or any(not isinstance(text, str) for text in limitations):
            raise ValueError('delivery presentation limitations are invalid')
        return {'schema': 'capstone-native-delivery-presentation/1', 'thread_id': owner['thread_id'],
            'work_id': owner['work_id'], 'attempt_id': attempt_id, 'task_id': task_id,
            'checkpoint': {'ref': note['note_id'], 'revision': view['research_revision'],
                'sha256': sha256(note['text'].encode()).hexdigest()},
            'delivery_status': 'limited' if state['phase'] == 'limited' else 'completed',
            'delivery_limitations': limitations, 'products': products}
    return None


def graph_delivery_presentation(view, *, task_id, attempt_id, binding, expected_delivery=None):
    """Project explicitly selected graph results; retain exact file identities."""
    from .native_research_bridge import checked_graph_progress
    owner = binding.get('cycle_owner')
    prefix = 'runtime.checkpoint.' + sha256(task_id.encode()).hexdigest()[:20] + '.'
    notes = (view.get('state') or {}).get('notes', [])
    for note in reversed(notes):
        if not isinstance(note, dict) or not note.get('note_id', '').startswith(prefix):
            continue
        saved = json.loads(note['text'])
        if not isinstance(saved, dict):
            raise ValueError('graph delivery checkpoint is invalid')
        revision = saved.get('committed_revision')
        checkpoint = {'ref': note['note_id'], 'revision': revision}
        checked_graph_progress({**saved.get('public_progress', {}), 'checkpoint': checkpoint},
            binding=binding, task_id=task_id, attempt_id=attempt_id, view=view)
        delivery = saved.get('delivery')
        if expected_delivery is not None and delivery != expected_delivery:
            raise ValueError('Graph delivery differs from its committed checkpoint')
        if delivery is None:
            return None
        if (not isinstance(delivery, dict) or set(delivery) != {'outcome', 'delivery_result_refs',
                'delivery_product_refs', 'limitations', 'summary'}
                or delivery['outcome'] not in {'success', 'limited', 'failure'}
                or not isinstance(delivery['summary'], str) or not delivery['summary'].strip()):
            raise ValueError('graph delivery selection is invalid')
        if delivery['outcome'] == 'failure':
            return None
        for key in ('delivery_result_refs', 'delivery_product_refs', 'limitations'):
            values = delivery[key]
            if (not isinstance(values, list) or any(not isinstance(item, str) or not item.strip() for item in values)
                    or len(values) != len(set(values))):
                raise ValueError('graph delivery references or limitations are invalid')
        if delivery['outcome'] == 'limited' and not delivery['limitations']:
            raise ValueError('limited graph delivery requires explicit limitations')
        public_delivery = next((event for event in reversed(saved['public_progress'].get('events', []))
            if isinstance(event, dict) and event.get('kind') == 'graph_delivery_committed'), None)
        if (not isinstance(public_delivery, dict) or set(public_delivery) != {'kind', *delivery}
                or any(public_delivery[key] != delivery[key] for key in (
                    'outcome', 'delivery_result_refs', 'delivery_product_refs'))
                or not isinstance(public_delivery['limitations'], list)
                or len(public_delivery['limitations']) != len(delivery['limitations'])
                or any(not isinstance(text, str) or not text.strip() for text in public_delivery['limitations'])):
            raise ValueError('graph delivery has no committed public closure')
        state, admitted, failed_artifacts, selected_results = saved['snapshot'], set(), set(), []
        for ref in delivery['delivery_result_refs']:
            result = next((item for item in state.get('results', []) if item.get('result_ref') == ref), None)
            producer = result.get('producer') if isinstance(result, dict) else None
            if not isinstance(result, dict) or not isinstance(producer, dict):
                raise ValueError('graph delivery result is not current and accepted')
            node = state.get('node_states', {}).get(producer.get('step_id'))
            if (not isinstance(node, dict) or result.get('owner') != owner
                    or node.get('phase') not in {'success', 'limited', 'failure'}
                    or node.get('applicability') != 'current'
                    or node.get('execution_revision') != producer.get('execution_revision')
                    or producer.get('attempt_id') != attempt_id
                    or not any(item.get('result_ref') == ref for item in node.get('output_bindings', []))):
                raise ValueError('graph delivery result is not current and accepted')
            admitted.update(result.get('artifact_refs', []))
            selected_results.append(result)
            if node['phase'] == 'failure':
                failed_artifacts.update(result.get('artifact_refs', []))
        if delivery['outcome'] == 'success' and any(
                node.get('phase') != 'success' or node.get('applicability') != 'current'
                for node in state.get('node_states', {}).values()):
            raise ValueError('graph delivery has unsettled or stale work')
        products = []
        results_by_ref = {item['result_ref']: item for item in [
            *state.get('external_results', []), *state.get('results', [])]}
        def lineage_grants(result, artifact_ref, available, visited):
            identity = result['result_ref']
            if identity in visited or artifact_ref not in result.get('artifact_refs', []):
                return []
            visited.add(identity)
            direct = [item for item in available if item.get('action_id') == result['producer']['action_id']]
            if direct:
                return direct
            inherited = []
            for consumed in result.get('consumed_results', []):
                if consumed in results_by_ref:
                    inherited.extend(lineage_grants(results_by_ref[consumed], artifact_ref, available, visited))
            return inherited
        for ref in delivery['delivery_product_refs']:
            relevant = [result for result in selected_results if ref in result.get('artifact_refs', [])]
            available = [item for item in saved.get('products', []) if item.get('ref') == ref
                and item.get('owner') == owner and item.get('attempt_id') == attempt_id and item.get('status') == 'ready']
            candidates = []
            for result in relevant:
                selected_grants = lineage_grants(result, ref, available, set())
                if not selected_grants:
                    raise ValueError('graph delivery result has no matching artifact grant')
                candidates.extend(selected_grants)
            if ref not in admitted or not candidates:
                raise ValueError('graph delivery product is not admitted')
            product = candidates[0]
            if any(any(item.get(key) != product.get(key) for key in ('path', 'sha256', 'bytes'))
                   for item in candidates):
                raise ValueError('graph delivery file reference changed identity')
            path, digest, size = product.get('path'), product.get('sha256'), product.get('bytes')
            if (not isinstance(path, str) or not publishable_product_path(path)
                    or '\\' in path or PurePosixPath(path).is_absolute() or '..' in PurePosixPath(path).parts
                    or str(PurePosixPath(path)) != path or not isinstance(digest, str)
                    or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest)
                    or type(size) is not int or size < 1):
                raise ValueError('graph delivery file identity is invalid')
            expected = 'workspace-product:' + sha256(json.dumps(
                [path, digest, size], ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
            if ref != expected:
                raise ValueError('graph delivery file version changed')
            roles = set()
            for candidate in candidates:
                selected_roles = candidate.get('roles', [candidate['role']] if 'role' in candidate else [])
                if (not isinstance(selected_roles, list) or not selected_roles
                        or any(not isinstance(role, str) or role not in ROLES for role in selected_roles)
                        or len(selected_roles) != len(set(selected_roles))):
                    raise ValueError('graph delivery product roles are invalid')
                roles.update(selected_roles)
            role = 'primary' if 'primary' in roles else 'reproduction' if 'reproduction' in roles else 'support'
            if role == 'primary' and ref in failed_artifacts:
                raise ValueError('failed graph result cannot become primary delivery')
            products.append({'path': path, 'host_artifact_id': file_artifact_id(path, digest),
                'sha256': digest, 'size_bytes': size,
                'presentation_role': role})
        if state.get('output_mode') == 'files' and not any(
                product['presentation_role'] == 'primary' for product in products):
            raise ValueError('graph file delivery has no selected saved products')
        return {'schema': 'capstone-native-delivery-presentation/1', 'thread_id': owner['thread_id'],
            'work_id': owner['work_id'], 'attempt_id': attempt_id, 'task_id': task_id,
            'checkpoint': {**checkpoint, 'sha256': sha256(note['text'].encode()).hexdigest()},
            'delivery_status': 'limited' if delivery['outcome'] == 'limited' else 'completed',
            'delivery_limitations': public_delivery['limitations'], 'products': products}
    return None


def presentation_key(thread_id, attempt_id, task_id):
    import re
    if any(not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', value)
           for value in (thread_id, attempt_id, task_id)):
        raise ValueError('delivery presentation identity is invalid')
    return 'native-product-presentations/' + thread_id + '/' + attempt_id + '/' + task_id + '.json'


def save_presentation(objects, receipt):
    from .application_capacity import require_capacity
    data = json.dumps(receipt, ensure_ascii=False, allow_nan=False).encode()
    require_capacity('control_document_bytes', len(data), 'native_delivery_presentation')
    objects.put(presentation_key(receipt['thread_id'], receipt['attempt_id'], receipt['task_id']), data, 'application/json')


def presentation_for_artifact(item, objects, cache=None):
    """Enrich immutable old events; never change their identity or bytes."""
    if objects is None or item.get('presentation_role') is not None or item.get('source_status') != 'completed':
        return item
    from .application_capacity import limits, require_capacity
    owner = (item['thread_id'], item['producer_attempt_id'], item['task_id'])
    cache = {} if cache is None else cache
    if owner not in cache:
        try:
            raw = objects.get(presentation_key(*owner), limits.control_document_bytes)
            require_capacity('control_document_bytes', len(raw), 'native_delivery_presentation')
            cache[owner] = json.loads(raw)
        except (KeyError, FileNotFoundError):
            cache[owner] = None
        except Exception as error:
            response = getattr(error, 'response', None)
            if isinstance(response, dict) and response.get('Error', {}).get('Code') in {'NoSuchKey', 'NotFound', '404'}:
                cache[owner] = None
            else:
                raise
    receipt = cache[owner]
    if (not isinstance(receipt, dict) or receipt.get('schema') != 'capstone-native-delivery-presentation/1'
            or (receipt.get('thread_id'), receipt.get('attempt_id'), receipt.get('task_id')) != owner
            or receipt.get('work_id') != item.get('work_id')
            or receipt.get('delivery_status') not in {'limited', 'completed'}):
        return item
    selected = next((product for product in receipt.get('products', [])
        if product.get('host_artifact_id') == item['host_artifact_id'] and product.get('sha256') == item['sha256']
        and product.get('size_bytes') == item['size_bytes']), None)
    if selected is None or selected.get('presentation_role') not in ROLES:
        return item
    limits_text = receipt.get('delivery_limitations')
    if not isinstance(limits_text, list) or any(not isinstance(text, str) for text in limits_text):
        raise ValueError('delivery presentation limitations are invalid')
    return {**item, 'presentation_role': selected['presentation_role'], 'delivery_status': receipt['delivery_status'],
            'delivery_limitations': limits_text}


def export_committed_presentation(root, objects, *, thread_id, work_id, attempt_id, task_id):
    """Operator repair from the existing hash-verified Kernel ledger; no writes to it."""
    from capability_agent.application import ApplicationContextStore
    from capability_agent.application.workspace import ApplicationWorkspace
    from capability_agent._safe_files import read_bound_regular_path
    owner = {'thread_id': thread_id, 'work_id': work_id}
    storage = 'study-' + sha256(json.dumps(owner, sort_keys=True).encode()).hexdigest()[:48]
    workspace = ApplicationWorkspace.open_existing(Path(root), run_id=storage)
    binding = json.loads(read_bound_regular_path(workspace.core_path / 'research-binding.json'))
    turn = json.loads(read_bound_regular_path(workspace.turns_path / (attempt_id + '.json')))
    if (binding.get('owner') != owner or turn.get('thread_id') != thread_id or turn.get('attempt_id') != attempt_id):
        raise ValueError('delivery presentation research owner changed')
    research = ApplicationContextStore.replay(workspace).core.research
    if research is None or research.research_id != binding['research_id']:
        raise ValueError('delivery presentation research identity changed')
    # The retained checkpoint carries the frozen goal revision; verify it against
    # this Attempt's immutable TaskContext rather than the Work's current goal.
    task_context = turn.get('task_context', {})
    expected_owner = {**owner, 'research_id': research.research_id, 'goal_revision': task_context['goal_revision']}
    if task_context.get('binding') != {**owner, 'research_id': research.research_id}:
        raise ValueError('delivery presentation Work binding changed')
    view = {'research_revision': research.revision, 'state': research.model_dump(mode='json')}
    receipt = delivery_presentation(view, task_id=task_id, attempt_id=attempt_id, owner=expected_owner)
    if receipt is None:
        raise ValueError('no committed terminal delivery selection')
    save_presentation(objects, receipt)
    return receipt
