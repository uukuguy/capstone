"""Specialized gate selection; final ownership routing is tested separately."""
from tools.ci_scope import _scoped_gate as classify, check_document_links
import pytest
from pathlib import Path
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]

def test_copilot_contract_gate_is_limited_to_test_and_packaging_evidence():
    from tools.ci_scope import classify as classify_changes

    paths = [
        'packages/capstone-app/scripts/verify-copilot-package.mjs',
        'packages/capstone-app/src/copilot/dualHostContract.test.tsx',
        'docs/guides/copilot-contract-compatibility.md',
        'tools/ci_scope.py', 'tools/tests/test_ci_scope.py', '.github/workflows/verify.yml',
    ]
    assert classify_changes(paths) == 'copilot-contract'
    assert classify_changes(paths, target='main') == 'release'
    assert classify_changes(paths + ['packages/capstone-app/src/copilot/copilotClient.ts']) != 'copilot-contract'


def test_thread_gateway_diagnostics_use_a_focused_gate():
    from tools.ci_scope import classify as classify_changes
    paths = ['packages/capstone-agent/src/capstone_agent/gateway_connections_http.py',
             'packages/capstone-agent/tests/test_thread_gateway_http.py',
             'tools/ci_scope.py', 'tools/tests/test_ci_scope.py', '.github/workflows/verify.yml']
    assert classify_changes(paths) == 'gateway-session'
    assert classify_changes(paths, target='main') == 'release'
    assert classify_changes(paths + ['packages/grid-simulator/pyproject.toml']) != 'gateway-session'


def test_standalone_copilot_package_uses_the_app_gate():
    from tools.ci_scope import classify as classify_changes

    paths = ['packages/capstone-app/' + path for path in (
        'copilot-package.json', 'copilot-style.d.ts', 'tsconfig.copilot.json',
        'vite.copilot.config.ts', 'scripts/verify-copilot-package.mjs',
        'src/copilot/copilotClient.ts', '.gitignore', 'package.json',
    )]
    paths.extend(['tools/ci_scope.py', 'tools/tests/test_ci_scope.py', '.github/workflows/verify.yml'])
    assert classify_changes(paths) == 'app'
    assert classify_changes(paths, target='main') == 'release'
    assert classify_changes(paths + ['packages/capstone-app/scripts/unknown.mjs']) != 'app'


def test_kernel_runner_includes_work_runtime_only_with_its_own_tests_and_controls():
    from tools.ci_scope import classify as classify_changes

    paths = ['packages/capability-agent-kernel/src/capability_agent/runtime/work_graph.py',
             'packages/capability-agent-kernel/src/capability_agent/runtime/work_contract.py',
             'packages/capability-agent-kernel/src/capability_agent/runtime/work_journal.py',
             'packages/capability-agent-kernel/src/capability_agent/runtime/work_runtime.py',
             'packages/capability-agent-kernel/tests/runtime/test_work_graph.py',
             'packages/capability-agent-kernel/tests/runtime/test_work_runtime.py',
             'tools/ci_scope.py', 'tools/tests/test_ci_scope.py', '.github/workflows/verify.yml',
             'docs/status/VERSION-CONTROL.md']
    assert classify_changes(paths) == 'kernel-runner'
    assert classify_changes(paths, target='main') == 'release'
    assert classify_changes(paths, release=True) == 'release'
    assert classify_changes(paths + ['packages/capstone-agent/src/capstone_agent/general_pi_server.py']) != 'kernel-runner'
    assert classify_changes(paths + ['packages/capability-agent-kernel/src/capability_agent/runtime/rpc.py']) != 'kernel-runner'


def test_kernel_runner_checks_the_work_lifecycle_oracle():
    from tools.ci_scope import classify as gate

    test = 'packages/capability-agent-kernel/tests/runtime/test_work_lifecycle.py'
    assert gate([test, 'tools/ci_scope.py', 'docs/status/JOURNAL.md']) == 'kernel-runner'
    assert gate([test, 'deploy/rebuild_local.sh']) != 'kernel-runner'
    assert gate([test], target='main') == 'release'


def test_kernel_runner_uses_a_focused_development_gate():
    from tools.ci_scope import classify as classify_changes

    runner = 'packages/capability-agent-kernel/src/capability_agent/application/runner.py'
    paths = [runner, 'tools/ci_scope.py', '.github/workflows/verify.yml', 'tools/tests/test_ci_scope.py']
    assert classify_changes(paths) == 'kernel-runner'
    assert classify_changes(paths, target='main') == 'release'
    assert classify_changes(paths + ['packages/grid-simulator/pyproject.toml']) == 'product'

@pytest.mark.parametrize("entry", ["debug_investigations.py", "gateway_investigation.py"])
def test_debug_investigations_scope_is_bounded_to_direct_consumers(entry):
    from tools.ci_scope import classify as classify_changes

    paths = ['deploy/general-pi.Dockerfile', 'tools/check_debug_evidence.py',
             'packages/capstone-agent/src/capstone_agent/' + entry,
             'packages/capstone-agent/src/capstone_agent/pi_delegation.py',
             'packages/capstone-app/src/DebugWorkspace.tsx', 'packages/capstone-app/src/workspaceNavigation.css']
    assert classify_changes(paths) == 'debug-investigations'
    assert classify_changes(paths, target='main') == 'release'
    assert classify_changes(paths + ['packages/grid-simulator/pyproject.toml']) == 'product'


def test_debug_library_mount_uses_the_debug_gate_without_hiding_other_compose_changes():
    from tools.ci_scope import classify as classify_changes, debug_deployment_document

    old = '    volumes:\n      - worker-native-runs:/app/runs\n    environment:\n'
    new = old.replace('    environment:', '      - ${CAPSTONE_DEBUG_SOURCE_LIBRARY_DIR:-./.capstone-agent/debug-source-library}'
                      ':/opt/capstone-debug-library:ro\n    environment:')
    paths = ['compose.yaml', 'tools/ci_scope.py', 'tools/tests/test_ci_scope.py',
             'tools/tests/test_dev_trial_deployment.py']
    assert debug_deployment_document(old, new)
    assert not debug_deployment_document(old, new.replace(':ro', ':rw'))
    assert not debug_deployment_document(old, new + '    restart: never\n')
    assert classify_changes(paths, debug_deployment=True) == 'debug-investigations'
    assert classify_changes(paths) == 'product'
    assert classify_changes(paths, debug_deployment=True, target='main') == 'release'


def test_thin_context_has_a_focused_dev_gate():
    from tools.ci_scope import classify as classify_changes

    material_paths = ['packages/capstone-agent/' + path for path in (
        'src/capstone_agent/general_pi_executor.py', 'src/capstone_agent/resources/general-sdk.mjs',
        'tests/general-sdk-capacity.test.mjs', 'tests/test_general_pi_executor.py')]
    assert classify_changes(material_paths) == 'thin-context'
    assert classify_changes(['packages/capstone-agent/src/capstone_agent/general_pi_storage.py',
                             'packages/capstone-agent/tests/test_native_graph_context.py']) == 'thin-context'

    paths = [
        'compose.yaml',
        'packages/capstone-agent/src/capstone_agent/data_gateway_relay.py',
        'packages/capstone-agent/src/capstone_agent/delegated_runtime.py',
        'packages/capstone-agent/tests/test_delegated_runtime.py',
        'packages/capstone-agent/src/capstone_agent/general_pi_server.py',
        'packages/capstone-agent/src/capstone_agent/resources/general-sdk.mjs',
        'packages/pandapower-domain-pack/src/pandapower_domain/tool_service.py',
    ]
    assert classify_changes(paths) == 'thin-context'
    assert classify_changes(paths, target='main') == 'release'

def test_progressive_context_lifecycle_uses_scoped_dev_gate():
    from tools.ci_scope import classify as classify_changes

    paths = [
        'compose.yaml',
        'packages/capstone-agent/src/capstone_agent/general_pi_server.py',
        'packages/capstone-agent/src/capstone_agent/resources/general-sdk.mjs',
        'packages/capstone-agent/src/capstone_agent/workbench_llm_profiles.py',
        'packages/capstone-agent/src/capstone_agent/model_context_diagnostics.py',
        'packages/capstone-agent/src/capstone_agent/debug_session_handoff.py',
        'packages/capstone-agent/tests/test_data_gateway_relay.py',
        'packages/capstone-app/src/InstructionContextPanel.tsx',
        'tools/native_report.py',
    ]
    assert classify_changes(paths) == 'thin-context'
    assert classify_changes(paths + ['packages/grid-simulator/pyproject.toml']) == 'product'
    assert classify_changes(paths, target='main') == 'release'


