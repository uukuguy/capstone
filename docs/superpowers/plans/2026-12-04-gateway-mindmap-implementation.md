# Gateway Mind-Map ("数据导图") Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the flat Ulam-spiral canvas in **数据导图** with a TheBrain-inspired collapsible Plex mind map rooted at **数据网关实例 → (`业务对象目录` + `量测指标目录`)**, featuring cubic Bézier curves, 3-port nodes, strict fan-out caps, orthogonal Jump arcs, and a responsive attribute Inspector drawer.

**Architecture:** The backend (`gateway_discovery_map.py`) extends `directory_facts()` to extract declared `object_types` schemas and bounded scalar attributes from admitted structured gateway results without hardcoding tool or domain names, and merges non-empty metadata in `GatewayMapStore.observe()`. On the frontend, a pure deterministic layout module (`gatewayMindMapModel.ts`) builds the two-dimension Plex tree, acyclic object hierarchy, `+N` overflow disclosures, and non-overlapping Jump Wing coordinates; `GatewayMapInspector.tsx` renders the responsive `@container`-adaptive Inspector drawer; and `GatewayMap.tsx` renders the 1:1 CSS-pixel SVG canvas with smooth camera focus, breadcrumbs, search, and keyboard navigation.

**Tech Stack:** Python 3.12 (`sqlite3`, `pytest`), TypeScript / React 18 (`lucide-react`, CSS `@container` queries, SVG cubic Bézier paths, Vitest + Testing Library), `tools/ci_scope.py`.

## Global Constraints

- Design specification: [2026-12-04-gateway-mindmap-design.md](../specs/2026-12-04-gateway-mindmap-design.md); visual prototype: [gateway-mindmap-prototype.html](../../design/gateway-mindmap-prototype.html).
- Never hardcode business tool names or domain type names (`电网`, `变电站`, `主变`, `线路`) in backend extraction or frontend routing; derive labels and structures purely from admitted gateway responses and connection metadata.
- Opening **数据导图** must never trigger a hidden first-hop gateway tool call.
- Maintain strict `(workspace, connection, instance)` isolation and backward compatibility with existing SQLite `map_item` rows and `GatewayMap` `gateway?: string` prop.
- Enforce `MAX_VISIBLE_CHILDREN = 6`, `MAX_VISIBLE_JUMPS = 5`, WCAG AA text contrast (`>= 4.5:1`), `>= 24×24px` pointer hit targets on Gates, pure SVG vector icons (no emojis), and `prefers-reduced-motion: reduce`.
- Keep all edits inside the scoped `gateway-map` CI gate on macOS; do not touch unrelated uncommitted files in the root repository checkout.

---

### Task 1: Backend Catalog Schema Extraction, Bounded Attributes & Merge-Upsert

**Files:**
- Modify: `packages/capstone-agent/src/capstone_agent/gateway_discovery_map.py`
- Test: `packages/capstone-agent/tests/test_gateway_discovery_map.py`

**Interfaces:**
- Consumes: Structured gateway tool response `content: dict` (`status in ('ok', 'partial')`, `data: dict`) and provenance receipt `{tool, tool_call_id, observed_at, output_sha256}`.
- Produces:
  - `directory_facts(content) -> {'nodes': list[dict], 'edges': list[dict]} | None` supporting node kinds `'object'`, `'metric'`, and `'object_type'`, edge relations including `'catalog_metric'` and `'type_relation'`, and optional bounded `attributes: dict[str, str | int | float | bool]`, `description: str`, `source_table: str`.
  - `GatewayMapStore.observe(workspace, binding, content, receipt)` merging non-empty metadata/attributes when updating an existing `(workspace, connection, instance, category, identity)` row instead of wiping earlier detail fields with a sparser search hit.

- [ ] **Step 1: Write failing tests for `object_types`, bounded `attributes`, and non-destructive merge-upsert**

Append to `packages/capstone-agent/tests/test_gateway_discovery_map.py`:

