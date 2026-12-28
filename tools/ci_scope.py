"""Choose a bounded development gate; unknown changes require product checks."""
from __future__ import annotations

import argparse
import ast
from copy import deepcopy
import json
from pathlib import Path, PurePosixPath
import re
from urllib.parse import unquote
import subprocess
import sys
import tomllib

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


DOC_FILES = {"README.md", "README.zh-CN.md", "AGENTS.md", "CLAUDE.md", "GEMINI.md",
             "deploy/intranet/README.md",
             "tools/render_project_overview.py"}
GOVERNANCE_FILES = {"tools/tests/test_ci_presentation_library.py",".github/workflows/verify.yml", "tools/ci_scope.py",
                    ".github/workflows/issue-automation.yml", "configs/development/issue-automation.json",
                    "configs/development/harness-references-gate.json", "tools/test_harness_references.sh",
                    "tools/tests/test_ci_scope.py", "tools/tests/test_ci_workbench_scope.py",
                    "tools/tests/test_verification_targets.py", "tools/tests/test_ci_gateway_controls.py",
                    "tools/tests/test_ci_gateway_bindings.py", "tools/tests/test_ci_execution_lifecycle.py"}

PRESENTATION_LIBRARY_ANCHOR = 'packages/capstone-agent/src/capstone_agent/presentation_templates.py'
PRESENTATION_LIBRARY_FILES = {
    'compose.yaml', 'deploy/general-pi.Dockerfile', 'configs/runtime/native-analysis.json',
    'tools/native_analysis_smoke.py', 'tools/native_presentation_library.py', 'tools/native_report.py',
    'tools/tests/test_presentation_library_render.py', 'tools/tests/test_native_presentation.py',
    'tools/tests/test_native_report.py',
} | {'packages/capstone-agent/src/capstone_agent/' + name + '.py' for name in (
    'presentation_templates', 'presentation_template_contract', 'presentation_template_http',
    'native_presentation_tasks', 'host_api', 'thread_service', 'general_pi_server',
    'native_task_context', 'failure_delivery', 'gateway_diagnostics', 'data_gateway_relay', 'delegated_runtime', 'native_product_roles', 'native_environment',
)} | {'packages/capstone-agent/src/capstone_agent/resources/' + name for name in (
    'general-sdk.mjs', 'presentation-templates.mjs',
)} | {'packages/capstone-agent/tests/' + name for name in (
    'test_presentation_templates.py', 'test_presentation_template_http.py',
    'test_native_presentation_tasks.py', 'test_presentation_task_relay.py',
    'test_native_skill_recovery.py', 'fixtures/presentation-templates.test.mjs',
    'test_gateway_diagnostics.py', 'test_general_pi_server.py', 'test_delegated_runtime.py',
    'test_presentation_delivery.py', 'test_native_environment.py',
    'test_pi_delegation.py',
    'fixtures/tool-composition.test.mjs',
)} | {'packages/capstone-app/src/' + name for name in (
    'CapstoneAssistantThread.tsx', 'CapstoneAssistantThread.test.tsx', 'ProcessCallTrace.tsx',
    'AppHeader.tsx', 'AppHeader.test.tsx', 'executionGraph.ts', 'executionGraph.test.ts', 'serviceBusCalls.ts', 'serviceBusCalls.test.ts', 'ServiceBusCallDetails.tsx',
)}


def presentation_library_paths(paths: list[str]) -> bool:
    return PRESENTATION_LIBRARY_ANCHOR in paths and all(
        path in PRESENTATION_LIBRARY_FILES or path in GOVERNANCE_FILES or path in DOC_FILES
        or _control_path(path) for path in paths)

# Assembly and native-runtime contracts have bounded cross-package gates.
# Authority protocols, solvers and unknown dependencies still require product.
FOUNDATION_FILES = {
    'packages/capability-agent-kernel/src/capability_agent/' + path
    for path in ('application/composition.py', 'application/profile.py',
                 'application/registry.py', 'application/native.py', 'application/runner.py',
                 'domain/__init__.py', 'domain/manifest.py', 'domain/profile.py', 'tools/catalog.py')
} | {
    'packages/pandapower-application/src/pandapower_application/application/composition.py',
    'packages/pandapower-application/src/pandapower_application/hosted.py',
    'packages/pandapower-application/src/pandapower_application/thread_model_diagram.py',
    'packages/pypsa-agent/src/pypsa_agent/thread_model_diagram.py',
    'packages/pypsa-agent/src/pypsa_agent/worker.py',
}

CONVERSATION_RUNTIME_FILES = {
    'deploy/general-pi.Dockerfile',
    'configs/runtime/general-pi/model-transport.json',
    'configs/runtime/general-pi/settings.json',
    'configs/runtime/workbench-llm-profiles.json',
    'packages/pi-capability-tools/src/research-tools.mjs',
    'packages/pi-capability-tools/src/research-context-window.mjs',
}
# These modules and their direct consumers are named in the conversation gate.
# Other backend edits must not inherit its smaller test set just because a
# resource file changed in the same PR.
CONVERSATION_BACKEND_MODULES = {'delegated_runtime', 'harness', 'thread_work', 'native_diagnosis', 'workbench_llm_profiles'}
CONVERSATION_BACKEND_TESTS = {'test_' + name for name in CONVERSATION_BACKEND_MODULES} | {
    'test_thread_http_api', 'test_enterprise_normal_chat', 'test_thread_work_execution',
    'test_thread_worker', 'test_attempt_research',
}
# The adaptive gate runs the full agent, Kernel and owning research Pack suites.
# These two ledger/channel modules are not an allowance for arbitrary Kernel code.
ADAPTIVE_KERNEL_FILES = {
    'packages/capability-agent-kernel/src/capability_agent/application/context_store.py',
    'packages/capability-agent-kernel/src/capability_agent/runtime/research_channel.py',
}
ADAPTIVE_BACKEND_MODULES = {
    'enterprise_application', 'intent_runtime', 'native_conversation', 'native_graph_context',
    'native_research_bridge', 'native_task_context', 'task_planning_policy',
}
ADAPTIVE_RESOURCE_FILES = {
    'packages/capstone-agent/src/capstone_agent/resources/' + name
    for name in ('enterprise-graph-runtime.mjs', 'general-sdk.mjs', 'graph-context-client.mjs',
                 'research-policy-catalog.json', 'task-planning-policy-1.6.md')
}
ADAPTIVE_PACK_ROOT = 'packages/enterprise-research-domain-pack/'


def adaptive_agent_paths(paths: list[str]) -> bool:
    """Accept only the registered adaptive stack and its fully tested consumers."""
    anchored = False
    for path in paths:
        location = PurePosixPath(path)
        if '..' in location.parts:
            return False
        if path in ADAPTIVE_KERNEL_FILES:
            anchored = True
        elif (location.parent == PurePosixPath('packages/capstone-agent/src/capstone_agent')
              and location.suffix == '.py' and location.stem in ADAPTIVE_BACKEND_MODULES):
            anchored = True
        elif (path == ADAPTIVE_PACK_ROOT + 'src/enterprise_research/__init__.py'
              or re.fullmatch(re.escape(ADAPTIVE_PACK_ROOT) + r'src/enterprise_research/resources/'
                              r'(?:versions/\d+\.\d+\.\d+/)?(?:system-policy|research-method|progress-guidance)\.md', path)):
            anchored = True
        elif path in ADAPTIVE_RESOURCE_FILES or path in DOC_FILES or path in GOVERNANCE_FILES:
            continue
        elif (location.parent == PurePosixPath('packages/capstone-agent/src/capstone_agent')
              and location.suffix == '.py' and location.stem in CONVERSATION_BACKEND_MODULES | {'general_pi_server'}):
            continue
        elif (path.startswith(('packages/capstone-agent/tests/', 'packages/capability-agent-kernel/tests/',
                               ADAPTIVE_PACK_ROOT + 'tests/')) and location.suffix == '.py'):
            continue
        elif ((location.parent == PurePosixPath('packages/capstone-agent/tests') and path.endswith('.test.mjs'))
              or path.startswith('packages/capstone-agent/tests/fixtures/') and location.suffix in {'.mjs', '.json'}):
            continue
        elif path.startswith('packages/capstone-app/src/') and (location.suffix in {'.ts', '.tsx', '.css'}
              or path.startswith('packages/capstone-app/src/fixtures/') and location.suffix == '.json'):
            continue
        elif path.startswith(('docs/', 'tools/project_overview/')):
            continue
        else:
            return False
    return anchored


RUNTIME_FILES = {
    'compose.yaml', 'deploy/local.env.example',
    'configs/runtime/data-gateway.json', 'scripts/verify_data_gateway_research.py',
    'packages/grid-simulator/src/grid_simulator/powermcp_sidecar.py',
}
RUNTIME_DEPENDENCIES = {'packages/capstone-agent/pyproject.toml'} | {
    f'packages/{package}/uv.lock' for package in ('capstone-agent', 'pandapower-application', 'pypsa-agent')
}
# MCP's additional transport/auth packages. Any other dependency change expands
# the gate, including a solver version changed only through a downstream lock.
MCP_PACKAGES = {'mcp', 'httpx-sse', 'sse-starlette', 'pydantic-settings',
                'python-multipart', 'pywin32', 'pyjwt'}

# This is an exact addition contract, not a general exemption for transport code.
# Changing any legacy method, timeout, origin, authentication or task semantics
# still requires product verification, even in a source-view PR.
SOURCE_CONTROL_METHODS = '''
    def grid_source_catalog(self):
        return self._call('GET', '/grid-sources', timeout=2, total_timeout=3)

    def grid_source_scopes(self):
        from .grid_source_topology import EXCHANGE_SECONDS
        return self._call('GET', '/grid-sources/data-gateway/scopes',
                          timeout=EXCHANGE_SECONDS + 2, total_timeout=EXCHANGE_SECONDS + 3)

    def grid_source_resolve_scope(self, document):
        from .grid_source_topology import EXCHANGE_SECONDS
        return self._call('POST', '/grid-sources/data-gateway/resolve-scope', document=document,
                          timeout=EXCHANGE_SECONDS + 2, total_timeout=EXCHANGE_SECONDS + 3)

    def grid_source_topology(self, document):
        from .grid_source_topology import EXCHANGE_SECONDS, checked_topology_request
        return self._call('POST', '/grid-sources/data-gateway/topology',
                          document=checked_topology_request(document),
                          timeout=EXCHANGE_SECONDS + 2, total_timeout=EXCHANGE_SECONDS + 3)
'''
SOURCE_ERROR_CODES = {'grid_source_unavailable', 'grid_source_request_invalid', 'grid_source_view_changed',
                      'grid_source_response_invalid', 'grid_source_observation_unavailable'}
SOURCE_BACKEND_MODULES = {'grid_source_topology', 'grid_source_http', 'host_api',
                          'general_pi_server', 'pi_delegation', 'delegated_runtime', 'data_gateway_relay', 'data_gateway_mcp',
                          # The gate runs all test_thread*.py and host consumers,
                          # including native model release and professional guards.
                          'thread_model_workspace', 'thread_service'}
SOURCE_BACKEND_TESTS = {'test_grid_source_topology', 'test_grid_source_http', 'test_general_pi_native',
    'test_general_pi_server', 'test_pi_delegation', 'test_host_api', 'test_thread_http_api',
    'test_thread_model_workspace', 'test_thread_application', 'test_data_gateway_mcp', 'test_data_gateway_relay',
    'test_network_policy_http', 'test_native_network_policy', 'test_delegated_runtime', 'test_graph_host_observation'}
SOURCE_FILES = {'configs/runtime/data-gateway.json', 'deploy/general-pi.Dockerfile',
               'packages/capstone-agent/src/capstone_agent/resources/general-context.mjs',
               'packages/capstone-agent/src/capstone_agent/resources/general-data-gateway.mjs',
               'packages/capstone-agent/tests/fixtures/data-gateway-research.test.mjs'}
SOURCE_ANCHORS = {'packages/capstone-agent/src/capstone_agent/grid_source_topology.py',
                  'packages/capstone-agent/src/capstone_agent/grid_source_http.py',
                  'packages/capstone-agent/src/capstone_agent/data_gateway_mcp.py',
                  'packages/capstone-agent/src/capstone_agent/data_gateway_relay.py'}


def source_transport_document(old: str, new: str) -> bool:
    """Admit only the exact source-control additions; compare all legacy AST."""
    expected = {node.name: ast.dump(node) for node in ast.parse(
        'class HttpGeneralPiExecutor:\n' + SOURCE_CONTROL_METHODS).body[0].body}

    def normalize(text):
        tree = ast.parse(text)
        classes = [node for node in tree.body if isinstance(node, ast.ClassDef)
                   and node.name == 'HttpGeneralPiExecutor']
        if len(classes) != 1:
            raise ValueError('transport class missing or duplicated')
        owner = classes[0]
        kept, seen = [], set()
        for node in owner.body:
            if isinstance(node, ast.FunctionDef) and node.name in expected:
                if node.name in seen or ast.dump(node) != expected[node.name]:
                    raise ValueError('unregistered source forwarding implementation')
                seen.add(node.name)
                continue
            if isinstance(node, ast.FunctionDef) and node.name == '_call':
                for assignment in ast.walk(node):
                    if (isinstance(assignment, ast.Assign) and len(assignment.targets) == 1
                            and isinstance(assignment.targets[0], ast.Name)
                            and assignment.targets[0].id == 'known' and isinstance(assignment.value, ast.Set)):
                        assignment.value.elts = [item for item in assignment.value.elts
                            if not (isinstance(item, ast.Constant) and item.value in SOURCE_ERROR_CODES)]
            kept.append(node)
        owner.body = kept
        return ast.dump(tree)
    try:
        return normalize(old) == normalize(new)
    except (SyntaxError, ValueError, TypeError):
        return False


def source_gateway_document(old: dict, new: dict) -> bool:
    """Admit the named read-only display/inventory additions; other edits widen."""
    additions = {'get_network_topology_view', 'discover_network_models'}
    values = []
    for document in (old, new):
        if not isinstance(document, dict) or not isinstance(document.get('allowed_tools'), list):
            return False
        value = deepcopy(document)
        tools = value['allowed_tools']
        if any(not isinstance(tool, str) for tool in tools) or len(set(tools)) != len(tools):
            return False
        value['allowed_tools'] = [tool for tool in tools if tool not in additions]
        values.append(value)
    return (values[0] == values[1]
            and all(old['allowed_tools'].count(tool) <= new['allowed_tools'].count(tool) for tool in additions))


def source_topology_diff(paths: list[str], base: str, head: str) -> bool:
    checks = {'packages/capstone-agent/src/capstone_agent/pi_delegation.py': source_transport_document,
              'configs/runtime/data-gateway.json': source_gateway_document}
    for path, check in checks.items():
        if path not in paths:
            continue
        try:
            old, new = [subprocess.check_output(['git', 'show', f'{revision}:{path}'], text=True)
                        for revision in (base, head)]
            if path.endswith('.json'):
                old, new = json.loads(old), json.loads(new)
            if not check(old, new):
                return False
        except (subprocess.CalledProcessError, ValueError, TypeError, OSError):
            return False
    return True


def source_topology_paths(paths: list[str]) -> bool:
    if not set(paths) & SOURCE_ANCHORS:
        return False
    for path in paths:
        location = PurePosixPath(path)
        if '..' in location.parts:
            return False
        if path in SOURCE_FILES or path in DOC_FILES or path in GOVERNANCE_FILES:
            continue
        if path.startswith(('docs/', 'tools/project_overview/')):
            continue
        if (location.parent == PurePosixPath('packages/capstone-agent/src/capstone_agent')
                and location.suffix == '.py' and location.stem in SOURCE_BACKEND_MODULES):
            continue
        if (location.parent == PurePosixPath('packages/capstone-agent/tests')
                and location.suffix == '.py' and location.stem in SOURCE_BACKEND_TESTS):
            continue
        if path.startswith('packages/capstone-app/src/') and (location.suffix in {'.ts', '.tsx', '.css'}
                or path.startswith('packages/capstone-app/src/fixtures/') and location.suffix == '.json'):
            continue
        return False
    return True


def runtime_dependency_document(path: str, old: dict, new: dict) -> bool:
    if path not in RUNTIME_DEPENDENCIES:
        return False

    def without_mcp(document):
        value = deepcopy(document)
        if path.endswith('pyproject.toml'):
            project = value.get('project', {})
            project['dependencies'] = [entry for entry in project.get('dependencies', [])
                                       if not re.match(r'^mcp(?:[<>=!~;\[]|$)', entry)]
        else:
            packages = []
            for package in value.get('package', []):
                if package.get('name') in MCP_PACKAGES:
                    continue
                if package.get('name') == 'capstone-agent':
                    for owner, key in ((package, 'dependencies'),
                                       (package.get('metadata', {}), 'requires-dist')):
                        if key in owner:
                            owner[key] = [item for item in owner[key] if item.get('name') != 'mcp']
                packages.append(package)
            value['package'] = packages
        return value

    return without_mcp(old) == without_mcp(new)


def runtime_dependency_diff(paths: list[str], base: str, head: str) -> bool:
    changed = set(paths) & RUNTIME_DEPENDENCIES
    if not changed:
        return False
    for path in changed:
        try:
            old, new = [tomllib.loads(subprocess.check_output(
                ['git', 'show', f'{revision}:{path}'], text=True)) for revision in (base, head)]
        except (subprocess.CalledProcessError, tomllib.TOMLDecodeError):
            return False
        if not runtime_dependency_document(path, old, new):
            return False
    return True