def test_projection_handoff_regression_routes_to_thin_context_gate():
    from tools.ci_scope import classify as classify_changes

    paths = ['packages/capstone-agent/tests/test_debug_session_handoff.py',
             'tools/ci_scope.py', 'tools/tests/test_ci_scope.py']
    assert classify_changes(paths) == 'thin-context'
    assert classify_changes(paths, target='main') == 'release'


def test_thin_context_pressure_projection_uses_focused_dev_gate():
    from tools.ci_scope import classify as classify_changes

    paths = ['packages/capstone-agent/src/capstone_agent/resources/general-sdk.mjs',
             'packages/capstone-agent/src/capstone_agent/resources/tool-result-context.mjs',
             'packages/capstone-agent/tests/fixtures/tool-result-context.test.mjs',
             'tools/ci_scope.py', 'tools/tests/test_ci_scope.py']
    assert classify_changes(paths) == 'thin-context'
    assert classify_changes(paths + ['packages/grid-simulator/pyproject.toml']) == 'product'
    assert classify_changes(paths, target='main') == 'release'
    preview_and_compose = [
        'packages/capstone-agent/src/capstone_agent/resources/tool-result-context.mjs',
        'packages/capstone-agent/src/capstone_agent/resources/tool-composition.mjs',
        'packages/capstone-agent/tests/fixtures/tool-result-context.test.mjs',
        'packages/capstone-agent/tests/fixtures/tool-composition.test.mjs',
    ]
    assert classify_changes(preview_and_compose) == 'thin-context'
    assert classify_changes(preview_and_compose, target='main') == 'release'


def test_managed_skill_scope_excludes_unrelated_product_changes():
    from tools.ci_scope import classify as classify_changes
    paths = ['AGENTS.md', '.github/workflows/verify.yml', 'configs/runtime/native-analysis.json',
             'packages/capstone-agent/src/capstone_agent/managed_resource_service.py']
    assert classify_changes(paths) == 'managed-skills'
    assert classify_changes(paths, target='main') == 'release'
    assert classify_changes(paths + ['packages/grid-simulator/pyproject.toml']) == 'product'


def test_native_profile_scope_requires_launcher_and_regression_test():
    from tools.ci_scope import classify as classify_changes
    launcher = 'packages/capstone-agent/src/capstone_agent/general_pi_executor.py'
    regression = 'packages/capstone-agent/tests/test_general_pi_executor.py'
    assert classify_changes([launcher, regression]) == 'managed-skills'
    assert classify_changes([launcher]) == 'conversation-runtime'


@pytest.fixture
def accepted_release_repo(tmp_path):
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=tmp_path, text=True,
                                       stderr=subprocess.DEVNULL).strip()

    def commit(message):
        git('add', '--all')
        git('-c', 'commit.gpgsign=false', 'commit', '-qm', message)
        return git('rev-parse', 'HEAD')

    git('init', '-q')
    git('config', 'user.name', 'Scope test')
    git('config', 'user.email', 'scope@example.invalid')
    git('config', 'tag.gpgsign', 'false')
    git('branch', '-M', 'main')
    (tmp_path / 'pyproject.toml').write_text('[project]\nname="capstone"\nversion="1.1.0"\n')
    (tmp_path / 'runtime.py').write_text('before\n')
    base = commit('development baseline')
    (tmp_path / 'runtime.py').write_text('accepted release\n')
    release = commit('accepted release')
    git('tag', '-a', 'v1.1.0', '-m', 'Accepted source release')
    git('update-ref', 'refs/remotes/origin/main', release)
    (tmp_path / 'docs').mkdir()
    (tmp_path / 'docs/release.md').write_text('Accepted release record\n')
    commit('return control record')
    return tmp_path, git, commit, base, release


def release_return_scope(repo, base, *options):
    return subprocess.check_output([
        sys.executable, str(ROOT / 'tools/ci_scope.py'), '--base', base,
        '--head', 'HEAD', *options,
    ], cwd=repo, text=True).strip()


def test_tagged_main_return_reuses_release_acceptance(accepted_release_repo):
    repo, _, _, base, _ = accepted_release_repo
    assert release_return_scope(repo, base) == 'governance'
    assert release_return_scope(repo, base, '--target', 'main') == 'release'
    assert release_return_scope(repo, base, '--release') == 'release'


@pytest.mark.parametrize('change', [
    'missing_tag', 'lightweight_tag', 'wrong_tag', 'missing_main', 'main_advanced',
    'post_release_source', 'source_renamed_to_docs', 'diverged_dev_base', 'new_version',
    'copied_source_without_release_parent', 'leading_space_path',
])
def test_release_return_requires_exact_git_proof(accepted_release_repo, change):
    repo, git, commit, base, release = accepted_release_repo
    if change in {'missing_tag', 'lightweight_tag', 'wrong_tag'}:
        git('tag', '-d', 'v1.1.0')
        if change == 'lightweight_tag':
            git('tag', 'v1.1.0', release)
        elif change == 'wrong_tag':
            git('tag', '-a', 'v1.1.0', base, '-m', 'Wrong source')
    elif change == 'missing_main':
        git('update-ref', '-d', 'refs/remotes/origin/main')
    elif change == 'main_advanced':
        git('update-ref', 'refs/remotes/origin/main', git('rev-parse', 'HEAD'))
    elif change == 'post_release_source':
        (repo / 'runtime.py').write_text('unverified change\n')
        commit('new runtime')
    elif change == 'source_renamed_to_docs':
        git('mv', 'runtime.py', 'docs/runtime.py')
        commit('move runtime into docs')
    elif change == 'diverged_dev_base':
        git('checkout', '-qb', 'independent-dev', base)
        (repo / 'other-runtime.py').write_text('independent development\n')
        base = commit('independent development')
        git('checkout', '-q', 'main')
    elif change == 'new_version':
        (repo / 'pyproject.toml').write_text('[project]\nname="capstone"\nversion="1.2.0"\n')
        commit('unreleased version')
    elif change == 'copied_source_without_release_parent':
        git('checkout', '-qb', 'copied-release', base)
        (repo / 'runtime.py').write_text('accepted release\n')
        commit('copy content without accepted ancestry')
    elif change == 'leading_space_path':
        (repo / ' docs').mkdir()
        (repo / ' docs/unknown.py').write_text('new code\n')
        commit('unknown path with a leading space')
    assert release_return_scope(repo, base) == 'product'


def test_unrelated_docs_do_not_become_release_return(accepted_release_repo):
    repo, git, commit, base, _ = accepted_release_repo
    git('checkout', '-qb', 'unrelated-docs', base)
    (repo / 'note.md').write_text('Only documentation\n')
    commit('unrelated docs')
    # Unknown root Markdown is conservatively product under the existing rules.
    assert release_return_scope(repo, base) == 'product'

ADAPTIVE_PATHS = [
    'packages/capability-agent-kernel/src/capability_agent/application/context_store.py',
    'packages/capability-agent-kernel/src/capability_agent/runtime/research_channel.py',
    'packages/capability-agent-kernel/tests/runtime/test_research_channel.py',
    'packages/capstone-agent/src/capstone_agent/native_conversation.py',
    'packages/capstone-agent/src/capstone_agent/general_pi_server.py',
    'packages/capstone-agent/src/capstone_agent/resources/general-sdk.mjs',
    'packages/capstone-agent/src/capstone_agent/resources/task-planning-policy-1.6.md',
    'packages/capstone-agent/tests/test_adaptive_agent_profile.py',
    'packages/capstone-agent/tests/fixtures/graph-context-client.test.mjs',
    'packages/capstone-app/src/SessionEntry.tsx',
    'packages/enterprise-research-domain-pack/src/enterprise_research/__init__.py',
    'packages/enterprise-research-domain-pack/src/enterprise_research/resources/versions/1.16.0/system-policy.md',
    'packages/enterprise-research-domain-pack/tests/test_profile.py',
    'tools/ci_scope.py', 'docs/RUNBOOK.md',
]


def test_thread_validation_gate_preserves_product_and_release_scope():
    from tools.ci_scope import classify as classify_changes

    paths = ['validation/thread/m11_session.py', 'validation/test_m11_session.py',
             'tools/ci_scope.py', '.github/workflows/verify.yml']
    assert classify_changes(paths) == 'thread-validation'
    assert classify_changes(paths, target='main') == 'release'
    assert classify_changes([*paths, 'packages/capstone-agent/src/capstone_agent/thread_service.py']) == 'product'


