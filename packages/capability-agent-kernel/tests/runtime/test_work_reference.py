"""Reference priority, fail-closed admission and bounded retention."""

from itertools import product

import pytest

from capability_agent.runtime.work_graph import InvalidPlan
from capability_agent.runtime.work_reference import (
    can_select, may_attempt, replace_source, resolve, resume_source, retain, select_scope, verify_effects,
)


def test_direct_attempt_requires_an_unused_error_retry_or_initial_selection():
    for n, failed, retry in product([0, 1, 2, 3, 1000000], (False, True), (False, True)):
        assert may_attempt(n, failed=failed, retry=retry) == (not n or n == 1 and failed and retry)
    for count in (True, -1, 0.0, "0"):
        assert not may_attempt(count, failed=True, retry=True)
    assert not may_attempt(1, failed=1, retry=True)
    assert not may_attempt(1, failed=True, retry=1)


def test_resume_needs_an_unchanged_passive_chain_and_a_new_choice():
    good = dict(authorized=True, settled=True, unchanged=True, passive=True,
                compatible=True, unique=True, selected=True)
    for depth, *flags in product(range(-1, 11), *[(False, True)] * len(good)):
        route = resume_source(depth, **dict(zip(good, flags, strict=True)))
        eligible = 0 <= depth < 8 and all(flags[:-1])
        assert route == ("blocked" if not eligible else "evaluate" if flags[-1] else "offer")
    for key in good:
        assert resume_source(0, **{**good, key: 1}) == "blocked"
    for depth in (False, 0.0, "1", 1000000):
        assert resume_source(depth, **good) == "blocked"


def test_preview_cannot_resolve_a_scope_choice():
    for offered, selected, independent, opened in product((False, True), repeat=4):
        route = select_scope(offered=offered, selected=selected, independent=independent, opened=opened)
        assert (route == "ordinary") == (not offered and not selected and not independent)
        assert (route == "carried") == (offered and selected and not independent)
        assert (route == "independent") == (offered and independent and opened and not selected)
        assert route in {"ordinary", "carried", "independent", "blocked"}
    assert select_scope(offered=1, selected=True, independent=False, opened=True) == "blocked"


@pytest.mark.parametrize("operation,allowed,current,unique,matched",
                         list(product(("recall", "calculate", "refresh"), *[(False, True)] * 4)))
def test_reference_route(operation, allowed, current, unique, matched):
    route = resolve(operation, allowed=allowed, current=current, unique=unique, matched=matched)
    if not allowed or not current or not unique or operation == "recall" and not matched:
        assert route == "blocked"
        effects = []
    elif matched and operation != "refresh":
        assert route == "saved"
        effects = ["lookup"]
    else:
        assert route == "evaluate"
        effects = ["bind", "run"]
    verify_effects(route, effects)
    for extra in ("preview", "model", "lookup", "bind", "run"):
        with pytest.raises(InvalidPlan):
            verify_effects(route, [extra, *effects])
    if effects:
        with pytest.raises(InvalidPlan):
            verify_effects(route, effects[1:])


def test_untyped_facts_cannot_select_an_operation():
    good = dict(allowed=True, current=True, unique=True, matched=True)
    for fact in good:
        assert resolve("calculate", **{**good, fact: 1}) == "blocked"
    assert resolve("unknown", **good) == "blocked"
    with pytest.raises(InvalidPlan):
        verify_effects("unknown", [])
    with pytest.raises(InvalidPlan):
        verify_effects("evaluate", ["run", "bind"])


def test_only_neutral_settled_turns_keep_the_current_reference():
    for depth, settled, unchanged, passive in product(range(-1, 11), *[(False, True)] * 3):
        actual = retain(depth, settled=settled, unchanged=unchanged, passive=passive)
        assert actual is (0 <= depth < 8 and settled and unchanged and passive)
    assert not retain(True, settled=True, unchanged=True, passive=True)
    assert not retain(0, settled=1, unchanged=True, passive=True)


def test_repetition_can_also_discharge_a_requested_comparison():
    for seen, repeated, equal, fresh in product((False, True), repeat=4):
        available = can_select(seen=seen, repeated=repeated, equal=equal, fresh=fresh)
        if fresh:
            assert available == (not repeated)
        else:
            assert available == (not seen and (not repeated or not equal))
    assert not can_select(seen=False, repeated=True, equal=1, fresh=False)


def test_new_source_requires_a_new_selection_and_cannot_read_previous_results():
    good = dict(authorized=True, settled=True, compatible=True, unique=True, selected=True)
    for flags in product((False, True), repeat=len(good)):
        route = replace_source(**dict(zip(good, flags, strict=True)))
        assert route == ("blocked" if not all(flags[:-1]) else "evaluate" if flags[-1] else "offer")
        assert route != "saved"
    for key in good:
        assert replace_source(**{**good, key: 1}) == "blocked"