def _scoped_gate(paths: list[str], *, target: str = "dev", release: bool = False,
             runtime_dependencies: bool = False, source_topology: bool = False) -> str:
    if target == "main" or release:
        return "release"
    if not paths:
        return "product"
    if source_topology and source_topology_paths(paths):
        return 'source-topology'
    if adaptive_agent_paths(paths):
        return 'adaptive-agent'
    governance = False
    shared_agent = False
    foundation = False
    native_runtime = False
    conversation_runtime = False
    uncovered_backend = False
    for path in paths:
        if ".." in PurePosixPath(path).parts:
            return "product"
        if path.startswith("packages/capstone-agent/src/capstone_agent/") and (
                PurePosixPath(path).name in {"kernel_pi_session.py", "pi_delegation.py"}):
            return "product"
        if (path in CONVERSATION_RUNTIME_FILES
                or (path.startswith('packages/capstone-agent/src/capstone_agent/') and path.endswith('.py')
                    and PurePosixPath(path).name.startswith('general_pi_'))
                or (PurePosixPath(path).parent == PurePosixPath('packages/capstone-agent/tests')
                    and path.endswith('.test.mjs'))
                or (path.startswith(('packages/capstone-agent/src/capstone_agent/resources/',
                                     'packages/capstone-agent/tests/fixtures/'))
                    and path.endswith(('.mjs', '.json')))):
            conversation_runtime = True
        elif path in RUNTIME_FILES or (runtime_dependencies and path in RUNTIME_DEPENDENCIES):
            native_runtime = True
        elif path in FOUNDATION_FILES or (
                path.startswith('packages/capability-agent-kernel/tests/') and path.endswith('.py')):
            foundation = True
        elif path in GOVERNANCE_FILES or path.startswith("tools/issue_automation/") or (
                path.startswith("tools/tests/test_issue_automation") and path.endswith(".py")):
            governance = True
        elif path.endswith(".py") and path.startswith((
                "packages/capstone-agent/src/capstone_agent/",
                "packages/capstone-agent/tests/")):
            shared_agent = True
            name=PurePosixPath(path).stem
            covered=(name in CONVERSATION_BACKEND_MODULES if path.startswith('packages/capstone-agent/src/')
                     else name in CONVERSATION_BACKEND_TESTS or name.startswith('test_general_pi_'))
            uncovered_backend = uncovered_backend or not covered
        elif path.startswith("packages/capstone-app/src/") and (path.endswith((
                ".ts", ".tsx", ".css")) or path.startswith("packages/capstone-app/src/fixtures/") and path.endswith('.json')):
            shared_agent = True
        elif path not in DOC_FILES and not path.startswith(("docs/", "tools/project_overview/")):
            return "product"
    if native_runtime or foundation and conversation_runtime:
        return 'native-runtime'
    if conversation_runtime:
        if uncovered_backend:
            return 'product'
        return 'conversation-runtime'
    if foundation:
        return 'foundation'
    if shared_agent:
        return "shared-agent"
    return "governance" if governance else "docs"


def _app_path(path: str) -> bool:
    location = PurePosixPath(path)
    if path.startswith('packages/capstone-app/public/') and location.name.startswith('LICENSE'):
        return True
    return (path.startswith(('packages/capstone-app/src/', 'packages/capstone-app/public/'))
            and location.suffix in {'.ts', '.tsx', '.css', '.json', '.svg', '.png', '.html', '.woff2'}
            or path in {'packages/capstone-app/' + name for name in
                        ('package.json', 'package-lock.json', 'pnpm-lock.yaml', 'vite.config.ts', 'tsconfig.json',
                         'tsconfig.app.json', 'tsconfig.node.json', 'index.html', '.gitignore',
                         'copilot-package.json', 'copilot-style.d.ts', 'tsconfig.copilot.json',
                         'vite.copilot.config.ts', 'scripts/verify-copilot-package.mjs')})


def _control_path(path: str) -> bool:
    return (path in DOC_FILES | GOVERNANCE_FILES or path.startswith(('docs/', 'tools/project_overview/'))
            or path.startswith('.superpowers/sdd/') and path.endswith('.md'))


def _workbench_path(path: str) -> bool:
    # Full owning suites cover new modules too. Authority bridges, dependency
    # manifests and unrelated Kernel changes deliberately remain outside.
    if path.endswith('/kernel_pi_session.py'):
        return False
    location = PurePosixPath(path)
    if _app_path(path) or _control_path(path):
        return True
    if path.startswith(('packages/capstone-agent/src/capstone_agent/',
                        'packages/capstone-agent/tests/',
                        'packages/enterprise-research-domain-pack/src/',
                        'packages/enterprise-research-domain-pack/tests/',
                        'packages/pi-capability-tools/src/', 'packages/pi-capability-tools/test/')):
        return location.suffix in {'.py', '.mjs', '.json', '.md'}
    if path.startswith('packages/capability-agent-kernel/tests/'):
        return location.suffix == '.py'
    return path in ADAPTIVE_KERNEL_FILES | {
        'packages/capability-agent-kernel/src/capability_agent/runtime/step_events.py',
        'compose.yaml', 'deploy/local.env.example', 'deploy/general-pi.Dockerfile',
        'deploy/launch_host_runtime.py', 'configs/runtime/data-gateway.json',
        'configs/runtime/workbench-llm-profiles.json',
        'configs/runtime/general-pi/model-transport.json', 'tools/native_report.py',
        'tools/native_analysis_smoke.py', 'tools/tests/test_host_runtime_contract.py',
        'tools/tests/test_image_layer_order.py', 'tools/tests/test_native_presentation.py',
        'tools/tests/test_native_report.py',
    }


def gateway_deployment_document(path: str, old: str, new: str) -> bool:
    if path == 'compose.yaml':
        anchor = '      CAPSTONE_DATA_GATEWAY_CONNECTION_FILE: ${CAPSTONE_DATA_GATEWAY_CONNECTION_FILE:-}\n'
        additions = ['      CAPSTONE_GATEWAY_LOOPBACK_HOST: ${CAPSTONE_GATEWAY_LOOPBACK_HOST:-host.docker.internal}\n']
    elif path == 'deploy/general-pi.Dockerfile':
        anchor = 'COPY packages/capstone-agent/src/capstone_agent/data_gateway_relay.py capstone_agent/data_gateway_relay.py\n'
        additions = ['COPY packages/capstone-agent/src/capstone_agent/' + name + '.py capstone_agent/' + name + '.py\n'
                     for name in ('gateway_connections', 'gateway_connections_runtime')]
    else:
        return False
    def normalize(text):
        if text.count(anchor) != 1:
            raise ValueError('missing deployment anchor')
        block = anchor
        for line in additions:
            if text.count(line) > 1:
                raise ValueError('duplicate deployment entry')
            if line in text:
                block += line
        if block not in text:
            raise ValueError('gateway additions outside registered location')
        return text.replace(block, anchor, 1)
    try:
        return normalize(old) == normalize(new)
    except ValueError:
        return False


def gateway_deployment_diff(paths: list[str], base: str, head: str) -> bool:
    for path in set(paths) & {'compose.yaml', 'deploy/general-pi.Dockerfile'}:
        try:
            old, new = [subprocess.check_output(['git', 'show', f'{revision}:{path}'], text=True)
                        for revision in (base, head)]
            if not gateway_deployment_document(path, old, new):
                return False
        except (subprocess.CalledProcessError, OSError):
            return False
    return True


def gateway_controls_paths(paths: list[str], *, deployment: bool = False) -> bool:
    """Bound gateway administration to its own modules and direct host consumers."""
    modules = {'gateway_connections', 'gateway_connections_http', 'gateway_connections_runtime'}
    source = 'packages/capstone-agent/src/capstone_agent/'
    if not any(path == source + name + '.py' for name in modules for path in paths):
        return False
    sources = {source + name + '.py' for name in modules | {'general_pi_server', 'host_api', 'pi_delegation'}}
    tests = {'packages/capstone-agent/tests/test_' + name + '.py' for name in modules | {
        'general_pi_server', 'general_pi_native', 'pi_delegation', 'host_api',
        'thread_http_api', 'network_policy_http', 'native_network_policy'}}
    deployments = {'compose.yaml', 'deploy/general-pi.Dockerfile'} if deployment else set()
    tests |= {'tools/tests/test_host_runtime_contract.py', 'tools/tests/test_image_layer_order.py'}
    return all(_app_path(path) or _control_path(path) or path in sources | tests | deployments
               for path in paths)


GATEWAY_BINDING_MODULES = {
    'data_gateway_views', 'data_gateway_relay', 'data_gateway_mcp',
    'grid_source_topology', 'grid_source_http', 'grid_electrical_view',
    'general_pi_server', 'pi_delegation', 'delegated_runtime',
    'native_tool_diagnostics',
}
GATEWAY_BINDING_RESOURCES = {
    'gateway-tool-use', 'general-tool-discovery', 'tool-composition',
}

EXECUTION_LIFECYCLE_ANCHOR = 'packages/capability-agent-kernel/src/capability_agent/runtime/execution_queue.py'
EXECUTION_LIFECYCLE_FILES = {EXECUTION_LIFECYCLE_ANCHOR,
    'configs/runtime/application-capacity.json',
    'packages/capstone-agent/src/capstone_agent/resources/application-capacity.json',
    'packages/capstone-agent/tests/test_application_capacity.py',
    'packages/capstone-agent/tests/test_relay_backpressure.py',
    'packages/capability-agent-kernel/tests/runtime/test_execution_queue.py',
    'packages/pandapower-application/src/pandapower_application/domain_tools.py',
    'packages/pandapower-application/tests/test_domain_execution_lifecycle.py',
    'packages/pandapower-domain-pack/src/pandapower_domain/execution.py',
    'packages/pandapower-domain-pack/tests/test_execution.py',
    'packages/capstone-agent/tests/application-tool-dispatch.test.mjs',
    '.github/workflows/verify.yml', 'tools/ci_scope.py',
    'tools/tests/test_ci_execution_lifecycle.py', 'tools/tests/test_ci_gateway_bindings.py',
    'tools/tests/test_execution_lifecycle_packaging.py',
    'tools/tests/test_host_runtime_contract.py', 'tools/tests/test_image_layer_order.py',
} | {'packages/capstone-agent/src/capstone_agent/' + name + '.py'
     for name in GATEWAY_BINDING_MODULES | {'native_graph_events', 'tool_execution_receipt'}} | {
    'packages/capstone-agent/tests/test_' + name + '.py'
    for name in GATEWAY_BINDING_MODULES | {'tool_execution_receipt', 'graph_host_observation', 'gateway_progressive', 'progress'}
} | {'packages/capstone-agent/src/capstone_agent/resources/' + name for name in (
    'gateway-tool-use.mjs', 'general-tool-discovery.mjs', 'tool-composition.mjs',
    'general-data-gateway.mjs', 'general-sdk.mjs', 'general-domain-tools.mjs', 'tool-composition-policy.json',
    'tool-call-scheduler.mjs', 'delegation-tool.mjs', 'llm-call-tools.mjs')
} | {'packages/capstone-agent/tests/fixtures/' + name + '.test.mjs' for name in (
    'gateway-tool-use', 'tool-discovery', 'tool-composition', 'data-gateway-research', 'general-sdk-graph')
} | {'packages/capstone-app/src/' + name for name in (
    'CapstoneAssistantThread.tsx', 'CapstoneAssistantThread.test.tsx',
    'ExecutionGraphProcess.tsx', 'ExecutionGraphProcess.test.tsx',
    'ProcessCallTrace.tsx', 'ProcessCallTrace.test.tsx', 'executionGraph.ts', 'executionGraph.test.ts',
    'processCallTrace.css', 'toolExecutionReceipt.ts', 'toolExecutionReceipt.test.ts', 'toolExecutionReceipt.fixture.ts',
    'electricalModelView.ts', 'electricalModelView.test.ts')
} | {'docs/status/' + name for name in (
    'CURRENT-STATE.md', 'INDEX.md', 'JOURNAL.md', 'PROJECT-OVERVIEW.html', 'VERSION-CONTROL.md', 'RESUME-NEXT-SESSION.md')
} | {'docs/' + name for name in (
    'superpowers/specs/2026-10-07-capstone-core-evolution-discussion.md',
    'superpowers/plans/2026-10-16-enterprise-unified-execution.md',
    'reports/2026-11-07-capstone-progressive-gateway-v1.md',
    'reports/2026-11-07-gateway-progressive-disclosure-proposal.md',
    'reports/2026-11-08-tool-execution-lifecycle.md',
    'superpowers/plans/2026-11-07-gateway-contract-context-reuse.md',
    'superpowers/plans/2026-11-07-progressive-gateway-v1.md',
    'superpowers/plans/2026-11-08-tool-execution-lifecycle.md',
    'superpowers/specs/2026-11-07-gateway-contract-context-reuse-design.md',
    'superpowers/specs/2026-11-08-tool-execution-lifecycle-design.md')}


EXECUTION_LIFECYCLE_FILES |= {
    'README.md', 'README.zh-CN.md', 'configs/runtime/agent-resources.json',
    'packages/capstone-agent/src/capstone_agent/skill_activity.py',
    'packages/capstone-agent/src/capstone_agent/progress.py',
    'packages/capstone-agent/src/capstone_agent/resources/investigation-skills.mjs',
    'packages/capstone-agent/tests/test_investigation_skills.py',
    'packages/capstone-agent/tests/fixtures/investigation-skills.test.mjs',
    'packages/capstone-app/src/skillActivity.test.tsx',
    'packages/capstone-app/src/processTiming.ts',
    'packages/capstone-app/src/processTiming.test.ts',
    'docs/superpowers/specs/2026-11-08-investigation-skills-design.md',
    'docs/superpowers/plans/2026-11-08-investigation-skills.md',
    'docs/reports/2026-11-08-investigation-skills.md',
} | {'configs/runtime/general-pi/skills/' + name + '/SKILL.md' for name in (
    'brainstorming', 'task-planning-and-tracking', 'systematic-debugging',
    'verification-before-completion', 'data-investigation', 'data-quality-and-comparability')}


def execution_lifecycle_paths(paths: list[str], *, deployment: bool = False) -> bool:
    manifest = Path(__file__).resolve().parents[1] / 'configs/development/investigation-closeout-gate.json'
    joint = json.loads(manifest.read_text())['groups'] if manifest.exists() else {}
    covered = {path for group in joint.values() for path in group['paths'] if group.get('command')}
    allowed = EXECUTION_LIFECYCLE_FILES | covered | {
        'configs/development/investigation-closeout-gate.json', 'tools/check_investigation_closeout.py',
    } | ({'compose.yaml', 'deploy/general-pi.Dockerfile'} if deployment else set())
    return EXECUTION_LIFECYCLE_ANCHOR in paths and all(path in allowed for path in paths)


def execution_lifecycle_deployment_document(path: str, old: str, new: str) -> bool:
    """Permit only the tested scheduler staging and worker receipt-volume binding."""
    if path == 'deploy/general-pi.Dockerfile':
        # The grouped recipe also stages frozen skill scope and report readers.
        # Admit only this reviewed transition, not arbitrary COPY regrouping.
        # Source-path classification and consumer gates remain independent.
        from hashlib import sha256
        reviewed = (
            '09ed804e47b5f246f6cc3b5a532b6ccb0eceb5f8d1a7b311d2918d6e83cbcbb7',
            '094341dd6feb9b66cb3b7f20342dd8e0bed64567ef1a5d42fada74473e3b86cf',
        )
        if (sha256(old.encode()).hexdigest(), sha256(new.encode()).hexdigest()) == reviewed:
            return True
    if path == 'compose.yaml':
        anchor = '      CAPSTONE_THREAD_FAMILY: pandapower\n    command: [worker]'
        replacement = '      CAPSTONE_THREAD_FAMILY: pandapower\n      CAPSTONE_DOMAIN_EXECUTION_RECEIPTS_ROOT: /app/runs/domain-control\n    command: [worker]'
    elif path == 'deploy/general-pi.Dockerfile':
        source = 'packages/capstone-agent/src/capstone_agent/'
        # Only the named skill modules and the SDK import smoke may accompany
        # the existing owner staging; other Docker changes still fail closed.
        new = new.replace(
            f'COPY {source}general_pi_server.py {source}skill_activity.py capstone_agent/\n',
            f'COPY {source}general_pi_server.py capstone_agent/general_pi_server.py\n', 1)
        new = new.replace(
            f'{source}resources/managed-resource-tools.mjs {source}resources/investigation-skills.mjs capstone_agent/resources/',
            f'{source}resources/managed-resource-tools.mjs capstone_agent/resources/', 1)
        new = new.replace('await import("./capstone_agent/resources/general-sdk.mjs"); ', '', 1)
        anchor = ''.join(f'COPY {source}{name}.py capstone_agent/{name}.py\n' for name in (
            '__init__', 'runtime_resources', 'resource_installation'))
        replacement = ('COPY ' + source + '__init__.py \\\n'
            '     ' + source + 'tool_execution_receipt.py \\\n'
            '     ' + source + 'runtime_resources.py \\\n'
            '     ' + source + 'resource_installation.py capstone_agent/\n'
            '# Stage only the stdlib-only Kernel primitive. Namespace packages avoid loading\n'
            '# unrelated Kernel public exports into the isolated native host.\n'
            'COPY packages/capability-agent-kernel/src/capability_agent/runtime/execution_queue.py capability_agent/runtime/execution_queue.py\n')
    else:
        return False
    return old.count(anchor) == 1 and new == old.replace(anchor, replacement, 1)