```python
def test_object_type_catalog_and_bounded_attributes():
    content = {
        'status': 'ok',
        'data': {
            'source_instance': 'src-1',
            'object_types': [
                {
                    'object_type': 'substation',
                    'label': '变电站',
                    'description': '各级电压变电站台账',
                    'source_table': 'SG_CON_SUBSTATION_B',
                    'relations': [
                        {'relation': 'grid', 'source_field': 'PG_ID', 'target_object_types': ['grid']},
                    ],
                },
                {'object_type': 'grid', 'label': '电网'},
            ],
            'object': {
                'object_ref': {'source_instance': 'src-1', 'object_type': 'substation', 'object_id': 'st-1'},
                'name': '500kV千松坝站',
                'object_type_label': '变电站',
                'attributes': {
                    'voltage_kv': 500,
                    'admin_province': '河北省',
                    'nested_ignored': {'a': 1},
                    'bad_ctrl': 'ok\x00bad',
                },
            },
        },
    }
    facts = directory_facts(content)
    assert facts is not None
    by_kind = {}
    for node in facts['nodes']:
        by_kind.setdefault(node['kind'], []).append(node)
    assert len(by_kind['object_type']) == 2
    sub_type = next(n for n in by_kind['object_type'] if n['identity'] == ['src-1', 'substation'])
    assert sub_type['label'] == '变电站'
    assert sub_type['source_table'] == 'SG_CON_SUBSTATION_B'
    assert any(e['relation'] == 'grid' and e.get('kind') == 'type_relation' and e.get('field') == 'PG_ID'
               for e in facts['edges'])
    st_node = by_kind['object'][0]
    assert st_node['attributes'] == {'voltage_kv': 500, 'admin_province': '河北省'}


def test_merge_upsert_preserves_rich_attributes_on_sparse_reobserve(tmp_path):
    store = GatewayMapStore(tmp_path / 'map.sqlite')
    binding = {'connection_id': 'c1', 'instance_id': 'i1'}
    rich = {
        'status': 'ok',
        'data': {
            'object': {
                'object_ref': {'source_instance': 'src-1', 'object_type': 'substation', 'object_id': 'st-1'},
                'name': '500kV千松坝站',
                'object_type_label': '变电站',
                'attributes': {'voltage_kv': 500, 'admin_province': '河北省'},
            }
        },
    }
    sparse = {
        'status': 'ok',
        'data': {
            'objects': [
                {
                    'object_ref': {'source_instance': 'src-1', 'object_type': 'substation', 'object_id': 'st-1'},
                    'name': '500kV千松坝站',
                }
            ]
        },
    }
    r1 = {'tool': 'get_obj', 'tool_call_id': 'c1', 'output_sha256': 'a' * 64, 'observed_at': '2026-12-04T01:00:00Z'}
    r2 = {'tool': 'find_obj', 'tool_call_id': 'c2', 'output_sha256': 'b' * 64, 'observed_at': '2026-12-04T02:00:00Z'}
    store.observe('ws', binding, rich, r1)
    store.observe('ws', binding, sparse, r2)
    page = store.page('ws', binding)
    assert len(page['nodes']) == 1
    node = page['nodes'][0]
    assert node['type_label'] == '变电站'
    assert node['attributes'] == {'voltage_kv': 500, 'admin_province': '河北省'}
    assert node['source_receipt'] == r2
```

- [ ] **Step 2: Run test to verify failure**

Run: `uv run --project packages/capstone-agent pytest -q packages/capstone-agent/tests/test_gateway_discovery_map.py`
Expected: FAIL (`KeyError: 'object_type'` and `KeyError: 'attributes'`).

- [ ] **Step 3: Implement `object_types` extraction, bounded scalar attributes, and merge-upsert**

Update `packages/capstone-agent/src/capstone_agent/gateway_discovery_map.py`:

