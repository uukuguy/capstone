from __future__ import annotations

from dataclasses import replace

import pytest

from capstone_agent.thread_service import InMemoryThreadService, ThreadModelDescriptor
from test_thread_attempts import _model_service, _command
from test_thread_postgres import postgres_thread_service, _snapshot


def command(service, kind, payload, key="model"):
    snapshot = service.snapshot("thr_attempts")
    return {**_command("cmd_" + key), "kind": kind, "payload": payload,
            "expected_event_seq": snapshot.last_event_seq}


def test_workspace_is_separate_from_legacy_snapshot_and_starts_with_current_model():
    service = _model_service()
    assert hasattr(service, "read_models"), "persistent opened-model projection is missing"
    models = service.read_models("thr_attempts")
    assert models["schema"] == "capstone-thread-model-workspace/1"
    assert len(models["models"]) == 1
    assert models["current_entry_id"] == models["models"][0]["entry_id"]
    assert models["models"][0]["model_id"] == "ieee39"
    assert "model_workspace" not in service.snapshot("thr_attempts").to_document()


def test_model_free_conversation_can_open_registered_model_without_replacing_work():
    from test_enterprise_normal_chat import native_executor
    from test_thread_work_execution import command as work_command
    base = _model_service()
    snapshot = replace(base.snapshot('thr_attempts'), active_model_context=None,
                       active_grid_page_id=None, minimum_protocol_version=2, session_type='general-chat')
    service = InMemoryThreadService(snapshot, model_catalog=base._model_catalog,
                                   capability_catalog=base._capability_catalog)
    from capstone_model_capability_spi import ModelCapabilitySelection
    class Defaults:
        def resolve(self, model, selection=None):
            return ModelCapabilitySelection((('pandapower-static-analysis', '1.0.1'),))
    service.set_capability_catalog(Defaults())
    service.set_native_executor(native_executor())
    before = service.read_models('thr_attempts')
    assert before['models'] == [] and before['current_entry_id'] is None
    sent = service.submit_command(work_command(service, 'thr_attempts', 'send_message', 'native_first',
                                               payload={'text': 'Explain the analysis goal'}))
    assert sent.status == 'accepted'
    claim = service.claim_attempt('native', 30)
    assert claim is not None
    service.finish_attempt(claim, phase='completed', payload={'answer': 'Ready to continue'})
    work = service.snapshot('thr_attempts').works[0]
    opened = service.submit_command(workspace_command(service, 'thr_attempts', 'open_model',
        {'model_id': 'ieee39'}, 'first_model'))
    assert opened.status == 'accepted', opened.rejection
    active = service.snapshot('thr_attempts').active_model_context
    assert active is not None and active.model_id == 'ieee39'
    followup = service.submit_command(work_command(service, 'thr_attempts', 'send_message', 'grid_next',
        work_id=work['work_id'], revision=work['revision'], payload={'text': 'Run the registered calculation'}))
    assert followup.status == 'accepted', followup.rejection
    next_claim = service.claim_attempt('grid', 30)
    assert next_claim is not None and next_claim.model_context == active
    assert next_claim.task_context.binding == claim.task_context.binding
    assert next_claim.task_context.model_contexts == (active,)
    assert next_claim.conversation_context.messages
    activations = [event for event in service.read_events('thr_attempts', 0).events
                   if event.event_type == 'model_context_activated']
    assert activations[-1].payload['previous_context'] is None


def workspace_command(service, thread_id, kind, payload, key):
    snapshot = service.snapshot(thread_id)
    return {'schema': 'capstone-command/2', 'thread_id': thread_id, 'run_id': snapshot.run.run_id,
            'command_id': 'cmd_' + key, 'idempotency_key': 'idem_' + key,
            'kind': kind, 'payload': payload,
            'target': {'kind': 'model_workspace', 'id': thread_id,
                       'expected_revision': snapshot.last_event_seq}}


@pytest.mark.parametrize('session_type',['enterprise-research','general-chat'])
def test_native_conversation_closes_last_model_and_next_instruction_is_model_free(session_type):
    from test_enterprise_normal_chat import native_executor
    from test_thread_work_execution import command as work_command
    base=_model_service()
    service=InMemoryThreadService(replace(base.snapshot('thr_attempts'),minimum_protocol_version=2,
        session_type=session_type),model_catalog=base._model_catalog,capability_catalog=base._capability_catalog)
    service.set_native_executor(native_executor())
    before=service.snapshot('thr_attempts')
    opened=service.read_models('thr_attempts')
    request=workspace_command(service,'thr_attempts','close_model',{'entry_id':opened['current_entry_id']},'last_native')
    receipt=service.submit_command(request)
    assert receipt.status=='accepted',receipt.rejection
    assert service.submit_command(request)==receipt
    after=service.snapshot('thr_attempts')
    assert after.active_model_context is None and after.active_grid_page_id is None
    assert service.read_models('thr_attempts')['models']==[]
    assert service.read_models('thr_attempts')['current_entry_id'] is None
    event=service.read_events('thr_attempts',0).events[-1]
    assert event.event_type=='model_workspace_changed' and event.model_context_id is None
    assert event.payload['model_context_cleared'] is True
    assert event.payload['previous_context']==before.active_model_context.to_document()
    sent=service.submit_command(work_command(service,'thr_attempts','send_message','source_after_close',
        payload={'text':'Read the selected North source topology'}))
    assert sent.status=='accepted',sent.rejection
    claimed=service.claim_attempt('native',30)
    assert claimed is not None and claimed.model_context is None
    assert claimed.task_context.model_contexts==()


