"""Contract tests for model proposals. The host supplies both grants and receipts."""

import pytest

from capability_agent.runtime.work_graph import (
    Grant, InvalidPlan, admit, arguments_for, carry_forward, classify, revise, view,
)


def check_args(args):
    return set(args) == {"key"} and isinstance(args["key"], str) and bool(args["key"])


GRANTS = {
    "lookup": Grant("schema-1", (), outputs={"key": "str"}, validate=check_args),
    "count": Grant("schema-2", ("day",), inputs={"key": "str"}, validate=check_args),
    "other": Grant("schema-3", ("day",), validate=check_args),
}
SCOPE = {"day": "D1", "site": "north"}


def read(key, tool="lookup", value="north", **options):
    return dict(id=key, version=0, tool=tool, arguments={"key": value}) | options


def thought(key, kind="question", **options):
    return dict(id=key, version=0, kind=kind, text=key, status="open") | options


def change(nodes, *rows):
    return revise(nodes, list(rows), grants=GRANTS, scope=SCOPE, revision=1)


def done(nodes, key, *, status="ok", fields=None):
    return admit(nodes, key, status=status, summary=f"observed {key}",
                 ref=f"r-{key}", fields=fields or {}, grants=GRANTS)


def test_model_can_add_new_question_replace_subgraph_and_preserve_shared_input():
    nodes = change({}, thought("target", "goal"), read("definition"),
                   read("slow", "other"), read("first", "count", depends=["definition"]))
    nodes = done(nodes, "definition")
    nodes = done(nodes, "slow")
    nodes = done(nodes, "first", status="gap")
    original = nodes
    nodes = change(nodes, thought("why", refs=["first"], depends=["target"]),
                   read("alternate", "other", depends=["why", "definition"]),
                   dict(id="first_path", kind="decision", text="Check another source", version=0,
                        status="selected", refs=["first"]))
    assert classify(nodes, "alternate") == "ready"
    nodes = done(nodes, "alternate")
    nodes = change(nodes, thought("why", version=1, text="Which definition applies?", refs=["first"]))
    assert nodes["alternate"]["status"] == "invalidated"
    assert nodes["slow"]["receipt"] == original["slow"]["receipt"]
    rebuilt = change(nodes,
        read("alternate", "count", depends=["definition"]) | {"version": 2})
    assert classify(rebuilt, "alternate") == "ready"
    assert "why" not in original


def test_bound_values_use_host_fields_and_exact_contract():
    nodes = change({}, read("selected", "count", bind={"key": ["key", "key"]}, arguments={}),
                   read("key"))
    assert classify(nodes, "selected") == "waiting"
    nodes = done(nodes, "key", fields={"key": "A1"})
    assert arguments_for(nodes, "selected", GRANTS) == {"key": "A1"}
    assert nodes["selected"]["arguments"] == {}
    with pytest.raises(InvalidPlan):
        arguments_for(nodes, "selected", GRANTS | {"count": Grant("other", (), check_args)})
    with pytest.raises(InvalidPlan):
        done(change({}, read("key")), "key", fields={"key": 7})
    with pytest.raises(InvalidPlan):
        change(nodes, read("wrong", "count", bind={"key": ["key", "unknown"]}, arguments={}))


@pytest.mark.parametrize("bad", [
    [read("a", "unpublished")], [read("a", impersonate=True)], [read("__proto__")],
    [read("a"), read("a")], [read("a", after=["b"]), read("b", depends=["a"])],
    [read("a", depends=["missing"])], [read("a", arguments={"key": 1})],
    [thought("a", "fact")], [thought("a", "decision", status="selected", author="user")],
    [thought("a", status="resolved")], [thought("a", version=True)],
    [thought("a", depends=["b"]), thought("b", depends=["a"])],
])
def test_invalid_edits_are_atomic(bad):
    graph = change({}, read("saved"))
    with pytest.raises(InvalidPlan):
        change(graph, thought("keep"), *bad)
    assert set(graph) == {"saved"}


def test_order_does_not_retract_evidence_and_editing_without_a_change_is_idempotent():
    graph = change({}, read("a"), read("b", after=["a"]), read("c", depends=["a"]))
    assert classify(graph, "b") == "waiting"
    graph = done(done(done(graph, "a"), "b"), "c")
    assert change(graph, read("a") | {"version": 1}) == graph
    revised = change(graph, read("a", value="east") | {"version": 1})
    assert revised["b"] == graph["b"]
    assert revised["c"]["status"] == "invalidated"
    assert graph["a"]["version"] == 1