```python
import hashlib
import json
import math

_RESERVED_ROW_KEYS = frozenset({
    'object_ref', 'name', 'object_type_label', 'relations', 'metrics',
    'source_evidence', 'attributes', 'properties', 'id', 'kind', 'identity',
    'source_receipt', 'measurement_id', 'measurement_object_type', 'unit',
})


def _text(value, limit=256):
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    if not 0 < len(stripped) <= limit or any(ord(ch) < 32 for ch in stripped):
        return None
    return stripped


def _scalar_attributes(*sources):
    result = {}
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key, value in source.items():
            if len(result) >= 12:
                return result
            clean_key = _text(key, 64)
            if not clean_key or clean_key in _RESERVED_ROW_KEYS or clean_key in result:
                continue
            if type(value) is bool:
                result[clean_key] = value
            elif type(value) in (int, float) and math.isfinite(value):
                result[clean_key] = value
            elif isinstance(value, str):
                clean_val = _text(value, 160)
                if clean_val is not None:
                    result[clean_key] = clean_val
    return result or None


def _merge_document(existing, incoming):
    merged = {**existing, **incoming}
    for field in ('type_label', 'unit', 'description', 'source_table'):
        if not incoming.get(field) and existing.get(field):
            merged[field] = existing[field]
    old_attrs = existing.get('attributes') if isinstance(existing.get('attributes'), dict) else {}
    new_attrs = incoming.get('attributes') if isinstance(incoming.get('attributes'), dict) else {}
    if old_attrs or new_attrs:
        combined = {**old_attrs, **new_attrs}
        merged['attributes'] = dict(list(combined.items())[:12])
    return merged
```

Inside `directory_facts(content)`:
- Allow `node()` to preserve `attributes` dict alongside text metadata (`if k == 'attributes' and isinstance(v, dict) and v`).
- In `obj(row)`, pass `attributes=_scalar_attributes(row.get('attributes'), row.get('properties'), row)`.
- Extract `rows('object_types')` when `source_instance = _text(data.get('source_instance')) or (nodes[origin]['identity'][0] if origin else None) or 'catalog'`:
  - For each dict `entry`, read `otype = _text(entry.get('object_type') or entry.get('type') or entry.get('id'))` and `label = _text(entry.get('label') or entry.get('name') or otype)`.
  - Emit `node('object_type', [source_instance, otype], label, description=entry.get('description'), source_table=entry.get('source_table') or entry.get('table'))`.
  - After all `object_types` are indexed, for each entry's `relations` list emit `edge(src_key, tgt_key, rel_name, kind='type_relation', field=rel.get('source_field') or rel.get('field'))` whenever target type is in the same catalog.
- In `GatewayMapStore.observe()`: before upserting each item, query existing `(document, observed_at)` for `(workspace, connection, instance, category, identity)`. If `observed_at` is newer than stored `observed_at`, store `_merge_document(existing_doc, new_doc)` with updated `observed_at`; if not present, insert directly.

- [ ] **Step 4: Run backend tests and Pyright**

Run:
- `uv run --project packages/capstone-agent pytest -q packages/capstone-agent/tests/test_gateway_discovery_map.py packages/capstone-agent/tests/test_grid_source_http.py`
- `uv run --project packages/capstone-agent pyright packages/capstone-agent/src/capstone_agent/gateway_discovery_map.py`
Expected: All tests PASS, Pyright `0 errors, 0 warnings`.

- [ ] **Step 5: Commit Task 1**

```bash
git add packages/capstone-agent/src/capstone_agent/gateway_discovery_map.py packages/capstone-agent/tests/test_gateway_discovery_map.py
git commit -m "feat(gateway-map): extract object type catalog and merge bounded attributes"
```

---

### Task 2: Pure Mind-Map Plex Model & Deterministic Tidy Layout Engine

**Files:**
- Create: `packages/capstone-app/src/gatewayMindMapModel.ts`
- Test: `packages/capstone-app/src/gatewayMindMapModel.test.ts`

**Interfaces:**
- Consumes:
  - Raw API graph `{ nodes: RawMapNode[]; edges: RawMapEdge[] }` from `GET /api/v1/threads/{thread_id}/gateway-map`.
  - Optional `GatewayRootInfo { instanceName?: string; instanceId?: string; dataSourceLabel?: string; environmentLabel?: string; available?: boolean; endpoint?: string }`.
  - View state `{ focusedId: string; manualCollapsed: ReadonlySet<string>; manualExpanded: ReadonlySet<string> }`.
