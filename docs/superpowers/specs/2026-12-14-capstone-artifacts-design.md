# Capstone Artifacts 设计规范（企业内网统一交互制品编辑与管理底座）

> **日期**：2026-12-14
> **状态**：待审阅（Draft for User Review）
> **影响范围**：`services/capstone-artifacts/`、`packages/capstone-agent/`、`packages/capstone-app/`、`configs/runtime/general-pi/`、`compose.yaml`、`deploy/intranet/lane-compose.yaml`
> **关联规范**：[仓库代理契约](../../../AGENTS.md) · [Capstone 框架架构](../../architecture/capstone-framework.md) · [SGAI 家族 UI 设计指南](../../design/sgai-family-ui-design-guide.md) · [受审检索接入指南](../../guides/reviewed-retrieval.md) · [企业设计基线](2026-10-15-enterprise-design-final.md) · [工作空间与用户鉴权规范](2026-12-06-workspace-user-auth-design.md)

---

## 1. 目标、非目标与架构分层边界

### 1.1 核心目标

构建自有组件 **`capstone-artifacts`**，将 Capstone 企业内网智能体工作台右栏从单一的“只读预览 + 文件下载”，升级为覆盖**数据探索分析**（`reviewed-retrieval` / `general-pi`）与**电网专业分析**（`pandapower` / `pypsa`）全链路的统一内网交互式制品编辑、管理与发布底座。用户无需外网即可在内网工作台完成幻灯片、文档、电子表格、数据看板、设计稿、设计系统、白板、动效与独立交互页面的在线精修、批注回流与标准化导出，并与主会话、工作台副驾（Workspace Copilot）形成完整闭环。

### 1.2 上游技术基线

