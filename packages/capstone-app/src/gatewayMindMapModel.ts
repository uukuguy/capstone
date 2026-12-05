export const MAX_VISIBLE_CHILDREN = 6;
export const MAX_VISIBLE_JUMPS = 5;
export const METRIC_UNIT_GROUP_THRESHOLD = 10;

export type ViewLens = "catalog" | "topology" | "session" | "ego";
export type MapFilterMode = "all" | "confirmed" | "hotspot";

export interface RelationPathStep {
  fromId: string;
  toId: string;
  relation: string;
  field?: string;
  table?: string;
  direction: "out" | "in";
  edgeKind: "type_relation" | "instance" | "metric_map" | "type_membership";
}

export interface RelationPathResult {
  nodeIds: string[];
  steps: RelationPathStep[];
}

export interface SourceReceipt {
  tool?: string;
  tool_call_id?: string;
  observed_at?: string;
  output_sha256?: string;
  thread_id?: string;
  attempt_id?: string;
  [key: string]: unknown;
}

export interface RawMapNode {
  id: string;
  kind: string;
  label: string;
  identity?: string[];
  type_label?: string;
  unit?: string;
  description?: string;
  source_table?: string;
  attributes?: Record<string, unknown>;
  candidate?: boolean;
  source_receipt?: SourceReceipt;
  source_receipts?: SourceReceipt[];
  [key: string]: unknown;
}

export interface RawMapEdge {
  id: string;
  source: string;
  target: string;
  relation: string;
  kind?: string;
  field?: string;
  table?: string;
  source_receipt?: SourceReceipt;
  source_receipts?: SourceReceipt[];
  [key: string]: unknown;
}

export interface RawMapGraph {
  nodes: RawMapNode[];
  edges: RawMapEdge[];
}

export interface GatewayRootInfo {
  instanceName?: string;
  instanceId?: string;
  dataSourceLabel?: string;
  environmentLabel?: string;
  available?: boolean;
  endpoint?: string;
  [key: string]: unknown;
}

export type MindMapDimension = "root" | "object" | "metric";

export interface MindMapNode extends RawMapNode {
  dimension: MindMapDimension;
  overflowCount?: number;
  parentId?: string;
  badge?: string;
  code?: string;
  typeCode?: string;
  exploredCount?: number;
  confirmedCount?: number;
  candidateCount?: number;
  sessionIds?: string[];
  sessionCount?: number;
  hasSessionSource?: boolean;
  applicableObjectTypeId?: string;
  unitKey?: string;
  threadId?: string;
}

export interface Jump {
  targetId: string;
  relation: string;
  style: "metric" | "schema";
  edge: RawMapEdge;
}

export interface MindMapIndex {
  nodes: Map<string, MindMapNode>;
  childrenMap: Map<string, string[]>;
  parentMap: Map<string, string>;
  jumpsMap: Map<string, Jump[]>;
  rawEdges: RawMapEdge[];
  metricGroupToObjectType: Map<string, string>;
  objectTypeToObjects: Map<string, string[]>;
  nodeSessions: Map<string, string[]>;
  gatewayInfo: GatewayRootInfo;
  stats: {
    objectTypeCount: number;
    objectCount: number;
    metricGroupCount: number;
    metricCount: number;
    sessionCount: number;
    hotspotCount: number;
    exploredTypeCount: number;
  };
}

export interface PlacedNode {
  id: string;
  targetId?: string;
  node: MindMapNode;
  x: number;
  y: number;
  w: number;
  h: number;
  rx: number;
  depth: number;
  children: PlacedNode[];
  expanded: boolean;
  totalChildren: number;
  jumpCount: number;
  onLineage: boolean;
  isFocused: boolean;
  isDirectChild: boolean;
  isJump: boolean;
  jumpStyle?: "metric" | "schema";
  jumpRelation?: string;
  displayLabel: string;
  iconX: number;
  textX: number;
  badgeW: number;
}

export interface LayoutEdge {
  source: string;
  target: string;
  path: string;
  dimension?: MindMapDimension;
  onLineage?: boolean;
  fromFocus?: boolean;
  style?: "metric" | "schema";
  relation?: string;
  toX?: number;
  toY?: number;
}

export interface MindMapLayout {
  placedNodes: PlacedNode[];
  placedMap: Map<string, PlacedNode>;
  hierarchyEdges: LayoutEdge[];
  jumpEdges: LayoutEdge[];
  jumpGroupLabels: { x: number; y: number; label: string }[];
  focusChain: string[];
}

export interface FocusCameraViewport {
  width: number;
  height: number;
  inspectorOpen: boolean;
  inspectorHeight?: number;
  floatingInspector?: boolean;
}

export interface FocusCamera {
  zoom: number;
  pan: { x: number; y: number };
}

export interface GatewayMapPartitionState {
  graph: RawMapGraph;
  hasLoaded: boolean;
  cameraInitialized: boolean;
  focus: string;
  expanded: string[];
  collapsed: string[];
  open: boolean;
  zoom: number;
  pan: { x: number; y: number };
  userPanned: boolean;
  lens: ViewLens;
  egoCenterId?: string;
  egoHops: 1 | 2;
  filterMode: MapFilterMode;
  highlightCurrentSession: boolean;
  history: string[];
  historyIndex: number;
  recentIds: string[];
  pinnedIds: string[];
  basketIds: string[];
  pathTargetId?: string;
}

const VIEW_STORAGE_PREFIX = "capstone.gateway-map.view.v1:";
const partitionStates = new Map<string, GatewayMapPartitionState>();
const partitionListeners = new Map<string, Set<() => void>>();
const lastInstanceIdByWorkspace = new Map<string, string>();

export function createDefaultGatewayMapState(): GatewayMapPartitionState {
  return {
    graph: { nodes: [], edges: [] },
    hasLoaded: false,
    cameraInitialized: false,
    focus: "root:gateway",
    expanded: ["root:gateway"],
    collapsed: [],
    open: false,
    zoom: 1,
    pan: { x: 0, y: 0 },
    userPanned: false,
    lens: "catalog",
    egoCenterId: undefined,
    egoHops: 1,
    filterMode: "all",
    highlightCurrentSession: false,
    history: ["root:gateway"],
    historyIndex: 0,
    recentIds: [],
    pinnedIds: [],
    basketIds: [],
    pathTargetId: undefined,
  };
}

function isStringArray(v: unknown): v is string[] {
  return Array.isArray(v) && v.every((item) => typeof item === "string" && item.length > 0);
}

function readPersistedView(scopeKey: string): Partial<GatewayMapPartitionState> | null {
  try {
    if (typeof sessionStorage === "undefined") return null;
    const raw = sessionStorage.getItem(`${VIEW_STORAGE_PREFIX}${scopeKey}`);
    if (!raw || raw.length > 65536) return null;
    const parsed = JSON.parse(raw) as Record<string, unknown>;
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return null;
    const out: Partial<GatewayMapPartitionState> = {};
    if (typeof parsed.focus === "string" && parsed.focus) out.focus = parsed.focus;
    if (isStringArray(parsed.expanded)) out.expanded = [...new Set(parsed.expanded)];
    if (isStringArray(parsed.collapsed)) out.collapsed = [...new Set(parsed.collapsed)];
    if (typeof parsed.open === "boolean") out.open = parsed.open;
    if (typeof parsed.userPanned === "boolean") out.userPanned = parsed.userPanned;
    if (typeof parsed.cameraInitialized === "boolean") out.cameraInitialized = parsed.cameraInitialized;
    if (typeof parsed.zoom === "number" && Number.isFinite(parsed.zoom)) {
      out.zoom = Math.max(0.45, Math.min(2.4, parsed.zoom));
    }
    if (
      parsed.pan &&
      typeof parsed.pan === "object" &&
      !Array.isArray(parsed.pan) &&
      typeof (parsed.pan as Record<string, unknown>).x === "number" &&
      typeof (parsed.pan as Record<string, unknown>).y === "number" &&
      Number.isFinite((parsed.pan as Record<string, unknown>).x) &&
      Number.isFinite((parsed.pan as Record<string, unknown>).y)
    ) {
      out.pan = {
        x: (parsed.pan as { x: number }).x,
        y: (parsed.pan as { y: number }).y,
      };
    }
    if (
      parsed.lens === "catalog" ||
      parsed.lens === "topology" ||
      parsed.lens === "session" ||
      parsed.lens === "ego"
    ) {
      out.lens = parsed.lens;
    }
    if (typeof parsed.egoCenterId === "string" && parsed.egoCenterId) {
      out.egoCenterId = parsed.egoCenterId;
    }
    if (parsed.egoHops === 1 || parsed.egoHops === 2) {
      out.egoHops = parsed.egoHops;
    }
    if (
      parsed.filterMode === "all" ||
      parsed.filterMode === "confirmed" ||
      parsed.filterMode === "hotspot"
    ) {
      out.filterMode = parsed.filterMode;
    }
    if (typeof parsed.highlightCurrentSession === "boolean") {
      out.highlightCurrentSession = parsed.highlightCurrentSession;
    }
    if (isStringArray(parsed.history) && parsed.history.length > 0) {
      out.history = parsed.history.slice(-30);
    }
    if (typeof parsed.historyIndex === "number" && Number.isSafeInteger(parsed.historyIndex)) {
      const len = out.history?.length ?? 1;
      out.historyIndex = Math.max(0, Math.min(len - 1, parsed.historyIndex));
    }
    if (isStringArray(parsed.recentIds)) out.recentIds = [...new Set(parsed.recentIds)].slice(0, 8);
    if (isStringArray(parsed.pinnedIds)) out.pinnedIds = [...new Set(parsed.pinnedIds)].slice(0, 12);
    if (isStringArray(parsed.basketIds)) out.basketIds = [...new Set(parsed.basketIds)].slice(0, 6);
    if (typeof parsed.pathTargetId === "string" && parsed.pathTargetId) {
      out.pathTargetId = parsed.pathTargetId;
    }
    return out;
  } catch {
    return null;
  }
}

function writePersistedView(scopeKey: string, state: GatewayMapPartitionState): void {
  try {
    if (typeof sessionStorage === "undefined") return;
    const payload = JSON.stringify({
      focus: state.focus,
      expanded: state.expanded,
      collapsed: state.collapsed,
      open: state.open,
      zoom: state.zoom,
      pan: state.pan,
      userPanned: state.userPanned,
      cameraInitialized: state.cameraInitialized,
      lens: state.lens,
      egoCenterId: state.egoCenterId,
      egoHops: state.egoHops,
      filterMode: state.filterMode,
      highlightCurrentSession: state.highlightCurrentSession,
      history: state.history.slice(-30),
      historyIndex: state.historyIndex,
      recentIds: state.recentIds.slice(0, 8),
      pinnedIds: state.pinnedIds.slice(0, 12),
      basketIds: state.basketIds.slice(0, 6),
      pathTargetId: state.pathTargetId,
    });
    if (payload.length <= 65536) {
      sessionStorage.setItem(`${VIEW_STORAGE_PREFIX}${scopeKey}`, payload);
    }
  } catch {
    /* Storage quota never blocks live mind-map interaction. */
  }
}