def execution_lifecycle_deployment_diff(paths: list[str], base: str, head: str) -> bool:
    for path in ('compose.yaml', 'deploy/general-pi.Dockerfile'):
        if path not in paths:
            continue
        try:
            old, new = [subprocess.check_output(['git', 'show', f'{revision}:{path}'], text=True)
                        for revision in (base, head)]
            if not execution_lifecycle_deployment_document(path, old, new):
                return False
        except (subprocess.CalledProcessError, OSError):
            return False
    return True


def gateway_bindings_deployment_document(old: str, new: str) -> bool:
    """Only the new view adapter COPY may change in this development route."""
    addition = ('COPY packages/capstone-agent/src/capstone_agent/data_gateway_views.py '
                'capstone_agent/data_gateway_views.py\n')
    return (old.count(addition) <= new.count(addition) <= 1
            and old.replace(addition, '') == new.replace(addition, ''))


def gateway_bindings_deployment_diff(paths: list[str], base: str, head: str) -> bool:
    path = 'deploy/general-pi.Dockerfile'
    if path not in paths:
        return True
    try:
        old, new = [subprocess.check_output(['git', 'show', f'{revision}:{path}'], text=True)
                    for revision in (base, head)]
        return gateway_bindings_deployment_document(old, new)
    except (subprocess.CalledProcessError, OSError):
        return False


def gateway_bindings_startup_document(old: str, new: str) -> bool:
    """Admit only the catalog entry binding at the existing discovery call."""
    anchor = ('  return createToolDiscovery({tools:createDataGatewayTools(config),'
              'publications:config.dataGateway.catalog.tools,\n')
    addition = '    initialNames:config.dataGateway.catalog.entry_tools??[],\n'
    return (old.count(anchor) == new.count(anchor) == 1
            and old.count(addition) == 0 and new.count(addition) == 1
            and anchor + addition in new
            and old == new.replace(addition, '', 1))


def gateway_bindings_startup_diff(paths: list[str], base: str, head: str) -> bool:
    path = 'packages/capstone-agent/src/capstone_agent/resources/general-sdk.mjs'
    if path not in paths:
        return False
    try:
        old, new = [subprocess.check_output(['git', 'show', f'{revision}:{path}'], text=True)
                    for revision in (base, head)]
        return gateway_bindings_startup_document(old, new)
    except (subprocess.CalledProcessError, OSError):
        return False


def gateway_slice_discovery_document(old: str, new: str) -> bool:
    """Admit only the catalog verifiedViewSummary binding in createApplicationToolDiscovery."""
    anchor = ('    initialNames:gateway?.catalog.entry_tools??[],'
              'detailedGuidance:config.thinInitialContext!==true||!config.gatewayGuide,\n')
    addition = '    verifiedViewSummary:gateway?.catalog.verified_view_summary,\n'
    return (old.count(anchor) == new.count(anchor) == 1
            and old.count(addition) == 0 and new.count(addition) == 1
            and anchor + addition in new
            and old == new.replace(addition, '', 1))


def gateway_slice_discovery_diff(paths: list[str], base: str, head: str) -> bool:
    path = 'packages/capstone-agent/src/capstone_agent/resources/general-sdk.mjs'
    if path not in paths:
        return False
    try:
        old, new = [subprocess.check_output(['git', 'show', f'{revision}:{path}'], text=True)
                    for revision in (base, head)]
        return gateway_slice_discovery_document(old, new)
    except (subprocess.CalledProcessError, OSError):
        return False


WORK_HARNESS_SOURCES = {
    'packages/capstone-agent/src/capstone_agent/native_work.py',
    'packages/capstone-agent/src/capstone_agent/native_materials.py',
    'packages/capstone-agent/src/capstone_agent/native_series.py',
    'packages/capstone-agent/src/capstone_agent/native_series_report.py',
    'packages/capstone-agent/src/capstone_agent/reader_update.py',
    'packages/capstone-agent/src/capstone_agent/resources/native-work.mjs',
}
WORK_HARNESS_FILES = WORK_HARNESS_SOURCES | {
    'tools/tests/test_native_series.py',
    *(f'packages/capability-agent-kernel/src/capability_agent/runtime/work_{name}.py'
      for name in ('graph', 'runtime', 'journal')),
    *(f'packages/capstone-agent/src/capstone_agent/{name}' for name in (
        'general_pi_server.py', 'general_pi_executor.py', 'general_pi_storage.py', 'data_gateway_relay.py',
        'delegated_runtime.py', 'conversation_entry.py', 'turn_policy.py', 'instance_access.py',
        'stream_progress.py', 'gateway_metadata.py', 'internal_http.py', 'thread_gateway_calls.py',
        'resources/general-sdk.mjs', 'resources/general-context.mjs', 'resources/tool-composition.mjs',
        'resources/model-request-pool.mjs')),
    'packages/capstone-agent/tests/fixtures/model-request-pool.test.mjs',
    'packages/capstone-agent/tests/fixtures/tool-composition.test.mjs',
    'packages/capability-agent-kernel/tests/runtime/test_work_runtime.py',
    'packages/capstone-agent/tests/test_native_work.py', 'packages/capstone-agent/tests/test_general_pi_server.py',
    'packages/capstone-agent/tests/test_reader_update.py',
    'tools/tests/test_host_runtime_contract.py',
}


# A coordinated change across the instruction, session and publication boundaries.
# Other Kernel, product, application or dependency paths keep the product gate.
CHAIN_FILES = {
    '.github/workflows/verify.yml', 'AGENTS.md', 'Makefile', 'deploy/general-pi.Dockerfile',
    'deploy/intranet/README.md', 'deploy/intranet/incremental_build.py', 'tools/ci_scope.py',
    'tools/tests/test_ci_scope.py', 'tools/tests/test_image_layer_order.py',
    'tools/tests/test_intranet_incremental_build.py', 'tools/tests/test_native_series.py',
    *('packages/capability-agent-kernel/src/capability_agent/' + name for name in (
        'application/answer_format.py', 'runtime/acceptance_policy.py', 'runtime/reference_policy.py',
        'runtime/scheduling_policy.py', 'runtime/work_acceptance.py', 'runtime/work_contract.py',
        'runtime/work_graph.py', 'runtime/work_journal.py', 'runtime/work_reference.py',
        'runtime/work_runtime.py',
    )),
    *('packages/capability-agent-kernel/tests/' + name for name in (
        'application/test_answer_format.py', 'runtime/test_work_acceptance.py', 'runtime/test_work_lifecycle.py',
        'runtime/test_work_reference.py', 'runtime/test_work_runtime.py',
    )),
    *('packages/capstone-agent/src/capstone_agent/' + name for name in (
        'alignment_memory.py', 'answer_core_summary.py', 'answer_layout.py', 'answer_presentation.py',
        'conversation_entry.py', 'delegated_runtime.py', 'failure_delivery.py', 'gateway_connections.py',
        'gateway_metadata.py', 'general_pi_executor.py', 'general_pi_server.py', 'harness.py', 'host_api.py',
        'instance_access.py', 'instruction_queue.py', 'internal_http.py', 'native_materials.py',
        'native_owner_recovery.py', 'native_series.py', 'native_series_report.py', 'native_task_context.py',
        'native_work.py', 'pi_delegation.py', 'reader_admission.py', 'reader_handoff.py', 'reader_notation.py',
        'reader_policy.py', 'resources/general-context.mjs', 'resources/general-sdk.mjs',
        'resources/native-work.mjs', 'resources/resource-reference-tools.mjs', 'session_control.py',
        'session_verification.py', 'stream_progress.py', 'thread_gateway.py', 'thread_gateway_calls.py',
        'thread_input.py', 'thread_management.py', 'thread_materials.py', 'thread_service.py',
        'thread_work.py', 'turn_policy.py', 'work_selection.py',
    )),
    *('packages/capstone-agent/tests/' + name for name in (
        'fixtures/tool-discovery.test.mjs', 'general-sdk-capacity.test.mjs', 'test_answer_layout.py',
        'test_answer_publication.py', 'test_attempt_failure_delivery.py', 'test_gateway_connections.py',
        'test_general_pi_server.py', 'test_instruction_queue.py', 'test_main_chain_context.py',
        'test_native_work.py', 'test_reader_handoff.py', 'test_thread_gateway.py', 'test_thread_gateway_http.py',
        'test_thread_management.py', 'test_thread_postgres.py', 'test_thread_work_execution.py',
        'test_work_progress.py', 'test_work_selection.py',
    )),
    *('packages/capstone-app/src/' + name for name in (
        'CapstoneAssistantThread.test.tsx', 'CapstoneAssistantThread.tsx', 'InstructionMarkers.test.ts',
        'InstructionMarkers.tsx', 'MarkdownContent.test.tsx', 'MarkdownContent.tsx', 'ThreadCommandMenu.tsx',
        'ThreadWorkAdapter.tsx', 'ThreadWorkExecution.test.tsx', 'processModelRequests.test.ts',
        'processModelRequests.ts', 'progressPolicy.generated.json', 'readerAdmission.test.ts',
        'readerAdmission.ts', 'readerPolicy.generated.json', 'styles-light.css', 'threadWorkProtocol.test.ts',
        'threadWorkProtocol.ts',
    )),
    *('tools/harness_verification/' + name for name in (
        'Acceptance.lean', 'Claim.cfg', 'Claim.tla', 'Control.lean', 'Conversation.cfg', 'Conversation.tla',
        'Delivery.cfg', 'Delivery.tla', 'EventBuffer.cfg', 'EventBuffer.tla', 'HANDOFF.md', 'Harness.cfg',
        'Harness.tla', 'README.md', 'Reader.lean', 'ReaderDelivery.lean', 'Reference.lean', 'Refresh.cfg',
        'Refresh.tla', 'ResearchRecovery.lean', 'ResearchRetry.cfg', 'ResearchRetry.tla', 'Session.cfg',
        'Session.tla', 'Turn.cfg', 'Turn.lean', 'Turn.tla', 'WorkTrace.tla', 'acceptance_check.py',
        'check.py', 'ci_toolchain.sh', 'claim_replay.py', 'delivery_replay.py', 'event_replay.py',
        'gateway_queries.json', 'gateway_replay.py', 'gateway_search.mjs', 'handoff_agreement.py',
        'lean_check.py', 'reader_cases.json', 'reader_check.py', 'reader_delivery_check.py',
        'reference_check.py', 'refresh_replay.py', 'replay.py', 'research_check.py', 'research_replay.mjs',
        'session_replay.py', 'trace_check.py', 'trace_goal.py', 'trace_progress.py', 'trace_replay.py',
        'turn_check.py', 'turn_replay.py',
    )),
    *('tools/reasoning_chain/' + name for name in (
        'README.md', 'audit.py', 'experiment.py', 'session.py', 'test_audit.py', 'test_experiment.py',
        'test_session.py', 'test_timing.py', 'timing.py',
    )),
}
CHAIN_REQUIRED = {
    'tools/harness_verification/WorkTrace.tla', 'tools/harness_verification/Reader.lean',
    'tools/harness_verification/trace_check.py',
    'packages/capability-agent-kernel/src/capability_agent/runtime/work_runtime.py',
    'packages/capability-agent-kernel/tests/runtime/test_work_reference.py',
    'packages/capstone-agent/src/capstone_agent/native_work.py',
    'packages/capstone-agent/tests/test_native_work.py',
    'packages/capstone-agent/tests/test_reader_handoff.py',
    'packages/capstone-agent/tests/test_thread_work_execution.py',
    'packages/capstone-app/src/readerAdmission.test.ts',
    'packages/capstone-app/src/MarkdownContent.test.tsx',
    'tools/tests/test_intranet_incremental_build.py', 'tools/tests/test_ci_scope.py',
}


def harness_makefile_addition(old: str, new: str) -> bool:
    """Limit the Makefile change to the local harness checks. Keep all other targets intact."""
    start = '.PHONY: check-harness check-harness-lean check-harness-handoff check-harness-formal\n'
    end = '# Local edits require explicit'
    prefix, marker, rest = new.partition(start)
    block, last, suffix = rest.partition(end)
    if not marker or not last or old != prefix + last + suffix:
        return False
    rules = [line for line in block.splitlines() if line and not line.startswith('\t')]
    if rules != ['TLA2TOOLS_JAR ?= runs/verification/tla2tools.jar', 'check-harness-lean:',
                 'check-harness-handoff:', 'check-harness-formal: check-harness-lean',
                 'check-harness: check-harness-formal']:
        return False
    return all(line.lstrip().startswith(('uv run --project packages/', 'OPENBLAS_NUM_THREADS=1 ',
                                          'node --test packages/', 'npm test --prefix packages/',
                                          'packages/cap', 'tools/tests/', 'src/'))
               for line in block.splitlines() if line.startswith('\t'))


def execution_chain_diff(paths: list[str], base: str, head: str) -> bool:
    if not CHAIN_REQUIRED.issubset(paths):
        return False
    from deploy.intranet.incremental_build import native_source_copy_update
    for path, validator in [('Makefile', harness_makefile_addition),
                            ('deploy/general-pi.Dockerfile', native_source_copy_update)]:
        if path in paths:
            try:
                old, new = [subprocess.check_output(['git', 'show', f'{rev}:{path}'], text=True)
                            for rev in (base, head)]
            except (subprocess.CalledProcessError, OSError):
                return False
            if not validator(old, new):
                return False
    return True


def work_harness_deployment_document(path: str, old: str, new: str) -> bool:
    """Only the opt-in variable and grouped native runtime copies belong here."""
    if path == 'compose.yaml':
        setting = '      CAPSTONE_AUTONOMOUS_WORK: ${CAPSTONE_AUTONOMOUS_WORK:-0}\n'
        anchor = '      CAPSTONE_EXPERIMENTAL_LLM_POOL: ${CAPSTONE_EXPERIMENTAL_LLM_POOL:-0}\n'
        return old.count(anchor) == 1 and 'CAPSTONE_AUTONOMOUS_WORK' not in old and new == old.replace(anchor, anchor + setting)
    if path != 'deploy/general-pi.Dockerfile':
        return False
    reader = '     packages/capstone-agent/src/capstone_agent/reader_update.py \\\n'
    owner = reader.replace('reader_update.py', 'native_work.py')
    material = reader.replace('reader_update.py', 'native_materials.py')
    series = reader.replace('reader_update.py', 'native_series.py')
    report = reader.replace('reader_update.py', 'native_series_report.py')
    if old.count(series) == 1 and report not in old and new == old.replace(series, series + report):
        return True
    if old.count(material) == 1 and series not in old and new == old.replace(material, material + series):
        return True
    if old.count(owner) == 1 and material not in old and new == old.replace(owner, owner + material):
        return True
    if old.count(owner) == 1 and reader not in old and new == old.replace(owner, owner + reader):
        return True
    base = 'packages/capability-agent-kernel/src/capability_agent/runtime/'
    execution = f'COPY {base}execution_queue.py capability_agent/runtime/execution_queue.py\n'
    copies = (' \\\n     '.join(['COPY ' + base + 'execution_queue.py',
              *(base + 'work_' + name + '.py' for name in ('graph', 'journal', 'runtime')),
              'capability_agent/runtime/']) + '\n')
    if old.count(execution) != 1:
        return False
    expected = old.replace(execution, copies)
    for anchor, extra in [('general_pi_executor.py', 'native_work.py'),
                          ('resources/general-sdk.mjs', 'resources/native-work.mjs')]:
        prefix = '     packages/capstone-agent/src/capstone_agent/'
        entry = prefix + anchor + ' \\\n'
        if expected.count(entry) != 1:
            return False
        expected = expected.replace(entry, entry + prefix + extra + ' \\\n')
    return expected == new


def work_harness_deployment_diff(paths: list[str], base: str, head: str) -> bool:
    if not WORK_HARNESS_SOURCES.intersection(paths):
        return False
    for path in set(paths) & {'compose.yaml', 'deploy/general-pi.Dockerfile'}:
        try:
            old, new = [subprocess.check_output(['git', 'show', f'{revision}:{path}'], text=True)
                        for revision in (base, head)]
        except (subprocess.CalledProcessError, OSError):
            return False
        if not work_harness_deployment_document(path, old, new):
            return False
    return True


