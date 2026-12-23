from capstone_agent.domain_tool_grant import domain_tool_grant


def catalog(*families, available=True):
    return {
        'models': [{
            'model_id': family + '-case', 'implementation_family': family, 'available': available,
        } for family in families],
        'profiles': [{
            'profile_id': family + '-pack', 'profile_version': '1.0.0', 'implementation_families': [family],
        } for family in families],
    }


def test_available_pack_is_granted_and_an_unavailable_pack_is_not():
    grant = domain_tool_grant(catalog('pandapower', 'pypsa'))
    assert [item['implementation_family'] for item in grant['profiles']] == ['pandapower', 'pypsa']
    assert domain_tool_grant(catalog('pandapower', available=False)) is None


def test_open_model_uses_only_its_enabled_profiles():
    class Profile:
        def __init__(self, profile_id):
            self.profile_id = profile_id
            self.profile_version = '1.0.0'

    class Context:
        enabled_profiles = (Profile('pandapower-pack'),)

    grant = domain_tool_grant(catalog('pandapower', 'pypsa'), Context())
    assert grant['profiles'] == [{
        'profile_id': 'pandapower-pack', 'profile_version': '1.0.0',
        'implementation_family': 'pandapower'}]
    class Snapshot:
        enabled_profiles = (('pandapower-pack', '1.0.0'),)
    assert domain_tool_grant(catalog('pandapower', 'pypsa'), Snapshot()) == grant


def test_model_free_profile_grants_without_models_and_honors_available_families():
    base_profile = {
        'profile_id': 'ext-pack',
        'profile_version': '0.1.0',
        'implementation_families': ['external_pack'],
        'requires_model': False,
    }
    # Without models and without available_families -> granted
    grant = domain_tool_grant({'models': [], 'profiles': [base_profile]})
    assert grant == {
        'schema': 'capstone-domain-tool-grant/1',
        'profiles': [{
            'profile_id': 'ext-pack',
            'profile_version': '0.1.0',
            'implementation_family': 'external_pack',
        }],
    }
    # With available_families excluding external_pack -> denied
    assert domain_tool_grant({
        'models': [],
        'available_families': ['pandapower'],
        'profiles': [base_profile],
    }) is None
    # With available_families including external_pack -> granted
    assert domain_tool_grant({
        'models': [],
        'available_families': ['external_pack'],
        'profiles': [base_profile],
    }) == grant
    # When model_context is present, enabled_profiles still filters model-free profiles
    class Context:
        enabled_profiles = (('other-pack', '1.0.0'),)
    assert domain_tool_grant({'models': [], 'profiles': [base_profile]}, Context()) is None
    # Default requires_model (omitted or True) still requires an available model
    assert domain_tool_grant({
        'models': [],
        'available_families': ['external_pack'],
        'profiles': [{
            'profile_id': 'legacy-pack',
            'profile_version': '1.0.0',
            'implementation_families': ['external_pack'],
        }],
    }) is None


def test_two_state_grant_omits_model_packs_when_closed_and_grants_both_default_core_packs_when_open():
    federated = {
        'models': [
            {'model_id': 'SGAI-AH4', 'implementation_family': 'pandapower', 'available': True},
            {'model_id': 'regional-six-bus', 'implementation_family': 'pypsa', 'available': True},
        ],
        'profiles': [
            {
                'profile_id': 'pandapower-static-analysis',
                'profile_version': '1.0.1',
                'implementation_families': ['pandapower'],
                'default': True,
            },
            {
                'profile_id': 'pypsa-business-cases',
                'profile_version': '1.0.0',
                'implementation_families': ['pypsa'],
                'default': True,
            },
            {
                'profile_id': 'optional-pack',
                'profile_version': '1.0.0',
                'implementation_families': ['pandapower'],
                'default': False,
            },
        ],
    }
    # No grid case open -> model-backed packs must NOT enter LLM context.
    assert domain_tool_grant(federated, None, require_open_model_for_model_packs=True) is None

    # Once a pandapower case is opened -> BOTH default core engines (pandapower & pypsa) are globally granted,
    # while non-default optional packs still respect enabled_profiles.
    class OpenedPandapowerContext:
        enabled_profiles = (('pandapower-static-analysis', '1.0.1'),)

    grant = domain_tool_grant(
        federated, OpenedPandapowerContext(), require_open_model_for_model_packs=True
    )
    assert grant is not None
    assert [item['profile_id'] for item in grant['profiles']] == [
        'pandapower-static-analysis',
        'pypsa-business-cases',
    ]
    assert 'silent_discovery' not in grant

    # Silent on-demand mode keeps model-backed packs off-context behind agent_tool_search
    # when no grid case is open so zero pandapower/PyPSA schemas enter initial LLM context.
    silent = domain_tool_grant(federated, None, silent_on_demand_when_no_model=True)
    assert silent is not None
    assert silent.get('silent_discovery') is True
    assert {item['profile_id'] for item in silent['profiles']} == {
        'pandapower-static-analysis',
        'pypsa-business-cases',
        'optional-pack',
    }
