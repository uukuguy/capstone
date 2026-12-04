export const MAX_VISIBLE_CHILDREN = 6;
export const MAX_VISIBLE_JUMPS = 5;
export interface RawMapNode {
  id: string;
  kind: string;
  label: string;
  identity?: string[];
  type_label?: string;
  unit?: string;
  source_receipt?: Record<string, unknown>;
  [key: string]: unknown;
}
export interface RawMapEdge {
  id: string;
  source: string;
  target: string;
  relation: string;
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
export interface MindMapNode extends RawMapNode {
  overflowCount?: number;
  parentId?: string;
  dimension?: string;
  badge?: string;
}
export interface Jump {
  targetId: string;
  relation: string;
  edge: RawMapEdge;
}
export interface MindMapIndex {
  nodes: Map<string, MindMapNode>;
  childrenMap: Map<string, string[]>;
  parentMap: Map<string, string>;
  jumpsMap: Map<string, Jump[]>;
  gatewayInfo: GatewayRootInfo;
}
export interface PlacedNode {
  id: string;
  node: MindMapNode;
  x: number;
  y: number;
  w: number;
  h: number;
  depth: number;
  children: PlacedNode[];
  expanded: boolean;
  totalChildren: number;
  jumpCount: number;
}
export interface LayoutEdge {
  source: string;
  target: string;
  path: string;
  relation?: string;
}
export interface MindMapLayout {
  placedNodes: PlacedNode[];
  placedMap: Map<string, PlacedNode>;
  hierarchyEdges: LayoutEdge[];
  jumpEdges: LayoutEdge[];
  jumpGroupLabels: { x: number; y: number; label: string }[];
  focusChain: string[];
}
export function buildMindMapIndex(
  graph: RawMapGraph,
  gatewayInfo: GatewayRootInfo = {},
): MindMapIndex {
  const nodes = new Map<string, MindMapNode>();
  const childrenMap = new Map<string, string[]>();
  const parentMap = new Map<string, string>();
  const jumpsMap = new Map<string, Jump[]>();
  const add = (n: MindMapNode) => {
    nodes.set(n.id, n);
    if (!childrenMap.has(n.id)) childrenMap.set(n.id, []);
  };
  const link = (p: string, c: string) => {
    childrenMap.get(p)!.push(c);
    parentMap.set(c, p);
  };
  add({
    id: "root:gateway",
    kind: "root",
    label: gatewayInfo.instanceName || "数据网关实例",
  });
  add({ id: "hub:objects", kind: "hub", label: "业务对象目录" });
  add({ id: "hub:metrics", kind: "hub", label: "量测指标目录" });
  link("root:gateway", "hub:objects");
  link("root:gateway", "hub:metrics");
  const groups = new Map<string, string>();
  for (const n of graph.nodes) {
    if (!["object", "metric", "object_type"].includes(n.kind)) continue;
    add({ ...n });
    const type = n.identity?.[1] || n.type_label || "unknown";
    const key = JSON.stringify([n.kind === "metric" ? "metric" : "object", n.identity?.[0] || "", type]);
    if (n.kind === "object_type") groups.set(key, n.id);
  }
  for (const n of graph.nodes) {
    if (!nodes.has(n.id)) continue;
    const type = n.identity?.[1] || n.type_label || "unknown";
    const key = JSON.stringify([n.kind === "metric" ? "metric" : "object", n.identity?.[0] || "", type]);
    if (!groups.has(key)) {
      const id = `group:${key}`;
      groups.set(key, id);
      add({
        id,
        kind: n.kind === "metric" ? "metric_group" : "object_type",
        label: n.type_label || type,
        identity: n.identity?.slice(0, 2),
      });
      link(n.kind === "metric" ? "hub:metrics" : "hub:objects", id);
    }
    const group = groups.get(key)!;
    if (n.kind === "object_type") {
      if (!parentMap.has(n.id)) link("hub:objects", n.id);
    } else link(group, n.id);
  }
  const jump = (a: string, b: string, e: RawMapEdge) => {
    const list = jumpsMap.get(a) || [];
    list.push({ targetId: b, relation: e.relation, edge: e });
    jumpsMap.set(a, list);
  };
  const declaredRelations = new Set(graph.edges.filter(e => e.kind === "type_relation").map(e => JSON.stringify([e.source, e.target, e.relation])));
  for (const e of [...graph.edges].sort((a, b) => a.id.localeCompare(b.id))) {
    const a = nodes.get(e.source),
      b = nodes.get(e.target);
    if (!a || !b) continue;
    let hierarchical = false;
    if (
      a.kind === "object" &&
      b.kind === "object" &&
      a.identity?.[0] === b.identity?.[0] &&
      a.identity?.[1] === b.identity?.[1] &&
      declaredRelations.has(JSON.stringify([groups.get(JSON.stringify(["object", a.identity?.[0] || "", a.identity?.[1]])), groups.get(JSON.stringify(["object", b.identity?.[0] || "", b.identity?.[1]])), e.relation]))
    ) {
      let p: string | undefined = b.id;
      while (p && p !== a.id) p = parentMap.get(p);
      if (!p) {
        const old = parentMap.get(a.id);
        if (old)
          childrenMap.set(
            old,
            childrenMap.get(old)!.filter((id) => id !== a.id),
          );
        link(b.id, a.id);
        hierarchical = true;
      }
    }
    if (!hierarchical) {
      jump(a.id, b.id, e);
      jump(b.id, a.id, e);
    }
  }
  return { nodes, childrenMap, parentMap, jumpsMap, gatewayInfo };
}
export function searchMindMapNodes(
  index: MindMapIndex,
  query: string,
): MindMapNode[] {
  const q = query.trim().toLocaleLowerCase();
  return q
    ? [...index.nodes.values()].filter((n) =>
        n.label.toLocaleLowerCase().includes(q),
      )
    : [];
}
export function computeMindMapLayout(
  index: MindMapIndex,
  state: {
    focusedId: string;
    manualCollapsed: ReadonlySet<string>;
    manualExpanded: ReadonlySet<string>;
  },
): MindMapLayout {
  const focusChain: string[] = [];
  let id: string | undefined = state.focusedId;
  while (id && !focusChain.includes(id)) {
    focusChain.unshift(id);
    id = index.parentMap.get(id);
  }
  const placedNodes: PlacedNode[] = [];
  const placedMap = new Map<string, PlacedNode>();
  const hierarchyEdges: LayoutEdge[] = [];
  const jumpEdges: LayoutEdge[] = [];
  let row = 0;
  const size = (n: MindMapNode) => ({
    w: Math.min(
      224,
      Math.max(
        136,
        [...n.label].reduce((s, c) => s + (c.charCodeAt(0) > 255 ? 14 : 7), 0) +
          50,
      ),
    ),
    h: n.kind === "root" ? 44 : n.kind === "hub" ? 40 : n.kind === "overflow" ? 30 : n.kind === "object" || n.kind === "metric" ? 34 : 36,
  });
  const visit = (id: string, depth: number): PlacedNode => {
    const node = index.nodes.get(id)!;
    const all = [...(index.childrenMap.get(id) || [])];
    all.sort(
      (a, b) => {
        const related = (key: string) => Number((index.childrenMap.get(key)?.length || 0) > 0 || (index.jumpsMap.get(key)?.length || 0) > 0);
        const observed = (key: string) => String(index.nodes.get(key)?.source_receipt?.observed_at || "");
        return Number(focusChain.includes(b)) - Number(focusChain.includes(a)) || related(b) - related(a) || observed(b).localeCompare(observed(a)) || (index.nodes.get(a)?.label || "").localeCompare(index.nodes.get(b)?.label || "", "zh") || a.localeCompare(b);
      },
    );
    const expanded =
      (focusChain.includes(id) && id !== state.focusedId) ||
      (!state.manualCollapsed.has(id) &&
        (id === "root:gateway" ||
          focusChain.includes(id) ||
          state.manualExpanded.has(id)));
    const shown = expanded ? all.slice(0, MAX_VISIBLE_CHILDREN) : [];
    const children = shown.map((c) => visit(c, depth + 1));
    if (expanded && all.length > shown.length) {
      const n: MindMapNode = {
        id: `overflow:${id}`,
        kind: "overflow",
        label: `+${all.length - shown.length} 更多…`,
        overflowCount: all.length - shown.length,
        parentId: id,
      };
      const p: PlacedNode = {
        id: n.id,
        node: n,
        x: (depth + 1) * 310,
        y: row++ * 65,
        ...size(n),
        depth: depth + 1,
        children: [],
        expanded: false,
        totalChildren: 0,
        jumpCount: 0,
      };
      children.push(p);
      placedNodes.push(p);
      placedMap.set(p.id, p);
    }
    const y = children.length
      ? (children[0].y + children[children.length - 1].y) / 2
      : row++ * 65;
    const p: PlacedNode = {
      id,
      node,
      x: depth * 310,
      y,
      ...size(node),
      depth,
      children,
      expanded,
      totalChildren: all.length,
      jumpCount: (index.jumpsMap.get(id) || []).length,
    };
    placedNodes.push(p);
    placedMap.set(id, p);
    for (const c of children) {
      const x1 = p.x + p.w / 2,
        x2 = c.x - c.w / 2;
      hierarchyEdges.push({
        source: id,
        target: c.id,
        path: `M ${x1} ${y} C ${(x1 + x2) / 2} ${y}, ${(x1 + x2) / 2} ${c.y}, ${x2} ${c.y}`,
      });
    }
    return p;
  };
  visit("root:gateway", 0);
  const widths: number[] = [];
  for (const p of placedNodes) widths[p.depth] = Math.max(widths[p.depth] || 0, p.w);
  const columns: number[] = [0];
  for (let d = 1; d < widths.length; d++) columns[d] = columns[d - 1] + widths[d - 1] / 2 + 76 + widths[d] / 2;
  for (const p of placedNodes) p.x = columns[p.depth];
  for (const e of hierarchyEdges) {
    const a = placedMap.get(e.source)!, b = placedMap.get(e.target)!;
    const x1 = a.x + a.w / 2, x2 = b.x - b.w / 2, dx = Math.max(48, (x2 - x1) * 0.52);
    e.path = `M ${x1} ${a.y} C ${x1 + dx} ${a.y}, ${x2 - dx} ${b.y}, ${x2} ${b.y}`;
  }
  const focus = placedMap.get(state.focusedId);
  if (focus) {
    const jumps = index.jumpsMap.get(focus.id) || [];
    const wingX =
      Math.max(...placedNodes.map((item) => item.x + item.w / 2)) + 180;
    for (const j of jumps.slice(0, MAX_VISIBLE_JUMPS)) {
      const n = index.nodes.get(j.targetId);
      if (!n) continue;
      const p: PlacedNode = {
        id: `jump:${j.edge.id}:${n.id}`,
        node: n,
        x: wingX,
        y: row++ * 65,
        ...size(n),
        depth: focus.depth + 1,
        children: [],
        expanded: false,
        totalChildren: 0,
        jumpCount: 0,
      };
      placedNodes.push(p);
      placedMap.set(p.id, p);
      jumpEdges.push({
        source: focus.id,
        target: p.id,
        relation: j.relation,
        path: `M ${focus.x} ${focus.y + focus.h / 2} C ${focus.x} ${p.y}, ${p.x - 100} ${p.y}, ${p.x - p.w / 2} ${p.y}`,
      });
    }
    if (jumps.length > MAX_VISIBLE_JUMPS) {
      const node: MindMapNode = {
        id: `overflow:jumps:${focus.id}`,
        kind: "overflow",
        label: `+${jumps.length - MAX_VISIBLE_JUMPS} 更多…`,
        overflowCount: jumps.length - MAX_VISIBLE_JUMPS,
        parentId: focus.id,
      };
      const placed: PlacedNode = {
        id: node.id,
        node,
        x: wingX,
        y: row++ * 65,
        ...size(node),
        depth: focus.depth + 1,
        children: [],
        expanded: false,
        totalChildren: 0,
        jumpCount: 0,
      };
      placedNodes.push(placed);
      placedMap.set(placed.id, placed);
    }
  }
  return {
    placedNodes,
    placedMap,
    hierarchyEdges,
    jumpEdges,
    jumpGroupLabels: [],
    focusChain,
  };
}