def test_suspended_branch_resumes_without_running_blocked_or_abandoned_work():
    nodes = change({}, read("a"), read("b", depends=["a"]), read("c"))
    nodes = change(nodes, dict(id="a", version=1, op="suspend", reason="Wait for input"))
    assert classify(nodes, "b") == "waiting"
    assert classify(nodes, "c") == "ready"
    nodes = change(nodes, dict(id="a", version=2, op="resume", reason="Ready"))
    assert classify(nodes, "a") == "ready"
    assert classify(nodes, "b") == "waiting"
    nodes = done(nodes, "a", status="gap")
    assert classify(nodes, "b") == "blocked"
    nodes = change(nodes, dict(id="b", version=1, op="abandon", reason="Missing input"))
    assert nodes["b"]["status"] == "abandoned"


def test_correction_revalidates_required_scopes_and_business_commitments():
    nodes = change({}, read("key"), read("daily", "count", depends=["key"]),
                   thought("promise", "commitment"), thought("preserve", depends=["promise"]))
    nodes = done(done(nodes, "key"), "daily")
    changed = carry_forward(nodes, {"day": "D2", "site": "north"}, ["preserve"], GRANTS)
    assert changed["key"] == nodes["key"]
    assert all(changed[k]["status"] == "invalidated" for k in ("daily", "promise", "preserve"))
    assert carry_forward(nodes, SCOPE, [], GRANTS)["promise"]["status"] == "invalidated"
    assert carry_forward(nodes, SCOPE, ["promise"], GRANTS)["promise"] == nodes["promise"]
    assert carry_forward(nodes, SCOPE, [], {})["key"]["status"] == "invalidated"


def test_view_separates_blocked_work_from_evidence_and_retains_open_issues():
    nodes = change({}, read("a"), read("b", depends=["a"]), read("c"), thought("issue"))
    nodes = done(done(nodes, "a", status="conflict"), "c")
    with pytest.raises(InvalidPlan):
        change(nodes, thought("bad", "hypothesis", status="supported", refs=["a"]))
    with pytest.raises(InvalidPlan):
        change(nodes, thought("bad", "question", status="resolved", refs=["b"]))
    nodes = change(nodes, thought("no", "hypothesis", status="refuted", refs=["a"]))
    packet = view(nodes, focus=[], recent=[])
    assert packet["open"] == ["issue"]
    assert packet["limits"]["b"]["status"] == "blocked"
    assert "b" not in packet["eligible_refs"]
    assert packet["objects"]["no"]["status"] == "refuted"
    assert packet["observations"]["a"]["summary"] == "observed a"
    assert "c" not in packet["observations"]
    assert view(nodes, focus=["c"], recent=[])["observations"]["c"]["summary"] == "observed c"


def test_conditional_coverage_and_revoked_dependencies_cannot_authorize_a_read():
    nodes = change({}, read("primary"), read("fallback", "other", when={"primary": "gap"}))
    assert classify(done(nodes, "primary", status="gap"), "fallback") == "ready"
    assert classify(done(nodes, "primary"), "fallback") == "blocked"
    with pytest.raises(InvalidPlan):
        change(nodes, read("fallback", "other", when={"primary": "bogus"}) | {"version": 1})
    nodes = change(nodes, read("useKey", "count", bind={"key": ["primary", "key"]}, arguments={}))
    with pytest.raises(InvalidPlan):
        arguments_for(done(nodes, "primary"), "useKey", GRANTS)
    with pytest.raises(InvalidPlan):
        change(nodes, read("primary", depends=["useKey"]) | {"version": 1})


def test_unchanged_descendants_are_reopened_even_if_resubmitted_with_replaced_input():
    nodes = change({}, read("a"), read("b", depends=["a"]), read("c", depends=["b"]))
    nodes = done(done(done(nodes, "a"), "b"), "c")
    changed = change(nodes, read("a", value="new") | {"version": 1},
                     read("b", depends=["a"]) | {"version": 1})
    assert [changed[k]["status"] for k in "abc"] == ["planned", "invalidated", "invalidated"]
    assert all("receipt" not in changed[k] for k in "abc")