- Produces:
  - Constants: `MAX_VISIBLE_CHILDREN = 6`, `MAX_VISIBLE_JUMPS = 5`.
  - `buildMindMapIndex(graph, gatewayInfo) -> MindMapIndex` (root `'root:gateway'`, hubs `'hub:objects'` & `'hub:metrics'`, auto-merged object types & metric categories, acyclic object hierarchy with cycle guard, bidirectional Jump index, global search list).
  - `computeMindMapLayout(index, viewState) -> MindMapLayout` returning `{ placedNodes, placedMap, hierarchyEdges, jumpEdges, jumpGroupLabels, focusChain }` with guaranteed zero bounding-box overlap and cubic Bézier path strings.
  - `searchMindMapNodes(index, query) -> MindMapNode[]`.

- [ ] **Step 1: Write failing unit tests covering hierarchy, cycle safety, `+N` folding, Jump Wing non-overlap, and search**

Create `packages/capstone-app/src/gatewayMindMapModel.test.ts`:

```ts
import {describe, expect, it} from 'vitest'
import {
  MAX_VISIBLE_CHILDREN,
  buildMindMapIndex,
  computeMindMapLayout,
  searchMindMapNodes,
  type RawMapGraph,
} from './gatewayMindMapModel'

const receipt = {tool: 'get_business_object', tool_call_id: 'c1', observed_at: '2026-12-04T01:00:00Z'}

function overlaps(a: {x: number; y: number; w: number; h: number}, b: {x: number; y: number; w: number; h: number}) {
  return !(a.x + a.w / 2 <= b.x - b.w / 2 || b.x + b.w / 2 <= a.x - a.w / 2
    || a.y + a.h / 2 <= b.y - b.h / 2 || b.y + b.h / 2 <= a.y - a.h / 2)
}

describe('gatewayMindMapModel', () => {
  it('organizes root -> two hubs -> object types & metric groups and caps fan-out at 6 + overflow', () => {
    const stations = Array.from({length: 21}, (_, i) => ({
      id: `st-${i}`,
      kind: 'object',
      label: i === 0 ? '500kV千松坝站' : `青山变电站-${i}`,
      identity: ['src', 'substation', `s-${i}`],
      type_label: '变电站',
      source_receipt: receipt,
    }))
    const graph: RawMapGraph = {
      nodes: [
        ...stations,
        {id: 'm-1', kind: 'metric', label: '有功功率', identity: ['src', 'substation', '11032001'], unit: 'MW', source_receipt: receipt},
      ],
      edges: [
        {id: 'e-1', source: 'st-0', target: 'm-1', relation: 'catalog_metric', source_receipt: receipt},
      ],
    }
    const index = buildMindMapIndex(graph, {instanceName: '本机联调', available: true})
    expect(index.childrenMap.get('root:gateway')).toEqual(['hub:objects', 'hub:metrics'])

    const subTypeId = index.childrenMap.get('hub:objects')![0]
    const layout = computeMindMapLayout(index, {
      focusedId: subTypeId,
      manualCollapsed: new Set(),
      manualExpanded: new Set(['root:gateway', 'hub:objects']),
    })
    const subPlaced = layout.placedMap.get(subTypeId)!
    expect(subPlaced.children.length).toBe(MAX_VISIBLE_CHILDREN + 1)
    expect(subPlaced.children[MAX_VISIBLE_CHILDREN].node.kind).toBe('overflow')
    expect(subPlaced.children[MAX_VISIBLE_CHILDREN].node.overflowCount).toBe(15)

    // Verify zero pairwise node overlaps when focusing st-0 with Jump metric arc
    const focusedLayout = computeMindMapLayout(index, {
      focusedId: 'st-0',
      manualCollapsed: new Set(),
      manualExpanded: new Set(['root:gateway', 'hub:objects']),
    })
    expect(focusedLayout.jumpEdges.length).toBe(1)
    for (let i = 0; i < focusedLayout.placedNodes.length; i++) {
      for (let j = i + 1; j < focusedLayout.placedNodes.length; j++) {
        expect(overlaps(focusedLayout.placedNodes[i], focusedLayout.placedNodes[j])).toBe(false)
      }
    }

    // Search finds items even inside collapsed +15 overflow
    expect(searchMindMapNodes(index, '青山变电站-19').map((n) => n.id)).toContain('st-19')
  })

  it('guards against cyclic parent relations without infinite loops', () => {
    const graph: RawMapGraph = {
      nodes: [
        {id: 'g-1', kind: 'object', label: 'A电网', identity: ['src', 'grid', '1'], type_label: '电网', source_receipt: receipt},
        {id: 'g-2', kind: 'object', label: 'B电网', identity: ['src', 'grid', '2'], type_label: '电网', source_receipt: receipt},
      ],
      edges: [
        {id: 'c-1', source: 'g-1', target: 'g-2', relation: 'parent_grid', source_receipt: receipt},
        {id: 'c-2', source: 'g-2', target: 'g-1', relation: 'parent_grid', source_receipt: receipt},
      ],
    }
    const index = buildMindMapIndex(graph, {instanceName: '本机联调'})
    const layout = computeMindMapLayout(index, {
      focusedId: 'g-1',
      manualCollapsed: new Set(),
      manualExpanded: new Set(['root:gateway', 'hub:objects']),
    })
    expect(layout.placedMap.has('g-1')).toBe(true)
  })
})
```

