import { describe, expect, it } from "vitest";
import {
  type RawMapGraph,
  buildDrillPrompt,
  buildMindMapIndex,
  collectNodeReceipts,
  computeAnchoredPan,
  computeEgoLayout,
  computeFocusCamera,
  computeMindMapLayout,
  computePreservedZoomPan,
  findRelationPaths,
  getGatewayMapScopeState,
  measureLabelUnits,
  projectMindMapLens,
  resetGatewayMapScopesForTest,
  resolveGatewayMapScopeKey,
  searchMindMapNodes,
  updateGatewayMapScopeState,
} from "./gatewayMindMapModel";

describe("gateway mind map", () => {
  it("folds children and searches hidden nodes", () => {
    const nodes = Array.from({ length: 21 }, (_, i) => ({
      id: `s-${i}`,
      kind: "object",
      label: `Station ${i}`,
      identity: ["src", "station", String(i)],
    }));
    const index = buildMindMapIndex({ nodes, edges: [] });
    const group = index.childrenMap.get("hub:objects")![0];
    const layout = computeMindMapLayout(index, {
      focusedId: group,
      manualCollapsed: new Set(),
      manualExpanded: new Set(),
    });
    expect(
      layout.placedMap.get(group)?.children.at(-1)?.node.overflowCount,
    ).toBe(15);
    expect(searchMindMapNodes(index, "Station 19")[0].id).toBe("s-19");
  });
  it("guards cycles in parent relations", () => {
    const nodes = ["a", "b"].map((id) => ({
      id,
      kind: "object",
      label: id,
      identity: ["src", "type", id],
    }));
    const index = buildMindMapIndex({
      nodes,
      edges: [
        { id: "1", source: "a", target: "b", relation: "parent" },
        { id: "2", source: "b", target: "a", relation: "parent" },
      ],
    });
    expect(
      computeMindMapLayout(index, {
        focusedId: "a",
        manualCollapsed: new Set(),
        manualExpanded: new Set(),
      }).placedMap.has("a"),
    ).toBe(true);
  });

  it("keeps jump nodes and a large expanded tree separate", () => {
    const objects = Array.from({ length: 72 }, (_, i) => ({
      id: `o-${i}`,
      kind: "object",
      label: `Object ${i}`,
      identity: ["src", `type-${i % 8}`, String(i)],
    }));
    const metrics = Array.from({ length: 7 }, (_, i) => ({
      id: `m-${i}`,
      kind: "metric",
      label: `Metric ${i}`,
      identity: ["src", "type-0", String(i)],
    }));
    const edges = metrics.map((metric, i) => ({
      id: `e-${i}`,
      source: "o-0",
      target: metric.id,
      relation: "catalog_metric",
    }));
    const index = buildMindMapIndex({ nodes: [...objects, ...metrics], edges });
    const layout = computeMindMapLayout(index, {
      focusedId: "o-0",
      manualCollapsed: new Set(["hub:objects"]),
      manualExpanded: new Set(),
    });
    expect(layout.placedMap.has("o-0")).toBe(true);
    expect(layout.jumpEdges).toHaveLength(5);
    for (let i = 0; i < layout.placedNodes.length; i++) {
      for (const b of layout.placedNodes.slice(i + 1)) {
        const a = layout.placedNodes[i];
        expect(
          Math.abs(a.x - b.x) >= (a.w + b.w) / 2 ||
            Math.abs(a.y - b.y) >= (a.h + b.h) / 2,
        ).toBe(true);
      }
    }
  });
});