@pytest.mark.parametrize('session_type',[None,'grid-analysis'])
def test_professional_conversation_cannot_close_last_registered_model(session_type):
    base=_model_service()
    service=InMemoryThreadService(replace(base.snapshot('thr_attempts'),minimum_protocol_version=2,
        session_type=session_type),model_catalog=base._model_catalog)
    before=service.snapshot('thr_attempts')
    opened=service.read_models('thr_attempts')
    result=service.submit_command(workspace_command(service,'thr_attempts','close_model',
        {'entry_id':opened['current_entry_id']},'protected_last'))
    assert result.rejection=='last_model_required'
    assert service.snapshot('thr_attempts')==before


def test_native_last_close_still_rejects_live_attempt_and_pending_context():
    from capstone_agent.thread_model_workspace import prepare_workspace_change,synchronize_workspace
    base=_model_service()
    base.submit_command(_command())
    busy=replace(base.snapshot('thr_attempts'),minimum_protocol_version=2,session_type='enterprise-research')
    workspace=synchronize_workspace(None,busy,base._model_catalog)
    close={'kind':'close_model','payload':{'entry_id':workspace['current_entry_id']}}
    assert prepare_workspace_change(busy,workspace,close,base._model_catalog,lambda _:True)[1]=='attempt_in_progress'
    pending=_model_service()
    pending.submit_command(command(pending,'switch_model',{'model_id':'pypsa39'}))
    snapshot=replace(pending.snapshot('thr_attempts'),minimum_protocol_version=2,session_type='enterprise-research')
    assert prepare_workspace_change(snapshot,workspace,close,pending._model_catalog,lambda _:True)[1]=='context_change_pending'


def test_postgres_native_last_close_is_atomic_idempotent_and_survives_restart(postgres_thread_service):
    from capstone_agent.thread_service import PostgresThreadService
    service,thread_id=postgres_thread_service
    service.set_model_catalog(_model_service()._model_catalog)
    initial=replace(_snapshot(thread_id),active_model_context=None,active_grid_page_id=None,
                    minimum_protocol_version=2,session_type='enterprise-research')
    service.create_thread(initial)
    opened=service.submit_command(workspace_command(service,thread_id,'open_model',{'model_id':'ieee39'},'pg_open_native'))
    assert opened.status=='accepted',opened.rejection
    before=service.snapshot(thread_id)
    workspace=service.read_models(thread_id)
    request=workspace_command(service,thread_id,'close_model',{'entry_id':workspace['current_entry_id']},'pg_native_last')
    receipt=service.submit_command(request)
    assert receipt.status=='accepted',receipt.rejection
    restored=PostgresThreadService(service.dsn)
    restored.set_model_catalog(service._model_catalog)
    assert restored.submit_command(request)==receipt
    snapshot=restored.snapshot(thread_id)
    assert snapshot.active_model_context is None and snapshot.active_grid_page_id is None
    assert restored.read_models(thread_id)['models']==[]
    event=restored.read_events(thread_id,0).events[-1]
    assert event.event_type=='model_workspace_changed' and event.model_context_id is None
    assert event.payload['previous_context']==before.active_model_context.to_document()
    assert event.payload['model_context_cleared'] is True


def test_v2_workspace_controls_check_target_and_cursor_and_keep_exact_retry():
    service = _model_service()
    request = workspace_command(service, 'thr_attempts', 'open_model', {'model_id': 'pypsa39'}, 'v2_open')
    wrong_target = {**request, 'target': {**request['target'], 'id': 'thr_other'}}
    from capstone_agent.thread_protocol import ThreadProtocolError
    with pytest.raises(ThreadProtocolError):
        service.submit_command(wrong_target)
    stale = {**request, 'target': {**request['target'], 'expected_revision': 999}}
    assert service.submit_command(stale).rejection == 'stale_event_seq'
    request = workspace_command(service, 'thr_attempts', 'open_model', {'model_id': 'pypsa39'}, 'v2_valid')
    accepted = service.submit_command(request)
    assert accepted.status == 'accepted', accepted.rejection
    assert service.submit_command(request) == accepted
    assert service.snapshot('thr_attempts').active_model_context.model_id == 'pypsa39'


def test_postgres_model_free_workspace_and_first_model_survive_restart(postgres_thread_service):
    from capstone_agent.thread_service import PostgresThreadService
    service, thread_id = postgres_thread_service
    service.create_thread(replace(_snapshot(thread_id), active_model_context=None,
        active_grid_page_id=None, minimum_protocol_version=2, session_type='enterprise-research'))
    service.set_model_catalog(_model_service()._model_catalog)
    empty = service.read_models(thread_id)
    assert empty['models'] == [] and empty['current_entry_id'] is None
    original = workspace_command(service, thread_id, 'open_model', {'model_id': 'ieee39'}, 'pg_first_model')
    accepted = service.submit_command(original)
    assert accepted.status == 'accepted', accepted.rejection
    restored = PostgresThreadService(service.dsn)
    restored.set_model_catalog(service._model_catalog)
    assert restored.submit_command(original) == accepted
    assert restored.read_models(thread_id)['models'][0]['model_id'] == 'ieee39'
    assert restored.snapshot(thread_id).active_model_context == service.snapshot(thread_id).active_model_context


