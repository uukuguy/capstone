"""Public, bounded native context; no credentials, paths, or query endpoints."""
import json
import base64
from hashlib import sha256
import re
from pathlib import PurePosixPath
from collections.abc import Mapping
from typing import cast
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
from .native_document_types import TEXT_DOCUMENT_TYPES


class MissionEquipmentChanged(ValueError):
    """The delegated selection belongs to a different registry revision."""


CONVERSATION_ENTRY = 'capstone-conversation-entry/1'


def automatic_conversation(submission, binding):
    """Only structured inputs can require execution up front. Never inspect the question."""
    capability = binding.get('capability', {})
    profile = binding.get('application_profile', {})
    selections = submission.get('context_selection') or {}
    return (capability.get('conversation_entry') == CONVERSATION_ENTRY
            and profile.get('profile_id') == 'enterprise-research'
            and profile.get('profile_version') in {'1.18.0', '1.19.0', '1.20.0'}
            and submission.get('work_mode') == 'aligned'
            and submission.get('input', {}).get('kind') == 'text'
            and not any(selections.values())
            and not any(submission.get(k) for k in (
                '_goal_step', '_mission', '_mission_review', '_mission_equipment', '_debug_investigation',
                'alignment_response', 'work_selection', '_task_handoff', '_domain_execution', 'resource_profile',
                'material_refs', '_materials', '_material_notices', 'attachment_refs', 'context_product_refs',
                '_product_context', '_delegation_resources', 'source_attempt_id')))


APP_CONTEXT_SCHEMA = 'capstone-app-context/1'
_APP_CONTEXT_KEYS = frozenset({'schema', 'source', 'summary', 'data'})


def _app_context_json_depth(value: object, *, current: int = 1) -> int:
    if isinstance(value, dict):
        return max((_app_context_json_depth(item, current=current + 1) for item in value.values()), default=current)
    if isinstance(value, list):
        return max((_app_context_json_depth(item, current=current + 1) for item in value), default=current)
    return current