describe('deterministic presentation', () => {
  it('sorts by recency and labels, and uses unique jump identities', () => {
    const nodes = ['z', 'a', 'b'].map((id) => ({id, kind: 'object', label: id, identity: ['s', 't', id], source_receipt: {observed_at: id === 'z' ? '2026-12-04' : '2026-01-01'}}))
    const graph: RawMapGraph = {nodes, edges: [{id: 'e1', source: 'a', target: 'b', relation: 'one'}, {id: 'e2', source: 'a', target: 'b', relation: 'two'}]}
    const index = buildMindMapIndex(graph)
    const group = index.childrenMap.get('hub:objects')![0]
    const layout = computeMindMapLayout(index, {focusedId: group, manualCollapsed: new Set(), manualExpanded: new Set()})
    expect(layout.placedMap.get(group)!.children.map(p => p.id)).toEqual(['a', 'b', 'z'])
    const focused = computeMindMapLayout(index, {focusedId: 'a', manualCollapsed: new Set(), manualExpanded: new Set()})
    expect(new Set(focused.jumpEdges.map(e => e.target)).size).toBe(2)
    expect(focused.placedMap.get('root:gateway')!.h).toBe(44)
    expect(focused.placedMap.get('hub:objects')!.h).toBe(40)
  })

  it('unifies catalog object_type and explored objects across source_instance without duplicating categories', () => {
    const graph: RawMapGraph = {
      nodes: [
        {
          id: 'cat-sub',
          kind: 'object_type',
          label: '变电站',
          identity: ['catalog', 'substation'],
          source_table: 'SG_DATACENTER.SG_CON_SUBSTATION_B',
          description: '各级电压变电站台账',
        },
        {
          id: 'cat-grid',
          kind: 'object_type',
          label: '电网',
          identity: ['catalog', 'grid'],
          source_table: 'SG_DATACENTER.SG_CON_PWRGRID_B',
        },
        {
          id: 'obj-1',
          kind: 'object',
          label: '500kV千松坝站',
          identity: ['local-business-copy', 'substation', '011201'],
          type_label: '变电站',
        },
      ],
      edges: [
        { id: 'tr-1', source: 'cat-sub', target: 'cat-grid', relation: 'declared_grid', kind: 'type_relation', field: 'PG_ID' },
      ],
    };
    const index = buildMindMapIndex(graph, { instanceName: '本机联调', available: true });
    expect(index.childrenMap.get('hub:objects')).toEqual(['cat-sub', 'cat-grid']);
    const sub = index.nodes.get('cat-sub')!;
    expect(sub.source_table).toBe('SG_DATACENTER.SG_CON_SUBSTATION_B');
    expect(sub.exploredCount).toBe(1);
    expect(sub.badge).toBe('1');
    expect(index.nodes.get('cat-grid')!.badge).toBe('目录定义');
    expect(index.childrenMap.get('cat-sub')).toEqual(['obj-1']);
    expect(index.jumpsMap.get('cat-sub')?.some((j) => j.targetId === 'cat-grid' && j.style === 'schema')).toBe(true);
    expect(index.nodes.get('hub:objects')!.badge).toBe('2 类');
  });

  it('builds multi-level same-type hierarchy without requiring prior type_relation', () => {
    const graph: RawMapGraph = {
      nodes: [
        { id: 'g-hb', kind: 'object', label: '华北电网', identity: ['local', 'grid', '1'], type_label: '电网' },
        { id: 'g-jb', kind: 'object', label: '冀北电网', identity: ['local', 'grid', '2'], type_label: '电网' },
        { id: 'g-zjk', kind: 'object', label: '冀北张家口电网', identity: ['local', 'grid', '3'], type_label: '电网' },
      ],
      edges: [
        { id: 'e-1', source: 'g-jb', target: 'g-hb', relation: 'parent_grid' },
        { id: 'e-2', source: 'g-zjk', target: 'g-jb', relation: 'parent_grid' },
      ],
    };
    const index = buildMindMapIndex(graph);
    expect(index.parentMap.get('g-jb')).toBe('g-hb');
    expect(index.parentMap.get('g-zjk')).toBe('g-jb');
    const layout = computeMindMapLayout(index, {
      focusedId: 'g-zjk',
      manualCollapsed: new Set(),
      manualExpanded: new Set(),
    });
    expect(layout.focusChain.slice(-3)).toEqual(['g-hb', 'g-jb', 'g-zjk']);
  });

  it('humanizes numeric metric group codes using linked catalog_metric object type_label', () => {
    const graph: RawMapGraph = {
      nodes: [
        { id: 'p-1', kind: 'object', label: '张河湾', identity: ['local', 'plant', '1'], type_label: '电厂' },
        { id: 'm-1', kind: 'metric', label: '储能电站频率', identity: ['local', '0111', '00001001'], unit: 'Hz' },
      ],
      edges: [
        { id: 'em-1', source: 'p-1', target: 'm-1', relation: 'catalog_metric' },
      ],
    };
    const index = buildMindMapIndex(graph);
    const groupId = index.childrenMap.get('hub:metrics')![0];
    const group = index.nodes.get(groupId)!;
    expect(group.label).toBe('电厂量测');
    expect(group.code).toBe('0111');
  });

  it('places bottom Jump Wing directly below focused node subtree with zero overlaps and ranks confirmed ahead of candidates', () => {
    const objects = [
      { id: 'cand-1', kind: 'object', label: '候选站A', identity: ['src', 'substation', 'c1'], candidate: true, source_receipt: { observed_at: '2026-12-05' } },
      { id: 'conf-1', kind: 'object', label: '确认站B', identity: ['src', 'substation', 'b1'], source_receipt: { observed_at: '2026-12-01' } },
      ...Array.from({ length: 10 }, (_, i) => ({
        id: `other-${i}`,
        kind: 'object',
        label: `其他对象${i}`,
        identity: ['src', `other-${i % 3}`, `${i}`],
      })),
    ];
    const metrics = Array.from({ length: 7 }, (_, i) => ({
      id: `m-${i}`,
      kind: 'metric',
      label: `指标${i}`,
      identity: ['src', 'substation', `${i}`],
      unit: 'MW',
    }));
    const edges = metrics.map((m, i) => ({
      id: `em-${i}`,
      source: 'conf-1',
      target: m.id,
      relation: 'catalog_metric',
    }));
    const index = buildMindMapIndex({ nodes: [...objects, ...metrics], edges });
    const subGroup = index.parentMap.get('conf-1')!;
    const groupLayout = computeMindMapLayout(index, {
      focusedId: subGroup,
      manualCollapsed: new Set(),
      manualExpanded: new Set(['root:gateway', 'hub:objects']),
    });
    expect(groupLayout.placedMap.get(subGroup)!.children[0].id).toBe('conf-1');

    const layout = computeMindMapLayout(index, {
      focusedId: 'conf-1',
      manualCollapsed: new Set(),
      manualExpanded: new Set(['root:gateway', 'hub:objects']),
    });
    const focused = layout.placedMap.get('conf-1')!;
    const jumpNodes = layout.placedNodes.filter((p) => p.isJump);
    expect(jumpNodes.length).toBe(6); // 5 visible + 1 overflow capsule
    for (const jn of jumpNodes) {
      expect(jn.y).toBeGreaterThan(focused.y + focused.h / 2);
    }
    expect(layout.jumpGroupLabels.length).toBe(1);
    for (let i = 0; i < layout.placedNodes.length; i++) {
      for (const b of layout.placedNodes.slice(i + 1)) {
        const a = layout.placedNodes[i];
        expect(
          Math.abs(a.x - b.x) >= (a.w + b.w) / 2 ||
            Math.abs(a.y - b.y) >= (a.h + b.h) / 2,
        ).toBe(true);
      }
    }

    // Neighborhood camera keeps focused node above narrow floating inspector
    const cam = computeFocusCamera(layout, index, {
      width: 520,
      height: 640,
      inspectorOpen: true,
      inspectorHeight: 240,
    });
    expect(cam.zoom).toBeGreaterThanOrEqual(0.62);
    expect(cam.zoom).toBeLessThanOrEqual(1);
    const focusedScreenY = 640 / 2 + cam.pan.y + focused.y * cam.zoom;
    expect(focusedScreenY + (focused.h * cam.zoom) / 2).toBeLessThan(640 - 240 - 12);
  });

  it('guarantees zero label-to-badge collision for long Chinese labels with wide badges', () => {
    const graph: RawMapGraph = {
      nodes: [
        {
          id: 'cat-long',
          kind: 'object_type',
          label: '超高压交直流混合输电通道核心一次设备台账目录',
          identity: ['catalog', 'hvdc_equipment'],
        },
      ],
      edges: [],
    };
    const index = buildMindMapIndex(graph);
    const layout = computeMindMapLayout(index, {
      focusedId: 'hub:objects',
      manualCollapsed: new Set(),
      manualExpanded: new Set(['root:gateway', 'hub:objects']),
    });
    const placed = layout.placedMap.get('cat-long')!;
    expect(placed.node.badge).toBe('目录定义');
    expect(placed.textX + measureLabelUnits(placed.displayLabel)).toBeLessThanOrEqual(
      placed.w / 2 - placed.badgeW - 14,
    );
  });

  it('unifies metric_type via source_table, caps oversized unit badges, and ranks hub object types by confirmed status and schema degree', () => {
    const graph: RawMapGraph = {
      nodes: [
        { id: 'ot-grid', kind: 'object_type', label: '电网', identity: ['catalog', 'grid'], source_table: 'SG_DATACENTER.SG_CON_PWRGRID_B' },
        { id: 'ot-sub', kind: 'object_type', label: '变电站', identity: ['catalog', 'substation'], source_table: 'SG_DATACENTER.SG_CON_SUBSTATION_B' },
        { id: 'ot-line', kind: 'object_type', label: '交流线路', identity: ['catalog', 'line'], source_table: 'SG_DATACENTER.SG_DEV_ACLINE_B' },
        { id: 'ot-load', kind: 'object_type', label: '负荷', identity: ['catalog', 'load'], source_table: 'SG_DATACENTER.SG_CON_LOAD_B' },
        { id: 'o-load-1', kind: 'object', label: '张家口备用线04负荷', identity: ['local', 'load', '1'], type_label: '负荷', candidate: true },
        { id: 'o-load-2', kind: 'object', label: '张家口备用线08负荷', identity: ['local', 'load', '2'], type_label: '负荷', candidate: true },
        { id: 'o-grid-1', kind: 'object', label: '冀北电网', identity: ['local', 'grid', '1'], type_label: '电网' },
        { id: 'mt-0101', kind: 'metric_type', label: '0101', identity: ['catalog', '0101'], source_table: 'SG_DATACENTER.SG_CON_PWRGRID_B', description: 'SG_CON_PWRGRID_H1_MEA_{year}' },
        { id: 'm-1', kind: 'metric', label: '风向(Wd)', identity: ['local', '0101', '00001010'], unit: '气象学中共16个方位：比如N表示北方，NNE表示东北东等等' },
        { id: 'm-2', kind: 'metric', label: '频率', identity: ['local', '0101', '00001001'], unit: 'Hz' },
      ],
      edges: [
        { id: 'e-sub-grid', source: 'ot-sub', target: 'ot-grid', relation: 'grid', kind: 'type_relation' },
        { id: 'e-line-sub', source: 'ot-line', target: 'ot-sub', relation: 'start_station', kind: 'type_relation' },
        { id: 'e-load-sub', source: 'ot-load', target: 'ot-sub', relation: 'station', kind: 'type_relation' },
      ],
    };
    const index = buildMindMapIndex(graph);
    const mGroup = index.nodes.get('group:metric:0101')!;
    expect(mGroup.label).toBe('电网量测');
    expect(mGroup.badge).toBe('2');
    expect(index.nodes.get('hub:metrics')!.badge).toBe('已探 2 项');
    expect(index.jumpsMap.get('ot-grid')?.some((j) => j.targetId === 'group:metric:0101' && j.style === 'metric')).toBe(true);
    // Long descriptive unit string is hidden from capsule badge while short Hz remains
    expect(index.nodes.get('m-1')!.badge).toBeUndefined();
    expect(index.nodes.get('m-1')!.unit).toContain('气象学中共16个方位');
    expect(index.nodes.get('m-2')!.badge).toBe('Hz');

    // Candidate-only object_type shows 候选 badge and ranks below confirmed and higher-degree hub types
    expect(index.nodes.get('ot-load')!.badge).toBe('2 候选');
    const layout = computeMindMapLayout(index, {
      focusedId: 'hub:objects',
      manualCollapsed: new Set(),
      manualExpanded: new Set(['root:gateway', 'hub:objects']),
    });
    const order = layout.placedMap.get('hub:objects')!.children.map((c) => c.id);
    expect(order[0]).toBe('ot-grid'); // confirmed object
    expect(order[1]).toBe('ot-sub'); // highest schema degree (3)
    expect(order.indexOf('ot-sub')).toBeLessThan(order.indexOf('ot-load'));
  });

  it('shares partition view state across threads including initial undefined instanceId resolution', () => {
    resetGatewayMapScopesForTest();
    expect(resolveGatewayMapScopeKey(undefined, undefined, undefined)).toBeUndefined();

    const keyA = resolveGatewayMapScopeKey('enterprise', 'inst-1', '本机联调')!;
    expect(keyA).toBe('enterprise::inst-1');
    updateGatewayMapScopeState(keyA, (prev) => ({
      ...prev,
      focus: 'group:metric:0101',
      expanded: ['root:gateway', 'hub:metrics', 'group:metric:0101'],
      zoom: 1.24,
      pan: { x: 48, y: -32 },
      userPanned: true,
      cameraInitialized: true,
    }));

    // Newly switched thread before selectedGateway resolves (instanceId undefined) binds to remembered workspace instance
    const keyBTransient = resolveGatewayMapScopeKey('enterprise', undefined, undefined)!;
    expect(keyBTransient).toBe('enterprise::inst-1');
    const restored = getGatewayMapScopeState(keyBTransient);
    expect(restored.focus).toBe('group:metric:0101');
    expect(restored.expanded).toContain('group:metric:0101');
    expect(restored.zoom).toBe(1.24);
    expect(restored.pan).toEqual({ x: 48, y: -32 });
    resetGatewayMapScopesForTest();
  });

  it("collects deduplicated receipts newest-first and anchors pan without resetting zoom", () => {
    const receipts = collectNodeReceipts({
      source_receipt: {
        tool: "data_gateway_get_business_object",
        tool_call_id: "call-2",
        observed_at: "2026-12-04T09:00:00Z",
        thread_id: "thr-2",
      },
      source_receipts: [
        {
          tool: "data_gateway_find_business_objects",
          tool_call_id: "call-1",
          observed_at: "2026-12-03T09:00:00Z",
          thread_id: "thr-1",
        },
        {
          tool: "data_gateway_get_business_object",
          tool_call_id: "call-2",
          observed_at: "2026-12-04T09:00:00Z",
          thread_id: "thr-2",
          attempt_id: "att-2",
        },
      ],
    });
    expect(receipts.map((r) => r.tool_call_id)).toEqual(["call-2", "call-1"]);
    expect(receipts[0].attempt_id).toBe("att-2");

    // Merging duplicate object_type nodes preserves receipts from all instances
    const mergedIndex = buildMindMapIndex({
      nodes: [
        {
          id: "ot-1",
          kind: "object_type",
          label: "变电站",
          identity: ["inst-a", "substation"],
          source_receipt: { tool: "discover", tool_call_id: "c-a", observed_at: "2026-12-01T00:00:00Z" },
        },
        {
          id: "ot-2",
          kind: "object_type",
          label: "变电站",
          identity: ["inst-b", "substation"],
          source_receipt: { tool: "discover", tool_call_id: "c-b", observed_at: "2026-12-02T00:00:00Z" },
        },
      ],
      edges: [],
    });
    expect(collectNodeReceipts(mergedIndex.nodes.get("ot-1")!).map((r) => r.tool_call_id)).toEqual(["c-b", "c-a"]);

    const pan = computeAnchoredPan(
      { x: 100, y: 20 },
      { x: 140, y: -30, w: 160, h: 36 },
      { x: -120, y: 10 },
      1.5,
      { width: 960, height: 700, inspectorOpen: true, floatingInspector: false },
    );
    // oldScreenX = 480 - 120 + 100*1.5 = 510; newScreenX = 480 + pan.x + 140*1.5 => pan.x = -180
    expect(pan.x).toBeCloseTo(-180, 5);
    expect(pan.y).toBeCloseTo(85, 5);

    const layout = computeMindMapLayout(mergedIndex, {
      focusedId: "ot-1",
      manualCollapsed: new Set(),
      manualExpanded: new Set(["root:gateway", "hub:objects", "ot-1"]),
    });
    const preservedPan = computePreservedZoomPan(
      layout,
      mergedIndex,
      { width: 640, height: 600, inspectorOpen: true, inspectorHeight: 220, floatingInspector: true },
      1.8,
    );
    const placed = layout.placedMap.get("ot-1")!;
    const screenY = 300 + preservedPan.y + placed.y * 1.8;
    expect(screenY + (placed.h * 1.8) / 2).toBeLessThanOrEqual(600 - 220 - 16);
  });

  it("groups large multi-unit metrics under metric_unit_group and keeps small groups flat", () => {
    const manyMetrics = Array.from({ length: 12 }, (_, i) => ({
      id: `m-big-${i}`,
      kind: "metric",
      label: `电压量测 ${i}`,
      identity: ["local", "0101", `m_${i}`],
      unit: i < 7 ? "kV" : "MW",
    }));
    const fewMetrics = Array.from({ length: 4 }, (_, i) => ({
      id: `m-small-${i}`,
      kind: "metric",
      label: `小型量测 ${i}`,
      identity: ["local", "0160", `s_${i}`],
      unit: i % 2 === 0 ? "Hz" : "%",
    }));
    const index = buildMindMapIndex({
      nodes: [...manyMetrics, ...fewMetrics],
      edges: [],
    });

    const bigChildren = index.childrenMap.get("group:metric:0101") ?? [];
    expect(bigChildren.map((id) => index.nodes.get(id)?.kind)).toEqual([
      "metric_unit_group",
      "metric_unit_group",
    ]);
    expect(index.nodes.get("unit:0101:kV")?.badge).toBe("7");
    expect(index.nodes.get("unit:0101:MW")?.badge).toBe("5");
    expect(index.childrenMap.get("unit:0101:kV")?.length).toBe(7);

    const smallChildren = index.childrenMap.get("group:metric:0160") ?? [];
    expect(smallChildren.every((id) => index.nodes.get(id)?.kind === "metric")).toBe(true);
    expect(smallChildren.length).toBe(4);
  });

  it("projects topology and session lenses, builds 2-hop ego plex, and finds shortest relation paths", () => {
    const graph: RawMapGraph = {
      nodes: [
        {
          id: "ot-plant",
          kind: "object_type",
          label: "电厂",
          identity: ["local", "plant"],
          source_table: "tb_plant",
        },
        {
          id: "ot-unit",
          kind: "object_type",
          label: "发电机组",
          identity: ["local", "unit"],
          source_table: "tb_unit",
        },
        {
          id: "mt-0111",
          kind: "metric_type",
          label: "电厂量测",
          identity: ["local", "0111"],
          source_table: "tb_plant",
        },
        {
          id: "m-p",
          kind: "metric",
          label: "有功出力",
          identity: ["local", "0111", "p"],
          unit: "MW",
        },
        {
          id: "obj-p1",
          kind: "object",
          label: "张河湾电厂",
          type_label: "电厂",
          identity: ["local", "plant", "p1"],
          source_receipts: [
            { tool: "get", tool_call_id: "c1", observed_at: "2026-12-01T10:00:00Z", thread_id: "thr-A" },
            { tool: "get", tool_call_id: "c2", observed_at: "2026-12-02T10:00:00Z", thread_id: "thr-B" },
          ],
        },
        {
          id: "obj-u1",
          kind: "object",
          label: "1#机组",
          type_label: "发电机组",
          identity: ["local", "unit", "u1"],
          candidate: true,
          source_receipt: { tool: "find", tool_call_id: "c3", observed_at: "2026-12-02T11:00:00Z", thread_id: "thr-A" },
        },
      ],
      edges: [
        {
          id: "e-tr",
          source: "ot-unit",
          target: "ot-plant",
          relation: "所属电厂",
          kind: "type_relation",
          field: "plant_id",
        },
        {
          id: "e-inst",
          source: "obj-u1",
          target: "obj-p1",
          relation: "所属电厂",
          kind: "belongs_to",
        },
      ],
    };

    const base = buildMindMapIndex(graph);
    expect(base.stats.hotspotCount).toBe(1);
    expect(base.nodes.get("obj-p1")?.sessionCount).toBe(2);

    const topoIndex = projectMindMapLens(base, { lens: "topology" });
    expect(topoIndex.childrenMap.get("obj-p1")).toContain("obj-u1");

    const sessionIndex = projectMindMapLens(base, {
      lens: "session",
      sessionTitles: new Map([["thr-A", "华北电源排查"]]),
    });
    const sessionGroup = sessionIndex.nodes.get("session:thr-A");
    expect(sessionGroup?.label).toBe("华北电源排查");
    expect(sessionIndex.childrenMap.get("session:thr-B")).toContain("obj-p1");
    expect(sessionIndex.childrenMap.get("session:thr-A")).toContain("obj-u1");
    expect(
      sessionIndex.jumpsMap.get("session:thr-A")?.some((j) => j.targetId === "obj-p1"),
    ).toBe(true);

    const hotspotCatalog = projectMindMapLens(base, { lens: "catalog", filterMode: "hotspot" });
    expect(hotspotCatalog.nodes.has("obj-p1")).toBe(true);
    expect(hotspotCatalog.nodes.has("obj-u1")).toBe(false);

    const ego2 = computeEgoLayout(base, "obj-p1", 2);
    expect(ego2.placedMap.has("obj-p1")).toBe(true);
    expect(ego2.placedMap.has("obj-u1")).toBe(true);
    expect(ego2.jumpEdges.length + ego2.hierarchyEdges.length).toBeGreaterThanOrEqual(1);

    const path = findRelationPaths(base, "obj-u1", "m-p", 4);
    expect(path).not.toBeNull();
    expect(path!.steps.length).toBeGreaterThanOrEqual(2);
    expect(path!.nodeIds[0]).toBe("obj-u1");
    expect(path!.nodeIds.at(-1)).toBe("m-p");
    expect(findRelationPaths(base, "obj-u1", "missing", 4)).toBeNull();

    const metricPrompt = buildDrillPrompt(base, {
      kind: "query_metric",
      metric: base.nodes.get("m-p")!,
      object: base.nodes.get("obj-p1")!,
    });
    expect(metricPrompt).toContain("张河湾电厂");
    expect(metricPrompt).toContain("有功出力");

    const pathPrompt = buildDrillPrompt(base, {
      kind: "query_path",
      from: base.nodes.get("obj-u1")!,
      to: base.nodes.get("m-p")!,
      path: path!,
    });
    expect(pathPrompt).toContain("1#机组");
    expect(pathPrompt).toContain("有功出力");

    const basketPrompt = buildDrillPrompt(base, {
      kind: "basket",
      basketNodes: [base.nodes.get("obj-p1")!, base.nodes.get("obj-u1")!],
    });
    expect(basketPrompt).toContain("张河湾电厂");
    expect(basketPrompt).toContain("1#机组");
  });

  it("unifies table-keyed and code-keyed national-bus object_types and attaches objects and metrics", () => {
    const graph: RawMapGraph = {
      nodes: [
        {
          id: "ot-table",
          kind: "object_type",
          label: "电网",
          identity: ["catalog", "SG_CON_PWRGRID_B"],
          source_table: "SG_CON_PWRGRID_B",
        },
        {
          id: "ot-code",
          kind: "object_type",
          label: "0101",
          identity: ["catalog", "0101"],
          source_table: "SG_CON_PWRGRID_B",
        },
        {
          id: "obj-bj",
          kind: "object",
          label: "北京电网",
          type_label: "电网",
          identity: ["catalog", "0101", "0101110000"],
        },
        {
          id: "met-p",
          kind: "metric",
          label: "电网总负荷",
          identity: ["catalog", "0101", "00002001"],
          source_table: "SG_CON_PWRGRID_B",
        },
      ],
      edges: [],
    };

    const base = buildMindMapIndex(graph);
    expect(base.childrenMap.get("hub:objects")).toEqual(["ot-table"]);
    expect(base.nodes.get("ot-table")?.label).toBe("电网");
    expect(base.nodes.get("ot-table")?.exploredCount).toBe(1);
    expect(base.childrenMap.get("ot-table")).toEqual(["obj-bj"]);
    expect(base.metricGroupToObjectType.get("group:metric:0101")).toBe("ot-table");
  });
})