def test_open_and_activate_finish_without_an_attempt_and_keep_exact_revision():
    service = _model_service()
    original = service.snapshot("thr_attempts").active_model_context
    receipt = service.submit_command(command(service, "open_model", {"model_id": "pypsa39"}))
    assert receipt.status == "accepted", receipt.rejection
    snapshot = service.snapshot("thr_attempts")
    assert snapshot.active_model_context.model_id == "pypsa39"
    assert snapshot.pending_model_switch is None and snapshot.current_attempt is None
    assert service.claim_attempt("worker", lease_seconds=30) is None
    models = service.read_models("thr_attempts")
    ieee39 = models["models"][0]
    old_context = snapshot.active_model_context.id
    service.submit_command(command(service, "activate_model", {"entry_id": ieee39["entry_id"]}, "activate"))
    current = service.snapshot("thr_attempts").active_model_context
    assert current.model_id == "ieee39" and current.model_revision == ieee39["model_revision"]
    assert current.id != old_context
    assert current == original
    assert [item["model_id"] for item in service.read_models("thr_attempts")["models"]] == ["ieee39", "pypsa39"]


def test_first_open_uses_application_defaults_but_switch_back_preserves_existing_selection():
    from capstone_model_capability_spi import ModelCapabilitySelection
    service = _model_service()
    original = service.snapshot('thr_attempts').active_model_context
    class Defaults:
        def resolve(self, model, selection=None):
            return ModelCapabilitySelection(((model.implementation_family + '-analysis', '1.0.0'),))
    service.set_capability_catalog(Defaults())
    receipt = service.submit_command(command(service, 'open_model', {'model_id': 'pypsa39'}))
    assert receipt.status == 'accepted'
    opened = service.snapshot('thr_attempts').active_model_context
    assert opened.enabled_profiles == (('pypsa-analysis', '1.0.0'),)
    ieee = next(item for item in service.read_models('thr_attempts')['models'] if item['model_id'] == 'ieee39')
    assert service.submit_command(command(service, 'activate_model', {'entry_id': ieee['entry_id']}, 'back')).status == 'accepted'
    assert service.snapshot('thr_attempts').active_model_context == original


def test_postgres_first_open_persists_default_binding_before_worker_preparation(postgres_thread_service):
    from capstone_model_capability_spi import ModelCapabilitySelection
    service, thread_id = postgres_thread_service
    service.set_model_catalog(_model_service()._model_catalog)
    class Defaults:
        def resolve(self, model, selection=None):
            return ModelCapabilitySelection(((model.implementation_family + '-analysis', '1.0.0'),))
    service.set_capability_catalog(Defaults())
    original = service.create_thread(_snapshot(thread_id)).active_model_context
    receipt = service.submit_command(postgres_command(service, thread_id, 'open_model', {'model_id': 'pypsa39'}, 'open_defaults'))
    assert receipt.status == 'accepted'
    assert service.snapshot(thread_id).active_model_context.enabled_profiles == (('pypsa-analysis', '1.0.0'),)
    ieee = next(item for item in service.read_models(thread_id)['models'] if item['model_id'] == 'ieee39')
    receipt = service.submit_command(postgres_command(service, thread_id, 'activate_model', {'entry_id': ieee['entry_id']}, 'back_defaults'))
    assert receipt.status == 'accepted'
    assert service.snapshot(thread_id).active_model_context == original


def test_work_context_is_private_and_model_identity_is_unique():
    from capstone_agent.thread_model_workspace import model_entry, synchronize_workspace, validate_workspace
    from capstone_agent.thread_protocol import ThreadProtocolError
    service = _model_service()
    snapshot = service.snapshot("thr_attempts")
    state = synchronize_workspace(None, snapshot)
    assert state["models"][0]["work_context"] == snapshot.active_model_context.to_document()
    assert "work_context" not in service.read_models("thr_attempts")["models"][0]
    duplicate = {**model_entry(snapshot.active_model_context, 0), "entry_id": "mdl_duplicate"}
    with pytest.raises(ThreadProtocolError):
        validate_workspace({**state, "models": [*state["models"], duplicate]})
    wrong = {**state["models"][0], "work_context": replace(snapshot.active_model_context, model_id="wrong").to_document()}
    with pytest.raises(ThreadProtocolError):
        validate_workspace({**state, "models": [wrong]})
    reused_context = model_entry(replace(snapshot.active_model_context, model_id="case57"), 0)
    with pytest.raises(ThreadProtocolError):
        validate_workspace({**state, "models": [*state["models"], reused_context]})


def test_returning_to_a_model_preserves_prior_result_candidates_for_a_new_attempt():
    from test_thread_result_projection import _service, _claim_and_projection, _complete, RESULT_ONE, EVIDENCE_ONE, RESULT_TWO, EVIDENCE_TWO, REVISION
    service = _service()
    class Catalog:
        def resolve(self, model_id):
            return ThreadModelDescriptor(model_id, REVISION, "pandapower")
    service.set_model_catalog(Catalog())
    claim, projection = _claim_and_projection(service, 1, RESULT_ONE, EVIDENCE_ONE)
    _complete(service, claim, projection, RESULT_ONE, EVIDENCE_ONE)
    original = service.snapshot("thr_projection").active_model_context
    entry = service.read_models("thr_projection")["current_entry_id"]
    assert service.submit_command(postgres_command(service, "thr_projection", "open_model", {"model_id": "case57"}, "away")).status == "accepted"
    assert service.submit_command(postgres_command(service, "thr_projection", "activate_model", {"entry_id": entry}, "return")).status == "accepted"
    assert service.snapshot("thr_projection").active_model_context == original
    followup, _ = _claim_and_projection(service, 2, RESULT_TWO, EVIDENCE_TWO)
    assert followup.attempt.attempt_id != claim.attempt.attempt_id
    assert followup.prior_results[0].result_ref == RESULT_ONE
    assert followup.prior_results[0].evidence_refs == (EVIDENCE_ONE,)
    assert followup.previous_instruction is not None
    assert followup.previous_instruction.attempt_id == claim.attempt.attempt_id
    assert followup.previous_instruction.instruction == 'inspect 1'
    assert followup.previous_instruction.answer == 'ready'


