import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import GatewayMap from "./GatewayMap";
import { resetGatewayMapScopesForTest } from "./gatewayMindMapModel";
import type { HttpThreadTransport } from "./threadHttpTransport";

afterEach(() => {
  cleanup();
  resetGatewayMapScopesForTest();
  sessionStorage.clear();
});
it("reads every page and exposes the receipt on a selected node", async () => {
  const source_receipt = {
    tool: "directory",
    tool_call_id: "receipt-one",
    observed_at: "2026-12-03",
  };
  const gatewayMapPage = vi
    .fn()
    .mockResolvedValueOnce({
      nodes: [
        {
          id: "one",
          label: "张河湾",
          kind: "object",
          identity: ["local", "plant", "one"],
          source_receipt,
        },
      ],
      edges: [],
      next_after: 1,
    })
    .mockResolvedValueOnce({ nodes: [], edges: [], next_after: null });
  render(
    <GatewayMap
      transport={{ gatewayMapPage } as unknown as HttpThreadTransport}
      thread="thr1"
      gateway="本机联调"
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: "业务对象目录" }));
  fireEvent.click(screen.getByRole("button", { name: "plant" }));
  fireEvent.click(screen.getByRole("button", { name: "张河湾" }));
  fireEvent.click(screen.getByText(/来源记录/));
  expect(screen.getByText(/receipt-one/)).toBeTruthy();
  expect(gatewayMapPage.mock.calls.map((call) => call.slice(0, 2))).toEqual([
    ["thr1", 0],
    ["thr1", 1],
  ]);
});
it("distinguishes an unavailable gateway from an empty catalog", async () => {
  render(
    <GatewayMap
      transport={
        {
          gatewayMapPage: vi.fn().mockRejectedValue(Error()),
        } as unknown as HttpThreadTransport
      }
      thread="thr1"
    />,
  );
  expect(await screen.findByText(/暂时无法读取/)).toBeTruthy();
  expect(screen.queryByText("尚未探索此网关")).toBeNull();
});

it("opens overflow filter and finds hidden items", async () => {
  const nodes = Array.from({ length: 8 }, (_, i) => ({
    id: `n${i}`,
    label: `对象${i}`,
    kind: "object",
    identity: ["src", "type", `${i}`],
  }));
  render(
    <GatewayMap
      transport={
        {
          gatewayMapPage: vi
            .fn()
            .mockResolvedValue({ nodes, edges: [], next_after: null }),
        } as unknown as HttpThreadTransport
      }
      thread="thr"
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: "业务对象目录" }));
  fireEvent.click(screen.getByRole("button", { name: "type" }));
  fireEvent.click(screen.getByRole("button", { name: "+2 更多…" }));
  fireEvent.change(screen.getByLabelText("筛选子项"), {
    target: { value: "对象7" },
  });
  fireEvent.click(screen.getByRole("button", { name: "定位子项 对象7" }));
  expect(screen.getByRole("heading", { name: "对象7" })).toBeTruthy();
});

