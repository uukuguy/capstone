from tools.ci_scope import classify


def test_navigation_gate_covers_shared_catalog_consumers_without_solver_scope():
    paths = ['packages/capstone-app/src/SessionNavigation.tsx',
             'packages/capstone-app/src/sessionCatalog.ts',
             'packages/capstone-app/src/SessionNavigation.test.tsx',
             'configs/development/session-navigation-gate.json',
             'tools/test_session_navigation.sh',
             'tools/tests/test_ci_session_navigation.py']
    assert classify(paths) == 'session-navigation'
    assert classify(paths, target='main') == 'release'
    assert classify(paths + ['packages/capstone-agent/src/capstone_agent/general_pi.py']) != 'session-navigation'
    assert classify(paths + ['packages/capstone-app/src/OtherPanel.tsx']) != 'session-navigation'


def test_compatible_work_restoration_uses_only_entry_and_navigation_consumers():
    paths = ['packages/capstone-app/src/ThreadWorkAdapter.tsx',
             'packages/capstone-app/src/ThreadWorkExecution.test.tsx',
             'configs/development/session-navigation-gate.json',
             'tools/tests/test_ci_session_navigation.py']
    assert classify(paths) == 'session-navigation'
    assert classify(paths, target='main') == 'release'
    assert classify(paths + ['packages/capstone-agent/src/capstone_agent/thread_work.py']) != 'session-navigation'


def test_persistent_workspace_frame_uses_only_navigation_direct_consumers():
    paths = ['packages/capstone-app/src/' + name for name in [
        'WorkspaceNavigationFrame.tsx', 'workspaceNavigationContext.ts',
        'workspaceNavigation.css', 'ThreadWorkspace.tsx', 'ThreadLiveEntry.tsx',
        'ThreadLiveEntry.test.tsx', 'ThreadWorkAdapter.tsx', 'WorkspaceSessionEntry.tsx']]
    assert classify(paths) == 'session-navigation'
    assert classify(paths, target='main') == 'release'
    assert classify(paths + ['packages/capstone-app/src/OtherPanel.tsx']) != 'session-navigation'


def test_complete_history_restoration_uses_the_session_navigation_gate():
    paths = ['packages/capstone-app/src/' + name for name in [
        'threadProjectionStore.ts', 'threadProjectionStore.test.ts',
        'CapstoneAssistantThread.tsx', 'CapstoneAssistantThread.test.tsx',
        'threadClient.ts', 'threadClient.test.ts', 'threadHistory.ts', 'threadHttpTransport.ts', 'threadHttpTransport.test.ts',
        'ThreadWorkAdapter.tsx', 'instructionProducts.ts']]
    paths += ['configs/development/session-navigation-gate.json', 'tools/test_session_navigation.sh']
    paths += ['packages/capstone-agent/src/capstone_agent/' + name for name in ['thread_management.py', 'host_api.py', 'thread_service.py']]
    paths += ['packages/capstone-agent/tests/test_attempt_records.py', 'packages/capstone-agent/tests/test_thread_postgres.py']
    assert classify(paths) == 'session-navigation'
    assert classify(paths + ['packages/capstone-agent/src/capstone_agent/delegated_runtime.py']) != 'session-navigation'