ALIGNED_WORK_MODE_ANCHORS = {
    'packages/capstone-agent/src/capstone_agent/alignment_cards_pg.py',
    'packages/capstone-agent/src/capstone_agent/alignment_memory.py',
    'packages/capstone-agent/src/capstone_agent/resources/alignment-checkpoint.mjs',
    'packages/capstone-app/src/AlignmentCheckpointCard.tsx',
    'packages/capstone-app/src/AlignmentModeToggle.tsx',
    'packages/capstone-app/src/alignmentCheckpoint.ts',
}
ALIGNED_WORK_MODE_FILES = ALIGNED_WORK_MODE_ANCHORS | {
    'deploy/general-pi.Dockerfile',
    'docs/superpowers/specs/2026-12-08-aligned-work-mode-design.md',
    *(f'packages/capstone-agent/src/capstone_agent/{name}' for name in (
        'gateway_discovery_map.py', 'gateway_map_pg.py', 'general_pi_executor.py',
        'general_pi_server.py', 'grid_source_http.py', 'host_api.py',
        'native_task_context.py', 'resources/general-sdk.mjs',
        'thread_input.py', 'thread_input_catalog.py', 'thread_work.py',
    )),
    *(f'packages/capstone-agent/tests/{name}' for name in (
        'test_alignment_memory.py', 'test_general_pi_executor.py',
        'test_general_pi_server.py', 'test_thread_input_catalog.py',
        'fixtures/alignment-checkpoint.test.mjs',
    )),
    *(f'packages/capstone-app/src/{name}' for name in (
        'AlignmentCheckpointCard.css', 'AlignmentCheckpointCard.test.tsx',
        'CapstoneAssistantThread.test.tsx', 'CapstoneAssistantThread.tsx',
        'ContextWorkbench.tsx', 'MarkdownContent.tsx',
        'ThreadCommandMenu.tsx', 'ThreadSettingsMenu.tsx',
        'ThreadWorkAdapter.tsx', 'alignmentCheckpoint.test.ts',
        'threadHttpTransport.ts', 'threadInput.test.ts', 'threadInput.ts',
        'threadWorkProtocol.test.ts', 'threadWorkProtocol.ts',
    )),
    '.github/workflows/verify.yml', 'tools/ci_scope.py', 'tools/tests/test_ci_scope.py',
}


READER_PROGRESS_REQUIRED = {
    'packages/capstone-agent/tests/test_reader_update.py',
    'packages/capstone-app/src/ReaderProgress.tsx',
    'packages/capstone-app/src/ReaderProgress.test.tsx',
}
READER_PROGRESS_FILES = READER_PROGRESS_REQUIRED | {
    'packages/capstone-agent/src/capstone_agent/host_api.py',
    'packages/capstone-agent/src/capstone_agent/thread_management.py',
    'packages/capstone-agent/src/capstone_agent/thread_service.py',
    *(f'packages/capstone-app/src/{name}' for name in (
        'CapstoneAssistantThread.tsx', 'ReaderProgress.css', 'readerUpdates.ts',
        'threadProjectionStore.ts', 'threadProjectionStore.test.ts',
    )),
    *(f'tools/experiments/alignment_dialogue/{name}' for name in (
        'prepare.py', 'preview.jsx', 'preview.css',
    )),
    '.github/workflows/verify.yml', 'tools/ci_scope.py', 'tools/tests/test_ci_scope.py',
}


EXPLICIT_ALIGNMENT_REQUIRED = {
    'packages/capstone-agent/src/capstone_agent/alignment_memory.py',
    'packages/capstone-agent/src/capstone_agent/resources/alignment-checkpoint.mjs',
    'packages/capstone-agent/src/capstone_agent/thread_service.py',
    'packages/capstone-agent/tests/test_alignment_memory.py',
    'packages/capstone-agent/tests/test_native_work.py',
    'packages/capstone-app/src/AlignmentCheckpointCard.tsx',
    'packages/capstone-app/src/AlignmentCheckpointCard.test.tsx',
}
EXPLICIT_ALIGNMENT_FILES = ALIGNED_WORK_MODE_FILES | EXPLICIT_ALIGNMENT_REQUIRED | {
    'packages/capstone-agent/src/capstone_agent/native_work.py',
    'tools/experiments/alignment_dialogue/preview.jsx',
}


def aligned_work_mode_paths(paths: list[str]) -> bool:
    if EXPLICIT_ALIGNMENT_REQUIRED.issubset(paths):
        return all('..' not in PurePosixPath(path).parts
                   and (path in EXPLICIT_ALIGNMENT_FILES or _control_path(path)) for path in paths)
    if READER_PROGRESS_REQUIRED.issubset(paths):
        return all('..' not in PurePosixPath(path).parts
                   and (path in READER_PROGRESS_FILES or _control_path(path)) for path in paths)
    return bool(ALIGNED_WORK_MODE_ANCHORS.intersection(paths) and all(
        '..' not in PurePosixPath(path).parts
        and (path in ALIGNED_WORK_MODE_FILES or _control_path(path))
        for path in paths))


def gateway_bindings_paths(paths: list[str], *, deployment: bool = False, startup: bool = False,
                           slice_discovery: bool = False) -> bool:
    source = 'packages/capstone-agent/src/capstone_agent/'
    guidance_suite = {
        source + 'general_pi_server.py',
        'packages/capstone-agent/tests/test_general_pi_server.py',
        'packages/capstone-agent/tests/fixtures/provider-guidance-sdk.mjs',
    }
    if guidance_suite <= set(paths) and all(path in guidance_suite or
            path in {'tools/ci_scope.py', 'tools/tests/test_ci_gateway_bindings.py'} or _control_path(path) for path in paths):
        return True
    resources = {source + 'resources/' + name + '.mjs' for name in GATEWAY_BINDING_RESOURCES}
    progressive = {source + name for name in ('data_gateway_mcp.py', 'data_gateway_relay.py',
                    'resources/general-data-gateway.mjs')} <= set(paths)
    if progressive:
        resources.update(source + 'resources/' + name + '.mjs' for name in ('general-data-gateway', 'general-sdk'))
    if startup:
        resources.add(source + 'resources/general-sdk.mjs')
    slice_discovery_core = {
        source + 'data_gateway_mcp.py',
        source + 'general_pi_server.py',
        source + 'resources/gateway-tool-use.mjs',
        source + 'resources/general-tool-discovery.mjs',
    }
    skill_consumers: set[str] = set()
    if slice_discovery and slice_discovery_core <= set(paths):
        resources.add(source + 'resources/general-sdk.mjs')
        skill_consumers = {
            'configs/runtime/general-pi/skills/data-investigation/SKILL.md',
            'packages/capstone-agent/tests/test_investigation_skills.py',
            'packages/capstone-agent/tests/fixtures/investigation-skills.test.mjs',
            'packages/capstone-agent/tests/fixtures/gateway-selection-projection.test.mjs',
            'packages/capstone-agent/tests/general-sdk-capacity.test.mjs',
        }
    anchors = {source + 'data_gateway_views.py'} | {
        source + 'resources/' + name + '.mjs' for name in (
            'gateway-tool-use', 'general-tool-discovery', 'tool-composition')}
    if not set(paths) & anchors:
        return False
    sources = {source + name + '.py' for name in GATEWAY_BINDING_MODULES}
    tests = {'packages/capstone-agent/tests/test_' + name + '.py'
             for name in GATEWAY_BINDING_MODULES | {
                 'graph_host_observation', 'gateway_progressive', 'progress'}}
    fixtures = {'packages/capstone-agent/tests/fixtures/' + name + '.test.mjs'
                for name in ('gateway-tool-use', 'tool-discovery', 'tool-composition',
                             'data-gateway-research')}
    deployments = {'deploy/general-pi.Dockerfile'} if deployment else set()
    app_consumers = {'packages/capstone-app/src/electricalModelView.ts',
                     'packages/capstone-app/src/electricalModelView.test.ts'}
    return all('..' not in PurePosixPath(path).parts and (
        path in sources | resources | tests | fixtures | deployments | app_consumers | skill_consumers
        or path in {'tools/tests/test_host_runtime_contract.py', 'tools/tests/test_image_layer_order.py'}
        or _control_path(path)) for path in paths)


SESSION_CAPACITY_FILES = {
    'packages/capstone-agent/src/capstone_agent/' + name for name in (
        'thread_worker.py', 'thread_worker_capacity.py', 'thread_service.py',
        'goal_continuation.py', 'instruction_queue.py',
        'native_hosted_worker.py', 'general_pi_server.py',
        'resources/tool-composition.mjs', 'resources/observation-read-budget.mjs')
} | {
    'packages/capstone-agent/tests/' + name for name in (
        'test_thread_worker_capacity.py', 'test_thread_worker_postgres_capacity.py',
        'test_thread_work_execution.py', 'test_enterprise_normal_chat.py',
        'fixtures/tool-composition.test.mjs')
} | {'tools/tests/test_image_layer_order.py', 'tools/tests/test_ci_session_capacity.py',
     'packages/capstone-app/src/CapstoneAssistantThread.tsx',
     'packages/capstone-app/src/ThinkingProcess.test.tsx'}


def session_capacity_deployment_document(path: str, old: str, new: str) -> bool:
    line = {
        'compose.yaml': '  CAPSTONE_NATIVE_MAX_CONCURRENT_ATTEMPTS: ${CAPSTONE_NATIVE_MAX_CONCURRENT_ATTEMPTS:-1}\n',
        'deploy/general-pi.Dockerfile': '     packages/capstone-agent/src/capstone_agent/resources/observation-read-budget.mjs \\\n',
    }.get(path)
    return bool(line and old.count(line) <= new.count(line) <= 1
                and old.replace(line, '') == new.replace(line, ''))


def code_mode_deployment_diff(paths: list[str], base: str, head: str) -> bool:
    allowed = {
        'compose.yaml': {'      CAPSTONE_GATEWAY_CODE_MODE_TOOLS: "${CAPSTONE_GATEWAY_CODE_MODE_TOOLS-*}"'},
        'deploy/local.env.example': {
            '# Gateway Code Mode program scope. "*" preserves the current task-admitted scope.',
            '# Use an empty value to exclude gateway calls from programs, or list exact registered',
            '# tool names separated by commas. Direct calls and structured batches keep their grants.',
            '# CAPSTONE_GATEWAY_CODE_MODE_TOOLS=*',
        },
    }
    for path in set(paths) & allowed.keys():
        try:
            before, after = [subprocess.check_output(['git', 'show', f'{revision}:{path}'], text=True)
                             for revision in (base, head)]
        except (subprocess.CalledProcessError, OSError):
            return False
        def without_scope(text: str) -> list[str]:
            return [line for line in text.splitlines()
                    if line not in allowed[path] and (line or path == 'compose.yaml')]
        if without_scope(before) != without_scope(after):
            return False
    return True


def session_capacity_deployment_diff(paths: list[str], base: str, head: str) -> bool:
    for path in set(paths) & {'compose.yaml', 'deploy/general-pi.Dockerfile'}:
        try:
            old, new = [subprocess.check_output(['git', 'show', f'{revision}:{path}'], text=True)
                        for revision in (base, head)]
            if not session_capacity_deployment_document(path, old, new):
                return False
        except (subprocess.CalledProcessError, OSError):
            return False
    return True


def session_capacity_paths(paths: list[str], *, deployment: bool = False) -> bool:
    anchors = {'packages/capstone-agent/src/capstone_agent/thread_worker.py',
               'packages/capstone-agent/src/capstone_agent/thread_worker_capacity.py',
               'packages/capstone-agent/src/capstone_agent/resources/observation-read-budget.mjs'}
    return bool(set(paths) & anchors) and all(
        path in SESSION_CAPACITY_FILES or path in GOVERNANCE_FILES or path in DOC_FILES
        or path.startswith(('docs/', 'tools/project_overview/'))
        or deployment and path in {'compose.yaml', 'deploy/general-pi.Dockerfile'}
        for path in paths)


def gateway_capabilities_paths(paths: list[str]) -> bool:
    source = 'packages/capstone-agent/src/capstone_agent/'
    anchor = source + 'resources/general-tool-discovery.mjs'
    modules = {'data_gateway_mcp', 'gateway_connections_http', 'general_pi_server', 'thread_service'}
    allowed = {source + name + '.py' for name in modules} | {anchor}
    allowed |= {'packages/capstone-agent/tests/' + name for name in (
        'test_data_gateway_mcp.py', 'test_general_pi_server.py',
        'test_thread_gateway.py', 'test_thread_gateway_http.py',
        'fixtures/tool-discovery.test.mjs', 'fixtures/tool-composition.test.mjs')}
    allowed |= {'packages/capstone-app/src/' + name for name in (
        'GatewayStatus.tsx', 'GatewayStatus.test.tsx',
        'WorkspaceConnectionStatus.tsx', 'WorkspaceConnectionStatus.test.tsx',
        'threadHttpTransport.ts', 'threadHttpTransport.test.ts')}
    return anchor in paths and all(path in allowed or _control_path(path) for path in paths)


def gateway_adapter_paths(paths: list[str]) -> bool:
    anchor = 'packages/capstone-agent/src/capstone_agent/data_gateway_mcp.py'
    tests = {
        'packages/capstone-agent/tests/test_data_gateway_mcp.py',
        'packages/capstone-agent/tests/test_gateway_progressive.py',
    }
    allowed = {anchor} | tests | {'tools/ci_scope.py', 'tools/tests/test_ci_scope.py', '.github/workflows/verify.yml'}
    return (anchor in paths and bool(tests.intersection(paths))
            and all(path in allowed or _control_path(path) for path in paths))


def gateway_event_paths(paths: list[str]) -> bool:
    modules = {'general_pi_server', 'pi_delegation', 'delegated_runtime'}
    sources = {f'packages/capstone-agent/src/capstone_agent/{name}.py' for name in modules}
    tests = {f'packages/capstone-agent/tests/test_{name}.py' for name in modules}
    governance = {'.github/workflows/verify.yml', 'tools/ci_scope.py', 'tools/tests/test_ci_scope.py'}
    return sources <= set(paths) and all(
        path in sources | tests | governance or _control_path(path) for path in paths)


def debug_deployment_document(old: str, new: str) -> bool:
    anchor = '      - worker-native-runs:/app/runs\n'
    library_mount = ('      - ${CAPSTONE_DEBUG_SOURCE_LIBRARY_DIR:-./.capstone-agent/debug-source-library}'
                     ':/opt/capstone-debug-library:ro\n')
    return old.count(anchor) == 1 and new == old.replace(anchor, anchor + library_mount, 1)


def debug_deployment_diff(paths: list[str], base: str, head: str) -> bool:
    if 'compose.yaml' not in paths:
        return False
    try:
        old, new = [subprocess.check_output(['git', 'show', f'{revision}:compose.yaml'], text=True)
                    for revision in (base, head)]
    except (subprocess.CalledProcessError, OSError):
        return False
    return debug_deployment_document(old, new)


DEBUG_DEV_FILES = {
    '.github/workflows/verify.yml',
    '.gitignore',
    'Dockerfile',
    'compose.yaml',
    'configs/runtime/agent-resources.json',
    'configs/runtime/general-pi/skills/service-contract-investigation/SKILL.md',
    'deploy/cloud-run/deploy.example.sh',
    'deploy/dev-trial/compose.yaml',
    'deploy/general-pi.Dockerfile',
    'deploy/intranet/compose.yaml',
    'deploy/package_debug_sources.py',
    'deploy/rebuild_demo_local.sh',
    'deploy/rebuild_local.sh',
    'tools/check_debug_evidence.py',
    'tools/ci_scope.py',
    'tools/compare_debug_timelines.py',
    'tools/import_debug_session.py',
    'tools/tests/test_ci_scope.py',
} | {'packages/capstone-agent/src/capstone_agent/' + name for name in (
    'data_gateway_mcp.py',
    'data_gateway_relay.py',
    'debug_commands.py',
    'debug_investigations.py',
    'debug_session_handoff.py',
    'debug_sources.py',
    'gateway_debug_source.py',
    'gateway_connections.py',
    'general_pi_executor.py',
    'gateway_diagnostics.py',
    'gateway_investigation.py',
    'general_pi_server.py',
    'host_api.py',
    'native_hosted_worker.py',
    'native_mission.py',
    'native_task_context.py',
    'pi_delegation.py',
    'resources/general-sdk.mjs',
    'resources/general-data-gateway.mjs',
    'resources/mission-tools.mjs',
    'task_record_reader.py',
    'thread_service.py',
    'thread_worker.py',
)} | {'packages/capstone-agent/tests/' + name for name in (
    'fixtures/gateway-investigation-v1/contract.json',
    'fixtures/gateway-investigation-v1/evidence-contract.json',
    'fixtures/gateway-investigation-v1/log-contract.json',
    'fixtures/gateway-investigation-v1/synthetic-exchange.json',
    'fixtures/gateway-investigation-v1/synthetic-evidence-offline.json',
    'fixtures/gateway-investigation-v1/synthetic-logs.json',
    'test_attempt_records.py',
    'test_data_gateway_mcp.py',
    'test_data_gateway_relay.py',
    'test_debug_command_access.py',
    'test_debug_commands.py',
    'test_debug_investigations.py',
    'test_debug_session_handoff.py',
    'test_debug_sources.py',
    'test_gateway_investigation.py',
    'test_gateway_connections.py',
    'test_gateway_diagnostics.py',
    'test_gateway_progressive.py',
    'test_general_pi_server.py',
    'test_investigation_skills.py',
    'test_task_record_reader.py',
    'test_thread_work_execution.py',
)} | {'packages/capstone-app/src/' + name for name in (
    'CapstoneAssistantThread.tsx',
    'DebugWorkspace.css',
    'DebugWorkspace.test.tsx',
    'DebugWorkspace.tsx',
    'ThreadCommandMenu.tsx',
    'ThreadLiveEntry.tsx',
    'ThreadWorkAdapter.tsx',
    'debugObservation.test.ts',
    'debugObservation.ts',
    'threadHttpTransport.test.ts',
    'threadHttpTransport.ts',
    'threadInput.test.ts',
    'threadInput.ts',
    'threadWorkProtocol.test.ts',
    'threadWorkProtocol.ts',
    'workspaceNavigation.css',
)}