def test_pandapower_result_gate_preserves_product_and_release_scope():
    from tools.ci_scope import classify as classify_changes

    admission = ['packages/pandapower-domain-pack/src/pandapower_domain/answer_admission.py',
                 'packages/pandapower-domain-pack/tests/test_answer_policy.py', 'docs/status/JOURNAL.md']
    assert classify_changes(admission) == 'pandapower-result-contract'
    assert classify_changes(admission, release=True) == 'release'
    assert classify_changes([*admission, 'packages/capstone-agent/src/capstone_agent/thread_service.py']) == 'product'

    path = 'packages/pandapower-domain-pack/src/pandapower_domain/tool_service.py'
    assert classify_changes([path, '.github/workflows/verify.yml']) == 'pandapower-result-contract'
    assert classify_changes([path], target='main') == 'release'
    assert classify_changes([path, 'packages/capstone-agent/src/capstone_agent/thread_service.py']) == 'product'


def test_adaptive_agent_selects_complete_owned_consumers_and_keeps_release_gate():
    assert classify(ADAPTIVE_PATHS) == 'adaptive-agent'
    assert classify(ADAPTIVE_PATHS, target='main') == 'release'
    assert classify(ADAPTIVE_PATHS, release=True) == 'release'


@pytest.mark.parametrize('extra', [
    'packages/capability-agent-kernel/src/capability_agent/runtime/environment.py',
    'packages/capability-agent-kernel/src/capability_agent/domain/authority.py',
    'packages/capability-agent-kernel/src/capability_agent/application/composition.py',
    'packages/enterprise-research-domain-pack/src/enterprise_research/new_executor.py',
    'packages/enterprise-research-domain-pack/pyproject.toml',
    'packages/capstone-agent/src/capstone_agent/new_provider.py',
    'packages/capstone-agent/src/capstone_agent/pi_delegation.py',
    'packages/capstone-agent/src/capstone_agent/resources/unknown.md',
    'packages/grid-simulator/src/grid_simulator/solver.py',
    'packages/pandapower-application/src/pandapower_application/authority.py',
    'packages/pypsa-agent/src/pypsa_agent/solver.py',
    'packages/capstone-agent/pyproject.toml', 'packages/pandapower-application/uv.lock',
    'packages/capstone-app/package-lock.json', 'compose.yaml',
    'configs/runtime/data-gateway.json', 'deploy/general-pi.Dockerfile',
    'Makefile', 'unknown.file', '../docs/escape.md',
])
def test_adaptive_agent_does_not_narrow_unknown_or_wider_changes(extra):
    assert classify([*ADAPTIVE_PATHS, extra]) == 'product'


def test_only_registered_kernel_research_modules_enter_adaptive_gate():
    for path in ADAPTIVE_PATHS[:2]:
        assert classify([path]) == 'adaptive-agent'

SOURCE_PATHS = [
    'packages/capstone-agent/src/capstone_agent/grid_source_topology.py',
    'packages/capstone-agent/src/capstone_agent/grid_source_http.py',
    'packages/capstone-agent/src/capstone_agent/host_api.py',
    'packages/capstone-agent/src/capstone_agent/pi_delegation.py',
    'packages/capstone-agent/src/capstone_agent/general_pi_server.py',
    'packages/capstone-agent/src/capstone_agent/resources/general-context.mjs',
    'packages/capstone-agent/tests/test_grid_source_topology.py',
    'packages/capstone-agent/tests/test_grid_source_http.py',
    'packages/capstone-agent/tests/test_general_pi_native.py',
    'deploy/general-pi.Dockerfile', 'configs/runtime/data-gateway.json',
    'packages/capstone-app/src/NetworkView.tsx', 'tools/ci_scope.py',
]


def test_source_topology_requires_verified_content_and_exact_covered_paths():
    assert classify(SOURCE_PATHS) == 'product'
    assert classify(SOURCE_PATHS, source_topology=True) == 'source-topology'
    assert classify(SOURCE_PATHS, source_topology=True, target='main') == 'release'
    assert classify(SOURCE_PATHS, source_topology=True, release=True) == 'release'
    for extra in ('packages/capstone-agent/src/capstone_agent/kernel_pi_session.py',
                  'packages/capstone-agent/src/capstone_agent/new_provider.py',
                  'packages/capstone-agent/tests/test_new_provider.py',
                  'packages/capability-agent-kernel/src/capability_agent/application/composition.py',
                  'packages/grid-simulator/src/grid_simulator/solver.py',
                  'packages/pandapower-application/src/pandapower_application/authority.py',
                  'packages/capstone-agent/pyproject.toml', 'packages/pandapower-application/uv.lock',
                  'packages/capstone-app/package-lock.json', 'compose.yaml', 'unknown.file'):
        assert classify(SOURCE_PATHS + [extra], source_topology=True) == 'product'


def test_source_view_handoff_registers_its_exact_forwarder_and_graph_consumer():
    paths=SOURCE_PATHS+['packages/capstone-agent/src/capstone_agent/delegated_runtime.py',
        'packages/capstone-agent/src/capstone_agent/data_gateway_relay.py',
        'packages/capstone-agent/tests/test_data_gateway_relay.py',
        'packages/capstone-agent/tests/test_delegated_runtime.py',
        'packages/capstone-agent/tests/test_graph_host_observation.py']
    assert classify(paths,source_topology=True)=='source-topology'
    assert classify(paths+['packages/capstone-agent/src/capstone_agent/unknown_forwarder.py'],
                    source_topology=True)=='product'


def test_source_workspace_controls_have_complete_thread_consumers():
    paths=SOURCE_PATHS+['packages/capstone-agent/src/capstone_agent/thread_model_workspace.py',
        'packages/capstone-agent/src/capstone_agent/thread_service.py',
        'packages/capstone-agent/tests/test_thread_model_workspace.py',
        'packages/capstone-agent/tests/test_thread_application.py']
    assert classify(paths,source_topology=True)=='source-topology'
    workflow=(ROOT/'.github/workflows/verify.yml').read_text()
    gate=workflow.split('- name: Verify source topology consumers',1)[1].split('- name:',1)[0]
    assert 'tests/test_thread*.py' in gate
    assert 'tests/test_host*.py' in gate
    assert 'tests/test_data_gateway_*.py' in gate
    assert 'test-capstone-app' in gate
    assert classify(paths+['packages/capstone-agent/src/capstone_agent/thread_worker.py'],source_topology=True)=='product'
    assert classify(paths,source_topology=True,target='main')=='release'


def test_gateway_event_gate_covers_producer_transport_and_consumer():
    from tools.ci_scope import classify as classify_changes

    modules = ('general_pi_server', 'pi_delegation', 'delegated_runtime')
    paths = [f'packages/capstone-agent/src/capstone_agent/{name}.py' for name in modules]
    paths += [f'packages/capstone-agent/tests/test_{name}.py' for name in modules]
    paths += ['.github/workflows/verify.yml', 'tools/ci_scope.py', 'tools/tests/test_ci_scope.py']
    assert classify_changes(paths) == 'gateway-events'
    assert classify_changes(paths, target='main') == 'release'
    assert classify_changes(paths + ['packages/capstone-agent/src/capstone_agent/thread_service.py']) != 'gateway-events'


def test_gateway_readonly_inventory_and_transport_have_named_consumers():
    paths = ['packages/capstone-agent/src/capstone_agent/data_gateway_mcp.py',
             'packages/capstone-agent/src/capstone_agent/data_gateway_relay.py',
             'packages/capstone-agent/src/capstone_agent/resources/general-data-gateway.mjs',
             'packages/capstone-agent/tests/fixtures/data-gateway-research.test.mjs',
             'packages/capstone-agent/tests/test_data_gateway_mcp.py',
             'packages/capstone-agent/tests/test_data_gateway_relay.py',
             'configs/runtime/data-gateway.json']
    assert classify(paths, source_topology=True) == 'source-topology'
    assert classify(paths + ['packages/pandapower-application/src/pandapower_application/authority.py'], source_topology=True) == 'product'
    from tools.ci_scope import source_gateway_document
    old = {'allowed_tools': ['discover_data_capabilities']}
    assert source_gateway_document(old, {'allowed_tools': [*old['allowed_tools'], 'discover_network_models']})
    assert not source_gateway_document(old, {'allowed_tools': [*old['allowed_tools'], 'build_network_model']})


