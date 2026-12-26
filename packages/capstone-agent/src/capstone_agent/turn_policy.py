"""Application-owned guards for the current instruction and gateway observations."""


def answer_admitted(restricted, plain_text, empty_grant, external, executable):
    return restricted and plain_text and empty_grant and not external and not executable


def require_answer_scope(config):
    """Check the final SDK input after every optional host extension ran."""
    policy = config.get("applicationPolicy") or {}
    allowed = {"contextDiagnostics", "sdk", "input", "taskId", "skillName", "settings", "allowedSkills",
               "contextFiles", "mcp", "inventoryOnly", "context", "instructionLimit", "artifactFileBytes",
               "deadlineAt", "adapter_sha256", "applicationPolicy", "answerOnly", "appendSystemPrompt"}
    executable = bool(config.keys() - allowed or config.get("skillName") or config.get("allowedSkills")
                      or config.get("mcp") or config.get("settings")
                      or any(item.get("path") not in {"application-context", "answer-format"}
                             for item in config.get("contextFiles", ())))
    if not answer_admitted(config.get("answerOnly") is True, config["input"].get("kind") == "text",
                           policy.get("allowed_tools") == [], policy.get("external_lookup_enabled") is not False,
                           executable):
        raise ValueError("Answer-only task exceeded its accepted execution scope")


def continuation_allowed(claims_file, wrote, valid_digest, delivered, same_digest):
    """Automatic reuse requires an actual delivery of this version in this attempt."""
    return not claims_file and not wrote and valid_digest and delivered and same_digest


def probe_current(closed, same_entry, latest):
    return not closed and same_entry and latest


def knowledge_route(work, silent, bound, granted):
    """No active grant means no read, including a speculative memory read."""
    if not bound or not granted:
        return "skip"
    return "defer" if work and silent else "load"


def prior_eligible(active, same_source, same_revision, same_schema):
    """Only current instance experience may enter the model's automatic prior."""
    return active and same_source and same_revision and same_schema


def can_follow(admitted, terminal, offered, automatic, review, unique):
    """Eligibility only. The owning executor must still validate scope and schema."""
    return admitted and not terminal and offered and (not automatic or unique and not review)


def can_repeat(unknown, prohibited, navigation, live, cached):
    """A cached verified read can be reused. Never reissue a discovery or an uncertain request."""
    if unknown or prohibited:
        return False
    return not navigation or cached and not live


def navigation_state(source):
    """Decode only the tool's top-level protocol. A malformed new receipt fails closed."""
    provenance = source.get("provenance")
    if not isinstance(provenance, dict) or "navigation" not in provenance:
        return None
    nav = provenance["navigation"]
    actions = provenance.get("next_actions")
    if not isinstance(nav, dict) or not isinstance(actions, list):
        return "invalid"
    state, choice, count = nav.get("decision"), nav.get("requires_choice"), nav.get("action_count")
    if (nav.get("schema") != "gateway-navigation/1" or nav.get("repeat_same_input") is not False
            or type(choice) is not bool or type(count) is not int or len(actions) != count
            or any(not isinstance(a, dict) or not isinstance(a.get("tool"), str)
                   or not a["tool"].strip() or not isinstance(a.get("arguments"), dict) for a in actions)):
        return "invalid"
    if count:
        return state if state == "review" or state == "ready" and not choice else "invalid"
    return state if state == "stop" or state == ("clarify" if choice else "done") else "invalid"


def _mapping(value):
    return value if isinstance(value, dict) else {}


def requires_review(item):
    return (any(item.get(k) for k in ("approval_required", "requires_confirmation",
                                      "requires_approval", "cost_exceeded", "replan_required"))
            or item.get("execution_allowed") is False or item.get("retry_same_request") is False)


def navigation_incomplete(source):
    """A transport success cannot close a stopped window or a protected read."""
    data = _mapping(source.get("data"))
    policy = _mapping(_mapping(source.get("provenance")).get("source_access_policy"))
    return (policy.get("retryable") is False
            or navigation_state(source) in ("stop", "clarify", "invalid", "review")
            or _mapping(data.get("window_check")).get("state") in ("no_common_source", "incomplete", "ambiguous")
            or (data.get("has_more") is True or data.get("complete") is False) and retry_prohibited(source))


def retry_prohibited(source):
    """Recognize legacy control signals. Never search through business rows."""
    source = _mapping(source)
    data, provenance = _mapping(source.get("data")), _mapping(source.get("provenance"))
    if (_mapping(provenance.get("source_access_policy")).get("retryable") is False
            or source.get("status") in ("error", "failed", "unavailable", "denied", "partial")
            and provenance.get("retry_policy") == "explicit_only"
            or any(part.get("retry_same_request") is False or part.get("replan_required")
                   for part in (source, data, provenance, _mapping(provenance.get("agent_guidance"))))):
        return True
    if navigation_state(source) in ("stop", "clarify", "invalid"):
        return True
    if _mapping(data.get("window_check")).get("state") in ("no_common_source", "incomplete", "ambiguous"):
        return True
    return not provenance.get("next_actions") and _mapping(data.get("business_resolution")).get("state") in (
        "needs_component_selection", "needs_business_scope", "needs_metric_disambiguation",
        "needs_object_disambiguation", "needs_data_source_selection", "needs_confirmation")


def follow_permitted(source, action, *, automatic):
    """New receipts bind each action to the published list, including explicit selections."""
    if not isinstance(source, dict) or not isinstance(action, dict):
        return False
    provenance = source.get("provenance", {})
    if (not isinstance(provenance, dict) or any(not isinstance(provenance.get(key, {}), dict)
            for key in ("agent_guidance", "source_access_policy"))):
        return False
    state = navigation_state(source)
    actions = provenance.get("next_actions")
    controls = (source, _mapping(source.get("data")), provenance, provenance.get("agent_guidance", {}), action)
    terminal = retry_prohibited(source) or state == "done" or any(map(requires_review, controls))
    review = state == "review" or any(part.get("choice_points") for part in controls)
    if state is not None and not terminal:
        # Python equality conflates booleans and integers in JSON. Use canonical wire identity.
        from .data_gateway_mcp import encode
        offered = isinstance(actions, list) and any(encode(candidate) == encode(action) for candidate in actions)
    else:
        offered = state is None
    return can_follow(source.get("status") in ("ok", "partial"), terminal, offered, automatic, review,
                      state is None or isinstance(actions, list) and len(actions) == 1)


def discovery_identity(contract, arguments):
    """Deduplicate known default spellings only for a stop or in-flight lock.

    The immutable source arguments, evidence hashes and reuse cache always retain
    the original representation. Plural scopes use stricter matching, so they
    must never be collapsed to a single scope.
    """
    if contract.get("name") != "discover_national_bus" or not isinstance(arguments, dict):
        return arguments
    normalized = dict(arguments)
    defaults = {"object_type": "电网", "sample_minutes": 1, "choice_page": 1, "choice_page_size": 8}
    for field, default in defaults.items():
        value = normalized.get(field)
        if type(value) is type(default) and value == default:
            del normalized[field]
    goals = normalized.get("business_goals")
    if (isinstance(goals, list) and len(goals) == 1 and "business_goal" not in normalized
            and "business_scopes" not in normalized):
        normalized["business_goal"] = normalized.pop("business_goals")[0]
    return normalized