it("folds branches and navigates between siblings with keyboard", async () => {
  const nodes = [0, 1].map((i) => ({
    id: `n${i}`,
    label: `对象${i}`,
    kind: "object",
    identity: ["src", "type", `${i}`],
  }));
  render(
    <GatewayMap
      transport={
        {
          gatewayMapPage: vi
            .fn()
            .mockResolvedValue({ nodes, edges: [], next_after: null }),
        } as unknown as HttpThreadTransport
      }
      thread="thr"
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: "业务对象目录" }));
  fireEvent.click(screen.getByRole("button", { name: "type" }));
  fireEvent.keyDown(screen.getByRole("button", { name: "对象0" }), {
    key: "ArrowDown",
  });
  expect(screen.getByRole("heading", { name: "对象1" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "折叠 type" }));
  expect(screen.queryByRole("button", { name: "对象0" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "展开 type" }));
  expect(screen.getByRole("button", { name: "对象0" })).toBeTruthy();
});
it("clears the previous partition before a failed read", async () => {
  const gatewayMapPage = vi
    .fn()
    .mockResolvedValueOnce({
      nodes: [
        {
          id: "secret",
          label: "旧分区对象",
          kind: "object",
          identity: ["src", "type", "id"],
        },
      ],
      edges: [],
      next_after: null,
    })
    .mockRejectedValue(Error("offline"));
  const transport = { gatewayMapPage } as unknown as HttpThreadTransport;
  const view = render(<GatewayMap transport={transport} thread="first" />);
  fireEvent.click(await screen.findByRole("button", { name: "业务对象目录" }));
  fireEvent.click(screen.getByRole("button", { name: "type" }));
  expect(screen.getByRole("button", { name: "旧分区对象" })).toBeTruthy();
  view.rerender(<GatewayMap transport={transport} thread="second" />);
  expect(await screen.findByText(/暂时无法读取/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "旧分区对象" })).toBeNull();
});
it("opens all jump links from the wing overflow", async () => {
  const nodes = [
    { id: "o", label: "对象", kind: "object", identity: ["src", "type", "o"] },
    ...Array.from({ length: 7 }, (_, i) => ({
      id: `m${i}`,
      label: `指标${i}`,
      kind: "metric",
      identity: ["src", "type", `${i}`],
    })),
  ];
  const edges = nodes
    .slice(1)
    .map((n) => ({
      id: `e${n.id}`,
      source: "o",
      target: n.id,
      relation: "catalog_metric",
    }));
  render(
    <GatewayMap
      transport={
        {
          gatewayMapPage: vi
            .fn()
            .mockResolvedValue({ nodes, edges, next_after: null }),
        } as unknown as HttpThreadTransport
      }
      thread="thr"
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: "业务对象目录" }));
  fireEvent.click(screen.getByRole("button", { name: "type" }));
  fireEvent.click(screen.getByRole("button", { name: "对象" }));
  fireEvent.click(screen.getByRole("button", { name: "+2 更多…" }));
  expect(screen.getByRole("button", { name: "指标6" })).toBeTruthy();
});

it("merges catalog object_type with live objects and renders humanized inspector without raw internal keys", async () => {
  const source_receipt = {
    tool: "data_gateway_discover_object_catalog",
    tool_call_id: "call-cat-1",
    observed_at: "2026-12-04T03:02:48Z",
    output_sha256: "abcdef0123456789",
  };
  const gatewayMapPage = vi.fn().mockResolvedValue({
    nodes: [
      {
        id: "cat-sub",
        label: "变电站",
        kind: "object_type",
        identity: ["catalog", "substation"],
        source_table: "SG_DATACENTER.SG_CON_SUBSTATION_B",
        description: "各级电压变电站台账",
        source_receipt,
      },
      {
        id: "st-1",
        label: "500kV千松坝站",
        kind: "object",
        identity: ["local-business-copy", "substation", "011201"],
        type_label: "变电站",
        attributes: { detail_tool: "get_business_object", 电压等级: "500kV" },
        source_receipt,
      },
      {
        id: "m-1",
        label: "有功功率",
        kind: "metric",
        identity: ["local-business-copy", "0112", "11032001"],
        unit: "MW",
        source_receipt,
      },
    ],
    edges: [
      {
        id: "e-1",
        source: "st-1",
        target: "m-1",
        relation: "catalog_metric",
        source_receipt,
      },
    ],
    next_after: null,
  });

  const { container } = render(
    <GatewayMap
      transport={{ gatewayMapPage } as unknown as HttpThreadTransport}
      thread="thr-cat"
      gateway="本机联调"
      gatewayInfo={{
        instanceName: "本机联调",
        dataSourceLabel: "SG_DATACENTER",
        environmentLabel: "local-dev",
        available: true,
      }}
    />,
  );

  fireEvent.click(await screen.findByRole("button", { name: "业务对象目录" }));
  // Only one merged 变电站 node exists
  const subNodes = screen.getAllByRole("button", { name: "变电站" });
  expect(subNodes).toHaveLength(1);
  fireEvent.click(subNodes[0]);

  const inspector = container.querySelector(".mm-inspector")!;
  expect(inspector).toBeTruthy();
  expect(inspector.textContent).toContain("业务对象类型");
  expect(inspector.textContent).toContain("SG_DATACENTER.SG_CON_SUBSTATION_B");
  expect(inspector.textContent).not.toContain("object_type");
  expect(inspector.textContent).not.toContain("local-business-copy / substation");

  // Select station and confirm detail_tool is filtered and metric jump works
  fireEvent.click(screen.getByRole("button", { name: "500kV千松坝站" }));
  expect(inspector.textContent).toContain("500kV");
  expect(inspector.textContent).not.toContain("detail_tool");

  // Left-aligned SVG node text (never textAnchor="middle" colliding with left icon)
  const titleEl = container.querySelector(".mm-node-title");
  expect(titleEl?.getAttribute("text-anchor")).toBe("start");

  // Click metric jump chip and verify semantic boundary notice
  fireEvent.click(screen.getByRole("button", { name: "有功功率" }));
  expect(inspector.textContent).toContain("目录指标定义 · 需指定时间窗查询确认实测序列");
  expect(inspector.textContent).toContain("MW");
});

