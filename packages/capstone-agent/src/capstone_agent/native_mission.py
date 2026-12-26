"""Application-owned Mission tool publication and bounded native transport.

The native host only transports requests. The leased application worker calls
Control, which owns all Mission state and registered resource admission.
"""
from copy import deepcopy
import json
import re
from datetime import datetime,timedelta
from hashlib import sha256
from threading import RLock

from jsonschema import Draft202012Validator

from .application_capacity import limits, require_capacity

SCHEMA = 'capstone-native-mission/1'


def registry_revision(binding):
    capability = deepcopy(binding.get('capability', {}))
    gateway = capability.get('data_gateway')
    if isinstance(gateway, dict):
        # prepare_admission adds both fields for this session. The registered
        # connection, identity, catalog and tool grants remain in the digest.
        gateway.pop('session_bound', None)
        gateway.pop('session_binding', None)
        if not gateway:
            capability.pop('data_gateway')
    return sha256(json.dumps({'identity': binding.get('identity'), 'capability': capability},
        sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def obj(properties, required=None):
    return dict(type='object', properties=properties, additionalProperties=False,
                required=list(properties) if required is None else required)


IDENTITY = dict(type='string', pattern=r'^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$')
TEXT = dict(type='string', minLength=1, maxLength=16384)
TASK_MODE_GUIDANCE = (
    'Choose the execution mode separately for each child Task. Use single for one bounded '
    'Instruction with a directly checkable result. Use goal when the child needs several '
    'rounds of execution, verification or revision against one objective. A Mission can mix both modes. '
    'Prefer independent child conversations for tasks with separate work and deliverables. If the '
    'task needs several rounds in the main conversation, select goal with placement origin.'
)
REF = obj(dict(schema={'const': 'capstone-mission-equipment-reference/1'},
    kind={'enum': ['capability', 'resource_profile', 'resource', 'skill']}, id=IDENTITY,
    revision=dict(type='string', minLength=1, maxLength=256)))
TASK = obj(dict(task_id=IDENTITY, objective=TEXT,
    origin_instruction_refs=dict(type='array', items=IDENTITY, uniqueItems=True, maxItems=16,
        description='Select origin_instruction_refs event IDs from agent_mission_read when the Task needs exact user instructions or decisions. The host binds their original text and source identities into the delegated objective.'),
    delivery_requirements=dict(type='array', items=TEXT, minItems=1, maxItems=64),
    depends_on=dict(type='array', items=IDENTITY, uniqueItems=True, maxItems=64,
        description='List required predecessor Tasks. Omit for a new independent Task or to keep saved dependencies.'),
    agent_id=IDENTITY, mode={'enum':['single', 'goal'], 'description':TASK_MODE_GUIDANCE},
    placement={'enum':['child', 'origin'], 'description':'Defaults to a child conversation. Origin is available only for Goal mode.'},
    max_attempts=dict(type='integer', minimum=1,
        description='Use exactly 1 for single. For goal, set the budget for its execution and review plan.'),
    required_products=dict(type='array', items=dict(type='string', minLength=1, maxLength=255), uniqueItems=True, maxItems=64),
    required_reference_sources=dict(type='array', items=dict(enum=['authority_source', 'gateway_source']),
        uniqueItems=True, maxItems=2, description='Required when the Task must produce a reusable authority or gateway reference. A saved answer or file cannot satisfy this requirement.'),
    equipment=dict(type='array', items=REF, maxItems=64,
        description='Explicit capability selection limits what the child can use. Include the tools needed for every delivery requirement. For a child that must author a file, select a published workspace writing tool or retain application defaults. A skill or resource profile does not add omitted tools.'),
    restrictions=dict(type='array', items=REF, maxItems=64)),
    ['task_id', 'objective', 'delivery_requirements', 'agent_id', 'mode', 'max_attempts'])
REVISION = dict(type='integer', minimum=1,
    description='Exact Mission.revision from the latest returned Mission object (read or command receipt). Never use Mission.plan_revision as expected_revision.')
PLAN_REVISION = dict(type='integer', minimum=1,
    description='Exact Mission.plan_revision of the inspected plan being concluded. This is separate from Mission.revision used for expected_revision.')
PRODUCT_EVIDENCE = obj(dict(kind={'const':'product'},task_id=IDENTITY,
    artifact_id=dict(type='string',minLength=1,maxLength=256),sha256=dict(type='string',pattern='^[a-f0-9]{64}$')))
ANSWER_EVIDENCE = obj(dict(kind={'const':'answer'},task_id=IDENTITY,answer_ref=IDENTITY))
CRITERION_VERDICT = {**obj(dict(criterion_index=dict(type='integer',minimum=0),
    status={'enum':['met','not_met','unknown']},explanation=TEXT,
    evidence=dict(type='array',items={'oneOf':[PRODUCT_EVIDENCE,ANSWER_EVIDENCE]},maxItems=64))),
    'allOf':[{'if':{'properties':{'status':{'const':'met'}}},'then':{'properties':{'evidence':{'minItems':1}}}}]}
CATALOG = {
    'agent_mission_read': dict(description='Read the Mission associated with this conversation and its currently registered equipment references and agents. Use their exact identities and revisions; availability does not require initialization or selection. Planning is not execution or acceptance.', inputSchema=obj({})),
    'agent_mission_update_plan': dict(description='Incrementally prepare the associated Mission plan from the user intent. Preserve Tasks, execution modes and dependencies the user explicitly requires, including required records of failures. Omit acceptance_criteria to keep the saved criteria. Keep unrelated Tasks.',
        inputSchema=obj(dict(expected_revision=REVISION, acceptance_criteria=dict(type='array', items=TEXT, maxItems=64),
                             tasks=dict(type='array', items=TASK, maxItems=64),
                             removed_task_ids=dict(type='array',items=IDENTITY,maxItems=64,uniqueItems=True)),
                        ['expected_revision','tasks'])),
    'agent_mission_prepare_task': dict(description='Add or update one pending executable Task with task-relevant registered capability, Domain Pack, resource_profile, exact registered skill or exact published resource versions from the Mission equipment catalog. Select the exact published Domain Pack for its domain work. Use depends_on to carry authorized saved products and authority receipts from verified predecessor Tasks. Select a relevant subset when useful and briefly explain the choice in conversation; empty references retain application defaults. For frozen authorized inputs, the application preserves required bounded read-only resource interfaces within source grants and explicit denies; do not guess these helpers as business equipment. Exact denied tool names do not imply filesystem isolation: bash can still write when admitted. Active Tasks cannot be rewritten; request pause and confirm the actual stop before replanning.',
        inputSchema=obj(dict(expected_revision=REVISION, task=TASK))),
    'agent_mission_bind_origin_execution': dict(description='Bind direct execution only for a simple, self-contained Instruction that needs one execution and one delivery check in the main conversation. A broad Task label does not make distinct stages into one Instruction. For work with separate deliverables or execution and independent verification, record their Task boundaries and use the admitted plan. Bind the current turn before doing direct work. The application verifies its saved delivery and resumes Mission review after the turn ends.',
        inputSchema=obj(dict(expected_revision=REVISION, task_id=IDENTITY))),
    'agent_mission_ready': dict(description='Release the admitted plan for dispatch. Independent Tasks normally use child conversations. A Goal Task with placement origin runs in the main conversation after this organizer turn finishes. Call only when Tasks, acceptance criteria and equipment are admitted. A real Task boundary resumes organization automatically. Do not poll state while waiting. If no dependency-ready Task remains, inspect saved results and decide what work or verification remains.',
        inputSchema=obj(dict(expected_revision=REVISION))),
    'agent_mission_control': dict(description='Request control of the associated Mission. Read the actual state after requesting a pause. While paused, answer independent user instructions in the conversation. The user resumes the Mission through its explicit resume command before organizer work continues.',
        inputSchema=obj(dict(expected_revision=REVISION, action={'enum':['pause','resume','cancel']}))),
    'agent_mission_conclude': dict(description='Assess every current acceptance criterion once against actual saved results. Include exact verified product artifact/hash or saved answer references for every met verdict; report not_met or unknown honestly. Requires current plan revision and no active execution; all-met delivery additionally requires all Tasks verified. Continue any independent executable tasks before concluding. When none remain, any not_met/unknown closes with a saved partial delivery. Full delivery remains subject to user acceptance.',
        inputSchema=obj(dict(expected_revision=REVISION,plan_revision=PLAN_REVISION,summary=dict(type='string',minLength=1,maxLength=4096),
            criteria_verdicts=dict(type='array',items=CRITERION_VERDICT,minItems=1,maxItems=64)))),
    'agent_mission_wait': dict(description='Wait for an admitted Task boundary, then finish this organizer turn. The actual boundary resumes organization. Continue independent work when available. If further work depends on a user decision, wait until user and state the concrete question.',
        inputSchema=obj(dict(expected_revision=REVISION,until={'enum':['task_boundary','user']},reason=dict(type='string',minLength=1,maxLength=4096)))),
}


def mission_entry_guidance(instruction):
    """Supply the delivery contract for an explicit Mission start."""
    if not re.match(r'^/mission(?:\s|$)', instruction):
        return None
    return (
        'The user explicitly started the Mission associated with this turn. '
        'Keep the Mission objective and acceptance criteria throughout execution and final delivery. '
        'Assess the work before choosing execution: an Instruction is one bounded action with an '
        'immediately checkable result. A Goal needs several execution and review rounds against one '
        'objective. A Mission coordinates Tasks with distinct results, roles, or dependencies. '
        'Use separate Tasks for independently verifiable results and explicit depends_on for required '
        'handoffs. Prefer delegation to child conversations for complex work when the granted '
        'capabilities and resources support it. Explain the selected execution structure in the '
        'organizer update. For the first delegation identify the open question, which registered agent can answer it and why, the evidence to return, and which later decision depends on it. Revise pending work after inspecting that evidence. '
        + TASK_MODE_GUIDANCE + ' '
        'Use the registered Mission tools to record the acceptance criteria and executable work. '
        'Use this one-turn direct execution path only for a simple Instruction. When work needs '
        'Goal-level iteration, preserve separate execution and review boundaries in an admitted plan. '
        'Use the available Mission dispatch path for those Tasks. Do not collapse them into one '
        'broad direct Task because they share a workspace or subject. '
        'For direct execution, use agent_mission_bind_origin_execution before doing the work '
        'so the host can verify the saved delivery. For delegated execution, release the admitted work '
        'and let the host resume the organizer at the next task boundary. '
        'Use verified saved results to conclude. Continue independent work when possible, '
        'and wait for the user when a decision is required. Reserve partial closure for an authorized conclusion with gaps.'
    )


def checked_binding(value):
    if (not isinstance(value, dict) or set(value) != {'schema', 'mission_id', 'origin'} or value.get('schema') != SCHEMA
            or not isinstance(value['mission_id'], str) or re.fullmatch(IDENTITY['pattern'], value['mission_id']) is None):
        raise ValueError('invalid native Mission binding')
    origin = value['origin']
    if (not isinstance(origin, dict) or 'thread_id' not in origin or set(origin) - {'thread_id', 'work_id'}
            or any(not isinstance(item, str) or re.fullmatch(IDENTITY['pattern'], item) is None for item in origin.values())):
        raise ValueError('invalid native Mission origin')
    return deepcopy(value)


def checked_review(value):
    fields={'schema','workspace','mission_id','review_id','origin','objective','deadline_at','boundary','revision'}
    if (not isinstance(value,dict) or set(value)!=fields or value['schema']!='capstone-mission-review-intent/1'
            or not isinstance(value['workspace'],str) or not 1<=len(value['workspace'])<=128
            or not isinstance(value['objective'],str) or not 1<=len(value['objective'])<=16384
            or type(value['revision']) is not int or value['revision']<1):
        raise ValueError('invalid admitted Mission review')
    try:
        if not isinstance(value['deadline_at'],str) or len(value['deadline_at'])>64 or datetime.fromisoformat(value['deadline_at'].replace('Z','+00:00')).utcoffset()!=timedelta(0):
            raise ValueError('invalid Mission review UTC deadline')
    except (TypeError,ValueError):
        raise ValueError('invalid Mission review UTC deadline') from None
    checked_binding(dict(schema=SCHEMA,mission_id=value['mission_id'],origin=value['origin']))
    if not isinstance(value['review_id'],str) or re.fullmatch(IDENTITY['pattern'],value['review_id']) is None:
        raise ValueError('invalid Mission review identity')
    source=value['boundary']
    if (not isinstance(source,dict) or set(source)-{'review_products'}!={'digest','plan_revision','tasks'}
            or not isinstance(source['digest'],str) or re.fullmatch(r'[0-9a-f]{64}',source['digest']) is None
            or type(source['plan_revision']) is not int or source['plan_revision']<1
            or not isinstance(source['tasks'],list) or len(source['tasks'])>64):
        raise ValueError('invalid Mission review boundary')
    if any(not isinstance(task,dict) for task in source['tasks']):
        raise ValueError('invalid Mission review Task projection')
    if 'review_products' in source and (not isinstance(source['review_products'], list) or
            any(not isinstance(p, dict) or p.get('source_status') != 'completed' for p in source['review_products'])):
        raise ValueError('invalid Mission review products')
    original={key:item for key,item in source.items() if key!='digest'}
    if sha256(json.dumps(original,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()!=source['digest']:
        raise ValueError('Mission review boundary digest changed')
    require_capacity('native_context_bytes',len(json.dumps(value).encode()),'mission_review_context')
    return deepcopy(value)


def checked_equipment(value):
    if (not isinstance(value, dict)
            or set(value) - {'domain_profiles', 'denied_domain_profiles'} != {'schema', 'allowed_tools', 'denied_tools'}
            or value.get('schema') != 'capstone-mission-tool-selection/1'):
        raise ValueError('invalid Mission tool selection')
    for field in ('allowed_tools', 'denied_tools', 'domain_profiles', 'denied_domain_profiles'):
        items = value.get(field, [])
        if field == 'allowed_tools' and items is None:
            continue
        if (not isinstance(items, list) or len(items) > 256
                or any(not isinstance(item, str) or not item or len(item) > 256 for item in items)
                or len(set(items)) != len(items)):
            raise ValueError('invalid Mission selected tools')
    return deepcopy(value)


def resource_protocol_tools(current,resource_manifests):
    """Preserve registered readers of already frozen sources, never native file tools."""
    if not resource_manifests:
        return set()
    return set(current).intersection({'agent_resource_open','agent_resource_read'})


def equipment_tools(current, selection, *, require_selected=True, protocol_tools=()):
    checked_equipment(selection)
    available = set(current)
    protocol = set(protocol_tools).intersection(available)
    selected = selection['allowed_tools']
    if selected is not None:
        if require_selected and not set(selected) <= available:
            raise ValueError('Mission equipment exceeds current admitted tools')
        available.intersection_update(selected)
    available.update(protocol)
    available.difference_update(selection['denied_tools'])
    if not available and not selection.get('domain_profiles'):
        raise ValueError('Mission equipment leaves no executable tool')
    return available


class MissionTaskChannel:
    """No execution authority: only immutable pending calls and bound receipts."""
    def __init__(self, catalog=CATALOG):
        self._catalog = catalog
        self._lock = RLock()
        self._calls = {}

    def request(self, document):
        if (not isinstance(document, dict) or set(document) != {'call_id', 'name', 'arguments'}
                or not isinstance(document['call_id'], str)
                or not 1 <= len(document['call_id']) <= 256 or any(ord(char) < 32 for char in document['call_id'])
                or not isinstance(document.get('name'), str) or document['name'] not in self._catalog):
            raise ValueError('invalid Mission tool request')
        Draft202012Validator(self._catalog[document['name']]['inputSchema']).validate(document['arguments'])
        require_capacity('control_document_bytes', len(json.dumps(document).encode()), 'mission_tool_request')
        with self._lock:
            old = self._calls.get(document['call_id'])
            if old is not None:
                if old['request'] != document:
                    raise ValueError('Mission tool call identity conflict')
                return deepcopy(old.get('receipt'))
            require_capacity('rpc_batch_requests', len(self._calls) + 1, 'mission_tool_calls')
            self._calls[document['call_id']] = {'request': deepcopy(document)}
            return None

    def pending(self):
        with self._lock:
            return [deepcopy(value['request']) for value in self._calls.values() if 'receipt' not in value]

    def acknowledge(self, receipts):
        if not isinstance(receipts, list) or len(receipts) > limits.rpc_batch_requests:
            raise ValueError('invalid Mission tool receipts')
        with self._lock:
            for receipt in receipts:
                if (not isinstance(receipt, dict) or set(receipt) != {'call_id', 'result', 'is_error'}
                        or type(receipt['is_error']) is not bool or not isinstance(receipt['result'], dict)):
                    raise ValueError('invalid Mission tool receipt')
                require_capacity('control_document_bytes', len(json.dumps(receipt).encode()), 'mission_tool_receipt')
                old = self._calls[receipt['call_id']]
                if 'receipt' in old and old['receipt'] != receipt:
                    raise ValueError('Mission tool receipt identity conflict')
            for receipt in receipts:
                self._calls[receipt['call_id']]['receipt'] = deepcopy(receipt)