export function resolveGatewayMapScopeKey(
  workspaceName?: string,
  instanceId?: string,
  gatewayName?: string,
): string | undefined {
  const ws = workspaceName?.trim();
  const inst = instanceId?.trim();
  const name = gatewayName?.trim();
  if (!ws && !inst && !name) return undefined;
  const scopeWs = ws || "default";
  if (inst) {
    lastInstanceIdByWorkspace.set(scopeWs, inst);
    const key = `${scopeWs}::${inst}`;
    if (!partitionStates.has(key)) {
      const candidates = [
        ...(name ? [`${scopeWs}::name:${name}`] : []),
        `${scopeWs}::active`,
      ];
      for (const fallback of candidates) {
        const existing = partitionStates.get(fallback);
        if (existing) {
          partitionStates.set(key, existing);
          writePersistedView(key, existing);
          break;
        }
      }
    }
    return key;
  }
  const remembered = lastInstanceIdByWorkspace.get(scopeWs);
  if (remembered) return `${scopeWs}::${remembered}`;
  if (name) return `${scopeWs}::name:${name}`;
  return `${scopeWs}::active`;
}

export function getGatewayMapScopeState(scopeKey: string): GatewayMapPartitionState {
  let state = partitionStates.get(scopeKey);
  if (!state) {
    const persisted = readPersistedView(scopeKey);
    state = { ...createDefaultGatewayMapState(), ...(persisted ?? {}) };
    partitionStates.set(scopeKey, state);
  }
  return state;
}

export function updateGatewayMapScopeState(
  scopeKey: string,
  updater: (prev: GatewayMapPartitionState) => GatewayMapPartitionState,
): GatewayMapPartitionState {
  const prev = getGatewayMapScopeState(scopeKey);
  const next = updater(prev);
  if (next === prev) return prev;
  partitionStates.set(scopeKey, next);
  writePersistedView(scopeKey, next);
  const listeners = partitionListeners.get(scopeKey);
  if (listeners) {
    for (const listener of [...listeners]) {
      listener();
    }
  }
  return next;
}

export function subscribeGatewayMapScope(
  scopeKey: string,
  listener: () => void,
): () => void {
  let set = partitionListeners.get(scopeKey);
  if (!set) {
    set = new Set();
    partitionListeners.set(scopeKey, set);
  }
  set.add(listener);
  return () => {
    set?.delete(listener);
    if (set && set.size === 0) {
      partitionListeners.delete(scopeKey);
    }
  };
}

export function resetGatewayMapScopesForTest(): void {
  partitionStates.clear();
  partitionListeners.clear();
  lastInstanceIdByWorkspace.clear();
}

const HIERARCHY_RELATION_RE = /(^|_)(parent|super|upper|owner)($|_)/i;
const NUMERIC_CODE_RE = /^\d{2,}$/;

function cleanMetricTypeLabel(raw: string): string {
  const cleaned = raw.replace(/(基本信息|台账)$/, "").trim();
  return cleaned || raw;
}

export function measureLabelUnits(text: string): number {
  let px = 0;
  for (const ch of String(text || "")) {
    px += ch.charCodeAt(0) > 255 ? 13 : 7.5;
  }
  return px;
}

export function truncateDisplayLabel(label: string, maxUnits = 178): string {
  let acc = 0;
  let out = "";
  for (const ch of String(label || "")) {
    const w = ch.charCodeAt(0) > 255 ? 13 : 7.5;
    if (acc + w > maxUnits) {
      return `${out.trimEnd()}…`;
    }
    acc += w;
    out += ch;
  }
  return out;
}

function nodeGeometry(node: MindMapNode): {
  w: number;
  h: number;
  rx: number;
  displayLabel: string;
  iconX: number;
  textX: number;
  badgeW: number;
} {
  const badgeW = node.badge ? Math.ceil(measureLabelUnits(node.badge) + 14) : 0;
  const maxW =
    node.kind === "root" || node.kind === "hub"
      ? 248
      : node.kind === "overflow"
        ? 224
        : 256;
  const minW =
    node.kind === "root" ? 146 : node.kind === "hub" ? 160 : 136;
  const iconOffset = node.kind === "hub" ? 20 : 18;
  const leftReserved = node.kind === "overflow" ? 30 : iconOffset + 14;
  const rightReserved = badgeW > 0 ? badgeW + 20 : 18;

  const maxLabelUnits = Math.max(64, maxW - leftReserved - rightReserved - 12);
  const displayLabel =
    node.kind === "overflow"
      ? node.label
      : truncateDisplayLabel(node.label, maxLabelUnits);
  const labelW = measureLabelUnits(displayLabel);

  const w = Math.max(
    minW,
    Math.min(maxW, Math.ceil(leftReserved + labelW + rightReserved)),
  );
  const h =
    node.kind === "root"
      ? 44
      : node.kind === "hub"
        ? 40
        : node.kind === "object_type" ||
            node.kind === "metric_group" ||
            node.kind === "metric_unit_group" ||
            node.kind === "session_group"
          ? 36
          : node.kind === "overflow"
            ? 30
            : 34;
  const rx =
    node.kind === "root"
      ? 12
      : node.kind === "hub"
        ? 10
        : node.kind === "object_type" ||
            node.kind === "metric_group" ||
            node.kind === "metric_unit_group" ||
            node.kind === "session_group"
          ? 9
          : node.kind === "overflow"
            ? 15
            : 17;

  const iconX = -w / 2 + iconOffset;
  const textX = -w / 2 + leftReserved;
  return { w, h, rx, displayLabel, iconX, textX, badgeW };
}

function cleanReceiptRecord(raw: unknown): SourceReceipt | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const src = raw as Record<string, unknown>;
  const out: SourceReceipt = {};
  for (const key of [
    "tool",
    "tool_call_id",
    "observed_at",
    "output_sha256",
    "thread_id",
    "attempt_id",
  ] as const) {
    const val = src[key];
    if (typeof val === "string" && val.trim()) {
      out[key] = val.trim();
    }
  }
  return Object.keys(out).length > 0 ? out : null;
}

export function collectNodeReceipts(
  node: Pick<RawMapNode, "source_receipt" | "source_receipts">,
): SourceReceipt[] {
  const candidates: unknown[] = [];
  if (Array.isArray(node.source_receipts)) {
    candidates.push(...node.source_receipts);
  }
  if (node.source_receipt) {
    candidates.push(node.source_receipt);
  }
  const byKey = new Map<string, SourceReceipt>();
  for (const raw of candidates) {
    const cleaned = cleanReceiptRecord(raw);
    if (!cleaned) continue;
    const key = cleaned.tool_call_id
      ? `${cleaned.tool ?? ""}|${cleaned.tool_call_id}`
      : `${cleaned.tool ?? ""}||${cleaned.observed_at ?? ""}|${cleaned.output_sha256 ?? ""}|${cleaned.thread_id ?? ""}`;
    const prior = byKey.get(key);
    if (!prior) {
      byKey.set(key, cleaned);
      continue;
    }
    if ((cleaned.observed_at ?? "") >= (prior.observed_at ?? "")) {
      byKey.set(key, { ...prior, ...cleaned });
    } else {
      byKey.set(key, { ...cleaned, ...prior });
    }
  }
  return [...byKey.values()].sort((a, b) => {
    const cmpTime = (b.observed_at ?? "").localeCompare(a.observed_at ?? "");
    if (cmpTime !== 0) return cmpTime;
    const cmpCall = (b.tool_call_id ?? "").localeCompare(a.tool_call_id ?? "");
    if (cmpCall !== 0) return cmpCall;
    return (b.tool ?? "").localeCompare(a.tool ?? "");
  });
}

