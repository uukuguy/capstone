"""Generated from Reader.lean by reader_check.py --write."""

ROUTES = {
    "final|prose|untouched": "text",
    "final|prose|data": "reject",
    "final|prose|extracted": "reject",
    "final|prose|failed": "reject",
    "final|structured|untouched": "reject",
    "final|structured|data": "data",
    "final|structured|extracted": "projected",
    "final|structured|failed": "reject",
    "final|internal|untouched": "reject",
    "final|internal|data": "reject",
    "final|internal|extracted": "projected",
    "final|internal|failed": "reject",
    "final|invalid|untouched": "reject",
    "final|invalid|data": "reject",
    "final|invalid|extracted": "reject",
    "final|invalid|failed": "reject",
    "pending|prose|untouched": "text",
    "pending|prose|data": "reject",
    "pending|prose|extracted": "reject",
    "pending|prose|failed": "reject",
    "pending|structured|untouched": "reject",
    "pending|structured|data": "reject",
    "pending|structured|extracted": "reject",
    "pending|structured|failed": "reject",
    "pending|internal|untouched": "reject",
    "pending|internal|data": "reject",
    "pending|internal|extracted": "reject",
    "pending|internal|failed": "reject",
    "pending|invalid|untouched": "reject",
    "pending|invalid|data": "reject",
    "pending|invalid|extracted": "reject",
    "pending|invalid|failed": "reject"
}

# Main request timeout, checked product, missing material coverage.
MATERIAL_ROUTES = {
    (False, False, False): 'ordinary',
    (False, False, True): 'coverage',
    (False, True, False): 'measured',
    (False, True, True): 'partialReport',
    (True, False, False): 'blocked',
    (True, False, True): 'blocked',
    (True, True, False): 'timeout',
    (True, True, True): 'timeout',
}
