"""Stage verified SGAI pandapower preset cases from a connected Data Gateway.

Private SGAI grid data is written only to an ignored runtime library directory
(default: ``.grid-agent/runtime/sgai-models``) and is never committed to Git.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile
from typing import Any

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

# Preset list keeps only multi-node network models (excluding 2-bus single-branch
# local experiments SGAI-L01..L06, which remain queryable on demand via gateway tools).
DEFAULT_CASES: tuple[tuple[str, str], ...] = (
    ("SGAI-AH4", "station_equivalent"),
)
DEFAULT_MIN_BUSES = 4

MANIFEST_SCHEMA = "capstone-grid-model-library/1"


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _load_connection(connection_file: Path, gateway_url: str | None) -> tuple[str, dict[str, str]]:
    if not connection_file.is_file():
        raise FileNotFoundError(f"gateway connection file not found: {connection_file}")
    cfg = json.loads(connection_file.read_text(encoding="utf-8"))
    url = gateway_url or str(cfg.get("url") or "")
    if not url:
        raise ValueError("gateway connection URL is missing")
    url = url.replace("host.docker.internal", "127.0.0.1")
    raw_headers = cfg.get("headers") or {}
    headers = {str(k): str(v) for k, v in raw_headers.items() if isinstance(k, str) and isinstance(v, str)}
    return url, headers


def _extract_response_data(result: Any) -> dict[str, Any]:
    if getattr(result, "isError", False):
        raise RuntimeError(f"gateway tool returned error: {getattr(result, 'content', '')}")
    structured = getattr(result, "structuredContent", None)
    if isinstance(structured, dict):
        payload = structured
    else:
        content = getattr(result, "content", None) or []
        if not content or not hasattr(content[0], "text"):
            raise RuntimeError("gateway tool returned empty content")
        payload = json.loads(content[0].text)
    if not isinstance(payload, dict):
        raise RuntimeError("gateway payload must be an object")
    if payload.get("status") == "error":
        raise RuntimeError(f"gateway returned status=error: {payload.get('message') or payload.get('code')}")
    data = payload.get("data", payload)
    if not isinstance(data, dict):
        raise RuntimeError("gateway data payload must be an object")
    return data


async def _download_artifact(session: ClientSession, artifact_id: str, expected_sha256: str) -> bytes:
    chunks = bytearray()
    offset = 0
    while True:
        reply = await session.call_tool(
            "read_national_grid_case",
            {"artifact": artifact_id, "offset": offset, "length": 131072},
        )
        data = _extract_response_data(reply)
        raw_chunk = data.get("content_base64") or data.get("data_base64") or data.get("chunk_base64") or data.get("content")
        if not isinstance(raw_chunk, str):
            raise RuntimeError(f"read_national_grid_case returned unsupported chunk keys: {sorted(data)}")
        chunks.extend(base64.b64decode(raw_chunk))
        next_offset = data.get("next_offset")
        if next_offset is None or data.get("eof") is True:
            break
        if not isinstance(next_offset, int) or next_offset <= offset:
            raise RuntimeError("read_national_grid_case returned invalid next_offset")
        offset = next_offset
    digest = hashlib.sha256(chunks).hexdigest()
    if digest != expected_sha256:
        raise RuntimeError(f"artifact digest mismatch for {artifact_id}: expected {expected_sha256}, got {digest}")
    return bytes(chunks)


def _extract_pandapower_json(bundle_bytes: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(bundle_bytes)) as archive:
        candidates = [
            info.filename
            for info in archive.infolist()
            if not info.is_dir()
            and not info.filename.startswith("/")
            and ".." not in Path(info.filename).parts
            and info.filename.lower().endswith(".json")
            and "pandapower" in info.filename.lower()
        ]
        if not candidates:
            candidates = [
                info.filename
                for info in archive.infolist()
                if not info.is_dir()
                and not info.filename.startswith("/")
                and ".." not in Path(info.filename).parts
                and info.filename.lower().endswith(".json")
                and Path(info.filename).name.lower() != "manifest.json"
            ]
        for name in candidates:
            raw = archive.read(name).decode("utf-8")
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and parsed.get("_module") == "pandapower.auxiliary":
                return raw
    raise RuntimeError("bundle does not contain a pandapower network JSON")


async def _discover_multi_bus_cases(
    session: ClientSession,
    *,
    fallback: tuple[tuple[str, str], ...],
) -> tuple[tuple[str, str], ...]:
    """Discover all unique multi-station equivalent series published by the gateway."""
    discovered: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    page: int | None = 1
    while page is not None:
        args: dict[str, Any] = {"case_kind": "station_equivalent", "page_size": 100}
        if page > 1:
            args["page_index"] = page
        reply = await session.call_tool("list_national_grid_cases", args)
        data = _extract_response_data(reply)
        for item in data.get("cases") or []:
            if not isinstance(item, dict):
                continue
            engines = item.get("engines") or []
            if engines and "pandapower" not in engines:
                continue
            code = str(item.get("series_code") or item.get("grid") or "").strip()
            if not code:
                continue
            pair = (code, "station_equivalent")
            if pair not in seen:
                seen.add(pair)
                discovered.append(pair)
        next_page = data.get("next_page")
        page = next_page if isinstance(next_page, int) and next_page > page else None
    return tuple(discovered) if discovered else fallback


async def _fetch_cases(
    url: str,
    headers: dict[str, str],
    cases: tuple[tuple[str, str], ...],
    *,
    discover: bool = True,
) -> list[dict[str, Any]]:
    fetched: list[dict[str, Any]] = []
    async with httpx.AsyncClient(headers=headers, timeout=60.0) as client:
        async with streamable_http_client(url, http_client=client) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                target_cases = (
                    await _discover_multi_bus_cases(session, fallback=cases)
                    if discover
                    else cases
                )
                for code, case_kind in target_cases:
                    reply = await session.call_tool(
                        "get_national_grid_case",
                        {
                            "grid": code,
                            "case_kind": case_kind,
                            "engine": "pandapower",
                            "purpose": "open",
                        },
                    )
                    data = _extract_response_data(reply)
                    bundle = data.get("bundle")
                    if not isinstance(bundle, dict) or not bundle.get("artifact") or not bundle.get("sha256"):
                        raise RuntimeError(f"{code} did not return a downloadable pandapower bundle")
                    bundle_bytes = await _download_artifact(
                        session,
                        str(bundle["artifact"]),
                        str(bundle["sha256"]),
                    )
                    network_json = _extract_pandapower_json(bundle_bytes)
                    name = str(data.get("name") or code).strip()
                    grid = str(data.get("grid") or "").strip()
                    title = f"{code} · {name}" if name and name != code else code
                    if grid and grid != code and grid not in title:
                        title = f"{title}（{grid}）"
                    scope_note = str(
                        data.get("model_scope")
                        or data.get("limitations")
                        or (data.get("metadata") or {}).get("scope")
                        or ""
                    ).strip()
                    observation_time = str(data.get("observation_time") or "").strip()
                    source_case_id = str(data.get("case_id") or "").strip()
                    aliases = sorted(
                        {
                            alias
                            for alias in (code, code.lower(), name, f"{code} {name}" if name != code else "")
                            if alias
                        }
                    )
                    fetched.append(
                        {
                            "model_id": code,
                            "title": title,
                            "aliases": aliases,
                            "source": f"sgai:{code}",
                            "catalog_group": "SGAI",
                            "case_kind": case_kind,
                            "observation_time": observation_time,
                            "source_case_id": source_case_id,
                            "scope_note": scope_note,
                            "network_json": network_json,
                        }
                    )
    return fetched


def _verify_in_grid_simulator(
    repo_root: Path,
    output_dir: Path,
    entries: list[dict[str, Any]],
    *,
    min_buses: int = DEFAULT_MIN_BUSES,
) -> None:
    check_script = """