export function buildMindMapIndex(
  graph: RawMapGraph,
  gatewayInfo: GatewayRootInfo = {},
): MindMapIndex {
  const nodes = new Map<string, MindMapNode>();
  const childrenMap = new Map<string, string[]>();
  const parentMap = new Map<string, string>();
  const jumpsMap = new Map<string, Jump[]>();
  const metricGroupToObjectType = new Map<string, string>();
  const objectTypeToObjects = new Map<string, string[]>();
  const nodeSessions = new Map<string, string[]>();
  const allSessionIds = new Set<string>();

  const attachSessionMeta = (n: MindMapNode): MindMapNode => {
    const receipts = collectNodeReceipts(n);
    const sids = [
      ...new Set(
        receipts
          .map((r) => (typeof r.thread_id === "string" ? r.thread_id : ""))
          .filter(Boolean),
      ),
    ];
    for (const sid of sids) allSessionIds.add(sid);
    nodeSessions.set(n.id, sids);
    return {
      ...n,
      ...(sids.length > 0 ? { sessionIds: sids, sessionCount: sids.length, hasSessionSource: true } : {}),
    };
  };

  const add = (n: MindMapNode) => {
    const withSessions = attachSessionMeta(n);
    nodes.set(withSessions.id, withSessions);
    if (!childrenMap.has(withSessions.id)) childrenMap.set(withSessions.id, []);
    if (!jumpsMap.has(withSessions.id)) jumpsMap.set(withSessions.id, []);
  };
  const link = (p: string, c: string) => {
    const list = childrenMap.get(p);
    if (list && !list.includes(c)) list.push(c);
    parentMap.set(c, p);
  };
  const addJump = (
    fromId: string,
    targetId: string,
    relation: string,
    style: "metric" | "schema",
    edge: RawMapEdge,
  ) => {
    if (fromId === targetId) return;
    const list = jumpsMap.get(fromId) ?? [];
    if (!list.some((item) => item.edge.id === edge.id && item.targetId === targetId && item.relation === relation)) {
      list.push({ targetId, relation, style, edge });
      jumpsMap.set(fromId, list);
    }
  };

  add({
    id: "root:gateway",
    kind: "root",
    dimension: "root",
    label: gatewayInfo.instanceName || "数据网关实例",
    badge:
      gatewayInfo.available === undefined
        ? undefined
        : gatewayInfo.available
          ? "在线"
          : "离线",
  });
  add({
    id: "hub:objects",
    kind: "hub",
    dimension: "object",
    label: "业务对象目录",
    description:
      "以业务对象类型为骨架、按上下级关系分层收敛的网关实体目录。高基数设备保持目录定义态，不平铺全量台账。",
  });
  add({
    id: "hub:metrics",
    kind: "hub",
    dimension: "metric",
    label: "量测指标目录",
    description:
      "与业务对象正交的量测定义体系。聚焦具体对象或指标时通过侧向弧线（Jump）按需联动。",
  });
  link("root:gateway", "hub:objects");
  link("root:gateway", "hub:metrics");

  // 1. Register catalog object_type nodes unified by canonical typeCode or source_table across source_instance
  const objectTypeGroupByCode = new Map<string, string>();
  const objectTypeGroupByTable = new Map<string, string>();
  const rawIdToResolvedGroup = new Map<string, string>();
  const rawObjects: RawMapNode[] = [];
  const rawMetrics: RawMapNode[] = [];
  const rawMetricTypes: RawMapNode[] = [];

  for (const raw of graph.nodes) {
    if (raw.kind === "object_type") {
      const typeCode = raw.identity?.[1] || raw.label || raw.id;
      const tableKey = typeof raw.source_table === "string" && raw.source_table
        ? raw.source_table.split(".").pop()!.toUpperCase()
        : undefined;
      const existingId =
        objectTypeGroupByCode.get(typeCode) ??
        (tableKey ? objectTypeGroupByTable.get(tableKey) : undefined);
      if (existingId) {
        rawIdToResolvedGroup.set(raw.id, existingId);
        objectTypeGroupByCode.set(typeCode, existingId);
        if (tableKey) objectTypeGroupByTable.set(tableKey, existingId);
        const existing = nodes.get(existingId)!;
        if (!existing.source_table && raw.source_table) existing.source_table = raw.source_table;
        if (!existing.description && raw.description) existing.description = raw.description;
        if ((existing.label === existing.typeCode || existing.label === existing.source_table) && raw.label && raw.label !== typeCode && raw.label !== raw.source_table) {
          existing.label = raw.label;
        }
        const mergedReceipts = collectNodeReceipts({
          source_receipt: existing.source_receipt ?? raw.source_receipt,
          source_receipts: [
            ...collectNodeReceipts(existing),
            ...collectNodeReceipts(raw),
          ],
        });
        if (mergedReceipts.length > 0) {
          existing.source_receipt = mergedReceipts[0];
          existing.source_receipts = mergedReceipts;
          const refreshed = attachSessionMeta(existing);
          nodes.set(existingId, refreshed);
        }
      } else {
        objectTypeGroupByCode.set(typeCode, raw.id);
        if (tableKey) objectTypeGroupByTable.set(tableKey, raw.id);
        rawIdToResolvedGroup.set(raw.id, raw.id);
        add({
          ...raw,
          dimension: "object",
          typeCode,
          code: typeCode,
          exploredCount: 0,
          confirmedCount: 0,
          candidateCount: 0,
        });
        link("hub:objects", raw.id);
      }
    } else if (raw.kind === "object") {
      rawObjects.push(raw);
    } else if (raw.kind === "metric") {
      rawMetrics.push(raw);
    } else if (raw.kind === "metric_type") {
      rawMetricTypes.push(raw);
    }
  }

  // 2. Register concrete business objects under their unified object_type group
  for (const raw of rawObjects) {
    const typeCode = raw.identity?.[1] || raw.type_label || "unknown";
    let groupId = objectTypeGroupByCode.get(typeCode);
    if (!groupId) {
      groupId = `group:object:${typeCode}`;
      objectTypeGroupByCode.set(typeCode, groupId);
      add({
        id: groupId,
        kind: "object_type",
        dimension: "object",
        label: raw.type_label || typeCode,
        typeCode,
        code: typeCode,
        identity: raw.identity?.slice(0, 2),
        exploredCount: 0,
        confirmedCount: 0,
        candidateCount: 0,
      });
      link("hub:objects", groupId);
    } else {
      const groupNode = nodes.get(groupId)!;
      if (groupNode.label === typeCode && raw.type_label) {
        groupNode.label = raw.type_label;
      }
    }
    const objectCode = raw.identity?.[2];
    const objBadge = raw.candidate ? "候选" : undefined;
    add({
      ...raw,
      dimension: "object",
      typeCode,
      code: objectCode,
      badge: objBadge,
    });
    link(groupId, raw.id);
    const list = objectTypeToObjects.get(groupId) ?? [];
    list.push(raw.id);
    objectTypeToObjects.set(groupId, list);
    const groupNode = nodes.get(groupId)!;
    groupNode.exploredCount = (groupNode.exploredCount ?? 0) + 1;
    if (raw.candidate) {
      groupNode.candidateCount = (groupNode.candidateCount ?? 0) + 1;
    } else {
      groupNode.confirmedCount = (groupNode.confirmedCount ?? 0) + 1;
    }
  }

  const objectTypeByTable = new Map<string, MindMapNode>();
  for (const groupId of new Set(objectTypeGroupByCode.values())) {
    const groupNode = nodes.get(groupId)!;
    const confirmed = groupNode.confirmedCount ?? 0;
    const candidates = groupNode.candidateCount ?? 0;
    if (confirmed > 0) {
      groupNode.badge = String(groupNode.exploredCount ?? confirmed);
      groupNode.candidate = undefined;
    } else if (candidates > 0) {
      groupNode.badge = `${candidates} 候选`;
      groupNode.candidate = true;
    } else {
      groupNode.badge = "目录定义";
      groupNode.candidate = undefined;
    }
    if (typeof groupNode.source_table === "string" && groupNode.source_table) {
      objectTypeByTable.set(groupNode.source_table, groupNode);
      const shortTable = groupNode.source_table.split(".").pop();
      if (shortTable) objectTypeByTable.set(shortTable, groupNode);
    }
  }

  // Pre-scan catalog_metric edges to infer human labels for numeric metric group codes (e.g. '0111' -> '电厂量测')
  const metricLinkedTypeLabels = new Map<string, Set<string>>();
  for (const e of graph.edges) {
    if (e.relation !== "catalog_metric") continue;
    const a = nodes.get(e.source);
    const b = nodes.get(e.target);
    const objNode = a?.kind === "object" ? a : b?.kind === "object" ? b : undefined;
    const metricId = a?.kind === "object" ? e.target : e.source;
    if (objNode?.type_label) {
      const set = metricLinkedTypeLabels.get(metricId) ?? new Set<string>();
      set.add(objNode.type_label);
      metricLinkedTypeLabels.set(metricId, set);
    }
  }

  // 3. Register metric groups & metric definitions (unifying catalog metric_type and observed metrics)
  const metricTypeByCode = new Map<string, RawMapNode>();
  for (const raw of rawMetricTypes) {
    const mCode = raw.identity?.[1] || raw.label || raw.id;
    const prev = metricTypeByCode.get(mCode);
    if (!prev) {
      metricTypeByCode.set(mCode, { ...raw });
    } else {
      if (!prev.source_table && raw.source_table) prev.source_table = raw.source_table;
      if (!prev.description && raw.description) prev.description = raw.description;
      else if (
        prev.description &&
        raw.description &&
        !prev.description.includes(raw.description)
      ) {
        prev.description = `${prev.description}；${raw.description}`;
      }
      if (prev.label === mCode && raw.label && raw.label !== mCode) prev.label = raw.label;
    }
  }

  const metricGroupByCode = new Map<string, string>();
  const metricGroupMembers = new Map<string, RawMapNode[]>();
  for (const raw of rawMetrics) {
    const mCode = raw.identity?.[1] || raw.type_label || "default";
    const list = metricGroupMembers.get(mCode) ?? [];
    list.push(raw);
    metricGroupMembers.set(mCode, list);
  }

  const allMetricCodes = new Set<string>([
    ...metricTypeByCode.keys(),
    ...metricGroupMembers.keys(),
  ]);

  const lookupObjectTypeByTable = (table?: string): MindMapNode | undefined => {
    if (!table) return undefined;
    return objectTypeByTable.get(table) ?? objectTypeByTable.get(table.split(".").pop() ?? "");
  };

  for (const mCode of allMetricCodes) {
    const members = metricGroupMembers.get(mCode) ?? [];
    const mTypeMeta = metricTypeByCode.get(mCode);
    const groupId = `group:metric:${mCode}`;
    metricGroupByCode.set(mCode, groupId);

    const matchedByTable =
      lookupObjectTypeByTable(mTypeMeta?.source_table) ??
      lookupObjectTypeByTable(members.find((m) => typeof m.source_table === "string")?.source_table);
    const explicitTypeLabel = members.find((m) => m.type_label)?.type_label;
    const matchedObjectTypeId = objectTypeGroupByCode.get(mCode);
    const matchedObjectTypeLabel = matchedObjectTypeId ? nodes.get(matchedObjectTypeId)?.label : undefined;

    let groupLabel = mCode;
    if (matchedByTable) {
      groupLabel = `${matchedByTable.label}量测`;
    } else if (explicitTypeLabel) {
      const cleaned = cleanMetricTypeLabel(explicitTypeLabel);
      groupLabel =
        NUMERIC_CODE_RE.test(mCode) && !cleaned.endsWith("量测")
          ? `${cleaned}量测`
          : cleaned;
    } else if (matchedObjectTypeLabel && matchedObjectTypeLabel !== mCode) {
      groupLabel = `${matchedObjectTypeLabel}量测`;
    } else if (NUMERIC_CODE_RE.test(mCode)) {
      const linkedLabels = new Set<string>();
      for (const m of members) {
        for (const lbl of metricLinkedTypeLabels.get(m.id) ?? []) {
          linkedLabels.add(lbl);
        }
      }
      if (linkedLabels.size === 1) {
        groupLabel = `${[...linkedLabels][0]}量测`;
      } else if (mTypeMeta?.label && mTypeMeta.label !== mCode) {
        groupLabel = mTypeMeta.label;
      }
    } else if (mTypeMeta?.label && mTypeMeta.label !== mCode) {
      groupLabel = mTypeMeta.label;
    }

    add({
      id: groupId,
      kind: "metric_group",
      dimension: "metric",
      label: groupLabel,
      typeCode: mCode,
      code: mCode,
      badge: members.length > 0 ? String(members.length) : "量测映射",
      source_table: mTypeMeta?.source_table,
      source_receipt: mTypeMeta?.source_receipt ?? members[0]?.source_receipt,
      identity: (mTypeMeta?.identity ?? members[0]?.identity)?.slice(0, 2),
      description: mTypeMeta?.description
        ? `量测序列映射：${mTypeMeta.description}`
        : `归属于 ${groupLabel}（编码 ${mCode}）的目录量测指标定义。`,
    });
    link("hub:metrics", groupId);

    const applicableObjectTypeId =
      matchedByTable?.id ??
      (matchedObjectTypeId && nodes.has(matchedObjectTypeId) ? matchedObjectTypeId : undefined);
    if (applicableObjectTypeId) {
      metricGroupToObjectType.set(groupId, applicableObjectTypeId);
    }

    if (matchedByTable) {
      const mapEdge: RawMapEdge = {
        id: `metric-map:${matchedByTable.id}:${groupId}`,
        source: matchedByTable.id,
        target: groupId,
        relation: "量测映射",
        table: mTypeMeta?.source_table ?? matchedByTable.source_table,
      };
      addJump(matchedByTable.id, groupId, "量测映射", "metric", mapEdge);
      addJump(groupId, matchedByTable.id, "适用对象类型", "metric", mapEdge);
    }

    const resolveUnitBucket = (rawUnit?: string): { bucket: string; badge?: string } => {
      const cleaned = String(rawUnit ?? "").trim();
      const short = cleaned && measureLabelUnits(cleaned) <= 84 ? cleaned : undefined;
      return { bucket: short || "其他/无单位", badge: short };
    };

    const buckets = new Map<string, RawMapNode[]>();
    for (const raw of members) {
      const { bucket } = resolveUnitBucket(raw.unit);
      const list = buckets.get(bucket) ?? [];
      list.push(raw);
      buckets.set(bucket, list);
    }

    const useUnitSubgroups = members.length > METRIC_UNIT_GROUP_THRESHOLD && buckets.size >= 2;
    if (useUnitSubgroups) {
      const orderedBuckets = [...buckets.entries()].sort((a, b) => {
        if (a[0] === "其他/无单位") return 1;
        if (b[0] === "其他/无单位") return -1;
        if (a[1].length !== b[1].length) return b[1].length - a[1].length;
        return a[0].localeCompare(b[0], "zh-CN");
      });
      for (const [bucket, bucketMembers] of orderedBuckets) {
        const unitNodeId = `unit:${mCode}:${bucket}`;
        add({
          id: unitNodeId,
          kind: "metric_unit_group",
          dimension: "metric",
          label: bucket,
          unitKey: bucket,
          typeCode: mCode,
          code: bucket,
          badge: String(bucketMembers.length),
          applicableObjectTypeId,
          description: `${groupLabel} 下单位为「${bucket}」的指标分组（共 ${bucketMembers.length} 项）。`,
        });
        link(groupId, unitNodeId);
        for (const raw of bucketMembers) {
          const { badge } = resolveUnitBucket(raw.unit);
          add({
            ...raw,
            dimension: "metric",
            typeCode: mCode,
            code: raw.identity?.[2],
            badge,
            applicableObjectTypeId,
          });
          link(unitNodeId, raw.id);
        }
      }
    } else {
      for (const raw of members) {
        const { badge } = resolveUnitBucket(raw.unit);
        add({
          ...raw,
          dimension: "metric",
          typeCode: mCode,
          code: raw.identity?.[2],
          badge,
          applicableObjectTypeId,
        });
        link(groupId, raw.id);
      }
    }
  }

  // Update hub badges with counts
  const objectTypeCount = objectTypeGroupByCode.size;
  const metricGroupCount = metricGroupByCode.size;
  if (objectTypeCount > 0) {
    nodes.get("hub:objects")!.badge = `${objectTypeCount} 类`;
  }
  if (rawMetrics.length > 0) {
    nodes.get("hub:metrics")!.badge = `已探 ${rawMetrics.length} 项`;
  } else if (metricGroupCount > 0) {
    nodes.get("hub:metrics")!.badge = `${metricGroupCount} 类映射`;
  }

  // 4. Process edges deterministically: self-type declared hierarchy + Jump links
  const sortedEdges = [...graph.edges].sort((a, b) => a.id.localeCompare(b.id));
  const rawEdges: RawMapEdge[] = [];
  const selfTypeHierarchyRelations = new Set<string>();
  for (const e of sortedEdges) {
    if (e.kind === "type_relation") {
      const src = rawIdToResolvedGroup.get(e.source) ?? e.source;
      const tgt = rawIdToResolvedGroup.get(e.target) ?? e.target;
      const srcNode = nodes.get(src);
      const tgtNode = nodes.get(tgt);
      if (srcNode?.kind === "object_type" && tgtNode?.kind === "object_type") {
        rawEdges.push({ ...e, source: src, target: tgt });
        if (src === tgt && srcNode.typeCode) {
          selfTypeHierarchyRelations.add(`${srcNode.typeCode}::${e.relation}`);
        } else {
          addJump(src, tgt, e.relation, "schema", e);
          addJump(tgt, src, e.relation, "schema", e);
        }
      }
    }
  }

  for (const e of sortedEdges) {
    if (e.kind === "type_relation") continue;
    const a = nodes.get(e.source);
    const b = nodes.get(e.target);
    if (!a || !b) continue;
    rawEdges.push(e);

    let hierarchical = false;
    if (
      a.kind === "object" &&
      b.kind === "object" &&
      a.id !== b.id &&
      a.typeCode &&
      a.typeCode === b.typeCode &&
      (selfTypeHierarchyRelations.has(`${a.typeCode}::${e.relation}`) ||
        HIERARCHY_RELATION_RE.test(e.relation))
    ) {
      const groupId = objectTypeGroupByCode.get(a.typeCode);
      // Only re-parent if a is still directly attached to its type group and b is not a descendant of a
      if (parentMap.get(a.id) === groupId) {
        let cursor: string | undefined = b.id;
        let createsCycle = false;
        while (cursor) {
          if (cursor === a.id) {
            createsCycle = true;
            break;
          }
          cursor = parentMap.get(cursor);
        }
        if (!createsCycle) {
          const oldParent = parentMap.get(a.id);
          if (oldParent) {
            childrenMap.set(
              oldParent,
              (childrenMap.get(oldParent) ?? []).filter((id) => id !== a.id),
            );
          }
          link(b.id, a.id);
          hierarchical = true;
        }
      }
    }

    if (!hierarchical) {
      const isMetricEdge =
        a.kind === "metric" || b.kind === "metric" || e.relation === "catalog_metric";
      if (isMetricEdge) {
        addJump(a.id, b.id, a.kind === "metric" ? "适用对象" : "目录指标", "metric", e);
        addJump(b.id, a.id, b.kind === "metric" ? "适用对象" : "目录指标", "metric", e);
      } else {
        addJump(a.id, b.id, e.relation, "schema", e);
        addJump(b.id, a.id, e.relation, "schema", e);
      }
    }
  }

  let hotspotCount = 0;
  let exploredTypeCount = 0;
  for (const n of nodes.values()) {
    if (n.kind === "object" && (n.sessionCount ?? 0) >= 2) hotspotCount++;
    if (n.kind === "object_type" && (n.exploredCount ?? 0) > 0) exploredTypeCount++;
  }

  return {
    nodes,
    childrenMap,
    parentMap,
    jumpsMap,
    rawEdges,
    metricGroupToObjectType,
    objectTypeToObjects,
    nodeSessions,
    gatewayInfo,
    stats: {
      objectTypeCount,
      objectCount: rawObjects.length,
      metricGroupCount,
      metricCount: rawMetrics.length,
      sessionCount: allSessionIds.size,
      hotspotCount,
      exploredTypeCount,
    },
  };
}