FAILURE_DELIVERY_ANCHORS = {
    'packages/capstone-agent/src/capstone_agent/failure_delivery.py',
    'packages/capstone-agent/src/capstone_agent/progress.py',
    'packages/capstone-app/src/threadFeedback.ts',
}
FAILURE_DELIVERY_FILES = {
    *FAILURE_DELIVERY_ANCHORS,
    'packages/capstone-agent/src/capstone_agent/general_pi_executor.py',
    'packages/capstone-agent/src/capstone_agent/general_pi_relay.py',
    'packages/capstone-agent/src/capstone_agent/general_pi_server.py',
    'packages/capstone-agent/src/capstone_agent/harness.py',
    'packages/capstone-agent/src/capstone_agent/native_graph_events.py',
    'packages/capstone-agent/src/capstone_agent/resources/general-sdk.mjs',
    'packages/capstone-agent/tests/test_attempt_failure_delivery.py',
    'packages/capstone-agent/tests/test_general_pi_executor.py',
    'packages/capstone-agent/tests/test_general_pi_relay.py',
    'packages/capstone-agent/tests/test_general_pi_server.py',
    'packages/capstone-agent/tests/test_harness.py',
    'packages/capstone-agent/tests/test_native_resources.py',
    'packages/capstone-agent/tests/test_progress.py',
    'packages/capstone-agent/tests/fixtures/model-retry-events.test.mjs',
    'packages/capstone-agent/tests/fixtures/transient-stream-abort-retry.test.mjs',
    'packages/capstone-app/src/ProcessCallTrace.tsx',
    'packages/capstone-app/src/ProcessCallTrace.test.tsx',
    'packages/capstone-app/src/threadFeedback.test.ts',
    'packages/capstone-app/src/styles-light.css',
    'packages/capstone-app/src/CapstoneAssistantThread.test.tsx',
    '.github/workflows/verify.yml', 'tools/ci_scope.py', 'tools/tests/test_ci_scope.py',
}

INTRANET_DEPLOY_ANCHORS = frozenset({
    'deploy/intranet/incremental_build.py',
    'tools/tests/test_intranet_incremental_build.py',
    'deploy/intranet/App.Dockerfile',
})
INTRANET_DEPLOY_FILES = {
    *INTRANET_DEPLOY_ANCHORS,
    'deploy/intranet/README.md',
    'deploy/prepare_app_source.py',
    '.github/workflows/verify.yml',
    'tools/ci_scope.py',
    'tools/tests/test_ci_scope.py',
}


VERSION_CHECKS = frozenset({
    'packages/capstone-app/src/AppHeader.tsx', 'packages/capstone-app/src/AppHeader.test.tsx',
    'packages/capstone-app/src/versionPolicy.generated.json', 'deploy/verify_app_version.cjs',
    'tools/harness_verification/Version.lean', 'tools/harness_verification/version_check.py',
})
VERSION_FILES = VERSION_CHECKS | {
    'packages/capstone-app/src/AuthGate.tsx', 'packages/capstone-app/src/AuthGate.test.tsx',
    'deploy/rebuild_local.sh', 'tools/test_local_rebuild.sh',
    'deploy/intranet/release.py', 'tools/tests/test_intranet_release.py',
    'tools/harness_verification/README.md', 'Makefile', 'deploy/intranet/README.md',
    'tools/ci_scope.py', 'tools/tests/test_ci_scope.py', '.github/workflows/verify.yml',
}


def intranet_deploy_paths(paths: list[str]) -> bool:
    if (VERSION_CHECKS.issubset(paths)
            and all(path in VERSION_FILES or path.startswith('docs/') for path in paths)
            and ('deploy/rebuild_local.sh' not in paths or 'tools/test_local_rebuild.sh' in paths)
            and ('deploy/intranet/release.py' not in paths or 'tools/tests/test_intranet_release.py' in paths)):
        return True
    # An archived App and Vite must derive the same source identity.
    badge = {f'packages/capstone-app/{name}' for name in (
        'vite.config.ts', 'src/appBuild.ts', 'src/AppHeader.tsx', 'src/AppHeader.test.tsx',
        'src/dev/sourceInputs.json', 'src/dev/localBuildIdentity.ts', 'src/dev/localBuildIdentity.test.ts')}
    if ('deploy/prepare_app_source.py' in paths and badge.intersection(paths)
            and set(paths) <= badge | INTRANET_DEPLOY_FILES | {'tools/tests/test_prepare_app_source.py'}):
        return True
    return (bool(INTRANET_DEPLOY_ANCHORS.intersection(paths)) and all(
        '..' not in PurePosixPath(path).parts
        and (path in INTRANET_DEPLOY_FILES or _control_path(path))
        for path in paths))


def failure_delivery_paths(paths: list[str]) -> bool:
    return (bool(FAILURE_DELIVERY_ANCHORS.intersection(paths)) and all(
        '..' not in PurePosixPath(path).parts
        and (path in FAILURE_DELIVERY_FILES or _control_path(path))
        for path in paths))


EXTERNAL_PLATFORM_ANCHOR = 'packages/capstone-agent/src/capstone_agent/gateway_retrieval_plan.py'
EXTERNAL_PLATFORM_ANCHORS = frozenset({
    EXTERNAL_PLATFORM_ANCHOR,
    'packages/capstone-app/src/copilot/copilotClient.ts',
    'packages/capstone-agent/src/capstone_agent/reviewed_retrieval.py',
    'packages/capstone-agent/src/capstone_agent/reviewed_claims.py',
    'packages/capstone-agent/src/capstone_agent/action_proposals.py',
})
EXTERNAL_PLATFORM_FILES = {
    'packages/capstone-app/src/threadWorkProtocol.ts',
    'packages/capstone-agent/src/capstone_agent/data_gateway_mcp.py',
    *(f'packages/capstone-agent/tests/{name}' for name in (
        'test_action_proposal_postgres.py',
        'test_gateway_trace_pages.py',
        'test_readonly_artifact_lifecycle.py',
        'test_review_gateway_validation.py',
        'test_reviewed_retrieval.py',
        'test_review_profile_time.py',
    )),
    EXTERNAL_PLATFORM_ANCHOR,
    'deploy/general-pi.Dockerfile',
    'deploy/launch_host_runtime.py',
    'docs/superpowers/specs/2026-10-07-capstone-core-evolution-discussion.md',
    '.github/workflows/verify.yml',
    'tools/ci_scope.py',
    'tools/tests/test_ci_scope.py',
    *(f'packages/capstone-agent/src/capstone_agent/{name}' for name in (
        'action_proposals.py',
        'catalog.py',
        'data_gateway_relay.py',
        'data_profiling.py',
        'delegated_runtime.py',
        'domain_tool_client.py',
        'domain_tool_grant.py',
        'gateway_connections_runtime.py',
        'reviewed_retrieval.py',
        'reviewed_claims.py',
        'general_pi_server.py',
        'grid_source_http.py',
        'host_api.py',
        'native_task_context.py',
        'resources/general-sdk.mjs',
        'thread_gateway_calls.py',
        'thread_input.py',
        'thread_input_catalog.py',
        'thread_materials.py',
        'thread_service.py',
        'thread_work.py',
        'worker_wake.py',
    )),
    *(f'packages/capstone-agent/tests/{name}' for name in (
        'fixtures/alignment-checkpoint.test.mjs',
        'test_domain_tool_grant.py',
        'test_external_domain_pack.py',
        'test_gateway_readonly_invoke.py',
        'test_p0_exploration_capabilities.py',
        'test_p1_p2_capabilities.py',
        'test_thread_input_catalog.py',
        'test_worker_wake.py',
    )),
    *(f'packages/capstone-app/src/copilot/{name}' for name in (
        'CapstoneCopilotPanel.css',
        'CapstoneCopilotPanel.test.tsx',
        'CapstoneCopilotPanel.tsx',
        'copilotClient.ts',
        'index.ts',
        'types.ts',
        'useCapstoneCopilot.ts',
    )),
}


def external_platform_paths(paths: list[str]) -> bool:
    return (bool(EXTERNAL_PLATFORM_ANCHORS.intersection(paths)) and all(
        '..' not in PurePosixPath(path).parts
        and (path in EXTERNAL_PLATFORM_FILES or _control_path(path))
        for path in paths))


CAPSTONE_ARTIFACTS_ANCHOR_PREFIX = 'services/capstone-artifacts/'
CAPSTONE_ARTIFACTS_ANCHOR_FILES = {
    'packages/capstone-agent/src/capstone_agent/artifacts_store.py',
    'packages/capstone-agent/src/capstone_agent/artifacts_bridge.py',
    'packages/capstone-agent/src/capstone_agent/artifacts_http.py',
    'packages/capstone-app/src/ArtifactStudioWorkspace.tsx',
}
CAPSTONE_ARTIFACTS_ALLOWED_FILES = CAPSTONE_ARTIFACTS_ANCHOR_FILES | {
    'packages/capstone-agent/src/capstone_agent/artifacts_sources.py',
    'packages/capstone-agent/src/capstone_agent/host_api.py',
    'packages/capstone-agent/tests/test_artifacts_store.py',
    'packages/capstone-agent/tests/test_artifacts_http.py',
    'packages/capstone-agent/tests/test_artifacts_sources.py',
    'packages/capstone-app/src/artifactStudioClient.ts',
    'packages/capstone-app/src/ArtifactDirectoryView.tsx',
    'packages/capstone-app/src/ArtifactSourcesDrawer.tsx',
    'packages/capstone-app/src/ArtifactSourcesDrawer.test.tsx',
    'packages/capstone-app/src/ArtifactCopilotScene.tsx',
    'packages/capstone-app/src/ArtifactCopilotScene.test.tsx',
    'packages/capstone-app/src/ArtifactStudioWorkspace.test.tsx',
    'packages/capstone-app/src/splitterDraggingContext.ts',
    'packages/capstone-app/src/ThreadWorkspace.tsx',
    'packages/capstone-app/src/styles-light.css',
    'packages/capstone-app/src/NativeArtifactsWorkspace.tsx',
    'packages/capstone-app/src/ProductPreviewStage.tsx',
    'packages/capstone-app/src/ThreadProductsWorkspace.tsx',
    'packages/capstone-app/src/ThreadWorkAdapter.tsx',
    'packages/capstone-app/src/threadAccess.ts',
    'packages/capstone-app/vite.config.ts',
    'configs/runtime/general-pi/skills/capstone-artifacts/SKILL.md',
    'compose.yaml',
    'deploy/intranet/lane-compose.yaml',
    'scripts/verify_capstone_artifacts_m1.sh',
    'scripts/verify_capstone_artifacts_m2.sh',
    'scripts/verify_capstone_artifacts_m3.sh',
    'tools/tests/test_artifacts_ci_scope.py',
    'tools/ci_scope.py',
    'tools/tests/test_ci_scope.py',
    '.github/workflows/verify.yml',
}


def capstone_artifacts_paths(paths: list[str]) -> bool:
    has_anchor = any(
        path.startswith(CAPSTONE_ARTIFACTS_ANCHOR_PREFIX) or path in CAPSTONE_ARTIFACTS_ANCHOR_FILES
        for path in paths
    )
    if not has_anchor:
        return False
    return all(
        '..' not in PurePosixPath(path).parts
        and (
            path.startswith(CAPSTONE_ARTIFACTS_ANCHOR_PREFIX)
            or path in CAPSTONE_ARTIFACTS_ALLOWED_FILES
            or path in DOC_FILES
            or _control_path(path)
        )
        for path in paths
    )


