import { describe, expect, it } from "vitest";
import {
  type RawMapGraph,
  buildMindMapIndex,
  computeMindMapLayout,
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
})