- 基于 **Apache-2.0** 协议引入 [`openartifactsai/open-artifacts`](https://github.com/openartifactsai/open-artifacts) 成熟引擎实现，完整导入全部 **9 类 Artifact types**：
  - 文档与汇报：`slides`、`docs`
  - 数据与表格：`sheets`、`data`
  - 视觉与协作：`design`、`design-system`、`whiteboard`、`motion`、`page`
- 采用 **同仓演进、独立容器服务** 模式放入 Capstone 主仓库 `services/capstone-artifacts/`，与 `compose.yaml` 及 `deploy/intranet/lane-compose.yaml` 同步构建和部署。

### 1.3 四层所有权边界（Hard Invariants）

严格保持 `Application -> Domain Pack -> Kernel -> registered Authority` 所有权方向：

1. **`capstone-artifacts` 属于 Application 层的呈现与编辑加工服务**，绝不进入 `capability-agent-kernel`。
2. `capstone-artifacts` 绝不直接访问业务数据源、`data-gateway`、`pandapowerNet` 对象或 PyPSA `Network` 对象，也不承担独立 Authority 职责。
3. 人工编辑或副驾（Copilot）修改产生的交互制品仅属于**加工呈现层**，绝不自动升级为 `gridctl` / PyPSA / 受审检索的 Authority 证据。
4. 多轮生成、批注回流与历史归档全部依赖显式 ID 与持久化契约，不靠模型提示词维持约束。

### 1.4 明确非目标（Out of Scope）

- 不开放互联网免登公开分享链接（Public Share Link）或发布到公网站点。
- 不启用浏览器端自有 API Key、`sample` 前端直调模型或浏览器直连 MCP 连接器。
- 不引入任何外部 CDN、公网字体（如 Google Fonts）或外部公网图片加载。
- 不修改独立兄弟仓库 `capstone-supervision` 与 `data-gateway` 的源码、数据库或测试。

---

## 2. 主会话 + 副驾 + 制品工坊一体化模型

打破当前“仅主会话单向产出只读文件”的单一通道，将 **主会话（Main Thread）**、**工作台副驾（Workspace Copilot）** 与 **制品工坊（Artifact Studio）** 纳入同一制品池与版本链。

### 2.1 三通道统一制品池

在 `(workspace_id, scope_thread_id)` 作用域下维护统一制品池，按 `origin_channel` 显式区分生产来源：

| `origin_channel` | 产生来源 | 核心能力边界 | 血缘要求 |
|---|---|---|---|
| `main_thread` | 主会话（指令 / Goal / Mission） | 执行数据探索、受审检索、pandapower/PyPSA 电网计算、长任务编排，产出权威基线与正式制品初稿 | 绑定 `thread_id`、`attempt_id` 及上游 `result_id` / `reviewed_retrieval` 证据链 |
| `copilot` | 工作台副驾 | 围绕当前焦点读取已核验上下文；直接对聚焦制品工作副本做局部精修或基于已有事实新建制品 | 绑定 `copilot_thread_id`、目标 `artifact_id`（新建时生成新 ID）及只读引用源 |
| `human` | 人工在编辑器内操作 | 直接在 9 类编辑器修改文字/公式/布局、画图、批注、上传内网素材、手动新建与发布不可变版本 | 记录操作 `user_id`，编辑层与上游 `verified` 数据基线显式隔离 |

### 2.2 主会话与副驾的职责切分

| 维度 | 主会话（Main Thread） | 工作台副驾（Workspace Copilot） |
|---|---|---|
| 一句话定位 | **求真与重型交付主链** | **当前工作台的伴读与制品精修助手** |
| 核心负责 | 数据网关取数、电网专业求解、Goal/Mission 多步任务编排、生成正式初稿 | 解释当前所看内容（回复/导图/电网图/制品）；处理编辑器批注并增量修改工作副本；基于已有事实新建或派生制品 |
| 明确不做 | 不承载琐碎排版调整、配色微调和单页润色 | 不接管 Goal/Mission 编排；**绝不编造未经权威链路或受审检索证实的数据，不越权发起全库重取或电网重算** |

### 2.3 副驾交互设计：单一焦点芯片 + 三类明确回执卡

复用现有 [CopilotScenes](../../../packages/capstone-app/src/copilot/scenes.tsx)（`usePublishCopilotScene`、`SceneChoice` 的 `pin` / `excluded`、以及 `capstone-copilot-receipt/1`），**不增设“主会话模式 / 制品模式 / 创作模式”切换 Tab**，保持单一清晰指向：

```text
+--------------------------------------------------+
| ✨ 副驾   [副驾会话 1 ▾]            [新建] [清空] |
+--------------------------------------------------+
| 当前指向: [📊 华北潮流汇报 · 第3页 · 2条批注 ▾] [×]|
+--------------------------------------------------+
| 副驾对话流（固定产出三类明确结果卡）：              |
|  1) ✏️ 已更新工作副本（改动摘要 + [定位] [撤销]）  |
|  2) ✨ 已新建制品卡（标题/类型 + 画布自动打开）    |
|  3) ↗️ 需主会话取数/重算（[填入主会话执行]）       |
+--------------------------------------------------+
| [ 输入修改意见，或直接说“把这段做成 5 页 PPT” ]    |
+--------------------------------------------------+
```

1. **焦点自动跟随 + 手动钉选**：
   - 注册 `artifact-editor` 场景。用户浏览主会话/数据导图/电网图时，芯片自动显示主会话对象；打开或切换某制品时，芯片自动切换为 `制品 · <标题> · <当前页/表> [· N条未解决批注]`。
   - 芯片仅提供两个操作：下拉框在主会话与当前会话制品池之间切换并 `pin`；点击 `×` 取消关联（记入 `excluded`）。
2. **三类固定结果卡**：
   - **编辑已有制品**：修改落在目标制品工作副本，画布热刷新，副驾展示改动范围回执卡并提供「定位」与「撤销本步（恢复上一个 CAS `working_revision`）」。
   - **新建制品**：无论当前焦点指向主会话还是已有制品，只要用户提出新交付意图（如“把这组断面结果做成 5 页汇报 PPT”），副驾即在统一制品池创建新制品，输出新建制品卡，右栏自动打开该制品并将焦点芯片切至新制品。
   - **越界升级主会话**：当请求需要新数据网关查询或重新运行电网计算时，副驾明确拒编数值，生成携带 `artifact_ref` 与修改诉求的「填入主会话执行」建议卡。
3. **编辑器批注回流入口**：
   - 隐藏 `open-artifacts` 原生 `Ask` 面板。
   - Capstone 宿主头提供主按钮 **「发给副驾」**（携带当前选区 `context` 与未解决批注唤醒副驾当前槽位）及 1 个次级下拉动作 **「发给主会话（补数/重算）」**。

---

## 3. 界面显示与三态自适应布局集成（含共存与替换路径）

### 3.1 共存与平滑替换路径

| 阶段 | 右栏分页配置 | 行为与兼容性保障 |
|---|---|---|
| **共存期（M1–M3）** | 保留原有 **`成果`（`products`）**，紧邻新增特性开关控制的 **`制品工坊`（`artifacts`）** | [ThreadProductsWorkspace.tsx](../../../packages/capstone-app/src/ThreadProductsWorkspace.tsx) 100% 保持原样可用；[ProductPreviewStage.tsx](../../../packages/capstone-app/src/ProductPreviewStage.tsx) 头部对可编辑文件（`.html`/`.md`/`.docx`/`.xlsx`/`.pptx`/结构化分析结果）增加 **「在制品工坊中编辑」** 入口，一键基于不可变版本派生工作副本并跳转至 `制品工坊`。服务未开启时隐藏新分页，零回归。 |
| **替换期（M4）** | 通过特性开关将 `制品工坊` 与 `成果` 合并为统一 **`成果与制品`** 分页 | 统一目录同时纳管 9 类交互制品与历史只读/GB 级大文件；历史 `capstone-product-ref/1` 全部向后兼容，只读/大文件继续走原范围读取与预览。 |

### 3.2 三态自适应工作区布局

复用 [WorkspaceNavigationFrame.tsx](../../../packages/capstone-app/src/WorkspaceNavigationFrame.tsx) 的三态左侧栏（`224px / 56px / 0px`）与 `autoCompactedByCopilot`、以及 [ThreadWorkspace.tsx](../../../packages/capstone-app/src/ThreadWorkspace.tsx) 的 `--conversation-share` 分隔条（`25%–70%`）、`WorkspaceLayoutPresets` 和 `ResourceFullscreenContext`：

- **工作态 A（探索与分析态，副驾关闭）**：左栏（224/56px）+ 主会话（32%–45%）+ 右栏 `制品工坊`（55%–68%）。首次切入编辑分页且当前右栏过窄时自动切换为宽右栏预设（保证编辑器可用宽度 `>= 850px`）。
- **工作态 B（制品 + 副驾联合精修态，打开副驾 `Alt+J` 或点「发给副驾」）**：
  - 左栏自动收窄至 `56px`；右侧停靠 [WorkspaceCopilot.tsx](../../../packages/capstone-app/src/WorkspaceCopilot.tsx)（默认 `380–440px`，支持 `360–600px` 拖拽调整）。
  - 视口 `< 1600px` 时自动临时折叠主会话区，顶栏显示「返回主会话」快捷钮，把中心主区完整让给制品画布；视口 `>= 1600px` 时支持保留三栏或手动折叠主会话。
- **工作态 C（专注全屏态，`ResourceFullscreenContext = true`）**：制品画布占满 100% 视口；全屏下按 `Alt+J` 呼出副驾时画布平滑让出右侧宽度，不覆盖正文或画布工具条。
- **拖拽防断触守卫**：拖拽 `--conversation-share` 分隔条或 `.workspace-copilot-separator` 期间，对嵌入式编辑器 `<iframe>` 临时施加 `pointer-events: none`，释放指针后恢复。
- **窄屏降级（`<= 768px` / `390px`）**：自动切换为“保真阅读 + 批注查看 + 导出”视图，收起桌面重型排版工具条，守住 `390px` 零横向溢出标准。

### 3.3 `?embed=capstone` 壳层裁剪与 SGAI 视觉对齐

`capstone-artifacts` 在嵌入地址附加 `?embed=capstone` 参数：
- **内嵌页隐藏**：原生 Home 返回图标、用户菜单、分享外链按钮、前端模型设置弹窗、以及原生 `Ask` 面板。
- **宿主头统一承接（对齐 [SGAI 设计指南](../../design/sgai-family-ui-design-guide.md)）**：
  - 使用 `--sg-bg-surface`（`#ffffff`）、`--sg-bg-canvas`（`#f5f6f3`）、`--sg-accent`（`#1f6b54`）与 5 态认知安全徽章明确标识 **`已核验权威数据`（`verified`）**、**`人工/副驾草稿`（`synthetic` / 编辑中）**、**`数据源待更新`（`gap`）**。
  - 宿主头统一放置：目录开关、标题、版本徽章、**保存发布版本**、**导出**、**发给副驾（含转主会话下拉）**、**来源与版本抽屉**、**全屏切换**。
- **样式注入**：通过初始化握手向内部编辑器注入 `--sg-*` 主题与字体 Token，确保深浅主题与页面切换无色差跳变。

### 3.4 会话打开性能与隔离约束

- **严格懒加载**：禁止在打开 Thread 首屏时请求制品列表或挂载 `capstone-artifacts` iframe；仅当用户激活 `制品工坊` 分页或点击打开交互制品时才初始化连接与预签票据。
- **切会话隔离**：切换主会话时立即中止未完成请求、销毁/重置当前编辑器绑定并撤销过期 `postMessage` 通道，同时保持副驾打开/关闭状态在工作空间内跨主会话不变。

---

## 4. 企业级制品管理体系（简洁版/完整版、逻辑目录、防同名碰撞与格式分层）

针对现有 [ProductDirectoryRail.tsx](../../../packages/capstone-app/src/ProductDirectoryRail.tsx) 仅按“主要产物 / 支撑图表与数据”平铺的局限，设计分层制品管理体系。

### 4.1 简洁版与完整版双形态（按场景默认启用，一键切换）

| 管理形态 | 默认触发场景 | 展示内容与操作密度 |
|---|---|---|
| **简洁版（会话轻视图）** | 右栏分栏并排主会话时默认开启 | 单列紧凑列表/可折叠抽屉。**默认只突出展示正式成品与交互制品**（`.md` 中间过程文件与过程记录默认折叠在底部次级抽屉「过程与中间文件」）；每项展示类型图标、语义标题、版本号/草稿状态点、未处理批注角标、以及一键操作（打开 / 发给副驾 / 导出）；顶部保留搜索、`+ 新建` 与「完整管理」切换按钮。 |
| **完整版（全功能管理视图）** | 点击「完整管理」、全屏展开、或切换至「工作空间制品库」时开启 | **双视图**：封面缩略图卡片网格 ↔ 高密度详情表格一键切换。包含逻辑文件夹树与面包屑、置顶区、生命周期状态筛选（草稿 / 已发布 / 已锁定 / 已归档 / 回收站）、来源通道筛选（主会话 / 副驾 / 人工）、9 类类型筛选、多选批量栏（批量移入文件夹、打包 ZIP、批量引用、批量归档/删除）以及完整版本时间线。 |

### 4.2 双作用域、逻辑文件夹与版本折叠

- **双作用域**：支持 **当前会话制品池**（默认）与 **工作空间制品库**（跨会话汇聚正式成果、部门模板与 `Design System` 品牌库，支持将历史制品一键引用到当前会话或派生副本）。
- **逻辑文件夹（`capstone_artifact_folders`）**：
  - 文件夹仅是 PostgreSQL 中的逻辑组织结构，**不修改 RustFS S3 对象键和已有 `ProductRef` 摘要**，确保历史证据引用零断链。
  - 支持最多 8 层嵌套、置顶文件夹、名称最长 200 字符、拖拽归档以及「移动到…（搜索或一步新建并移入）」。
  - 删除文件夹仅解散容器，内部制品与子文件夹自动上移一级，不删除任何制品数据。
  - 搜索或按条件筛选时自动跨子目录平铺展示匹配结果，并在每项旁标注所属文件夹路径；清空搜索立即还原当前目录视图。
- **版本折叠**：同一 `artifact_id` 的历史版本与当前草稿在主列表中折叠为单张卡片/单行（例如 `v3 · 草稿未发布`），在来源与版本抽屉中展开完整修订列表和差异对比。

### 4.3 生命周期状态机与 RBAC 操作矩阵

```text
draft（编辑草稿） ──[保存发布]──▶ published（已发布 vN） ──[锁定]──▶ locked（防误改）
      ▲                                   │                              │
      └────────[基于已发布版本继续编辑]◀────┴──────[解锁 (owner/editor)]◀──┘
      │
      └──[归档 / 移入回收站]──▶ archived / trashed（30 天保留；删除 10 秒内可一键撤销）
```

- `owner` / `editor`：可执行新建、编辑、批注、重命名、置顶、移动、锁定/解锁、发布版本、归档/移入回收站、导出。
- `viewer`：只读查看、展开版本历史与下载已授权导出件；任何写操作、目录变更或发布请求由后端返回 `403`。

### 4.4 多轮同名文件（如 `report.md`、`report.html`）防碰撞规则

该规则全部在后端服务代码中确定性执行，不依赖 LLM 提示词约定：

1. **主键解耦**：每个制品拥有全局唯一且不可变的 `artifact_id`（`art_<ulid>`），原文件名（如 `report.md`）仅作为元数据 `source_file_name` 保留，不作为唯一标识。
2. **显式绑定才叠加版本**：
   - 仅当请求/工具调用显式指定目标 `artifact_id`（例如从副驾焦点芯片修订、从编辑器回流、或用户指令显式引用某旧制品要求修订）时，才在该制品上生成新的 `working_revision` 或发布为 `v(N+1)`；
   - 主会话新轮次未显式绑定旧 `artifact_id`、却再次产出同名文件（如第 1 轮 `report.md`、第 2 轮 `report.md`）时，后端创建各自独立的制品条目，**绝不静默覆盖或误合并不同分析主题的成果**。
3. **语义标题提取与确定性消歧**：
   - 优先从 HTML `<title>` / `<h1>`、Markdown 一级标题 `# ...`、或本轮指令摘要生成可读语义标题；
   - 若同会话同目录下仍出现重名标题，后端自动附加轮次/序号后缀（例如 `华北断面校核报告 · 第3轮`）；用户可在 UI 中随时重命名或手动执行「关联为某制品的新版本」。

### 4.5 HTML 单文件正式成品、Markdown 中间文件分层与本地图片嵌入

| 文件/格式定位 | 角色定义 | 在 `capstone-artifacts` 中的处理方式 |
|---|---|---|
| **HTML 单文件**（`.html`） | **一等正式成品**（精排汇报、交互报告、分析简报） | 直接以 `page` 类型进入隔离沙箱渲染（经零外联 CSP 与自包含资源检查），支持保真预览、锚点批注、发给副驾局部改写 HTML/CSS/图表并导出 HTML/PDF，也可按需转换为 `docs` / `slides` / `data`。 |
| **9 类结构化交互制品** | **一等交互成品** | 原生加载对应编辑器（`slides`、`sheets`、`data`、`docs`、`whiteboard`、`design`、`design-system`、`motion`、`page`），支持 `Design System` 品牌规范一键安装与多种原生导出。 |
| **Markdown**（`.md`） | **中间过程文件** | 在简洁版视图默认收入可折叠的「过程与中间文件」次级分组；支持一键 **「转为正式制品」**（升格为 `docs` 精排文档、`slides` 演示稿或单文件 HTML 成品）。 |

- **内网本地图片嵌入显示修复**：
  - 为 `docs` 编辑器与 Capstone 原生 Markdown 预览统一实现受鉴权本地图片解析器：将相对路径（如 `./charts/bus_voltage.png`）与同会话 `resource_id` 图片引用解析为经过成员与工作空间 RBAC 校验的内网只读图片流，并在渲染层阻止任何公网 `http(s)://` 图片外链。
  - 在将 `docs` 或 Markdown 导出为单文件 HTML、PDF 或 DOCX 时，由服务端把内网图片按策略内联（Data URI / 打包内嵌），保证导出后的离线单文件在内网任意终端独立打开不丢图。

---

## 5. 纯 IP 内网双模隔离、零外联安全与鉴权/RBAC 模型

### 5.1 浏览器同主机 Cookie 风险与双模隔离

浏览器中 Cookie 按主机名（Host）共享而不按端口隔离。针对内网纯 IP:端口环境（如 `192.168.72.66:5173/5175/5176`）与可配域名环境，服务启动时按环境变量自动选择隔离模式：

| 模式 | 触发条件 | 隔离机制与安全保障 |
|---|---|---|
| **模式 A：内网纯 IP 隔离模式（默认兜底）** | 未配置独立内容域名（如 `192.168.72.66`、`127.0.0.1`） | ① **受审编辑器壳**：由 `capstone-app` 同源受鉴权代理路径 `/artifacts-ui/` 加载，使用短时单制品票据；② **不可信内容源（`page` HTML、`data` 脚本、幻灯片渲染帧）**：通过专用零 Cookie 内容端口提供，并在服务端**强制剥离并忽略一切传入 `Cookie` 请求头**；前端以 `<iframe sandbox="allow-scripts allow-forms allow-downloads">`（**严禁添加 `allow-same-origin`**）挂载，使其获得浏览器 `null` 不透明源，彻底阻断读取宿主 Cookie、`localStorage` 或发起同源 `/api/v1/*` 请求。 |
| **模式 B：双可注册域名强隔离模式** | 配置独立内容域名 `CAPSTONE_ARTIFACTS_CONTENT_ORIGIN`（如 `https://{id}.artifacts-content.intra`） | 启用原生双可注册域名隔离（App 源与 `{id}` 通配内容源分离）及非法 `Host` 返回 `421` 守卫。 |

### 5.2 零外联硬门禁

1. **全离线容器构建**：`services/capstone-artifacts/Dockerfile` 在构建阶段打入全部 npm 依赖、6 个预编译 `packages/wasm-*/generated/` 引擎、静态编辑器产物及离线中文字体，支持 `linux/amd64` 与 `arm64`，运行期零外网请求。
2. **网络与响应头禁闭**：
   - 容器仅接入 Compose 内部网络，不配置公网出口；
   - 所有内容响应强制下发严格 CSP：
     `default-src 'self' data: blob:; img-src 'self' data: blob:; font-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'self' <CAPSTONE_APP_ORIGIN>;`（交互 `page` 类型按类型清单允许内联脚本时，仍保持 `connect-src 'none'` 或仅限自身受限桥接，严禁任何外部主机）。
3. **高危外联能力拦截**：通过 `capstone-plugin` 的 `guard` 钩子硬性拦截以下动作并返回策略拒绝：
   - 公开链接创建与公网站点发布；
   - 从外部 URL（如 `claude.ai` 或公网地址）导入；
   - 浏览器直连 MCP 连接器或前端直调模型 `sample`。

### 5.3 统一鉴权、RBAC 与多泳道隔离

- **无第二套账号体系**：通过 `capstone-plugin/capstone-auth-plugin.mjs` 对接 `capstone-api`：
  1. 前端打开制品时，先携带当前 Capstone 会话凭证调用 `POST /api/v1/threads/{thread_id}/artifacts/{artifact_id}/session-token`。
  2. `capstone-api` 按当前 `CAPSTONE_AUTH_MODE`（`open` / `operator` / `account` + CSRF）与 `capstone_workspace_members` 校验访问权限；非成员返回 `403`。
  3. 校验通过后签发短时 HMAC-SHA256 签名票据（TTL 10 分钟，载荷绑定 `user_id`、`workspace_id`、`thread_id`、`artifact_id`、`role`、`lane`、`exp`、`jti`）。
  4. `capstone-artifacts` 校验签名、有效期与资源绑定关系，并严格执行 `owner`/`editor` 可写、`viewer` 只读。
- **控制面与数据面密钥分离**：后端服务间内部调用使用独立密钥 `CAPSTONE_ARTIFACTS_CONTROL_TOKEN`（与 `CAPSTONE_GENERAL_CONTROL_TOKEN` 分离），永不下发浏览器或制品页面。
- **共享存储多泳道隔离**：`dky3-dev` 与 `dky3-store`（`canary` / `stable`）使用各自的票据签名密钥与存储隔离前缀，遵循 `deploy/canary_compatibility_guard.py` 增量迁移要求。
- **全操作审计**：通过插件 `on.<event>` 将创建、编辑保存、批注、发布、导出、越权拒绝写入服务端结构化审计日志，日志内严禁输出任何令牌或密钥。

---

## 6. 权威数据注入、PostgreSQL 增量 Schema 与 S3 版本血缘

### 6.1 两大业务链路只读注入契约

1. **数据探索与受审检索链路**：
   - 来自 `reviewed-retrieval` 或 `general-pi` 的版本化结果，由 `capstone-api` 按精确 `ProductRef`（`capstone-product-ref/1`）或 `resource_id + version + digest` 注入到制品的只读数据集（`data` / `sheets` / `slides` / `docs`），并在编辑器 **Sources（数据来源）** 面板展示来源回执、检索时间与快照摘要。
   - **GB 级大资源防爆契约**（对齐 [企业设计基线第 9 节](2026-10-15-enterprise-design-final.md)）：严禁将 GB 级原始文件整包或 base64 塞入浏览器/编辑器内存；仅允许注入经服务端生成的有界聚合表或分页切片（附带原始不可变资源指针以便回溯）。
2. **电网分析链路**：
   - 来自 `pandapower-application` / `pypsa-*` 经 `gridctl` 或 PyPSA Authority 产出的潮流、网损、电压越限、N-1 排名与拓扑快照，通过结构化只读结果投影（携带 `result_id`、`evidence_id`、`model_revision`）注入制品。
3. **来源与加工层显式分离**：
   - 注入数据在制品元数据中标记为 `verified` 只读输入，不支持在编辑层篡改原始权威回执；
   - 上游 `ProductRef` 或电网模型修订发生变更时，制品 Sources 面板自动亮出 **「上游数据已更新（当前引用版本已过期）」**（`gap` 徽章），用户可一键选择重绑或发给主会话重算。

### 6.2 PostgreSQL 增量 Schema（严格兼容金丝雀守卫）

仅使用 `CREATE TABLE IF NOT EXISTS` 与 `CREATE INDEX IF NOT EXISTS` 新增表，不修改现有 `capstone_threads`、`capstone_works`、`capstone_users` 等既有表结构，确保通过 `deploy/canary_compatibility_guard.py` 检查：

```sql
CREATE TABLE IF NOT EXISTS capstone_artifact_folders (
    folder_id text PRIMARY KEY,
    workspace_id text NOT NULL,
    parent_folder_id text REFERENCES capstone_artifact_folders(folder_id) ON DELETE SET NULL,
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 200),
    pinned boolean NOT NULL DEFAULT false,
    sort_order integer NOT NULL DEFAULT 0,
    created_by text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS capstone_artifact_folders_ws_idx
    ON capstone_artifact_folders (workspace_id, parent_folder_id, pinned DESC, sort_order ASC);

CREATE TABLE IF NOT EXISTS capstone_interactive_artifacts (
    artifact_id text PRIMARY KEY,
    workspace_id text NOT NULL,
    thread_id text NOT NULL,
    folder_id text REFERENCES capstone_artifact_folders(folder_id) ON DELETE SET NULL,
    artifact_type text NOT NULL CHECK (
        artifact_type IN ('slides', 'design', 'design-system', 'whiteboard', 'sheets', 'data', 'docs', 'motion', 'page')
    ),
    title text NOT NULL,
    source_file_name text,
    origin_channel text NOT NULL CHECK (origin_channel IN ('main_thread', 'copilot', 'human')),
    origin_attempt_id text,
    origin_copilot_thread_id text,
    lifecycle_state text NOT NULL DEFAULT 'draft' CHECK (
        lifecycle_state IN ('draft', 'published', 'locked', 'archived', 'trashed')
    ),
    pinned boolean NOT NULL DEFAULT false,
    working_revision bigint NOT NULL DEFAULT 1,
    draft_s3_prefix text NOT NULL,
    source_refs_json jsonb NOT NULL DEFAULT '[]'::jsonb,
    latest_published_rev integer NOT NULL DEFAULT 0,
    latest_published_product_ref_json jsonb,
    pending_comment_count integer NOT NULL DEFAULT 0,
    created_by text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    trashed_at timestamptz
);
CREATE INDEX IF NOT EXISTS capstone_interactive_artifacts_thread_idx
    ON capstone_interactive_artifacts (workspace_id, thread_id, lifecycle_state, updated_at DESC);
CREATE INDEX IF NOT EXISTS capstone_interactive_artifacts_folder_idx
    ON capstone_interactive_artifacts (workspace_id, folder_id, pinned DESC, updated_at DESC);

CREATE TABLE IF NOT EXISTS capstone_artifact_revisions (
    artifact_id text NOT NULL REFERENCES capstone_interactive_artifacts(artifact_id) ON DELETE CASCADE,
    revision integer NOT NULL CHECK (revision >= 1),
    note text NOT NULL DEFAULT '',
    bundle_s3_key text NOT NULL,
    bundle_digest text NOT NULL,
    export_format text,
    export_s3_key text,
    export_digest text,
    product_ref_json jsonb,
    source_refs_json jsonb NOT NULL DEFAULT '[]'::jsonb,
    published_by text NOT NULL,
    published_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (artifact_id, revision)
);
```

### 6.3 两层文件存储与不可变发布链

1. **编辑工作副本（Mutable Draft）**：`capstone-artifacts` 本地持久卷承担实时读写与并发 CAS 锁（`base = working_revision`），每次成功写入或编辑空闲窗口异步增量同步至 RustFS S3 私有前缀 `capstone-private/artifacts-drafts/{workspace_id}/{artifact_id}/`，确保容器重建或双泳道切换时不丢草稿。
2. **不可变发布版本（Immutable Snapshot）**：用户点击「保存发布版本」或主会话任务收口交付时，系统执行原子发布：
   - 打包当前完整工作目录为可复编归档（`.oa.zip` + SHA-256），写入 RustFS S3 `capstone-private/artifacts-releases/{workspace_id}/{artifact_id}/v{rev}/bundle.oa.zip`（支持任意历史版本一键还原再编辑）；
   - 生成标准成品导出文件（`.pptx` / `.xlsx` / `.docx` / `.pdf` / `.html` / `.png` + SHA-256），写入 RustFS S3 并登记到 Capstone 现有 `ProductSeries` / `ProductRef`（`capstone-product-ref/1`），保证主会话历史引用、ZIP 打包与降级查看全兼容。

### 6.4 公共与内部契约接口摘要

| 边界 | 路由 / 工具入口 | 用途 |
|---|---|---|
| Thread 制品入口 | `GET/POST /api/v1/threads/{thread_id}/artifacts` | 列举当前会话制品池（支持来源/类型/状态/格式筛选与语义消歧创建） |
| 单制品生命周期 | `PATCH /api/v1/threads/{thread_id}/artifacts/{artifact_id}` | 重命名、置顶、移动目录、锁定/解锁、归档/回收站/10 秒撤销 |
| 准入票据签发 | `POST /api/v1/threads/{thread_id}/artifacts/{artifact_id}/session-token` | RBAC 校验并签发短时单制品编辑/只读令牌 |
| 发布与导出 | `POST .../publish`、`GET .../revisions`、`GET .../export?format=...` | 快照发布写入 `ProductRef`、查看版本历史、受鉴权导出下载 |
| 批注回流与派生 | `POST .../dispatch-comments`、`POST .../from-product` | 批注回流至副驾或主会话；从旧 `成果` / HTML / `.md` 派生正式制品 |
| 工作空间制品库 | `GET /api/v1/workspaces/{workspace}/artifacts`、`GET/POST/PATCH/DELETE .../artifact-folders` | 跨会话制品库检索与 8 层逻辑目录管理 |
| `general-pi` 受管工具 | `capstone_artifact`（`list`, `create`, `read`, `data_op`, `comments`, `export`, `publish`） | `general-pi` 经 `CAPSTONE_ARTIFACTS_CONTROL_TOKEN` 调用，强制携带当前 `thread_id`、`attempt_id` 与显式目标 `artifact_id`（防同名覆盖） |

---

## 7. 仓库目录结构、Compose 拓扑、离线构建与聚焦 CI

### 7.1 目录组织

```text
services/capstone-artifacts/
  upstream/             # Apache-2.0 引入的 open-artifacts 引擎、9 类类型与预编译 WASM
    LICENSE
    NOTICE
    UPSTREAM.md         # 记录锁定上游 Commit SHA 与全部本地裁剪清单
  capstone-host/        # 纯 IP 双模隔离路由、零Cookie内容服务、CSP守卫、?embed=capstone 壳层与 S3 草稿同步
  capstone-plugin/      # @openartifactsai/host-plugin 实现：短时票据鉴权、RBAC、外联禁闭、审计事件
  Dockerfile            # 多阶段全离线构建（linux/amd64 + arm64，内置中文字体与静态编辑器包）

packages/capstone-agent/src/capstone_agent/
  artifacts_bridge.py   # 内部控制客户端、防同名消歧、只读权威数据源注入、S3 不可变发布与 ProductRef 登记
  artifacts_http.py     # /api/v1/threads/*/artifacts* 与 /api/v1/workspaces/*/artifact-* HTTP 路由

packages/capstone-app/src/
  ArtifactStudioWorkspace.tsx   # 右栏「制品工坊」容器、简洁版/完整版管理、?embed=capstone 桥接与全屏协作
  ArtifactCopilotScene.tsx      # 注册 artifact-editor CopilotScene（单一焦点芯片与三类回执卡）

configs/runtime/general-pi/
  skills/capstone-artifacts/    # 受管 Skill 与工具契约配置
```

### 7.2 Compose 编排与环境变量

在 [compose.yaml](../../../compose.yaml) 与 [deploy/intranet/lane-compose.yaml](../../../deploy/intranet/lane-compose.yaml) 中新增 `artifacts` 服务：

- **内部网络与健康检查**：仅暴露给同栈 `api`、`worker-native`、`general-pi` 与 App 反向代理；健康检查使用 `http://127.0.0.1:4900/__open-artifacts/health`。
- **内容隔离端口**：在纯 IP 模式下额外开放零 Cookie 内容服务端口（经 Capstone App 入口映射，严禁读取主站 Cookie）。
- **核心环境变量**：
  - `CAPSTONE_ARTIFACTS_ENABLED`（默认按环境开关开启或灰度）
  - `CAPSTONE_ARTIFACTS_ORIGIN=http://artifacts:4900`
  - `CAPSTONE_ARTIFACTS_CONTROL_TOKEN`（独立于 `CAPSTONE_GENERAL_CONTROL_TOKEN`）
  - `CAPSTONE_ARTIFACTS_TOKEN_SECRET`（与 `dky3-dev` / `dky3-store` 泳道隔离）
  - `CAPSTONE_ARTIFACTS_CONTENT_ORIGIN`（空值时启用纯 IP 模式 A；配置为独立可注册泛解析域名时自动切入模式 B）

### 7.3 聚焦 CI 路由

- 在 GitHub Actions 中新增独立的路径路由 **`capstone-artifacts`**（仅匹配 `services/capstone-artifacts/**`、相关桥接模块与前端组件）。
- 日常开发维持 macOS 聚焦验证（单测、TypeScript 类型检查、CSP/RBAC/防同名回归、Docker 离线构建检查与 `canary_compatibility_guard.py`），不拖慢无关 PR；仅在正式发布基线时纳入双平台全量发布门禁。

---

## 8. 四阶段实施里程碑与验收门禁（M1–M4）

| 阶段 | 范围与核心交付 | 明确验收门禁 |
|---|---|---|
| **M1：底座与安全闭环** | 落地 `services/capstone-artifacts/` 离线构建镜像与 Compose 接入；完成纯 IP 双模隔离、零外联 CSP、票据/RBAC 插件、PG 增量表、RustFS S3 草稿/发布桥；首批打通 `docs`/`slides`/`sheets`/`data` 4 类与共存期「制品工坊」简洁/完整视图 | ① 无公网构建与离线运行通过；② 纯 IP 沙箱零 Cookie 渗透测试通过；③ `viewer` 写/发布返回 `403`；④ `canary_compatibility_guard.py` 通过；⑤ 开启前/后多轮会话首屏加载时间无退化 |
| **M2：全 9 类能力 + 副驾一体 + 格式治理** | 开放全部 9 类 Artifact types（含 `whiteboard`/`design`/`design-system`/`motion`/`page`）；完成 `artifact-editor` 副驾场景（单一焦点芯片 + 三类回执卡）、工作态 B 三栏自适应、同名文件防碰撞逻辑、HTML 单文件一等成品与 `.md` 本地图片内网渲染、以及 `成果 → 工坊` 一键转入 | ① 主会话 / 副驾 / 人工三通道共建同一制品池与热刷新通过；② 多轮同名 `report.md` 独立保留且不串版本；③ HTML 单文件与带图 `.md` 导出离线完整；④ 1440 / 1280 / 390px 实页零溢出 |
| **M3：数据探索与电网权威注入** | 打通 `reviewed-retrieval`、`general-pi` 结果表与 `pandapower`/`pypsa` 权威投影的只读注入；落地 Sources 溯源面板、过期提醒与 GB 级大文件有界切片 | ① 人工/副驾修改后上游 `verified` 证据指纹不变；② 上游版本变更时 Sources 显式提示过期；③ GB 级文件不进入编辑器全量内存 |
| **M4：内网三泳道实测与替换“成果”分页** | 完成 `local-dev` 与 `192.168.72.66`（`dky3-dev` / `canary` / `stable`）滚动上线与试用验收；通过特性开关将右栏 `制品工坊` 与旧 `成果` 合并为统一分页 | ① 历史全部 `ProductRef` 与大文件预览下载 100% 兼容；② `account` 模式与跨端口 Cookie 隔离全端实测通过 |

---

## 9. 风险与缓解措施

| 风险 | 影响 | 缓解措施 |
|---|---|---|
| **纯 IP:端口环境下浏览器共享 Cookie 导致跨站读取** | 交互 `page` HTML 脚本窃取账户登录态 | 强制模式 A：受审壳走 `/artifacts-ui/`，不可信内容走零 Cookie 独立端口（忽略一切 Cookie 头）+ 无 `allow-same-origin` 的 `<iframe sandbox>` + 严格零外联 CSP。 |
| **拖窄/拖宽分栏分隔条时鼠标滑入 iframe 丢事件** | 拖拽卡顿、布局失灵 | 在分隔条 `onPointerDown` 到 `onPointerUp`/`Cancel` 期间，统一为编辑器 iframe 容器置 `pointer-events: none`。 |
| **上游 `open-artifacts` 闭门维护（不接收 PR）** | 本地修改与上游补丁冲突 | 将定制逻辑严格收口在 `capstone-host/` 与 `capstone-plugin/`，尽量不动 `upstream/` 内核；在 `UPSTREAM.md` 登记精确 Commit 与补丁清单。 |
| **重型前端资源拖慢多轮会话首屏** | 违背当前会话打开性能优化成果 | `capstone-artifacts` 前端编辑器独立构建并运行在隔离容器内；`capstone-app` 仅保留轻量宿主壳且严格懒加载。 |
| **GB 级数据文件或高频画布同步撑爆内存** | 容器 OOM 或多泳道数据丢失 | 强制只读切片注入策略（禁止全量 base64）；实时编辑落局部卷 + CAS 防抖同步 RustFS S3，发布才打 `.oa.zip` 快照。 |
| **人工/副驾修改的指标被误认为仿真权威结论** | 电网计算/监管报告口径失真 | 所有注入来源标为 `verified`，人工/副驾层标为 `human_or_copilot_edited`，拒绝向 Kernel/Authority 回写人工数值。 |