def test_current_close_selects_recent_other_and_last_model_is_protected():
    service = _model_service()
    receipt = service.submit_command(command(service, "open_model", {"model_id": "pypsa39"}))
    assert receipt.status == "accepted", receipt.rejection
    workspace = service.read_models("thr_attempts")
    close = command(service, "close_model", {"entry_id": workspace["current_entry_id"]}, "close")
    receipt = service.submit_command(close)
    assert receipt.status == "accepted"
    assert service.submit_command(close) == receipt
    assert service.snapshot("thr_attempts").active_model_context.model_id == "ieee39"
    workspace = service.read_models("thr_attempts")
    assert len(workspace["models"]) == 1
    rejected = service.submit_command(command(service, "close_model", {"entry_id": workspace["current_entry_id"]}, "last"))
    assert rejected.rejection == "last_model_required"
    assert service.read_models("thr_attempts") == workspace


def test_select_current_is_noop_and_unknown_entry_is_rejected():
    service = _model_service()
    assert hasattr(service, "read_models"), "persistent opened-model projection is missing"
    before = service.snapshot("thr_attempts")
    workspace = service.read_models("thr_attempts")
    receipt = service.submit_command(command(service, "activate_model", {"entry_id": workspace["current_entry_id"]}))
    assert receipt.status == "accepted"
    assert service.snapshot("thr_attempts") == before
    rejected = service.submit_command(command(service, "activate_model", {"entry_id": "mdl_missing"}, "missing"))
    assert rejected.rejection == "model_not_open"


def test_live_attempt_and_pending_legacy_switch_block_workspace_changes():
    service = _model_service()
    service.submit_command(_command())
    receipt = service.submit_command(command(service, "open_model", {"model_id": "pypsa39"}, "busy"))
    assert receipt.rejection == "attempt_in_progress"
    service = _model_service()
    service.submit_command(command(service, "switch_model", {"model_id": "pypsa39"}))
    receipt = service.submit_command(command(service, "open_model", {"model_id": "pypsa39"}, "pending"))
    assert receipt.rejection == "context_change_pending"


def test_legacy_activation_updates_workspace_without_changing_delayed_contract():
    service = _model_service()
    service.submit_command(command(service, "switch_model", {"model_id": "pypsa39"}))
    assert service.snapshot("thr_attempts").active_model_context.model_id == "ieee39"
    service.submit_command(command(service, "send_ordinary", {"text": "inspect"}, "turn"))
    assert hasattr(service, "read_models"), "persistent opened-model projection is missing"
    workspace = service.read_models("thr_attempts")
    assert len(workspace["models"]) == 2
    assert next(item for item in workspace["models"] if item["entry_id"] == workspace["current_entry_id"])["model_id"] == "pypsa39"


class DiagramCatalog:
    def resolve(self, model_id):
        if model_id not in {"ieee39", "case57"}:
            raise LookupError(model_id)
        return ThreadModelDescriptor(model_id, "7", "pandapower", display_name=model_id)

    def diagram(self, model_id, revision):
        return {"schema": "capstone-network-diagram/1.0",
                "model": {"id": model_id, "revision": revision, "source": "gridctl"},
                "coordinate_system": "schematic", "buses": [{"id": "bus:1", "label": "Bus 1", "x": 0, "y": 0, "vn_kv": 110}],
                "branches": []}


def test_failed_diagram_preparation_leaves_workspace_context_and_cursor_unchanged():
    class Broken(DiagramCatalog):
        def diagram(self, model_id, revision):
            return super().diagram("ieee39", revision)
    service = _model_service()
    service.set_model_catalog(Broken())
    before = service.snapshot("thr_attempts")
    receipt = service.submit_command(command(service, "open_model", {"model_id": "case57"}))
    assert receipt.rejection == "model_preparation_failed"
    assert service.snapshot("thr_attempts") == before


def test_historical_reopen_rejects_catalog_drift_without_substituting_a_new_revision():
    service = _model_service()
    service.set_model_catalog(DiagramCatalog())
    before = service.snapshot("thr_attempts")
    receipt = service.submit_command(command(service, "open_model", {"model_id": "case57", "model_revision": "old"}))
    assert receipt.rejection == "model_revision_unavailable"
    assert service.snapshot("thr_attempts") == before


def test_inactive_close_retains_current_context_and_records_one_durable_outcome():
    service = _model_service()
    service.submit_command(command(service, "open_model", {"model_id": "pypsa39"}))
    workspace = service.read_models("thr_attempts")
    before = service.snapshot("thr_attempts")
    receipt = service.submit_command(command(service, "close_model", {"entry_id": workspace["models"][0]["entry_id"]}, "inactive"))
    assert receipt.status == "accepted"
    after = service.snapshot("thr_attempts")
    assert after.active_model_context == before.active_model_context
    assert after.last_event_seq == before.last_event_seq + 1
    event = service.read_events("thr_attempts", before.last_event_seq).events[0]
    assert event.event_type == "model_workspace_changed"
    assert event.payload["closed_model_name"] == "ieee39"


def test_model_controls_reject_stale_cursor_without_changing_membership():
    service = _model_service()
    request = command(service, "open_model", {"model_id": "pypsa39"})
    request["expected_event_seq"] = 1
    before = service.read_models("thr_attempts")
    assert service.submit_command(request).rejection == "stale_event_seq"
    assert service.read_models("thr_attempts") == before