def classify(paths: list[str], *, target: str = 'dev', release: bool = False,
             work_harness_deployment: bool = False, execution_chain_inputs: bool = False,
             runtime_dependencies: bool = False, source_topology: bool = False,
             gateway_deployment: bool = False, gateway_bindings_deployment: bool = False,
             gateway_bindings_startup: bool = False, gateway_slice_discovery: bool = False,
             session_capacity_deployment: bool = False,
             execution_lifecycle_deployment: bool = False, debug_deployment: bool = False,
             code_mode_deployment: bool = False) -> str:
    if target == 'main' or release:
        return 'release'
    if not paths or any('..' in PurePosixPath(path).parts for path in paths):
        return 'product'
    if (target == 'dev' and execution_chain_inputs and CHAIN_REQUIRED.issubset(paths)
            and all(path in CHAIN_FILES or path.startswith('docs/') for path in paths)):
        return 'work-harness'
    if (target == 'dev' and WORK_HARNESS_SOURCES.intersection(paths)
            and 'packages/capstone-agent/tests/test_native_work.py' in paths
            and (not any(p.endswith('/native_series.py') for p in paths) or 'tools/tests/test_native_series.py' in paths)
            and ('packages/capstone-agent/src/capstone_agent/resources/model-request-pool.mjs' not in paths
                 or 'packages/capstone-agent/tests/fixtures/model-request-pool.test.mjs' in paths)
            and (not any(p.endswith(('/delegated_runtime.py', '/reader_update.py')) for p in paths)
                 or 'packages/capstone-agent/tests/test_reader_update.py' in paths)
            and all(path in WORK_HARNESS_FILES or _control_path(path)
                    or work_harness_deployment and path in {'compose.yaml', 'deploy/general-pi.Dockerfile'}
                    for path in paths)):
        return 'work-harness'
    copilot_contract = {
        'packages/capstone-app/scripts/verify-copilot-package.mjs',
        'packages/capstone-app/src/copilot/dualHostContract.test.tsx',
    }
    copilot_contract_allowed = copilot_contract | {
        'docs/guides/copilot-contract-compatibility.md',
        'tools/ci_scope.py', 'tools/tests/test_ci_scope.py', '.github/workflows/verify.yml',
    }
    if set(paths) & copilot_contract and set(paths) <= copilot_contract_allowed:
        return 'copilot-contract'
    if target == 'dev' and aligned_work_mode_paths(paths):
        return 'aligned-work-mode'
    if target == 'dev' and failure_delivery_paths(paths):
        return 'failure-delivery'
    if target == 'dev' and intranet_deploy_paths(paths):
        return 'intranet-deploy'
    if target == 'dev' and external_platform_paths(paths):
        return 'external-platform'
    if target == 'dev' and capstone_artifacts_paths(paths):
        return 'capstone-artifacts'
    map_owner = 'packages/capstone-agent/src/capstone_agent/gateway_discovery_map.py'
    map_scope = {
        map_owner, 'deploy/general-pi.Dockerfile', 'tools/ci_scope.py', 'tools/tests/test_ci_scope.py', '.github/workflows/verify.yml',
        'packages/capstone-agent/tests/test_gateway_discovery_map.py',
        *(f'packages/capstone-agent/src/capstone_agent/{name}.py' for name in
          ('data_gateway_relay', 'general_pi_server', 'grid_source_http')),
        *(f'packages/capstone-app/src/{name}' for name in
          ('GatewayMap.tsx', 'GatewayMap.test.tsx', 'gatewayMap.css', 'ThreadWorkAdapter.tsx',
           'gatewayMindMapModel.ts', 'gatewayMindMapModel.test.ts', 'GatewayMapInspector.tsx',
           'threadHttpTransport.ts', 'ThreadWorkExecution.test.tsx')),
    }
    map_owners = {map_owner, *(f'packages/capstone-app/src/{name}' for name in
        ('GatewayMap.tsx', 'GatewayMap.test.tsx', 'gatewayMap.css', 'gatewayMindMapModel.ts',
         'gatewayMindMapModel.test.ts', 'GatewayMapInspector.tsx'))}
    if map_owners.intersection(paths) and all(path in map_scope or path.startswith('docs/') for path in paths):
        return 'gateway-map'
    lane_owners = {
        'deploy/canary_compatibility_guard.py',
        'deploy/intranet/clone_snapshot.sh',
        'deploy/intranet/lane-compose.yaml',
        'deploy/intranet/store-compose.yaml',
        'packages/capstone-agent/src/capstone_agent/auth_providers.py',
        'packages/capstone-agent/src/capstone_agent/gateway_map_pg.py',
        'packages/capstone-agent/src/capstone_agent/gateway_registry_pg.py',
        'packages/capstone-agent/src/capstone_agent/user_auth_http.py',
        'packages/capstone-agent/src/capstone_agent/user_auth_store.py',
        'packages/capstone-agent/src/capstone_agent/workspace_http.py',
        'packages/capstone-agent/src/capstone_agent/workspace_registry.py',
        'packages/capstone-agent/tests/test_execution_lane_isolation.py',
        'packages/capstone-agent/tests/test_gateway_map_pg.py',
        'packages/capstone-agent/tests/test_gateway_registry_pg.py',
        'packages/capstone-agent/tests/test_user_auth_http.py',
        'packages/capstone-agent/tests/test_user_auth_store.py',
        'packages/capstone-agent/tests/test_workspace_rbac.py',
        'packages/capstone-agent/tests/test_workspace_registry.py',
        'packages/capstone-app/src/AccountMenu.tsx',
        'packages/capstone-app/src/AccountMenu.test.tsx',
        'packages/capstone-app/src/AdminUsersModal.tsx',
        'packages/capstone-app/src/AuthGate.tsx',
        'packages/capstone-app/src/AuthGate.test.tsx',
        'packages/capstone-app/src/WorkspaceSwitcher.tsx',
        'packages/capstone-app/src/WorkspaceSwitcher.test.tsx',
        'packages/capstone-app/src/authClient.ts',
        'tools/migrate_gateway_sqlite_to_pg.py',
        'tools/tests/test_canary_compatibility_guard.py',
        'tools/tests/test_clone_snapshot.py',
    }
    lane_scope = lane_owners | {
        'compose.yaml', 'deploy/intranet/README.md', 'deploy/prepare_app_source.py',
        'tools/ci_scope.py', 'tools/tests/test_ci_scope.py', '.github/workflows/verify.yml',
        'tools/tests/test_prepare_app_source.py',
        'packages/capstone-control/src/capstone_control/store.py',
        'packages/capstone-app/vite.config.ts',
        *(f'packages/capstone-agent/src/capstone_agent/{name}.py' for name in (
            'cli', 'control_host', 'delegated_runtime', 'gateway_connections',
            'gateway_connections_http', 'gateway_discovery_map', 'general_pi_server',
            'grid_source_http', 'host_api', 'hosting', 'native_hosted_worker',
            'pi_delegation', 'product_index_host', 'product_index_jobs',
            'thread_gateway', 'thread_service',
        )),
        *(f'packages/capstone-agent/tests/{name}.py' for name in (
            'test_gateway_connections', 'test_gateway_connections_http',
            'test_gateway_discovery_map', 'test_grid_source_http',
            'test_hosting', 'test_thread_gateway', 'test_thread_gateway_http',
            'test_thread_open_access', 'test_thread_worker_capacity',
        )),
        *(f'packages/capstone-app/src/{name}' for name in (
            'App.tsx', 'App.threadRoute.test.tsx',
            'AppHeader.tsx', 'AppHeader.test.tsx', 'GatewayStatus.css', 'GatewayStatus.tsx',
            'GatewayStatus.test.tsx', 'NetworkAccessLamp.tsx', 'NetworkAccessLamp.test.tsx',
            'SessionNewPopover.tsx', 'ThreadLiveEntry.tsx', 'ThreadLiveEntry.test.tsx',
            'ThreadWorkAdapter.tsx', 'WorkspaceConnectionStatus.tsx',
            'WorkspaceNavigationFrame.tsx', 'WorkspaceSessionEntry.tsx',
            'WorkspaceSwitcher.css', 'appBuild.ts', 'authGate.css',
            'buildEnvironment.test.ts', 'gatewayConnectionProtocol.ts',
            'gatewayConnectionProtocol.test.ts', 'gatewayConnectionTypes.ts',
            'styles-light.css', 'threadAccess.ts', 'threadHttpTransport.ts',
            'threadHttpTransport.test.ts', 'workspaceName.ts', 'workspaceName.test.ts',
            'workspaceNavigation.css', 'workspaceNavigationContext.ts',
        )),
    }
    if lane_owners.intersection(paths) and all(path in lane_scope or path.startswith('docs/') for path in paths):
        return 'shared-workspace-lanes'
    thread_validation = {
        'validation/thread/m11_matrix.py', 'validation/thread/m11_session.py',
        'validation/thread/provider_free_host.py',
    }
    if thread_validation.intersection(paths) and set(paths) <= thread_validation | {
        'validation/test_m11_matrix.py', 'validation/test_m11_session.py',
        'pyrightconfig.validation.json', 'tools/ci_scope.py', 'tools/tests/test_ci_scope.py',
        '.github/workflows/verify.yml',
    }:
        return 'thread-validation'
    answer_policy = 'packages/pandapower-domain-pack/src/pandapower_domain/answer_admission.py'
    if answer_policy in paths and all(path in {
        answer_policy, 'packages/pandapower-domain-pack/tests/test_answer_policy.py',
        'packages/pandapower-application/tests/e2e/test_answer_admission.py',
        '.github/workflows/verify.yml', 'tools/ci_scope.py', 'tools/tests/test_ci_scope.py',
    } or path.startswith('docs/') for path in paths):
        return 'pandapower-result-contract'
    pandapower_result_sources = {
        'packages/pandapower-domain-pack/src/pandapower_domain/network_annotations.py',
        'packages/pandapower-domain-pack/src/pandapower_domain/tool_service.py',
    }
    if pandapower_result_sources.intersection(paths) and set(paths) <= pandapower_result_sources | {
        'packages/pandapower-domain-pack/tests/test_network_annotations.py',
        'packages/pandapower-domain-pack/tests/test_tool_service.py',
        '.github/workflows/verify.yml', 'tools/ci_scope.py', 'tools/tests/test_ci_scope.py',
    }:
        return 'pandapower-result-contract'
    catalog = 'packages/pypsa-model-authority/src/pypsa_model_authority/catalog.py'
    if catalog in paths and set(paths) <= {
        catalog, 'packages/pypsa-model-authority/tests/test_model_library.py',
        'packages/pypsa-agent/src/pypsa_agent/hosted.py',
        'packages/pypsa-agent/src/pypsa_agent/thread_catalog_export.py',
        'packages/pypsa-agent/tests/test_thread_catalog_export.py',
        'tools/ci_scope.py', '.github/workflows/verify.yml',
    }:
        return 'pypsa-catalog'
    hosted_paths = 'packages/capstone-agent/src/capstone_agent/hosted_paths.py'
    if hosted_paths in paths:
        consumers = {f'packages/{owner}/src/{module}/{entry}.py'
                     for owner, module in (('pandapower-application', 'pandapower_application'),
                                           ('pypsa-agent', 'pypsa_agent'))
                     for entry in ('hosted', 'worker')}
        if set(paths) <= consumers | {hosted_paths, 'tools/ci_scope.py', '.github/workflows/verify.yml'}:
            return 'hosted-paths'
    handoff = 'packages/pypsa-model-authority/src/pypsa_model_authority/handoff.py'
    if handoff in paths:
        handoff_paths = {handoff, 'tools/ci_scope.py', '.github/workflows/verify.yml',
                         'packages/pypsa-model-authority/tests/test_cli.py'}
        handoff_paths.update('packages/pypsa-model-authority/src/pypsa_model_authority/' + name
                             for name in ('ops_cli.py', 'plan_cli.py', 'sector_cli.py'))
        for pack in ('capacity_planning', 'power_operations', 'sector_coupling'):
            handoff_paths.add(f"packages/pypsa-{pack.replace('_', '-')}-domain-pack/src/pypsa_{pack}/profile.py")
        if set(paths) <= handoff_paths:
            return 'pypsa-handoff'
    debug_mount_paths = {'compose.yaml', 'tools/ci_scope.py', 'tools/tests/test_ci_scope.py',
                         'tools/tests/test_dev_trial_deployment.py'}
    if target == 'dev' and debug_deployment and all(path in debug_mount_paths or _control_path(path) for path in paths):
        return 'debug-investigations'
    kernel_runner = 'packages/capability-agent-kernel/src/capability_agent/application/runner.py'
    kernel_runner_paths = {kernel_runner, 'tools/ci_scope.py', '.github/workflows/verify.yml',
                           'tools/tests/test_ci_scope.py'}
    if target == 'dev' and kernel_runner in paths and set(paths) <= kernel_runner_paths:
        return 'kernel-runner'
    work_runtime = {
        *(f'packages/capability-agent-kernel/src/capability_agent/runtime/work_{part}.py'
          for part in ('contract', 'graph', 'journal', 'runtime')),
        *(f'packages/capability-agent-kernel/tests/runtime/test_work_{part}.py'
          for part in ('graph', 'runtime', 'lifecycle')),
    }
    if (target == 'dev' and work_runtime.intersection(paths) and
            all(path in work_runtime | kernel_runner_paths or path.startswith('docs/') for path in paths)):
        return 'kernel-runner'
    investigation_sources = {'packages/capstone-agent/src/capstone_agent/' + name
                             for name in ('debug_investigations.py', 'gateway_investigation.py')}
    investigation_export = {
        'packages/capstone-agent/src/capstone_agent/host_api.py',
        'packages/capstone-agent/tests/test_debug_command_access.py',
        'packages/capstone-app/src/threadHttpTransport.ts',
    }
    if (target == 'dev' and (investigation_sources.intersection(paths) or investigation_export.issubset(paths))
            and all(path in DEBUG_DEV_FILES or path in DOC_FILES or _control_path(path) for path in paths)):
        return 'debug-investigations'
    query_delivery_paths = {
        '.github/workflows/verify.yml', 'tools/ci_scope.py', 'deploy/general-pi.Dockerfile',
        'packages/capstone-agent/src/capstone_agent/general_pi_server.py',
        'packages/capstone-agent/src/capstone_agent/query_delivery.py',
        'packages/capstone-agent/tests/test_query_delivery.py',
        'packages/capstone-agent/tests/test_general_pi_server.py',
        'packages/capstone-app/src/MarkdownContent.test.tsx',
        'packages/pandapower-domain-pack/src/pandapower_domain/tool_service.py',
        'packages/pandapower-domain-pack/tests/test_tool_service.py',
    }
    if 'packages/capstone-agent/src/capstone_agent/query_delivery.py' in paths and all(
            path in query_delivery_paths or _control_path(path) for path in paths):
        return 'admitted-query-delivery'
    formal_answer = 'packages/capability-agent-kernel/src/capability_agent/application/answer_format.py'
    report_guidance = 'packages/capstone-agent/src/capstone_agent/native_environment.py'
    answer_presentation = 'packages/capstone-agent/src/capstone_agent/answer_presentation.py'
    formal_report_paths = {
        formal_answer, report_guidance, answer_presentation, '.github/workflows/verify.yml', 'tools/ci_scope.py',
        'packages/capstone-agent/src/capstone_agent/general_pi_executor.py',
        'packages/capstone-agent/tests/test_answer_presentation.py',
        'packages/capstone-agent/tests/test_general_pi_executor.py',
        'packages/capability-agent-kernel/tests/application/test_answer_format.py',
        'packages/capstone-agent/tests/test_native_environment.py',
    }
    harness_task_paths = {
        'packages/capstone-agent/src/capstone_agent/' + name + '.py'
        for name in ('harness', 'failure_delivery', 'intent_runtime', 'pi_delegation')
    }
    if (harness_task_paths.intersection(paths)
            and all(path in harness_task_paths | {
                '.github/workflows/verify.yml', 'tools/ci_scope.py',
                'packages/capstone-agent/tests/test_attempt_failure_delivery.py',
            } or _control_path(path) for path in paths)):
        return 'formal-report-delivery'
    if ({formal_answer, report_guidance, answer_presentation}.intersection(paths)
            and all(path in formal_report_paths or _control_path(path) for path in paths)):
        return 'formal-report-delivery'
    harness_review_paths = {
        '.github/workflows/verify.yml', 'tools/ci_scope.py',
        'tools/review_harness_rules.py', 'tools/tests/test_harness_rule_review_cli.py',
        'packages/capstone-agent/src/capstone_agent/harness_rule_review.py',
        'packages/capstone-agent/tests/test_harness_validation.py',
        'docs/harness-rule-review.md',
    }
    if ('packages/capstone-agent/src/capstone_agent/harness_rule_review.py' in paths
            and all(path in harness_review_paths or _control_path(path) for path in paths)):
        return 'harness-rule-review'
    advisory_paths = {
        '.github/workflows/verify.yml',
        'packages/capstone-agent/src/capstone_agent/answer_correction.py',
        'packages/capstone-agent/src/capstone_agent/harness.py',
        'packages/capstone-agent/src/capstone_agent/harness_validation.py',
        'packages/capstone-agent/src/capstone_agent/thread_worker.py',
        'packages/capstone-agent/src/capstone_agent/resources/harness-rules.json',
        'packages/capstone-agent/src/capstone_agent/result_table_checks.py',
        'packages/capstone-agent/tests/test_harness.py',
        'packages/capstone-agent/tests/test_harness_validation.py',
        'packages/capstone-app/src/MarkdownContent.test.tsx',
        'packages/capstone-app/src/MarkdownContent.tsx',
        'tools/ci_scope.py',
        'tools/tests/test_ci_scope.py',
    }
    if 'packages/capstone-agent/src/capstone_agent/harness_validation.py' in paths and all(
            path in advisory_paths or _control_path(path) for path in paths):
        return 'harness-advisory'
    timing_core = {
        'packages/capstone-agent/src/capstone_agent/native_model_request_pool.py',
        'packages/capstone-agent/src/capstone_agent/resources/model-request-pool.mjs',
        'packages/capstone-agent/tests/fixtures/model-request-pool.test.mjs',
    }
    timing_paths = timing_core | {'tools/ci_scope.py', '.github/workflows/verify.yml'} | {
        'packages/capstone-app/src/' + name for name in (
            'RequestPoolQueue.tsx', 'processModelRequestPool.ts', 'processModelRequestPool.test.ts',
            'CapstoneAssistantThread.tsx', 'threadHttpTransport.ts', 'answerRenderTiming.ts', 'answerRenderTiming.test.ts',
        )
    }
    if timing_core.issubset(paths) and all(path in timing_paths or _control_path(path) for path in paths):
        return 'context-observation'
    local_dev_entry = {'compose.yaml', 'deploy/rebuild_local.sh', 'packages/capstone-app/vite.config.ts'}
    local_dev_files = local_dev_entry | {
        'Makefile', 'deploy/rebuild_demo_local.sh', 'tools/test_local_rebuild.sh',
        'tools/test_demo_local_rebuild.sh', 'packages/capstone-app/src/buildEnvironment.test.ts',
        '.github/workflows/verify.yml', 'tools/ci_scope.py', 'tools/tests/test_ci_scope.py',
    }
    deployment_version = {
        'deploy/intranet/lane-compose.yaml', 'deploy/intranet/README.md',
        'packages/capstone-agent/src/capstone_agent/host_api.py',
        'packages/capstone-agent/tests/test_host_api.py',
        'packages/capstone-app/src/AppHeader.tsx', 'packages/capstone-app/src/AppHeader.test.tsx',
    }
    if deployment_version.issubset(paths) and all(
            path in deployment_version | local_dev_files or _control_path(path) for path in paths):
        return 'local-dev'
    demo_local_entry = {'deploy/rebuild_demo_local.sh', 'deploy/demo_local_state.py'}
    if demo_local_entry & set(paths) and all(
            path in demo_local_entry | local_dev_files | {
                '.gitignore', 'docs/RUNBOOK.md', 'tools/tests/test_demo_local_state.py',
            } or _control_path(path) for path in paths):
        return 'local-dev'
    local_source_entry = {'compose.yaml', 'deploy/rebuild_local.sh', 'tools/test_local_rebuild.sh'}
    if (local_dev_entry.issubset(paths) or local_source_entry.issubset(paths)) and all(
            path in local_dev_files or _control_path(path) for path in paths):
        return 'local-dev'
    workbench_preparation = {
        'packages/capstone-agent/src/capstone_agent/host_api.py',
        'packages/capstone-app/src/workbenchPreparation.ts',
    }
    workbench_preparation_files = workbench_preparation | {
        '.github/workflows/verify.yml', 'tools/ci_scope.py',
        'packages/capstone-agent/tests/test_thread_http_api.py',
        'packages/capstone-app/src/httpRetry.ts',
        'packages/capstone-app/src/workbenchPreparation.test.ts',
    }
    if workbench_preparation.issubset(paths) and all(
            path in workbench_preparation_files or _control_path(path) for path in paths):
        return 'local-dev'
    profile_catalog = 'configs/runtime/workbench-llm-profiles.json'
    profile_files = {
        profile_catalog, 'compose.yaml', 'deploy/intranet/lane-compose.yaml', 'deploy/local.env.example',
        'tools/test_local_rebuild.sh',
        'tools/ci_scope.py', '.github/workflows/verify.yml',
        'packages/capstone-agent/tests/test_workbench_llm_profiles.py',
        'packages/capstone-app/src/localQwenProfile.tsx', 'packages/capstone-app/src/LlmProfileMenu.tsx',
        'packages/capstone-app/src/LlmProfileMenu.test.tsx', 'packages/capstone-app/src/WelcomeConnections.tsx',
    }
    local_profile_mount = 'deploy/local-model-profiles.compose.yaml'
    if local_profile_mount in paths and all(
            path in profile_files | local_dev_files | {local_profile_mount, 'docs/RUNBOOK.md'}
            or _control_path(path) for path in paths):
        return 'local-dev'
    profile_menu = 'packages/capstone-app/src/LlmProfileMenu.tsx'
    profile_files.update({'packages/capstone-app/src/threadInput.ts', 'packages/capstone-app/src/threadInput.test.ts'})
    if {profile_catalog, profile_menu}.intersection(paths) and all(
            path in profile_files or _control_path(path) for path in paths):
        return 'local-dev'
    continuity_manifest = Path(__file__).resolve().parents[1] / 'configs/development/execution-continuity-gate.json'
    if continuity_manifest.is_file():
        continuity = json.loads(continuity_manifest.read_text())
        if set(continuity['anchors']).issubset(paths) and all(
                path in continuity['paths'] or _control_path(path) for path in paths):
            return 'execution-continuity'
    agent = 'packages/capstone-agent/'
    source = agent + 'src/capstone_agent/'
    thin_context = {source + 'general_pi_server.py', source + 'resources/general-sdk.mjs'}
    thin_context_paths = thin_context | {
        'configs/runtime/application-capacity.json',
        'configs/runtime/capacity-policy.json',
        'packages/capstone-app/src/InstructionContextPanel.tsx',
        'packages/capstone-app/src/instructionContext.ts',
        'packages/capstone-app/src/instructionContext.test.ts',
        'tools/native_report.py', 'tools/native_presentation_library.py', 'tools/tests/test_native_presentation.py',
        'compose.yaml', '.github/workflows/verify.yml', 'tools/ci_scope.py', 'tools/tests/test_ci_scope.py',
        'packages/pandapower-domain-pack/src/pandapower_domain/tool_service.py',
        'packages/pandapower-domain-pack/tests/test_tool_service.py',
    } | {source + name for name in (
        'application_capacity.py', 'data_gateway_mcp.py', 'data_gateway_relay.py', 'debug_session_handoff.py', 'delegated_runtime.py',
        'general_pi_storage.py', 'model_context_diagnostics.py', 'pi_delegation.py',
        'thread_worker.py', 'workbench_llm_profiles.py',
        'native_environment.py', 'resources/gateway-tool-use.mjs', 'resources/general-context.mjs', 'resources/general-domain-tools.mjs',
        'resources/general-data-gateway.mjs',
        'resources/general-tool-discovery.mjs', 'resources/model-context-input.mjs',
        'resources/observation-data.mjs', 'resources/presentation-templates.mjs',
        'resources/tool-composition-policy.json', 'resources/tool-composition-worker.mjs', 'resources/tool-composition.mjs',
        'resources/tool-result-context.mjs',
    )} | {agent + 'tests/' + name for name in (
        'fixtures/presentation-templates.test.mjs', 'fixtures/tool-composition.test.mjs', 'fixtures/tool-discovery.test.mjs',
        'fixtures/tool-result-context.test.mjs', 'general-sdk-capacity.test.mjs',
        'test_application_capacity.py', 'test_attempt_records.py', 'test_data_gateway_relay.py', 'test_debug_session_handoff.py', 'test_delegated_runtime.py',
        'test_gateway_progressive.py', 'test_general_pi_native.py', 'test_native_resources.py', 'test_workbench_llm_profiles.py',
        'test_general_pi_server.py', 'test_native_environment.py', 'test_main_chain_context.py',
    )}
    handoff_test = agent + 'tests/test_debug_session_handoff.py'
    material_context = {source + 'general_pi_executor.py', source + 'resources/general-sdk.mjs',
                        agent + 'tests/general-sdk-capacity.test.mjs', agent + 'tests/test_general_pi_executor.py'}
    storage_context = {source + 'general_pi_storage.py', agent + 'tests/test_native_graph_context.py'}
    for consumer_paths in (material_context, storage_context):
        if consumer_paths.issubset(paths) and all(
                path in consumer_paths | {'tools/ci_scope.py', 'tools/tests/test_ci_scope.py', '.github/workflows/verify.yml'}
                or _control_path(path) for path in paths):
            return 'thin-context'
    handoff_test_only = handoff_test in paths and all(
        path in {handoff_test, 'tools/ci_scope.py', 'tools/tests/test_ci_scope.py'} or _control_path(path)
        for path in paths)
    thin_projection = {source + 'resources/general-sdk.mjs', source + 'resources/tool-result-context.mjs'}
    thin_result_context = source + 'resources/tool-result-context.mjs'
    if handoff_test_only or ((thin_context.issubset(paths) or thin_projection.issubset(paths) or thin_result_context in paths)
            and all(path in thin_context_paths or _control_path(path) for path in paths)):
        return 'thin-context'
    managed_skill_anchors = {source + 'managed_resource_runtime.py', source + 'managed_resource_service.py',
                             source + 'resources/managed-resource-tools.mjs'}
    native_profile_paths = {source + 'general_pi_executor.py', agent + 'tests/test_general_pi_executor.py'}
    if (managed_skill_anchors.intersection(paths) or native_profile_paths.issubset(paths)) and all(
            _control_path(path) or path in managed_skill_anchors | native_profile_paths | {
                '.github/workflows/verify.yml', 'tools/ci_scope.py', 'tools/tests/test_ci_scope.py',
                'configs/runtime/native-analysis.json', 'configs/runtime/native-analysis.lock.txt',
                'tools/native_analysis_smoke.py', source + 'general_pi_server.py',
                source + 'resources/investigation-skills.mjs',
                agent + 'tests/fixtures/investigation-skills.test.mjs',
                agent + 'tests/test_managed_resource_task.py',
                agent + 'tests/test_managed_resource_transport.py',
            } for path in paths):
        return 'managed-skills'
    projection_root = 'packages/pandapower-application/'
    projection_paths = {projection_root + 'src/pandapower_application/trajectory/' + filename
                        for filename in ('service.py', 'materialize.py')}
    if set(paths).intersection(projection_paths) and all(
            path in projection_paths or path.startswith(projection_root + 'tests/trajectory/')
            or path in {'.github/workflows/verify.yml', 'tools/ci_scope.py'} for path in paths):
        return 'trajectory-projection'
    demo_access = {source + 'host_api.py', agent + 'tests/test_public_demo_api.py'}
    if demo_access <= set(paths) <= demo_access | {agent + 'tests/test_thread_creation.py',
                                                  agent + 'tests/test_debug_command_access.py',
                                                  '.github/workflows/verify.yml', 'tools/ci_scope.py'}:
        return 'demo-access'
    hosted_network_policy = {source + 'host_api.py', source + 'network_policy_http.py',
                             agent + 'tests/test_network_policy_http.py'}
    if hosted_network_policy.issubset(paths) and all(
            path in hosted_network_policy | {'.github/workflows/verify.yml', 'tools/ci_scope.py',
                'packages/capstone-app/src/NetworkAccessLamp.tsx', 'packages/capstone-app/src/NetworkAccessLamp.test.tsx'}
            or _control_path(path) for path in paths):
        return 'demo-access'
    hosted_gateway_policy = {source + 'host_api.py', source + 'gateway_connections_http.py',
                             agent + 'tests/test_thread_gateway_http.py'}
    session_gateway = {source + 'gateway_connections_http.py', agent + 'tests/test_thread_gateway_http.py'}
    if session_gateway.issubset(paths) and all(
            path in session_gateway | {agent + 'tests/test_gateway_connections_http.py'}
            or _control_path(path) for path in paths):
        return 'gateway-session'
    if hosted_gateway_policy.issubset(paths) and all(
            path in hosted_gateway_policy | {'.github/workflows/verify.yml', 'tools/ci_scope.py',
                agent + 'tests/test_gateway_connections_http.py'}
            or _control_path(path) for path in paths):
        return 'demo-access'
    hosted_grid_source = {source + 'host_api.py', agent + 'tests/test_grid_source_http.py'}
    if hosted_grid_source.issubset(paths) and all(
            path in hosted_grid_source | {'tools/ci_scope.py'} or _control_path(path)
            for path in paths):
        return 'demo-access'
    simulator_evidence = {'packages/grid-simulator/src/grid_simulator/evidence.py',
                          'packages/grid-simulator/tests/test_network_evidence.py'}
    if simulator_evidence.issubset(paths) and all(
            path in simulator_evidence | {'.github/workflows/verify.yml', 'tools/ci_scope.py'}
            or _control_path(path) for path in paths):
        return 'simulator-evidence'
    header_paths = {'deploy/dev-trial/Caddyfile', 'packages/capstone-app/Caddyfile'}
    hosted_image_paths = {'packages/capstone-app/Dockerfile', 'tools/tests/test_dev_trial_deployment.py'}
    if hosted_image_paths <= set(paths) <= hosted_image_paths | {
            'tools/ci_scope.py', 'deploy/prepare_app_source.py', 'packages/capstone-app/src/applicationCapacity.ts',
            'packages/capstone-app/src/application-capacity.json', 'tools/tests/test_prepare_app_source.py', '.github/workflows/verify.yml'}:
        return 'dev-gate-headers'
    if header_paths <= set(paths) <= header_paths | {'Makefile', '.github/workflows/verify.yml', 'tools/ci_scope.py'}:
        return 'dev-gate-headers'
    native_manifest = Path(__file__).resolve().parents[1] / 'configs/development/native-execution-review-gate.json'
    if native_manifest.is_file():
        native_scope = json.loads(native_manifest.read_text())
        readiness = {source + 'general_pi_server.py', agent + 'tests/test_general_pi_native.py'}
        failure_anchors = set(native_scope.get('failure_anchors', ()))
        if (set(native_scope['anchors']) <= set(paths) or readiness <= set(paths)
                or (failure_anchors and failure_anchors <= set(paths))) and set(paths) <= set(native_scope['paths']):
            return 'native-execution-review'
    retirement_manifest = Path(__file__).resolve().parents[1] / 'configs/development/research-mode-retirement-gate.json'
    if retirement_manifest.is_file():
        retirement = json.loads(retirement_manifest.read_text())
        if set(retirement['anchors']).issubset(paths) and all(
                path in retirement['paths'] or _control_path(path) for path in paths):
            return 'research-mode-retirement'
    for gate in ('grid-artifact-admission', 'database-lifecycle'):
        manifest = Path(__file__).resolve().parents[1] / 'configs/development' / f'{gate}-gate.json'
        if manifest.is_file():
            scope = json.loads(manifest.read_text())
            if set(paths).intersection(scope['anchors']) and set(paths) <= set(scope['paths']):
                return gate
    reference_manifest = Path(__file__).resolve().parents[1] / 'configs/development/harness-references-gate.json'
    if reference_manifest.is_file():
        references = json.loads(reference_manifest.read_text())
        if set(references['anchors']).issubset(paths) and all(
                path in references['paths'] or _control_path(path) for path in paths):
            return 'harness-references'
    control_manifest = Path(__file__).resolve().parents[1] / 'configs/development/control-delegation-gate.json'
    control = json.loads(control_manifest.read_text()) if control_manifest.is_file() else None
    if control and set(control['recovery_anchors']).issubset(paths) and all(
            path in control['paths'] or _control_path(path) for path in paths):
        return 'control-delegation'
    mission_manifest = Path(__file__).resolve().parents[1] / 'configs/development/mission-conversation-gate.json'
    if mission_manifest.is_file():
        mission = json.loads(mission_manifest.read_text())
        native_callback = {source + 'general_pi_server.py', source + 'stream_progress.py'}
        if native_callback.issubset(paths) and all(path in mission['paths'] for path in paths):
            return 'mission-conversation'
        if any(set(mission[key]).issubset(paths)
               for key in ('anchors', 'control_plan_anchors', 'continuation_anchors', 'entry_anchors', 'delivery_anchors',
                           'review_anchors', 'decision_source_anchors', 'review_context_anchors',
                           'delegated_receipt_anchors', 'delegation_request_anchors', 'binding_context_anchors')) and all(
                path in mission['paths'] or _control_path(path) for path in paths):
            return 'mission-conversation'
    instruction_manifest = Path(__file__).resolve().parents[1] / 'configs/development/instruction-admission-gate.json'
    if instruction_manifest.is_file():
        instruction = json.loads(instruction_manifest.read_text())
        if any(set(instruction[key]).issubset(paths)
               for key in ('anchors', 'recovery_anchors', 'takeover_anchors', 'handoff_anchors', 'history_anchors')) and all(
                path in instruction['paths'] or _control_path(path) for path in paths):
            return 'instruction-admission'
    native_chat_sources = {'configs/runtime/workbench-llm-profiles.json'} | {
        f'packages/capstone-agent/src/capstone_agent/{name}.py'
        for name in ('capacity_contract', 'general_pi_relay', 'general_pi_server', 'workbench_llm_profiles')}
    native_chat_paths = native_chat_sources | {
        f'packages/capstone-agent/tests/test_{name}.py'
        for name in ('general_pi_relay', 'general_pi_server', 'workbench_llm_profiles', 'relay_backpressure',
                     'native_session_profile', 'runtime', 'session_title_maintenance', 'session_title_summary')} | {
        source + 'session_title_summary.py', 'deploy/intranet/README.md', 'tools/tests/test_ci_scope.py'}
    policy_snapshot = {source + 'native_hosted_worker.py', agent + 'tests/test_native_session_profile.py'}
    if policy_snapshot <= set(paths) and all(
            path in policy_snapshot or path in {'tools/ci_scope.py', '.github/workflows/verify.yml'}
            or _control_path(path) for path in paths):
        return 'native-chat-request'
    profile_relay_anchors = {'configs/runtime/workbench-llm-profiles.json', source + 'workbench_llm_profiles.py', source + 'general_pi_server.py'}
    profile_catalog_anchors = {'configs/runtime/workbench-llm-profiles.json', agent + 'tests/test_workbench_llm_profiles.py'}
    endpoint_anchors = {
        'packages/capstone-agent/src/capstone_agent/general_pi_relay.py',
        'packages/capstone-agent/src/capstone_agent/general_pi_server.py',
        'packages/capstone-agent/tests/test_relay_backpressure.py',
    }
    relay_request_anchors = {source + 'general_pi_server.py', agent + 'tests/test_general_pi_relay.py'}
    relay_lease_anchors = {source + 'general_pi_relay.py', agent + 'tests/test_general_pi_relay.py'}
    if any(anchors.issubset(paths) for anchors in (native_chat_sources, profile_relay_anchors, profile_catalog_anchors, endpoint_anchors, relay_request_anchors, relay_lease_anchors)) and all(
            path in native_chat_paths or path in {'tools/ci_scope.py', '.github/workflows/verify.yml'}
            or _control_path(path) for path in paths):
        return 'native-chat-request'
    details_manifest = Path(__file__).resolve().parents[1] / 'configs/development/execution-details-gate.json'
    if details_manifest.is_file():
        details = json.loads(details_manifest.read_text())
        allowed = set(details['paths'])
        if set(details.get('answer_anchors', ())).issubset(paths):
            allowed.update(details.get('answer_paths', ()))
        diagnostic_paths = {
            source + 'general_pi_server.py', source + 'failure_delivery.py',
            agent + 'tests/test_general_pi_server.py', agent + 'tests/test_attempt_failure_delivery.py',
            'packages/capstone-app/src/ProcessCallTrace.tsx', 'packages/capstone-app/src/ProcessCallTrace.test.tsx',
            'packages/capstone-app/src/threadProjectionStore.ts', 'packages/capstone-app/src/threadProjectionStore.test.ts',
            'packages/capstone-app/src/processModelRequestPool.ts', 'packages/capstone-app/src/processModelRequestPool.test.ts',
            'packages/capstone-app/src/RequestPoolQueue.tsx', 'tools/ci_scope.py', 'tools/test_execution_details.sh',
        }
        if {source + 'general_pi_server.py', 'packages/capstone-app/src/threadProjectionStore.ts'} <= set(paths) and all(
                path in diagnostic_paths or _control_path(path) for path in paths):
            return 'execution-details'
        context_anchors = details.get('context_anchors', ())
        task_context_anchors = details.get('task_context_anchors', ())
        if ((context_anchors and set(context_anchors).issubset(paths))
                or (task_context_anchors and set(task_context_anchors).issubset(paths))) and all(
                path in allowed or path in details.get('context_paths', ()) or _control_path(path) for path in paths):
            return 'context-observation'
        if set(details['anchors']).issubset(paths) and all(
                path in allowed or _control_path(path) for path in paths):
            return 'execution-details'
    events_manifest = Path(__file__).resolve().parents[1] / 'configs/development/control-events-gate.json'
    if events_manifest.is_file():
        events = json.loads(events_manifest.read_text())
        if any(set(events[key]).issubset(paths) for key in ('anchors', 'store_anchors')) and all(
                path in events['paths'] or _control_path(path) for path in paths):
            return 'control-events'
    board_manifest = Path(__file__).resolve().parents[1] / 'configs/development/control-task-board-gate.json'
    if board_manifest.is_file():
        board = json.loads(board_manifest.read_text())
        if set(board['anchors']).issubset(paths) and all(
                path in board['paths'] or _control_path(path) for path in paths):
            return 'control-task-board'
    if control:
        if any(set(control[key]).issubset(paths)
               for key in ('anchors', 'host_anchors', 'store_anchors', 'reconcile_anchors', 'observation_anchors')) and all(
                path in control['paths'] or _control_path(path) for path in paths):
            return 'control-delegation'
    goal_manifest = Path(__file__).resolve().parents[1] / 'configs/development/agent-goal-gate.json'
    if goal_manifest.is_file():
        goal = json.loads(goal_manifest.read_text())
        if any(set(anchors).issubset(paths) for anchors in goal.get('anchor_sets', [goal['anchors']])) and all(
                path in goal['paths'] or _control_path(path) for path in paths):
            return 'agent-goal'
    pin_manifest = Path(__file__).resolve().parents[1] / 'configs/development/session-pins-gate.json'
    navigation_manifest = pin_manifest.with_name('session-navigation-gate.json')
    if navigation_manifest.is_file():
        navigation = json.loads(navigation_manifest.read_text())
        if any(set(anchors).issubset(paths) for anchors in navigation.get('anchor_sets', [navigation['anchors']])) and all(
                path in navigation['paths'] or _control_path(path) for path in paths):
            return 'session-navigation'
    if pin_manifest.is_file():
        pins = json.loads(pin_manifest.read_text())
        if set(pins['anchors']).issubset(paths) and all(
                path in pins['paths'] or _control_path(path) for path in paths):
            return 'session-pins'
    recovery_manifest = Path(__file__).resolve().parents[1] / 'configs/development/recoverable-tasks-gate.json'
    if recovery_manifest.is_file():
        recovery = json.loads(recovery_manifest.read_text())
        if any(set(anchors).issubset(paths) for anchors in recovery.get('anchor_sets', [recovery['anchors']])) and all(
                path in recovery['paths'] or _control_path(path) for path in paths):
            return 'recoverable-tasks'
    interruption_manifest = Path(__file__).resolve().parents[1] / 'configs/development/worker-interruption-gate.json'
    if interruption_manifest.is_file():
        interruption = json.loads(interruption_manifest.read_text())
        if any(set(anchors).issubset(paths) for anchors in interruption.get('anchor_sets', [interruption['anchors']])) and all(
                path in interruption['paths'] or _control_path(path) for path in paths):
            return 'worker-interruption'
    delivery_manifest = Path(__file__).resolve().parents[1] / 'configs/development/historical-inputs-gate.json'
    if delivery_manifest.is_file():
        delivery = json.loads(delivery_manifest.read_text())
        if set(delivery['anchors']).issubset(paths) and all(
                path in delivery['paths'] or _control_path(path) for path in paths):
            return 'historical-inputs'
    range_manifest = Path(__file__).resolve().parents[1] / 'configs/development/resource-ranges-gate.json'
    if range_manifest.is_file():
        ranges = json.loads(range_manifest.read_text())
        if any(set(group).issubset(paths) for key, group in ranges.items() if key == 'anchors' or key.endswith('_anchors')) and all(
                path in ranges['paths'] or _control_path(path) for path in paths):
            return 'resource-ranges'
    rows_manifest = Path(__file__).resolve().parents[1] / 'configs/development/result-rows-gate.json'
    if rows_manifest.is_file():
        rows = json.loads(rows_manifest.read_text())
        if any(set(rows[key]).issubset(paths) for key in ('anchors', 'delivery_anchors')) and all(
                path in rows['paths'] or _control_path(path) for path in paths):
            return 'result-rows'
    adoption_manifest = Path(__file__).resolve().parents[1] / 'configs/development/product-adoption-gate.json'
    if adoption_manifest.is_file():
        adoption = json.loads(adoption_manifest.read_text())
        if any(set(adoption[key]).issubset(paths) for key in ('anchors', 'source_anchors', 'report_anchors', 'stream_anchors')) and all(
                path in adoption['paths'] or _control_path(path) for path in paths):
            return 'product-adoption'
    reference_manifest = Path(__file__).resolve().parents[1] / 'configs/development/product-references-gate.json'
    if reference_manifest.is_file():
        references = json.loads(reference_manifest.read_text())
        if any(set(group).issubset(paths) for key, group in references.items() if key == 'anchors' or key.endswith('_anchors')) and all(
                path in references['paths'] or _control_path(path) for path in paths):
            return 'product-references'
    manifest = Path(__file__).resolve().parents[1] / 'configs/development/architecture-retirement-gate.json'
    if manifest.is_file():
        retirement = json.loads(manifest.read_text())
        if set(retirement['anchors']).issubset(paths) and set(paths).issubset(retirement['paths']):
            return 'architecture-retirement'
    if {'tools/native_presentation_layout.py', 'tools/tests/test_presentation_library_render.py'} <= set(paths) and all(
        path in {'tools/native_presentation_layout.py', 'tools/native_report.py',
                 'tools/tests/test_presentation_library_render.py',
                 'tools/tests/test_ci_presentation_library.py', 'tools/ci_scope.py', '.github/workflows/verify.yml'}
        or _control_path(path) for path in paths
    ):
        return 'presentation-renderer'
    if presentation_library_paths(paths):
        return 'presentation-library'
    if execution_lifecycle_paths(paths, deployment=execution_lifecycle_deployment):
        return 'execution-lifecycle'
    if gateway_adapter_paths(paths):
        return 'gateway-adapter'
    research_bridge_test = 'packages/capstone-agent/tests/test_native_research_bridge.py'
    research_bridge_paths = {
        research_bridge_test,
        'packages/capstone-agent/tests/fixtures/research-sdk-offline.mjs',
        'tools/ci_scope.py', 'tools/tests/test_ci_scope.py', '.github/workflows/verify.yml',
    }
    if research_bridge_test in paths and all(
        path in research_bridge_paths or _control_path(path) for path in paths
    ):
        return 'research-bridge'
    if gateway_event_paths(paths):
        return 'gateway-events'
    if gateway_capabilities_paths(paths):
        return 'gateway-capabilities'
    if session_capacity_paths(paths, deployment=session_capacity_deployment):
        return 'session-capacity'
    if any(_app_path(path) for path in paths) and all(_app_path(path) or _control_path(path) for path in paths):
        return 'app'
    composition_sources = {
        'packages/capstone-agent/src/capstone_agent/resources/tool-composition-worker.mjs',
        'packages/capstone-agent/src/capstone_agent/resources/tool-composition.mjs',
        'packages/capstone-agent/src/capstone_agent/resources/gateway-tool-use.mjs',
        'packages/capstone-agent/src/capstone_agent/resources/general-tool-discovery.mjs',
    }
    composition_files = {
        *composition_sources, 'packages/capstone-agent/tests/fixtures/tool-composition.test.mjs',
        'packages/capstone-agent/tests/fixtures/tool-discovery.test.mjs',
        'tools/ci_scope.py', 'tools/tests/test_ci_gateway_bindings.py', '.github/workflows/verify.yml',
    }
    if (target == 'dev' and not release and composition_sources.intersection(paths)
            and all(path in composition_files or _control_path(path) for path in paths)):
        return 'tool-composition'
    paged_export_files = {
        'packages/capstone-agent/src/capstone_agent/data_gateway_mcp.py',
        'packages/capstone-agent/src/capstone_agent/general_pi_executor.py',
        'packages/capstone-agent/src/capstone_agent/general_pi_server.py',
        'packages/capstone-agent/src/capstone_agent/general_pi_storage.py',
        'packages/capstone-agent/src/capstone_agent/resources/general-sdk.mjs',
        'packages/capstone-agent/src/capstone_agent/resources/observation-data.mjs',
        'packages/capstone-agent/src/capstone_agent/resources/semantic-data-context.mjs',
        'packages/capstone-agent/src/capstone_agent/resources/tool-composition-worker.mjs',
        'packages/capstone-agent/src/capstone_agent/resources/tool-composition.mjs',
        'packages/capstone-agent/tests/fixtures/observation-data.test.mjs',
        'packages/capstone-agent/tests/fixtures/tool-composition.test.mjs',
        'packages/capstone-agent/tests/test_data_gateway_mcp.py',
        'packages/capstone-agent/tests/test_general_pi_server.py',
        'packages/capstone-agent/tests/test_incremental_artifacts.py',
        'packages/capstone-app/src/NativeArtifactsWorkspace.test.tsx',
        'packages/capstone-app/src/NativeArtifactsWorkspace.tsx',
        'packages/capstone-app/src/ThreadProductsWorkspace.tsx',
        'packages/capstone-app/src/csvMarkdown.ts',
        'tools/ci_scope.py', 'tools/tests/test_ci_gateway_bindings.py', '.github/workflows/verify.yml',
    }
    exploration_files = paged_export_files | {
        'packages/capstone-agent/tests/fixtures/structured-tool-batches.test.mjs',
        'packages/capstone-agent/tests/fixtures/verify-large-exploration-slice.mjs',
    }
    if (target == 'dev' and not release and code_mode_deployment and 'compose.yaml' in paths
            and composition_sources.intersection(paths)
            and all(path in exploration_files or _control_path(path)
                    or path in {'compose.yaml', 'deploy/local.env.example'}
                    for path in paths)):
        return 'tool-composition'
    if (target == 'dev' and not release and composition_sources.intersection(paths)
            and any(_app_path(path) for path in paths)
            and all(path in paged_export_files or _control_path(path) for path in paths)):
        return 'tool-composition'
    if gateway_bindings_paths(paths, deployment=gateway_bindings_deployment,
                              startup=gateway_bindings_startup,
                              slice_discovery=gateway_slice_discovery):
        return 'gateway-bindings'
    if gateway_controls_paths(paths, deployment=gateway_deployment):
        return 'gateway-controls'
    gate = _scoped_gate(paths, target=target, release=release,
                        runtime_dependencies=runtime_dependencies, source_topology=source_topology)
    if gate == 'product' and all(_workbench_path(path) for path in paths):
        return 'workbench'
    return gate


