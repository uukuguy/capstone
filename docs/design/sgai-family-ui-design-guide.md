# SGAI 家族前端统一设计说明 — CAPSTONE 实施指南

> **主规范来源**：`application-knowledge-gateway/docs/design-system.md`（Precision Grid Instrument · 一底盘、一光点、四精密仪）
> **适用代码范围**：`packages/capstone-app/src/`、`packages/capstone-app/public/favicon.svg`

---

## 1. 现状诊断与核心收敛目标

经核查 `packages/capstone-app` 源码，当前存在**三代视觉风格并存**的问题：
1. **旧版深黑青（`styles.css`）**：`#081216` / `#0c191d` / `#7cdbc8`，字体偏小、局部过暗；
2. **冷薄荷浅色（`styles-light.css`）**：`#eef3f1` 背景 + `#117b73` 主色 + `#202e29` 深绿灰侧栏（`workspace-navigation`）；
3. **暖纸白工作台（`workbenchChrome.css` / `gatewayMap.css`）**：`#f6f5ef` / `#fffef9` + `#245b47` 森林青 + `#956d2c` 黄铜焦点框。

CAPSTONE 的 `workbenchChrome.css` 与 `gatewayMap.css` 已经非常接近家族最高审美标准，本次统一的核心不是推倒重来，而是 **将三代样式收敛到同一套 `--sg-*` Token 体系**，并与 AKG / Data-Gateway / CAPSTONE-SUPERVISION 共享壳层、徽标语法和五态认知安全语义。

---

## 2. CAPSTONE 专属品牌资产

### 2.1 专属色板（Forest Emerald · 旗舰母体）

| 角色 | Token | 色值 | 说明 |
| --- | --- | --- | --- |
| 家族共享主画布 | `--sg-bg-canvas` | `#f5f6f3` | 统一 `styles-light.css` 的 `#eef3f1` 与 `workbenchChrome.css` 的 `#f6f5ef` |
| 面板主表面 | `--sg-bg-surface` | `#ffffff` | 统一卡片与对话框底色（替代 `#fffef9` 与 `#f8faf9` 混用） |
| 家族共享深岩青侧栏 | `--sg-rail-bg` | `#101e26` | 收敛 `.workspace-navigation` 的 `#202e29` 为全家族深岩青 |
| 家族共享光点 | `--sg-brand-pulse` | `#6ad7c3` | 侧栏激活左指示条、在线状态灯、徽标核心 |
| **CAPSTONE 专属主色** | `--sg-accent` | **`#1f6b54`** | 森林青（主按钮、激活 Tab、图谱焦点描边） |
| 主色 Hover / Deep | `--sg-accent-hover` | `#165240` | 按钮悬停与深强调 |
| 主色柔和底 | `--sg-accent-soft` | `#eaf4f0` | 选中项、标签柔和底 |
| 焦点环 | `--sg-focus` | `#1f6b54` / `rgba(31,107,84,0.24)` | 统一 `styles-light.css` 绿框与 `workbenchChrome.css` 黄铜框 |

### 2.2 徽标升级：`packages/capstone-app/public/favicon.svg` & `AppHeader.tsx`

保留 CAPSTONE 标志性的 **旋转 2×2 Keystone Grid** 几何符号，消除原 `#0F1D24 → #17493B` 偏黑底色，直接替换为全家族完全一致的 **宝石青绿底板（`#165965 → #16686B → #1B7D6E`，`rx="14"`、`1.6px` `#8BE5D4` 薄荷渐隐边）**：

```xml
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" fill="none">
  <defs>
    <linearGradient id="cap-bg" x1="4" y1="4" x2="60" y2="60" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#165965"/>
      <stop offset="52%" stop-color="#16686B"/>
      <stop offset="100%" stop-color="#1B7D6E"/>
    </linearGradient>
    <linearGradient id="cap-rim" x1="8" y1="6" x2="56" y2="58" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#8BE5D4" stop-opacity="0.62"/>
      <stop offset="100%" stop-color="#8BE5D4" stop-opacity="0.22"/>
    </linearGradient>
  </defs>
  <rect x="1" y="1" width="62" height="62" rx="14" fill="url(#cap-bg)"/>
  <rect x="1.25" y="1.25" width="61.5" height="61.5" rx="13.5" stroke="url(#cap-rim)" stroke-width="1.6"/>
  <g transform="rotate(-16 32 32)" stroke="#FFFEF9" stroke-width="2.6" stroke-linejoin="round">
    <rect x="17" y="17" width="12" height="12" rx="2.4" fill="#7CEAD6" stroke="#7CEAD6"/>
    <rect x="35" y="17" width="12" height="12" rx="2.4" fill="none"/>
    <rect x="17" y="35" width="12" height="12" rx="2.4" fill="none"/>
    <rect x="35" y="35" width="12" height="12" rx="2.4" fill="none" stroke-opacity="0.58"/>
  </g>
</svg>
```

