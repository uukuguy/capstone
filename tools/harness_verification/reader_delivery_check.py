"""Compare every decision with isolated host code and reject incorrect guards."""
from itertools import product
from pathlib import Path
import subprocess

from capstone_agent.answer_layout import decide_reader, reader_disposition
from lean_check import checked_source, lean_binary, reject_mutations, verify_proofs

SPEC = Path(__file__).with_name('ReaderDelivery.lean')
PROOFS = {'publishExact', 'correctionExact', 'savedExact', 'sealedStable',
          'noDraft', 'sealOnce', 'noReplay', 'retains'}
FAULTS = [
    ('publishExact', 'if admitted then', 'if admitted || saved then'),
    ('correctionExact', '!sealed && correctable', 'correctable'),
    ('correctionExact', '!sealed && correctable', '!sealed'),
    ('savedExact', 'if saved then .saved', 'if !saved then .saved'),
    ('noDraft', '= .publish\n', '!= .publish\n'),
    ('sealOnce', '| some _ => s', '| some _ => {s with body := none}'),
    ('noReplay', 'canCorrect := false', 'canCorrect := true'),
    ('retains', 'body := some text', 'body := some text, evidence := []'),
]


def main():
    if not __debug__:
        raise RuntimeError('Assertions required')
    lean = lean_binary()
    source = checked_source(SPEC)
    output = subprocess.check_output([lean, '--run', str(SPEC)], text=True, timeout=45)
    lines = verify_proofs(output.splitlines(), 'ReaderDelivery', PROOFS)
    for bits, line in zip(product((False, True), repeat=4), lines, strict=True):
        admitted, sealed, correctable, saved = bits
        args = dict(sealed=sealed, correctable=correctable, saved=saved)
        action = reader_disposition(admitted=admitted, **args)
        assert line == ' '.join(str(b).lower() for b in bits) + ' ReaderDelivery.Action.' + action, line
        for candidate in (['body', '<capstone-answer>body</capstone-answer>', '{"answer":"body"}']
                          if admitted else ['{"answer":', '<capstone-work>x</capstone-work>', '']):
            response = decide_reader(candidate, core=False, **args)
            assert response.action == action
            assert (response.bundle.answer if response.bundle else None) == ('body' if admitted else None)
    reject_mutations(lean, source, FAULTS, 'ReaderDelivery')
    print(f'Reader delivery verified {len(PROOFS)} theorems, {len(lines)} decisions and 48 host projections.')


if __name__ == '__main__':
    main()
