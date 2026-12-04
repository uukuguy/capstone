import {
  Activity,
  BarChart3,
  Boxes,
  CircleDot,
  Database,
  FolderTree,
  LocateFixed,
  Minus,
  MoreHorizontal,
  Plus,
  Search,
  X,
} from "lucide-react";
import {
  Fragment,
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
} from "react";
import type { HttpThreadTransport } from "./threadHttpTransport";
import {
  buildMindMapIndex,
  computeAnchoredPan,
  computeFocusCamera,
  computeMindMapLayout,
  computePreservedZoomPan,
  getGatewayMapScopeState,
  resolveGatewayMapScopeKey,
  searchMindMapNodes,
  subscribeGatewayMapScope,
  updateGatewayMapScopeState,
  type FocusCameraViewport,
  type GatewayMapPartitionState,
  type GatewayRootInfo,
  type PlacedNode,
  type RawMapGraph,
} from "./gatewayMindMapModel";
import GatewayMapInspector from "./GatewayMapInspector";
import "./gatewayMap.css";

const MAX_PAGES = 50;
const EMPTY_GRAPH: RawMapGraph = { nodes: [], edges: [] };

function createLocalState(): GatewayMapPartitionState {
  return {
    graph: EMPTY_GRAPH,
    hasLoaded: false,
    cameraInitialized: false,
    focus: "root:gateway",
    expanded: ["root:gateway"],
    collapsed: [],
    open: false,
    zoom: 1,
    pan: { x: 0, y: 0 },
    userPanned: false,
  };
}

async function readGraph(
  transport: HttpThreadTransport,
  thread: string,
  signal: AbortSignal,
) {
  const graph: RawMapGraph = { nodes: [], edges: [] };
  let cursor = 0;
  for (let pageCount = 0; pageCount < MAX_PAGES && !signal.aborted; pageCount++) {
    const page = (await transport.gatewayMapPage(
      thread,
      cursor,
      signal,
    )) as RawMapGraph & { next_after: number | null };
    if (!Array.isArray(page.nodes) || !Array.isArray(page.edges)) {
      throw Error("invalid map page");
    }
    graph.nodes.push(...page.nodes);
    graph.edges.push(...page.edges);
    if (page.next_after === null) return graph;
    if (!Number.isSafeInteger(page.next_after) || page.next_after <= cursor) {
      throw Error("invalid map cursor");
    }
    cursor = page.next_after;
  }
  if (signal.aborted) {
    throw new DOMException("Aborted", "AbortError");
  }
  return graph;
}

function nodeVisualTokens(item: PlacedNode, svgUid: string) {
  const n = item.node;
  const isMetric = n.dimension === "metric" || item.jumpStyle === "metric";
  let fill = "#fffef9";
  let stroke = "#c4d0c5";
  let strokeWidth = 1.25;
  let filter = `url(#mm-shadow-card-${svgUid})`;
  let strokeDasharray: string | undefined;
  let iconColor = "#285944";
  let badgeFill = "#eaf1ec";
  let badgeText = "#235542";
  let accentBarColor: string | undefined;

  if (n.kind === "root") {
    fill = `url(#mm-grad-root-${svgUid})`;
    stroke = "#3d6653";
    strokeWidth = 1.4;
    filter = `url(#mm-shadow-root-${svgUid})`;
    iconColor = "#b4dec4";
    badgeFill = "rgba(255,254,249,0.16)";
    badgeText = "#ddf0e3";
  } else if (n.kind === "hub") {
    fill = "#fffef9";
    stroke = isMetric ? "#345678" : "#284d3d";
    strokeWidth = item.isFocused ? 2 : 1.5;
    iconColor = isMetric ? "#345678" : "#284d3d";
    badgeFill = isMetric ? "#e7eff7" : "#e8f1eb";
    badgeText = isMetric ? "#2a4d70" : "#235542";
    accentBarColor = iconColor;
  } else if (n.kind === "object_type") {
    fill = item.isFocused ? "#fffef9" : "#f4f8f2";
    stroke = item.isFocused ? "#245b47" : "#b5c6b9";
    strokeWidth = item.isFocused ? 2 : 1.25;
    const hasConfirmed = (n.confirmedCount ?? 0) > 0;
    const hasCandidatesOnly = !hasConfirmed && (n.candidateCount ?? 0) > 0;
    badgeFill = hasConfirmed ? "#e6f0e9" : hasCandidatesOnly ? "#f5efe2" : "#f1eee4";
    badgeText = hasConfirmed ? "#235542" : "#735c31";
  } else if (n.kind === "metric_group" || n.kind === "metric") {
    fill = item.isFocused ? "#fffef9" : "#f4f8fc";
    stroke = item.isFocused ? "#345678" : "#bacae0";
    strokeWidth = item.isFocused ? 2 : 1.25;
    iconColor = "#345678";
    badgeFill = "#e2ebf6";
    badgeText = "#284c70";
  } else if (n.kind === "overflow") {
    fill = "#f3f0e6";
    stroke = "#b3a37f";
    strokeWidth = 1.25;
    strokeDasharray = "4 3";
    filter = "none";
    iconColor = "#7d6636";
  } else {
    fill = "#fffef9";
    stroke = item.isFocused
      ? "#245b47"
      : item.isJump
        ? "#9a712e"
        : "#c5d2c7";
    strokeWidth = item.isFocused ? 2 : 1.25;
    badgeFill = n.candidate || item.isJump ? "#f5efe2" : "#eef3ee";
    badgeText = n.candidate || item.isJump ? "#735622" : "#355644";
  }

  if (item.isFocused) {
    filter = isMetric
      ? `url(#mm-shadow-focus-metric-${svgUid})`
      : `url(#mm-shadow-focus-obj-${svgUid})`;
  }

  return {
    isMetric,
    fill,
    stroke,
    strokeWidth,
    filter,
    strokeDasharray,
    iconColor,
    badgeFill,
    badgeText,
    accentBarColor,
  };
}

