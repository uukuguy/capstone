import { Database, FolderTree, Activity, Boxes, CircleDot } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { HttpThreadTransport } from "./threadHttpTransport";
import {
  buildMindMapIndex,
  computeMindMapLayout,
  searchMindMapNodes,
  type RawMapGraph,
  type GatewayRootInfo,
} from "./gatewayMindMapModel";
import GatewayMapInspector from "./GatewayMapInspector";
import "./gatewayMap.css";

async function readGraph(
  transport: HttpThreadTransport,
  thread: string,
  signal: AbortSignal,
) {
  const graph: RawMapGraph = { nodes: [], edges: [] };
  let cursor = 0;
  while (!signal.aborted) {
    const page = (await transport.gatewayMapPage(
      thread,
      cursor,
      signal,
    )) as RawMapGraph & { next_after: number | null };
    if (!Array.isArray(page.nodes) || !Array.isArray(page.edges))
      throw Error("invalid map page");
    graph.nodes.push(...page.nodes);
    graph.edges.push(...page.edges);
    if (page.next_after === null) return graph;
    if (!Number.isSafeInteger(page.next_after) || page.next_after <= cursor)
      throw Error("invalid map cursor");
    cursor = page.next_after;
  }
  throw new DOMException("Aborted", "AbortError");
}
export default function GatewayMap({
  transport,
  thread,
  gateway,
  gatewayInfo,
}: {
  transport: HttpThreadTransport;
  thread: string;
  gateway?: string;
  gatewayInfo?: GatewayRootInfo;
}) {
  const [graph, setGraph] = useState<RawMapGraph>({ nodes: [], edges: [] });
  const [status, setStatus] = useState("正在读取网关全景…");
  const [focus, setFocus] = useState("root:gateway");
  const [open, setOpen] = useState(false);
  const [filterFocus, setFilterFocus] = useState(false);
  const [query, setQuery] = useState("");
  const [arrival, setArrival] = useState<
    { id: string; count: number } | undefined
  >();
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 40, y: 80 });
  const [size, setSize] = useState({ w: 540, h: 680 });
  const stage = useRef<HTMLDivElement>(null);
  const drag = useRef<
    { x: number; y: number; pan: { x: number; y: number } } | undefined
  >(undefined);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  useEffect(() => {
    setGraph({ nodes: [], edges: [] });
    setFocus("root:gateway");
    setArrival(undefined);
    setOpen(false);
    setStatus("正在读取网关全景…");
    setCollapsed(new Set());
    setExpanded(new Set());
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let prior: Set<string> | undefined;
    async function refresh() {
      try {
        const next = await readGraph(transport, thread, controller.signal);
        if (controller.signal.aborted) return;
        const ids = new Set([
          ...next.nodes.map((n) => n.id),
          ...next.edges.map((e) => e.id),
        ]);
        if (prior) {
          const added = next.nodes.filter((n) => !prior!.has(n.id));
          const count = [...ids].filter((id) => !prior!.has(id)).length;
          if (count) {
            const edge = next.edges.find((item) => !prior!.has(item.id));
            setArrival({ id: added[0]?.id ?? edge?.source ?? "root:gateway", count });
          }
        }
        prior = ids;
        setGraph(next);
        setStatus(next.nodes.length ? "" : "尚未探索此网关");
      } catch {
        if (!controller.signal.aborted)
          setStatus("暂时无法读取网关全景，正在重试。");
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(refresh, 5000);
      }
    }
    void refresh();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [transport, thread, gateway]);
  useEffect(() => {
    if (!stage.current || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver((entries) => {
      const r = entries[0].contentRect;
      if (r.width && r.height) setSize({ w: r.width, h: r.height });
    });
    observer.observe(stage.current);
    return () => observer.disconnect();
  }, []);
  const index = useMemo(
    () =>
      buildMindMapIndex(graph, {
        ...gatewayInfo,
        instanceName: gatewayInfo?.instanceName ?? gateway,
      }),
    [graph, gateway, gatewayInfo],
  );
  const layout = useMemo(
    () =>
      computeMindMapLayout(index, {
        focusedId: focus,
        manualCollapsed: collapsed,
        manualExpanded: expanded,
      }),
    [index, focus, collapsed, expanded],
  );
  const results = searchMindMapNodes(index, query);
  function focusCamera(id: string, scale = zoom) {
    const p =
      layout.placedMap.get(id) ??
      layout.placedNodes.find((item) => item.node.id === id);
    const drawer = open && size.w < 880 ? stage.current?.querySelector<HTMLElement>(".mm-inspector") : null;
    const availableHeight = drawer ? Math.max(p?.h ?? 36, size.h - drawer.offsetHeight - 24) : size.h;
    if (p)
      setPan({
        x: (!open && id === "root:gateway" ? Math.min(size.w / 2, 90) : open && size.w >= 880 ? (size.w - 320) / 2 : size.w / 2) - p.x * scale,
        y: availableHeight / 2 - p.y * scale,
      });
  }
  useEffect(() => {
    focusCamera(focus);
  }, [focus, open, size.w, size.h]);
  function toggle(id: string) {
    const placed = layout.placedMap.get(id);
    if (placed?.expanded) {
      setFocus(id);
      setCollapsed((s) => new Set(s).add(id));
    } else {
      setCollapsed((s) => {
        const n = new Set(s);
        let current: string | undefined = id;
        while (current) {
          n.delete(current);
          current = index.parentMap.get(current);
        }
        return n;
      });
      setExpanded((s) => new Set(s).add(id));
    }
  }
  function select(id: string) {
    if (id.startsWith("overflow:jumps:")) {
      setFocus(id.slice("overflow:jumps:".length));
      setFilterFocus(false);
      setOpen(true);
      return;
    }
    if (id.startsWith("overflow:")) {
      setFocus(id.slice(9));
      setFilterFocus(true);
      setOpen(true);
      return;
    }
    if (id === focus) focusCamera(id);
    setFocus(id);
    setFilterFocus(false);
    setOpen(true);
    setCollapsed((s) => {
      const n = new Set(s);
      let current: string | undefined = id;
      while (current) {
        n.delete(current);
        current = index.parentMap.get(current);
      }
      return n;
    });
    setExpanded((s) => new Set(s).add(id));
  }
  return (
    <section className="gateway-map">
      <header className="mm-topbar">
        <strong>数据导图</strong>
        <nav>
          {layout.focusChain.map((id) => (
            <button key={id} onClick={() => select(id)}>
              {index.nodes.get(id)?.label}
            </button>
          ))}
        </nav>
        <label>
          搜索{" "}
          <input value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>
        {query && (
          <div className="mm-search-results">
            {results.map((n) => (
              <button
                key={n.id}
                onClick={() => {
                  select(n.id);
                  setQuery("");
                }}
              >
                {n.label}
              </button>
            ))}
          </div>
        )}
        <button onClick={() => setZoom((z) => Math.min(3, z + 0.2))}>
          放大
        </button>
        <button onClick={() => setZoom((z) => Math.max(0.2, z - 0.2))}>
          缩小
        </button>
        <output aria-label="缩放比例">{Math.round(zoom * 100)}%</output>
        <button
          onClick={() => {
            setZoom(1);
            focusCamera(focus, 1);
          }}
        >
          重置
        </button>
      </header>
      <div className="mm-stage" ref={stage}>
        <svg
          viewBox={`0 0 ${size.w} ${size.h}`}
          aria-label="网关数据关系画布"
          onWheel={(e) =>
            setZoom((z) =>
              Math.max(0.2, Math.min(3, z * Math.exp(-e.deltaY * 0.002))),
            )
          }
          onPointerDown={(e) => {
            if (e.target === e.currentTarget) {
              drag.current = { x: e.clientX, y: e.clientY, pan };
              e.currentTarget.setPointerCapture(e.pointerId);
            }
          }}
          onPointerMove={(e) => {
            if (drag.current)
              setPan({
                x: drag.current.pan.x + e.clientX - drag.current.x,
                y: drag.current.pan.y + e.clientY - drag.current.y,
              });
          }}
          onPointerUp={() => {
            drag.current = undefined;
          }}
        >
          <g transform={`translate(${pan.x} ${pan.y}) scale(${zoom})`}>
            {layout.hierarchyEdges.map((e) => (
              <path key={e.target} className="mm-edge" d={e.path} />
            ))}
            {layout.jumpEdges.map((e) => (
              <path key={e.target} className="mm-edge mm-jump" d={e.path} />
            ))}
            {layout.jumpEdges.length > 0 &&
              (() => {
                const first = layout.placedMap.get(layout.jumpEdges[0].target);
                return first ? (
                  <text
                    className="mm-wing-label"
                    x={first.x}
                    y={first.y - first.h / 2 - 12}
                    textAnchor="middle"
                  >
                    关联目录
                  </text>
                ) : null;
              })()}
            {layout.jumpGroupLabels.map((label, i) => (
              <text className="mm-wing-label" key={i} x={label.x} y={label.y}>
                {label.label}
              </text>
            ))}
            {layout.placedNodes.map((p) => (
              <g
                key={p.id}
                className={`mm-node mm-node-${p.node.kind} ${p.node.id === focus ? "selected" : ""}`}
                role="button"
                tabIndex={0}
                aria-label={p.node.label}
                transform={`translate(${p.x} ${p.y})`}
                onClick={() => select(p.node.id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") select(p.node.id);
                  if (e.key === "ArrowLeft") {
                    const parent = index.parentMap.get(p.node.id);
                    if (parent) select(parent);
                  }
                  if (e.key === "ArrowRight" && p.children[0])
                    select(p.children[0].node.id);
                  if (e.key === "ArrowUp" || e.key === "ArrowDown") {
                    const parent = index.parentMap.get(p.node.id);
                    const siblings = parent
                      ? (index.childrenMap.get(parent) ?? [])
                      : [];
                    const i = siblings.indexOf(p.node.id);
                    const next = siblings[i + (e.key === "ArrowUp" ? -1 : 1)];
                    if (next) select(next);
                  }
                  if (e.key === "Escape") setOpen(false);
                }}
              >
                <rect
                  x={-p.w / 2}
                  y={-p.h / 2}
                  width={p.w}
                  height={p.h}
                  rx={
                    p.node.kind === "root"
                      ? 12
                      : p.node.kind === "hub"
                        ? 10
                        : ["object_type", "metric_group"].includes(p.node.kind)
                          ? 9
                          : 18
                  }
                />
                {p.node.kind !== "overflow" &&
                  (() => {
                    const Icon =
                      p.node.kind === "root"
                        ? Database
                        : p.node.kind === "hub"
                          ? FolderTree
                          : p.node.kind === "metric" ||
                              p.node.kind === "metric_group"
                            ? Activity
                            : p.node.kind === "object_type"
                              ? Boxes
                              : CircleDot;
                    return (
                      <Icon
                        className="mm-node-icon"
                        x={-p.w / 2 + 12}
                        y={-7}
                        width={14}
                        height={14}
                        aria-hidden="true"
                      />
                    );
                  })()}
                <text
                  textAnchor="middle"
                  dominantBaseline="central"
                  className="mm-node-label"
                >
                  {p.node.label.length > 13
                    ? `${p.node.label.slice(0, 12)}…`
                    : p.node.label}
                </text>
                {p.node.unit && (
                  <text
                    className="mm-node-badge"
                    x={p.w / 2 - 10}
                    y={-p.h / 2 + 10}
                    textAnchor="end"
                  >
                    {p.node.unit}
                  </text>
                )}
                {p.node.kind === "object_type" && p.totalChildren === 0 && (
                  <text
                    className="mm-node-badge"
                    x={p.w / 2 - 8}
                    y={p.h / 2 - 4}
                    textAnchor="end"
                  >
                    目录定义
                  </text>
                )}
                {p.depth > 0 && (
                  <circle
                    className="mm-parent-port"
                    cx={-p.w / 2}
                    cy="0"
                    r="4"
                  />
                )}
                <title>{p.node.label}</title>
                {p.totalChildren > 0 && (
                  <g
                    role="button"
                    tabIndex={0}
                    aria-label={`${p.expanded ? "折叠" : "展开"} ${p.node.label}`}
                    onClick={(e) => {
                      e.stopPropagation();
                      toggle(p.node.id);
                    }}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.stopPropagation();
                        toggle(p.node.id);
                      }
                    }}
                  >
                    <rect
                      className="mm-gate-hit"
                      x={p.w / 2 - 12}
                      y={-12}
                      width="24"
                      height="24"
                    />
                    <circle className="mm-gate" cx={p.w / 2} cy="0" r="5" />
                    <text className="mm-gate-count" x={p.w / 2 + 12} y="4">
                      {p.expanded ? "−" : p.totalChildren}
                    </text>
                  </g>
                )}
                {p.jumpCount > 0 && (
                  <text
                    className="mm-jump-count"
                    textAnchor="middle"
                    y={p.h / 2 + 14}
                  >
                    <tspan className="mm-jump-port">●</tspan> {p.jumpCount}
                  </text>
                )}
              </g>
            ))}
          </g>
        </svg>
        {status && (
          <p className="mm-status" role="status">
            {status}
          </p>
        )}
        {arrival && (
          <button
            className="mm-status"
            onClick={() => {
              select(arrival.id);
              setArrival(undefined);
            }}
          >
            发现 +{arrival.count} 项新目录记录 · 点击定位
          </button>
        )}
        <GatewayMapInspector
          index={index}
          focusedId={focus}
          open={open}
          autoFocusFilter={filterFocus}
          onClose={() => setOpen(false)}
          onJumpTo={select}
        />
      </div>
    </section>
  );
}