@pytest.mark.parametrize("kind", ["open_model", "switch_model"])
def test_opened_model_limit_rejects_immediate_and_legacy_controls_before_activation(kind):
    from capstone_agent.thread_model_workspace import model_entry
    service = _model_service()
    context = service.snapshot("thr_attempts").active_model_context
    workspace = service._model_workspace
    from capstone_agent.application_capacity import limits
    workspace["models"].extend(model_entry(replace(context, id=f"ctx_test{i}", model_id=f"test{i}"), 0) for i in range(limits.open_models - 1))
    before = service.snapshot("thr_attempts")
    receipt = service.submit_command(command(service, kind, {"model_id": "pypsa39"}))
    assert receipt.rejection == "opened_model_limit"
    assert service.snapshot("thr_attempts") == before


def test_close_retains_exact_historical_topology_after_event_window_truncation():
    service = _model_service()
    service.set_model_catalog(DiagramCatalog())
    receipt = service.submit_command(command(service, "open_model", {"model_id": "case57"}))
    assert receipt.status == "accepted", receipt.rejection
    context = service.snapshot("thr_attempts").active_model_context
    workspace = service.read_models("thr_attempts")
    service.submit_command(command(service, "close_model", {"entry_id": workspace["current_entry_id"]}, "close"))
    current = service.snapshot("thr_attempts")
    # Trimming a live event window must not erase historical source events.
    service._snapshot = replace(current, base_event_seq=current.last_event_seq)
    history = service.read_network_events("thr_attempts", context_id=context.id)
    assert history["model_context"]["id"] == context.id
    assert history["events"][0]["payload"]["diagram"]["model"] == {"id": "case57", "revision": "7", "source": "gridctl"}
    assert service.snapshot("thr_attempts").active_model_context.id == current.active_model_context.id


def postgres_command(service, thread_id, kind, payload, key):
    snapshot = service.snapshot(thread_id)
    return {"schema": "capstone-command/1", "command_id": "cmd_" + key, "idempotency_key": "idem_" + key,
            "thread_id": thread_id, "run_id": snapshot.run.run_id, "kind": kind,
            "expected_event_seq": snapshot.last_event_seq, "payload": payload}


@pytest.mark.parametrize("read_before_control", [False, True])
def test_postgres_legacy_models_are_restored_once_without_reviving_closed_models(postgres_thread_service, read_before_control):
    from psycopg.types.json import Jsonb
    from capstone_agent.thread_model_workspace import synchronize_workspace
    service, thread_id = postgres_thread_service
    service.set_model_catalog(DiagramCatalog())
    initial = _snapshot(thread_id)
    service.create_thread(initial)
    middle = replace(initial.active_model_context, id="ctx_middle", model_id="GBnetwork", model_revision="old-gb")
    current = replace(initial.active_model_context, id="ctx_current", model_id="case57")
    with service._connect() as connection:
        for seq, previous, active in [(2, initial.active_model_context, middle), (3, middle, current)]:
            event = service._make_control_event({"thread_id": thread_id, "run_id": initial.run.run_id}, active,
                event_seq=seq, event_type="model_context_activated",
                payload={"previous_context": previous.to_document(), "model_context": active.to_document()})
            service._insert_event(connection, event)
        snapshot = replace(initial, active_model_context=current, last_event_seq=3, base_event_seq=3)
        # Reproduce the previous migration, which already persisted only the current model.
        connection.execute("""UPDATE capstone_threads SET model_context_id = %s, model_id = %s,
            last_event_seq = 3, base_event_seq = 3, model_workspace = %s WHERE thread_id = %s""",
            (current.id, current.model_id, Jsonb(synchronize_workspace(None, snapshot, DiagramCatalog())), thread_id))
    if read_before_control:
        before_read = service.snapshot(thread_id)
        workspace = service.read_models(thread_id)
        assert {item["model_id"] for item in workspace["models"]} == {"ieee39", "GBnetwork", "case57"}
        assert next(item for item in workspace["models"] if item["model_id"] == "GBnetwork")["model_revision"] == "old-gb"
        assert service.snapshot(thread_id) == before_read
    # The first command also migrates, without requiring a preceding GET /models.
    entry = synchronize_workspace(None, initial)["current_entry_id"]
    receipt = service.submit_command(postgres_command(service, thread_id, "activate_model", {"entry_id": entry}, "activate_legacy"))
    assert receipt.status == "accepted", receipt.rejection
    workspace = service.read_models(thread_id)
    assert len(workspace["models"]) == 3
    assert service.snapshot(thread_id).active_model_context.model_id == "ieee39"
    gb = next(item for item in workspace["models"] if item["model_id"] == "GBnetwork")
    assert service.submit_command(postgres_command(service, thread_id, "close_model", {"entry_id": gb["entry_id"]}, "close_legacy")).status == "accepted"
    service.compact_before(thread_id, service.snapshot(thread_id).last_event_seq)
    from capstone_agent.thread_service import PostgresThreadService
    reloaded = PostgresThreadService(service.dsn, model_catalog=DiagramCatalog())
    assert {item["model_id"] for item in reloaded.read_models(thread_id)["models"]} == {"ieee39", "case57"}
    # A workspace managed by the preceding release has no migration marker yet.
    with service._connect() as connection:
        connection.execute("UPDATE capstone_threads SET model_workspace_migrated = false WHERE thread_id = %s", (thread_id,))
    assert {item["model_id"] for item in reloaded.read_models(thread_id)["models"]} == {"ieee39", "case57"}
    assert reloaded.read_network_events(thread_id, context_id=middle.id)["model_context"]["model_revision"] == "old-gb"