it("supports zoom controls, breadcrumbs, and non-disruptive polling arrival banner", async () => {
  vi.useFakeTimers();
  try {
    const gatewayMapPage = vi
      .fn()
      .mockResolvedValueOnce({
        nodes: [
          { id: "n1", label: "站点甲", kind: "object", identity: ["src", "substation", "1"], type_label: "变电站" },
        ],
        edges: [],
        next_after: null,
      })
      .mockResolvedValueOnce({
        nodes: [
          { id: "n1", label: "站点甲", kind: "object", identity: ["src", "substation", "1"], type_label: "变电站" },
          { id: "n2", label: "站点乙", kind: "object", identity: ["src", "substation", "2"], type_label: "变电站" },
        ],
        edges: [],
        next_after: null,
      });

    render(
      <GatewayMap
        transport={{ gatewayMapPage } as unknown as HttpThreadTransport}
        thread="thr-poll"
        gateway="本机联调"
      />,
    );

    await act(async () => {
      await vi.advanceTimersByTimeAsync(10);
    });
    const beforeZoom = screen.getByLabelText("缩放比例").textContent;
    fireEvent.click(screen.getByRole("button", { name: "放大画布" }));
    expect(screen.getByLabelText("缩放比例").textContent).not.toBe(beforeZoom);
    fireEvent.click(screen.getByRole("button", { name: "居中聚焦当前节点" }));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(5050);
    });
    expect(screen.getByText(/发现 \+1 项新目录记录/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "点击定位" }));
    expect(screen.getByRole("heading", { name: "站点乙" })).toBeTruthy();
  } finally {
    vi.useRealTimers();
  }
});

it("uses solid hex strokes for single-child horizontal curves so no child node ever dangles", async () => {
  const gatewayMapPage = vi.fn().mockResolvedValue({
    nodes: [
      { id: "p-1", label: "张河湾", kind: "object", identity: ["local", "plant", "1"], type_label: "电厂" },
      { id: "m-1", label: "储能电站频率", kind: "metric", identity: ["local", "0111", "00001001"], unit: "Hz" },
    ],
    edges: [{ id: "e-1", source: "p-1", target: "m-1", relation: "catalog_metric" }],
    next_after: null,
  });
  const { container } = render(
    <GatewayMap
      transport={{ gatewayMapPage } as unknown as HttpThreadTransport}
      thread="thr-single-child"
      gateway="本机联调"
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: "量测指标目录" }));
  expect(screen.getByRole("button", { name: "电厂量测" })).toBeTruthy();
  const curves = [...container.querySelectorAll("path.mm-curve")];
  expect(curves.length).toBeGreaterThanOrEqual(3);
  for (const curve of curves) {
    const stroke = curve.getAttribute("stroke") ?? "";
    expect(stroke.startsWith("#")).toBe(true);
    expect(stroke).not.toContain("url(");
  }
});