`AppHeader.tsx` 中的 `KeystoneMark` 与 `favicon.svg` 保持完全同源；左侧品牌头升级为全家族统一的**三段分层品牌头**（通栏 `1px` 底线，`WORKSPACE` 工作区切换条独立置于底线下方）：
1. **顶行 `.rail-bar`**（`26px` 高）：左 `SGAI` 家族眉标（`10px; font-weight: 700; letter-spacing: 0.22em; color: rgba(147, 170, 180, 0.56)`），右双控钮（`26×26px` `PanelLeftClose/Open` + `×`）；
2. **中行 `.brand-row`**（`196px` 全宽无遮挡）：`28×28px` 徽标 + 统一中文主标题 **`智能体工作台`**（`15.5px; font-weight: 800; font-synthesis-weight: auto; letter-spacing: 0.04em; white-space: nowrap; color: #ffffff; -webkit-text-stroke: 0.38px currentColor`，浏览器 `<title>` 统一为 `智能体工作台 · <部署标签>`，无部署标签时回退为 `智能体工作台`，历史兼容入口保留 `<页面> · 智能体工作台 · <部署标签>`）；
3. **底行 `.brand-sub`**：满宽纯英文大写副标 **`CAPSTONE · AGENT WORKBENCH`**（`10px; font-weight: 600; letter-spacing: 0.08em`）；`56px` 紧凑态隐藏 `SGAI`、关闭钮与文字，仅纵向居中保留 `[◧]` 与 `28×28px` 徽标。

---

## 3. 壳层与交互对齐清单

1. **三态统一侧栏（`workspaceNavigation.css`）**：
   - 标准宽度对齐家族基准：**`224px` 展开 ↔ `56px` 紧凑 ↔ `0px` 完全收起**（并延续 `<= 1100px` 抽屉断点）；
   - 顶栏左侧常驻 **三横 `≡` 汉堡钮** 用于完全展开/收起侧栏，侧栏右上角提供 `PanelLeftClose/Open`（宽窄切换）与 `×` 关闭钮；
   - 侧栏背景由 `#202e29` 统一到 `#101e26`，激活项采用 `#1f3947` + 左侧 `3px` `--sg-brand-pulse`（`#6ad7c3`）。
   - 底部 `.workspace-navfoot` 继续承载环境、版本号（`WorkspaceBuildStatus`）与可选的兄弟系统跳转（AKG / Data-Gateway / Supervision）。
2. **48px 粘性顶栏（`.workspace-topbar`）**：
   - 将高度收敛为全家族统一的 `48px`，背景使用 `--sg-bg-topbar`（`rgba(253, 253, 249, 0.94)` + `backdrop-filter: blur(10px)`）。
   - 面包屑与全局 `⌘K` 命令面板保持现行优良体验（`wave4Workbench.css` 已具备 `⌘K` 触发器，对齐统一的圆角 `8px` 与按键样式）。
3. **思维导图与工作台一致性（`gatewayMap.css`）**：
   - `gatewayMap.css` 已启发了 AKG 的聚焦脑图分页与访问历史设计；后续将 `--mm-canvas` / `--mm-surface` / `--mm-emerald` 指向 `--sg-*` 变量，并对齐 AKG 的**连线语义中点胶囊**与**实体色保留**（焦点节点保留自身类别色带，不再覆盖为纯色大块）。
4. **五态认知安全徽章落地**：
   - 在 Thread 输出证据条、对齐检查点（`AlignmentCheckpointCard.css`）、工具调用追踪（`processCallTrace.css`）中引入统一 5 态语义类：
     - `verified`（已核验实据 `#0f6f52 / #e7f6f0`）
     - `knowledge-only`（知识参考不可直调 `#254b94 / #edf2fd`）
     - `synthetic`（沙箱/演练 `#5d40a4 / #f3effc`）
     - `gap`（待确认缺口 `#94560a / #fef4e2`）
     - `blocked`（阻断/失败 `#b0312b / #fdeceb`）

---

## 4. 文件级渐进迁移路径（不破坏既有行为）

| 阶段 | 目标文件 | 改动内容 |
| --- | --- | --- |
| **P1** | 新增 `packages/capstone-app/src/sgai-tokens.css` | 引入 `--sg-*` 共享变量 + CAPSTONE `#1f6b54` 主色与 `[data-theme="dark"]` 映射 |
| **P1** | `packages/capstone-app/public/favicon.svg` & `AppHeader.tsx` | 更新为家族同源 `Keystone Grid` 64×64 SVG 徽标 |
| **P2** | `styles-light.css` & `workspaceNavigation.css` | 将顶栏高度收至 `48px`、侧栏宽度对齐 `224px / 56px / 0px`、底色用 `--sg-rail-*`、画布映射 `--sg-bg-canvas` |
| **P2** | `workbenchChrome.css` & `gatewayMap.css` | 将 `--wb-*` / `--mm-*` 别名映射到 `--sg-*`，保留布局结构零回归 |
| **P3** | `styles.css`（遗留暗色 CSS） | 逐步将硬编码色值映射至 `[data-theme="dark"]` 变量，消除两套暗色值冲突 |
| **P3** | `AlignmentCheckpointCard.css` & `briefReview.css` | 统一为 5 态认知安全徽章与标准卡片圆角 `10px` |

---

## 5. 验收标准

- [ ] Thread 主工作台、Gateway 导图、Brief Review 与旧版暗色视图切换时无背景色跳跃。
- [ ] 多标签页同时打开 CAPSTONE / AKG / Data-Gateway / Supervision 时，Favicon 与主按钮色一眼可分，且壳层结构一致。
- [ ] `prefers-reduced-motion` 与键盘 `:focus-visible` 在所有弹层、分栏拖拽条及图谱节点上均清晰可用。
