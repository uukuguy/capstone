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

# Main request timeout, checked product, missing coverage, guidance only.
MATERIAL_ROUTES = {
    (False, False, False, False): 'ordinary',
    (False, False, False, True): 'directory',
    (False, False, True, False): 'coverage',
    (False, False, True, True): 'coverage',
    (False, True, False, False): 'measured',
    (False, True, False, True): 'measured',
    (False, True, True, False): 'partialReport',
    (False, True, True, True): 'partialReport',
    (True, False, False, False): 'blocked',
    (True, False, False, True): 'blocked',
    (True, False, True, False): 'blocked',
    (True, False, True, True): 'blocked',
    (True, True, False, False): 'timeout',
    (True, True, False, True): 'timeout',
    (True, True, True, False): 'timeout',
    (True, True, True, True): 'timeout',
}

# Active input, usable evidence, prepared input, quantitative draft.
DRAFT_ROUTES = {
    (False, False, False, False): 'review',
    (False, False, False, True): 'review',
    (False, False, True, False): 'review',
    (False, False, True, True): 'review',
    (False, True, False, False): 'review',
    (False, True, False, True): 'review',
    (False, True, True, False): 'review',
    (False, True, True, True): 'review',
    (True, False, False, False): 'review',
    (True, False, False, True): 'bind',
    (True, False, True, False): 'advance',
    (True, False, True, True): 'advance',
    (True, True, False, False): 'review',
    (True, True, False, True): 'review',
    (True, True, True, False): 'review',
    (True, True, True, True): 'review',
}

# Staged bytes, other work, single current predecessor on the same input.
STAGING_ROUTES = {
    (False, False, False): 'unchanged',
    (False, False, True): 'unchanged',
    (False, True, False): 'unchanged',
    (False, True, True): 'unchanged',
    (True, False, False): 'limited',
    (True, False, True): 'previous',
    (True, True, False): 'unchanged',
    (True, True, True): 'unchanged',
}

# Independent explanation, earlier unsupported literal, role of current digit.
NEEDS_BASIS = {
    (False, False, 'layout'): False,
    (False, False, 'definition'): True,
    (False, False, 'value'): True,
    (False, True, 'layout'): True,
    (False, True, 'definition'): True,
    (False, True, 'value'): True,
    (True, False, 'layout'): False,
    (True, False, 'definition'): False,
    (True, False, 'value'): True,
    (True, True, 'layout'): True,
    (True, True, 'definition'): True,
    (True, True, 'value'): True,
}

# Held, passive, saved result, pending choice. This table grants no execution.
RECOVERY_HINTS = {
    (False, False, False, False): 'keep',
    (False, False, False, True): 'keep',
    (False, False, True, False): 'keep',
    (False, False, True, True): 'keep',
    (False, True, False, False): 'keep',
    (False, True, False, True): 'keep',
    (False, True, True, False): 'keep',
    (False, True, True, True): 'keep',
    (True, False, False, False): 'keep',
    (True, False, False, True): 'keep',
    (True, False, True, False): 'keep',
    (True, False, True, True): 'keep',
    (True, True, False, False): 'keep',
    (True, True, False, True): 'pending',
    (True, True, True, False): 'previous',
    (True, True, True, True): 'keep',
}

# Preserved products, pending work, proposed step, offered step.
DELIVERABLE = {
    (False, False, False, False): False,
    (False, False, False, True): False,
    (False, False, True, False): False,
    (False, False, True, True): False,
    (False, True, False, False): False,
    (False, True, False, True): False,
    (False, True, True, False): False,
    (False, True, True, True): False,
    (True, False, False, False): True,
    (True, False, False, True): True,
    (True, False, True, False): False,
    (True, False, True, True): True,
    (True, True, False, False): False,
    (True, True, False, True): False,
    (True, True, True, False): False,
    (True, True, True, True): True,
}

# Measurement basis, decimal, exact field binding, review notice.
REVIEW_NUMBER = {
    (False, False, False, False): False,
    (False, False, False, True): False,
    (False, False, True, False): False,
    (False, False, True, True): False,
    (False, True, False, False): False,
    (False, True, False, True): False,
    (False, True, True, False): False,
    (False, True, True, True): False,
    (True, False, False, False): False,
    (True, False, False, True): True,
    (True, False, True, False): False,
    (True, False, True, True): True,
    (True, True, False, False): True,
    (True, True, False, True): True,
    (True, True, True, False): False,
    (True, True, True, True): True,
}

# Readable body, identical projection, every field admitted.
ADMIT_VIEW = {
    (False, False, False): False,
    (False, False, True): False,
    (False, True, False): False,
    (False, True, True): False,
    (True, False, False): False,
    (True, False, True): False,
    (True, True, False): False,
    (True, True, True): True,
}