export function searchMindMapNodes(
  index: MindMapIndex,
  query: string,
): MindMapNode[] {
  const q = query.trim().toLocaleLowerCase();
  if (!q) return [];
  const matches: MindMapNode[] = [];
  for (const n of index.nodes.values()) {
    if (n.kind === "overflow") continue;
    const hay = [
      n.label,
      n.code ?? "",
      n.typeCode ?? "",
      n.badge ?? "",
      typeof n.source_table === "string" ? n.source_table : "",
    ]
      .join(" ")
      .toLocaleLowerCase();
    if (hay.includes(q)) matches.push(n);
  }
  matches.sort((a, b) => {
    const aExact = a.label.toLocaleLowerCase() === q ? 0 : 1;
    const bExact = b.label.toLocaleLowerCase() === q ? 0 : 1;
    if (aExact !== bExact) return aExact - bExact;
    const aStructural = a.kind === "root" || a.kind === "hub" ? 1 : 0;
    const bStructural = b.kind === "root" || b.kind === "hub" ? 1 : 0;
    if (aStructural !== bStructural) return aStructural - bStructural;
    const aCand = a.candidate ? 1 : 0;
    const bCand = b.candidate ? 1 : 0;
    if (aCand !== bCand) return aCand - bCand;
    return a.label.localeCompare(b.label, "zh-CN");
  });
  return matches;
}

interface InternalTreeNode {
  id: string;
  node: MindMapNode;
  depth: number;
  w: number;
  h: number;
  rx: number;
  displayLabel: string;
  iconX: number;
  textX: number;
  badgeW: number;
  children: InternalTreeNode[];
  totalChildren: number;
  expanded: boolean;
  jumpCount: number;
  treeH: number;
  extraJumpH: number;
  subH: number;
  x: number;
  y: number;
  subtreeBottom: number;
}

function buildHorizontalBezierPath(
  x1: number,
  y1: number,
  x2: number,
  y2: number,
  direction: 1 | -1 = 1,
): string {
  const dx = Math.max(44, Math.abs(x2 - x1) * 0.52) * direction;
  return `M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${(x1 + dx).toFixed(1)} ${y1.toFixed(1)}, ${(x2 - dx).toFixed(1)} ${y2.toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`;
}

function measureFocusedJumpWing(
  index: MindMapIndex,
  effectiveFocusId: string,
): {
  rawCount: number;
  visibleJumps: { jump: Jump; target: MindMapNode; geom: ReturnType<typeof nodeGeometry> }[];
  jumpOverflowNode?: MindMapNode;
  jumpOverflowGeom?: ReturnType<typeof nodeGeometry>;
  totalHeight: number;
} {
  const rawJumps = index.jumpsMap.get(effectiveFocusId) ?? [];
  const visibleJumps = rawJumps
    .slice(0, MAX_VISIBLE_JUMPS)
    .map((j) => {
      const target = index.nodes.get(j.targetId);
      if (!target) return undefined;
      return { jump: j, target, geom: nodeGeometry(target) };
    })
    .filter((item): item is NonNullable<typeof item> => item !== undefined);

  const jumpOverflowCount = Math.max(0, rawJumps.length - visibleJumps.length);
  const jumpOverflowNode: MindMapNode | undefined =
    jumpOverflowCount > 0
      ? {
          id: `overflow:jumps:${effectiveFocusId}`,
          kind: "overflow",
          dimension: index.nodes.get(effectiveFocusId)?.dimension ?? "object",
          parentId: effectiveFocusId,
          label: `+${jumpOverflowCount} 更多…`,
          overflowCount: jumpOverflowCount,
        }
      : undefined;
  const jumpOverflowGeom = jumpOverflowNode ? nodeGeometry(jumpOverflowNode) : undefined;
  const totalHeight =
    visibleJumps.length > 0
      ? 36 +
        visibleJumps.reduce((sum, item, idx) => sum + item.geom.h + (idx > 0 ? 12 : 0), 0) +
        (jumpOverflowGeom ? 12 + jumpOverflowGeom.h : 0) +
        14
      : 0;

  return {
    rawCount: rawJumps.length,
    visibleJumps,
    jumpOverflowNode,
    jumpOverflowGeom,
    totalHeight,
  };
}

function appendFocusedJumpShelf(
  wing: ReturnType<typeof measureFocusedJumpWing>,
  focusedPlaced: PlacedNode,
  shelfTopY: number,
  placedNodes: PlacedNode[],
  placedMap: Map<string, PlacedNode>,
  jumpEdges: LayoutEdge[],
  jumpGroupLabels: { x: number; y: number; label: string }[],
): void {
  if (wing.visibleJumps.length === 0) return;
  const anchorX = focusedPlaced.x - Math.min(28, focusedPlaced.w * 0.16);
  const anchorY = focusedPlaced.y + focusedPlaced.h / 2;
  let cursorY = shelfTopY;
  const shelfLeft = anchorX + 46;

  jumpGroupLabels.push({
    x: shelfLeft,
    y: cursorY - 10,
    label: `跨维关联（${wing.rawCount}）`,
  });

  for (const item of wing.visibleJumps) {
    const jx = shelfLeft + item.geom.w / 2;
    const jy = cursorY + item.geom.h / 2;
    const jumpPlacedId = `jump:${item.jump.edge.id}:${item.target.id}`;
    const jumpPlaced: PlacedNode = {
      id: jumpPlacedId,
      targetId: item.target.id,
      node: item.target,
      x: jx,
      y: jy,
      w: item.geom.w,
      h: item.geom.h,
      rx: item.geom.rx,
      depth: focusedPlaced.depth + 1,
      children: [],
      expanded: false,
      totalChildren: 0,
      jumpCount: 0,
      onLineage: false,
      isFocused: false,
      isDirectChild: false,
      isJump: true,
      jumpStyle: item.jump.style,
      jumpRelation: item.jump.relation,
      displayLabel: item.geom.displayLabel,
      iconX: item.geom.iconX,
      textX: item.geom.textX,
      badgeW: item.geom.badgeW,
    };
    placedNodes.push(jumpPlaced);
    placedMap.set(jumpPlacedId, jumpPlaced);

    const spanY = Math.max(24, jy - anchorY);
    const c1y = anchorY + Math.min(spanY * 0.78, spanY - 8);
    const c2x = anchorX + (shelfLeft - anchorX) * 0.34;
    jumpEdges.push({
      source: focusedPlaced.id,
      target: jumpPlacedId,
      style: item.jump.style,
      relation: item.jump.relation,
      toX: shelfLeft,
      toY: jy,
      path: `M ${anchorX.toFixed(1)} ${anchorY.toFixed(1)} C ${anchorX.toFixed(1)} ${c1y.toFixed(1)}, ${c2x.toFixed(1)} ${jy.toFixed(1)}, ${shelfLeft.toFixed(1)} ${jy.toFixed(1)}`,
    });
    cursorY += item.geom.h + 12;
  }

  if (wing.jumpOverflowNode && wing.jumpOverflowGeom) {
    const ox = shelfLeft + wing.jumpOverflowGeom.w / 2;
    const oy = cursorY + wing.jumpOverflowGeom.h / 2;
    const ovPlaced: PlacedNode = {
      id: wing.jumpOverflowNode.id,
      node: wing.jumpOverflowNode,
      x: ox,
      y: oy,
      w: wing.jumpOverflowGeom.w,
      h: wing.jumpOverflowGeom.h,
      rx: wing.jumpOverflowGeom.rx,
      depth: focusedPlaced.depth + 1,
      children: [],
      expanded: false,
      totalChildren: 0,
      jumpCount: 0,
      onLineage: false,
      isFocused: false,
      isDirectChild: false,
      isJump: true,
      displayLabel: wing.jumpOverflowGeom.displayLabel,
      iconX: wing.jumpOverflowGeom.iconX,
      textX: wing.jumpOverflowGeom.textX,
      badgeW: wing.jumpOverflowGeom.badgeW,
    };
    placedNodes.push(ovPlaced);
    placedMap.set(ovPlaced.id, ovPlaced);
  }
}

