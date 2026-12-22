"""Bounded, offline analysis of one admitted sampled delimited table.

This module runs as a fixed program inside the native task, never in an
application worker. No simulator results or control actions are produced.
"""

from __future__ import annotations

import csv
from datetime import datetime
from hashlib import sha256
from io import BytesIO, TextIOWrapper
import json
import math
import os
from pathlib import Path
import re
import sys
from typing import Any

import numpy as np
from scipy import signal
from scipy.signal.windows import hann


SCHEMA = "sampled-series/2"
MAX_BYTES = 64 * 1024 * 1024
MAX_ROWS = 250_000
MAX_CELLS = 2_000_000
MAX_COLUMNS = 64
MAX_SIGNALS = 8


class SeriesError(ValueError):
    """A public, path-free description of a scoped analysis limitation."""

    def __init__(self, message, reason=None):
        super().__init__(message)
        self.reason = reason


def check(condition, message, *, reason=None):
    if not condition:
        raise SeriesError(message, reason)


def positive(value):
    return type(value) in (float, int) and math.isfinite(value) and value > 0


def _read(path, expected):
    check(path.is_file() and not path.is_symlink(), "This input is no longer available.")
    check(path.stat().st_size <= MAX_BYTES,
          "This analysis window exceeds the local processing budget. Use a bounded source selection.")
    # Parse only the immutable byte sequence whose digest we actually checked.
    # Storage can hold larger inputs. This action has a separate work budget.
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as source:
        data = source.read(MAX_BYTES + 1)
    check(len(data) <= MAX_BYTES and sha256(data).hexdigest() == expected, "The input version changed.",
          reason="source_version")
    start = data[:65536]
    try:
        start.rpartition(b"\n")[0].decode("utf-8-sig")
        encodings = ("utf-8-sig", "gb18030")
    except UnicodeError:
        encodings = ("gb18030",)
    for encoding in encodings:
        try:
            with TextIOWrapper(BytesIO(data), encoding=encoding, newline="") as source:
                first = source.readline(65537)
                check(first and len(first) <= 65536, "Use one delimited header row.")
                delimiter = max((",", "\t", ";"), key=first.count)
                source.seek(0)
                reader = csv.reader(source, delimiter=delimiter, strict=True)
                names = [s.strip() for s in next(reader)]
                check(2 <= len(names) <= MAX_COLUMNS, "Use a bounded table with a time column and signal values.")
                rows = []
                for row in reader:
                    check(len(row) == len(names), "Rows have different numbers of fields.")
                    check(len(rows) < min(MAX_ROWS, MAX_CELLS // len(names)),
                          "The selected table exceeds the numeric processing budget. Use a smaller selection.")
                    rows.append(row)
                check(len(rows) >= 32, "At least 32 consecutive samples are required.")
            return names, rows, encoding
        except UnicodeError:
            continue
    raise SeriesError("The text encoding could not be verified.")


def _time_axis(rows, index, options):
    raw = [row[index] for row in rows]
    requested = options.get("sample_rate_hz")
    try:
        stamps = [datetime.fromisoformat(v.strip().replace("/", "-", 2).replace("_", "T", 1)) for v in raw]
        times = np.array([(v - stamps[0]).total_seconds() for v in stamps])
        basis = "timestamp"
    except (ValueError, TypeError, OverflowError):
        try:
            times = np.array(raw, dtype=float)
        except ValueError:
            raise SeriesError("Choose a timestamp column or numeric time in seconds.") from None
        check("time_column" in options or requested is not None,
              "Select the numeric time column in seconds or provide the sampling rate for a sample index.")
        times = times - times[0]
        basis = "selected_seconds"
        if requested is not None and "time_column" not in options and np.allclose(np.diff(times), 1):
            basis = "index_with_supplied_rate"
            times /= requested
    delta = np.diff(times)
    step = float(np.median(delta))
    check(np.isfinite(times).all() and step > 0 and
          np.allclose(delta, step, rtol=1e-5, atol=min(1e-6, step * 1e-4)),
          "Time steps are not uniform. Verify gaps and repeated samples before frequency analysis.")
    rate = round((len(times) - 1) / float(times[-1]), 9)
    check(0 < rate <= 1e6, "The sample rate is out of range.")
    check(requested is None or math.isclose(rate, requested, rel_tol=1e-5),
          f"The provided rate conflicts with the measured time axis ({rate:g} Hz).")
    return rate, times, basis


def _time_coordinates(values, times):
    """Classify redundant time axes independently of model column choices."""
    redundant = set()
    for i, x in values.items():
        if i in redundant:
            continue
        diff = x - x[0]
        if np.allclose(diff, times, rtol=0, atol=1e-6):
            redundant.add(i)
            continue
        following = values.get(i + 1)
        # A coarser clock and a wrapped, integral millisecond counter
        # must reproduce each timestamp including all rollovers.
        if (following is not None and np.all((0 <= following) & (following < 1000))
                and np.all(diff == np.round(diff)) and np.all(following == np.round(following))
                and np.any(np.diff(following) < 0)
                and np.allclose(diff + (following - following[0]) / 1000, times,
                                rtol=0, atol=min(.000500001, (times[1] - times[0]) / 8))):
            redundant.update((i, i + 1))
    return redundant


def _columns(rows, time_index, times, selection, window):
    count = len(rows[0])
    indices = [i for i in range(count) if i != time_index] if selection is None else [n - 1 for n in selection]
    check(all(0 <= i < count and i != time_index for i in indices),
          "Select existing signal columns distinct from the time axis.")
    values = {}
    for i in range(count):
        if i == time_index:
            continue
        try:
            x = np.array([row[i] for row in rows], dtype=float)
        except ValueError:
            continue
        if np.isfinite(x).all():
            values[i] = x
    clocks = _time_coordinates(values, times)
    signals = []
    for i in indices:
        if i in clocks:
            continue
        if i not in values or np.ptp(values[i][-window:]) == 0:
            check(selection is None, "The selected series contains gaps, nonnumeric entries or no variation.")
            continue
        signals.append((i, values[i][-window:]))
    check(signals, "Select a varying measurement. A time coordinate cannot be analyzed as a signal.")
    return signals[:MAX_SIGNALS], sorted(i + 1 for i in clocks)


def _checked_amplitude(centered, amplitudes, k):
    """Check each reported bin independently using orthogonal projections."""
    n = len(centered)
    phase = (2 * np.pi * k / n) * np.arange(n)
    scale = (1 if k * 2 == n else 2) / n
    direct = scale * math.hypot(np.sum(centered * np.cos(phase)), np.sum(centered * np.sin(phase)))
    check(math.isclose(amplitudes[k], direct, rel_tol=1e-6, abs_tol=1e-10 * np.max(amplitudes)),
          "The transform did not pass the independent amplitude check.")
    return float(amplitudes[k])


def _spectrum(x, rate, band):
    centered = x - x.mean()
    bins = np.fft.rfftfreq(len(x), 1 / rate)
    amplitudes = (2 / len(x)) * np.abs(np.fft.rfft(centered))
    if len(x) % 2 == 0:
        amplitudes[-1] /= 2
    mask = (bins > 0) & (bins >= band[0]) & (bins <= band[1])
    check(mask.any(), "No Fourier bin lies in the selected band. Widen the band or extend the window.")
    k = int(np.argmax(np.where(mask, amplitudes, -1)))
    amplitude = _checked_amplitude(centered, amplitudes, k)
    check(amplitude > np.max(amplitudes) * 1e-10, "The selected band has no resolvable signal.")
    freq, power = signal.welch(centered, fs=rate, nperseg=min(1024, len(x)), window="hann")
    included = (freq >= band[0]) & (freq <= band[1])
    total = float(np.trapezoid(power, freq))
    check(total > 0 and math.isfinite(total), "The sample power is not finite and positive.")
    result = dict(fft_hz=float(bins[k]), amplitude=amplitude)
    # A drift or a single excursion can dominate the full-record spectrum.
    # Report it separately from the strongest component with >= 6 cycles.
    periodic = mask & (np.arange(len(bins)) >= 6)
    if k < 6 and periodic.any():
        j = int(np.argmax(np.where(periodic, amplitudes, -1)))
        if amplitudes[j] > np.max(amplitudes) * 1e-10:
            result.update(repeated_peak_hz=float(bins[j]), repeated_amplitude=_checked_amplitude(centered, amplitudes, j))
    looking = included & (freq > 0)
    if looking.any():
        result["welch_hz"] = float(freq[np.argmax(np.where(looking, power, -1))])
    if included.sum() >= 2:
        fraction = float(np.trapezoid(power[included], freq[included]) / total)
        check(-1e-12 <= fraction <= 1 + 1e-12, "Inconsistent band power.")
        result["band_fraction"] = min(1.0, max(0.0, fraction))
    return result


def replay(x, rate, band):
    """A causal, illustrative change detector. All times refer to window ends."""
    window = round(rate * 10)
    hop = max(1, round(rate))
    if not 16 <= window <= len(x) or (len(x) - window) // hop > 20_000:
        return None, []
    freqs = np.fft.rfftfreq(window, 1 / rate)
    selected = (freqs > 0) & (freqs >= band[0]) & (freqs <= band[1])
    if not selected.any():
        return None, []
    weights = hann(window, sym=False)
    scale = np.full(len(freqs), 2 / weights.sum())
    if window % 2 == 0:
        scale[-1] *= .5
    summary: dict[str, Any] = dict(basis="illustration_only", window_s=window / rate, hop_s=hop / rate,
                                   confirm_windows=3, clear_windows=5, first_candidate_s=None,
                                   first_confirmed_s=None, first_clear_s=None)
    trace = []
    active = False
    above = below = 0
    for end in range(window, len(x) + 1, hop):
        part = x[end - window:end]
        amplitudes = np.abs(np.fft.rfft((part - part.mean()) * weights)) * scale
        k = int(np.argmax(np.where(selected, amplitudes, -1)))
        value = float(amplitudes[k])
        at = end / rate
        if not trace:
            if not math.isfinite(value) or value <= 0:
                return None, []
            summary.update(reference=value, confirm_above=3 * value, clear_below=1.5 * value,
                           max_amplitude=value, max_at_s=at)
        if value > summary["max_amplitude"]:
            summary.update(max_amplitude=value, max_at_s=at)
        above = above + 1 if value > summary["confirm_above"] else 0
        below = below + 1 if value < summary["clear_below"] else 0
        if above and summary["first_candidate_s"] is None:
            summary["first_candidate_s"] = at
        if not active and above >= summary["confirm_windows"]:
            active = True
            if summary["first_confirmed_s"] is None:
                summary["first_confirmed_s"] = at
        if active and below >= summary["clear_windows"]:
            active = False
            if summary["first_clear_s"] is None:
                summary["first_clear_s"] = at
        state = "confirmed" if active else "candidate" if above else "baseline" if not trace else "watch"
        trace.append((at, float(freqs[k]), value, state))
    summary.update(windows=len(trace), final_state=trace[-1][-1])
    return summary, trace


def _fit(roots, target, rate):
    positive_roots = roots[(roots.imag > 0) & (np.abs(roots) > 1e-10)]
    if not len(positive_roots):
        return None
    poles = np.log(positive_roots) * rate
    selected = min(poles, key=lambda p: abs(p.imag / (2 * math.pi) - target))
    frequency = float(selected.imag / (2 * math.pi))
    if not math.isclose(frequency, target, rel_tol=.1):
        return None
    return dict(frequency_hz=frequency, damping_ratio=float(-selected.real / abs(selected)))


def _modes(x, rate, target):
    """Estimates on the first selected signal. Filtered RMS is a separate diagnostic."""
    result: dict[str, Any] = dict(basis="offline_estimates", target_hz=target, prony=None, matrix_pencil=None)
    if target * len(x) / rate < 6 or target >= rate / 2:
        return result
    edges = [target * .8, min(target * 1.2, rate * .4999)]
    if edges[0] >= edges[1]:
        return result
    y = x - x.mean()
    sos = signal.butter(3, edges, btype="bandpass", fs=rate, output="sos")
    narrowed = signal.sosfiltfilt(sos, y)
    result.update(narrow_hz=edges, narrow_rms=[float(np.sqrt(np.mean(part ** 2)))
                                               for part in np.array_split(narrowed, 3)])
    factor = max(1, int(rate / (16 * target)))
    z = signal.resample_poly(y, 1, factor) if factor > 1 else y
    offset = len(z) // 20
    z = z[offset:offset + min(len(z) - 2 * offset, 4096)]
    if len(z) < 128:
        return result
    result.update(fit_rate_hz=rate / factor, fit_start_s=offset * factor / rate, fit_samples=len(z))
    m = np.lib.stride_tricks.sliding_window_view(z, 31)
    try:
        coefficients = np.linalg.lstsq(m[:, :-1], m[:, -1], rcond=1e-7)[0]
        result["prony"] = _fit(np.roots(np.r_[1, -coefficients[::-1]]), target, rate / factor)
    except np.linalg.LinAlgError:
        pass
    m = np.lib.stride_tricks.sliding_window_view(z, 65)
    try:
        u, s, vh = np.linalg.svd(m[:, :-1], full_matrices=False)
        rank = min(12, int(np.sum(s > 1e-7 * s[0])))
        if rank:
            shifted = u[:, :rank].T @ m[:, 1:] @ vh[:rank].T
            roots = np.linalg.eigvals(shifted / s[:rank])
            result["matrix_pencil"] = _fit(roots, target, rate / factor)
            result["rank"] = rank
    except np.linalg.LinAlgError:
        pass
    return result


def analyze(path, expected, options):
    allowed = {"time_column", "columns", "sample_rate_hz", "last_seconds", "band_hz"}
    check(isinstance(options, dict) and options.keys() <= allowed, "Unsupported analysis option.")
    for key in ("sample_rate_hz", "last_seconds"):
        check(key not in options or positive(options[key]), "Select a positive, finite rate or duration.")
    selection = options.get("columns")
    if "columns" in options:
        check(isinstance(selection, list) and 1 <= len(selection) <= MAX_SIGNALS and
              all(type(i) is int and i > 0 for i in selection) and len(set(selection)) == len(selection),
              "Select distinct signal columns by one-based index.")
    names, rows, encoding = _read(path, expected)
    col = options.get("time_column", 1)
    check(type(col) is int and 1 <= col <= len(names), "Select a valid time column by one-based index.")
    rate, times, basis = _time_axis(rows, col - 1, options)
    band = options.get("band_hz", [0, rate / 2])
    check(isinstance(band, list) and len(band) == 2 and all(
        type(b) in (int, float) and math.isfinite(b) for b in band
    ) and 0 <= band[0] < band[1] <= rate / 2, "Select an ordered band inside the sampled frequency range.")
    n = len(rows)
    if "last_seconds" in options:
        n = math.floor(options["last_seconds"] * rate + 1e-8)
        check(n <= len(rows), "The selected window exceeds the available samples.", reason="window_too_long")
        check(32 <= n, "The selected window must contain 32 or more samples.", reason="window_too_short")
    signals = []
    values, auxiliary = _columns(rows, col - 1, times, selection, n)
    for i, x in values:
        label = re.sub(r"[^\w .()/%+-]", "", names[i])[-48:]
        signals.append(dict(column=i + 1, label=label, **_spectrum(x, rate, band)))
    excluded = sorted(set(range(1, len(names) + 1)) - {col} - {v["column"] for v in signals})
    primary = values[0][1]
    replay_result, _ = replay(primary, rate, band)
    if replay_result:
        replay_result["column"] = signals[0]["column"]
    modes = _modes(primary, rate, signals[0].get("repeated_peak_hz", signals[0]["fft_hz"]))
    modes["column"] = signals[0]["column"]
    result = dict(schema=SCHEMA, sha256=expected, encoding=encoding, source_rows=len(rows),
                  time_column=col, time_basis=basis, samples=n, start_row=len(rows) - n + 1,
                  sample_rate_hz=rate, coverage_seconds=n / rate, band_hz=band,
                  signals=signals, excluded_columns=excluded, welch_samples=min(1024, n),
                  auxiliary_time_columns=auxiliary, modes=modes, replay=replay_result,
                  checks=dict(uniform_time=True, direct_dft=True))
    json.dumps(result, allow_nan=False)
    return result


def run():
    request = json.loads(sys.stdin.buffer.read(8193))
    check(isinstance(request, dict) and set(request) == {"variable", "sha256", "options"},
          "Use one opened input.")
    variable = request["variable"]
    check(isinstance(variable, str) and re.fullmatch(r"CAPSTONE_INPUT_[1-9][0-9]*", variable)
          and variable in os.environ, "Select an opened input by its assigned variable.")
    return analyze(Path(os.environ[variable]), request["sha256"], request["options"])


if __name__ == "__main__":
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            output = run()
    except SeriesError as err:
        output = {"error": str(err), **({"reason": err.reason} if err.reason else {})}
    except (ValueError, TypeError, KeyError, OSError, OverflowError, ArithmeticError, csv.Error):
        output = {"error": "The selected input could not be verified as a finite numeric series."}
    print(json.dumps(output, ensure_ascii=False, allow_nan=False, separators=(",", ":")))