def test_source_transport_guard_preserves_all_legacy_behavior():
    from tools.ci_scope import source_transport_document, SOURCE_CONTROL_METHODS
    old = 'class HttpGeneralPiExecutor:\n    def _call(self):\n        known={"invalid_task"}\n        return "legacy"\n'
    new = old + SOURCE_CONTROL_METHODS
    assert source_transport_document(old, new)
    assert not source_transport_document(old, new.replace('return "legacy"', 'return "changed"'))
    assert not source_transport_document(old, new.replace("'/grid-sources'", "'/tasks'"))
    assert not source_transport_document(old, new.replace('total_timeout=3', 'total_timeout=300'))
    assert not source_transport_document(old, new + '\n    def bypass(self): return self._call("POST", "/tasks")\n')
    codes = ', '.join(repr(code) for code in ('invalid_task', 'grid_source_unavailable',
        'grid_source_request_invalid', 'grid_source_view_changed', 'grid_source_response_invalid',
        'grid_source_observation_unavailable'))
    candidate = new.replace('{"invalid_task"}', '{' + codes + '}')
    assert source_transport_document(old, candidate)
    assert not source_transport_document(old, candidate.replace("'invalid_task', ", ''))
    assert not source_transport_document(old, candidate.replace("'invalid_task'", "'new_unknown_code'"))
    assert not source_transport_document(old, 'not Python!')


def test_source_policy_guard_allows_only_one_readonly_tool_addition():
    from copy import deepcopy
    from tools.ci_scope import source_gateway_document
    old = {'schema': 'capstone-data-gateway/1', 'allowed_tools': ['discover_data_capabilities']}
    new = deepcopy(old)
    new['allowed_tools'].append('get_network_topology_view')
    assert source_gateway_document(old, new)
    for forbidden in ('build_network_model', 'query_database_sql', 'caller_selected_tool'):
        changed = deepcopy(new)
        changed['allowed_tools'].append(forbidden)
        assert not source_gateway_document(old, changed)
    new['namespace'] = 'changed'
    assert not source_gateway_document(old, new)


def test_source_diff_fails_closed_if_critical_base_is_unavailable(monkeypatch):
    from tools.ci_scope import source_topology_diff
    def missing(*args, **kwargs):
        raise subprocess.CalledProcessError(128, args[0])
    monkeypatch.setattr(subprocess, 'check_output', missing)
    assert not source_topology_diff(SOURCE_PATHS, 'base', 'head')


def test_source_diff_and_classifier_reject_legacy_transport_edits_alongside_approved_additions(monkeypatch):
    from tools.ci_scope import source_topology_diff, SOURCE_CONTROL_METHODS
    old = 'class HttpGeneralPiExecutor:\n    def _call(self):\n        return "legacy"\n'
    documents = {'base': old, 'head': old + SOURCE_CONTROL_METHODS}
    def git_show(arguments, **kwargs):
        assert arguments[:2] == ['git', 'show']
        return documents[arguments[2].split(':', 1)[0]]
    monkeypatch.setattr(subprocess, 'check_output', git_show)
    paths = ['packages/capstone-agent/src/capstone_agent/grid_source_http.py',
             'packages/capstone-agent/src/capstone_agent/pi_delegation.py']
    approved = source_topology_diff(paths, 'base', 'head')
    assert approved and classify(paths, source_topology=approved) == 'source-topology'
    documents['head'] = documents['head'].replace('return "legacy"', 'return "changed task semantics"')
    approved = source_topology_diff(paths, 'base', 'head')
    assert not approved
    assert classify(paths, source_topology=approved) == 'product'


def test_documentation_and_overview_changes():
    assert classify(["docs/status/PROJECT-OVERVIEW.html", "README.md"]) == "docs"
    assert classify(["tools/project_overview/template.html", "tools/render_project_overview.py"]) == "docs"


def test_agent_guides_share_one_source_and_only_root_guides_count_as_docs():
    from tools.ci_scope import classify as gate

    for name in ("CLAUDE.md", "GEMINI.md"):
        assert os.readlink(ROOT / name) == "AGENTS.md"
        assert (ROOT / name).is_file()
        assert gate([name, "AGENTS.md", "docs/status/RESUME-NEXT-SESSION.md"]) == "docs"
        assert gate([name, "Makefile"]) == "product"
        assert gate([name], target="main") == "release"
    assert gate(["packages/GEMINI.md"]) == "product"


def test_intranet_readme_is_documentation_without_admitting_runtime_files():
    assert classify(["deploy/intranet/README.md"]) == "docs"
    assert classify(["deploy/intranet/README.md", "tools/ci_scope.py"]) == "governance"
    for path in ("deploy/intranet/runtime.py", "deploy/intranet/README.md.py", "deploy/intranet/compose.yaml"):
        assert classify(["deploy/intranet/README.md", path]) == "product"
    assert classify(["deploy/intranet/README.md"], target="main") == "release"


def test_governance_changes_require_gate_tests():
    assert classify([".github/workflows/verify.yml", "tools/ci_scope.py", "docs/RUNBOOK.md"]) == "governance"
    assert classify(["tools/tests/test_verification_targets.py"]) == "governance"
    assert classify(["tools/issue_automation/cli.py", "tools/tests/test_issue_automation_cli.py"]) == "governance"


def test_issue_automation_policy_uses_its_governance_gate():
    paths = ["configs/development/issue-automation.json", "tools/issue_automation/policy.py"]
    assert classify(paths) == "governance"
    assert classify(paths, target="main") == "release"
    assert classify(paths, release=True) == "release"
    assert classify(paths + ["configs/runtime/agent-resources.json"]) == "product"


def test_product_and_unknown_paths_fail_closed():
    for path in ["packages/capstone-agent/src/server.py", "Makefile", "uv.lock",
                 ".github/workflows/deploy.yml", "tools/unregistered_tool.py",
                 "README.md.py", "docs/../packages/model.py"]:
        assert classify(["docs/RUNBOOK.md", path]) == "product"
    assert classify([]) == "product"


def test_main_and_explicit_release_always_use_complete_gate():
    assert classify(["README.md"], target="main") == "release"
    assert classify(["README.md"], release=True) == "release"


def test_shared_agent_python_changes_select_dependency_regression():
    paths = ["packages/capstone-agent/src/capstone_agent/harness.py",
             "packages/capstone-agent/tests/test_enterprise_context.py",
             "docs/status/CURRENT-STATE.md"]
    assert classify(paths) == "shared-agent"
    assert classify(paths, target="main") == "release"
    assert classify(paths, release=True) == "release"


@pytest.mark.parametrize("extra", [
    "packages/capstone-agent/pyproject.toml",
    "packages/capstone-agent/uv.lock",
    "packages/capstone-agent/src/capstone_agent/kernel_pi_session.py",
    "packages/capstone-agent/src/capstone_agent/pi_delegation.py",
    "packages/capability-agent-kernel/src/capability_agent/core.py",
    "packages/pypsa-domain-pack/src/solver.py",
    "deploy/Dockerfile",
    "Makefile",
    "packages/capstone-agent/src/../pyproject.toml",
])
def test_shared_agent_mixed_runtime_or_unknown_change_expands_gate(extra):
    assert classify(["packages/capstone-agent/src/capstone_agent/harness.py", extra]) == "product"


def test_shared_agent_and_governance_keep_product_regression():
    assert classify(["packages/capstone-agent/src/capstone_agent/harness.py",
                     "tools/ci_scope.py"]) == "shared-agent"


def test_native_runtime_has_bounded_consumer_regression():
    paths = ['packages/capstone-agent/src/capstone_agent/general_pi_server.py',
             'packages/capstone-agent/src/capstone_agent/resources/general-sdk.mjs',
             'packages/capstone-agent/tests/fixtures/data-gateway-research.test.mjs',
             'configs/runtime/data-gateway.json', 'compose.yaml', 'deploy/general-pi.Dockerfile']
    assert classify(paths) == 'native-runtime'
    assert classify(paths + ['packages/grid-simulator/src/grid_simulator/powermcp_sidecar.py']) == 'native-runtime'
    assert classify(paths + ['packages/pypsa-agent/src/pypsa_agent/worker.py']) == 'native-runtime'
    assert classify(paths, target='main') == 'release'
    assert classify(paths, release=True) == 'release'
    for extra in ['packages/grid-simulator/src/grid_simulator/solver.py',
                  'packages/capstone-agent/src/capstone_agent/pi_delegation.py',
                  'packages/pandapower-application/uv.lock', 'deploy/Dockerfile', 'Makefile']:
        assert classify(paths + [extra]) == 'product'


