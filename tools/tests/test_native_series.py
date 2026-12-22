"""Known signals and damaged input. No provider or user fixtures."""
from datetime import datetime, timedelta
from hashlib import sha256
import importlib.util
import json
from math import cos, exp, pi, sin
import os
from pathlib import Path
import subprocess
import sys

import pytest

SOURCE = Path(__file__).resolve().parents[2] / "packages/capstone-agent/src/capstone_agent/native_series.py"
spec = importlib.util.spec_from_file_location("series", SOURCE)
assert spec is not None and spec.loader is not None
series = importlib.util.module_from_spec(spec)
spec.loader.exec_module(series)


def sample(tmp_path, *, rate=40, seconds=80, peak=1.25, decay=.0, irregular=False, encoding="gb18030"):
    start = datetime(2023, 1, 1)
    path = tmp_path / "unknown name ' data.csv"
    rows = ['时间,seconds,subsecond,channels-A,channels-B,flat']
    for i in range(seconds * rate):
        at = (i + int(irregular and i >= seconds * rate // 2)) / rate
        stamp = (start + timedelta(seconds=at)).strftime('%Y/%m/%d_%H:%M:%S.%f')
        a = 42 + 3 * exp(-decay * at) * sin(2 * pi * peak * at)
        b = 4 * cos(2 * pi * 4 * at)
        rows.append(f"{stamp},{123456+int(at)},{round(1000 * (at-int(at)))},{a},{b},0")
    path.write_bytes(("\n".join(rows) + "\n").encode(encoding))
    return path


def analyze(path, /, **options):
    return series.analyze(path, sha256(path.read_bytes()).hexdigest(), options)


@pytest.mark.parametrize('rate,peak', [(40, 1.25), (20, .375), (80, 7.5)])
def test_frequencies_cross_checked_against_direct_transform(tmp_path, rate, peak):
    result = analyze(sample(tmp_path, rate=rate, peak=peak), band_hz=[.15, 8.0])
    assert result['sample_rate_hz'] == pytest.approx(rate)
    assert result['samples'] == result['source_rows'] == rate * 80
    assert result['coverage_seconds'] == pytest.approx(80)
    assert [channel['column'] for channel in result['signals']] == [4, 5]
    assert result['excluded_columns'] == [2, 3, 6]
    primary = result['signals'][0]
    assert primary['fft_hz'] == pytest.approx(peak)
    assert primary['amplitude'] == pytest.approx(3, abs=.00001)
    assert abs(primary['welch_hz'] - peak) <= rate / 1024
    assert primary['band_fraction'] > .99
    assert result['signals'][1]['fft_hz'] == pytest.approx(4)
    assert result['checks']['direct_dft'] and result['checks']['uniform_time']
    assert 'authority' not in result


def test_restricted_window_and_explicit_signal(tmp_path):
    result = analyze(sample(tmp_path, encoding="utf-8-sig"), columns=[5], last_seconds=20)
    assert result["samples"] == 800 and result["start_row"] == 2401
    assert result["signals"][0]["amplitude"] == pytest.approx(4)
    assert result["signals"][0]["fft_hz"] == pytest.approx(4)
    assert len(result['signals']) == 1


def test_frequency_and_decay_sensitivity_are_separate_from_a_risk_decision(tmp_path):
    result = analyze(sample(tmp_path, decay=.02), columns=[4])
    for method in ('matrix_pencil', 'prony'):
        fit = result["modes"][method]
        assert fit["frequency_hz"] == pytest.approx(1.25, abs=.01)
        assert fit["damping_ratio"] == pytest.approx(.02 / (2 * pi * 1.25), abs=.0006)
    assert "risk" not in result and result["modes"]["narrow_rms"][0] > result["modes"]["narrow_rms"][-1]


def test_window_replay_cannot_see_future_values():
    import numpy as np
    t = np.arange(4000) / 40
    x = np.sin(2*np.pi*1.5*t) * np.where((t >= 20) & (t < 60), 10., 1.)
    full, trace = series.replay(x, 40, [.1, 6])
    _, short = series.replay(x[:1800], 40, [.1, 6])
    assert trace[:len(short)] == short
    assert full["basis"] == "illustration_only"
    assert 20 < full["first_confirmed_s"] < 40 and 60 < full["first_clear_s"] < 80


@pytest.mark.parametrize("args", [
    {"columns": [1]}, {"columns": [55]}, {"columns": [5, 5]}, {"columns": [True]},
    {"columns": [6]}, {"sample_rate_hz": 200}, {"last_seconds": 200},
    {"band_hz": [2, 1]}, {"band_hz": [-.5, 2]}, {"band_hz": [1, 90]},
    {"last_seconds": float("nan")}, {"path": "/invalid"}, {"input": "other"},
])
def test_invalid_operations_fail_closed(tmp_path, args):
    with pytest.raises(series.SeriesError):
        analyze(sample(tmp_path, seconds=10), **args)


def test_changed_source_nonfinite_and_nonuniform_data_cannot_report_results(tmp_path):
    path = sample(tmp_path, irregular=True)
    with pytest.raises(series.SeriesError, match="uniform"):
        analyze(path)
    path = sample(tmp_path)
    original = sha256(path.read_bytes()).hexdigest()
    path.write_bytes(path.read_bytes().replace(b',42.0,', b',NaN,', 1))
    with pytest.raises(series.SeriesError, match="version"):
        series.analyze(path, original, {})
    with pytest.raises(series.SeriesError):
        analyze(path, columns=[4])


def test_subprocess_accepts_only_the_bound_input_and_returns_no_private_path(tmp_path):
    path = sample(tmp_path)
    request = {"variable": "CAPSTONE_INPUT_1", "sha256": sha256(path.read_bytes()).hexdigest(), "options": {}}
    def run(data):
        raw = subprocess.run([sys.executable, "-I", "-B", str(SOURCE)], cwd=tmp_path,
                             env={**os.environ, "CAPSTONE_INPUT_1": str(path)}, timeout=20, text=True,
                             input=json.dumps(data), check=True, capture_output=True)
        assert str(tmp_path) not in raw.stdout and str(tmp_path) not in raw.stderr
        return json.loads(raw.stdout)
    output = run(request)
    assert output["schema"] == "sampled-series/2" and output["sha256"] == request["sha256"]
    assert output["samples"] == 3200
    assert "error" in run(dict(request, variable="HOME"))
    assert "error" in run(dict(request, options={"command":"pwd"}))
    assert run(dict(request, sha256="0"*64))["reason"] == "source_version"
    for window, reason in ((81, "window_too_long"), (.5, "window_too_short")):
        refused = run(dict(request, options={"last_seconds": window}))
        assert set(refused) == {"error", "reason"} and refused["reason"] == reason


def test_once_per_record_drift_is_distinct_from_a_repeatable_component(tmp_path):
    path = tmp_path / "trend.csv"
    path.write_text("index,signal\n" + "".join(
        f"{i},{10*cos(2*pi*i/3200) + 2*cos(2*pi*i/40)}\n" for i in range(3200)
    ))
    result = analyze(path, sample_rate_hz=40)
    assert result["signals"][0]["fft_hz"] == pytest.approx(1/80)
    assert result["signals"][0]["repeated_peak_hz"] == pytest.approx(1)
    assert result["signals"][0]["repeated_amplitude"] == pytest.approx(2)
    assert result["modes"]["target_hz"] == pytest.approx(1)
    assert result["time_basis"] == "index_with_supplied_rate"
    with pytest.raises(series.SeriesError):
        analyze(path)


def test_processing_budget_does_not_read_oversized_input_or_follow_links(tmp_path, monkeypatch):
    path = sample(tmp_path, seconds=10)
    other = tmp_path / "alias.csv"
    other.symlink_to(path)
    with pytest.raises(series.SeriesError, match="available"):
        analyze(other)
    monkeypatch.setattr(series, "MAX_BYTES", 99)
    with pytest.raises(series.SeriesError, match="budget"):
        series.analyze(path, "", {})


@pytest.mark.parametrize("columns", [[2, 3, 4, 5], [3, 4, 5], [4, 2], None])
def test_an_inferred_time_coordinate_cannot_be_the_target_of_a_mode_fit(tmp_path, columns):
    path = sample(tmp_path, decay=.02)
    options = {"columns": columns} if columns else {}
    result = analyze(path, last_seconds=40, **options)
    assert result["auxiliary_time_columns"] == [2, 3]
    assert result["signals"][0]["column"] == 4
    assert result["modes"]["column"] == result["replay"]["column"] == 4
    assert result["modes"]["target_hz"] == pytest.approx(1.25)
    assert all(signal["column"] not in (1, 2, 3) for signal in result["signals"])


def test_explicit_clock_only_selection_cannot_discharge_a_measurement(tmp_path):
    path = sample(tmp_path)
    with pytest.raises(series.SeriesError, match="time"):
        analyze(path, columns=[3])
    with pytest.raises(series.SeriesError, match="time"):
        analyze(path, columns=[2, 3])
