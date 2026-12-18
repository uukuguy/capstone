# Next-Session Handoff

> Updated: 2026-12-18 10:05 CST end of session.

## TL;DR

- Capstone 网关离线业务导图优化已完成，PR #736–#739 全部合入 `dev`。
- 安徽电网原题三轮自主回归通过，中位耗时 **53.18 秒**，中位网关请求 **13 次**，缺失分区重复取数为零。
- 下一阶段优先处理组合工具参数纠错、减少冗余目录核查，以及独立跟踪远端类型检查失败。

## 一、仓库与部署状态

| 环境 | 版本 | 状态 |
|---|---|---|
| dev / origin/dev | `fffc9742e` | 已对齐，工作区干净 |
| local-dev | `4baef85a9` | App、API 就绪，dirty=false |
| dky3-dev | `8f92fde33` | 上次部署记录，本轮未更新 |
| dky3-canary | `77becf9d2` | 本轮未更新 |
| dky3-stable | `77becf9d2` | 本轮未更新 |

- 本机后端及三个 Worker 镜像为 `8bbcda034d77`，general-pi 为 `0ba213c54806`。
- 本轮临时实现分支和文档分支均已关闭。
- 项目管理模式为 `managed`，当前工作包为 `shared-agent`。

## 二、本次交付

| PR | 合入提交 | 内容 |
|---|---|---|
| #736 | `fecc81939` | 保留业务解析声明、候选指针、Provider 行动建议及分区缺口证据 |
| #737 | `066590645` | 传递组合调用子结果缺口，保留用户原始业务口径 |
| #738 | `4baef85a9` | 映射引用预检、授权工具提示和引用字段优先展示 |
| #739 | `fffc9742e` | 自主回归报告、版本登记、工作清单和项目控制图 |

主要实现位于 `packages/capstone-agent/src/capstone_agent/resources/`：

- `tool-result-context.mjs`
- `general-data-gateway.mjs`
- `general-sdk.mjs`
- `tool-composition.mjs`

保持通用编排能力，不按国调工具名称、安徽电网、具体表名或指标编码路由。

## 三、真实自主会话验收

使用原始安徽电网问题、`deepseek-flash`、本机 18001 网关及原有工具授权。

- 网关版本 `20261218-offline-atlas-summary`
- 快照前缀 `f6063e966615`
- 预览预算 24,000 字符，真实回执压缩后 5,533 字符。

| 尝试 ID | 耗时 | 请求 | 网关参数错误 |
|---|---:|---:|---:|
| `attempt_0cdaca9fdd3e025f` | 43.47s | 13 | 0 |
| `attempt_ffa8f265695284b8` | 53.18s | 16 | 0 |
| `attempt_c02fcb3e0b5f23b4` | 66.85s | 13 | 0 |

三轮均正确识别 SQLite 历史副本缺少 2026 年分区、分母指标 `51032001` 缺少对象映射、国调离线目录无法提供量测值。均未虚构峰值或替换口径。

前两轮复用已有声明。第三轮通过 `tools.follow` 一次批量核对三个指标，缺口后进行了五次目录和分母定义核查，没有重复读取缺失分区。

本轮网关版本也有变化，不能将全部性能收益归因于 Capstone。

完整记录见 [自主会话回归报告](../reviews/2026-12-18-gateway-observations.md)。本机诊断材料位于 `runs/atlas-1218/`。

## 四、验证与遗留问题

- Node 127 项、Python 100 项定向测试通过。
- `make doctor`、链接检查、符号链接检查及 `git diff --check` 通过。
- 项目控制图在 1440、1280、390 三种视口通过来源、连线、交叉及重叠检查。

| 远端 CI | 状态 |
|---|---|
| #736 | 已取消 |
| #737 | 失败，143 个 Python 类型错误 |
| #738 | 已取消 |
| #739 | 文档验证通过 |

#737 错误集中于本轮未修改的 `artifacts_http.py`、`artifacts_store.py` 和 `host_api.py`。尚未修复，不得将本轮描述为远端 CI 全部通过。

## 五、下一步行动

1. **继续优化组合工具调用。** 第三轮出现两次宿主校验错误，分别为遗漏工具列表和把读取助手当成授权工具。两次均已恢复，仍需从协议适配层减少此类错误。
2. **减少缺口后的冗余探索。** 区分必要的分母映射核对、独立来源核对和重复目录查询。
3. **独立处理远端类型检查失败。** 先核实历史基线及直接影响范围，再执行定向修复。
4. 按用户安排决定是否将本机验证版本推广至 `dky3-dev`。
5. 保留 `capstone-artifacts` 副驾读改闭环及 M4 后续工作，见[统一执行工作清单](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)。

## 六、避免重复走过的路径

- 不将目录声明、候选编码或 `partial` 回执视为已验证的对象绑定。
- 不跨来源借用对象 ID，不自行拼装不完整的 `metric_ref`。
- 不通过换工具、缩短窗口、换日期反复查询已确认缺失的物理分区。
- 空结果、参数错误、权限不足和扫描不完整，均不能单独证明分区缺失。
- 不将本机离线回归结果扩展为真实有数场景或内网部署验收。
- 不在日常开发中启动完整发布或双平台重型 CI。

## 七、恢复命令

```bash
git status -sb
git log --oneline -5

curl -s http://127.0.0.1:8767/health/ready
curl -s http://127.0.0.1:5174/__capstone-build

HTTPS_PROXY=http://127.0.0.1:7897 \
  gh run view 50120421598 --log-failed

python3 tools/render_project_overview.py --live --no-probe
```