export function computeMindMapLayout(
  index: MindMapIndex,
  state: {
    focusedId: string;
    manualCollapsed: ReadonlySet<string>;
    manualExpanded: ReadonlySet<string>;
  },
): MindMapLayout {
  const effectiveFocusId = index.nodes.has(state.focusedId)
    ? state.focusedId
    : "root:gateway";

  const focusChain: string[] = [];
  let cursor: string | undefined = effectiveFocusId;
  while (cursor && !focusChain.includes(cursor)) {
    focusChain.unshift(cursor);
    cursor = index.parentMap.get(cursor);
  }
  const focusSet = new Set(focusChain);

  const rankChildren = (parentId: string): string[] => {
    const kids = [...(index.childrenMap.get(parentId) ?? [])];
    kids.sort((aId, bId) => {
      const aFocus = focusSet.has(aId) ? 0 : 1;
      const bFocus = focusSet.has(bId) ? 0 : 1;
      if (aFocus !== bFocus) return aFocus - bFocus;

      const aNode = index.nodes.get(aId);
      const bNode = index.nodes.get(bId);

      if (parentId === "hub:objects") {
        const aHasConfirmed = (aNode?.confirmedCount ?? 0) > 0 ? 0 : 1;
        const bHasConfirmed = (bNode?.confirmedCount ?? 0) > 0 ? 0 : 1;
        if (aHasConfirmed !== bHasConfirmed) return aHasConfirmed - bHasConfirmed;

        const aDegree = index.jumpsMap.get(aId)?.length ?? 0;
        const bDegree = index.jumpsMap.get(bId)?.length ?? 0;
        if (aDegree !== bDegree) return bDegree - aDegree;

        const aConfCount = aNode?.confirmedCount ?? 0;
        const bConfCount = bNode?.confirmedCount ?? 0;
        if (aConfCount !== bConfCount) return bConfCount - aConfCount;

        const aCandCount = aNode?.candidateCount ?? 0;
        const bCandCount = bNode?.candidateCount ?? 0;
        if (aCandCount !== bCandCount) return bCandCount - aCandCount;

        const cmp = (aNode?.label ?? "").localeCompare(bNode?.label ?? "", "zh-CN");
        return cmp || aId.localeCompare(bId);
      }

      const aCand = aNode?.candidate ? 1 : 0;
      const bCand = bNode?.candidate ? 1 : 0;
      if (aCand !== bCand) return aCand - bCand;

      const aRich =
        (index.childrenMap.get(aId)?.length ?? 0) +
          (index.jumpsMap.get(aId)?.length ?? 0) >
        0
          ? 0
          : 1;
      const bRich =
        (index.childrenMap.get(bId)?.length ?? 0) +
          (index.jumpsMap.get(bId)?.length ?? 0) >
        0
          ? 0
          : 1;
      if (aRich !== bRich) return aRich - bRich;

      const aObs = String(aNode?.source_receipt?.observed_at ?? "");
      const bObs = String(bNode?.source_receipt?.observed_at ?? "");
      if (aObs !== bObs) return bObs.localeCompare(aObs);

      const cmp = (aNode?.label ?? "").localeCompare(bNode?.label ?? "", "zh-CN");
      return cmp || aId.localeCompare(bId);
    });
    return kids;
  };

  const isExpanded = (id: string, totalKids: number): boolean => {
    if (totalKids === 0) return false;
    // Strict ancestors of focusedId must remain expanded so focusedId is reachable
    if (focusSet.has(id) && id !== effectiveFocusId) return true;
    if (state.manualCollapsed.has(id)) return false;
    return (
      id === "root:gateway" ||
      id === effectiveFocusId ||
      state.manualExpanded.has(id)
    );
  };

  const buildTree = (id: string, depth: number): InternalTreeNode => {
    const base = index.nodes.get(id)!;
    const geom = nodeGeometry(base);
    const allKids = rankChildren(id);
    const expanded = isExpanded(id, allKids.length);
    const visibleChildren: InternalTreeNode[] = [];

    if (expanded && allKids.length > 0) {
      const shown = allKids.slice(0, MAX_VISIBLE_CHILDREN);
      for (const cid of shown) {
        visibleChildren.push(buildTree(cid, depth + 1));
      }
      const hiddenCount = allKids.length - shown.length;
      if (hiddenCount > 0) {
        const ovNode: MindMapNode = {
          id: `overflow:${id}`,
          kind: "overflow",
          dimension: base.dimension,
          parentId: id,
          label: `+${hiddenCount} 更多…`,
          overflowCount: hiddenCount,
        };
        const ovGeom = nodeGeometry(ovNode);
        visibleChildren.push({
          id: ovNode.id,
          node: ovNode,
          depth: depth + 1,
          ...ovGeom,
          children: [],
          totalChildren: 0,
          expanded: false,
          jumpCount: 0,
          treeH: ovGeom.h,
          extraJumpH: 0,
          subH: ovGeom.h,
          x: 0,
          y: 0,
          subtreeBottom: 0,
        });
      }
    }

    return {
      id,
      node: base,
      depth,
      ...geom,
      children: visibleChildren,
      totalChildren: allKids.length,
      expanded,
      jumpCount: (index.jumpsMap.get(id) ?? []).length,
      treeH: geom.h,
      extraJumpH: 0,
      subH: geom.h,
      x: 0,
      y: 0,
      subtreeBottom: 0,
    };
  };

  const rootTree = buildTree("root:gateway", 0);

  const jumpWing = measureFocusedJumpWing(index, effectiveFocusId);
  const jumpWingTotalH = jumpWing.totalHeight;

  // Measure column max widths
  const colMaxW = new Map<number, number>();
  const measureCols = (t: InternalTreeNode) => {
    colMaxW.set(t.depth, Math.max(colMaxW.get(t.depth) ?? 0, t.w));
    for (const c of t.children) measureCols(c);
  };
  measureCols(rootTree);

  const colX = new Map<number, number>();
  const depths = [...colMaxW.keys()].sort((a, b) => a - b);
  for (const d of depths) {
    if (d === 0) {
      colX.set(0, 0);
    } else {
      colX.set(
        d,
        (colX.get(d - 1) ?? 0) +
          (colMaxW.get(d - 1) ?? 0) / 2 +
          76 +
          (colMaxW.get(d) ?? 0) / 2,
      );
    }
  }

  // Bottom-up subtree height reserving vertical space for focused node's Jump Wing
  const ROW_GAP = 22;
  const GROUP_GAP = 30;
  const measureSubtree = (t: InternalTreeNode) => {
    if (t.children.length === 0) {
      t.treeH = t.h;
    } else {
      let sum = 0;
      t.children.forEach((c, idx) => {
        measureSubtree(c);
        sum += c.subH;
        if (idx > 0) sum += t.depth === 0 ? GROUP_GAP : ROW_GAP;
      });
      t.treeH = Math.max(t.h, sum);
    }
    t.extraJumpH = t.id === effectiveFocusId && jumpWingTotalH > 0 ? jumpWingTotalH : 0;
    t.subH = t.treeH + t.extraJumpH;
  };
  measureSubtree(rootTree);

  const placedNodes: PlacedNode[] = [];
  const placedMap = new Map<string, PlacedNode>();
  const hierarchyEdges: LayoutEdge[] = [];

  const placeTree = (t: InternalTreeNode, topY: number): PlacedNode => {
    const x = colX.get(t.depth) ?? 0;
    let y: number;
    let childrenBottom = topY;
    const placedChildren: PlacedNode[] = [];

    if (t.children.length === 0) {
      y = topY + t.h / 2;
      childrenBottom = topY + t.h;
    } else {
      let cursorY = topY;
      const childCenters: number[] = [];
      t.children.forEach((c, idx) => {
        if (idx > 0) cursorY += t.depth === 0 ? GROUP_GAP : ROW_GAP;
        const placedChild = placeTree(c, cursorY);
        placedChildren.push(placedChild);
        childCenters.push(placedChild.y);
        cursorY += c.subH;
      });
      y = (childCenters[0] + childCenters[childCenters.length - 1]) / 2;
      childrenBottom = cursorY;
    }

    t.x = x;
    t.y = y;
    t.subtreeBottom = Math.max(y + t.h / 2, childrenBottom);

    const onLineage = focusSet.has(t.id);
    const isFocused = t.id === effectiveFocusId;
    const isDirectChild =
      t.node.kind === "overflow"
        ? t.node.parentId === effectiveFocusId
        : index.parentMap.get(t.id) === effectiveFocusId;

    const placed: PlacedNode = {
      id: t.id,
      node: t.node,
      x,
      y,
      w: t.w,
      h: t.h,
      rx: t.rx,
      depth: t.depth,
      children: placedChildren,
      expanded: t.expanded,
      totalChildren: t.totalChildren,
      jumpCount: t.jumpCount,
      onLineage,
      isFocused,
      isDirectChild,
      isJump: false,
      displayLabel: t.displayLabel,
      iconX: t.iconX,
      textX: t.textX,
      badgeW: t.badgeW,
    };
    placedNodes.push(placed);
    placedMap.set(t.id, placed);

    for (const c of placedChildren) {
      const x1 = placed.x + placed.w / 2;
      const y1 = placed.y;
      const x2 = c.x - c.w / 2;
      const y2 = c.y;
      hierarchyEdges.push({
        source: placed.id,
        target: c.id,
        dimension: c.node.dimension,
        onLineage: onLineage && focusSet.has(c.id),
        fromFocus: isFocused,
        path: buildHorizontalBezierPath(x1, y1, x2, y2, 1),
      });
    }
    return placed;
  };

  placeTree(rootTree, -rootTree.subH / 2);

  // Locate internal subtreeBottom for the focused node
  let focusedInternal: InternalTreeNode | undefined;
  const findInternal = (t: InternalTreeNode) => {
    if (t.id === effectiveFocusId) {
      focusedInternal = t;
      return;
    }
    for (const c of t.children) findInternal(c);
  };
  findInternal(rootTree);

  const jumpEdges: LayoutEdge[] = [];
  const jumpGroupLabels: { x: number; y: number; label: string }[] = [];
  const focusedPlaced = placedMap.get(effectiveFocusId);

  if (focusedPlaced && focusedInternal && jumpWing.visibleJumps.length > 0) {
    appendFocusedJumpShelf(
      jumpWing,
      focusedPlaced,
      focusedInternal.subtreeBottom + 28,
      placedNodes,
      placedMap,
      jumpEdges,
      jumpGroupLabels,
    );
  }

  return {
    placedNodes,
    placedMap,
    hierarchyEdges,
    jumpEdges,
    jumpGroupLabels,
    focusChain,
  };
}

