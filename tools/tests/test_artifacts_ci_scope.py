from tools.ci_scope import classify


def test_ci_scope_routes_artifacts_paths_to_focused_gate():
    paths = [
        'services/capstone-artifacts/capstone-host/src/isolation.ts',
        'packages/capstone-agent/src/capstone_agent/artifacts_store.py',
        'packages/capstone-app/src/ArtifactStudioWorkspace.tsx',
        'tools/ci_scope.py',
        'tools/tests/test_artifacts_ci_scope.py',
        '.github/workflows/verify.yml',
    ]
    assert classify(paths) == 'capstone-artifacts'
    assert classify(paths, target='main') == 'release'
    assert classify(paths + ['packages/grid-simulator/pyproject.toml']) == 'product'
