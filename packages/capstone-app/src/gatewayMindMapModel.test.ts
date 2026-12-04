import { describe, expect, it } from "vitest";
import {
  type RawMapGraph,
  buildMindMapIndex,
  computeFocusCamera,
  computeMindMapLayout,
  measureLabelUnits,
  searchMindMapNodes,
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
})