- [ ] **Step 2: Run test to verify failure**

Run: `npm test --prefix packages/capstone-app -- src/gatewayMindMapModel.test.ts`
Expected: FAIL (`Cannot find module './gatewayMindMapModel'`).

- [ ] **Step 3: Implement `packages/capstone-app/src/gatewayMindMapModel.ts`**

Implement the exact pure TypeScript index builder, acyclic hierarchy resolver (same-type parent relations build tree edges with ancestor cycle guard; cross-type relations and `catalog_metric` edges register bidirectional Jump links), CJK-aware `computeNodeSize`, `MAX_VISIBLE_CHILDREN = 6` + `overflow` disclosure node, `MAX_VISIBLE_JUMPS = 5` right-offset Jump Wing layout, and cubic Bézier path generators matching the verified prototype `docs/design/gateway-mindmap-prototype.html`.

- [ ] **Step 4: Run Vitest unit tests**

Run: `npm test --prefix packages/capstone-app -- src/gatewayMindMapModel.test.ts`
Expected: PASS (`2 passed`).

- [ ] **Step 5: Commit Task 2**

```bash
git add packages/capstone-app/src/gatewayMindMapModel.ts packages/capstone-app/src/gatewayMindMapModel.test.ts
git commit -m "feat(gateway-map): add deterministic Plex mind-map model and layout engine"
```

---

### Task 3: Responsive Attribute Inspector & Editorial CSS Styling

**Files:**
- Create: `packages/capstone-app/src/GatewayMapInspector.tsx`
- Modify: `packages/capstone-app/src/gatewayMap.css`

**Interfaces:**
- Consumes: `MindMapIndex`, `focusedId: string`, `open: boolean`, `autoFocusFilter: boolean`, `onClose: () => void`, `onJumpTo: (id: string) => void`.
- Produces: `<GatewayMapInspector />` rendering the 4-section Inspector (Identity header, 5 node-kind business attribute grids + metric semantic boundary notice, inline `+N` filterable list + quick-jump chips, collapsible `<details>` provenance receipt) styled via `@container gateway-map (min-width: 880px)` in `gatewayMap.css`.

- [ ] **Step 1: Create `packages/capstone-app/src/GatewayMapInspector.tsx`**

Implement `<GatewayMapInspector />` using `lucide-react` icons (`X`, `ArrowUp`, `Search`) with accessible labels, localized Chinese copy, clean key-value formatting for `root` / `hub` / `object_type` / `object` / `metric_group` / `metric`, live filter input when `allChildren.length > MAX_VISIBLE_CHILDREN`, clickable Jump chips, and `<details className="mm-receipt">` displaying `tool`, `tool_call_id`, `observed_at`, `output_sha256`, and relation `table`/`field`.