# Non-empty body, protocol tag present, metadata-only JSON, presentation admitted, draft check passed.
COMMIT_GATE = {
    (False, False, False, False, False): 'rejectRetry',
    (False, False, False, False, True): 'rejectRetry',
    (False, False, False, True, False): 'rejectRetry',
    (False, False, False, True, True): 'rejectRetry',
    (False, False, True, False, False): 'rejectRetry',
    (False, False, True, False, True): 'rejectRetry',
    (False, False, True, True, False): 'rejectRetry',
    (False, False, True, True, True): 'rejectRetry',
    (False, True, False, False, False): 'rejectRetry',
    (False, True, False, False, True): 'rejectRetry',
    (False, True, False, True, False): 'rejectRetry',
    (False, True, False, True, True): 'rejectRetry',
    (False, True, True, False, False): 'rejectRetry',
    (False, True, True, False, True): 'rejectRetry',
    (False, True, True, True, False): 'rejectRetry',
    (False, True, True, True, True): 'rejectRetry',
    (True, False, False, False, False): 'rejectRetry',
    (True, False, False, False, True): 'rejectRetry',
    (True, False, False, True, False): 'rejectRetry',
    (True, False, False, True, True): 'accept',
    (True, False, True, False, False): 'rejectRetry',
    (True, False, True, False, True): 'rejectRetry',
    (True, False, True, True, False): 'rejectRetry',
    (True, False, True, True, True): 'rejectRetry',
    (True, True, False, False, False): 'rejectRetry',
    (True, True, False, False, True): 'rejectRetry',
    (True, True, False, True, False): 'rejectRetry',
    (True, True, False, True, True): 'rejectRetry',
    (True, True, True, False, False): 'rejectRetry',
    (True, True, True, False, True): 'rejectRetry',
    (True, True, True, True, False): 'rejectRetry',
    (True, True, True, True, True): 'rejectRetry',
}

# Capstone runtime, plain text input, requested work_mode (omitted/aligned/standard).
ENTRY_MODE = {
    (False, False, 'omitted'): 'standard',
    (False, False, 'aligned'): 'aligned',
    (False, False, 'standard'): 'standard',
    (False, True, 'omitted'): 'standard',
    (False, True, 'aligned'): 'aligned',
    (False, True, 'standard'): 'standard',
    (True, False, 'omitted'): 'standard',
    (True, False, 'aligned'): 'aligned',
    (True, False, 'standard'): 'standard',
    (True, True, 'omitted'): 'aligned',
    (True, True, 'aligned'): 'aligned',
    (True, True, 'standard'): 'standard',
}

# Explicit variable, explicit resource id, dynamic CAPSTONE_INPUT_ prefix, task resources root.
MATERIAL_BINDING_ROUTES = {
    (False, False, False, False): 'none',
    (False, False, False, True): 'bulk',
    (False, False, True, False): 'bulk',
    (False, False, True, True): 'bulk',
    (False, True, False, False): 'specific',
    (False, True, False, True): 'bulk',
    (False, True, True, False): 'bulk',
    (False, True, True, True): 'bulk',
    (True, False, False, False): 'specific',
    (True, False, False, True): 'bulk',
    (True, False, True, False): 'bulk',
    (True, False, True, True): 'bulk',
    (True, True, False, False): 'specific',
    (True, True, False, True): 'bulk',
    (True, True, True, False): 'bulk',
    (True, True, True, True): 'bulk',
}

# Has basis, indexed observations, pending reads, draft=='advance'.
ALLOW_WORK_DELIVER = {
    (False, False, False, False): False,
    (False, False, False, True): False,
    (False, False, True, False): False,
    (False, False, True, True): False,
    (False, True, False, False): False,
    (False, True, False, True): False,
    (False, True, True, False): False,
    (False, True, True, True): False,
    (True, False, False, False): False,
    (True, False, False, True): False,
    (True, False, True, False): True,
    (True, False, True, True): False,
    (True, True, False, False): True,
    (True, True, False, True): False,
    (True, True, True, False): True,
    (True, True, True, True): False,
}

# Compact mode, published gateway, has grants, indexed observations.
ALLOW_WORK_CHANGES = {
    (False, False, False, False): True,
    (False, False, False, True): True,
    (False, False, True, False): True,
    (False, False, True, True): True,
    (False, True, False, False): True,
    (False, True, False, True): True,
    (False, True, True, False): True,
    (False, True, True, True): True,
    (True, False, False, False): False,
    (True, False, False, True): False,
    (True, False, True, False): False,
    (True, False, True, True): False,
    (True, True, False, False): False,
    (True, True, False, True): True,
    (True, True, True, False): True,
    (True, True, True, True): True,
}

# Has basis, indexed observations, pending reads, draft=='advance'.
REPAIR_ROUTES = {
    (False, False, False, False): 'toolOnly',
    (False, False, False, True): 'toolOnly',
    (False, False, True, False): 'toolOnly',
    (False, False, True, True): 'toolOnly',
    (False, True, False, False): 'toolOnly',
    (False, True, False, True): 'toolOnly',
    (False, True, True, False): 'toolOnly',
    (False, True, True, True): 'toolOnly',
    (True, False, False, False): 'directTextOnly',
    (True, False, False, True): 'toolOnly',
    (True, False, True, False): 'workOrDirectText',
    (True, False, True, True): 'toolOnly',
    (True, True, False, False): 'workOrDirectText',
    (True, True, False, True): 'toolOnly',
    (True, True, True, False): 'workOrDirectText',
    (True, True, True, True): 'toolOnly',
}

# Compact mode, agent_tool_search active, gateway published, catalog searched.
ALLOW_OPEN_TOOL_LOADER = {
    (False, False, False, False): True,
    (False, False, False, True): True,
    (False, False, True, False): True,
    (False, False, True, True): True,
    (False, True, False, False): True,
    (False, True, False, True): True,
    (False, True, True, False): True,
    (False, True, True, True): True,
    (True, False, False, False): False,
    (True, False, False, True): False,
    (True, False, True, False): False,
    (True, False, True, True): False,
    (True, True, False, False): False,
    (True, True, False, True): True,
    (True, True, True, False): True,
    (True, True, True, True): True,
}