it("isolates SVG defs IDs across hidden Activity instances to prevent ghosted rendering", async () => {
  const gatewayMapPage = vi.fn().mockResolvedValue({
    nodes: [
      { id: "ot-1", label: "变电站", kind: "object_type", identity: ["catalog", "substation"] },
    ],
    edges: [],
    next_after: null,
  });
  const transport = {
    workspaceName: "enterprise",
    gatewayMapPage,
  } as unknown as HttpThreadTransport;
  const info = { instanceId: "inst-1", instanceName: "本机联调", available: true };
  const { container } = render(
    <>
      <div style={{ display: "none" }} data-testid="hidden-session">
        <GatewayMap transport={transport} thread="thr-hidden" gateway="本机联调" gatewayInfo={info} />
      </div>
      <div data-testid="visible-session">
        <GatewayMap transport={transport} thread="thr-visible" gateway="本机联调" gatewayInfo={info} />
      </div>
    </>,
  );
  await screen.findAllByRole("button", { name: "本机联调" });
  const hiddenSvg = container.querySelector('[data-testid="hidden-session"] .mm-stage > svg')!;
  const visibleSvg = container.querySelector('[data-testid="visible-session"] .mm-stage > svg')!;
  const hiddenIds = new Set([...hiddenSvg.querySelectorAll("defs [id]")].map((el) => el.id));
  const visibleIds = new Set([...visibleSvg.querySelectorAll("defs [id]")].map((el) => el.id));
  expect(hiddenIds.size).toBeGreaterThanOrEqual(4);
  expect(visibleIds.size).toBe(hiddenIds.size);
  for (const id of visibleIds) {
    expect(hiddenIds.has(id)).toBe(false);
  }
  const visibleRefs = [...visibleSvg.querySelectorAll(".mm-node-body")].flatMap((el) =>
    [el.getAttribute("fill"), el.getAttribute("filter")]
      .filter((val): val is string => Boolean(val && val.startsWith("url(#")))
      .map((val) => val.slice(5, -1)),
  );
  expect(visibleRefs.length).toBeGreaterThan(0);
  for (const refId of visibleRefs) {
    expect(visibleIds.has(refId)).toBe(true);
    expect(hiddenIds.has(refId)).toBe(false);
  }
});

it("preserves expanded branches, focus, inspector, and camera zoom when switching sessions in the same gateway partition", async () => {
  const gatewayMapPage = vi.fn().mockResolvedValue({
    nodes: [
      { id: "ot-sub", label: "变电站", kind: "object_type", identity: ["catalog", "substation"] },
      { id: "st-1", label: "500kV千松坝站", kind: "object", identity: ["local", "substation", "1"], type_label: "变电站" },
    ],
    edges: [],
    next_after: null,
  });
  const transport = {
    workspaceName: "enterprise",
    gatewayMapPage,
  } as unknown as HttpThreadTransport;
  const info = { instanceId: "inst-shared", instanceName: "本机联调", available: true };

  const first = render(
    <GatewayMap transport={transport} thread="thr-session-a" gateway="本机联调" gatewayInfo={info} />,
  );
  fireEvent.click(await screen.findByRole("button", { name: "业务对象目录" }));
  fireEvent.click(screen.getByRole("button", { name: "变电站" }));
  fireEvent.click(screen.getByRole("button", { name: "500kV千松坝站" }));
  fireEvent.click(screen.getByRole("button", { name: "放大画布" }));
  const zoomedLabel = screen.getByLabelText("缩放比例").textContent;
  expect(screen.getByRole("heading", { name: "500kV千松坝站" })).toBeTruthy();

  first.unmount();

  // Mount session B initially without resolved gatewayInfo (transient switch state), then with full info
  const second = render(
    <GatewayMap transport={transport} thread="thr-session-b" />,
  );
  expect(screen.getByRole("heading", { name: "500kV千松坝站" })).toBeTruthy();
  expect(
    second.container.querySelector('.mm-node.selected[aria-label="500kV千松坝站"]'),
  ).toBeTruthy();
  expect(screen.getByLabelText("缩放比例").textContent).toBe(zoomedLabel);

  second.rerender(
    <GatewayMap transport={transport} thread="thr-session-b" gateway="本机联调" gatewayInfo={info} />,
  );
  expect(screen.getByRole("heading", { name: "500kV千松坝站" })).toBeTruthy();
  expect(screen.getByLabelText("缩放比例").textContent).toBe(zoomedLabel);
});

