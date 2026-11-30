"""Bounded replay of durable intents through an idempotent public Agent port."""
import logging
from typing import Protocol


class AgentPort(Protocol):
    def delegate(self, workspace: str, delegation: dict) -> dict: ...
    def observe(self, workspace: str, delegation: dict) -> dict: ...
    def control(self, workspace: str, delegation: dict, kind: str, operation_id: str) -> dict: ...


def reconcile(service, agent: AgentPort, *, workspace=None, limit=32, goal_id=None):
    result = {'processed': 0, 'errors': 0}
    for item in service.pending(workspace, limit, goal_id):
        owner, goal_id = item['workspace'], item['goal_id']
        delegation_id = item['task']['delegation']['delegation_id']
        stage = 'expire'
        try:
            service.expire_pending(owner, goal_id, delegation_id)
            stage = 'read'
            delegation = service.delegation_request(owner, goal_id, delegation_id)
            if delegation['binding'] is None and delegation['requested_control'] is None:
                stage = 'delegate'
                binding = agent.delegate(owner, delegation)
                stage = 'bind'
                service.bind(owner, goal_id, delegation_id, binding)
                stage = 'read'
                delegation = service.delegation_request(owner, goal_id, delegation_id)
            if delegation['requested_control'] is not None:
                stage = 'control'
                kind = delegation['requested_control']
                observation = agent.control(owner, delegation, kind,
                    delegation_id + '_' + kind + '_' + str(delegation.get('control_revision', 0)))
            else:
                stage = 'observe'
                read_observation = getattr(agent, 'observe_for_reconciliation', agent.observe)
                observation = read_observation(owner, delegation)
            recovered = observation.get('recovered') is True
            if recovered:
                observation = {key: value for key, value in observation.items() if key != 'recovered'}
            stage = 'record'
            resume_limited = observation.pop('resume_limited', False)
            service.observe(owner, goal_id, delegation_id, observation, recovered=recovered,
                            resume_limited=resume_limited)
            result['processed'] += 1
        except Exception as error:
            # Retain the intent. No new identity or retry generation is created.
            # Do not log exception text that can contain transport credentials.
            result['errors'] += 1
            logging.getLogger(__name__).warning(
                'Control delegation reconciliation failed; intent retained: delegation_id=%s stage=%s exception_type=%s',
                delegation_id, stage, type(error).__name__)
    return result
