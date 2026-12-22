"""Select one verified reference effect trace. The application supplies authenticated facts."""

from .reference_policy import ATTEMPT, CHOICES, EFFECTS, RECOVER, REPLACEMENT, RESUME, RETAIN, ROUTES, SELECT
from .work_graph import require

LEGACY = "work-reference/1"
PRIORITY = "work-reference/2"
POLICY = "work-reference/3"


def resolve(operation, *, allowed, current, unique, matched):
    facts = allowed, current, unique, matched
    if not isinstance(operation, str) or not all(type(v) is bool for v in facts):
        return "blocked"
    return ROUTES.get((operation, *facts), "blocked")


def offer_after_exit(*, same, allowed, system, fenced, idle, observed):
    """Select only a saved product. Do not issue an action or revive the previous owner."""
    facts = same, allowed, system, fenced, idle, observed
    return all(type(v) is bool for v in facts) and facts in RECOVER


def retain(depth, *, settled, unchanged, passive):
    facts = settled, unchanged, passive
    return (type(depth) is int and all(type(v) is bool for v in facts)
            and (depth, *facts) in RETAIN)


def can_select(*, seen, repeated, equal, fresh):
    """A matching refresh also supplies the saved value for comparison."""
    facts = seen, repeated, equal, fresh
    return all(type(v) is bool for v in facts) and facts in SELECT


def may_attempt(count, *, failed, retry):
    """A settled error can be retried once when the binding permits it."""
    return (type(count) is int and count >= 0 and type(failed) is bool and type(retry) is bool
            and (min(count, 2), failed, retry) in ATTEMPT)


def replace_source(*, authorized, settled, compatible, unique, selected):
    facts = authorized, settled, compatible, unique, selected
    return REPLACEMENT.get(facts, "blocked") if all(type(v) is bool for v in facts) else "blocked"


def resume_source(depth, *, authorized, settled, unchanged, passive, compatible, unique, selected):
    """Only the receiving instruction can authorize evaluation of a pending choice."""
    facts = authorized, settled, unchanged, passive, compatible, unique, selected
    if type(depth) is not int or not all(type(v) is bool for v in facts):
        return "blocked"
    return RESUME.get((depth, *facts), "blocked")


def select_scope(*, offered, selected, independent, opened):
    facts = offered, selected, independent, opened
    return CHOICES.get(facts, "blocked") if all(type(v) is bool for v in facts) else "blocked"


def verify_effects(route, actual):
    require(isinstance(route, str) and route in EFFECTS
            and isinstance(actual, (tuple, list)) and tuple(actual) == EFFECTS[route],
            "Reference effects differ from the selected operation")