it("preserves user zoom and anchors clicked node instead of resetting scale", async () => {
  const gatewayMapPage = vi.fn().mockResolvedValue({
    nodes: [
      { id: "ot-sub", label: "变电站", kind: "object_type", identity: ["catalog", "substation"] },
      { id: "st-1", label: "500kV千松坝站", kind: "object", identity: ["local", "substation", "1"], type_label: "变电站" },
      { id: "st-2", label: "500kV白土窑站", kind: "object", identity: ["local", "substation", "2"], type_label: "变电站" },
    ],
    edges: [],
    next_after: null,
  });
  const { container } = render(
    <GatewayMap
      transport={{ gatewayMapPage } as unknown as HttpThreadTransport}
      thread="thr-zoom-anchor"
      gateway="本机联调"
    />,
  );
  await screen.findByRole("button", { name: "业务对象目录" });
  const parseCamera = () => {
    const tf = container.querySelector(".mm-camera")?.getAttribute("transform") ?? "";
    const match = tf.match(/translate\(([-\d.]+)\s+([-\d.]+)\)\s+scale\(([-\d.]+)\)/);
    return { tx: Number(match![1]), ty: Number(match![2]), scale: Number(match![3]) };
  };
  const parseNodePos = (label: string) => {
    const tf = container.querySelector(`.mm-node[aria-label="${label}"]`)?.getAttribute("transform") ?? "";
    const match = tf.match(/translate\(([-\d.]+)\s+([-\d.]+)\)/);
    return { x: Number(match![1]), y: Number(match![2]) };
  };

  fireEvent.click(screen.getByRole("button", { name: "放大画布" }));
  fireEvent.click(screen.getByRole("button", { name: "放大画布" }));
  const zoomedIn = screen.getByLabelText("缩放比例").textContent!;
  expect(Number.parseInt(zoomedIn, 10)).toBeGreaterThan(120);

  // Clicking root inside viewport preserves exact screen position and zoom
  const camBefore = parseCamera();
  const rootBefore = parseNodePos("本机联调");
  const screenBeforeX = camBefore.tx + rootBefore.x * camBefore.scale;
  const screenBeforeY = camBefore.ty + rootBefore.y * camBefore.scale;

  fireEvent.click(container.querySelector('.mm-node[aria-label="本机联调"]')!);
  expect(screen.getByLabelText("缩放比例").textContent).toBe(zoomedIn);
  const camAfter = parseCamera();
  const rootAfter = parseNodePos("本机联调");
  expect(camAfter.scale).toBeCloseTo(camBefore.scale, 3);
  expect(camAfter.tx + rootAfter.x * camAfter.scale).toBeCloseTo(screenBeforeX, 0);
  expect(camAfter.ty + rootAfter.y * camAfter.scale).toBeCloseTo(screenBeforeY, 0);

  // Expanding deeper nodes and closing inspector keep exact user zoom intact
  fireEvent.click(screen.getByRole("button", { name: "业务对象目录" }));
  expect(screen.getByLabelText("缩放比例").textContent).toBe(zoomedIn);
  fireEvent.click(screen.getByRole("button", { name: "变电站" }));
  expect(screen.getByLabelText("缩放比例").textContent).toBe(zoomedIn);
  fireEvent.click(screen.getByRole("button", { name: "500kV千松坝站" }));
  expect(screen.getByLabelText("缩放比例").textContent).toBe(zoomedIn);
  fireEvent.click(screen.getByRole("button", { name: "关闭详情" }));
  expect(screen.getByLabelText("缩放比例").textContent).toBe(zoomedIn);
});