def packaged_research_resources_only(paths: list[str], base: str, head: str) -> bool:
    package = 'packages/capstone-agent/'
    manifest = package + 'pyproject.toml'
    names = ('research-tools.mjs', 'model-request-capture.mjs', 'research-context-window.mjs')
    resources = {package + 'src/capstone_agent/resources/' + name for name in names}
    if manifest not in paths or not resources.intersection(paths) or not set(paths) <= resources | {
        manifest, 'tools/ci_scope.py', '.github/workflows/verify.yml'
    }:
        return False
    documents = []
    for revision in (base, head):
        doc = tomllib.loads(subprocess.check_output(['git', 'show', f'{revision}:{manifest}'], text=True))
        doc['tool']['hatch']['build'].pop('targets', None)
        documents.append(doc)
    return documents[0] == documents[1]


def backend_extension_install_only(paths: list[str], base: str, head: str) -> bool:
    build_files = {'Dockerfile', '.dockerignore'}
    if 'Dockerfile' not in paths or not set(paths) <= build_files | {
        'tools/tests/test_image_layer_order.py', 'tools/tests/test_ci_scope.py',
        'tools/ci_scope.py', '.github/workflows/verify.yml'
    }:
        return False
    def source(revision: str, path: str) -> str:
        return subprocess.check_output(['git', 'show', f'{revision}:{path}'], text=True)
    before = source(base, 'Dockerfile')
    after = source(head, 'Dockerfile')
    if '.dockerignore' not in paths:
        installer = 'RUN UV_PYTHON_INSTALL_DIR=/app/.grid-agent/runtime/python'
        mount = 'RUN --mount=type=cache,id=capstone-python-downloads,target=/root/.cache/uv'
        replacement = mount + ' ' + chr(92) + '\n    ' + installer.removeprefix('RUN ')
        return before.count(installer) == 1 and after == before.replace(installer, replacement)
    lines = [line for line in before.splitlines() if 'packages/pi-grid-tools' not in line]
    expected = '\n'.join(line.removesuffix(' ' + chr(92)) if line.strip().startswith(
        'npm ci --prefix packages/pi-capability-tools') else line for line in lines) + '\n'
    ignore = source(head, '.dockerignore').splitlines(keepends=True)
    return (after == expected and ignore.count('packages/pi-grid-tools\n') == 1
            and ''.join(line for line in ignore if line != 'packages/pi-grid-tools\n') == source(base, '.dockerignore'))