def test_legacy_workspace_import_keeps_distinct_versions_and_bounds_recent_models():
    from capstone_agent.thread_model_workspace import MAX_OPEN_MODELS, migrate_workspace
    snapshot = _snapshot("thr_migration")
    context = snapshot.active_model_context
    documents = [(seq, replace(context, id=f"ctx_grid{seq}", model_id=f"grid{seq}").to_document()) for seq in range(MAX_OPEN_MODELS + 6)]
    documents += [(80, replace(context, id="ctx_older", model_revision="older").to_document())]
    workspace = migrate_workspace(None, snapshot, documents, set())
    assert len(workspace["models"]) == MAX_OPEN_MODELS
    assert {(item["model_id"], item["model_revision"]) for item in workspace["models"] if item["model_id"] == "ieee39"} == {("ieee39", "7"), ("ieee39", "older")}
    assert "grid69" in {item["model_id"] for item in workspace["models"]}
    assert "grid0" not in {item["model_id"] for item in workspace["models"]}
    assert next(item for item in workspace["models"] if item["entry_id"] == workspace["current_entry_id"])["model_revision"] == "7"


def test_settled_workspace_read_can_run_while_writer_holds_row(postgres_thread_service, monkeypatch):
    from contextlib import contextmanager
    service, thread_id = postgres_thread_service
    service.create_thread(_snapshot(thread_id))
    expected = service.read_models(thread_id)
    connect = service._connect

    @contextmanager
    def bounded_read():
        with connect() as connection:
            connection.execute("SET LOCAL lock_timeout = '250ms'")
            yield connection

    with connect() as writer:
        writer.execute("SELECT thread_id FROM capstone_threads WHERE thread_id=%s FOR UPDATE", (thread_id,))
        monkeypatch.setattr(service, '_connect', bounded_read)
        assert service.read_models(thread_id) == expected


def test_postgres_workspace_persists_close_and_historical_topology(postgres_thread_service):
    from capstone_agent.thread_service import PostgresThreadService
    service, thread_id = postgres_thread_service
    service.set_model_catalog(DiagramCatalog())
    service.create_thread(_snapshot(thread_id))
    initial = service.read_models(thread_id)
    receipt = service.submit_command(postgres_command(service, thread_id, "open_model", {"model_id": "case57"}, "open"))
    assert receipt.status == "accepted"
    context = service.snapshot(thread_id).active_model_context
    reopened_service = PostgresThreadService(service.dsn, model_catalog=DiagramCatalog())
    workspace = reopened_service.read_models(thread_id)
    assert len(workspace["models"]) == 2
    close = postgres_command(reopened_service, thread_id, "close_model", {"entry_id": workspace["current_entry_id"]}, "close")
    receipt = reopened_service.submit_command(close)
    assert receipt.status == "accepted" and reopened_service.submit_command(close) == receipt
    assert reopened_service.read_models(thread_id)["current_entry_id"] == initial["current_entry_id"]
    reopened_service.compact_before(thread_id, reopened_service.snapshot(thread_id).last_event_seq)
    history = reopened_service.read_network_events(thread_id, context_id=context.id)
    assert history["model_context"]["id"] == context.id
    assert history["events"][0]["payload"]["diagram"]["model"]["id"] == "case57"


def test_postgres_model_work_survives_restart_and_keeps_the_same_context(postgres_thread_service):
    from capstone_agent.thread_service import PostgresThreadService
    service, thread_id = postgres_thread_service
    service.set_model_catalog(DiagramCatalog())
    service.create_thread(_snapshot(thread_id))
    original = service.snapshot(thread_id).active_model_context
    entry = service.read_models(thread_id)["current_entry_id"]
    assert service.submit_command(postgres_command(service, thread_id, "send_professional", {"text": "检查模型A"}, "instruction_a")).status == "accepted"
    claim_a = service.claim_attempt("test-a", 30)
    service.append_runtime_event(claim_a, event_type="assistant_text_delta", payload={"text": "A的文本回答"})
    service.finish_attempt(claim_a, phase="completed", payload={})
    assert service.submit_command(postgres_command(service, thread_id, "open_model", {"model_id": "case57"}, "away")).status == "accepted"
    assert service.submit_command(postgres_command(service, thread_id, "send_professional", {"text": "检查模型B"}, "instruction_b")).status == "accepted"
    claim_b = service.claim_attempt("test-b", 30)
    service.finish_attempt(claim_b, phase="completed", payload={"answer": "B的文本回答"})
    restarted = PostgresThreadService(service.dsn, model_catalog=DiagramCatalog())
    assert restarted.submit_command(postgres_command(restarted, thread_id, "activate_model", {"entry_id": entry}, "return")).status == "accepted"
    assert restarted.snapshot(thread_id).active_model_context == original
    assert len(restarted.read_models(thread_id)["models"]) == 2
    assert restarted.submit_command(postgres_command(restarted, thread_id, "send_professional", {"text": "继续检查"}, "followup_a")).status == "accepted"
    followup = restarted.claim_attempt("test-followup", 30)
    assert followup.previous_instruction.attempt_id == claim_a.attempt.attempt_id
    assert followup.previous_instruction.instruction == "检查模型A"
    assert followup.previous_instruction.answer == "A的文本回答"


def test_postgres_concurrent_identical_model_controls_have_one_commit(postgres_thread_service):
    from concurrent.futures import ThreadPoolExecutor
    service, thread_id = postgres_thread_service
    service.set_model_catalog(DiagramCatalog())
    service.create_thread(_snapshot(thread_id))
    initial_seq = service.snapshot(thread_id).last_event_seq
    request = postgres_command(service, thread_id, "open_model", {"model_id": "case57"}, "concurrent")
    with ThreadPoolExecutor(max_workers=2) as executor:
        receipts = list(executor.map(service.submit_command, [request, request]))
    assert receipts[0] == receipts[1]
    assert receipts[0].status == "accepted"
    assert len(service.read_models(thread_id)["models"]) == 2
    assert service.snapshot(thread_id).last_event_seq == initial_seq + 3


