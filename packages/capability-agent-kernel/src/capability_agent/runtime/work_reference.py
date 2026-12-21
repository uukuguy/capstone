"""Select one verified reference effect trace. The application supplies authenticated facts."""

from .reference_policy import EFFECTS, RETAIN, ROUTES
from .work_graph import require

POLICY = "work-reference/1"


def resolve(operation, *, allowed, current, unique, matched):
    facts = allowed, current, unique, matched
    if not isinstance(operation, str) or not all(type(v) is bool for v in facts):
        return "blocked"
    return ROUTES.get((operation, *facts), "blocked")


def retain(depth, *, settled, unchanged, passive):
    facts = settled, unchanged, passive
    return (type(depth) is int and all(type(v) is bool for v in facts)
            and (depth, *facts) in RETAIN)


def verify_effects(route, actual):
    require(isinstance(route, str) and route in EFFECTS
            and isinstance(actual, (tuple, list)) and tuple(actual) == EFFECTS[route],
            "Reference effects differ from the selected operation")