def application_metadata_only(paths: list[str], base: str, head: str) -> bool:
    """Keep resolved dependency changes on the normal product gate."""
    for owner in ('pandapower-application', 'pypsa-agent'):
        path = f'packages/{owner}/uv.lock'
        if path not in paths:
            return False
        records = []
        manifests = []
        for revision in (base, head):
            manifest_path = f'packages/{owner}/pyproject.toml'
            manifest = tomllib.loads(subprocess.check_output(['git', 'show', f'{revision}:{manifest_path}'], text=True))
            manifest['project'].pop('dependencies')
            manifest.get('tool', {}).get('uv', {}).pop('sources', None)
            manifests.append(manifest)
            lock = tomllib.loads(subprocess.check_output(['git', 'show', f'{revision}:{path}'], text=True))
            for package in lock['package']:
                if package['name'] == owner:
                    package.pop('dependencies', None)
                    package.get('metadata', {}).pop('requires-dist', None)
            records.append(lock)
        if records[0] != records[1] or manifests[0] != manifests[1]:
            return False
    return True


def accepted_release_backflow(base: str, head: str) -> bool:
    """Reuse accepted source checks only for an exact tagged-main return."""
    def git(*arguments: str) -> str:
        return subprocess.check_output(['git', *arguments], text=True,
                                       stderr=subprocess.DEVNULL).rstrip('\n')

    try:
        version = tomllib.loads(git('show', f'{head}:pyproject.toml'))['project']['version']
        if not isinstance(version, str) or not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version):
            return False
        tag = 'refs/tags/v' + version
        main_source = git('rev-parse', '--verify', 'refs/remotes/origin/main^{commit}')
        if git('cat-file', '-t', tag) != 'tag' or git('rev-parse', tag + '^{commit}') != main_source:
            return False
        # Use the actual target base, not its merge-base: independent dev work
        # must retain its normal integration checks.
        git('merge-base', '--is-ancestor', base, main_source)
        git('merge-base', '--is-ancestor', main_source, head)
        changed = git('diff', '--no-renames', '--name-only', '-z', main_source, head, '--')
        return all(_control_path(path) for path in changed.split('\0') if path)
    except (subprocess.CalledProcessError, KeyError, TypeError, tomllib.TOMLDecodeError):
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--target", default="dev")
    parser.add_argument("--release", action="store_true")
    parser.add_argument("--check-docs", action="store_true")
    args = parser.parse_args()
    target_base = args.base
    # A target branch may contain independent commits. Scope only the proposed
    # branch delta, as a PR does, rather than treating target-only files as removals.
    args.base = subprocess.check_output(
        ['git', 'merge-base', args.base, args.head], text=True).strip()
    # Include both names of a rename so moving product code into docs is not a shortcut.
    output = subprocess.check_output(["git", "diff", "--no-renames", "--name-only", "-z",
                                      args.base, args.head, "--"], text=True)
    paths = [p for p in output.split("\0") if p]
    if args.check_docs:
        check_document_links(Path.cwd(), paths)
        print("Changed Markdown file links passed")
    else:
        if args.target == 'dev' and not args.release and accepted_release_backflow(target_base, args.head):
            print('governance')
            return
        if args.target == 'dev' and not args.release and packaged_research_resources_only(paths, args.base, args.head):
            print('research-resource-packaging')
            return
        if args.target == 'dev' and not args.release and backend_extension_install_only(paths, args.base, args.head):
            print('backend-extension-install')
            return
        manifests = {f'packages/{owner}/{name}' for owner in ('pandapower-application', 'pypsa-agent')
                     for name in ('pyproject.toml', 'uv.lock')}
        if (args.target == 'dev' and not args.release and manifests <= set(paths)
                and set(paths) <= manifests | {'tools/ci_scope.py', '.github/workflows/verify.yml'}
                and application_metadata_only(paths, args.base, args.head)):
            print('application-metadata')
            return
        print(classify(paths, target=args.target, release=args.release,
                       execution_chain_inputs=execution_chain_diff(paths, args.base, args.head),
                       work_harness_deployment=work_harness_deployment_diff(paths, args.base, args.head),
                       code_mode_deployment=code_mode_deployment_diff(paths, args.base, args.head),
                       debug_deployment=debug_deployment_diff(paths, args.base, args.head),
                       execution_lifecycle_deployment=execution_lifecycle_deployment_diff(paths, args.base, args.head),
                       session_capacity_deployment=session_capacity_deployment_diff(paths, args.base, args.head),
                       gateway_bindings_startup=gateway_bindings_startup_diff(paths, args.base, args.head),
                       gateway_slice_discovery=gateway_slice_discovery_diff(paths, args.base, args.head),
                       gateway_bindings_deployment=gateway_bindings_deployment_diff(paths, args.base, args.head),
                       gateway_deployment=gateway_deployment_diff(paths, args.base, args.head),
                       runtime_dependencies=runtime_dependency_diff(paths, args.base, args.head),
                       source_topology=source_topology_diff(paths, args.base, args.head)))


def is_ignored_delivery_link(root: Path, document: Path, target: str) -> bool:
    """Allow absent operator delivery artifacts, never absent repository docs."""
    if target.startswith("/") or not re.fullmatch(r"[A-Za-z0-9._/-]+", target):
        return False
    parts = target.split("/")
    while parts and parts[0] in {".", ".."}:
        parts.pop(0)
    if not parts or any(not part or part.startswith(".") for part in parts):
        return False
    candidate = document.parent / target
    if any(path.is_symlink() for path in (candidate, *candidate.parents)):
        return False
    root = root.resolve()
    resolved = candidate.resolve()
    if not resolved.is_relative_to(root / "runs/user-local-offline"):
        return False
    relative = resolved.relative_to(root)
    if any(part.startswith(".") for part in relative.parts):
        return False
    if resolved.name != "README.md" and not resolved.name.endswith((".tar.gz", ".tar.gz.sha256")):
        return False
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "check-ignore", "-q", "--", relative.as_posix()],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def check_document_links(root: Path, paths: list[str]) -> None:
    root = root.resolve()
    missing = []
    for path in paths:
        file = root / path
        if not path.endswith(".md") or not file.is_file():
            continue
        text = re.sub(r"```.*?```", "", file.read_text(), flags=re.S)
        for target in re.findall(r"\[[^\]]*\]\(([^)]+)\)", text):
            target = target.strip().strip("<>").split("#", 1)[0]
            if not target or re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:", target) or target.startswith("/"):
                continue
            if not (file.parent / unquote(target)).exists() and not is_ignored_delivery_link(root, file, target):
                missing.append(f"{path}: {target}")
    if missing:
        raise ValueError("Missing relative document links: " + "; ".join(missing))


if __name__ == "__main__":
    main()