it("lists multiple source receipts newest-first and jumps to owning session", async () => {
  const onOpenSession = vi.fn();
  const gatewayMapPage = vi.fn().mockResolvedValue({
    nodes: [
      {
        id: "st-multi",
        label: "500kV千松坝站",
        kind: "object",
        identity: ["local", "substation", "1"],
        type_label: "变电站",
        source_receipt: {
          tool: "data_gateway_get_business_object",
          tool_call_id: "call-new",
          observed_at: "2026-12-04T11:00:00Z",
          output_sha256: "b".repeat(64),
          thread_id: "thr-origin",
          attempt_id: "att-origin",
        },
        source_receipts: [
          {
            tool: "data_gateway_find_business_objects",
            tool_call_id: "call-old",
            observed_at: "2026-12-03T09:00:00Z",
            output_sha256: "a".repeat(64),
            thread_id: "thr-current",
            attempt_id: "att-current",
          },
          {
            tool: "data_gateway_get_business_object",
            tool_call_id: "call-new",
            observed_at: "2026-12-04T11:00:00Z",
            output_sha256: "b".repeat(64),
            thread_id: "thr-origin",
            attempt_id: "att-origin",
          },
        ],
      },
    ],
    edges: [],
    next_after: null,
  });
  const sessionTitles = new Map([["thr-origin", "千松坝专项分析"]]);
  render(
    <GatewayMap
      transport={{ gatewayMapPage } as unknown as HttpThreadTransport}
      thread="thr-current"
      gateway="本机联调"
      sessionTitles={sessionTitles}
      onOpenSession={onOpenSession}
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: "业务对象目录" }));
  fireEvent.click(screen.getByRole("button", { name: "变电站" }));
  fireEvent.click(screen.getByRole("button", { name: "500kV千松坝站" }));

  fireEvent.click(screen.getByText(/来源记录（2 条）/));
  expect(screen.getByText(/千松坝专项分析/)).toBeTruthy();
  expect(screen.getByText(/call-old/)).toBeTruthy();
  expect(screen.getByText(/call-new/)).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "打开来源会话" }));
  expect(onOpenSession).toHaveBeenCalledWith("thr-origin", "att-origin");

  fireEvent.click(screen.getByRole("button", { name: "定位本会话指令" }));
  expect(onOpenSession).toHaveBeenCalledWith("thr-current", "att-current");
});

it("preserves prior branch on additive expand, supports history back/forward, focuses current branch, and exposes non-session origin", async () => {
  const gatewayMapPage = vi.fn().mockResolvedValue({
    nodes: [
      {
        id: "obj-tx",
        label: "1# 变压器",
        kind: "object",
        identity: ["local", "transformer", "tx-1"],
        type_label: "变压器",
        source_receipt: {
          tool: "directory",
          tool_call_id: "dir-tx-1",
          observed_at: "2026-12-04T09:00:00Z",
        },
      },
      {
        id: "m-volt",
        label: "母线电压",
        kind: "metric",
        identity: ["local", "0101", "v1"],
        unit: "kV",
      },
    ],
    edges: [],
    next_after: null,
  });

  render(
    <GatewayMap
      transport={{ gatewayMapPage } as unknown as HttpThreadTransport}
      thread="thr-main"
      gateway="本机联调"
    />,
  );

  // Additive expand: expanding objects then metrics keeps both branches visible until 只留当前路径
  fireEvent.click(await screen.findByRole("button", { name: "业务对象目录" }));
  expect(screen.getByRole("button", { name: "变压器" })).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "量测指标目录" }));
  expect(screen.getByRole("button", { name: "变压器" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "0101" })).toBeTruthy();

  // Only keep current path collapses the earlier object sibling branch
  fireEvent.click(screen.getByRole("button", { name: "只留当前路径" }));
  expect(screen.queryByRole("button", { name: "变压器" })).toBeNull();
  expect(screen.getByRole("button", { name: "0101" })).toBeTruthy();

  // History back restores previous focus (业务对象目录) and Recent Trail records both
  const backBtn = screen.getByRole("button", { name: "后退" });
  expect(backBtn.hasAttribute("disabled")).toBe(false);
  fireEvent.click(backBtn);
  expect(
    screen
      .getAllByRole("button", { name: "业务对象目录" })
      .some((el) => el.classList.contains("is-current")),
  ).toBe(true);

  // Re-expand objects and check explicit non-session provenance on 1# 变压器
  fireEvent.click(screen.getByRole("button", { name: "变压器" }));
  fireEvent.click(screen.getByRole("button", { name: "1# 变压器" }));
  fireEvent.click(screen.getByText(/来源记录/));
  expect(screen.getByText(/非会话观测 \/ 公共目录（无所属会话）/)).toBeTruthy();
});