- [ ] **Step 2: Replace `packages/capstone-app/src/gatewayMap.css` with the verified editorial design tokens & container queries**

Port the verified CSS system from `docs/design/gateway-mindmap-prototype.html` into `packages/capstone-app/src/gatewayMap.css`:
- `.gateway-map { container-type: inline-size; container-name: gateway-map; ... }`
- Narrow floating frosted-ivory Inspector card (`< 880px`) and wide right-docked `320px` rail (`@container gateway-map (min-width: 880px)`)
- Responsive 2-row → 1-row topbar (`@container gateway-map (min-width: 760px)`)
- Warm archival canvas `#f6f5ef` with radial glow & 20px micro-dot pattern
- Smooth `260ms cubic-bezier(0.22, 1, 0.36, 1)` transitions with `@media (prefers-reduced-motion: reduce)` disable rule.

- [ ] **Step 3: Type-check frontend package**

Run: `npm run typecheck --prefix packages/capstone-app` (or `npx --prefix packages/capstone-app tsc --noEmit`)
Expected: `0` TypeScript errors.

- [ ] **Step 4: Commit Task 3**

```bash
git add packages/capstone-app/src/GatewayMapInspector.tsx packages/capstone-app/src/gatewayMap.css
git commit -m "feat(gateway-map): add responsive attribute inspector and editorial mind-map styles"
```

---

### Task 4: Interactive Mind-Map Canvas (`GatewayMap.tsx`) & Workspace Adapter Wiring

**Files:**
- Modify: `packages/capstone-app/src/GatewayMap.tsx`
- Modify: `packages/capstone-app/src/ThreadWorkAdapter.tsx`
- Modify: `packages/capstone-app/src/GatewayMap.test.tsx`

**Interfaces:**
- Consumes: `HttpThreadTransport.gatewayMapPage(thread, after, signal)`, `buildMindMapIndex`, `computeMindMapLayout`, `searchMindMapNodes`, `<GatewayMapInspector />`.
- Produces: `<GatewayMap transport={transport} thread={currentId} gateway={selectedGateway?.instance_name} gatewayInfo={selectedGateway} />` (keeping `gateway?: string` fully backward-compatible for existing tests and callers).

- [ ] **Step 1: Expand `packages/capstone-app/src/GatewayMap.test.tsx` with failing tests for mind-map navigation, folding, Jump arcs, Inspector details, and polling resilience**

Add tests verifying:
1. Paginated polling (`after=0` → `after=1`) renders Root (`本机联调`) → `业务对象目录` & `量测指标目录` without flat spiral overlap.
2. Clicking an object type expands up to 6 items + `+N 更多…`; clicking `+N 更多…` opens Inspector filter.
3. Clicking an object with a `catalog_metric` edge opens its Jump arc and shows the metric unit + `"目录指标定义"` boundary note and collapsible provenance receipt (`tool_call_id`).
4. Empty partition renders `数据网关实例 → 业务对象目录` with non-error status `"尚未探索此网关"`, and fetch error displays retry status `"暂时无法读取网关全景，正在重试。"`.
5. Background poll discovering a new node shows non-disruptive arrival pill (`点击定位`) without clobbering manual pan state.

- [ ] **Step 2: Run Vitest to verify new tests fail against legacy `GatewayMap.tsx`**

Run: `npm test --prefix packages/capstone-app -- src/GatewayMap.test.tsx`
Expected: FAIL on new mind-map assertions.

- [ ] **Step 3: Implement redesigned `packages/capstone-app/src/GatewayMap.tsx` and wire `gatewayInfo` in `ThreadWorkAdapter.tsx`**

- In `GatewayMap.tsx`:
  - Keep existing `readGraph()` paginated cursor polling (5-second interval, abort cleanup on unmount/thread change).
  - Track previous node/edge ID set to surface non-disruptive top arrival pill when new items arrive during polling.
  - Attach `ResizeObserver` on `.mm-stage` (with graceful `540×680` fallback in JSDOM tests where `ResizeObserver` may report `0`) to drive 1:1 CSS-pixel SVG `viewBox`.
  - Render breadcrumb bar, global search box + dropdown, zoom/reset controls, cubic Bézier hierarchy S-curves, dashed Jump Wing arcs, 3-port capsule nodes, hover micro-tooltip, keyboard arrow navigation (`ArrowLeft`/`ArrowRight`/`ArrowUp`/`ArrowDown`/`Escape`), and `<GatewayMapInspector />`.
