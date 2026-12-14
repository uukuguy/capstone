from tools.ci_scope import classify


def test_ci_scope_routes_artifacts_paths_to_focused_gate():
    paths = [
        'services/capstone-artifacts/capstone-host/src/isolation.ts',
        'packages/capstone-agent/src/capstone_agent/artifacts_store.py',
        'packages/capstone-agent/src/capstone_agent/artifacts_sources.py',
        'packages/capstone-agent/tests/test_artifacts_sources.py',
        'packages/capstone-app/src/ArtifactStudioWorkspace.tsx',
        'packages/capstone-app/src/ArtifactSourcesDrawer.tsx',
        'packages/capstone-app/src/ArtifactSourcesDrawer.test.tsx',
        'packages/capstone-app/src/ArtifactCopilotScene.tsx',
        'packages/capstone-app/src/ThreadWorkspace.tsx',
        'packages/capstone-app/src/NativeArtifactsWorkspace.tsx',
        'configs/runtime/general-pi/skills/capstone-artifacts/SKILL.md',
        'scripts/verify_capstone_artifacts_m2.sh',
        'scripts/verify_capstone_artifacts_m3.sh',
        'tools/ci_scope.py',
        'tools/tests/test_artifacts_ci_scope.py',
        '.github/workflows/verify.yml',
    ]
    assert classify(paths) == 'capstone-artifacts'
    assert classify(paths, target='main') == 'release'
    assert classify(paths + ['packages/grid-simulator/pyproject.toml']) == 'product'
