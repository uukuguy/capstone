# Next-Session Handoff

> Updated: 2026-12-12 12:48 CST

## 一、当前结论

- Capstone 全面设计与代码评审已完成，本轮核心改进已合入 `dev`。
- Capstone 与 capstone-supervision 已明确划分职责，后续独立演进，通过版本化契约协同。
- 下一阶段聚焦 Capstone 自身的核心能力与产品竞争力。

## 二、项目状态

| 项目 | 状态 |
|---|---|
| 开发分支 | `dev` |
| 最新提交 | `de1c542c` |
| 本地与 origin/dev | 一致 |
| 工作区 | 干净 |
| local-dev 产品版本 | `c096cd8e` |
| 本地服务 | 已复核，就绪 |
| 项目管理模式 | managed |
| 当前实施工作包 | 无 |

本轮没有变更云端及内网部署。

## 三、本次会话交付

| PR | 交付内容 |
|---|---|
| #650 | 全面设计、代码及产品战略评审 |
| #651 | Thread 协议、提案事务、可信取数 |
| #652 | 专业指南准入与回答保证级别修复 |
| #653 | 授权轨迹回放、方法复用、关键结论复核 |
| #654 | 通用副驾组件协议、断流恢复与提案回查 |
| #655 | 实施验证记录及部署状态对齐 |
| #656 | 两项目职责切割与契约交接 |

以上均已合入 `dev`。

### 核心文档

- [设计、代码与战略评审](../reviews/2026-12-12-capstone-design-code-and-strategy-review.md)
- [改进实施与验证记录](../reviews/2026-12-12-capstone-review-implementation.md)
- [应用契约交接单](../handoffs/2026-12-12-capstone-supervision-contract-handoff.md)
- [统一执行清单](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)
- [核心能力演进笔记](../superpowers/specs/2026-10-07-capstone-core-evolution-discussion.md)

## 四、必须保持的项目边界

**Capstone 负责**

- 通用智能体框架与执行机制。
- 上下文连续性、任务恢复与授权控制。
- 资源管理、证据追溯与结果复核。
- Domain Pack、Authority 和公共接口契约。
- 通用客户端组件及提供方契约测试。

**capstone-supervision 自主负责**

- 监管业务副驾及产品交互。
- 案卷、监管专题、取数配方和业务规则。
- 方法审批、业务操作及正式报告。
- 应用集成、部署、业务验收与效果评估。

禁止从 Capstone 任务进入兄弟仓库、访问其服务或代为实施业务功能。

## 五、下一阶段演进方向

优先研究和推进以下三个方向。

1. **执行连续性**\
   提升长任务执行、失败恢复、上下文隔离和幂等重试能力。

2. **可信执行与可复核交付**\
   深化授权校验、来源修订、证据完整性、版本化资源及增量重算。

3. **通用契约与生态扩展**\
   完善独立应用接入、Domain Pack 扩展、客户端分发和契约兼容机制。

下一会话先阅读评审报告、统一执行清单及演进笔记，再确定下一个 Capstone 核心工作包。

## 六、已排除的路径

- 不将监管应用的业务需求直接纳入 Capstone 开发计划。
- 不要求用户整理任务链或提供人工签认记录。
- 不使用技术验证结果推断业务节时收益。
- 暂缓整体重写、增加执行模式和建设通用工作流市场。

## 七、恢复检查

```bash
git status --short --branch
git log --oneline -8

curl -fsS http://127.0.0.1:8767/health/ready
curl -fsS http://127.0.0.1:8767/api/v1/deployment-version
curl -fsS http://127.0.0.1:5174/__capstone-build
```