def checked_app_context(value: object) -> dict:
    """Validate and canonicalize bounded advisory context passed by an external application."""
    if not isinstance(value, Mapping):
        raise ValueError('app_context must be an object')
    if not {'source', 'data'} <= set(value.keys()) or set(value.keys()) - _APP_CONTEXT_KEYS:
        raise ValueError('app_context keys are invalid')
    schema = value.get('schema', APP_CONTEXT_SCHEMA)
    if schema != APP_CONTEXT_SCHEMA:
        raise ValueError('app_context schema is invalid')
    source = value.get('source')
    if not isinstance(source, str) or not source or len(source) > 64:
        raise ValueError('app_context source is invalid')
    if not all(ch.isalnum() or ch in '_.:-' for ch in source):
        raise ValueError('app_context source is invalid')
    summary = value.get('summary')
    if summary is not None:
        if (not isinstance(summary, str) or len(summary) > 1000
                or any((ord(ch) < 32 and ch not in {'\n', '\t'}) or ord(ch) == 127 for ch in summary)):
            raise ValueError('app_context summary is invalid')
    data = value.get('data')
    if not isinstance(data, Mapping):
        raise ValueError('app_context data must be an object')
    normalized: dict = {'schema': APP_CONTEXT_SCHEMA, 'source': source, 'data': dict(data)}
    if summary is not None:
        normalized['summary'] = summary
    encoded = json.dumps(normalized, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')
    if len(encoded) > 16384:
        raise ValueError('app_context exceeds 16384 bytes')
    canonical = json.loads(encoded)
    if _app_context_json_depth(canonical['data']) > 6:
        raise ValueError('app_context nesting exceeds max depth')
    return canonical

POLICY_TEXT = ('Answer the current user message using its conversation context. '
    'General knowledge is not an Authority result. Do not claim model calculations '
    'or external retrieval without an admitted source. External lookup is disabled. '
    'Do not use shell commands or MCP tools to bypass that application restriction. '
    'When a staged material identifies a prior process artifact, its read-only input file '
    'contains the verified original saved bytes, not text reconstructed from conversation history. '
    'Read that supplied source path when revising the artifact; create a writable output copy '
    'and preserve the requested original content. Absence from the current writable working '
    'directory does not mean the original file is unavailable. If a material notice says '
    'the original could not be staged, state that limit and do not claim a byte-preserving edit. '
    'In reader-facing answers refer to public artifact file names and available download links; '
    'do not expose private host or task workspace paths.')
GENERAL_CHAT_POLICY_TEXT = ('Provide a direct conversational answer to the current user message. '
    + POLICY_TEXT)
MATERIAL_POLICY_TEXT, MATERIAL_GENERAL_CHAT_POLICY_TEXT = POLICY_TEXT, GENERAL_CHAT_POLICY_TEXT
POLICY_TEXT += (' A selected product with excerpt.truncated=true contains only the declared leading excerpt, '
    'not the complete original file. Do not claim full-file review or a byte-preserving full-file edit from that excerpt.')
GENERAL_CHAT_POLICY_TEXT = 'Provide a direct conversational answer to the current user message. ' + POLICY_TEXT
# Exact accepted text remains readable after the source-file clarification.
LEGACY_POLICY_TEXT = POLICY_TEXT.split('When a staged material identifies')[0].rstrip()
LEGACY_GENERAL_CHAT_POLICY_TEXT = ('Provide a direct conversational answer to the current user message. '
    + LEGACY_POLICY_TEXT)

@dataclass(frozen=True)
class ResearchPolicyRegistration:
    application_version: str
    pack_version: str
    variant: str
    system_policy: str
    policy_sha256: str
    guides_sha256: str

    @property
    def delivery_review(self) -> bool:
        return self.application_version in {'1.3.0', '1.4.0', '1.5.0', '1.6.0', '1.7.0', '1.8.0', '1.9.0'}

    @property
    def graceful_execution_closure(self) -> bool:
        return self.application_version in {'1.5.0', '1.6.0', '1.7.0', '1.8.0', '1.9.0'}

    @property
    def explicit_subtask_planning(self) -> bool:
        return self.application_version in {'1.8.0', '1.9.0'}

    @property
    def batch_ready_investigations(self) -> bool:
        return self.application_version == '1.9.0'

    @property
    def graph_schema(self) -> str | None:
        return 'capstone-enterprise-graph/2' if self.application_version in {'1.10.0', '1.11.0', '1.12.0', '1.13.0', '1.14.0', '1.15.0', '1.16.0', '1.17.0', '1.18.0', '1.19.0', '1.20.0'} else None

    @property
    def isolated_task_execution(self) -> bool:
        return self.application_version in {'1.14.0', '1.15.0', '1.16.0', '1.17.0', '1.18.0', '1.19.0', '1.20.0'}

    @property
    def adaptive_agent_loop(self) -> bool:
        return self.application_version in {'1.19.0', '1.20.0'}

    @property
    def goal_driven_execution(self) -> bool:
        return self.application_version in {'1.16.0', '1.17.0', '1.18.0', '1.19.0', '1.20.0'}

    @property
    def lightweight_task_nodes(self) -> bool:
        return self.application_version in {'1.17.0', '1.18.0', '1.19.0', '1.20.0'}

    @property
    def work_edition(self) -> str | None:
        return 'capstone-graph-work/1' if self.application_version in {'1.12.0', '1.13.0', '1.14.0', '1.15.0', '1.16.0', '1.17.0', '1.18.0', '1.19.0', '1.20.0'} else None

    def work_policy(self) -> dict:
        if not self.work_edition:
            raise ValueError('research work policy is not selected')
        resource = '1.16' if self.goal_driven_execution else '1.12'
        return json.loads(files(__package__).joinpath(f'resources/graph-work-policy-{resource}.json').read_text())

    def capability(self) -> dict:
        return {'profile_id': 'enterprise-research', 'profile_version': self.application_version,
            'pack_id': 'enterprise-research-methods', 'pack_version': self.pack_version,
            'system_policy_sha256': sha256(self.system_policy.encode()).hexdigest(),
            'policy_sha256': self.policy_sha256, 'guides_sha256': self.guides_sha256,
            **({'graph_work_edition': self.work_edition, 'graph_work_policy_sha256': sha256(json.dumps(self.work_policy(), sort_keys=True, separators=(',', ':')).encode()).hexdigest()} if self.work_edition else {})}


@lru_cache(maxsize=1)
def registered_research_policies() -> tuple[ResearchPolicyRegistration, ...]:
    """Host-owned exact publications, checked against their immutable Pack assets."""
    from enterprise_research import ResearchPolicy, ResearchGuides
    catalog = json.loads(files(__package__).joinpath('resources/research-policy-catalog.json').read_text())
    if catalog.get('schema') != 'capstone-research-policy-catalog/1':
        raise ValueError('research policy catalog is invalid')
    versions = {'1.1.0': '1.0.0', '1.2.0': '1.1.0', '1.3.0': '1.2.0', '1.4.0': '1.3.0', '1.5.0': '1.4.0', '1.6.0': '1.5.0', '1.7.0': '1.6.0', '1.8.0': '1.7.0', '1.9.0': '1.7.0', '1.10.0': '1.8.0', '1.11.0': '1.9.0', '1.12.0': '1.10.0', '1.13.0': '1.11.0', '1.14.0': '1.12.0', '1.15.0': '1.12.0', '1.16.0': '1.13.0', '1.17.0': '1.14.0', '1.18.0': '1.15.0', '1.19.0': '1.16.0', '1.20.0': '1.17.0'}
    entries = []
    for item in catalog['policies']:
        entry = ResearchPolicyRegistration(**{key: item[key] for key in ResearchPolicyRegistration.__dataclass_fields__})
        policy = ResearchPolicy(entry.pack_version, variant=entry.variant).load()
        provider = ResearchGuides(entry.pack_version, variant=entry.variant)
        guides = [dict(provider.open(guide['resource_id'])) for guide in provider.load()]
        if entry.application_version in {'1.13.0', '1.14.0', '1.15.0', '1.16.0', '1.17.0', '1.18.0', '1.19.0', '1.20.0'}:
            from .task_planning_policy import task_planning_policy
            shared = task_planning_policy({'1.13.0': '1.0.0', '1.14.0': '1.1.0', '1.15.0': '1.2.0', '1.16.0': '1.3.0', '1.17.0': '1.4.0', '1.18.0': '1.5.0', '1.19.0': '1.6.0', '1.20.0': '1.7.0'}[entry.application_version])
            if entry.system_policy != POLICY_TEXT + '\n\n' + shared.text + '\n\n' + policy:
                raise ValueError('research adapter does not select the exact shared planning policy')
        if (versions.get(entry.application_version) != entry.pack_version
                or sha256(policy.encode()).hexdigest() != entry.policy_sha256
                or sha256(json.dumps(guides, ensure_ascii=False, sort_keys=True).encode()).hexdigest() != entry.guides_sha256
                or not entry.system_policy or any(previous.system_policy == entry.system_policy for previous in entries)):
            raise ValueError('research policy publication does not match registered Pack resources')
        entries.append(entry)
    return tuple(entries)


def registered_research_policy(version: str, variant: str = 'default') -> ResearchPolicyRegistration:
    return next((entry for entry in registered_research_policies()
                 if entry.application_version == version and entry.variant == variant), None) or _unknown_research_policy()


def _unknown_research_policy():
    raise ValueError('research policy publication is not registered')


def resolve_research_policy(text: object) -> ResearchPolicyRegistration | None:
    return next((entry for entry in registered_research_policies() if entry.system_policy == text), None)


def research_policy_capabilities() -> list[dict]:
    return [entry.capability() for entry in registered_research_policies() if entry.variant == 'default']


def research_policy_for_binding(binding: Mapping) -> ResearchPolicyRegistration:
    profile = binding.get('application_profile', {})
    packs = binding.get('pack_bindings')
    if not isinstance(packs, (tuple, list)) or len(packs) != 1 or not isinstance(packs[0], Mapping):
        raise ValueError('research binding has no registered Pack publication')
    pack = packs[0]
    for entry in registered_research_policies():
        if (profile == {'profile_id': 'enterprise-research', 'profile_version': entry.application_version}
                and pack.get('pack_id') == 'enterprise-research-methods'
                and pack.get('pack_version') == entry.pack_version
                and pack.get('policy_sha256') == entry.policy_sha256
                and pack.get('guides_sha256') == entry.guides_sha256):
            return entry
    raise ValueError('research binding Pack hashes are not a registered publication')


RESEARCH_POLICY_TEXT = registered_research_policy('1.1.0').system_policy
SPLIT_RESEARCH_POLICY_TEXT = registered_research_policy('1.2.0').system_policy
REVIEWED_RESEARCH_POLICY_TEXT = registered_research_policy('1.3.0').system_policy
CURRENT_RESEARCH_POLICY_TEXT = registered_research_policy('1.9.0').system_policy

from .application_capacity import limits


def public_document(value):
    if isinstance(value, Mapping):
        return {key: public_document(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [public_document(item) for item in value]
    return value


def checked_session_work(link, source):
    """An application-selected work revision, separate from prior message history."""
    ids = {'thread_id', 'work_id', 'research_id', 'attempt_id'}
    if (not isinstance(link, dict) or set(link) != ids | {'schema', 'goal_revision', 'previous'}
            or link['schema'] != 'session-work/1' or type(link['goal_revision']) is not int
            or not 0 < link['goal_revision'] < 2**53
            or any(not isinstance(link[key], str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', link[key])
                   for key in ids)):
        raise ValueError('Invalid session work identity')
    previous = link['previous']
    if previous is not None and (
            not isinstance(previous, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', previous)
            or previous == link['attempt_id']
            or source != {'thread_id': link['thread_id'], 'attempt_id': previous}):
        raise ValueError('Invalid session work predecessor')
    return link


def _session_work(claim, source):
    task = getattr(claim, 'task_context', None)
    if task is None or (claim.submission or {}).get('work_mode') != 'aligned':
        return {}
    binding = task.binding
    if binding.thread_id != claim.thread_id:
        raise ValueError('Session work thread changed')
    # Reading history alone does not authorize inheriting its work.
    previous = task.task_state_ref
    if (source != {'thread_id': claim.thread_id, 'attempt_id': previous}
            or (claim.submission or {}).get('_debug_investigation')):
        previous = None
    submission = claim.submission or {}
    inputs = {}
    if submission.get('_resource_manifests') and 'attachment_refs' in submission:
        # Inventory is broader than the files attached to this instruction.
        inputs = {'work_inputs': {'schema': 'work-inputs/1', 'attached': list(submission['attachment_refs'])}}
    return {**inputs, 'session_work': {'schema': 'session-work/1', **binding.to_document(),
            'goal_revision': task.goal_revision, 'attempt_id': claim.attempt.attempt_id, 'previous': previous}}


def checked_native_context(value):
    value = public_document(value)
    fields = {'policy', 'selected_task_records', 'selected_task_source', 'records_truncated'}
    if isinstance(value, dict) and 'conversation_entry' in value:
        inputs = value.get('work_inputs')
        if (value['conversation_entry'] != CONVERSATION_ENTRY or value.get('work_mode') != 'aligned'
                or value.get('deep_research') is not False or 'session_work' not in value
                or 'graph_work' not in value or {'debug_scope', 'goal_step', 'mission_binding', 'mission_equipment',
                    'work_selection', 'alignment_response', 'materials', 'material_notices'} & value.keys()
                or (isinstance(inputs, dict) and inputs.get('attached'))):
            raise ValueError('Invalid conversation entry scope')
        fields.add('conversation_entry')
    if isinstance(value, dict) and 'work_selection' in value:
        if value.get('work_mode') != 'aligned' or 'alignment_response' in value:
            raise ValueError('Selected work needs an aligned instruction')
        fields.add('work_selection')
    if isinstance(value, dict) and 'session_work' in value:
        if value.get('work_mode') != 'aligned':
            raise ValueError('Session work requires an aligned instruction')
        checked_session_work(value['session_work'], value.get('selected_task_source'))
        fields.add('session_work')
        if 'work_inputs' in value:
            fields.add('work_inputs')
    if isinstance(value, dict) and 'debug_scope' in value:
        from .debug_sources import checked_debug_scope
        checked_debug_scope(value['debug_scope'])
        fields.add('debug_scope')
    if isinstance(value, dict) and 'goal_step' in value:
        from .session_goal_plan import checked_goal_step
        checked_goal_step(value['goal_step'])
        fields.add('goal_step')
    if (not isinstance(value, dict) or not fields <= set(value) or set(value) - fields - {'materials', 'material_notices', 'resource_manifests', 'resource_origins', 'graph_work', 'systematic_diagnosis', 'tool_composition', 'llm_call_pool', 'deep_research', 'llm_selection', 'gateway_binding', 'mission_binding', 'mission_equipment', 'mission_review', 'work_mode', 'alignment_response', 'app_context'}
            or type(value['records_truncated']) is not bool
            or not isinstance(value['selected_task_records'], list) or len(value['selected_task_records']) > 64):
        raise ValueError('native task context is invalid')
    from .native_mission import CATALOG, checked_binding
    binding = None
    if 'mission_binding' in value:
        binding = checked_binding(value['mission_binding'])
    elif isinstance(value['policy'], dict) and set(value['policy'].get('allowed_tools', ())) & set(CATALOG):
        raise ValueError('Mission tools need an application-owned binding')
    if 'mission_review' in value:
        from .native_mission import checked_review
        review=checked_review(value['mission_review'])
        if binding is None or binding['mission_id']!=review['mission_id'] or binding['origin']!=review['origin']:
            raise ValueError('Mission review does not match its organizer binding')
    if 'mission_equipment' in value:
        from .native_mission import checked_equipment,resource_protocol_tools
        selection = checked_equipment(value['mission_equipment'])
        if isinstance(value['policy'], dict) and isinstance(value['policy'].get('allowed_tools'), list):
            current = set(value['policy']['allowed_tools'])
            protocol=resource_protocol_tools(current,value.get('resource_manifests',[]))
            if (current & set(selection['denied_tools']) or selection['allowed_tools'] is not None
                    and not current <= set(selection['allowed_tools'])|protocol):
                raise ValueError('native Mission equipment was not enforced')
    if 'gateway_binding' in value:
        gateway = value['gateway_binding']
        if (not isinstance(gateway, dict) or set(gateway) != {'connection_id', 'instance_id', 'catalog_revision'}
                or any(item is not None and (not isinstance(item, str) or not 0 < len(item) <= 256) for item in gateway.values())
                or (gateway['catalog_revision'] is not None and not gateway['instance_id'])):
            raise ValueError('native gateway binding is invalid')
    if 'llm_selection' in value:
        selection = value['llm_selection']
        if not isinstance(selection, dict) or set(selection) != {'profile_id', 'provider', 'model', 'profile_revision'} or any(not isinstance(v, str) or not v for v in selection.values()):
            raise ValueError('Invalid frozen LLM selection')
    if 'deep_research' in value and type(value['deep_research']) is not bool:
        raise ValueError('native research choice is invalid')
    if 'work_mode' in value and value['work_mode'] not in ('aligned', 'answer_only'):
        raise ValueError('native work mode is invalid')
    if value.get('work_mode') == 'answer_only':
        if (value.keys() - {'work_mode', 'llm_selection', 'app_context', 'policy', 'selected_task_records',
                            'selected_task_source', 'records_truncated', 'deep_research'}
                or value.get('deep_research') is not False or value['selected_task_source'] is not None
                or value['selected_task_records'] or value['records_truncated']
                or value['policy'] != _answer_policy()):
            raise ValueError('Answer-only execution cannot include tool or research grants')
    if 'alignment_response' in value:
        from .alignment_memory import checked_alignment_response
        if value.get('work_mode') != 'aligned' or checked_alignment_response(value['alignment_response']) != value['alignment_response']:
            raise ValueError('native alignment response is invalid')
    if 'app_context' in value:
        if checked_app_context(value['app_context']) != value['app_context']:
            raise ValueError('native app_context is invalid')
    materials = value.get('materials', [])
    from .resource_manifest import checked_resource
    resources = value.get('resource_manifests', [])
    if not isinstance(resources, list):
        raise ValueError('resource manifest exceeds context bounds')
    for resource in resources:
        if checked_resource(resource) != resource:
            raise ValueError('resource manifest is not canonical')
    from .continuation_resources import checked_origin
    origins = value.get('resource_origins', [])
    # Each entry has already passed checked_resource and canonical equality.
    by_id = {item['resource_id']: item for item in cast(list[dict], resources)}
    attached = None
    if 'work_inputs' in value:
        inputs = value['work_inputs']
        session = value.get('session_work')
        if (not isinstance(inputs, dict) or not isinstance(session, dict) or not by_id
                or set(inputs) != {'schema', 'attached'} or inputs['schema'] != 'work-inputs/1'):
            raise ValueError('Invalid instruction file selection')
        attached = inputs['attached']
        if (not isinstance(attached, list)
                or any(not isinstance(key, str) or key not in by_id
                       or by_id[key]['thread_id'] != session['thread_id'] for key in attached)
                or len(set(attached)) != len(attached)):
            raise ValueError('Invalid instruction file selection')
    if 'work_selection' in value:
        from .work_selection import checked_selection, REPORT_SCHEMA
        selected = checked_selection(value['work_selection'], resources=resources, attached=attached)
        if selected['schema'] == REPORT_SCHEMA and 'work_inputs' not in value:
            raise ValueError('Missing report input selection')
    if (not isinstance(origins, list) or len(by_id) != len(resources)
            or len({item['resource_id'] for item in origins
                    if isinstance(item, dict) and isinstance(item.get('resource_id'), str)}) != len(origins)):
        raise ValueError('invalid continuation resource origins')
    for origin in origins:
        resource = by_id.get(origin.get('resource_id')) if isinstance(origin, dict) and isinstance(origin.get('resource_id'), str) else None
        if resource is None or checked_origin(origin, resource['thread_id']) != origin:
            raise ValueError('continuation origin is not resource-bound')
    notices = value.get('material_notices', [])
    if not isinstance(notices, list) or len(notices) > 64 or any(not isinstance(note, str) or len(note) > 400 for note in notices):
        raise ValueError('native material notices are invalid')
    if not isinstance(materials, list) or len(materials) > limits.inline_material_count:
        raise ValueError('native materials exceed count bounds')
    total = 0
    for material in materials:
        if not isinstance(material, dict):
            raise ValueError('native material is invalid')
        try:
            data = base64.b64decode(material['content_base64'], validate=True)
            data.decode('utf-8')
            name = material['file_name']
            if (material['schema'] != 'capstone-thread-material/1'
                    or not re.fullmatch(r'material_[a-f0-9]{32}', material['material_id'])
                    or not isinstance(name, str) or not name or len(name.encode()) > 255
                    or PurePosixPath(name).name != name or '\\' in name or any(ord(c) < 32 or ord(c) == 127 for c in name)
                    or PurePosixPath(name).suffix.lower() not in TEXT_DOCUMENT_TYPES
                    or '\0' in data.decode('utf-8')
                    or len(data) != material['size_bytes'] or sha256(data).hexdigest() != material['sha256']):
                raise ValueError('native material identity changed')
            total += len(data)
        except (KeyError, TypeError, UnicodeDecodeError, ValueError):
            raise ValueError('native material is invalid') from None
    if total > limits.inline_material_bytes:
        raise ValueError('native materials exceed byte bounds')
    declared = value['selected_task_source']
    if declared is not None and (not isinstance(declared, dict) or set(declared) != {'thread_id', 'attempt_id'}
            or any(not isinstance(item, str) or not item for item in declared.values())):
        raise ValueError('native selected task source is invalid')
    policy = value['policy']
    if (not isinstance(policy, dict) or set(policy) != {'schema', 'system_policy', 'allowed_tools', 'external_lookup_enabled'}
            or policy['schema'] != 'capstone-conversation-policy/1'
            or policy['system_policy'] not in (POLICY_TEXT, GENERAL_CHAT_POLICY_TEXT,
                LEGACY_POLICY_TEXT, LEGACY_GENERAL_CHAT_POLICY_TEXT, MATERIAL_POLICY_TEXT,
                MATERIAL_GENERAL_CHAT_POLICY_TEXT)
                and resolve_research_policy(policy['system_policy']) is None
            or policy['external_lookup_enabled'] is not False
            or not isinstance(policy['allowed_tools'], list) or len(policy['allowed_tools']) > 256
            or any(not isinstance(item, str) or not item or len(item) > 256 for item in policy['allowed_tools'])
            or len(set(policy['allowed_tools'])) != len(policy['allowed_tools'])):
        raise ValueError('native application policy is invalid')
    publication = resolve_research_policy(policy['system_policy'])
    from .native_diagnosis import DIAGNOSIS_POLICY, DIAGNOSIS_TOOLS
    from .native_tool_composition import COMPOSITION_POLICY, COMPOSITION_TOOLS
    composition = value.get('tool_composition')
    if ((composition is not None and composition != COMPOSITION_POLICY)
            or set(policy['allowed_tools']) & set(COMPOSITION_TOOLS) and composition != COMPOSITION_POLICY):
        raise ValueError('native composition policy is not registered')
    from .native_llm_pool import LLM_CALL_POOL_TOOLS, registered_llm_call_pool
    pool = value.get('llm_call_pool')
    if (('llm_call_pool' in value and not registered_llm_call_pool(pool))
            or set(policy['allowed_tools']) & set(LLM_CALL_POOL_TOOLS) and not registered_llm_call_pool(pool)):
        raise ValueError('native LLM call pool policy is not registered')
    diagnosis = value.get('systematic_diagnosis')
    if ((diagnosis is not None and diagnosis != DIAGNOSIS_POLICY)
            or set(policy['allowed_tools']) & set(DIAGNOSIS_TOOLS) and diagnosis != DIAGNOSIS_POLICY):
        raise ValueError('native diagnosis policy is not registered')
    work = value.get('graph_work')
    if publication and publication.work_edition:
        if (not isinstance(work, dict) or set(work) != {'edition', 'started_at_ms'}
                or work['edition'] != publication.work_edition or type(work['started_at_ms']) is not int
                or not 0 < work['started_at_ms'] < 2**53):
            raise ValueError('native graph work needs its trusted attempt origin')
    elif work is not None:
        raise ValueError('native graph work edition is not selected')
    source = None
    cursor = 0
    for page in value['selected_task_records']:
        if (not isinstance(page, dict) or page.get('schema') != 'capstone-selected-task-records/1'
                or page.get('historical_only') is not True or type(page.get('has_more')) is not bool
                or not isinstance(page.get('events'), list) or type(page.get('next_after')) is not int
                or page['next_after'] < cursor):
            raise ValueError('native selected task records are invalid')
        identity = (page.get('thread_id'), page.get('attempt_id'))
        if any(not isinstance(item, str) or not item for item in identity) or source is not None and source != identity:
            raise ValueError('native selected task source changed')
        source, cursor = identity, page['next_after']
    if source is not None and declared != {'thread_id': source[0], 'attempt_id': source[1]}:
        raise ValueError('native selected task identity changed')
    encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
    if len(encoded.encode()) > limits.native_context_bytes:
        raise ValueError('native context exceeds bounds')
    return json.loads(encoded)


def _answer_policy():
    return {'schema': 'capstone-conversation-policy/1', 'system_policy': GENERAL_CHAT_POLICY_TEXT,
            'allowed_tools': [], 'external_lookup_enabled': False}


def native_context_for(claim, binding):
    submission = claim.submission or {}
    if submission.get('work_mode') == 'answer_only':
        if (binding['application_profile']['profile_id'] != 'general-chat'
                or submission.get('input', {}).get('kind') != 'text'
                or {'_mission', '_mission_equipment', '_goal_step', '_debug_investigation',
                    'alignment_response', 'work_selection', 'resource_profile', '_task_handoff',
                    '_materials', '_resource_manifests', '_domain_execution'}.intersection(submission)):
            raise ValueError('Conflicting answer-only execution')
        return checked_native_context({
            'work_mode': 'answer_only', 'policy': _answer_policy(), 'deep_research': False,
            'selected_task_records': [], 'selected_task_source': None, 'records_truncated': False,
            **{k: public_document(submission[k]) for k in ('llm_selection', 'app_context') if k in submission}})
    from datetime import datetime
    from .enterprise_application import resolve_native_profile
    governed = binding['application_profile']['profile_id'] == 'enterprise-research' and binding['application_profile']['profile_version'] != '1.0.0'
    entry = research_policy_for_binding(binding) if governed else None
    profile = resolve_native_profile(binding['application_profile']['profile_id'],
                                     binding['application_profile']['profile_version'],
                                     policy_variant=entry.variant if entry else 'default')
    tools = set(binding['capability'].get('native_builtin_tools', ()))
    from .presentation_template_contract import PRESENTATION_LIBRARY_CAPABILITY
    if (binding['application_profile']['profile_id'] == 'enterprise-research'
            and binding['capability'].get('presentation_library') == PRESENTATION_LIBRARY_CAPABILITY
            and {'bash', 'write'} <= tools):
        tools.add('agent_presentations')
    from .native_diagnosis import DIAGNOSIS_POLICY, DIAGNOSIS_TOOLS
    diagnosis = binding['capability'].get('systematic_diagnosis')
    if diagnosis == DIAGNOSIS_POLICY:
        tools.update(DIAGNOSIS_TOOLS)
    gateway_tools = ()
    if binding['application_profile']['profile_id'] == 'enterprise-research':
        gateway = binding['capability'].get('data_gateway', {})
        if gateway.get('available'):
            gateway_tools = tuple(gateway['catalog']['tools'])
            tools.update(gateway_tools)
    from .native_research_bridge import research_tools_for_profile
    tools.update(research_tools_for_profile(binding['application_profile']['profile_id'],
                                           binding['application_profile']['profile_version']))
    from .native_tool_composition import COMPOSITION_POLICY, COMPOSITION_TOOLS
    composition = (binding['capability'].get('tool_composition') == COMPOSITION_POLICY
        and bool(gateway_tools) and {'bash', 'write'} <= tools)
    if composition:
        tools.update(COMPOSITION_TOOLS)
    goal_step = submission.get('_goal_step')
    if goal_step is not None and (claim.task_context is None or
            goal_step['goal']['objective_revision'] != claim.task_context.goal_revision):
        raise ValueError('Goal step does not match the admitted objective revision')
    from .native_mission import CATALOG, SCHEMA, checked_binding
    mission = submission.get('_mission')
    review = None
    if mission is not None:
        mission = checked_binding(mission)
        origin = mission['origin']
        if (origin['thread_id'] != claim.thread_id or origin.get('work_id') is not None and
                (claim.task_context is None or origin['work_id'] != claim.task_context.binding.work_id)):
            raise ValueError('Mission binding does not own this conversation execution')
        if SCHEMA not in binding['capability'].get('mission_schemas', ()):
            raise ValueError('selected native executor does not support Mission tools')
        tools.update(CATALOG)
        if submission.get('_mission_review') is not None:
            from .native_mission import checked_review
            review=checked_review(public_document(submission['_mission_review']))
    from .native_llm_pool import LLM_CALL_POOL_POLICY, LLM_CALL_POOL_TOOLS, registered_llm_call_pool
    llm_pool = (binding['application_profile']['profile_id'] == 'enterprise-research'
                and registered_llm_call_pool(public_document(binding['capability'].get('llm_call_pool'))))
    if llm_pool:
        tools.update(LLM_CALL_POOL_TOOLS)
    if submission.get('input', {}).get('kind') == 'skill_invocation':
        selected = next((item for item in binding['capability']['resource_profiles']['delegated_pi']['resources']
                         if item['id'] == submission['input']['skill_id'] and item['kind'] == 'skill'), None)
        if selected is None or not selected['ready']:
            raise ValueError('selected native skill is unavailable')
        tools.update(selected['required_tools'])
    pages, cursor, truncated, source = [], 0, False, None
    materials = public_document(submission.get('_materials', []))
    material_bytes = len(json.dumps(materials).encode())
    reader = claim.selected_task_reader
    while reader is not None:
        page = reader.read(after=cursor, limit=4)
        source = {'thread_id': page['thread_id'], 'attempt_id': page['attempt_id']}
        if len(json.dumps([*pages, page], ensure_ascii=False).encode()) > limits.native_context_bytes - 32768 - material_bytes or len(pages) >= 64:
            truncated = True
            break
        pages.append(page)
        if not page['has_more']:
            break
        if page['next_after'] <= cursor:
            raise ValueError('native history cursor did not advance')
        cursor = page['next_after']
    if pages:
        tools.add('agent_task_records_read')
    from .continuation_resources import artifact_origin
    origins = [artifact_origin(public_document(item)) for item in submission.get('_continuation_artifacts', [])]
    if submission.get('_resource_manifests'):
        tools.add('agent_resource_open')
        historical_ids = {item['resource_id'] for item in origins}
        historical_ids.update(grant['resource']['resource_id'] for grant in submission.get('_delegation_resources', []))
        if any(item['resource_id'] not in historical_ids
               for item in submission['_resource_manifests']):
            tools.add('agent_resource_read')
    work = {}
    if entry and entry.work_edition:
        if not isinstance(getattr(claim, 'started_at', None), str):
            raise ValueError('graph work requires the trusted attempt start')
        started = datetime.fromisoformat(claim.started_at.replace('Z', '+00:00'))
        if started.tzinfo is None:
            raise ValueError('graph work attempt start needs timezone')
        work = {'graph_work': {'edition': entry.work_edition, 'started_at_ms': int(started.timestamp() * 1000)}}
    gateway = binding['capability'].get('data_gateway', {})
    gateway_source = gateway.get('session_binding', {})
    frozen_gateway = {'connection_id': gateway.get('connection_id') or gateway_source.get('connection_id'),
        'instance_id': gateway.get('identity', {}).get('instance_id') or gateway_source.get('instance_id'),
        'catalog_revision': gateway.get('catalog', {}).get('revision') if gateway.get('available') else None}
    if frozen_gateway['instance_id'] is None:
        frozen_gateway['catalog_revision'] = None
    selection = submission.get('_mission_equipment')
    confirmed = {}
    if 'work_selection' in submission:
        from .work_selection import checked_selection, supported
        if (not supported(binding, submission['work_selection'])
                or submission.get('work_mode') != 'aligned' or claim.task_context is None):
            raise ValueError('Selected work requires an authorized work executor')
        confirmed['work_selection'] = checked_selection(public_document(submission['work_selection']),
            instruction=claim.instruction, resources=public_document(submission.get('_resource_manifests', [])))
    if selection is not None:
        from .native_mission import equipment_tools, registry_revision,resource_protocol_tools
        if submission.get('_mission_equipment_binding_revision') != registry_revision(public_document(binding)):
            raise MissionEquipmentChanged('Mission equipment registry changed before execution')
        protocol=resource_protocol_tools(tools,submission.get('_resource_manifests',[]))
        tools = equipment_tools(tools, selection,protocol_tools=protocol)
    return checked_native_context({'policy': {'schema': 'capstone-conversation-policy/1',
        'system_policy': profile.application_policy.load(), 'allowed_tools': sorted(tools),
        'external_lookup_enabled': False}, 'selected_task_records': pages,
        'selected_task_source': source, 'records_truncated': truncated, **work, **_session_work(claim, source), **confirmed,
        **({'goal_step': goal_step} if goal_step is not None else {}),
        **({'mission_binding': mission} if mission is not None else {}),
        **({'mission_review': review} if review is not None else {}),
        **({'mission_equipment': selection} if selection is not None else {}),
        **({'gateway_binding': frozen_gateway} if gateway.get('session_binding') is not None or frozen_gateway['instance_id'] else {}),
        'deep_research': False,  # Wire compatibility with older native executors.
        **({'llm_selection': submission['llm_selection']} if 'llm_selection' in submission else {}),
        **({'work_mode': 'aligned'} if submission.get('work_mode') == 'aligned' else {}),
        **({'conversation_entry': CONVERSATION_ENTRY}
           if automatic_conversation(submission, binding) and claim.task_context is not None else {}),
        **({'alignment_response': public_document(submission['alignment_response'])}
           if submission.get('work_mode') == 'aligned' and 'alignment_response' in submission else {}),
        **({'app_context': public_document(submission['app_context'])}
           if 'app_context' in submission else {}),
        **({'systematic_diagnosis': DIAGNOSIS_POLICY} if diagnosis == DIAGNOSIS_POLICY else {}),
        **({'tool_composition': COMPOSITION_POLICY} if composition else {}),
        **({'llm_call_pool': LLM_CALL_POOL_POLICY} if llm_pool else {}),
        **({'materials': materials} if materials else {}),
        **({'resource_manifests': public_document(submission['_resource_manifests'])} if submission.get('_resource_manifests') else {}),
        **({'resource_origins': origins} if origins else {}),
        **({'material_notices': public_document(submission['_material_notices'])} if submission.get('_material_notices') else {})})