function NodeIcon({
  kind,
  dimension,
  x,
  color,
}: {
  kind: string;
  dimension: string;
  x: number;
  color: string;
}) {
  const Icon =
    kind === "root"
      ? Database
      : kind === "hub"
        ? dimension === "metric"
          ? Activity
          : FolderTree
        : kind === "object_type"
          ? Boxes
          : kind === "metric_group"
            ? BarChart3
            : kind === "metric"
              ? Activity
              : kind === "overflow"
                ? MoreHorizontal
                : CircleDot;
  return (
    <Icon
      className="mm-node-icon"
      x={x - 7}
      y={-7}
      width={14}
      height={14}
      color={color}
      strokeWidth={1.7}
      aria-hidden="true"
    />
  );
}

export default function GatewayMap({
  transport,
  thread,
  gateway,
  gatewayInfo,
  sessionTitles,
  onOpenSession,
}: {
  transport: HttpThreadTransport;
  thread: string;
  gateway?: string;
  gatewayInfo?: GatewayRootInfo;
  sessionTitles?: ReadonlyMap<string, string>;
  onOpenSession?: (threadId: string, attemptId?: string) => void;
}) {
  const rawUid = useId();
  const svgUid = useMemo(() => rawUid.replace(/[^a-zA-Z0-9_-]/g, ""), [rawUid]);
  const workspaceName = (transport as { workspaceName?: string }).workspaceName;
  const scopeKey = resolveGatewayMapScopeKey(
    workspaceName,
    gatewayInfo?.instanceId,
    gatewayInfo?.instanceName ?? gateway,
  );

  const [viewState, setLocalViewState] = useState<GatewayMapPartitionState>(() =>
    scopeKey ? getGatewayMapScopeState(scopeKey) : createLocalState(),
  );
  const [readFailed, setReadFailed] = useState(false);
  const [status, setStatus] = useState(() => {
    const initial = scopeKey ? getGatewayMapScopeState(scopeKey) : undefined;
    if (initial?.hasLoaded) {
      return initial.graph.nodes.length ? "" : "尚未探索此网关";
    }
    return "正在读取网关全景…";
  });
  const [filterFocus, setFilterFocus] = useState(false);
  const [query, setQuery] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);
  const [arrival, setArrival] = useState<
    { id: string; count: number } | undefined
  >();
  const [isPanning, setIsPanning] = useState(false);
  const [size, setSize] = useState({ w: 540, h: 640 });
  const [containerW, setContainerW] = useState(540);
  const [stageHidden, setStageHidden] = useState(false);
  const [tooltip, setTooltip] = useState<
    { title: string; subtitle: string; left: number; top: number } | undefined
  >();

  const patchViewState = useCallback(
    (updater: (prev: GatewayMapPartitionState) => GatewayMapPartitionState) => {
      if (scopeKey) {
        updateGatewayMapScopeState(scopeKey, updater);
      } else {
        setLocalViewState(updater);
      }
    },
    [scopeKey],
  );

  useEffect(() => {
    if (!scopeKey) return;
    setLocalViewState(getGatewayMapScopeState(scopeKey));
    return subscribeGatewayMapScope(scopeKey, () => {
      setLocalViewState(getGatewayMapScopeState(scopeKey));
    });
  }, [scopeKey]);

  const effectiveGraph = readFailed ? EMPTY_GRAPH : viewState.graph;
  const focus = viewState.focus;
  const open = viewState.open;
  const zoom = viewState.zoom;
  const pan = viewState.pan;
  const userPanned = viewState.userPanned;
  const collapsed = useMemo(
    () => new Set(viewState.collapsed),
    [viewState.collapsed],
  );
  const expanded = useMemo(
    () => new Set(viewState.expanded),
    [viewState.expanded],
  );

  const rootRef = useRef<HTMLElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const searchWrapRef = useRef<HTMLDivElement>(null);
  const dragRef = useRef<
    | {
        startX: number;
        startY: number;
        panX: number;
        panY: number;
        moved: boolean;
      }
    | undefined
  >(undefined);
  const zoomRef = useRef(zoom);
  const panRef = useRef(pan);
  zoomRef.current = zoom;
  panRef.current = pan;
  const scopeKeyRef = useRef(scopeKey);
  scopeKeyRef.current = scopeKey;

  useEffect(() => {
    setArrival(undefined);
    setTooltip(undefined);
    setReadFailed(false);

    if (!scopeKey) {
      setLocalViewState(createLocalState());
      setStatus("正在读取网关全景…");
    } else {
      const current = getGatewayMapScopeState(scopeKey);
      setStatus(
        current.hasLoaded
          ? current.graph.nodes.length
            ? ""
            : "尚未探索此网关"
          : "正在读取网关全景…",
      );
    }

    if (stageHidden) return;

    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const initialState = scopeKey ? getGatewayMapScopeState(scopeKey) : undefined;
    let prior: Set<string> | undefined = initialState?.hasLoaded
      ? new Set([
          ...initialState.graph.nodes.map((n) => n.id),
          ...initialState.graph.edges.map((e) => e.id),
        ])
      : undefined;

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
          if (count > 0) {
            const edge = next.edges.find((item) => !prior!.has(item.id));
            setArrival({
              id: added[0]?.id ?? edge?.source ?? "root:gateway",
              count,
            });
          }
        }
        prior = ids;
        setReadFailed(false);
        patchViewState((prev) => ({
          ...prev,
          graph: next,
          hasLoaded: true,
        }));
        setStatus(next.nodes.length ? "" : "尚未探索此网关");
      } catch {
        if (!controller.signal.aborted) {
          setReadFailed(true);
          setStatus("暂时无法读取网关全景，正在重试。");
        }
      } finally {
        if (!controller.signal.aborted) {
          timer = setTimeout(refresh, 5000);
        }
      }
    }
    void refresh();
    return () => {
      controller.abort();
      if (timer) clearTimeout(timer);
    };
  }, [transport, thread, scopeKey, stageHidden, patchViewState]);

  useEffect(() => {
    if (typeof ResizeObserver === "undefined") return;
    const stageEl = stageRef.current;
    const rootEl = rootRef.current;
    if (!stageEl && !rootEl) return;
    const observer = new ResizeObserver(() => {
      if (stageEl) {
        const r = stageEl.getBoundingClientRect();
        if (r.width > 0 && r.height > 0) {
          setStageHidden(false);
          setSize((prev) =>
            Math.abs(prev.w - r.width) < 0.5 && Math.abs(prev.h - r.height) < 0.5
              ? prev
              : { w: r.width, h: r.height },
          );
        } else {
          setStageHidden(true);
        }
      }
      if (rootEl) {
        const rr = rootEl.getBoundingClientRect();
        if (rr.width > 0) {
          setContainerW((prev) => (Math.abs(prev - rr.width) < 0.5 ? prev : rr.width));
        }
      }
    });
    if (stageEl) observer.observe(stageEl);
    if (rootEl) observer.observe(rootEl);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    function handleOutside(e: PointerEvent) {
      if (
        searchWrapRef.current &&
        !searchWrapRef.current.contains(e.target as Node)
      ) {
        setSearchOpen(false);
      }
    }
    document.addEventListener("pointerdown", handleOutside);
    return () => document.removeEventListener("pointerdown", handleOutside);
  }, []);

  const index = useMemo(
    () =>
      buildMindMapIndex(effectiveGraph, {
        ...gatewayInfo,
        instanceName: gatewayInfo?.instanceName ?? gateway,
      }),
    [effectiveGraph, gateway, gatewayInfo],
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

  const searchResults = useMemo(
    () => searchMindMapNodes(index, query).slice(0, 12),
    [index, query],
  );

  const readViewport = useCallback(
    (inspectorOpen: boolean): FocusCameraViewport => {
      const inspectorEl =
        rootRef.current?.querySelector<HTMLElement>(".mm-inspector");
      const inspectorHeight = inspectorEl
        ? inspectorEl.getBoundingClientRect().height || 228
        : 228;
      return {
        width: size.w,
        height: size.h,
        inspectorOpen,
        inspectorHeight,
        floatingInspector: inspectorOpen && containerW < 880,
      };
    },
    [size.w, size.h, containerW],
  );

  const centerOnCurrentFocus = useCallback(() => {
    const cam = computeFocusCamera(layout, index, readViewport(open));
    patchViewState((prev) => ({
      ...prev,
      zoom: cam.zoom,
      pan: cam.pan,
      cameraInitialized: true,
    }));
  }, [layout, index, open, readViewport, patchViewState]);

  useEffect(() => {
    if (stageHidden || viewState.cameraInitialized || index.nodes.size === 0) {
      return;
    }
    centerOnCurrentFocus();
  }, [
    stageHidden,
    viewState.cameraInitialized,
    index.nodes.size,
    centerOnCurrentFocus,
  ]);

  // Attach non-passive wheel listener for smooth cursor-anchored zooming
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    function onWheel(e: WheelEvent) {
      e.preventDefault();
      const rect = svg!.getBoundingClientRect();
      const dx = e.clientX - rect.left - rect.width / 2;
      const dy = e.clientY - rect.top - rect.height / 2;
      const prevZoom = zoomRef.current;
      const nextZoom = Math.max(
        0.45,
        Math.min(2.4, prevZoom * Math.exp(-e.deltaY * 0.0018)),
      );
      const ratio = nextZoom / prevZoom;
      const prevPan = panRef.current;
      const nextPan = {
        x: dx - (dx - prevPan.x) * ratio,
        y: dy - (dy - prevPan.y) * ratio,
      };
      const key = scopeKeyRef.current;
      if (key) {
        updateGatewayMapScopeState(key, (prev) => ({
          ...prev,
          zoom: nextZoom,
          pan: nextPan,
          userPanned: true,
          cameraInitialized: true,
        }));
      } else {
        setLocalViewState((prev) => ({
          ...prev,
          zoom: nextZoom,
          pan: nextPan,
          userPanned: true,
          cameraInitialized: true,
        }));
      }
    }
    svg.addEventListener("wheel", onWheel, { passive: false });
    return () => svg.removeEventListener("wheel", onWheel);
  }, []);

  const zoomBy = useCallback(
    (factor: number) => {
      const prevZoom = zoomRef.current;
      const nextZoom = Math.max(0.45, Math.min(2.4, prevZoom * factor));
      const ratio = nextZoom / prevZoom;
      patchViewState((prev) => ({
        ...prev,
        zoom: nextZoom,
        pan: {
          x: prev.pan.x * ratio,
          y: prev.pan.y * ratio,
        },
        userPanned: true,
        cameraInitialized: true,
      }));
    },
    [patchViewState],
  );

  function toggleGate(id: string) {
    const oldPlaced = layout.placedMap.get(id);
    if (oldPlaced?.expanded) {
      patchViewState((prev) => {
        const nextFocus = layout.focusChain.includes(id) ? id : prev.focus;
        const nextCollapsed = new Set(prev.collapsed);
        nextCollapsed.add(id);
        const nextExpanded = new Set(prev.expanded);
        nextExpanded.delete(id);
        const nextLayout = computeMindMapLayout(index, {
          focusedId: nextFocus,
          manualCollapsed: nextCollapsed,
          manualExpanded: nextExpanded,
        });
        const newPlaced = nextLayout.placedMap.get(id);
        const nextPan =
          oldPlaced && newPlaced
            ? computeAnchoredPan(
                oldPlaced,
                newPlaced,
                prev.pan,
                prev.zoom,
                readViewport(prev.open),
              )
            : prev.pan;
        return {
          ...prev,
          focus: nextFocus,
          pan: nextPan,
          cameraInitialized: true,
          collapsed: [...nextCollapsed],
          expanded: [...nextExpanded],
        };
      });
    } else {
      patchViewState((prev) => {
        const nextCollapsed = new Set(prev.collapsed);
        let cur: string | undefined = id;
        while (cur) {
          nextCollapsed.delete(cur);
          cur = index.parentMap.get(cur);
        }
        const nextExpanded = new Set(prev.expanded);
        nextExpanded.add(id);
        const nextLayout = computeMindMapLayout(index, {
          focusedId: prev.focus,
          manualCollapsed: nextCollapsed,
          manualExpanded: nextExpanded,
        });
        const newPlaced = nextLayout.placedMap.get(id);
        const nextPan =
          oldPlaced && newPlaced
            ? computeAnchoredPan(
                oldPlaced,
                newPlaced,
                prev.pan,
                prev.zoom,
                readViewport(prev.open),
              )
            : prev.pan;
        return {
          ...prev,
          pan: nextPan,
          cameraInitialized: true,
          collapsed: [...nextCollapsed],
          expanded: [...nextExpanded],
        };
      });
    }
  }

  function select(id: string, mode: "anchor" | "center" = "center") {
    setTooltip(undefined);
    if (id.startsWith("overflow:jumps:") || id.startsWith("overflow:")) {
      const isItemOverflow = !id.startsWith("overflow:jumps:");
      const target = id.slice(
        isItemOverflow ? "overflow:".length : "overflow:jumps:".length,
      );
      setFilterFocus(isItemOverflow);
      const oldPlaced = layout.placedMap.get(target);
      patchViewState((prev) => {
        const nextPan =
          oldPlaced
            ? computeAnchoredPan(
                oldPlaced,
                oldPlaced,
                prev.pan,
                prev.zoom,
                readViewport(true),
              )
            : prev.pan;
        return {
          ...prev,
          focus: target,
          open: true,
          pan: nextPan,
          cameraInitialized: true,
        };
      });
      return;
    }
    const targetId = index.nodes.has(id) ? id : "root:gateway";
    const chain: string[] = [];
    let cur: string | undefined = targetId;
    while (cur && !chain.includes(cur)) {
      chain.unshift(cur);
      cur = index.parentMap.get(cur);
    }

    const oldPlaced = layout.placedMap.get(targetId);
    setFilterFocus(false);
    patchViewState((prev) => {
      const nextCollapsed = new Set(prev.collapsed);
      for (const ancestor of chain) nextCollapsed.delete(ancestor);
      const nextExpandedList = [...new Set(["root:gateway", ...chain])];
      const nextLayout = computeMindMapLayout(index, {
        focusedId: targetId,
        manualCollapsed: nextCollapsed,
        manualExpanded: new Set(nextExpandedList),
      });
      const newPlaced = nextLayout.placedMap.get(targetId);
      const viewport = readViewport(true);
      const nextPan =
        mode === "anchor" && oldPlaced && newPlaced
          ? computeAnchoredPan(oldPlaced, newPlaced, prev.pan, prev.zoom, viewport)
          : computePreservedZoomPan(nextLayout, index, viewport, prev.zoom);
      // Preserve current zoom; active lineage auto-folds unrelated deep branches
      return {
        ...prev,
        focus: targetId,
        open: true,
        pan: nextPan,
        cameraInitialized: true,
        collapsed: [...nextCollapsed],
        expanded: nextExpandedList,
      };
    });
  }

  function showTooltip(item: PlacedNode, targetEl: SVGGElement) {
    const stageEl = stageRef.current;
    if (!stageEl || item.node.kind === "overflow") return;
    const stageRect = stageEl.getBoundingClientRect();
    const nodeRect = targetEl.getBoundingClientRect();
    const n = item.node;
    const jCount = (index.jumpsMap.get(n.id) ?? []).length;
    const cCount = (index.childrenMap.get(n.id) ?? []).length;
    const subtitle =
      n.kind === "metric"
        ? `指标定义${n.unit ? ` · 单位 ${n.unit}` : ""}${jCount ? ` · 关联 ${jCount} 对象` : ""}`
        : n.kind === "object_type"
          ? `业务对象类型 · 已探 ${n.exploredCount ?? 0} 项${jCount ? ` · 声明关联 ${jCount}` : ""}`
          : n.kind === "hub"
            ? `${n.badge ? `${n.badge} · ` : ""}${cCount} 个下级分类`
            : `${n.candidate ? "检索候选 · " : ""}${cCount ? `${cCount} 子项` : "叶节点"}${jCount ? ` · ${jCount} 关联` : ""}`;
    setTooltip({
      title: n.label,
      subtitle,
      left: Math.max(
        96,
        Math.min(
          stageRect.width - 96,
          nodeRect.left - stageRect.left + nodeRect.width / 2,
        ),
      ),
      top: Math.max(54, nodeRect.top - stageRect.top),
    });
  }

  return (
    <section
      className="gateway-map"
      ref={rootRef}
      aria-label="网关目录脑图"
    >
      <header className="mm-topbar">
        <nav className="mm-breadcrumbs" aria-label="当前聚焦路径">
          {layout.focusChain.map((id, idx) => {
            const node = index.nodes.get(id);
            const isLast = idx === layout.focusChain.length - 1;
            return (
              <Fragment key={id}>
                {idx > 0 && (
                  <span className="mm-crumb-sep" aria-hidden="true">
                    ›
                  </span>
                )}
                <button
                  type="button"
                  className={`mm-crumb${isLast ? " is-current" : ""}`}
                  title={node?.label}
                  onClick={() => select(id)}
                >
                  {node?.label}
                </button>
              </Fragment>
            );
          })}
        </nav>

        <div className="mm-tools">
          <div className="mm-search-wrap" ref={searchWrapRef}>
            <Search
              size={13}
              className="mm-search-icon"
              aria-hidden="true"
            />
            <input
              type="search"
              className="mm-search"
              placeholder="搜索对象、类型或指标…"
              aria-label="搜索导图节点"
              autoComplete="off"
              value={query}
              onFocus={() => {
                if (query.trim()) setSearchOpen(true);
              }}
              onChange={(e) => {
                setQuery(e.target.value);
                setSearchOpen(Boolean(e.target.value.trim()));
              }}
              onKeyDown={(e) => {
                if (e.key === "Escape") {
                  setSearchOpen(false);
                  e.currentTarget.blur();
                }
              }}
            />
            {query && (
              <button
                type="button"
                className="mm-search-clear"
                aria-label="清空搜索"
                onClick={() => {
                  setQuery("");
                  setSearchOpen(false);
                }}
              >
                <X size={12} aria-hidden="true" />
              </button>
            )}
            {searchOpen && query.trim() && (
              <div className="mm-search-dropdown" role="listbox">
                {searchResults.length > 0 ? (
                  searchResults.map((n) => (
                    <button
                      key={n.id}
                      type="button"
                      className="mm-search-item"
                      onClick={() => {
                        select(n.id);
                        setQuery("");
                        setSearchOpen(false);
                      }}
                    >
                      <span className="mm-search-item-text">
                        <strong>{n.label}</strong>
                        <small>{n.code || n.typeCode || n.kind}</small>
                      </span>
                      <span
                        className={`mm-search-tag${n.dimension === "metric" ? " is-metric" : n.candidate ? " is-candidate" : ""}`}
                      >
                        {n.badge ||
                          (n.dimension === "metric"
                            ? "指标"
                            : n.kind === "object_type"
                              ? "类型"
                              : "对象")}
                      </span>
                    </button>
                  ))
                ) : (
                  <div className="mm-search-empty">未找到匹配的目录节点</div>
                )}
              </div>
            )}
          </div>

          <div className="mm-zoom-group">
            <button
              type="button"
              className="mm-icon-btn"
              title="缩小"
              aria-label="缩小画布"
              onClick={() => zoomBy(1 / 1.18)}
            >
              <Minus size={14} aria-hidden="true" />
            </button>
            <output className="mm-zoom-label" aria-label="缩放比例">
              {Math.round(zoom * 100)}%
            </output>
            <button
              type="button"
              className="mm-icon-btn"
              title="放大"
              aria-label="放大画布"
              onClick={() => zoomBy(1.18)}
            >
              <Plus size={14} aria-hidden="true" />
            </button>
            <button
              type="button"
              className="mm-icon-btn"
              title="居中聚焦当前节点"
              aria-label="居中聚焦当前节点"
              onClick={() => {
                patchViewState((prev) => ({ ...prev, userPanned: false }));
                centerOnCurrentFocus();
              }}
            >
              <LocateFixed size={14} aria-hidden="true" />
            </button>
          </div>
        </div>
      </header>

      <div className="mm-body">
        <div className="mm-stage" ref={stageRef}>
          <div className="mm-legend" aria-hidden="true">
            <span className="mm-legend-item">
              <i className="mm-legend-line" />
              层级主干
            </span>
            <span className="mm-legend-item">
              <i className="mm-legend-line is-jump" />
              跨维指标
            </span>
            <span className="mm-legend-item">
              <i className="mm-legend-line is-schema" />
              声明关联
            </span>
          </div>

          {status && (
            <p className="mm-status-pill" role="status">
              {status}
            </p>
          )}

          {arrival && (
            <div className="mm-arrival-pill" role="status">
              <span className="mm-arrival-dot" aria-hidden="true" />
              <span>发现 +{arrival.count} 项新目录记录</span>
              <button
                type="button"
                className="mm-arrival-btn"
                onClick={() => {
                  select(arrival.id);
                  setArrival(undefined);
                }}
              >
                点击定位
              </button>
            </div>
          )}

          {tooltip && (
            <div
              className="mm-tooltip"
              style={{ left: `${tooltip.left}px`, top: `${tooltip.top}px` }}
            >
              <strong>{tooltip.title}</strong>
              <span>{tooltip.subtitle}</span>
            </div>
          )}

          <svg
            ref={svgRef}
            className={isPanning ? "is-panning" : undefined}
            viewBox={`0 0 ${size.w.toFixed(1)} ${size.h.toFixed(1)}`}
            aria-label="网关数据关系画布"
            onPointerDown={(e) => {
              if (e.button !== 0) return;
              const target = e.target as Element | null;
              if (target?.closest(".mm-gate") || target?.closest(".mm-node")) {
                return;
              }
              dragRef.current = {
                startX: e.clientX,
                startY: e.clientY,
                panX: pan.x,
                panY: pan.y,
                moved: false,
              };
              e.currentTarget.setPointerCapture(e.pointerId);
            }}
            onPointerMove={(e) => {
              const d = dragRef.current;
              if (!d) return;
              const dx = e.clientX - d.startX;
              const dy = e.clientY - d.startY;
              if (!d.moved && Math.abs(dx) + Math.abs(dy) < 3) return;
              d.moved = true;
              setIsPanning(true);
              setTooltip(undefined);
              patchViewState((prev) => ({
                ...prev,
                pan: { x: d.panX + dx, y: d.panY + dy },
                userPanned: true,
                cameraInitialized: true,
              }));
            }}
            onPointerUp={() => {
              dragRef.current = undefined;
              setIsPanning(false);
            }}
            onPointerCancel={() => {
              dragRef.current = undefined;
              setIsPanning(false);
            }}
            onPointerLeave={() => {
              setTooltip(undefined);
            }}
          >
            <defs>
              <linearGradient
                id={`mm-grad-root-${svgUid}`}
                x1="0%"
                y1="0%"
                x2="100%"
                y2="100%"
              >
                <stop offset="0%" stopColor="#274738" />
                <stop offset="100%" stopColor="#192f25" />
              </linearGradient>
              <filter
                id={`mm-shadow-root-${svgUid}`}
                x="-15%"
                y="-25%"
                width="130%"
                height="175%"
              >
                <feDropShadow
                  dx="0"
                  dy="6"
                  stdDeviation="6"
                  floodColor="#15261e"
                  floodOpacity="0.18"
                />
              </filter>
              <filter
                id={`mm-shadow-card-${svgUid}`}
                x="-12%"
                y="-20%"
                width="124%"
                height="165%"
              >
                <feDropShadow
                  dx="0"
                  dy="2"
                  stdDeviation="3.5"
                  floodColor="#1a2c23"
                  floodOpacity="0.06"
                />
              </filter>
              <filter
                id={`mm-shadow-focus-obj-${svgUid}`}
                x="-18%"
                y="-30%"
                width="136%"
                height="190%"
              >
                <feDropShadow
                  dx="0"
                  dy="5"
                  stdDeviation="7"
                  floodColor="#245b47"
                  floodOpacity="0.2"
                />
              </filter>
              <filter
                id={`mm-shadow-focus-metric-${svgUid}`}
                x="-18%"
                y="-30%"
                width="136%"
                height="190%"
              >
                <feDropShadow
                  dx="0"
                  dy="5"
                  stdDeviation="7"
                  floodColor="#345678"
                  floodOpacity="0.2"
                />
              </filter>
            </defs>

            <g
              className="mm-camera"
              transform={`translate(${(size.w / 2 + pan.x).toFixed(1)} ${(size.h / 2 + pan.y).toFixed(1)}) scale(${zoom.toFixed(3)})`}
            >
              <g className="mm-edges-layer">
                {layout.hierarchyEdges.map((e) => {
                  const isMetric = e.dimension === "metric";
                  let stroke = isMetric ? "#3a648c" : "#2f6851";
                  let strokeWidth = 1.75;
                  let strokeOpacity = 0.9;
                  if (e.onLineage) {
                    stroke = isMetric ? "#2c5377" : "#245b47";
                    strokeWidth = 2.35;
                    strokeOpacity = 1;
                  } else if (!e.fromFocus) {
                    stroke = isMetric ? "#9eb3c8" : "#aebfb4";
                    strokeWidth = 1.3;
                    strokeOpacity = 0.58;
                  }
                  return (
                    <path
                      key={`${e.source}:${e.target}`}
                      className="mm-curve"
                      d={e.path}
                      stroke={stroke}
                      strokeWidth={strokeWidth}
                      strokeOpacity={strokeOpacity}
                    />
                  );
                })}

                {layout.jumpEdges.map((e) => {
                  const color = e.style === "metric" ? "#3b6794" : "#9a712e";
                  return (
                    <g key={e.target}>
                      <path
                        className="mm-curve-jump"
                        d={e.path}
                        stroke={color}
                        strokeWidth={1.65}
                        strokeOpacity={0.88}
                      />
                      {e.toX !== undefined && e.toY !== undefined && (
                        <circle
                          cx={e.toX}
                          cy={e.toY}
                          r={2.8}
                          fill="#fffef9"
                          stroke={color}
                          strokeWidth={1.4}
                        />
                      )}
                    </g>
                  );
                })}

                {layout.jumpGroupLabels.map((lbl, idx) => (
                  <text
                    key={idx}
                    className="mm-wing-label"
                    x={lbl.x}
                    y={lbl.y}
                  >
                    {lbl.label}
                  </text>
                ))}
              </g>

              <g className="mm-nodes-layer">
                {layout.placedNodes.map((p) => {
                  const halfW = p.w / 2;
                  const halfH = p.h / 2;
                  const tokens = nodeVisualTokens(p, svgUid);
                  const clickTargetId = p.isJump && p.targetId ? p.targetId : p.node.id;
                  const ariaLabel =
                    p.isJump && p.node.kind !== "overflow"
                      ? `关联跳转 ${p.node.label}`
                      : p.node.label;
                  const jumpBadgeX = -Math.min(28, p.w * 0.16);
                  const gateStroke = tokens.isMetric ? "#345678" : "#245b47";
                  const gateFill = p.expanded ? "#fffef9" : gateStroke;

                  return (
                    <g
                      key={p.id}
                      className={`mm-node mm-node-${p.node.kind}${p.isFocused ? " selected" : ""}`}
                      role="button"
                      tabIndex={0}
                      aria-label={ariaLabel}
                      transform={`translate(${p.x.toFixed(1)} ${p.y.toFixed(1)})`}
                      onClick={() =>
                        select(
                          clickTargetId,
                          !p.isJump && p.node.kind !== "overflow"
                            ? "anchor"
                            : "center",
                        )
                      }
                      onPointerEnter={(e) => showTooltip(p, e.currentTarget)}
                      onPointerLeave={() => setTooltip(undefined)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          select(clickTargetId);
                        } else if (e.key === "ArrowLeft") {
                          const parent = index.parentMap.get(clickTargetId);
                          if (parent) {
                            e.preventDefault();
                            select(parent);
                          }
                        } else if (e.key === "ArrowRight" && p.children[0]) {
                          e.preventDefault();
                          select(p.children[0].node.id);
                        } else if (
                          e.key === "ArrowUp" ||
                          e.key === "ArrowDown"
                        ) {
                          const parent = index.parentMap.get(clickTargetId);
                          const siblings = parent
                            ? (index.childrenMap.get(parent) ?? [])
                            : [];
                          const idx = siblings.indexOf(clickTargetId);
                          const next =
                            siblings[idx + (e.key === "ArrowUp" ? -1 : 1)];
                          if (next) {
                            e.preventDefault();
                            select(next);
                          }
                        } else if (e.key === "Escape") {
                          patchViewState((prev) => ({ ...prev, open: false }));
                        }
                      }}
                    >
                      {p.isFocused && (
                        <rect
                          x={-halfW - 4}
                          y={-halfH - 4}
                          width={p.w + 8}
                          height={p.h + 8}
                          rx={p.rx + 3}
                          fill="none"
                          stroke={
                            tokens.isMetric
                              ? "rgba(52,86,120,0.18)"
                              : "rgba(36,91,71,0.18)"
                          }
                          strokeWidth={4}
                        />
                      )}

                      <rect
                        className="mm-node-body"
                        x={-halfW}
                        y={-halfH}
                        width={p.w}
                        height={p.h}
                        rx={p.rx}
                        fill={tokens.fill}
                        stroke={tokens.stroke}
                        strokeWidth={tokens.strokeWidth}
                        strokeDasharray={tokens.strokeDasharray}
                        filter={tokens.filter}
                      />

                      {tokens.accentBarColor && (
                        <rect
                          x={-halfW + 1.5}
                          y={-halfH + 6}
                          width={3.5}
                          height={p.h - 12}
                          rx={2}
                          fill={tokens.accentBarColor}
                        />
                      )}

                      {p.node.kind === "root" && (
                        <circle
                          cx={-halfW + 10}
                          cy={-halfH + 10}
                          r={3.5}
                          fill={
                            index.gatewayInfo.available === false
                              ? "#e07b67"
                              : "#63d198"
                          }
                        />
                      )}

                      <NodeIcon
                        kind={p.node.kind}
                        dimension={p.node.dimension}
                        x={p.iconX}
                        color={tokens.iconColor}
                      />

                      <text
                        className={`mm-node-title${p.node.kind === "root" ? " is-root" : ""}${p.node.kind === "overflow" ? " is-overflow" : ""}`}
                        x={p.textX}
                        y={0.5}
                        textAnchor="start"
                        dominantBaseline="central"
                      >
                        {p.displayLabel}
                      </text>

                      {p.node.badge && p.badgeW > 0 && (
                        <g className="mm-node-chip" pointerEvents="none">
                          <rect
                            x={halfW - p.badgeW - 10}
                            y={-9.5}
                            width={p.badgeW}
                            height={19}
                            rx={9.5}
                            fill={tokens.badgeFill}
                          />
                          <text
                            className="mm-node-chip-text"
                            x={halfW - p.badgeW / 2 - 10}
                            y={0.5}
                            fill={tokens.badgeText}
                          >
                            {p.node.badge}
                          </text>
                        </g>
                      )}

                      {p.depth > 0 && !p.isJump && (
                        <circle
                          cx={-halfW}
                          cy={0}
                          r={3.2}
                          fill="#fffef9"
                          stroke={
                            p.onLineage
                              ? tokens.isMetric
                                ? "#345678"
                                : "#245b47"
                              : "#8aa093"
                          }
                          strokeWidth={1.5}
                        />
                      )}

                      <title>{p.node.label}</title>

                      {p.totalChildren > 0 && !p.isJump && (
                        <g
                          className="mm-gate"
                          role="button"
                          tabIndex={0}
                          aria-label={`${p.expanded ? "折叠" : "展开"} ${p.node.label}`}
                          onClick={(e) => {
                            e.stopPropagation();
                            toggleGate(p.node.id);
                          }}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" || e.key === " ") {
                              e.preventDefault();
                              e.stopPropagation();
                              toggleGate(p.node.id);
                            }
                          }}
                        >
                          <circle
                            cx={halfW}
                            cy={0}
                            r={13}
                            fill="transparent"
                          />
                          <circle
                            className="mm-gate-dot"
                            cx={halfW}
                            cy={0}
                            r={p.expanded ? 4.4 : 5.2}
                            fill={gateFill}
                            stroke={gateStroke}
                            strokeWidth={1.6}
                          />
                          {!p.expanded && (
                            <path
                              d={`M${halfW - 2.3} 0h4.6M${halfW} -2.3v4.6`}
                              stroke="#fffef9"
                              strokeWidth={1.3}
                              strokeLinecap="round"
                              pointerEvents="none"
                            />
                          )}
                        </g>
                      )}

                      {p.jumpCount > 0 && !p.isJump && (
                        <g pointerEvents="none">
                          <rect
                            x={jumpBadgeX - 15}
                            y={halfH - 6.5}
                            width={30}
                            height={13}
                            rx={6.5}
                            fill={p.isFocused ? "#9a712e" : "#f4eee0"}
                            stroke="#9a712e"
                            strokeWidth={1}
                          />
                          <text
                            className="mm-jump-badge"
                            x={jumpBadgeX}
                            y={halfH + 0.5}
                            fill={p.isFocused ? "#fffef9" : "#735521"}
                          >
                            ⇢ {p.jumpCount}
                          </text>
                        </g>
                      )}
                    </g>
                  );
                })}
              </g>
            </g>
          </svg>
        </div>

        <GatewayMapInspector
          index={index}
          focusedId={focus}
          open={open}
          autoFocusFilter={filterFocus}
          currentThreadId={thread}
          sessionTitles={sessionTitles}
          onOpenSession={onOpenSession}
          onClose={() => {
            patchViewState((prev) => ({
              ...prev,
              open: false,
            }));
          }}
          onJumpTo={(targetId) => select(targetId, "center")}
        />
      </div>
    </section>
  );
}
