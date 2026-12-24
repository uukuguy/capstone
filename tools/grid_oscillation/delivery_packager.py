"""Deterministic offline HTML + UTF-8 ZIP packager and readback verifier.

Produces:
  1. Standalone offline single-file HTML report (zero external scripts/URLs/credentials).
  2. Cross-platform UTF-8 ZIP archive containing the exact HTML, bundle, scenario,
     simulation timeseries, analysis summary, SHA-256 manifest, and Markdown/HTML notes.
  3. Readback verifier enforcing Lean settle_oscillation_delivery invariants.
"""
from __future__ import annotations

import hashlib
import html
import json
from pathlib import Path
import re
from typing import Any
import zipfile

from tools.grid_oscillation.oscillation_policy_generated import settle_oscillation_delivery
from tools.grid_oscillation.static_layout import compute_fixed_camera_labels, verify_zero_layout_drift

EXTERNAL_URL_RE = re.compile(r"""(?:src|href)\s*=\s*["']https?://""", re.IGNORECASE)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _project_stations(validated: dict[str, Any], viewport: tuple[int, int] = (1380, 850)) -> dict[str, tuple[float, float]]:
    stations = validated["valid_stations"]
    w, h = viewport
    pad_x, pad_y = 90.0, 90.0
    with_geo = [st for st in stations.values() if st.lon is not None and st.lat is not None]
    if len(with_geo) == len(stations) and stations:
        lons = [float(st.lon) for st in with_geo]
        lats = [float(st.lat) for st in with_geo]
        min_x, max_x = min(lons), max(lons)
        min_y, max_y = min(lats), max(lats)
        span_x = max(1e-6, max_x - min_x)
        span_y = max(1e-6, max_y - min_y)
        return {
            sid: (
                round(pad_x + (float(st.lon) - min_x) / span_x * (w - 2 * pad_x), 2),
                round(h - pad_y - (float(st.lat) - min_y) / span_y * (h - 2 * pad_y), 2),
            )
            for sid, st in stations.items()
        }
    # Deterministic non-geographic circular layout
    import math

    ordered = sorted(stations)
    cx, cy = w / 2.0, h / 2.0
    rx, ry = (w - 2 * pad_x) * 0.42, (h - 2 * pad_y) * 0.42
    n = max(1, len(ordered))
    return {
        sid: (
            round(cx + rx * math.cos(2.0 * math.pi * i / n), 2),
            round(cy + ry * math.sin(2.0 * math.pi * i / n), 2),
        )
        for i, sid in enumerate(ordered)
    }