@pytest.mark.parametrize('path', [
    'packages/capstone-agent/src/capstone_agent/general_pi_server.py',
    'packages/capstone-agent/src/capstone_agent/general_pi_executor.py',
    'packages/capstone-agent/src/capstone_agent/resources/general-sdk.mjs',
    'packages/capstone-agent/src/capstone_agent/resources/application-capacity.json',
    'packages/capstone-agent/tests/fixtures/systematic-diagnosis.test.mjs',
    'packages/capstone-agent/tests/fixtures/case.json',
    'packages/capstone-agent/tests/general-sdk-shell.test.mjs',
    'packages/capstone-agent/tests/general-sdk-capacity.test.mjs',
    'packages/capstone-agent/tests/managed-subagents-sdk.test.mjs',
    'packages/capstone-agent/tests/delivery-review-sdk.test.mjs',
    'packages/capstone-agent/tests/research-guidance.test.mjs',
    'deploy/general-pi.Dockerfile',
    'packages/pi-capability-tools/src/research-tools.mjs',
    'packages/pi-capability-tools/src/research-context-window.mjs',
])
def test_conversation_runtime_uses_affected_consumer_gate(path):
    assert classify([path]) == 'conversation-runtime'
    mixed = [path, 'packages/capstone-agent/src/capstone_agent/thread_work.py',
             'packages/capstone-agent/tests/test_native_diagnosis.py',
             'packages/capstone-app/src/ThreadWorkAdapter.tsx',
             'packages/capstone-app/src/fixtures/nativeGraph-tools.json', 'tools/ci_scope.py', 'docs/RUNBOOK.md']
    assert classify(mixed) == 'conversation-runtime'
    assert classify(mixed, target='main') == 'release'
    assert classify(mixed, release=True) == 'release'


def test_conversation_resources_do_not_narrow_uncovered_backend_changes():
    paths=['packages/capstone-agent/src/capstone_agent/resources/general-context.mjs',
           'packages/capstone-agent/src/capstone_agent/uncovered_new_service.py']
    assert classify(paths)=='product'


@pytest.mark.parametrize('extra', [
    'compose.yaml', 'configs/runtime/data-gateway.json',
    'packages/grid-simulator/src/grid_simulator/powermcp_sidecar.py',
    'packages/capability-agent-kernel/src/capability_agent/application/composition.py',
])
def test_conversation_mixed_foundation_or_native_infrastructure_widens(extra):
    assert classify(['packages/capstone-agent/src/capstone_agent/resources/general-sdk.mjs', extra]) == 'native-runtime'


@pytest.mark.parametrize('extra', [
    'packages/pandapower-application/src/pandapower_application/authority.py',
    'packages/grid-simulator/src/grid_simulator/solver.py',
    'packages/pypsa-agent/src/pypsa_agent/solver.py',
    'packages/pypsa-domain-pack/src/solver.py',
    'packages/capstone-agent/src/capstone_agent/kernel_pi_session.py',
    'packages/capstone-agent/src/capstone_agent/pi_delegation.py',
    'packages/capstone-agent/pyproject.toml', 'packages/pandapower-application/uv.lock',
    'packages/capstone-app/package-lock.json', 'packages/capstone-app/src/unknown.json',
    'packages/pi-capability-tools/src/new-professional-tools.mjs',
    'packages/pi-capability-tools/package.json', 'deploy/Dockerfile', 'Makefile', 'unknown.file',
    'packages/capstone-agent/tests/unregistered/test-professional.test.mjs',
])
def test_conversation_unknown_professional_or_dependency_change_still_requires_product(extra):
    assert classify(['packages/capstone-agent/src/capstone_agent/resources/general-sdk.mjs', extra]) == 'product'


def test_conversation_does_not_bypass_verified_mcp_dependency_consumer_gate():
    assert classify(['packages/capstone-agent/src/capstone_agent/resources/general-sdk.mjs',
                     'packages/capstone-agent/pyproject.toml'], runtime_dependencies=True) == 'native-runtime'


def test_runtime_dependency_scope_checks_content_not_only_path():
    from tools.ci_scope import runtime_dependency_document
    from copy import deepcopy
    path = 'packages/capstone-agent/pyproject.toml'
    old = {'project': {'dependencies': ['httpx>=0.28,<1']}}
    new = deepcopy(old)
    new['project']['dependencies'].append('mcp>=1.30,<2')
    assert runtime_dependency_document(path, old, new)
    new['project']['dependencies'].append('pandapower==3.5')
    assert not runtime_dependency_document(path, old, new)
    assert not runtime_dependency_document('packages/pandapower-application/pyproject.toml', old, new)
    old = {'version': 1, 'package': [
        {'name': 'capstone-agent', 'dependencies': [{'name': 'httpx'}]},
        {'name': 'pandapower', 'version': '3.4.0'}]}
    new = deepcopy(old)
    new['package'][0]['dependencies'].append({'name': 'mcp'})
    new['package'].append({'name': 'mcp', 'version': '1.30.0'})
    assert runtime_dependency_document('packages/pandapower-application/uv.lock', old, new)
    new['package'][1]['version'] = '3.5.0'
    assert not runtime_dependency_document('packages/pandapower-application/uv.lock', old, new)


def test_verified_runtime_dependency_diff_still_cannot_hide_unknown_source():
    paths = ['packages/capstone-agent/pyproject.toml', 'packages/pandapower-application/uv.lock']
    assert classify(paths, runtime_dependencies=True) == 'native-runtime'
    assert classify(paths + ['packages/grid-simulator/src/grid_simulator/solver.py'],
                    runtime_dependencies=True) == 'product'


def test_foundation_assembly_has_an_explicit_dependency_gate():
    from tools.ci_scope import FOUNDATION_FILES
    for path in FOUNDATION_FILES:
        assert classify([path, 'tools/ci_scope.py']) == 'foundation'
    paths = ['packages/capability-agent-kernel/tests/application/test_pack_selection.py',
             'packages/capstone-agent/src/capstone_agent/application.py']
    assert classify(paths) == 'foundation'
    assert classify(paths, target='main') == 'release'
    for extra in ['packages/capability-agent-kernel/src/capability_agent/runtime/environment.py',
                  'packages/capability-agent-kernel/src/capability_agent/domain/authority.py',
                  'packages/pandapower-application/src/pandapower_application/new_executor.py',
                  'packages/pypsa-domain-pack/src/solver.py', 'Makefile']:
        assert classify(paths + [extra]) == 'product'


def test_app_source_and_shared_agent_use_the_same_contract_gate():
    app = "packages/capstone-app/src/threadProtocol.ts"
    assert classify([app]) == "shared-agent"
    assert classify([app, "packages/capstone-agent/src/capstone_agent/thread_protocol.py"]) == "shared-agent"
    assert classify([app, "packages/capstone-app/package-lock.json"]) == "product"
    assert classify([app, "packages/capstone-app/vite.config.ts"]) == "product"


def workflow_scope_script():
    workflow = (ROOT / ".github/workflows/verify.yml").read_text()
    scope = workflow.split("      - name: Select verification scope\n", 1)[1]
    script = scope.split("        run: |\n", 1)[1].split("      # Pinned per", 1)[0]
    return "\n".join(line.removeprefix("          ") for line in script.splitlines())


def test_workflow_classifier_failure_cannot_produce_green_gate(tmp_path):
    output = tmp_path / "output"
    result = subprocess.run(["bash", "-e", "-c", workflow_scope_script()], cwd=ROOT,
                            env={**os.environ, "BASE_SHA": "missing-revision",
                                 "HEAD_SHA": "HEAD", "TARGET_BRANCH": "dev",
                                 "RELEASE_CHECK": "false", "GITHUB_OUTPUT": str(output)},
                            capture_output=True)
    assert result.returncode != 0
    assert not output.exists()


def test_new_main_branch_event_still_requires_release(tmp_path):
    output = tmp_path / "output"
    result = subprocess.run(["bash", "-e", "-c", workflow_scope_script()], cwd=ROOT,
                            env={**os.environ, "BASE_SHA": "0" * 40, "HEAD_SHA": "HEAD",
                                 "TARGET_BRANCH": "main", "RELEASE_CHECK": "false",
                                 "GITHUB_OUTPUT": str(output)}, capture_output=True)
    assert result.returncode == 0
    assert output.read_text().strip() == "gate=release"


def test_document_links_check_targets_and_allow_deleted_documents(tmp_path):
    (tmp_path / "guide.md").write_text("[target](target.md#topic) [web](https://example.com/)")
    with pytest.raises(ValueError, match="target.md"):
        check_document_links(tmp_path, ["guide.md"])
    (tmp_path / "target.md").write_text("# Topic")
    check_document_links(tmp_path, ["guide.md", "deleted.md"])


@pytest.fixture
def delivery_repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("/runs/\n")
    (tmp_path / "docs/status").mkdir(parents=True)
    return tmp_path


@pytest.mark.parametrize("name", ["README.md", "bundle.tar.gz", "bundle.tar.gz.sha256"])
def test_missing_ignored_delivery_links_pass_in_fresh_checkout(delivery_repo, name):
    guide = delivery_repo / "docs/status/guide.md"
    guide.write_text(f"[delivery](../../runs/user-local-offline/release/{name})")
    check_document_links(delivery_repo, ["docs/status/guide.md"])


