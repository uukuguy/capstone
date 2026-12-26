from hashlib import sha256
import pytest
from capstone_agent.product_index_process import parse_isolated
from test_product_block_identity import selection


def run(content=b'paragraph\n', **overrides):
    parent = {**selection()['parent_ref'], 'digest':sha256(content).hexdigest()}
    budgets = dict(max_input_bytes=1024, max_blocks=10, max_output_bytes=8192,
                   wall_seconds=10, cpu_seconds=5, max_rss_bytes=512*1024*1024)
    return parse_isolated(parent, content, **{**budgets, **overrides})


def test_real_child_returns_exact_paragraph_index():
    result = run()
    assert len(result['blocks']) == 1
    assert result['blocks'][0]['content_digest'] == sha256(b'paragraph\n').hexdigest()


def test_wall_deadline_stops_real_child():
    with pytest.raises(ValueError, match='deadline'):
        run(wall_seconds=0.001)


def test_output_budget_stops_publication():
    with pytest.raises(ValueError):
        run(max_output_bytes=10)


def test_invalid_budgets_reject_before_spawn():
    with pytest.raises(ValueError, match='budget'):
        run(max_rss_bytes=0)


def test_rss_supervision_stops_child_over_budget():
    with pytest.raises(ValueError, match='memory budget'):
        run(max_rss_bytes=1)


def test_linux_rss_does_not_require_ps(monkeypatch):
    from capstone_agent import product_index_process as module
    monkeypatch.setattr(module.sys, 'platform', 'linux')
    monkeypatch.setattr(module.Path, 'read_text', lambda self: 'Name:\tpython\nVmRSS:\t123 kB\n')
    assert module._rss_bytes(123, 0) == 123*1024


def test_exit_race_requires_sample_and_confirmed_termination(monkeypatch):
    from capstone_agent import product_index_process as module

    class Child:
        pid = 123
        ready = False

        def poll(self):
            return None

        def wait(self, timeout):
            assert 0 < timeout <= module._SAMPLE_PERIOD
            if not self.ready:
                raise module.subprocess.TimeoutExpired('isolated parser', timeout)
            return 0

    child = Child()
    monkeypatch.setattr(module.time, 'sleep', lambda seconds: None)
    monkeypatch.setattr(module, '_rss_bytes', lambda *args: next(readings))
    for samples in ([None], [128, None]):
        readings = iter(samples)
        with pytest.raises(ValueError, match='memory observation unavailable'):
            module._supervise(child, module.time.monotonic() + 2, 256)
    child.ready = True
    readings = iter([128, None])
    module._supervise(child, module.time.monotonic() + 2, 256)


def test_index_parser_does_not_import_host_services():
    import subprocess
    import sys
    subprocess.run([sys.executable, '-c', (
        'import sys; import capstone_agent.product_blocks; '
        'assert {"capstone_agent.thread_service", "fastapi", "capstone_agent.thread_products"}.isdisjoint(sys.modules)'
    )], check=True)