def render_standalone_html(
    sim_result: dict[str, Any],
    *,
    viewport: tuple[int, int] = (1380, 850),
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    """Render a zero-external-dependency offline interactive oscillation report HTML."""
    validated = sim_result["validated"]
    projected = _project_stations(validated, viewport=viewport)
    layout = compute_fixed_camera_labels(projected, sim_result, viewport=viewport)
    drift = verify_zero_layout_drift(layout, sim_result)

    payload = {
        "grid_name": validated["grid_name"],
        "model_revision": sim_result["model_revision"],
        "scenario_revision": sim_result["scenario_revision"],
        "mode": sim_result["mode"],
        "data_origin_label": sim_result["data_origin_label"],
        "algorithm_version": sim_result["algorithm_version"],
        "source_station_id": sim_result["source_station_id"],
        "parameters": sim_result["parameters"],
        "quality_checks": sim_result["quality_checks"],
        "groups": sim_result["groups"],
        "times_s": sim_result["times_s"],
        "projected": projected,
        "layout": layout,
        "stations": sim_result["stations"],
        "lines": sim_result["lines"],
        "exclusions": validated["exclusions"],
    }
    embedded_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    title = f"{validated['grid_name']} · 振荡传播推演离线汇报 ({sim_result['scenario_revision']})"
    safe_title = html.escape(title)
    w, h = viewport

    doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>{safe_title}</title>
<style>
  :root {{ --bg:#0b1220; --panel:#111a2e; --text:#e6edf7; --muted:#93a4c3; --accent:#38bdf8; --warn:#f59e0b; }}
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; background:var(--bg); color:var(--text); }}
  header {{ padding:12px 18px; background:var(--panel); border-bottom:1px solid #223252; display:flex; justify-content:space-between; align-items:center; gap:12px; }}
  .badge {{ font-size:12px; padding:3px 8px; border-radius:999px; background:#1e293b; color:var(--warn); border:1px solid #475569; }}
  .controls {{ padding:10px 18px; background:#0f172a; display:flex; align-items:center; gap:12px; flex-wrap:wrap; }}
  button {{ background:#1e293b; color:var(--text); border:1px solid #334155; padding:6px 12px; border-radius:6px; cursor:pointer; }}
  svg {{ display:block; width:100%; max-width:{w}px; height:auto; margin:12px auto; background:#090f1c; border:1px solid #1f2d47; }}
  .meta {{ max-width:{w}px; margin:12px auto 24px; padding:12px 16px; background:var(--panel); border:1px solid #1f2d47; font-size:13px; color:var(--muted); }}
  @media (prefers-reduced-motion: reduce) {{ * {{ transition:none !important; animation:none !important; }} }}
</style>
</head>
<body>
<header>
  <div><strong>{safe_title}</strong></div>
  <div class="badge">合成推演 · 非实测 PMU · 模型 {html.escape(sim_result['model_revision'])} · 场景 {html.escape(sim_result['scenario_revision'])}</div>
</header>
<div class="controls">
  <button id="btn-toggle" type="button">播放 / 暂停</button>
  <button id="btn-reset" type="button">复位</button>
  <label>时刻 <input id="time-slider" type="range" min="0" max="{max(0, len(sim_result['times_s'])-1)}" value="0" /></label>
  <span id="time-readout">t = 0.00 s</span>
  <span id="summary-readout"></span>
</div>
<svg id="grid-canvas" viewBox="0 0 {w} {h}" role="img" aria-label="电网振荡传播示意"></svg>
<div class="meta" id="meta-panel"></div>
<script id="oscillation-data" type="application/json">{embedded_json}</script>
<script>
(() => {{
  const data = JSON.parse(document.getElementById('oscillation-data').textContent);
  const svg = document.getElementById('grid-canvas');
  const ns = 'http://www.w3.org/2000/svg';
  const slider = document.getElementById('time-slider');
  const timeEl = document.getElementById('time-readout');
  const summaryEl = document.getElementById('summary-readout');
  const metaEl = document.getElementById('meta-panel');

  const lineEls = {{}};
  for (const [lid, ln] of Object.entries(data.lines)) {{
    const p1 = data.projected[ln.from_station_id], p2 = data.projected[ln.to_station_id];
    if (!p1 || !p2) continue;
    const el = document.createElementNS(ns, 'line');
    el.setAttribute('x1', p1[0]); el.setAttribute('y1', p1[1]);
    el.setAttribute('x2', p2[0]); el.setAttribute('y2', p2[1]);
    el.setAttribute('stroke', ln.data_origin === 'unknown_uncomputed' ? '#475569' : '#38bdf8');
    el.setAttribute('stroke-width', '2');
    el.setAttribute('stroke-opacity', '0.65');
    svg.appendChild(el);
    lineEls[lid] = el;
  }}

  const nodeEls = {{}};
  for (const [sid, pt] of Object.entries(data.projected)) {{
    const st = data.stations[sid];
    const c = document.createElementNS(ns, 'circle');
    c.setAttribute('cx', pt[0]); c.setAttribute('cy', pt[1]);
    c.setAttribute('r', sid === data.source_station_id ? '8' : '5');
    c.setAttribute('fill', st.reachability === 'disconnected_uncomputed' ? '#64748b' : '#38bdf8');
    svg.appendChild(c);
    nodeEls[sid] = c;
  }}

  // Fixed-camera labels are created ONCE and never repositioned across frames.
  const labelEls = {{}};
  for (const [sid, box] of Object.entries(data.layout.placements)) {{
    const t = document.createElementNS(ns, 'text');
    t.setAttribute('data-station-id', sid);
    t.setAttribute('x', box.x);
    t.setAttribute('y', box.y + 14);
    t.setAttribute('font-size', '12');
    t.setAttribute('fill', '#e2e8f0');
    t.textContent = box.name;
    svg.appendChild(t);
    labelEls[sid] = t;
  }}

  function renderFrame(idx) {{
    const tVal = data.times_s[idx] ?? 0;
    timeEl.textContent = `t = ${{tVal.toFixed(2)}} s`;
    const thr = data.parameters.arrival_threshold_hz;
    for (const [sid, el] of Object.entries(labelEls)) {{
      const st = data.stations[sid];
      const v = Array.isArray(st.freq_hz) ? Math.abs(st.freq_hz[idx] || 0) : null;
      const reached = v !== null && v >= thr;
      el.setAttribute('text-decoration', reached ? 'underline' : 'none');
      el.setAttribute('fill-opacity', v === null ? '0.45' : String(Math.min(1, 0.45 + v / Math.max(thr * 3, 1e-6)).toFixed(2)));
    }}
  }}

  let playing = false, timer = null;
  document.getElementById('btn-toggle').addEventListener('click', () => {{
    playing = !playing;
    if (playing) {{
      timer = setInterval(() => {{
        const next = (Number(slider.value) + 1) % data.times_s.length;
        slider.value = String(next);
        renderFrame(next);
      }}, 40);
    }} else if (timer) {{ clearInterval(timer); timer = null; }}
  }});
  document.getElementById('btn-reset').addEventListener('click', () => {{
    slider.value = '0'; renderFrame(0);
  }});
  slider.addEventListener('input', () => renderFrame(Number(slider.value)));

  summaryEl.textContent = `已达阈值 ${{data.groups.computed_reached.length}} 站 · 未达阈值 ${{data.groups.computed_below_threshold.length}} 站 · 非连通未知 ${{data.groups.disconnected_unknown.length}} 站`;
  metaEl.textContent = `算法: ${{data.algorithm_version}} | 平衡方式: ${{data.parameters.balance_mode}} | 衰减判定: ${{data.quality_checks.stability_conclusion}} | 排除记录: ${{data.exclusions.length}}`;
  renderFrame(0);
  window.__oscillationRenderFrame = renderFrame;
}})();
</script>
</body>
</html>
"""
    return doc, layout, drift


def _write_utf8_zip_entry(zf: zipfile.ZipFile, arcname: str, data: bytes) -> None:
    info = zipfile.ZipInfo(filename=arcname, date_time=(2026, 12, 24, 0, 0, 0))
    info.flag_bits |= 0x800  # UTF-8 filename flag for cross-platform Chinese filenames
    info.compress_type = zipfile.ZIP_DEFLATED
    zf.writestr(info, data)


def package_oscillation_delivery(
    sim_result: dict[str, Any],
    output_dir: Path | str,
    *,
    viewport: tuple[int, int] = (1380, 850),
) -> dict[str, Any]:
    """Deterministically generate standalone HTML + UTF-8 ZIP package and return metadata."""
    if sim_result.get("status") != "completed":
        raise ValueError(f"Cannot package non-completed simulation: {sim_result.get('status')}")

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    validated = sim_result["validated"]
    safe_grid = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", validated["grid_name"]).strip("_") or "grid"
    safe_rev = re.sub(r"[^\w-]+", "_", sim_result["scenario_revision"]).strip("_") or "s1"

    html_name = f"{safe_grid}_振荡传播汇报_{safe_rev}.html"
    zip_name = f"{safe_grid}_振荡传播完整资料_{safe_rev}.zip"
    html_path = out / html_name
    zip_path = out / zip_name

    html_text, layout, drift = render_standalone_html(sim_result, viewport=viewport)
    html_bytes = html_text.encode("utf-8")
    html_path.write_bytes(html_bytes)

    bundle_json = json.dumps(
        {
            "grid_name": validated["grid_name"],
            "model_revision": validated["model_revision"],
            "content_digest": validated["content_digest"],
            "source_authority": validated["source_authority"],
            "source_readiness_preserved": validated["source_readiness_preserved"],
            "geometry_mode": validated["geometry_mode"],
            "summary": validated["summary"],
            "exclusions": validated["exclusions"],
        },
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")

    scenario_json = json.dumps(
        {
            "model_revision": sim_result["model_revision"],
            "scenario_revision": sim_result["scenario_revision"],
            "mode": sim_result["mode"],
            "data_origin_label": sim_result["data_origin_label"],
            "algorithm_version": sim_result["algorithm_version"],
            "source_station_id": sim_result["source_station_id"],
            "source_resolution": sim_result["source_resolution"],
            "parameters": sim_result["parameters"],
        },
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")

    timeseries_json = json.dumps(
        {
            "times_s": sim_result["times_s"],
            "stations": sim_result["stations"],
            "lines": sim_result["lines"],
        },
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")

    analysis_json = json.dumps(
        {
            "quality_checks": sim_result["quality_checks"],
            "groups": sim_result["groups"],
            "layout_drift": drift,
        },
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")

    readme_md = "\n".join([
        f"# {validated['grid_name']} 振荡传播推演交付说明（{sim_result['scenario_revision']}）",
        "",
        f"- **模式与来源声明**：`{sim_result['mode']}`（`{sim_result['data_origin_label']}`，未提升源模型准入等级 `{validated['source_readiness_preserved']}`）",
        f"- **模型与场景修订**：`model_revision={sim_result['model_revision']}`，`scenario_revision={sim_result['scenario_revision']}`",
        f"- **扰动源与参数**：`{sim_result['source_station_id']}`，阶跃 `{sim_result['parameters']['step_power_mw']} {sim_result['parameters']['power_unit']}`（方向 `{sim_result['parameters']['power_direction']}`，平衡 `{sim_result['parameters']['balance_mode']}`，起始 `{sim_result['parameters']['event_start_s']} s`）",
        f"- **统计范围**：已达阈值 {len(sim_result['groups']['computed_reached'])} 站，未达阈值 {len(sim_result['groups']['computed_below_threshold'])} 站，非连通未知（禁补零） {len(sim_result['groups']['disconnected_unknown'])} 站，排除记录 {len(validated['exclusions'])} 条。",
        f"- **衰减核查**：`{sim_result['quality_checks']['stability_conclusion']}`",
        f"- **固定视角站名稳定性**：检查 {drift['frames_checked']} 帧，可见 {drift['visible_label_count']} 站，布局改变 {drift['layout_changes']} 次。",
        "",
    ]).encode("utf-8")

    notes_html = (
        f"<!doctype html><html lang='zh-CN'><meta charset='utf-8'><title>交付说明</title>"
        f"<body><pre>{html.escape(readme_md.decode('utf-8'))}</pre></body></html>"
    ).encode("utf-8")

    files_to_pack: dict[str, bytes] = {
        html_name: html_bytes,
        "grid_bundle.json": bundle_json,
        "scenario.json": scenario_json,
        "timeseries.json": timeseries_json,
        "analysis.json": analysis_json,
        "README.md": readme_md,
        "delivery_notes.html": notes_html,
    }
    manifest = {
        "model_revision": sim_result["model_revision"],
        "scenario_revision": sim_result["scenario_revision"],
        "mode": sim_result["mode"],
        "primary_html_name": html_name,
        "files_sha256": {name: _sha256_bytes(blob) for name, blob in sorted(files_to_pack.items())},
    }
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")

    with zipfile.ZipFile(zip_path, "w") as zf:
        for name, blob in files_to_pack.items():
            _write_utf8_zip_entry(zf, name, blob)
        _write_utf8_zip_entry(zf, "manifest_sha256.json", manifest_bytes)

    return {
        "html_path": html_path,
        "zip_path": zip_path,
        "html_name": html_name,
        "zip_name": zip_name,
        "html_sha256": _sha256_bytes(html_bytes),
        "zip_sha256": _sha256_bytes(zip_path.read_bytes()),
        "layout_drift": drift,
    }


def verify_delivery_artifacts(
    *,
    html_path: Path | str | None,
    zip_path: Path | str | None,
    expected_model_revision: str,
    expected_scenario_revision: str,
    mode: str,
    reply_links_present: bool,
    auxiliary_only: bool = False,
) -> dict[str, Any]:
    """Independently read back HTML + ZIP artifacts and settle delivery via Lean policy."""
    html_verified = False
    zip_verified = False
    digest_matches = False
    model_rev_matches = False
    scenario_rev_matches = False
    external_url_detected = False
    utf8_flags_ok = False
    errors: list[str] = []

    standalone_sha: str | None = None
    html_model_rev: str | None = None
    html_scenario_rev: str | None = None
    if html_path is not None and Path(html_path).is_file():
        html_bytes = Path(html_path).read_bytes()
        html_text = html_bytes.decode("utf-8", errors="replace")
        external_url_detected = bool(EXTERNAL_URL_RE.search(html_text))
        match = re.search(
            r"""<script[^>]+id=["']oscillation-data["'][^>]*>(.*?)</script>""",
            html_text,
            re.DOTALL,
        )
        if not external_url_detected and match is not None:
            try:
                embedded = json.loads(match.group(1).replace("<\\/", "</"))
                html_model_rev = embedded.get("model_revision")
                html_scenario_rev = embedded.get("scenario_revision")
                model_rev_matches = html_model_rev == expected_model_revision
                scenario_rev_matches = html_scenario_rev == expected_scenario_revision
                html_verified = True
                standalone_sha = _sha256_bytes(html_bytes)
            except json.JSONDecodeError:
                errors.append("html_invalid_embedded_json")
        else:
            errors.append("html_external_url_or_missing_payload")
    else:
        errors.append("missing_standalone_html")

    if zip_path is not None and Path(zip_path).is_file():
        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                bad_file = zf.testzip()
                if bad_file is not None:
                    errors.append(f"corrupt_zip_entry:{bad_file}")
                else:
                    utf8_flags_ok = all((info.flag_bits & 0x800) != 0 or info.filename.isascii() for info in zf.infolist())
                    manifest = json.loads(zf.read("manifest_sha256.json").decode("utf-8"))
                    zip_model_ok = manifest.get("model_revision") == expected_model_revision
                    zip_scenario_ok = manifest.get("scenario_revision") == expected_scenario_revision
                    model_rev_matches = (model_rev_matches and zip_model_ok) if html_verified else zip_model_ok
                    scenario_rev_matches = (scenario_rev_matches and zip_scenario_ok) if html_verified else zip_scenario_ok
                    files_sha: dict[str, str] = manifest.get("files_sha256", {})
                    all_entries_match = True
                    for entry_name, expected_digest in files_sha.items():
                        actual = _sha256_bytes(zf.read(entry_name))
                        if actual != expected_digest:
                            all_entries_match = False
                            errors.append(f"manifest_digest_mismatch:{entry_name}")
                    primary_name = manifest.get("primary_html_name")
                    inner_html_sha = _sha256_bytes(zf.read(primary_name)) if isinstance(primary_name, str) and primary_name in zf.namelist() else None
                    zip_verified = all_entries_match and utf8_flags_ok and inner_html_sha is not None
                    digest_matches = (standalone_sha is not None and inner_html_sha == standalone_sha)
                    if not digest_matches:
                        errors.append("standalone_vs_zip_html_digest_mismatch")
        except (zipfile.BadZipFile, KeyError, json.JSONDecodeError) as exc:
            errors.append(f"invalid_zip:{type(exc).__name__}")
    else:
        errors.append("missing_zip_archive")

    settlement = settle_oscillation_delivery(
        model_rev_matches=model_rev_matches,
        scenario_rev_matches=scenario_rev_matches,
        mode=mode,
        html_verified=html_verified,
        zip_verified=zip_verified,
        digest_matches=digest_matches,
        reply_links_present=reply_links_present,
        auxiliary_only=auxiliary_only,
    )
    return {
        "settlement": settlement,
        "html_verified": html_verified,
        "zip_verified": zip_verified,
        "utf8_flags_ok": utf8_flags_ok,
        "digest_matches": digest_matches,
        "model_rev_matches": model_rev_matches,
        "scenario_rev_matches": scenario_rev_matches,
        "external_url_detected": external_url_detected,
        "errors": errors,
    }