def test_postgres_creation_retains_baseline_topology_without_a_turn(postgres_thread_service):
    service, thread_id = postgres_thread_service
    service.set_model_catalog(DiagramCatalog())
    service.create_thread(_snapshot(thread_id))
    page = service.read_network_events(thread_id)
    assert len(page["events"]) == 1
    assert page["events"][0]["event_type"] == "network_diagram"
    assert page["events"][0].get("attempt_id") is None
    assert service.claim_attempt("worker", lease_seconds=30) is None


def test_postgres_closed_model_replays_exact_attempt_layer_after_compaction(postgres_thread_service):
    from capstone_agent.network_diagram import normalize_network_diagram
    service, thread_id = postgres_thread_service
    catalog = DiagramCatalog()
    service.set_model_catalog(catalog)
    service.create_thread(_snapshot(thread_id))
    service.submit_command(postgres_command(service, thread_id, "open_model", {"model_id": "case57"}, "case"))
    original_context = service.snapshot(thread_id).active_model_context
    attempts = []
    for index, focus in enumerate((["bus:1"], [])):
        receipt = service.submit_command(postgres_command(service, thread_id, "send_ordinary", {"text": "inspect"}, f"inspect{index}"))
        assert receipt.status == "accepted"
        claim = service.claim_attempt("history-worker", lease_seconds=30)
        assert claim is not None
        diagram = normalize_network_diagram(catalog.diagram("case57", "7"))
        service.append_runtime_event(claim, event_type="network_diagram", payload={"diagram": diagram})
        service.append_runtime_event(claim, event_type="network_layer", payload={"ordinal": 1,
            "layer": {"schema": "capstone-network-layer/1.0", "ordinal": 1, "diagram_ref": diagram["ref"],
                      "model_revision": "7", "focus_ids": focus, "next_focus_ids": [], "overlay": None}})
        service.finish_attempt(claim, phase="completed", payload={"answer": "fixture answer", "result_refs": []})
        attempts.append(claim.attempt.attempt_id)
    workspace = service.read_models(thread_id)
    service.submit_command(postgres_command(service, thread_id, "close_model", {"entry_id": workspace["current_entry_id"]}, "close"))
    service.compact_before(thread_id, service.snapshot(thread_id).last_event_seq)
    page = service.read_network_events(thread_id, context_id=original_context.id, attempt_id=attempts[0])
    layer = next(event for event in page["events"] if event["event_type"] == "network_layer")
    assert layer["attempt_id"] == attempts[0]
    assert layer["payload"]["layer"]["focus_ids"] == ["bus:1"]
    latest = service.read_network_events(thread_id, context_id=original_context.id)
    assert next(event for event in latest["events"] if event["event_type"] == "network_layer")["attempt_id"] == attempts[1]
    assert any(event["event_type"] == "command_accepted" for event in service.read_history(thread_id)["events"])


def _gateway_entry(*, source_case_overrides: dict | None = None, **entry_overrides) -> dict:
    source_case = {
        "schema": "capstone-gateway-case-entry/1",
        "gateway_connection_id": "conn-1",
        "gateway_instance_id": "inst-r38",
        "case_id": "2" * 64,
        "grid": "测试省网",
        "case_kind": "branch",
        "observation_time": "2026-12-20T23:59:00+08:00",
        "engines": ["pandapower", "pypsa"],
        "capability_tier": "local_experiment",
        "demo_only": False,
        "power_flow_ready": True,
        "real_power_flow_ready": False,
        "artifact_ref": None,
    }
    if source_case_overrides:
        source_case.update(source_case_overrides)
    entry = {
        "entry_id": "mdl_gatewaycase000000000001",
        "model_id": "gateway-case/222222222222",
        "model_revision": "2026-12-20T23:59:00+08:00",
        "implementation_family": "pandapower",
        "authority_model_ref": "gateway:case:222222222222",
        "display_name": "测试省网 · 线路甲 · 2026-12-20 23:59",
        "diagram_provider_id": "data-gateway",
        "last_active_seq": 3,
        "work_context": None,
        "source_case": source_case,
    }
    entry.update(entry_overrides)
    return entry


def test_workspace_accepts_gateway_source_case_entry_and_blocks_demo():
    from capstone_agent.thread_model_workspace import validate_workspace
    from capstone_agent.thread_protocol import ThreadProtocolError

    entry = {
        "entry_id": "mdl_gatewaycase000000000001",
        "model_id": "gateway-case/222222222222",
        "model_revision": "2026-12-20T23:59:00+08:00",
        "implementation_family": "pandapower",
        "authority_model_ref": "gateway:case:222222222222",
        "display_name": "测试省网 · 线路甲 · 2026-12-20 23:59",
        "diagram_provider_id": "data-gateway",
        "last_active_seq": 3,
        "work_context": None,
        "source_case": {
            "schema": "capstone-gateway-case-entry/1",
            "gateway_connection_id": "conn-1",
            "gateway_instance_id": "inst-r38",
            "case_id": "2" * 64,
            "grid": "测试省网",
            "case_kind": "branch",
            "observation_time": "2026-12-20T23:59:00+08:00",
            "engines": ["pandapower", "pypsa"],
            "capability_tier": "local_experiment",
            "demo_only": False,
            "power_flow_ready": True,
            "real_power_flow_ready": False,
            "artifact_ref": None,
        },
    }
    validated = validate_workspace({"models": [entry], "current_entry_id": entry["entry_id"]})
    assert validated["models"][0]["source_case"]["case_id"] == "2" * 64

    bad = dict(entry, source_case={**entry["source_case"], "demo_only": True})
    with pytest.raises(ThreadProtocolError):
        validate_workspace({"models": [bad], "current_entry_id": bad["entry_id"]})


