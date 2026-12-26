"""Exercise the real native worker/package path in the ordinary Python gate."""
from pathlib import Path
import subprocess


def test_real_tool_composition_and_semantic_package_contracts():
    fixtures = Path(__file__).parent / 'fixtures'
    # Bound each test separately. The six suites launch over a hundred real
    # worker scenarios and should not consume one another's 20 s timeout.
    result = subprocess.run(['node', '--test', '--test-timeout=20000', str(fixtures / 'tool-composition.test.mjs'),
        str(fixtures / 'structured-tool-batches.test.mjs'),
        str(fixtures / 'decision-replay.test.mjs'),
        str(fixtures / 'tool-call-scheduler.test.mjs'),
        str(fixtures / 'semantic-data-context.test.mjs'), str(fixtures / 'observation-data.test.mjs')], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