@pytest.mark.parametrize("target", [
    "../missing.md", "../../runs/other/README.md",
    "../../runs/user-local-offline/release/other.md",
    "../../runs/user-local-offline/release/file.json",
    "../../runs/user-local-offline/.private/README.md",
    "../../runs/user-local-offline/release/../README.md",
    "../../runs/user-local-offline/%72elease/README.md",
    "../../../outside/runs/user-local-offline/README.md",
])
def test_missing_non_delivery_links_still_fail(delivery_repo, target):
    (delivery_repo / "docs/status/guide.md").write_text(f"[bad]({target})")
    with pytest.raises(ValueError, match="Missing relative"):
        check_document_links(delivery_repo, ["docs/status/guide.md"])


def test_missing_delivery_requires_git_ignore(delivery_repo):
    (delivery_repo / ".gitignore").write_text("")
    (delivery_repo / "docs/status/guide.md").write_text(
        "[delivery](../../runs/user-local-offline/release/README.md)")
    with pytest.raises(ValueError, match="Missing relative"):
        check_document_links(delivery_repo, ["docs/status/guide.md"])


def test_delivery_symlink_is_not_an_existence_exception(delivery_repo):
    delivery = delivery_repo / "runs/user-local-offline"
    delivery.mkdir(parents=True)
    (delivery / "release").symlink_to(delivery_repo / "missing", target_is_directory=True)
    (delivery_repo / "docs/status/guide.md").write_text(
        "[delivery](../../runs/user-local-offline/release/README.md)")
    with pytest.raises(ValueError, match="Missing relative"):
        check_document_links(delivery_repo, ["docs/status/guide.md"])


@pytest.mark.parametrize("target", ["javascript:alert", "/runs/user-local-offline/README.md",
                                   "https://example.com/README.md", "//example.com/README.md"])
def test_external_and_absolute_links_never_receive_delivery_exception(delivery_repo, target):
    from tools.ci_scope import is_ignored_delivery_link
    assert not is_ignored_delivery_link(delivery_repo, delivery_repo / "docs/status/guide.md", target)


def test_git_ignore_failure_cannot_exempt_delivery(delivery_repo, monkeypatch):
    import tools.ci_scope as scope
    calls = []

    def failed_git(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 128)

    monkeypatch.setattr(scope.subprocess, "run", failed_git)
    guide = delivery_repo / "docs/status/guide.md"
    guide.write_text("[delivery](../../runs/user-local-offline/release/README.md)")
    with pytest.raises(ValueError, match="Missing relative"):
        scope.check_document_links(delivery_repo, ["docs/status/guide.md"])
    assert calls == [["git", "-C", str(delivery_repo.resolve()), "check-ignore", "-q", "--",
                      "runs/user-local-offline/release/README.md"]]


def test_harness_reference_gate_is_scoped_to_the_registered_consumers():
    from tools.ci_scope import classify as select_gate

    changes = [
        'packages/capstone-agent/src/capstone_agent/structural_context.py',
        'packages/capstone-agent/src/capstone_agent/data_gateway_relay.py',
        'packages/capstone-control/src/capstone_control/service.py',
        'packages/pandapower-domain-pack/src/pandapower_domain/authority.py',
        'packages/capstone-app/src/ThreadProductsWorkspace.test.tsx',
        'packages/capstone-app/src/ThreadProductsWorkspace.tsx',
        'packages/capstone-app/src/threadProducts.css',
        'docs/reviews/2026-11-18-harness-reference-continuity.md',
    ]
    assert select_gate(changes) == 'harness-references'
    assert select_gate(changes, target='main') == 'release'
    assert select_gate(changes + ['packages/grid-simulator/src/grid_simulator/operations.py']) == 'product'


def test_local_dev_scope_covers_startup_and_respects_release_boundary():
    from tools.ci_scope import classify as classify_changes

    paths = ['compose.yaml', 'deploy/rebuild_local.sh', 'packages/capstone-app/vite.config.ts',
             '.github/workflows/verify.yml', 'tools/ci_scope.py', 'README.md']
    assert classify_changes(paths) == 'local-dev'
    assert classify_changes(paths, target='main') == 'release'
    assert classify_changes(paths + ['packages/grid-simulator/pyproject.toml']) == 'product'


def test_execution_continuity_scope_covers_changed_owners():
    import json
    from tools.ci_scope import classify as classify_changes

    manifest = json.loads((ROOT / 'configs/development/execution-continuity-gate.json').read_text())
    paths = manifest['paths'] + ['.github/workflows/verify.yml', 'tools/ci_scope.py',
                                 'tools/tests/test_ci_scope.py']
    assert classify_changes(paths) == 'execution-continuity'
    assert classify_changes(paths, target='main') == 'release'
    assert classify_changes(paths + ['packages/grid-simulator/pyproject.toml']) == 'product'
    assert set(manifest['backend_tests']).issubset(paths)
    assert all((ROOT / name).is_file() for name in manifest['backend_tests'])


def test_gateway_adapter_contract_change_uses_focused_gate():
    from tools.ci_scope import classify as classify_changes

    paths = [
        'packages/capstone-agent/src/capstone_agent/data_gateway_mcp.py',
        'packages/capstone-agent/tests/test_data_gateway_mcp.py',
        'tools/ci_scope.py',
        'tools/tests/test_ci_scope.py',
    ]
    assert classify_changes(paths) == 'gateway-adapter'
    assert classify_changes([
        'packages/capstone-agent/src/capstone_agent/data_gateway_mcp.py',
        'packages/capstone-agent/tests/test_gateway_progressive.py',
        'tools/ci_scope.py',
        'tools/tests/test_ci_scope.py',
    ]) == 'gateway-adapter'
    assert classify_changes(paths, target='main') == 'release'


def test_research_bridge_fixtures_select_disposable_postgres_gate():
    from tools.ci_scope import classify as classify_changes

    paths = ['packages/capstone-agent/tests/test_native_research_bridge.py',
             'packages/capstone-agent/tests/fixtures/research-sdk-offline.mjs',
             '.github/workflows/verify.yml', 'tools/ci_scope.py', 'tools/tests/test_ci_scope.py',
             'docs/status/JOURNAL.md']
    assert classify_changes(paths) == 'research-bridge'
    assert classify_changes(paths, target='main') == 'release'
    assert classify_changes(paths + ['packages/capstone-agent/src/capstone_agent/thread_service.py']) != 'research-bridge'


def test_backend_packaging_gate_limits_managed_cache_change(monkeypatch):
    from tools.ci_scope import backend_extension_install_only

    before = 'FROM example\nRUN UV_PYTHON_INSTALL_DIR=/app/.grid-agent/runtime/python'
    after = before.replace('RUN UV_', 'RUN --mount=type=cache,id=capstone-python-downloads,target=/root/.cache/uv '
                           + chr(92) + '\n    UV_')
    documents = {'base:Dockerfile': before, 'head:Dockerfile': after}
    monkeypatch.setattr(subprocess, 'check_output', lambda args, **kwargs: documents[args[-1]])
    assert backend_extension_install_only(['Dockerfile', 'tools/tests/test_image_layer_order.py'], 'base', 'head')
    documents['head:Dockerfile'] += '\nUSER root'
    assert not backend_extension_install_only(['Dockerfile'], 'base', 'head')


def test_gateway_map_ui_owner_selects_scoped_gate_without_claiming_shared_files():
    from tools.ci_scope import classify as classify_changes
    assert classify_changes(['packages/capstone-app/src/gatewayMap.css', 'tools/ci_scope.py', 'tools/tests/test_ci_scope.py']) == 'gateway-map'
    assert classify_changes(['tools/ci_scope.py', '.github/workflows/verify.yml']) != 'gateway-map'
    assert classify_changes(['packages/capstone-app/src/ThreadWorkAdapter.tsx']) != 'gateway-map'


