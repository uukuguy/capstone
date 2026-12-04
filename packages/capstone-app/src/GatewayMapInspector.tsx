import { Bookmark, Crosshair, Layers, Route, Sparkles, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  buildDrillPrompt,
  collectNodeReceipts,
  MAX_VISIBLE_CHILDREN,
  type MindMapIndex,
  type MindMapNode,
  type RelationPathResult,
  type ViewLens,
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
    case "metric_unit_group":
      return { label: "计量单位分组", cls: "is-metric" };
    case "metric":
      return { label: "量测指标定义", cls: "is-metric" };
    case "session_group":
      return { label: "所属会话分组", cls: "" };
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
  baseIndex,
  focusedId,
  open,
  autoFocusFilter,
  currentThreadId,
  sessionTitles,
  lens = "catalog",
  isPinned = false,
  inBasket = false,
  pathTargetId,
  activePath,
  onTogglePin,
  onSetEgoCenter,
  onToggleBasket,
  onSelectPathTarget,
  onDraftPrompt,
  onOpenSession,
  onClose,
  onJumpTo,
}: {
  index: MindMapIndex;
  baseIndex?: MindMapIndex;
  focusedId: string;
  open: boolean;
  autoFocusFilter: boolean;
  currentThreadId?: string;
  sessionTitles?: ReadonlyMap<string, string>;
  lens?: ViewLens;
  isPinned?: boolean;
  inBasket?: boolean;
  pathTargetId?: string;
  activePath?: RelationPathResult | null;
  onTogglePin?: (id: string) => void;
  onSetEgoCenter?: (id: string) => void;
  onToggleBasket?: (id: string) => void;
  onSelectPathTarget?: (targetId: string) => void;
  onDraftPrompt?: (prompt: string) => void;
  onOpenSession?: (threadId: string, attemptId?: string) => void;
  onClose: () => void;
  onJumpTo: (id: string) => void;
}) {
  const [filter, setFilter] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const resolvedBaseIndex = baseIndex ?? index;

  useEffect(() => {
    setFilter("");
    if (autoFocusFilter && open) {
      inputRef.current?.focus();
    }
  }, [focusedId, autoFocusFilter, open]);

  const pathCandidates = useMemo(() => {
    const rank = (kind: string) =>
      kind === "object" ? 0 : kind === "object_type" ? 1 : 2;
    return [...resolvedBaseIndex.nodes.values()]
      .filter(
        (n) =>
          n.id !== focusedId &&
          (n.kind === "object" || n.kind === "object_type" || n.kind === "metric"),
      )
      .sort(
        (a, b) =>
          rank(a.kind) - rank(b.kind) ||
          a.label.localeCompare(b.label, "zh-Hans-CN"),
      )
      .slice(0, 80);
  }, [resolvedBaseIndex, focusedId]);

  const node = index.nodes.get(focusedId) ?? resolvedBaseIndex.nodes.get(focusedId);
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
  const applicableTypeId =
    node.kind === "metric"
      ? node.applicableObjectTypeId ??
        resolvedBaseIndex.metricGroupToObjectType.get(
          node.typeCode ? `group:metric:${node.typeCode}` : "",
        ) ??
        (node.typeCode &&
        resolvedBaseIndex.nodes.has(`group:object:${node.typeCode}`)
          ? `group:object:${node.typeCode}`
          : undefined)
      : undefined;
  const applicableTypeNode = applicableTypeId
    ? resolvedBaseIndex.nodes.get(applicableTypeId)
    : undefined;
  const applicableObjects = applicableTypeId
    ? (resolvedBaseIndex.objectTypeToObjects.get(applicableTypeId) ?? [])
        .map((id) => resolvedBaseIndex.nodes.get(id))
        .filter((item): item is MindMapNode => item !== undefined)
        .slice(0, 4)
    : [];
  const pathTargetNode = pathTargetId
    ? resolvedBaseIndex.nodes.get(pathTargetId)
    : undefined;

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
        <div className="mm-insp-actions">
          {onTogglePin && (
            <button
              type="button"
              className={`mm-insp-action-btn${isPinned ? " is-active" : ""}`}
              aria-pressed={isPinned}
              title={isPinned ? "取消钉选该节点" : "钉选节点到路径轨迹栏"}
              onClick={() => onTogglePin(node.id)}
            >
              <Bookmark size={13} aria-hidden="true" />
              <span>{isPinned ? "已钉选" : "钉选"}</span>
            </button>
          )}
          {onSetEgoCenter && node.kind !== "root" && (
            <button
              type="button"
              className={`mm-insp-action-btn${lens === "ego" ? " is-active" : ""}`}
              title="以当前节点为中心展开 1-2 跳关联透视"
              onClick={() => onSetEgoCenter(node.id)}
            >
              <Crosshair size={13} aria-hidden="true" />
              <span>透视</span>
            </button>
          )}
          {onToggleBasket &&
            (node.kind === "object" ||
              node.kind === "object_type" ||
              node.kind === "metric") && (
              <button
                type="button"
                className={`mm-insp-action-btn${inBasket ? " is-active" : ""}`}
                aria-pressed={inBasket}
                title="加入或移出多节点协同提问分析篮"
                onClick={() => onToggleBasket(node.id)}
              >
                <Layers size={13} aria-hidden="true" />
                <span>{inBasket ? "已在篮中" : "加入分析篮"}</span>
              </button>
            )}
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

        {node.kind === "metric_unit_group" && (
          <>
            <dl className="mm-kv-grid">
              {(node.unitKey || node.unit) && (
                <div className="mm-kv">
                  <dt>计量单位</dt>
                  <dd className="is-mono">{node.unitKey || node.unit}</dd>
                </div>
              )}
              <div className="mm-kv">
                <dt>组内指标数</dt>
                <dd>{children.length} 项</dd>
              </div>
            </dl>
            <p className="mm-note-banner">
              按计量单位自动聚合，便于在大量量测定义中快速定位同类指标。
            </p>
          </>
        )}

        {node.kind === "session_group" &&
          (() => {
            const rawTid = node.threadId ?? node.thread_id;
            const sessionThreadId =
              typeof rawTid === "string" && rawTid ? rawTid : undefined;
            return (
              <>
                <dl className="mm-kv-grid">
                  {sessionThreadId && (
                    <div className="mm-kv is-wide">
                      <dt>会话标识</dt>
                      <dd className="is-mono">{sessionThreadId}</dd>
                    </div>
                  )}
                  <div className="mm-kv">
                    <dt>涉及实体数</dt>
                    <dd>{children.length} 个</dd>
                  </div>
                </dl>
                {sessionThreadId && onOpenSession && (
                  <div className="mm-drill-bar">
                    <button
                      type="button"
                      className="mm-drill-btn"
                      onClick={() => onOpenSession(sessionThreadId)}
                    >
                      <span>打开该会话</span>
                    </button>
                  </div>
                )}
              </>
            );
          })()}

        {onDraftPrompt &&
          (node.kind === "object_type" ||
            node.kind === "object" ||
            node.kind === "metric") && (
            <div className="mm-drill-bar" aria-label="快捷提问草稿">
              <div className="mm-section-label">
                <span>协同钻探 · 填入会话提问草稿</span>
                <Sparkles size={12} aria-hidden="true" />
              </div>
              <div className="mm-chip-list">
                {node.kind === "object_type" && (
                  <button
                    type="button"
                    className="mm-drill-btn"
                    onClick={() =>
                      onDraftPrompt(
                        buildDrillPrompt(resolvedBaseIndex, {
                          kind: "search_type",
                          node,
                        }),
                      )
                    }
                  >
                    <span>
                      {(node.exploredCount ?? 0) === 0
                        ? `检索首批${node.label}草稿`
                        : `检索更多${node.label}草稿`}
                    </span>
                  </button>
                )}
                {node.kind === "object" && (
                  <>
                    {node.candidate && (
                      <button
                        type="button"
                        className="mm-drill-btn"
                        onClick={() =>
                          onDraftPrompt(
                            buildDrillPrompt(resolvedBaseIndex, {
                              kind: "verify_object",
                              node,
                            }),
                          )
                        }
                      >
                        <span>点名核实详情草稿</span>
                      </button>
                    )}
                    <button
                      type="button"
                      className="mm-drill-btn"
                      onClick={() =>
                        onDraftPrompt(
                          buildDrillPrompt(resolvedBaseIndex, {
                            kind: "list_metrics",
                            node,
                          }),
                        )
                      }
                    >
                      <span>查对象指标草稿</span>
                    </button>
                  </>
                )}
                {node.kind === "metric" && (
                  <>
                    {applicableTypeNode && (
                      <button
                        type="button"
                        className="mm-jump-chip"
                        onClick={() => onJumpTo(applicableTypeNode.id)}
                      >
                        <span>→ 定位适用分类 {applicableTypeNode.label}</span>
                      </button>
                    )}
                    {applicableObjects.length > 0 ? (
                      applicableObjects.map((obj) => (
                        <button
                          key={obj.id}
                          type="button"
                          className="mm-drill-btn"
                          onClick={() =>
                            onDraftPrompt(
                              buildDrillPrompt(resolvedBaseIndex, {
                                kind: "query_metric",
                                metric: node,
                                object: obj,
                              }),
                            )
                          }
                        >
                          <span>
                            查 {obj.label} 的 {node.label}
                          </span>
                        </button>
                      ))
                    ) : (
                      <button
                        type="button"
                        className="mm-drill-btn"
                        onClick={() =>
                          onDraftPrompt(
                            buildDrillPrompt(
                              resolvedBaseIndex,
                              applicableTypeNode
                                ? { kind: "search_type", node: applicableTypeNode }
                                : { kind: "query_metric", metric: node },
                            ),
                          )
                        }
                      >
                        <span>
                          {applicableTypeNode
                            ? `先查一个 ${applicableTypeNode.label}（再查此指标）`
                            : `查询 ${node.label} 草稿`}
                        </span>
                      </button>
                    )}
                  </>
                )}
              </div>
            </div>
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

        {onSelectPathTarget && node.kind !== "root" && (
          <details className="mm-path-box" open={Boolean(pathTargetId)}>
            <summary>
              <span className="mm-path-summary-label">
                <Route size={13} aria-hidden="true" />
                <span>发现关系路径（最短跳数寻路）</span>
              </span>
              {activePath && (
                <small>{activePath.steps.length} 跳可达</small>
              )}
            </summary>
            <div className="mm-path-controls">
              <select
                aria-label="选择关系路径终点"
                className="mm-path-select"
                value={pathTargetId ?? ""}
                onChange={(e) => onSelectPathTarget(e.target.value)}
              >
                <option value="">选择另一个对象、类型或指标…</option>
                {pathCandidates.map((cand) => (
                  <option key={cand.id} value={cand.id}>
                    {cand.label}
                    {cand.type_label ? ` · ${cand.type_label}` : ""}
                  </option>
                ))}
              </select>
              {pathTargetId && (
                <button
                  type="button"
                  className="mm-btn"
                  onClick={() => onSelectPathTarget("")}
                >
                  清除
                </button>
              )}
            </div>
            {pathTargetId && activePath && (
              <div className="mm-path-result">
                <div className="mm-path-steps">
                  {activePath.steps.map((step, i) => {
                    const fromN = resolvedBaseIndex.nodes.get(step.fromId);
                    const toN = resolvedBaseIndex.nodes.get(step.toId);
                    return (
                      <div
                        key={`${step.fromId}:${step.toId}:${i}`}
                        className="mm-path-step"
                      >
                        <span>
                          {fromN?.label ?? step.fromId} → {toN?.label ?? step.toId}
                        </span>
                        <code>
                          {step.relation}
                          {step.field ? ` (${step.field})` : ""}
                        </code>
                      </div>
                    );
                  })}
                </div>
                {onDraftPrompt && pathTargetNode && (
                  <button
                    type="button"
                    className="mm-drill-btn"
                    onClick={() =>
                      onDraftPrompt(
                        buildDrillPrompt(resolvedBaseIndex, {
                          kind: "query_path",
                          from: node,
                          to: pathTargetNode,
                          path: activePath,
                        }),
                      )
                    }
                  >
                    <span>沿此路径生成查询草稿</span>
                  </button>
                )}
              </div>
            )}
            {pathTargetId && !activePath && (
              <p className="mm-path-empty">
                当前导图 4 跳内未发现与“{pathTargetNode?.label ?? pathTargetId}”的已知直连或表关联路径。
              </p>
            )}
          </details>
        )}

        {receipts.length > 0 && (
          <details
            className="mm-receipt"
            onToggle={(e) => {
              if (e.currentTarget.open) {
                e.currentTarget.scrollIntoView?.({
                  block: "nearest",
                  behavior: "smooth",
                });
              }
            }}
          >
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
                      {canJump && rThreadId ? (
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
                      ) : !rThreadId ? (
                        <span className="mm-receipt-origin-badge">
                          非会话观测 / 公共目录（无所属会话）
                        </span>
                      ) : null}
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
                      ) : (
                        <>
                          <dt>来源归属</dt>
                          <dd>系统目录预热或公共基座（无所属会话）</dd>
                        </>
                      )}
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
