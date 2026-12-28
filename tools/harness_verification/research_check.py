"""Audit Lean proofs and compare complete small input domains to the live guards."""
from itertools import product
import json
from pathlib import Path
import subprocess

from capstone_agent.conversation_entry import _Completion
from lean_check import checked_source, lean_binary, reject_mutations, verify_proofs

SPEC = Path(__file__).with_name('ResearchRecovery.lean')
PROOFS = {'batchExact', 'planningExact', 'reviewExact', 'receiptScope', 'retryExact', 'fresh', 'stale', 'preserves', 'trace', 'successExact'}
FAULTS = [
    ('batchExact', 'count ≤ 4', 'count ≤ 5'),
    ('batchExact', '&& unique && allowed', '&& unique'),
    ('planningExact', '!offered.isEmpty && offered.all id', 'offered.all id'),
    ('reviewExact', 'packet && !retry', 'packet'),
    ('reviewExact', 'finish && revise', 'finish'),
    ('receiptScope', 'then childIssued else', 'then parentIssued else'),
    ('retryExact', 'failed && exact && sources', 'failed && sources'),
    ('retryExact', 'sources && stable && budget', 'sources && budget'),
    ('stale', 'receipt == s.revision', 'receipt ≤ s.revision'),
    ('fresh', '⟨s.revision + 1, none⟩', '⟨s.revision, none⟩'),
    ('successExact', 'current && known && drained', 'current && drained'),
]


def directory(count, dense, unique, allowed):
    frame = _Completion(lambda _: None)
    calls = [{'index': i if dense else i + 1, 'id': f'call-{i}' if unique else ('call-0' if count > 1 else ''),
              'function': {'name': 'agent_open_tools' if allowed or i + 1 < count else 'unknown',
                           'arguments': '{"query":"lookup"}'}} for i in range(count)]
    try:
        frame.feed({'choices': [{'delta': {'tool_calls': calls}, 'finish_reason': 'tool_calls'}]})
        result = frame.finish(None)
    except ValueError:
        return False
    return result.search == 'lookup' and result.answer is None


def main():
    if not __debug__:
        raise RuntimeError('Assertions required')
    lean = lean_binary()
    source = checked_source(SPEC)
    output = subprocess.check_output([lean, '--run', str(SPEC)], text=True, timeout=45)
    lines = verify_proofs(output.splitlines(), 'ResearchRecovery', PROOFS)
    bits = (False, True)
    remaining = {('directory', n, *args) for n in range(6) for args in product(bits, repeat=3)}
    for name, size in [('ready', 4), ('retry', 5), ('planning', 3), ('receipt', 3), ('review', 7)]:
        remaining.update((name, *args) for args in product(bits, repeat=size))
    sdk = []
    for line in lines:
        name, *fields = line.split()
        *values, expected = map(json.loads, fields)
        assert type(expected) is bool
        remaining.remove((name, *values))
        if name == 'directory':
            assert directory(*values) is expected, line
        else:
            sdk.append([name, values, expected])
    assert not remaining, remaining
    subprocess.run(['node', SPEC.with_name('research_replay.mjs')], input=json.dumps({'checks': sdk}),
                   check=True, text=True, timeout=30)
    reject_mutations(lean, source, FAULTS, 'ResearchRecovery')
    print(f'Research recovery verified {len(PROOFS)} theorems and {len(lines)} Python and JS decisions.')


if __name__ == '__main__':
    main()
