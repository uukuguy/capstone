# 三条演进主线的基础验证

范围见[统一清单](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)。以下为 Capstone 提供方验证。原始本机回执保存在忽略目录 `runs/evolution-1212/`，不提交请求正文或凭据。

## E1 指令与恢复

[PR #681](https://github.com/uukuguy/capstone/pull/681) 合入 `772e0c65`。App 的 171 项定向检查和类型检查通过。macOS App 门禁 4 分 41 秒通过。相同请求共享发送结果，键相同但内容不同的请求被拒绝。未决回执保留原请求。切换主会话后，迟到回执不能改写新会话。

本机使用候选 App 和真实模型创建独立会话 `thr_026ca660047e5fedad14`。浏览器在服务端提交后丢弃第一次响应。刷新后重试的两个请求和两个回执各自一致。24 条事件序号连续，仅有一个开始和一个完成事件，均属于 `attempt_04e9ebbfdd3d499a`。见 `main.json`。

## V1 复核授权

[PR #680](https://github.com/uukuguy/capstone/pull/680) 合入 `edc256f0`。内存与隔离 PostgreSQL 复现撤权、签认变化、来源漂移和复用失效。macOS 提供方检查 5 分 48 秒通过。失效步骤和下游结果从回执撤出，独立步骤可继续。检查点与外部撤销之间仍存在时间差。读取已发布资源时宿主须再次授权。见[取数指南](../guides/reviewed-retrieval.md)。

真实只读网关演练使用 `thr_d2e11bc379038bf17627` 的 `attempt_4c71688bc10100fc`。来源没有声明全集，严格复核返回未核实。仅观察模式保存 `resource_620e51d4837f1adb9beb816a45f4e5e1` 版本 1，下载 3123 字节并核对 SHA-256。缺少签认时正式回放未获准。见 `rehearsal.json`。

## K1 公开接口

[兼容基线](../guides/copilot-contract-compatibility.md)随 PR #681 合入。六项公开接口测试覆盖宿主入口、草稿、丢失回执、授权拒绝和未知版本等路径。实测从公开入口读取 E1 的两条消息。转发真实事件流并在第三条事件后断开，客户端从水位 3 续读，最终答案与服务端记录一致。见 `stream.json`。

以上浏览器检查使用隔离操作员凭据。真实账户、多宿主混版、独立分发与跨服务原子撤权均不在本次验收结论内。