import json, math, sys
from pathlib import Path
import pandapower as pp
from grid_simulator.engine import Pandapower340Engine
from grid_simulator.operator_diagram import operator_geometry

engine = Pandapower340Engine()
root = Path(sys.argv[1])
min_buses = int(sys.argv[2])
manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
for row in manifest["models"]:
    payload = (root / row["file"]).read_text(encoding="utf-8")
    net = engine.deserialize(payload)
    geom = operator_geometry(net)
    if len(geom["buses"]) < min_buses:
        raise RuntimeError(f"{row['model_id']} has only {len(geom['buses'])} buses (< min_buses={min_buses})")
    engine.run_ac(net)
    if not getattr(net, "converged", False):
        raise RuntimeError(f"{row['model_id']} AC powerflow did not converge")
    print(f"VERIFIED {row['model_id']}: buses={len(geom['buses'])} branches={len(geom['branches'])} converged=True")
"""
    subprocess.run(
        [
            "uv",
            "run",
            "--no-sync",
            "--project",
            str(repo_root / "packages/grid-simulator"),
            "python",
            "-c",
            check_script,
            str(output_dir),
            str(min_buses),
        ],
        check=True,
    )


def main() -> int:
    repo_root = _repo_root()
    parser = argparse.ArgumentParser(description="Stage verified SGAI pandapower preset cases.")
    parser.add_argument(
        "--connection-file",
        type=Path,
        default=repo_root / ".capstone-agent/auth/data-gateway/connection.json",
        help="Path to the Capstone data-gateway connection JSON.",
    )
    parser.add_argument(
        "--gateway-url",
        default=None,
        help="Optional override for the Data Gateway MCP URL.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(os.environ.get("CAPSTONE_SGAI_MODEL_SOURCE_DIR") or (repo_root / ".grid-agent/runtime/sgai-models")),
        help="Destination directory for staged SGAI preset cases.",
    )
    parser.add_argument(
        "--min-buses",
        type=int,
        default=DEFAULT_MIN_BUSES,
        help="Minimum bus count required for a preset case (default: 4, excluding 2-bus single-branch experiments).",
    )
    parser.add_argument(
        "--no-discover",
        action="store_true",
        help="Stage only DEFAULT_CASES instead of discovering all multi-station equivalent series from the gateway.",
    )
    args = parser.parse_args()

    url, headers = _load_connection(args.connection_file, args.gateway_url)
    fetched = asyncio.run(_fetch_cases(url, headers, DEFAULT_CASES, discover=not args.no_discover))

    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    for stale in output_dir.glob("*.json"):
        stale.unlink()

    manifest_models: list[dict[str, Any]] = []
    for item in fetched:
        filename = f"{item['model_id']}.json"
        raw_bytes = item["network_json"].encode("utf-8")
        digest = hashlib.sha256(raw_bytes).hexdigest()
        (output_dir / filename).write_bytes(raw_bytes)
        manifest_models.append(
            {
                "model_id": item["model_id"],
                "title": item["title"],
                "aliases": item["aliases"],
                "source": item["source"],
                "catalog_group": item["catalog_group"],
                "file": filename,
                "sha256": digest,
                "case_kind": item["case_kind"],
                "observation_time": item["observation_time"],
                "source_case_id": item["source_case_id"],
                "scope_note": item["scope_note"],
            }
        )

    manifest = {
        "schema": MANIFEST_SCHEMA,
        "engine": "pandapower",
        "engine_version": "3.4.0",
        "models": manifest_models,
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    _verify_in_grid_simulator(repo_root, output_dir, manifest_models, min_buses=args.min_buses)
    print(f"Staged {len(manifest_models)} verified SGAI preset cases in {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
