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