- In `ThreadWorkAdapter.tsx` line 1189: pass `gatewayInfo={selectedGateway}` alongside `gateway={selectedGateway?.instance_name}`.

- [ ] **Step 4: Run Vitest test suite for `GatewayMap` and `ThreadWorkExecution`**

Run: `npm test --prefix packages/capstone-app -- src/GatewayMap.test.tsx src/gatewayMindMapModel.test.ts src/threadHttpTransport.test.ts`
Expected: All tests PASS.

- [ ] **Step 5: Commit Task 4**

```bash
git add packages/capstone-app/src/GatewayMap.tsx packages/capstone-app/src/ThreadWorkAdapter.tsx packages/capstone-app/src/GatewayMap.test.tsx
git commit -m "feat(gateway-map): redesign canvas with TheBrain Plex focus and smooth curves"
```

---

### Task 5: Scoped CI Gate Update, Local-Dev Rebuild & End-to-End Browser Verification

**Files:**
- Modify: `tools/ci_scope.py:977-988`
- Modify: `.github/workflows/verify.yml:96-102`

**Interfaces:**
- Consumes: Modified and created `gateway-map` source/test files from Tasks 1–4.
- Produces: Scoped `gateway-map` macOS CI gate running both Python and Vitest tests cleanly without triggering heavy `product` CI.

- [ ] **Step 1: Register new frontend modules in `tools/ci_scope.py` and `.github/workflows/verify.yml`**

Add `'gatewayMindMapModel.ts'`, `'gatewayMindMapModel.test.ts'`, and `'GatewayMapInspector.tsx'` to `map_scope` in `tools/ci_scope.py:984-985`, and add `src/gatewayMindMapModel.test.ts` to the `gateway-map` Vitest invocation in `.github/workflows/verify.yml:101`.

- [ ] **Step 2: Run full focused local verification**

Run:
- `python3 tools/ci_scope.py --base origin/dev --head HEAD --target dev` → Expected: `gateway-map`
- `python3 tools/ci_scope.py --base origin/dev --head HEAD --check-docs` → Expected: `Changed Markdown file links passed`
- `uv run --project packages/capstone-agent pytest -q packages/capstone-agent/tests/test_gateway_discovery_map.py packages/capstone-agent/tests/test_grid_source_http.py` → Expected: PASS
- `npm test --prefix packages/capstone-app -- src/GatewayMap.test.tsx src/gatewayMindMapModel.test.ts src/threadHttpTransport.test.ts` → Expected: PASS
- `npm run build --prefix packages/capstone-app` → Expected: clean Vite production bundle, `0` errors
- `git diff --check` → Expected: exit `0`, zero warnings

- [ ] **Step 3: Commit Task 5, push PR to `dev`, rebuild `local-dev`, and verify live Session A → Session B**

- Commit CI scope updates on `feat/gateway-mindmap-20261204`, open PR targeting `dev`, and wait for lightweight macOS `gateway-map` CI check to pass.
- After merging to `dev`, sync worktree/root cleanly (preserving unrelated uncommitted files), run `make capstone-local-rebuild`, and reuse an existing Capstone tab on `http://127.0.0.1:5174/` to verify:
  1. Existing 72-item `local-dev` SQLite partition opens cleanly as `本机联调 → 业务对象目录 / 量测指标目录`, folding 21 `青山*` substations into `6 + 15 更多`.
  2. Clicking `张河湾` or `500kV千松坝站` reveals Jump metric arcs & Inspector attributes without obscuring the focused node.
  3. Sending a new directory query in Session A triggers the non-disruptive arrival banner in Session B on the same gateway partition, and clicking `点击定位` smoothly focuses the newly discovered node and verifies its provenance receipt.
