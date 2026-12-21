import pytest

from experiment import run


@pytest.mark.parametrize("fail", [False, True])
def test_planned_and_direct_paths_use_identical_operations(fail):
    def compute(value):
        if fail:
            raise TimeoutError
        return sum(value)

    steps = dict(bind=lambda _: "1,2", decode=lambda s: s.split(","),
                 parse=lambda xs: list(map(int, xs)), validate=lambda xs: tuple(xs),
                 compute=compute, verify=lambda n: n if n > 0 else None)
    direct, planned = [run(steps, planned=flag) for flag in (False, True)]
    assert direct["value"] == planned["value"] == (None if fail else 3)
    assert direct["outcome"] == planned["outcome"] == ("limited" if fail else "complete")
    assert direct["executed"] == planned["executed"] == list(steps)[:5 if fail else 6]
    assert direct["claims"] == (6 if fail else 7)
    assert planned["claims"] == 2
    assert planned["dispatched"] == len(planned["executed"])
    assert direct["dispatched"] == 0
    admitted = run(steps, planned=True, admitted=True)
    assert admitted["executed"] == planned["executed"]
    assert admitted["value"] == planned["value"] and admitted["outcome"] == planned["outcome"]
    assert admitted["claims"] == 1 and admitted["dispatched"] == len(admitted["executed"])
    assert admitted["limits"] == (["verify"] if fail else [])
    contracted = run(steps, planned=True, admitted=True, contracted=True)
    assert contracted == dict(admitted, limits=["deliverable"] if fail else [])