@pytest.mark.parametrize(
    "overrides",
    [
        {"engines": ["pandapower", "pandapower"]},
        {"engines": ["matpower"]},
        {"engines": "pandapower"},
        {"artifact_ref": 123},
        {"artifact_ref": ""},
        {"artifact_ref": "   "},
        {"artifact_ref": "art\n1"},
        {"artifact_ref": "art\x001"},
        {"artifact_ref": "a" * 129},
        {"observation_time": "2026-12-20T23:59:00Z"},
        {"observation_time": "2026-12-20T23:59:00+00:00"},
        {"observation_time": "2026-12-20T23:59:00"},
        {"observation_time": "2026-12-20T23:59:30+08:00"},
        {"observation_time": "2026-12-20T23:59:00.000001+08:00"},
        {"observation_time": "not-a-timestamp"},
        {"real_power_flow_ready": True, "power_flow_ready": False},
        {"demo_only": True},
        {"demo_only": 0},
        {"power_flow_ready": 1},
        {"real_power_flow_ready": 0},
        {"case_id": "2" * 63},
        {"case_id": "A" * 64},
        {"case_kind": "unknown"},
        {"capability_tier": "invalid"},
        {"schema": "capstone-gateway-case-entry/2"},
        {"gateway_connection_id": "   "},
        {"grid": "bad\x07grid"},
    ],
)
def test_validate_source_case_rejects_invalid_variants(overrides):
    from capstone_agent.thread_model_workspace import validate_source_case
    from capstone_agent.thread_protocol import ThreadProtocolError

    candidate = {**_gateway_entry()["source_case"], **overrides}
    with pytest.raises(ThreadProtocolError):
        validate_source_case(candidate)


def test_validate_source_case_rejects_missing_or_extra_keys_and_accepts_artifact_ref():
    from capstone_agent.thread_model_workspace import validate_source_case, validate_workspace
    from capstone_agent.thread_protocol import ThreadProtocolError

    valid = _gateway_entry(source_case_overrides={"artifact_ref": "art_gateway_001"})
    validated = validate_workspace({"models": [valid], "current_entry_id": valid["entry_id"]})
    assert validated["models"][0]["source_case"]["artifact_ref"] == "art_gateway_001"

    base = valid["source_case"]
    missing = {k: v for k, v in base.items() if k != "artifact_ref"}
    with pytest.raises(ThreadProtocolError):
        validate_source_case(missing)
    with pytest.raises(ThreadProtocolError):
        validate_source_case({**base, "extra": 1})
    assert validate_source_case(base) == base


def test_synchronize_workspace_preserves_source_case_and_keeps_legacy_entries_untouched():
    from types import SimpleNamespace
    from capstone_agent.thread_model_workspace import model_entry, synchronize_workspace, validate_workspace

    service = _model_service()
    snapshot = service.snapshot("thr_attempts")
    legacy_ws = synchronize_workspace(None, snapshot)
    assert "source_case" not in legacy_ws["models"][0]

    gw_entry = _gateway_entry()
    gw_context = replace(
        snapshot.active_model_context,
        id="ctx_gateway_001",
        model_id=gw_entry["model_id"],
        model_revision=gw_entry["model_revision"],
        implementation_family=gw_entry["implementation_family"],
    )
    gw_entry_with_id = model_entry(
        gw_context,
        3,
        SimpleNamespace(
            authority_model_ref=gw_entry["authority_model_ref"],
            display_name=gw_entry["display_name"],
            diagram_provider_id=gw_entry["diagram_provider_id"],
            source_case=gw_entry["source_case"],
        ),
    )
    assert gw_entry_with_id["source_case"] == gw_entry["source_case"]

    ws = validate_workspace(
        {"models": [gw_entry_with_id], "current_entry_id": gw_entry_with_id["entry_id"]}
    )
    synced_same = synchronize_workspace(
        ws, replace(snapshot, active_model_context=gw_context, last_event_seq=5)
    )
    assert synced_same["models"][0]["source_case"] == gw_entry["source_case"]

    synced_other = synchronize_workspace(ws, snapshot)
    preserved = next(
        item for item in synced_other["models"] if item["entry_id"] == gw_entry_with_id["entry_id"]
    )
    assert preserved["source_case"] == gw_entry["source_case"]
    legacy_after = next(item for item in synced_other["models"] if item["model_id"] == "ieee39")
    assert "source_case" not in legacy_after

    synced_model_free = synchronize_workspace(
        ws,
        replace(
            snapshot,
            active_model_context=None,
            active_grid_page_id=None,
            minimum_protocol_version=2,
        ),
    )
    assert synced_model_free["models"][0]["source_case"] == gw_entry["source_case"]

    none_sc_entry = {**gw_entry_with_id, "source_case": None}
    validated_none = validate_workspace(
        {"models": [none_sc_entry], "current_entry_id": none_sc_entry["entry_id"]}
    )
    assert validated_none["models"][0]["source_case"] is None


def test_validate_source_case_accepts_station_equivalent_experiment():
    from capstone_agent.thread_model_workspace import validate_source_case

    entry = _gateway_entry(
        source_case_overrides={
            "grid": "SGAI-AH4",
            "case_kind": "station_equivalent",
            "capability_tier": "station_equivalent_experiment",
            "engines": ["pandapower"],
            "power_flow_ready": True,
            "real_power_flow_ready": False,
        }
    )
    validated = validate_source_case(entry["source_case"])
    assert validated["case_kind"] == "station_equivalent"
    assert validated["capability_tier"] == "station_equivalent_experiment"
    assert validated["engines"] == ["pandapower"]
