import pytest

from capstone_agent.data_profiling import profile_table_data


def test_time_coverage_orders_and_deduplicates_instants():
    result = profile_table_data(['t'], [
        ['2026-12-12T01:00:00+08:00'], ['2026-12-11T20:00:00Z'],
        ['2026-12-11T17:00:00Z'],
    ])
    coverage = result['time_coverage']
    assert coverage['min_timestamp'] in {'2026-12-12T01:00:00+08:00', '2026-12-11T17:00:00Z'}
    assert coverage['max_timestamp'] == '2026-12-11T20:00:00Z'
    assert coverage['distinct_timestamps'] == 2


@pytest.mark.parametrize(('values', 'reason'), [
    (['2026-12-12T01:00:00'], 'timezone_missing'),
    (['2026-12-12', '2026-12-12T01:00:00Z'], 'mixed_time_types'),
    (['2026-12-12T01:00:00Z', 'invalid'], 'invalid_time_value'),
    (['2026-12-12T01:00:00Z', '2026-12-12T01:00:00'], 'mixed_time_types'),
])
def test_uncertain_coverage_is_not_reported(values, reason):
    result = profile_table_data(['t'], [[v] for v in values], time_column='t')
    assert result['time_coverage'] is None
    assert reason in result['time_coverage_limitations']


def test_missing_explicit_column_does_not_fall_back():
    result = profile_table_data(['t'], [['2026-12-12']], time_column='missing')
    assert result['time_coverage'] is None
    assert result['time_coverage_limitations'] == ['time_column_not_found']
