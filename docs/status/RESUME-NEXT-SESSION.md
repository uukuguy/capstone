# Next-Session Handoff

> Updated: 2026-12-13 02:03 CST

## 一、当前状态

- 三条演进主线的九个工作包已完成既定阶段交付。
- 多轮会话打开性能第一轮优化已完成，仍需进一步降低首屏耗时。
- 下一阶段优先继续会话性能优化，保持现有架构及产品交互约定。

## 二、版本与环境

| 项目 | 状态 |
|---|---|
| dev HEAD | `1b5908fd` |
| local-dev | `b32738c2` |
| API / Worker 镜像 | `beba826e9d40` |
| 本地入口 | http://127.0.0.1:5174/ |
| Git 工作区 | 干净，与 origin/dev 同步 |
| 临时开发分支 | 已关闭 |
| 云端及演示环境 | 未变更 |

## 三、本次交付

### 三条演进主线

执行连续性、可复核结果、通用契约均已完成基础及深化阶段的既定工作包。

- [基础验收记录](../reviews/2026-12-12-evolution-foundation.md)
- [深化与规模验证](../reviews/2026-12-12-evolution-scale.md)
- [统一实施清单](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)

长期吞吐、外部发行和业务签认仍保留各自的验收边界。

### 会话打开性能

PR #689 已合入，PR #690 已完成验证记录及项目状态同步。

- 复用已验证的会话快照。
- 首屏只等待最近一页历史。
- 后台按游标补齐旧消息。
- 六类可选后台请求独立加载。
- 隔离切换会话后的迟到响应。

216 项定向测试及 macOS CI 通过。

[多轮会话打开验证记录](../reviews/2026-12-13-thread-open.md)

## 四、尚未解决的问题

高负载下实测结果如下。

| 场景 | 首屏 | 完整恢复 |
|---|---:|---:|
| 正常打开 | 7.10 秒 | 30.54 秒 |
| 六类后台请求持续挂起 | 7.70 秒 | 29.33 秒 |

两个场景均恢复全部 8 条消息，顺序一致。

已验证可选绑定不会阻塞首屏。绝对打开耗时仍偏高，尚未证实稳定的提速幅度。

## 五、下一步工作

继续第二轮会话打开性能优化。

1. 分段测量协议协商、快照读取、历史查询、数据解析和 React 渲染耗时。
2. 检查重复请求、重复状态投影及不必要的组件重渲染。
3. 评估进一步缩小首屏历史读取量的可行性。
4. 分别在正常负载和高负载下进行多次对照测试。
5. 验证首屏可用性、完整恢复、消息顺序和会话切换隔离。

优先检查以下文件。

- `packages/capstone-app/src/ThreadLiveEntry.tsx`
- `packages/capstone-app/src/threadProjectionStore.ts`
- `packages/capstone-app/src/ThreadWorkAdapter.tsx`
- `packages/capstone-app/src/threadHttpTransport.ts`

## 六、需要保持的约定

- 副驾打开与关闭状态在同一工作空间全局保持，切换主会话时不重置。
- 副驾内容和引用按主会话隔离。
- 单个可选子项加载失败或缓慢，不得阻塞会话打开。
- 保留附件发送校验、权限校验及证据完整性。
- 不使用固定等待时间判断历史是否恢复完整。
- 不将单次性能测量作为稳定性能结论。

## 七、恢复命令

```bash
git status -sb
git log --oneline -5

curl -fsS http://127.0.0.1:5174/health/ready
curl -fsS http://127.0.0.1:5174/api/v1/deployment-version

ls -lh runs/thread-open/
```

本地性能测试脚本及请求时间线保存在 `runs/thread-open/`，属于忽略的本地验证资料。