def test_shared_workspace_lanes_selects_scoped_gate_without_claiming_shared_files():
    from tools.ci_scope import classify as classify_changes
    paths = [
        'compose.yaml',
        'deploy/canary_compatibility_guard.py',
        'deploy/intranet/clone_snapshot.sh',
        'deploy/intranet/lane-compose.yaml',
        'deploy/intranet/store-compose.yaml',
        'deploy/intranet/README.md',
        'deploy/prepare_app_source.py',
        'packages/capstone-agent/src/capstone_agent/gateway_discovery_map.py',
        'packages/capstone-agent/src/capstone_agent/gateway_map_pg.py',
        'packages/capstone-agent/src/capstone_agent/gateway_registry_pg.py',
        'packages/capstone-agent/src/capstone_agent/general_pi_server.py',
        'packages/capstone-agent/src/capstone_agent/grid_source_http.py',
        'packages/capstone-agent/src/capstone_agent/thread_gateway.py',
        'packages/capstone-agent/src/capstone_agent/thread_service.py',
        'packages/capstone-agent/src/capstone_agent/workspace_http.py',
        'packages/capstone-agent/src/capstone_agent/workspace_registry.py',
        'packages/capstone-agent/tests/test_execution_lane_isolation.py',
        'packages/capstone-agent/tests/test_gateway_map_pg.py',
        'packages/capstone-agent/tests/test_gateway_registry_pg.py',
        'packages/capstone-agent/tests/test_workspace_registry.py',
        'packages/capstone-app/src/GatewayStatus.tsx',
        'packages/capstone-app/src/WorkspaceSwitcher.tsx',
        'packages/capstone-app/src/threadAccess.ts',
        'packages/capstone-app/src/workspaceName.ts',
        'packages/capstone-control/src/capstone_control/store.py',
        'tools/ci_scope.py',
        'tools/migrate_gateway_sqlite_to_pg.py',
        'tools/tests/test_canary_compatibility_guard.py',
        'tools/tests/test_ci_scope.py',
        'tools/tests/test_clone_snapshot.py',
        '.github/workflows/verify.yml',
    ]
    assert classify_changes(paths) == 'shared-workspace-lanes'
    assert classify_changes([
        'packages/capstone-agent/src/capstone_agent/user_auth_store.py',
        'packages/capstone-agent/src/capstone_agent/auth_providers.py',
        'packages/capstone-agent/src/capstone_agent/user_auth_http.py',
        'packages/capstone-agent/tests/test_user_auth_store.py',
        'packages/capstone-agent/tests/test_user_auth_http.py',
        'packages/capstone-agent/tests/test_workspace_rbac.py',
        'packages/capstone-app/src/AuthGate.tsx',
        'packages/capstone-app/src/AccountMenu.tsx',
        'packages/capstone-app/src/authClient.ts',
        'packages/capstone-app/src/WorkspaceSwitcher.tsx',
    ]) == 'shared-workspace-lanes'
    assert classify_changes(paths, target='main') == 'release'
    assert classify_changes(['tools/ci_scope.py', '.github/workflows/verify.yml']) != 'shared-workspace-lanes'
    assert classify_changes([*paths, 'packages/grid-simulator/pyproject.toml']) != 'shared-workspace-lanes'


def test_aligned_work_mode_gate_routes_cleanly_and_fails_closed():
    from tools.ci_scope import ALIGNED_WORK_MODE_FILES, classify as classify_changes

    paths = sorted(ALIGNED_WORK_MODE_FILES)
    assert classify_changes(paths) == 'aligned-work-mode'
    assert classify_changes(paths, target='main') == 'release'
    assert classify_changes(paths, release=True) == 'release'
    assert classify_changes(['tools/ci_scope.py', '.github/workflows/verify.yml']) != 'aligned-work-mode'
    assert classify_changes([*paths, 'packages/capstone-agent/src/capstone_agent/domain_tool_grant.py']) != 'aligned-work-mode'
    assert classify_changes([*paths, 'supervision/app.py']) != 'aligned-work-mode'


def test_manual_alignment_requires_the_question_receipt_and_ui_checks():
    from tools.ci_scope import EXPLICIT_ALIGNMENT_FILES, EXPLICIT_ALIGNMENT_REQUIRED, classify

    paths = sorted(EXPLICIT_ALIGNMENT_FILES)
    assert classify(paths) == 'aligned-work-mode'
    assert classify(paths, target='main') == 'release'
    assert classify(paths, release=True) == 'release'
    for required in EXPLICIT_ALIGNMENT_REQUIRED:
        assert classify(sorted(EXPLICIT_ALIGNMENT_FILES - {required})) != 'aligned-work-mode'
    for extra in ('packages/capstone-agent/src/capstone_agent/delegated_runtime.py', 'docs/../other',
                  'packages/capstone-app/src/App.tsx'):
        assert classify([*paths, extra]) != 'aligned-work-mode'


def test_reader_progress_gate_requires_browser_and_history_contracts():
    from tools.ci_scope import READER_PROGRESS_FILES, READER_PROGRESS_REQUIRED, classify

    paths = sorted(READER_PROGRESS_FILES)
    assert classify(paths) == 'aligned-work-mode'
    assert classify([*paths, 'docs/status/JOURNAL.md']) == 'aligned-work-mode'
    assert classify(paths, target='main') == 'release'
    for required in READER_PROGRESS_REQUIRED:
        assert classify(sorted(READER_PROGRESS_FILES - {required})) != 'aligned-work-mode'
    for outside in ('packages/capstone-app/src/App.tsx', 'docs/../outside',
                    'tools/experiments/alignment_dialogue/decisions.py'):
        assert classify([*paths, outside]) != 'aligned-work-mode'


def test_failure_delivery_gate_routes_cleanly_and_fails_closed():
    from pathlib import Path
    from tools.ci_scope import FAILURE_DELIVERY_FILES, classify as classify_changes

    paths = sorted(FAILURE_DELIVERY_FILES)
    assert classify_changes(paths) == 'failure-delivery'
    assert classify_changes(paths, target='main') == 'release'
    assert classify_changes(paths, release=True) == 'release'
    assert classify_changes(['tools/ci_scope.py', '.github/workflows/verify.yml']) != 'failure-delivery'
    assert classify_changes([*paths, 'packages/capstone-agent/src/capstone_agent/domain_tool_grant.py']) != 'failure-delivery'

    workflow = (Path(__file__).resolve().parents[2] / '.github/workflows/verify.yml').read_text()
    failure_section = workflow.split('- name: Verify concise failure delivery', 1)[1].split('- name: Verify external platform capabilities', 1)[0]
    assert 'make install-pi' not in failure_section


def test_visible_version_gate_requires_the_app_policy_and_deployment_tests():
    from tools.ci_scope import VERSION_CHECKS, VERSION_FILES, classify as gate

    paths = [*VERSION_FILES, 'docs/status/VERSION-CONTROL.md']
    assert gate(paths) == 'intranet-deploy'
    for required in VERSION_CHECKS | {'tools/test_local_rebuild.sh', 'tools/tests/test_intranet_release.py'}:
        assert gate([path for path in paths if path != required]) != 'intranet-deploy'
    for other in ('packages/capstone-app/src/App.tsx', 'compose.yaml', 'docs/../Dockerfile'):
        assert gate([*paths, other]) != 'intranet-deploy'
    assert gate(paths, target='main') == gate(paths, release=True) == 'release'


def test_intranet_deploy_gate_routes_cleanly_and_fails_closed():
    from tools.ci_scope import INTRANET_DEPLOY_FILES, classify as classify_changes

    paths = sorted(INTRANET_DEPLOY_FILES)
    assert classify_changes(paths) == 'intranet-deploy'
    assert classify_changes(paths, target='main') == 'release'
    assert classify_changes(paths, release=True) == 'release'
    assert classify_changes(['deploy/intranet/README.md']) == 'docs'
    assert classify_changes(['tools/ci_scope.py', '.github/workflows/verify.yml']) != 'intranet-deploy'
    assert classify_changes([*paths, 'packages/capstone-agent/src/capstone_agent/host_api.py']) != 'intranet-deploy'


def test_external_platform_gate_routes_cleanly_and_fails_closed():
    from tools.ci_scope import EXTERNAL_PLATFORM_FILES, classify as classify_changes

    paths = sorted(EXTERNAL_PLATFORM_FILES)
    assert classify_changes(paths) == 'external-platform'
    assert classify_changes([
        'packages/capstone-app/src/copilot/copilotClient.ts',
        'packages/capstone-app/src/copilot/CapstoneCopilotPanel.test.tsx',
        'docs/status/JOURNAL.md',
    ]) == 'external-platform'
    assert classify_changes([
        'packages/capstone-agent/src/capstone_agent/reviewed_retrieval.py',
        'packages/capstone-agent/src/capstone_agent/reviewed_claims.py',
        'packages/capstone-agent/tests/test_reviewed_retrieval.py',
    ]) == 'external-platform'
    assert classify_changes([
        'deploy/general-pi.Dockerfile',
        'packages/capstone-agent/src/capstone_agent/action_proposals.py',
        'packages/capstone-agent/src/capstone_agent/native_task_context.py',
        'packages/capstone-agent/src/capstone_agent/thread_input.py',
        'tools/ci_scope.py',
    ]) == 'external-platform'
    assert classify_changes(paths, target='main') == 'release'
    assert classify_changes(paths, release=True) == 'release'
    assert classify_changes(['tools/ci_scope.py', '.github/workflows/verify.yml']) != 'external-platform'
    assert classify_changes([*paths, 'packages/grid-simulator/pyproject.toml']) != 'external-platform'


