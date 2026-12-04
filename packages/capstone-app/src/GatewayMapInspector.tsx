import { X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import {
  collectNodeReceipts,
  MAX_VISIBLE_CHILDREN,
  type MindMapIndex,
  type MindMapNode,
} from "./gatewayMindMapModel";

const HIDDEN_ATTR_KEYS = new Set([
  "detail_tool",
  "find_tool",
  "exploration",
  "queryable",
  "reason",
  "direct_relations",
  "direct_relation_types",
  "relationship_edges",
  "source_table",
  "table",
  "description",
  "summary",
  "label",
  "object_type",
  "type",
  "matched_by",
  "candidate",
]);

function filterDisplayAttributes(
  raw: Record<string, unknown> | undefined,
): [string, unknown][] {
  if (!raw || typeof raw !== "object") return [];
  return Object.entries(raw).filter(
    ([k, v]) =>
      v !== null &&
      v !== undefined &&
      !HIDDEN_ATTR_KEYS.has(k) &&
      !k.endsWith("_tool") &&
      !k.endsWith("_ref"),
  );
}

function kindKicker(node: MindMapNode): { label: string; cls: string } {
  switch (node.kind) {
    case "root":
      return { label: "数据网关实例", cls: "is-root" };
    case "hub":
      return node.dimension === "metric"
        ? { label: "测量维度目录", cls: "is-metric" }
        : { label: "实体维度目录", cls: "" };
    case "object_type":
      return { label: "业务对象类型", cls: "" };
    case "object":
      return { label: node.type_label || "业务对象", cls: "" };
    case "metric_group":
      return { label: "量测指标分类", cls: "is-metric" };
    case "metric":
      return { label: "量测指标定义", cls: "is-metric" };
    default:
      return { label: "目录节点", cls: "" };
  }
}

function formatReceiptTime(raw: unknown): string {
  const value = String(raw ?? "").trim();
  if (!value) return "";
  const match = value.match(/T(\d{2}:\d{2}:\d{2})/);
  return match ? match[1] : value;
}

function shortToolName(raw: unknown): string {
  const value = String(raw ?? "").trim();
  return value.startsWith("data_gateway_")
    ? value.slice("data_gateway_".length)
    : value;
}

export default function GatewayMapInspector({
  index,
  focusedId,
  open,
  autoFocusFilter,
  currentThreadId,
  sessionTitles,
  onOpenSession,
  onClose,
  onJumpTo,
}: {
  index: MindMapIndex;
  focusedId: string;
  open: boolean;
  autoFocusFilter: boolean;
  currentThreadId?: string;
  sessionTitles?: ReadonlyMap<string, string>;
  onOpenSession?: (threadId: string, attemptId?: string) => void;
  onClose: () => void;
  onJumpTo: (id: string) => void;
}) {
  const [filter, setFilter] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setFilter("");
    if (autoFocusFilter && open) {
      inputRef.current?.focus();
    }
  }, [focusedId, autoFocusFilter, open]);

  const node = index.nodes.get(focusedId);
  if (!open || !node) return null;

  const kicker = kindKicker(node);
  const children = (index.childrenMap.get(focusedId) ?? [])
    .map((id) => index.nodes.get(id))
    .filter((item): item is MindMapNode => item !== undefined);
  const filteredChildren = filter.trim()
    ? children.filter((c) => {
        const q = filter.trim().toLocaleLowerCase();
        return (
          c.label.toLocaleLowerCase().includes(q) ||
          (c.code ?? "").toLocaleLowerCase().includes(q) ||
          (c.badge ?? "").toLocaleLowerCase().includes(q)
        );
      })
    : children;

  const parentId = index.parentMap.get(focusedId);
  const parentNode = parentId ? index.nodes.get(parentId) : undefined;
  const jumps = index.jumpsMap.get(focusedId) ?? [];
  const receipts = collectNodeReceipts(node);
  const cleanAttrs = filterDisplayAttributes(node.attributes);

  const relationEvidence = jumps
    .filter(({ edge }) => edge.table || edge.field)
    .map(({ edge }) =>
      [edge.table, edge.field].filter(Boolean).join(" · "),
    );
  const uniqueEvidence = [...new Set(relationEvidence)];

  return (
    <aside className="mm-inspector" aria-label="节点详情">
      <div className="mm-insp-head">
        <div className="mm-insp-title-block">
          <div className={`mm-insp-kicker ${kicker.cls}`}>
            <span>{kicker.label}</span>
            {node.code && <code>{node.code}</code>}
          </div>
          <h2>{node.label}</h2>
        </div>
        <button
          type="button"
          className="mm-insp-close"
          onClick={onClose}
          aria-label="关闭详情"
          title="收起属性面板"
        >
          <X size={15} aria-hidden="true" />
        </button>
      </div>

      <div className="mm-insp-body">
        {node.kind === "root" && (
          <dl className="mm-kv-grid">
            {index.gatewayInfo.available !== undefined && (
              <div className="mm-kv">
                <dt>连接状态</dt>
                <dd>{index.gatewayInfo.available ? "在线可用" : "离线"}</dd>
              </div>
            )}
            {index.gatewayInfo.environmentLabel && (
              <div className="mm-kv">
                <dt>运行环境</dt>
                <dd>{index.gatewayInfo.environmentLabel}</dd>
              </div>
            )}
            {index.gatewayInfo.dataSourceLabel && (
              <div className="mm-kv is-wide">
                <dt>数据源标识</dt>
                <dd>{index.gatewayInfo.dataSourceLabel}</dd>
              </div>
            )}
            <div className="mm-kv">
              <dt>对象类型</dt>
              <dd>
                {index.stats.objectTypeCount} 类（已探 {index.stats.objectCount}{" "}
                实例）
              </dd>
            </div>
            <div className="mm-kv">
              <dt>指标目录</dt>
              <dd>{index.stats.metricCount} 项定义</dd>
            </div>
          </dl>
        )}

        {node.kind === "hub" && (
          <>
            {typeof node.description === "string" && (
              <p
                className={`mm-note-banner${node.dimension === "object" ? " is-schema" : ""}`}
              >
                {node.description}
              </p>
            )}
            <dl className="mm-kv-grid">
              <div className="mm-kv">
                <dt>下辖分类</dt>
                <dd>{children.length} 类</dd>
              </div>
              <div className="mm-kv">
                <dt>同屏展示策略</dt>
                <dd>上限 {MAX_VISIBLE_CHILDREN} 项 + 筛选</dd>
              </div>
            </dl>
          </>
        )}

        {node.kind === "object_type" && (
          <>
            <dl className="mm-kv-grid">
              {node.typeCode && (
                <div className="mm-kv">
                  <dt>类型编码</dt>
                  <dd className="is-mono">{node.typeCode}</dd>
                </div>
              )}
              <div className="mm-kv">
                <dt>已探索样本</dt>
                <dd>
                  {(node.exploredCount ?? 0) > 0
                    ? node.candidateCount
                      ? `${node.exploredCount} 个（确认 ${node.confirmedCount ?? 0} / 候选 ${node.candidateCount}）`
                      : `${node.exploredCount} 个`
                    : "0（仅目录定义）"}
                </dd>
              </div>
              {typeof node.source_table === "string" && (
                <div className="mm-kv is-wide">
                  <dt>目录源表</dt>
                  <dd className="is-mono">{node.source_table}</dd>
                </div>
              )}
            </dl>
            {typeof node.description === "string" ? (
              <p className="mm-note-banner is-schema">{node.description}</p>
            ) : (
              <p className="mm-note-banner is-schema">
                网关对象目录登记的实体/设备台账类型（非时序量测指标）。
              </p>
            )}
          </>
        )}

        {node.kind === "object" && (
          <>
            {(cleanAttrs.length > 0 || node.type_label || node.code) && (
              <dl className="mm-kv-grid">
                {node.type_label && (
                  <div className="mm-kv">
                    <dt>对象类型</dt>
                    <dd>{node.type_label}</dd>
                  </div>
                )}
                {node.code && (
                  <div className="mm-kv">
                    <dt>对象编码</dt>
                    <dd className="is-mono">{node.code}</dd>
                  </div>
                )}
                {cleanAttrs.map(([k, v], idx) => (
                  <div
                    key={k}
                    className={`mm-kv${cleanAttrs.length % 2 === 1 && idx === cleanAttrs.length - 1 ? " is-wide" : ""}`}
                  >
                    <dt>{k}</dt>
                    <dd>{String(v)}</dd>
                  </div>
                ))}
              </dl>
            )}
            {node.candidate && (
              <p className="mm-note-banner is-schema">
                目录模糊检索候选 · 点名查询对象详情后可补充完整属性与关系
              </p>
            )}
          </>
        )}

        {node.kind === "metric_group" && (
          <>
            {typeof node.description === "string" && (
              <p className="mm-note-banner">{node.description}</p>
            )}
            <dl className="mm-kv-grid">
              {node.code && (
                <div className="mm-kv">
                  <dt>分类编码</dt>
                  <dd className="is-mono">{node.code}</dd>
                </div>
              )}
              <div className="mm-kv">
                <dt>目录指标数</dt>
                <dd>{children.length} 项</dd>
              </div>
            </dl>
          </>
        )}

        {node.kind === "metric" && (
          <>
            <dl className="mm-kv-grid">
              {node.unit && (
                <div className="mm-kv">
                  <dt>计量单位</dt>
                  <dd className="is-mono">{node.unit}</dd>
                </div>
              )}
              {node.code && (
                <div className="mm-kv">
                  <dt>量测编码</dt>
                  <dd className="is-mono">{node.code}</dd>
                </div>
              )}
              {node.typeCode && (
                <div className="mm-kv is-wide">
                  <dt>适用对象分类</dt>
                  <dd className="is-mono">
                    {node.type_label
                      ? `${node.type_label} (${node.typeCode})`
                      : node.typeCode}
                  </dd>
                </div>
              )}
              {typeof node.description === "string" &&
                node.description !== node.label && (
                  <div className="mm-kv is-wide">
                    <dt>指标释义</dt>
                    <dd>{node.description}</dd>
                  </div>
                )}
              {cleanAttrs.map(([k, v]) => (
                <div key={k} className="mm-kv">
                  <dt>{k}</dt>
                  <dd>{String(v)}</dd>
                </div>
              ))}
            </dl>
            <p className="mm-note-banner">
              目录指标定义 · 需指定时间窗查询确认实测序列
            </p>
          </>
        )}

        {children.length > MAX_VISIBLE_CHILDREN && (
          <div className="mm-overflow-box">
            <div className="mm-section-label">
              <span>全部下属项筛选（画布限量 {MAX_VISIBLE_CHILDREN} 项）</span>
              <span>
                {filteredChildren.length} / {children.length}
              </span>
            </div>
            <input
              ref={inputRef}
              type="search"
              className="mm-overflow-input"
              aria-label="筛选子项"
              placeholder="输入关键字筛选子项…"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            />
            <div className="mm-overflow-list">
              {filteredChildren.length > 0 ? (
                filteredChildren.map((child) => (
                  <button
                    key={child.id}
                    type="button"
                    className="mm-overflow-row"
                    aria-label={`定位子项 ${child.label}`}
                    onClick={() => onJumpTo(child.id)}
                  >
                    <span>{child.label}</span>
                    <small>{child.badge || child.code || ""}</small>
                  </button>
                ))
              ) : (
                <div className="mm-overflow-empty">无匹配项</div>
              )}
            </div>
          </div>
        )}

        {children.length > 0 && children.length <= MAX_VISIBLE_CHILDREN && (
          <div>
            <div className="mm-section-label">
              <span>下属子项</span>
              <span>{children.length}</span>
            </div>
            <div className="mm-chip-list">
              {children.map((child) => (
                <button
                  key={child.id}
                  type="button"
                  className={`mm-jump-chip${child.dimension === "metric" ? " is-metric" : ""}`}
                  aria-label={`定位子项 ${child.label}`}
                  onClick={() => onJumpTo(child.id)}
                >
                  <span>{child.label}</span>
                  {child.badge && <small>{child.badge}</small>}
                </button>
              ))}
            </div>
          </div>
        )}

        {(parentNode || jumps.length > 0) && (
          <div>
            <div className="mm-section-label">
              <span>关联快跳（TheBrain Jump）</span>
              <span>{(parentNode ? 1 : 0) + jumps.length}</span>
            </div>
            <div className="mm-chip-list">
              {parentNode && (
                <button
                  type="button"
                  className="mm-jump-chip"
                  onClick={() => onJumpTo(parentNode.id)}
                >
                  <span>↑ {parentNode.label}</span>
                </button>
              )}
              {jumps.map((j) => {
                const target = index.nodes.get(j.targetId);
                if (!target) return null;
                const cls = j.style === "metric" ? "is-metric" : "is-schema";
                return (
                  <button
                    key={`${j.edge.id}:${j.targetId}`}
                    type="button"
                    className={`mm-jump-chip ${cls}`}
                    aria-label={target.label}
                    onClick={() => onJumpTo(j.targetId)}
                  >
                    <span>{target.label}</span>
                    <small>{target.badge || j.relation}</small>
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {receipts.length > 0 && (
          <details className="mm-receipt">
            <summary>
              {receipts.length > 1
                ? `来源记录（${receipts.length} 条） · 最近 ${shortToolName(receipts[0].tool)}`
                : `来源记录 · ${shortToolName(receipts[0].tool)}`}
              {formatReceiptTime(receipts[0].observed_at)
                ? ` · ${formatReceiptTime(receipts[0].observed_at)}`
                : ""}
            </summary>
            {uniqueEvidence.length > 0 && (
              <div className="mm-receipt-evidence">
                <span>源表字段：</span>
                <code>{uniqueEvidence.join("；")}</code>
              </div>
            )}
            <div className="mm-receipt-list">
              {receipts.map((receipt, idx) => {
                const rThreadId =
                  typeof receipt.thread_id === "string"
                    ? receipt.thread_id
                    : undefined;
                const rAttemptId =
                  typeof receipt.attempt_id === "string"
                    ? receipt.attempt_id
                    : undefined;
                const isCurrent = Boolean(
                  rThreadId && currentThreadId && rThreadId === currentThreadId,
                );
                const resolvedTitle = rThreadId
                  ? sessionTitles?.get(rThreadId)
                  : undefined;
                const canJump = Boolean(
                  rThreadId && onOpenSession && (!isCurrent || rAttemptId),
                );
                return (
                  <div
                    key={`${receipt.tool ?? ""}:${receipt.tool_call_id ?? ""}:${receipt.observed_at ?? ""}:${idx}`}
                    className="mm-receipt-card"
                  >
                    <div className="mm-receipt-head">
                      <span className="mm-receipt-tag">
                        {receipts.length > 1
                          ? idx === 0
                            ? "最新"
                            : `#${idx + 1}`
                          : "回执"}
                      </span>
                      <strong>
                        {shortToolName(receipt.tool) || "网关调用"}
                      </strong>
                      {formatReceiptTime(receipt.observed_at) && (
                        <time dateTime={String(receipt.observed_at)}>
                          {formatReceiptTime(receipt.observed_at)}
                        </time>
                      )}
                      {canJump && rThreadId && (
                        <button
                          type="button"
                          className="mm-receipt-session-btn"
                          title={
                            resolvedTitle
                              ? `跳转到会话：${resolvedTitle}`
                              : `跳转到会话 ${rThreadId}`
                          }
                          onClick={() => onOpenSession!(rThreadId, rAttemptId)}
                        >
                          {isCurrent ? "定位本会话指令" : "打开来源会话"}
                        </button>
                      )}
                    </div>
                    <dl className="mm-receipt-dl">
                      {receipt.tool ? (
                        <>
                          <dt>工具名</dt>
                          <dd>{String(receipt.tool)}</dd>
                        </>
                      ) : null}
                      {rThreadId ? (
                        <>
                          <dt>所属会话</dt>
                          <dd>
                            {resolvedTitle
                              ? `${resolvedTitle} (${rThreadId})`
                              : isCurrent
                                ? `当前会话 (${rThreadId})`
                                : rThreadId}
                          </dd>
                        </>
                      ) : null}
                      {receipt.tool_call_id ? (
                        <>
                          <dt>调用编号</dt>
                          <dd>{String(receipt.tool_call_id)}</dd>
                        </>
                      ) : null}
                      {receipt.observed_at ? (
                        <>
                          <dt>观测时间</dt>
                          <dd>{String(receipt.observed_at)}</dd>
                        </>
                      ) : null}
                      {receipt.output_sha256 ? (
                        <>
                          <dt>回执哈希</dt>
                          <dd>{String(receipt.output_sha256)}</dd>
                        </>
                      ) : null}
                    </dl>
                  </div>
                );
              })}
            </div>
          </details>
        )}
      </div>
    </aside>
  );
}
