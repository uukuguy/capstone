import { useEffect, useRef, useState } from "react";
import { MAX_VISIBLE_CHILDREN, type MindMapIndex } from "./gatewayMindMapModel";

export default function GatewayMapInspector({
  index,
  focusedId,
  open,
  autoFocusFilter,
  onClose,
  onJumpTo,
}: {
  index: MindMapIndex;
  focusedId: string;
  open: boolean;
  autoFocusFilter: boolean;
  onClose: () => void;
  onJumpTo: (id: string) => void;
}) {
  const [filter, setFilter] = useState("");
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    setFilter("");
    if (autoFocusFilter) input.current?.focus();
  }, [focusedId, autoFocusFilter, open]);
  const node = index.nodes.get(focusedId);
  if (!open || !node) return null;
  const children = (index.childrenMap.get(focusedId) ?? [])
    .map((id) => index.nodes.get(id))
    .filter((n) => n !== undefined);
  const receipt = node.source_receipt;
  const attributes =
    node.attributes && typeof node.attributes === "object"
      ? (node.attributes as Record<string, unknown>)
      : undefined;
  return (
    <aside className="mm-inspector" aria-label="节点详情">
      <button onClick={onClose} aria-label="关闭详情">
        ×
      </button>
      <h2>{node.label}</h2>
      <p>{node.type_label ?? node.kind}</p>
      {(node.identity?.length ?? 0) > 0 && <p>{node.identity?.join(" / ")}</p>}
      {node.unit && <p>单位：{node.unit}</p>}
      {node.kind === "metric" && (
        <p>目录指标定义 · 需指定时间窗查询确认实测序列</p>
      )}
      {typeof node.description === "string" && <p>{node.description}</p>}
      {typeof node.source_table === "string" && (
        <p>来源表：{node.source_table}</p>
      )}
      {attributes && (
        <dl>
          {Object.entries(attributes).map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{String(v)}</dd>
            </div>
          ))}
        </dl>
      )}
      {children.length > 0 && (
        <section>
          <strong>子项 · {children.length}</strong>
          {children.length > MAX_VISIBLE_CHILDREN && <label>
            筛选子项{" "}
            <input
              ref={input}
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            />
          </label>}
          {children
            .filter((n) => n.label.toLowerCase().includes(filter.toLowerCase()))
            .map((n) => (
              <button key={n.id} aria-label={`定位子项 ${n.label}`} onClick={() => onJumpTo(n.id)}>
                {n.label}
              </button>
            ))}
        </section>
      )}
      {node.kind === "root" && (
        <dl>
          {Object.entries({
            数据源: index.gatewayInfo.dataSourceLabel,
            环境: index.gatewayInfo.environmentLabel,
            状态:
              index.gatewayInfo.available === undefined
                ? undefined
                : index.gatewayInfo.available
                  ? "在线"
                  : "离线",
          })
            .filter(([, v]) => v)
            .map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd>{String(v)}</dd>
              </div>
            ))}
        </dl>
      )}
      {index.parentMap.get(focusedId) && (
        <button onClick={() => onJumpTo(index.parentMap.get(focusedId)!)}>
          返回上级
        </button>
      )}
      {(index.jumpsMap.get(focusedId) ?? []).map((j) => (
        <button key={j.edge.id} aria-label={index.nodes.get(j.targetId)?.label} onClick={() => onJumpTo(j.targetId)}>
          {j.relation} · {index.nodes.get(j.targetId)?.label}
        </button>
      ))}
      {receipt && (
        <details className="mm-receipt">
          <summary>
            来源记录 · {String(receipt.tool ?? "")} ·{" "}
            {String(receipt.observed_at ?? "")}
          </summary>
          <p>
            {String(receipt.tool ?? "")} · {String(receipt.tool_call_id ?? "")}
          </p>
          <p>{String(receipt.observed_at ?? "")}</p>
          <p>{String(receipt.output_sha256 ?? "")}</p>
          {(index.jumpsMap.get(focusedId) ?? []).filter(({edge}) => edge.table || edge.field).map(({edge}) => (
            <p key={edge.id}>{[edge.table, edge.field].filter(Boolean).join(" · ")}</p>
          ))}
        </details>
      )}
    </aside>
  );
}
