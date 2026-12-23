import pytest

from capstone_agent.product_delivery_policy import (
    admit_publish_role,
    admit_seal_event,
    select_unique_primary_index,
    settle_table_delivery,
)


def test_pd1_scratch_never_publishes():
    assert admit_publish_role(False, True, "completed", "none", False) == "reject"
    assert admit_publish_role(False, True, "completed", "primary", False) == "reject"
    assert admit_publish_role(False, True, "running", "support", False) == "reject"


def test_pd2_second_primary_demotes_to_support():
    assert admit_publish_role(True, False, "completed", "primary", False) == "primary"
    assert admit_publish_role(True, False, "completed", "primary", True) == "support"


def test_pd3_running_never_gets_primary():
    assert admit_publish_role(True, False, "running", "primary", False) == "none"
    assert admit_publish_role(True, False, "running", "support", False) == "support"


def test_pd4_terminal_seal_is_idempotent():
    assert admit_seal_event(True, False) == "emit"
    assert admit_seal_event(True, True) == "noop"
    assert admit_seal_event(False, False) == "emit"


def test_pd6_missing_required_table_forces_limited():
    assert settle_table_delivery(True, False, False, False) == "limited"
    assert settle_table_delivery(False, True, False, False) == "limited"
    assert settle_table_delivery(True, True, True, False) == "completed"
    assert settle_table_delivery(True, False, False, True) == "completed"
    assert settle_table_delivery(False, False, False, False) == "completed"


def test_select_unique_primary_total_order():
    candidates = [
        {"path": "power_long.csv", "size_bytes": 52_417_266, "declared_index": 0},
        {"path": "station_max_peak_valley_ranking.csv", "size_bytes": 3_187, "declared_index": 1},
    ]
    assert select_unique_primary_index(candidates, requires_table_delivery=True) == 1
    assert select_unique_primary_index(candidates, requires_table_delivery=False) == 0