def test_profile_relay_update_uses_native_chat_request_gate():
    from tools.ci_scope import classify as classify_changes

    paths = [
        'configs/runtime/workbench-llm-profiles.json',
        'deploy/intranet/README.md',
        'packages/capstone-agent/src/capstone_agent/workbench_llm_profiles.py',
        'packages/capstone-agent/src/capstone_agent/general_pi_server.py',
        'packages/capstone-agent/src/capstone_agent/session_title_summary.py',
        'packages/capstone-agent/tests/test_workbench_llm_profiles.py',
        'packages/capstone-agent/tests/test_general_pi_server.py',
        'packages/capstone-agent/tests/test_native_session_profile.py',
        'packages/capstone-agent/tests/test_runtime.py',
        'packages/capstone-agent/tests/test_session_title_maintenance.py',
        'packages/capstone-agent/tests/test_session_title_summary.py',
        'tools/ci_scope.py',
        'tools/tests/test_ci_scope.py',
        '.github/workflows/verify.yml',
    ]
    assert classify_changes(paths) == 'native-chat-request'
    assert classify_changes(paths, target='main') == 'release'
    catalog_paths = [
        'configs/runtime/workbench-llm-profiles.json',
        'deploy/intranet/README.md',
        'packages/capstone-agent/tests/test_workbench_llm_profiles.py',
        'packages/capstone-agent/tests/test_runtime.py',
    ]
    assert classify_changes(catalog_paths) == 'native-chat-request'
    assert classify_changes(catalog_paths, target='main') == 'release'


def test_lightweight_gates_skip_redundant_full_setup_install_pi_and_doctor():
    from pathlib import Path

    workflow = (Path(__file__).resolve().parents[2] / '.github/workflows/verify.yml').read_text()
    standard = workflow.split('- name: Set up standard dependencies', 1)[1].split('- name:', 1)[0]
    for gate in ('thin-context', 'capstone-artifacts', 'governance'):
        assert f"steps.scope.outputs.gate != '{gate}'" in standard

    install_pi = workflow.split('      - run: make install-pi\n', 1)[1].splitlines()[0]
    for gate in ('intranet-deploy', 'governance', 'capstone-artifacts', 'gateway-session', 'gateway-map'):
        assert f"steps.scope.outputs.gate != '{gate}'" in install_pi
    assert "steps.scope.outputs.gate != 'thin-context'" not in install_pi

    doctor = workflow.split('- name: Check managed runtime', 1)[1].split('- name:', 1)[0]
    for gate in ('docs', 'governance', 'intranet-deploy', 'capstone-artifacts', 'thin-context'):
        assert f"steps.scope.outputs.gate != '{gate}'" in doctor


def test_archived_source_badge_gate_requires_the_exporter_and_rejects_unrelated_files():
    from tools.ci_scope import classify
    paths = ['deploy/prepare_app_source.py', 'packages/capstone-app/src/dev/sourceInputs.json']
    assert classify(paths) == 'intranet-deploy'
    assert classify(paths[1:]) != 'intranet-deploy'
    assert classify([*paths, 'packages/capstone-app/src/App.tsx']) != 'intranet-deploy'


def test_execution_chain_scope_requires_proofs_reader_session_and_runtime_tests():
    from tools.ci_scope import CHAIN_FILES, classify as gate, harness_makefile_addition

    paths = sorted(CHAIN_FILES)
    def route(entries, **options):
        return gate(entries, execution_chain_inputs=True, **options)

    assert route(paths) == "work-harness"
    assert route(paths + ["docs/reviews/receipts.md"]) == "work-harness"
    assert route(paths, target="main") == route(paths, release=True) == "release"
    assert gate(paths) != "work-harness"
    for extra in ("Dockerfile", "compose.yaml", "packages/capstone-agent/uv.lock",
                  "packages/capstone-app/src/App.tsx", "tools/harness_verification/../extra.py",
                  "packages/capstone-agent/src/capstone_agent/domain_tool_grant.py"):
        assert route([*paths, extra]) != "work-harness"
    for required in ("WorkTrace.tla", "Reader.lean", "test_work_reference.py",
                     "test_thread_work_execution.py", "test_native_work.py",
                     "readerAdmission.test.ts", "test_intranet_incremental_build.py"):
        assert any(p.endswith("/" + required) for p in paths)
        assert route([p for p in paths if not p.endswith("/" + required)]) != "work-harness"
    new = (ROOT / "Makefile").read_text()
    old = new[:new.index(".PHONY: check-harness ")] + new[new.index("# Local edits require explicit"):]
    assert harness_makefile_addition(old, new)
    assert not harness_makefile_addition(old, new.replace("check-fast:", "extra:"))
    assert not harness_makefile_addition(old, new.replace("check-harness-lean:\n", "check-harness-lean:\nother:\n"))
    assert not harness_makefile_addition(old, new.replace("check-harness-lean:\n", "check-harness-lean:\n\tmake check-release\n"))


def test_work_harness_gate_requires_anchored_changes_and_exact_deployment_scope():
    from tools.ci_scope import WORK_HARNESS_FILES, classify as gate, work_harness_deployment_document

    paths = sorted(WORK_HARNESS_FILES)
    assert 'packages/capstone-agent/src/capstone_agent/resources/tool-composition.mjs' in paths
    assert 'packages/capstone-agent/tests/fixtures/tool-composition.test.mjs' in paths
    pool = 'packages/capstone-agent/src/capstone_agent/resources/model-request-pool.mjs'
    pool_tests = 'packages/capstone-agent/tests/fixtures/model-request-pool.test.mjs'
    assert {pool, pool_tests} <= set(paths)
    assert gate([p for p in paths if p != pool_tests]) != "work-harness"
    assert gate([pool, pool_tests]) != "work-harness"
    assert gate(paths) == "work-harness"
    assert gate(paths, target="main") == gate(paths, release=True) == "release"
    assert gate([p for p in paths if not p.endswith("test_native_work.py")]) != "work-harness"
    assert gate([p for p in paths if not p.endswith("test_reader_update.py")]) != "work-harness"
    owner = '     packages/capstone-agent/src/capstone_agent/native_work.py \\\n'
    new = owner + owner.replace("native_work", "reader_update")
    assert work_harness_deployment_document("deploy/general-pi.Dockerfile", owner, new)
    material = owner + owner.replace("native_work", "native_materials")
    assert work_harness_deployment_document("deploy/general-pi.Dockerfile", owner, material)
    series = material + owner.replace("native_work", "native_series")
    assert work_harness_deployment_document("deploy/general-pi.Dockerfile", material, series)
    report = series + owner.replace("native_work", "native_series_report")
    assert work_harness_deployment_document("deploy/general-pi.Dockerfile", series, report)
    assert not work_harness_deployment_document("deploy/general-pi.Dockerfile", series, report + "COPY . .")
    assert not work_harness_deployment_document("deploy/general-pi.Dockerfile", material, series + "COPY . .")
    assert gate([p for p in paths if not p.endswith("test_native_series.py")]) != "work-harness"
    assert not work_harness_deployment_document("deploy/general-pi.Dockerfile", owner, material + "COPY . .")
    assert not work_harness_deployment_document("deploy/general-pi.Dockerfile", owner, new + "COPY . .")
    assert gate([*paths, "compose.yaml"]) != "work-harness"
    assert gate([*paths, "compose.yaml"], work_harness_deployment=True) == "work-harness"
    assert gate([*paths, "deploy/launch_host_runtime.py"], work_harness_deployment=True) != "work-harness"
    assert gate([*paths, "packages/capstone-agent/src/capstone_agent/domain_tool_grant.py"]) != "work-harness"
    option = "      CAPSTONE_AUTONOMOUS_WORK: " + "$" + "{CAPSTONE_AUTONOMOUS_WORK:-0}\n"
    before = "      CAPSTONE_EXPERIMENTAL_LLM_POOL: " + "$" + "{CAPSTONE_EXPERIMENTAL_LLM_POOL:-0}\n"
    assert work_harness_deployment_document("compose.yaml", before, before + option)
    assert not work_harness_deployment_document("compose.yaml", before, before + option.replace(":-0", ":-1"))
    assert not work_harness_deployment_document("deploy/general-pi.Dockerfile", "", "COPY . .")