function resolveFloatingInspectorHeight(viewport: FocusCameraViewport): number {
  const isNarrowFloating =
    viewport.floatingInspector ?? (viewport.inspectorOpen && viewport.width < 880);
  return isNarrowFloating
    ? Math.min(viewport.inspectorHeight || 228, viewport.height * 0.46)
    : 0;
}

function focusClusterBounds(
  layout: MindMapLayout,
  index: MindMapIndex,
): {
  focused: PlacedNode;
  minX: number;
  maxX: number;
  minY: number;
  maxY: number;
} | null {
  const focusId = layout.focusChain.at(-1) ?? "root:gateway";
  const focused = layout.placedMap.get(focusId);
  if (!focused) return null;

  const cluster: PlacedNode[] = [focused];
  const parentId = index.parentMap.get(focusId);
  if (parentId) {
    const parentPlaced = layout.placedMap.get(parentId);
    if (parentPlaced) cluster.push(parentPlaced);
  }
  for (const child of focused.children) {
    cluster.push(child);
  }
  for (const node of layout.placedNodes) {
    if (node.isJump) cluster.push(node);
  }

  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const item of cluster) {
    minX = Math.min(minX, item.x - item.w / 2 - 14);
    maxX = Math.max(maxX, item.x + item.w / 2 + 20);
    minY = Math.min(minY, item.y - item.h / 2 - 14);
    maxY = Math.max(maxY, item.y + item.h / 2 + 18);
  }
  return { focused, minX, maxX, minY, maxY };
}

export function computeFocusCamera(
  layout: MindMapLayout,
  index: MindMapIndex,
  viewport: FocusCameraViewport,
): FocusCamera {
  const bounds = focusClusterBounds(layout, index);
  if (!bounds) return { zoom: 1, pan: { x: 0, y: 0 } };
  const { focused, minX, maxX, minY, maxY } = bounds;

  const inspH = resolveFloatingInspectorHeight(viewport);
  const topSafe = 44;
  const usableW = Math.max(220, viewport.width - 36);
  const usableH = Math.max(160, viewport.height - inspH - topSafe - 24);

  const clusterW = Math.max(120, maxX - minX);
  const clusterH = Math.max(80, maxY - minY);
  const fitZoom = Math.min(
    1.0,
    usableW / (clusterW + 24),
    usableH / (clusterH + 24),
  );
  const zoom = Math.max(0.62, Math.min(1.0, fitZoom));

  const targetCenterX = (minX + maxX) / 2;
  const targetCenterY = (minY + maxY) / 2;
  const desiredScreenYOffset = inspH > 0 ? -(inspH / 2) + 8 : 8;

  let panY = -targetCenterY * zoom + desiredScreenYOffset;

  // Enforce WCAG focus-not-obscured: keep focused node strictly above narrow floating inspector
  if (inspH > 0) {
    const maxAllowedBottom = viewport.height - inspH - 18;
    const focusedBottom = viewport.height / 2 + panY + (focused.y + focused.h / 2) * zoom;
    if (focusedBottom > maxAllowedBottom) {
      panY -= focusedBottom - maxAllowedBottom;
    }
    const minAllowedTop = topSafe + 8;
    const focusedTop = viewport.height / 2 + panY + (focused.y - focused.h / 2) * zoom;
    if (focusedTop < minAllowedTop) {
      panY += minAllowedTop - focusedTop;
    }
  }

  return {
    zoom,
    pan: {
      x: -targetCenterX * zoom,
      y: panY,
    },
  };
}

function clampPanVertically(
  node: Pick<PlacedNode, "y" | "h">,
  panY: number,
  zoom: number,
  viewport: FocusCameraViewport,
  bottomMargin = 16,
): number {
  const inspH = resolveFloatingInspectorHeight(viewport);
  const minY = 44;
  const maxY = Math.max(minY + 44, viewport.height - inspH - bottomMargin);
  const top = viewport.height / 2 + panY + (node.y - node.h / 2) * zoom;
  const bottom = viewport.height / 2 + panY + (node.y + node.h / 2) * zoom;
  if (top < minY) {
    return panY + (minY - top);
  }
  if (bottom > maxY) {
    const shifted = panY - (bottom - maxY);
    const adjustedTop = viewport.height / 2 + shifted + (node.y - node.h / 2) * zoom;
    return adjustedTop < minY ? shifted + (minY - adjustedTop) : shifted;
  }
  return panY;
}

function clampPanToKeepNodeVisible(
  node: Pick<PlacedNode, "x" | "y" | "w" | "h">,
  pan: { x: number; y: number },
  zoom: number,
  viewport: FocusCameraViewport,
): { x: number; y: number } {
  const minX = 16;
  const maxX = Math.max(minX + 40, viewport.width - 16);

  let panX = pan.x;
  const left = viewport.width / 2 + panX + (node.x - node.w / 2) * zoom;
  const right = viewport.width / 2 + panX + (node.x + node.w / 2) * zoom;
  if (node.w * zoom <= maxX - minX) {
    if (left < minX) panX += minX - left;
    else if (right > maxX) panX -= right - maxX;
  } else {
    panX = -node.x * zoom;
  }

  return {
    x: panX,
    y: clampPanVertically(node, pan.y, zoom, viewport, 16),
  };
}

export function computeAnchoredPan(
  oldPlaced: Pick<PlacedNode, "x" | "y">,
  newPlaced: Pick<PlacedNode, "x" | "y" | "w" | "h">,
  currentPan: { x: number; y: number },
  currentZoom: number,
  viewport: FocusCameraViewport,
): { x: number; y: number } {
  let panX = currentPan.x - (newPlaced.x - oldPlaced.x) * currentZoom;
  const centerX = viewport.width / 2 + panX + newPlaced.x * currentZoom;
  const minCenter = 24;
  const maxCenter = Math.max(64, viewport.width - 24);
  if (centerX < minCenter) {
    panX += minCenter - centerX;
  } else if (centerX > maxCenter) {
    panX -= centerX - maxCenter;
  }

  const panY = clampPanVertically(
    newPlaced,
    currentPan.y - (newPlaced.y - oldPlaced.y) * currentZoom,
    currentZoom,
    viewport,
    12,
  );
  return { x: panX, y: panY };
}

export function computePreservedZoomPan(
  layout: MindMapLayout,
  index: MindMapIndex,
  viewport: FocusCameraViewport,
  currentZoom: number,
): { x: number; y: number } {
  const bounds = focusClusterBounds(layout, index);
  if (!bounds) return { x: 0, y: 0 };
  const { focused, minX, maxX, minY, maxY } = bounds;

  const inspH = resolveFloatingInspectorHeight(viewport);
  const targetCenterX = (minX + maxX) / 2;
  const targetCenterY = (minY + maxY) / 2;
  const desiredScreenYOffset = inspH > 0 ? -(inspH / 2) + 8 : 8;

  return clampPanToKeepNodeVisible(
    focused,
    {
      x: -targetCenterX * currentZoom,
      y: -targetCenterY * currentZoom + desiredScreenYOffset,
    },
    currentZoom,
    viewport,
  );
}

