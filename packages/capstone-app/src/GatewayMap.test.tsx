import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import GatewayMap from "./GatewayMap";
import type { HttpThreadTransport } from "./threadHttpTransport";

afterEach(cleanup);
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
