"""Grant published Domain Pack tools to the general executor.

The application catalog is the configuration of which packs exist. A model-backed
pack is mounted only when one of its families still has an available model. A
model-free pack (``requires_model: false``) does not require a model entry and
optionally validates against ``available_families`` when provided. An open model
further limits the grant to that context's enabled profiles. The grant names
packs. It does not name tools, models, or endpoints.
"""

from __future__ import annotations

from collections.abc import Mapping


def checked_domain_tool_grant(value):
    if (not isinstance(value, Mapping)
            or not {'schema', 'profiles'} <= set(value) <= {'schema', 'profiles', 'silent_discovery'}
            or value.get('schema') != 'capstone-domain-tool-grant/1'):
        raise ValueError('domain tool grant is invalid')
    if 'silent_discovery' in value and type(value.get('silent_discovery')) is not bool:
        raise ValueError('domain tool grant is invalid')
    profiles = value.get('profiles')
    if not isinstance(profiles, (list, tuple)) or not profiles or len(profiles) > 32:
        raise ValueError('domain tool grant is invalid')
    checked = []
    seen = set()
    for item in profiles:
        if (not isinstance(item, Mapping)
                or set(item) != {'profile_id', 'profile_version', 'implementation_family'}):
            raise ValueError('domain tool grant is invalid')
        if any(not isinstance(item[key], str) or not item[key].strip() or len(item[key]) > 128 for key in item):
            raise ValueError('domain tool grant is invalid')
        identity = (item['profile_id'], item['profile_version'], item['implementation_family'])
        if identity in seen:
            raise ValueError('domain tool grant is invalid')
        seen.add(identity)
        checked.append({key: item[key] for key in ('profile_id', 'profile_version', 'implementation_family')})
    grant = {'schema': 'capstone-domain-tool-grant/1', 'profiles': checked}
    if value.get('silent_discovery') is True:
        grant['silent_discovery'] = True
    return grant


def domain_tool_grant(
    catalog,
    model_context=None,
    *,
    require_open_model_for_model_packs: bool = False,
    silent_on_demand_when_no_model: bool = False,
) -> dict | None:
    """Return the packs the current configuration makes available, or None.

    When ``require_open_model_for_model_packs`` is True and no grid case is open
    (``model_context is None``), model-backed packs (``requires_model=True``)
    are omitted completely.
    When ``silent_on_demand_when_no_model`` is True and no grid case is open,
    available packs are mounted strictly off-context behind on-demand discovery
    (``silent_discovery=True``) so zero pandapower/PyPSA schemas or descriptions
    enter the initial LLM context unless the model explicitly searches and loads
    them for a requested grid case.
    Once a grid case is open, default core packs (``default=True``) remain
    globally granted alongside the opened case's enabled profiles.
    """

    if not isinstance(catalog, Mapping):
        return None
    families = set()
    models = catalog.get('models')
    for model in models if isinstance(models, list) else []:
        if not isinstance(model, Mapping) or model.get('available') is False:
            continue
        family = model.get('implementation_family')
        if isinstance(family, str) and family.strip():
            families.add(family)
    raw_available = catalog.get('available_families')
    configured_available = (
        {item.strip() for item in raw_available if isinstance(item, str) and item.strip()}
        if isinstance(raw_available, (list, tuple)) else None
    )
    enabled = None
    if model_context is not None:
        enabled = set()
        for item in getattr(model_context, 'enabled_profiles', ()) or ():
            if isinstance(item, tuple) and len(item) == 2 and all(isinstance(part, str) for part in item):
                enabled.add(item)
                continue
            profile_id = getattr(item, 'profile_id', None)
            version = getattr(item, 'profile_version', None)
            if isinstance(profile_id, str) and isinstance(version, str):
                enabled.add((profile_id, version))
    selected = []
    seen = set()
    has_model_backed = False
    profiles = catalog.get('profiles')
    for profile in profiles if isinstance(profiles, list) else []:
        if not isinstance(profile, Mapping):
            continue
        profile_id, version = profile.get('profile_id'), profile.get('profile_version')
        published = profile.get('implementation_families')
        requires_model = profile.get('requires_model', True)
        is_global_default = profile.get('default') is True and requires_model is True
        if (not isinstance(profile_id, str) or not isinstance(version, str)
                or not isinstance(published, list) or not isinstance(requires_model, bool)):
            continue
        if require_open_model_for_model_packs and model_context is None and requires_model:
            continue
        if enabled is not None and not is_global_default and (profile_id, version) not in enabled:
            continue
        for family in published:
            if not isinstance(family, str) or not family.strip():
                continue
            if requires_model:
                if family not in families:
                    continue
            elif configured_available is not None and family not in configured_available:
                continue
            identity = (profile_id, version, family)
            if identity in seen or len(selected) >= 32:
                continue
            seen.add(identity)
            if requires_model:
                has_model_backed = True
            selected.append({
                'profile_id': profile_id, 'profile_version': version,
                'implementation_family': family})
    if not selected:
        return None
    grant = {'schema': 'capstone-domain-tool-grant/1', 'profiles': selected}
    if silent_on_demand_when_no_model and model_context is None and has_model_backed:
        grant['silent_discovery'] = True
    return checked_domain_tool_grant(grant)