export function projectMindMapLens(
  base: MindMapIndex,
  options: {
    lens: ViewLens;
    filterMode?: MapFilterMode;
    sessionTitles?: ReadonlyMap<string, string>;
  },
): MindMapIndex {
  const filterMode = options.filterMode ?? "all";
  if (options.lens === "ego") return base;
  if (options.lens === "catalog" && filterMode === "all") return base;

  const objectPasses = (n: MindMapNode): boolean => {
    if (n.kind !== "object") return true;
    if (filterMode === "confirmed") return !n.candidate;
    if (filterMode === "hotspot") return (n.sessionCount ?? 0) >= 2;
    return true;
  };

  if (options.lens === "catalog") {
    const nodes = new Map<string, MindMapNode>();
    const childrenMap = new Map<string, string[]>();
    const parentMap = new Map<string, string>();
    const jumpsMap = new Map<string, Jump[]>();

    for (const [id, node] of base.nodes) {
      if (node.kind === "object" && !objectPasses(node)) continue;
      nodes.set(id, { ...node });
      childrenMap.set(id, []);
      jumpsMap.set(id, []);
    }
    for (const [parentId, kids] of base.childrenMap) {
      if (!nodes.has(parentId)) continue;
      const kept: string[] = [];
      for (const cid of kids) {
        if (nodes.has(cid)) {
          kept.push(cid);
          parentMap.set(cid, parentId);
        }
      }
      childrenMap.set(parentId, kept);
    }
    // Re-attach filtered objects whose parent object was filtered out directly to their object_type group
    for (const [id, node] of nodes) {
      if (node.kind === "object" && !parentMap.has(id) && node.typeCode) {
        const typeGroup = [...nodes.values()].find(
          (g) => g.kind === "object_type" && g.typeCode === node.typeCode,
        );
        if (typeGroup) {
          childrenMap.get(typeGroup.id)?.push(id);
          parentMap.set(id, typeGroup.id);
        }
      }
    }
    for (const [id, jumps] of base.jumpsMap) {
      if (!nodes.has(id)) continue;
      jumpsMap.set(
        id,
        jumps.filter((j) => nodes.has(j.targetId)),
      );
    }
    return { ...base, nodes, childrenMap, parentMap, jumpsMap };
  }

  const nodes = new Map<string, MindMapNode>();
  const childrenMap = new Map<string, string[]>();
  const parentMap = new Map<string, string>();
  const jumpsMap = new Map<string, Jump[]>();

  const putNode = (n: MindMapNode) => {
    nodes.set(n.id, n);
    if (!childrenMap.has(n.id)) childrenMap.set(n.id, []);
    if (!jumpsMap.has(n.id)) jumpsMap.set(n.id, []);
  };
  const connect = (p: string, c: string) => {
    const list = childrenMap.get(p);
    if (list && !list.includes(c)) list.push(c);
    parentMap.set(c, p);
  };
  const addJump = (
    fromId: string,
    targetId: string,
    relation: string,
    style: "metric" | "schema",
    edge: RawMapEdge,
  ) => {
    if (fromId === targetId) return;
    const list = jumpsMap.get(fromId) ?? [];
    if (!list.some((item) => item.targetId === targetId && item.relation === relation)) {
      list.push({ targetId, relation, style, edge });
      jumpsMap.set(fromId, list);
    }
  };

  const root = base.nodes.get("root:gateway");
  if (root) putNode({ ...root });

  if (options.lens === "topology") {
    const allObjects = [...base.nodes.values()].filter(
      (n) => n.kind === "object" && objectPasses(n),
    );
    const objSet = new Set(allObjects.map((o) => o.id));
    for (const o of allObjects) {
      putNode({
        ...o,
        badge:
          (o.sessionCount ?? 0) >= 2 && !o.candidate
            ? `×${o.sessionCount} 会话`
            : o.type_label ?? o.badge,
      });
    }
    // Keep metrics subtree reachable under root for cross-dimension jumps & search
    const metricsHub = base.nodes.get("hub:metrics");
    if (metricsHub) {
      putNode({ ...metricsHub });
      const copySubtree = (pid: string) => {
        for (const cid of base.childrenMap.get(pid) ?? []) {
          const cn = base.nodes.get(cid);
          if (!cn) continue;
          putNode({ ...cn });
          connect(pid, cid);
          copySubtree(cid);
        }
      };
      copySubtree("hub:metrics");
    }

    const childToParent = new Map<string, string>();
    const hasCycle = (childId: string, candidateParentId: string): boolean => {
      let cur: string | undefined = candidateParentId;
      const seen = new Set<string>();
      while (cur) {
        if (cur === childId || seen.has(cur)) return true;
        seen.add(cur);
        cur = childToParent.get(cur);
      }
      return false;
    };

    for (const e of base.rawEdges) {
      if (e.kind === "type_relation" || e.relation === "catalog_metric") continue;
      if (!objSet.has(e.source) || !objSet.has(e.target) || e.source === e.target) continue;
      if (!childToParent.has(e.source) && !hasCycle(e.source, e.target)) {
        childToParent.set(e.source, e.target);
      }
    }

    const parentHasChildren = new Set(childToParent.values());
    const hierarchyRoots: string[] = [];
    const standalones: string[] = [];
    for (const o of allObjects) {
      const parentId = childToParent.get(o.id);
      if (parentId) {
        connect(parentId, o.id);
      } else if (parentHasChildren.has(o.id)) {
        hierarchyRoots.push(o.id);
      } else {
        standalones.push(o.id);
      }
    }

    putNode({
      id: "hub:topology:hierarchy",
      kind: "hub",
      dimension: "object",
      label: "资产拓扑归属",
      badge: `${hierarchyRoots.length} 根`,
      description: "按真实上级电网/厂站归属关系跨类型构建的层次树（已排除环路）。",
    });
    connect("root:gateway", "hub:topology:hierarchy");
    for (const rid of hierarchyRoots) connect("hub:topology:hierarchy", rid);

    putNode({
      id: "hub:topology:standalone",
      kind: "hub",
      dimension: "object",
      label: "独立观测实体",
      badge: `${standalones.length}`,
      description: "尚未解析出上下级关联边的已探索或候选业务对象。",
    });
    connect("root:gateway", "hub:topology:standalone");
    for (const sid of standalones) connect("hub:topology:standalone", sid);

    if (metricsHub) connect("root:gateway", "hub:metrics");

    for (const [id, jumps] of base.jumpsMap) {
      if (!nodes.has(id)) continue;
      for (const j of jumps) {
        if (!nodes.has(j.targetId)) continue;
        if (childToParent.get(id) === j.targetId || childToParent.get(j.targetId) === id) continue;
        addJump(id, j.targetId, j.relation, j.style, j.edge);
      }
    }
    return { ...base, nodes, childrenMap, parentMap, jumpsMap };
  }

  // options.lens === "session"
  const sessionLatestObs = new Map<string, string>();
  const sessionMembers = new Map<string, MindMapNode[]>();
  const catalogFallback: MindMapNode[] = [];

  for (const n of base.nodes.values()) {
    if (n.kind !== "object" && n.kind !== "metric") continue;
    if (n.kind === "object" && !objectPasses(n)) continue;
    const receipts = collectNodeReceipts(n);
    const sessionReceipts = receipts.filter((r) => typeof r.thread_id === "string" && r.thread_id);
    if (sessionReceipts.length === 0) {
      catalogFallback.push(n);
      continue;
    }
    for (const r of sessionReceipts) {
      const tid = String(r.thread_id);
      const obs = String(r.observed_at ?? "");
      if (obs >= (sessionLatestObs.get(tid) ?? "")) {
        sessionLatestObs.set(tid, obs);
      }
    }
    const primaryTid = String(sessionReceipts[0].thread_id);
    const list = sessionMembers.get(primaryTid) ?? [];
    list.push(n);
    sessionMembers.set(primaryTid, list);
    for (let i = 1; i < sessionReceipts.length; i++) {
      const otherTid = String(sessionReceipts[i].thread_id);
      if (otherTid !== primaryTid && !sessionMembers.has(otherTid)) {
        sessionMembers.set(otherTid, []);
      }
    }
  }

  const orderedSessionIds = [...sessionMembers.keys()].sort((a, b) =>
    (sessionLatestObs.get(b) ?? "").localeCompare(sessionLatestObs.get(a) ?? ""),
  );

  for (const tid of orderedSessionIds) {
    const members = sessionMembers.get(tid) ?? [];
    const title = options.sessionTitles?.get(tid) || tid;
    const groupId = `session:${tid}`;
    putNode({
      id: groupId,
      kind: "session_group",
      dimension: "object",
      threadId: tid,
      label: title,
      code: tid,
      badge: `${members.length}`,
      description: `所属会话 ${tid} 中探索沉淀的实体与指标。`,
    });
    connect("root:gateway", groupId);
    for (const member of members) {
      const badge =
        (member.sessionCount ?? 0) >= 2
          ? `×${member.sessionCount} 会话`
          : member.type_label ?? member.badge;
      putNode({ ...member, badge });
      connect(groupId, member.id);
    }
  }

  // Wire secondary session jumps for multi-session hotspot nodes
  for (const n of nodes.values()) {
    if (n.kind !== "object" && n.kind !== "metric") continue;
    const sids = base.nodeSessions.get(n.id) ?? [];
    if (sids.length < 2) continue;
    for (const tid of sids) {
      const sid = `session:${tid}`;
      if (nodes.has(sid) && parentMap.get(n.id) !== sid) {
        const refEdge: RawMapEdge = {
          id: `session-ref:${sid}:${n.id}`,
          source: sid,
          target: n.id,
          relation: "跨会话引用",
        };
        addJump(sid, n.id, "跨会话引用", "schema", refEdge);
        addJump(n.id, sid, "也出现于会话", "schema", refEdge);
      }
    }
  }

  // Keep object_types + non-session metrics grouped under a secondary collapsed catalog node
  putNode({
    id: "session:catalog",
    kind: "hub",
    dimension: "metric",
    label: "网关公共目录字典",
    badge: `${base.stats.objectTypeCount}类/${catalogFallback.length}项`,
    description: "网关公开声明的对象类型骨架与尚未在会话中单独点名查询的指标定义。",
  });
  connect("root:gateway", "session:catalog");
  for (const n of base.nodes.values()) {
    if (n.kind === "object_type") {
      putNode({ ...n });
      connect("session:catalog", n.id);
    }
  }
  for (const m of catalogFallback) {
    putNode({ ...m });
    connect("session:catalog", m.id);
  }

  for (const [id, jumps] of base.jumpsMap) {
    if (!nodes.has(id)) continue;
    for (const j of jumps) {
      if (nodes.has(j.targetId)) addJump(id, j.targetId, j.relation, j.style, j.edge);
    }
  }
  return { ...base, nodes, childrenMap, parentMap, jumpsMap };
}

