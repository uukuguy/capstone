"""Concrete witnesses for the Reader.handoff refinement boundary."""

from capstone_agent.reader_handoff import Product, handoff


def test_preserve_the_ordered_result_source_and_section():
    one = Product("analysis", "receipt-1", "table-1")
    two = Product("comparison", "receipt-2", "table-2")
    selected = [one, two]
    assert handoff(selected, [one, two], True, ["inspect"], "inspect")
    assert handoff(selected, [one, two], False, [], None)
    for wrong in ([one], [one, one, two], [two, one], [one, two._replace(source=one.source)],
                  [one, two._replace(section=one.section)], [one, two._replace(result=one.result)]):
        assert not handoff(selected, wrong, False, [], None)
    assert not handoff(selected, selected, True, ["inspect"], None)
    assert not handoff(selected, selected, True, ["inspect"], "publish")
    assert not handoff(selected, selected, False, ["inspect"], "publish")
    assert handoff([], [], True, ["provide data"], "provide data")