it("navigates metrics to objects, runs path finder & basket drafts, and switches lenses with zero implicit gateway calls", async () => {
  const onDraftPrompt = vi.fn();
  const gatewayMapPage = vi.fn().mockResolvedValue({
    nodes: [
      {
        id: "ot-plant",
        kind: "object_type",
        label: "电厂",
        identity: ["local", "plant"],
        source_table: "tb_plant",
      },
      {
        id: "mt-0111",
        kind: "metric_type",
        label: "电厂量测",
        identity: ["local", "0111"],
        source_table: "tb_plant",
      },
      {
        id: "obj-zhw",
        kind: "object",
        label: "张河湾",
        type_label: "电厂",
        identity: ["local", "plant", "zhw"],
        source_receipt: {
          tool: "data_gateway_get_business_object",
          tool_call_id: "call-zhw",
          observed_at: "2026-12-04T10:00:00Z",
          thread_id: "thr-1",
        },
      },
      {
        id: "m-out",
        kind: "metric",
        label: "有功出力",
        identity: ["local", "0111", "p_out"],
        unit: "MW",
      },
    ],
    edges: [],
    next_after: null,
  });

  render(
    <GatewayMap
      transport={{ gatewayMapPage } as unknown as HttpThreadTransport}
      thread="thr-1"
      gateway="本机联调"
      sessionTitles={new Map([["thr-1", "张河湾运行"]])}
      onDraftPrompt={onDraftPrompt}
    />,
  );

  // Drill into metric and compose object+metric prompt draft without invoking gateway
  fireEvent.click(await screen.findByRole("button", { name: "量测指标目录" }));
  fireEvent.click(screen.getByRole("button", { name: "电厂量测" }));
  fireEvent.click(screen.getByRole("button", { name: "有功出力" }));

  fireEvent.click(screen.getByRole("button", { name: "查 张河湾 的 有功出力" }));
  expect(onDraftPrompt).toHaveBeenCalledTimes(1);
  expect(onDraftPrompt.mock.calls[0][0]).toContain("张河湾");
  expect(onDraftPrompt.mock.calls[0][0]).toContain("有功出力");

  // Shortest relation path finder from 有功出力 -> 张河湾
  fireEvent.click(screen.getByText(/发现关系路径/));
  fireEvent.change(screen.getByLabelText("选择关系路径终点"), {
    target: { value: "obj-zhw" },
  });
  expect(screen.getByText(/2 跳可达/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "沿此路径生成查询草稿" }));
  expect(onDraftPrompt).toHaveBeenCalledTimes(2);

  // Basket draft & view lenses
  fireEvent.click(screen.getByRole("button", { name: "加入分析篮" }));
  fireEvent.click(screen.getByRole("button", { name: "带入对话分析" }));
  expect(onDraftPrompt).toHaveBeenCalledTimes(3);

  fireEvent.click(screen.getByRole("button", { name: "会话" }));
  expect(
    screen.getAllByRole("button", { name: "张河湾运行" }).length,
  ).toBeGreaterThanOrEqual(1);

  fireEvent.click(
    within(screen.getByRole("group", { name: "聚合视角" })).getByRole("button", {
      name: "透视",
    }),
  );
  expect(screen.getByText(/透视中心：/)).toBeTruthy();

  expect(gatewayMapPage).toHaveBeenCalledTimes(1);
});

it("retains entity accent bar on focused nodes and renders midpoint semantic pills on relation jump edges", async () => {
  const gatewayMapPage = vi.fn().mockResolvedValue({
    nodes: [
      {
        id: "ot-plant",
        kind: "object_type",
        label: "电厂",
        identity: ["local", "plant"],
        source_table: "tb_plant",
      },
      {
        id: "mt-0111",
        kind: "metric_type",
        label: "电厂量测",
        identity: ["local", "0111"],
        source_table: "tb_plant",
      },
      {
        id: "m-out",
        kind: "metric",
        label: "有功出力",
        identity: ["local", "0111", "p_out"],
        unit: "MW",
      },
    ],
    edges: [],
    next_after: null,
  });

  const { container } = render(
    <GatewayMap
      transport={{ gatewayMapPage } as unknown as HttpThreadTransport}
      thread="thr-1"
      gateway="本机联调"
    />,
  );

  fireEvent.click(await screen.findByRole("button", { name: "业务对象目录" }));
  fireEvent.click(screen.getByRole("button", { name: "电厂" }));

  const focusedNode = container.querySelector(".mm-node.selected");
  expect(focusedNode).toBeTruthy();
  expect(focusedNode?.querySelector(".mm-node-accent-bar")).toBeTruthy();

  const edgePills = container.querySelectorAll(".mm-edge-pill");
  expect(edgePills.length).toBeGreaterThanOrEqual(1);
});