export function computeEgoLayout(
  base: MindMapIndex,
  centerId: string,
  hops: 1 | 2 = 1,
): MindMapLayout {
  let effectiveCenterId = base.nodes.has(centerId) ? centerId : "root:gateway";
  if (effectiveCenterId === "root:gateway" || effectiveCenterId.startsWith("hub:")) {
    const firstObj = [...base.nodes.values()].find((n) => n.kind === "object" && !n.candidate)
      ?? [...base.nodes.values()].find((n) => n.kind === "object" || n.kind === "object_type");
    if (firstObj) effectiveCenterId = firstObj.id;
  }
  const centerNode = base.nodes.get(effectiveCenterId);
  if (!centerNode) {
    return computeMindMapLayout(base, {
      focusedId: "root:gateway",
      manualCollapsed: new Set(),
      manualExpanded: new Set(),
    });
  }

  const placedNodes: PlacedNode[] = [];
  const placedMap = new Map<string, PlacedNode>();
  const hierarchyEdges: LayoutEdge[] = [];
  const jumpEdges: LayoutEdge[] = [];
  const jumpGroupLabels: { x: number; y: number; label: string }[] = [];

  const cGeom = nodeGeometry(centerNode);
  const centerPlaced: PlacedNode = {
    id: centerNode.id,
    node: centerNode,
    x: 0,
    y: 0,
    ...cGeom,
    depth: 1,
    children: [],
    expanded: true,
    totalChildren: (base.childrenMap.get(centerNode.id) ?? []).length,
    jumpCount: (base.jumpsMap.get(centerNode.id) ?? []).length,
    onLineage: true,
    isFocused: true,
    isDirectChild: false,
    isJump: false,
  };
  placedNodes.push(centerPlaced);
  placedMap.set(centerPlaced.id, centerPlaced);

  // Partition 1-hop neighbors into Upstream (left) vs Downstream (right)
  const used = new Set<string>([effectiveCenterId]);
  const leftIds: string[] = [];
  const rightIds: string[] = [];

  const treeParent = base.parentMap.get(effectiveCenterId);
  if (treeParent && base.nodes.has(treeParent)) {
    used.add(treeParent);
    leftIds.push(treeParent);
  }
  for (const cid of base.childrenMap.get(effectiveCenterId) ?? []) {
    if (!used.has(cid) && base.nodes.has(cid) && rightIds.length < MAX_VISIBLE_CHILDREN) {
      used.add(cid);
      rightIds.push(cid);
    }
  }
  for (const j of base.jumpsMap.get(effectiveCenterId) ?? []) {
    if (j.style === "metric") continue;
    if (used.has(j.targetId) || !base.nodes.has(j.targetId)) continue;
    used.add(j.targetId);
    const isUpstream =
      j.edge.source === effectiveCenterId ||
      HIERARCHY_RELATION_RE.test(j.relation) ||
      j.relation === "grid" ||
      j.relation === "station";
    if (isUpstream && leftIds.length < MAX_VISIBLE_CHILDREN) {
      leftIds.push(j.targetId);
    } else if (rightIds.length < MAX_VISIBLE_CHILDREN) {
      rightIds.push(j.targetId);
    }
  }

  interface WingItem {
    id: string;
    node: MindMapNode;
    geom: ReturnType<typeof nodeGeometry>;
    hop2: { id: string; node: MindMapNode; geom: ReturnType<typeof nodeGeometry> }[];
  }

  const collectHop2 = (nid: string): { id: string; node: MindMapNode; geom: ReturnType<typeof nodeGeometry> }[] => {
    if (hops < 2) return [];
    const out: { id: string; node: MindMapNode; geom: ReturnType<typeof nodeGeometry> }[] = [];
    const candidates = [
      ...(base.childrenMap.get(nid) ?? []),
      ...(base.jumpsMap.get(nid) ?? []).filter((j) => j.style !== "metric").map((j) => j.targetId),
    ];
    for (const cid of candidates) {
      if (used.has(cid) || out.length >= 3) continue;
      const cn = base.nodes.get(cid);
      if (!cn || cn.kind === "overflow") continue;
      used.add(cid);
      out.push({ id: cid, node: cn, geom: nodeGeometry(cn) });
    }
    return out;
  };

  const placeWing = (ids: string[], dir: -1 | 1): number => {
    if (ids.length === 0) return cGeom.h / 2;
    const items: WingItem[] = ids
      .map((id) => {
        const n = base.nodes.get(id);
        return n ? { id, node: n, geom: nodeGeometry(n), hop2: collectHop2(id) } : null;
      })
      .filter((x): x is WingItem => x !== null);
    if (items.length === 0) return cGeom.h / 2;

    const col1MaxW = Math.max(...items.map((it) => it.geom.w));
    const col1X = dir * (cGeom.w / 2 + 78 + col1MaxW / 2);
    const hop2All = items.flatMap((it) => it.hop2);
    const col2MaxW = hop2All.length > 0 ? Math.max(...hop2All.map((h) => h.geom.w)) : 0;
    const col2X = dir * (Math.abs(col1X) + col1MaxW / 2 + 68 + col2MaxW / 2);

    const rowH = (it: WingItem) =>
      Math.max(
        it.geom.h,
        it.hop2.reduce((acc, h, idx) => acc + h.geom.h + (idx > 0 ? 14 : 0), 0),
      );
    const totalH = items.reduce((acc, it, idx) => acc + rowH(it) + (idx > 0 ? 22 : 0), 0);
    let cursorY = -totalH / 2;
    let maxBottom = cGeom.h / 2;

    for (const it of items) {
      const rh = rowH(it);
      const y = cursorY + rh / 2;
      const placed1: PlacedNode = {
        id: it.id,
        node: it.node,
        x: col1X,
        y,
        ...it.geom,
        depth: dir === -1 ? 0 : 2,
        children: [],
        expanded: it.hop2.length > 0,
        totalChildren: it.hop2.length,
        jumpCount: (base.jumpsMap.get(it.id) ?? []).length,
        onLineage: true,
        isFocused: false,
        isDirectChild: dir === 1,
        isJump: false,
      };
      placedNodes.push(placed1);
      placedMap.set(placed1.id, placed1);
      maxBottom = Math.max(maxBottom, y + rh / 2);

      const x1 = dir === 1 ? centerPlaced.x + centerPlaced.w / 2 : centerPlaced.x - centerPlaced.w / 2;
      const x2 = dir === 1 ? placed1.x - placed1.w / 2 : placed1.x + placed1.w / 2;
      hierarchyEdges.push({
        source: centerPlaced.id,
        target: placed1.id,
        dimension: it.node.dimension,
        onLineage: true,
        fromFocus: true,
        path: buildHorizontalBezierPath(x1, centerPlaced.y, x2, placed1.y, dir),
      });

      if (it.hop2.length > 0) {
        const subH = it.hop2.reduce((acc, h, idx) => acc + h.geom.h + (idx > 0 ? 14 : 0), 0);
        let sy = y - subH / 2;
        for (const h2 of it.hop2) {
          const hy = sy + h2.geom.h / 2;
          const placed2: PlacedNode = {
            id: h2.id,
            node: h2.node,
            x: col2X,
            y: hy,
            ...h2.geom,
            depth: dir === -1 ? 0 : 3,
            children: [],
            expanded: false,
            totalChildren: 0,
            jumpCount: 0,
            onLineage: false,
            isFocused: false,
            isDirectChild: false,
            isJump: false,
          };
          placedNodes.push(placed2);
          placedMap.set(placed2.id, placed2);
          const hx1 = dir === 1 ? placed1.x + placed1.w / 2 : placed1.x - placed1.w / 2;
          const hx2 = dir === 1 ? placed2.x - placed2.w / 2 : placed2.x + placed2.w / 2;
          hierarchyEdges.push({
            source: placed1.id,
            target: placed2.id,
            dimension: h2.node.dimension,
            onLineage: false,
            fromFocus: false,
            path: buildHorizontalBezierPath(hx1, placed1.y, hx2, placed2.y, dir),
          });
          sy += h2.geom.h + 14;
        }
      }
      cursorY += rh + 22;
    }
    return maxBottom;
  };

  const leftBottom = placeWing(leftIds, -1);
  const rightBottom = placeWing(rightIds, 1);

  const wing = measureFocusedJumpWing(base, effectiveCenterId);
  if (wing.visibleJumps.length > 0) {
    const shelfTop = Math.max(cGeom.h / 2, leftBottom, rightBottom) + 32;
    appendFocusedJumpShelf(
      wing,
      centerPlaced,
      shelfTop,
      placedNodes,
      placedMap,
      jumpEdges,
      jumpGroupLabels,
    );
  }

  return {
    placedNodes,
    placedMap,
    hierarchyEdges,
    jumpEdges,
    jumpGroupLabels,
    focusChain: [effectiveCenterId],
  };
}

export function findRelationPaths(
  base: MindMapIndex,
  fromId: string,
  toId: string,
  maxHops = 4,
): RelationPathResult | null {
  if (!fromId || !toId || fromId === toId) return null;
  if (!base.nodes.has(fromId) || !base.nodes.has(toId)) return null;

  interface AdjStep {
    nextId: string;
    step: RelationPathStep;
  }
  const adj = new Map<string, AdjStep[]>();
  const addUndirected = (
    a: string,
    b: string,
    relation: string,
    edgeKind: RelationPathStep["edgeKind"],
    field?: string,
    table?: string,
  ) => {
    if (a === b || !base.nodes.has(a) || !base.nodes.has(b)) return;
    const listA = adj.get(a) ?? [];
    if (!listA.some((x) => x.nextId === b && x.step.relation === relation)) {
      listA.push({
        nextId: b,
        step: { fromId: a, toId: b, relation, field, table, direction: "out", edgeKind },
      });
      adj.set(a, listA);
    }
    const listB = adj.get(b) ?? [];
    if (!listB.some((x) => x.nextId === a && x.step.relation === relation)) {
      listB.push({
        nextId: a,
        step: { fromId: b, toId: a, relation, field, table, direction: "in", edgeKind },
      });
      adj.set(b, listB);
    }
  };

  for (const e of base.rawEdges) {
    const kind = e.kind === "type_relation" ? "type_relation" : "instance";
    addUndirected(e.source, e.target, e.relation, kind, e.field, e.table);
  }
  for (const [mGroupId, oTypeId] of base.metricGroupToObjectType) {
    addUndirected(mGroupId, oTypeId, "适用对象类型", "metric_map");
  }
  for (const [oTypeId, objIds] of base.objectTypeToObjects) {
    for (const oid of objIds) {
      addUndirected(oid, oTypeId, "归属类型", "type_membership");
    }
  }
  for (const [id, node] of base.nodes) {
    if (node.kind === "metric" && node.applicableObjectTypeId) {
      addUndirected(id, node.applicableObjectTypeId, "适用对象类型", "metric_map");
    }
  }

  const visited = new Set<string>([fromId]);
  const queue: { id: string; nodeIds: string[]; steps: RelationPathStep[] }[] = [
    { id: fromId, nodeIds: [fromId], steps: [] },
  ];

  while (queue.length > 0) {
    const cur = queue.shift()!;
    if (cur.steps.length >= maxHops) continue;
    const neighbors = [...(adj.get(cur.id) ?? [])].sort((a, b) => {
      const rank = (k: RelationPathStep["edgeKind"]) =>
        k === "type_relation" || k === "instance" ? 0 : k === "metric_map" ? 1 : 2;
      return rank(a.step.edgeKind) - rank(b.step.edgeKind);
    });
    for (const edge of neighbors) {
      if (visited.has(edge.nextId)) continue;
      const nextNodes = [...cur.nodeIds, edge.nextId];
      const nextSteps = [...cur.steps, edge.step];
      if (edge.nextId === toId) {
        return { nodeIds: nextNodes, steps: nextSteps };
      }
      visited.add(edge.nextId);
      queue.push({ id: edge.nextId, nodeIds: nextNodes, steps: nextSteps });
    }
  }
  return null;
}

export function buildDrillPrompt(
  index: MindMapIndex,
  action:
    | { kind: "explore_catalog" }
    | { kind: "search_type"; node: MindMapNode }
    | { kind: "verify_object"; node: MindMapNode }
    | { kind: "drill_relation"; node: MindMapNode; relation?: string; targetLabel?: string }
    | { kind: "list_metrics"; node: MindMapNode }
    | { kind: "query_metric"; metric: MindMapNode; object?: MindMapNode }
    | { kind: "query_path"; from: MindMapNode; to: MindMapNode; path: RelationPathResult }
    | { kind: "basket"; basketNodes: MindMapNode[] },
): string {
  switch (action.kind) {
    case "explore_catalog":
      return "请先探索当前数据网关的对象目录与量测指标目录，列出可用的业务对象类型及可查询指标分类。";
    case "search_type": {
      const n = action.node;
      const table = typeof n.source_table === "string" ? `（源表 ${n.source_table}）` : "";
      return `请在当前数据网关中检索对象类型「${n.label}」（object_type=${n.typeCode || n.code || n.label}）${table}的代表对象与核心属性，返回前 10 条。`;
    }
    case "verify_object": {
      const n = action.node;
      return `请读取业务对象「${n.label}」（object_type=${n.typeCode || n.identity?.[1] || ""}，object_id=${n.code || n.identity?.[2] || ""}）的完整详情、属性及关联对象。`;
    }
    case "drill_relation": {
      const n = action.node;
      const relPart = action.relation
        ? `沿关联关系「${action.relation}」${action.targetLabel ? `（目标：${action.targetLabel}）` : ""}`
        : "全部已关联设备与上下级对象";
      return `请围绕业务对象「${n.label}」（object_type=${n.typeCode || ""}，object_id=${n.code || ""}）查询${relPart}。`;
    }
    case "list_metrics": {
      const n = action.node;
      return `请列出业务对象「${n.label}」（object_type=${n.typeCode || ""}，object_id=${n.code || ""}）可查询的全部量测指标与计量单位。`;
    }
    case "query_metric": {
      const m = action.metric;
      const unitPart = m.unit ? `（单位 ${m.unit}）` : "";
      if (action.object) {
        const o = action.object;
        return `请查询业务对象「${o.label}」（object_type=${o.typeCode || ""}，object_id=${o.code || ""}）的指标「${m.label}」（measurement_id=${m.code || m.identity?.[2] || ""}）${unitPart}，时间范围：<请补充开始至结束时间，例如最近7天>。`;
      }
      return `请确认指标「${m.label}」（measurement_object_type=${m.typeCode || ""}，measurement_id=${m.code || m.identity?.[2] || ""}）${unitPart}的适用对象范围，并提示我补充目标对象与时间范围。`;
    }
    case "query_path": {
      const hopsText = action.path.steps
        .map((s) => {
          const fromLabel = index.nodes.get(s.fromId)?.label ?? s.fromId;
          const toLabel = index.nodes.get(s.toId)?.label ?? s.toId;
          const field = s.field ? ` (${s.field})` : "";
          return `${fromLabel} --[${s.relation}${field}]--> ${toLabel}`;
        })
        .join(" ； ");
      return `请按已发现关联路径「${action.from.label} → ${action.to.label}」（${hopsText}）核查两者的源表关联与实际数据样本。`;
    }
    case "basket": {
      const items = action.basketNodes.map(
        (n) => `${n.label}(${[n.typeCode, n.code].filter(Boolean).join(":") || n.kind})`,
      );
      return `请围绕以下已选网关目录节点进行关联核查与对比分析：${items.join("、")}。`;
    }
  }
}
