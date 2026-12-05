# Enterprise Workbench Wave 1 ("成果"工作台 + 共享暖纸壳 + 一键布局预设 + 有界 ZIP 打包) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver Wave 1 of the unified enterprise workbench redesign: shared Editorial Warm Paper workbench chrome (`WorkbenchShell`, `WorkbenchInspectorDrawer`), one-click desktop layout presets (`完整三栏` / `对半两栏` / `中宽右栏` / `右栏全屏`), right-panel tab governance (remove permanent `process-products`, fold `deliveries` into drawer, pin `debug` strictly last), the refactored 「成果」 multi-format workbench, and the bounded backend ZIP bundle endpoint.

**Architecture:** Build a zero-CLS, full-height `@container`-responsive shell (`workbenchChrome.css` + `WorkbenchShell` + `WorkbenchInspectorDrawer`) synchronized with `GatewayMap.css` tokens, eliminate fragile `:has(iframe)` / `:has(.pptx-preview)` DOM overrides in `threadProducts.css`, decompose `ThreadProductsWorkspace` into `ProductDirectoryRail`, `ProductPreviewStage`, and `ProductInspectorDrawer`, expose atomic `setOpen` on `WorkspaceNavigationContext` for `WorkspaceLayoutPresets`, and add a bounded streaming `POST /api/v1/threads/{thread_id}/products/bundle` endpoint in `capstone_agent.thread_products` without modifying any PostgreSQL schema.

**Tech Stack:** React 19, TypeScript, Vite, CSS Container Queries (`@container`), Lucide SVG icons, Vitest + Testing Library, FastAPI / Starlette, Python `zipfile`, Pytest, Playwright.

## Global Constraints

- Design tokens must match `packages/capstone-app/src/gatewayMap.css` (`--wb-ink: #1f332b`, `--wb-ink-strong: #15251e`, `--wb-muted: #55645c`, `--wb-paper: #f4f3ed`, `--wb-canvas: #f6f5ef`, `--wb-surface: #fffef9`, `--wb-line: #d6dcd0`, `--wb-line-soft: #e4e8de`, `--wb-emerald: #245b47`, `--wb-emerald-deep: #1d392d`, `--wb-emerald-soft: #eaf1ec`, `--wb-slate: #345678`, `--wb-slate-soft: #eaf0f7`, `--wb-brass: #8a6220`, `--wb-brass-soft: #f5efe2`, `--wb-danger: #9e3628`, `--wb-danger-soft: #fbeee9`, `--wb-focus: #9a712e`).
- Use inline/Lucide SVG icons only — zero emoji anywhere in UI or strings. Maintain WCAG AA contrast (`>= 4.5:1`), visible `:focus-visible` outlines, and `@media (prefers-reduced-motion: reduce)`.
- Preserve all security & authority invariants: `parseProductResolution` SHA-256 verification, `historical_only` isolation, HTML `srcDoc` CSP sandbox, `thread_id` authorization, and `deploy/canary_compatibility_guard.py` zero-SQL-breakage compliance.
- Bundle limits: `1 <= len(refs) <= 50` (deduplicated by `product_id`), `origin in {'native_file', 'task_delivery'}` only, max `104_857_600` bytes (100 MiB) uncompressed total, SHA-256 verified against persisted store, sanitized deduplicated ZIP member filenames via `PurePosixPath(name).name`, `Cache-Control: private, no-store`, `X-Content-Type-Options: nosniff`.
- Keep all existing `packages/capstone-app` public test contracts passing (`npm run check`, `npm run build`, focused `vitest run`) and backend pytest suites green.

---

## File Structure

| Action | File Path | Responsibility |
| --- | --- | --- |
| Create | `packages/capstone-app/src/workbenchChrome.css` | Shared Editorial Warm Paper tokens, full-height flex shell, 3 `@container workbench-pane` breakpoints (`<640px`, `640–959px`, `>=960px`), rail, narrow picker, drawer, and preset button styles |
| Create | `packages/capstone-app/src/WorkbenchShell.tsx` | Reusable full-height container with topbar, collapsible left rail / auto-closing narrow picker, and primary reading stage |
| Create | `packages/capstone-app/src/WorkbenchInspectorDrawer.tsx` | Responsive inspector drawer (bottom floating sheet `<640px`, right slide-over `640–959px`, docked `320px` pane `>=960px`) with `Escape` close and focus restoration |
| Create | `packages/capstone-app/src/WorkbenchShell.test.tsx` | Unit/a11y tests for `WorkbenchShell` + `WorkbenchInspectorDrawer` (`Escape` focus return, narrow auto-close, tab switching) |
| Create | `packages/capstone-app/src/WorkspaceLayoutPresets.tsx` | One-click layout preset switcher (`三栏` / `对半` / `宽右` / `全屏`) with deviation detection and narrow-screen hiding |
| Modify | `packages/capstone-app/src/workspaceNavigationContext.ts` | Add optional `setOpen?: (open: boolean) => void` to `WorkspaceNavigationState` |
| Modify | `packages/capstone-app/src/WorkspaceNavigationFrame.tsx` | Expose `setOpen: changeOpen` in `WorkspaceNavigationContext.Provider` |
| Modify | `packages/capstone-app/src/ThreadWorkspace.tsx` | Mount `WorkspaceLayoutPresets` in right-panel header bar (`WorkspaceProducts` actions), replacing bare `RotateCcw`; drive `share`, `expanded`, and `sharedNavigation?.setOpen` atomically |
| Modify | `packages/capstone-app/src/ThreadWorkspace.test.tsx` | Add tests verifying all 4 one-click layout presets (`three-column`, `split-half`, `wide-right`, `fullscreen`) and drag-deviation deselect |
| Modify | `packages/capstone-app/src/ThreadWorkAdapter.tsx` | Remove permanent `process-products` tab when `client.supportsProductIndex` is true, remove dynamic `deliveries` tab in favor of drawer adoption, move `debug` strictly to end of `resourceViews`, pass `onAdopt` / `terminalRevision` into `ThreadProductsWorkspace` |
| Create | `packages/capstone-app/src/ThreadWorkAdapter.tabs.test.tsx` | Verify canonical right-panel tab order (`task-plan`, `gateway-map`, `instruction-context`, `products`, `debug` last) and absence of `process-products` when `supportsProductIndex` is true |
| Modify | `packages/capstone-agent/src/capstone_agent/thread_products.py` | Add `bundle_products()` and `POST /api/v1/threads/{thread_id}/products/bundle` route (`capstone-product-bundle-request/1`) |
| Create | `packages/capstone-agent/tests/test_product_bundle_http.py` | Pytest coverage for auth, cross-thread rejection, 50-ref limit, 100 MiB limit, disallowed origins, SHA-256 mismatch rejection, traversal sanitization, duplicate filename disambiguation, and valid ZIP streaming |
| Modify | `packages/capstone-app/src/threadHttpTransport.ts` | Add `downloadProductsBundle(threadId, refs, bundleName?, signal?)` returning `{ blob, fileName }` |
| Modify | `packages/capstone-app/src/threadClient.ts` | Expose `supportsProductBundle` and `downloadProductsBundle` on `CapstoneThreadClient` |
| Modify | `packages/capstone-app/src/threadProductsTransport.test.ts` | Unit tests for `downloadProductsBundle` request shape (`capstone-product-bundle-request/1`), error propagation, and filename extraction |
| Create | `packages/capstone-app/src/ProductDirectoryRail.tsx` | Search, type filter pills, semantic groups (`任务交付` / `主要产物` / `支撑图表与数据` / `过程产物与记录` / `历史版本`), format icons/badges, `byte_size` display, multi-select ZIP bundle bar |
| Create | `packages/capstone-app/src/ProductDirectoryRail.test.tsx` | Unit tests for search, type filtering, multi-select bundle button state, and narrow selection callback |
| Create | `packages/capstone-app/src/ProductPreviewStage.tsx` | Unified document header across all formats (including HTML/PDF/fullscreen PPTX), direct `download_url` link, Markdown `72ch` prose + collapsible TOC (`headings >= 3`), image/SVG zoom controls, `NativeFileContent` & `ResultProjectionCard` hosting |
| Create | `packages/capstone-app/src/ProductPreviewStage.test.tsx` | Unit tests for Markdown TOC, SVG zoom controls, direct `download_url` link vs blob fallback, and full-format unified header |
| Create | `packages/capstone-app/src/ProductInspectorDrawer.tsx` | 3-tab drawer (`版本与采用`, `来源与依据`, `局部引用`) hosting refactored `ProductComparison`, `ResourceReadSources`, `ProductParagraphPicker`, and `TaskDeliveriesWorkspace` adoption |
| Create | `packages/capstone-app/src/ProductInspectorDrawer.test.tsx` | Unit tests for 3-tab switching, adoption controls, and coverage/source rendering |
| Modify | `packages/capstone-app/src/ProductComparison.tsx`, `ResourceReadSources.tsx`, `ProductParagraphPicker.tsx` | Align presentation to warm-paper cards, human-readable coverage bars, and collapsed UUID/SHA technical details while preserving existing test semantics |
| Modify | `packages/capstone-app/src/ThreadProductsWorkspace.tsx`, `packages/capstone-app/src/threadProducts.css`, `packages/capstone-app/src/ThreadProductsWorkspace.test.tsx` | Wire `WorkbenchShell` + `ProductDirectoryRail` + `ProductPreviewStage` + `ProductInspectorDrawer` + bundle download; remove `:has(iframe)` / `:has(.pptx-preview)` hacks; update & expand workspace tests |

---

### Task 1: Shared Warm-Paper Workbench Shell & Inspector Drawer

**Files:**
- Create: `packages/capstone-app/src/workbenchChrome.css`
- Create: `packages/capstone-app/src/WorkbenchShell.tsx`
- Create: `packages/capstone-app/src/WorkbenchInspectorDrawer.tsx`
- Test: `packages/capstone-app/src/WorkbenchShell.test.tsx`

**Interfaces:**
- Produces:
  - `WorkbenchShell(props: { className?: string; ariaLabel: string; topbar?: ReactNode; documentHeader?: ReactNode; railHeader?: ReactNode; railContent?: ReactNode; railFooter?: ReactNode; railOpen?: boolean; onRailOpenChange?: (open: boolean) => void; narrowSummary?: ReactNode; narrowOpen?: boolean; onNarrowOpenChange?: (open: boolean) => void; inspector?: ReactNode; inspectorOpen?: boolean; footer?: ReactNode; children: ReactNode })`
  - `WorkbenchInspectorDrawer(props: { open: boolean; title: string; onClose: () => void; returnFocusTo?: RefObject<HTMLElement | null>; tabs?: readonly { id: string; label: string; badge?: string | number }[]; selectedTab?: string; onSelectTab?: (id: string) => void; children: ReactNode })`

- [ ] **Step 1: Write the failing test**

Create `packages/capstone-app/src/WorkbenchShell.test.tsx`:
```tsx
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useRef, useState } from 'react'
import WorkbenchShell from './WorkbenchShell'
import WorkbenchInspectorDrawer from './WorkbenchInspectorDrawer'

afterEach(() => cleanup())

function Harness() {
  const triggerRef = useRef<HTMLButtonElement>(null)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [narrowOpen, setNarrowOpen] = useState(false)
  const [tab, setTab] = useState('versions')
  return (
    <WorkbenchShell
      ariaLabel="测试工作台"
      narrowSummary={<span>当前文件</span>}
      narrowOpen={narrowOpen}
      onNarrowOpenChange={setNarrowOpen}
      railContent={<button type="button" onClick={() => setNarrowOpen(false)}>条目A</button>}
      documentHeader={<button ref={triggerRef} type="button" onClick={() => setDrawerOpen(v => !v)}>打开检视</button>}
      inspectorOpen={drawerOpen}
      inspector={
        <WorkbenchInspectorDrawer
          open={drawerOpen}
          title="产物检视与治理"
          onClose={() => setDrawerOpen(false)}
          returnFocusTo={triggerRef}
          tabs={[
            { id: 'versions', label: '版本与采用', badge: 2 },
            { id: 'sources', label: '来源与依据' },
          ]}
          selectedTab={tab}
          onSelectTab={setTab}
        >
          <div>{tab === 'versions' ? '版本内容' : '来源内容'}</div>
        </WorkbenchInspectorDrawer>
      }
    >
      <div>主阅读区</div>
    </WorkbenchShell>
  )
}

it('switches inspector tabs and returns focus on Escape', () => {
  render(<Harness />)
  const trigger = screen.getByRole('button', { name: '打开检视' })
  fireEvent.click(trigger)
  expect(screen.getByRole('complementary', { name: '产物检视与治理' })).toBeTruthy()
  expect(screen.getByText('版本内容')).toBeTruthy()

  fireEvent.click(screen.getByRole('tab', { name: '来源与依据' }))
  expect(screen.getByText('来源内容')).toBeTruthy()

  fireEvent.keyDown(document, { key: 'Escape' })
  expect(screen.queryByRole('complementary', { name: '产物检视与治理' })).toBeNull()
  expect(document.activeElement).toBe(trigger)
})

it('toggles the narrow picker popover and closes on selection', () => {
  render(<Harness />)
  const pickerBtn = screen.getByRole('button', { name: /当前文件/ })
  expect(pickerBtn.getAttribute('aria-expanded')).toBe('false')
  fireEvent.click(pickerBtn)
  expect(pickerBtn.getAttribute('aria-expanded')).toBe('true')
  const items = screen.getAllByRole('button', { name: '条目A' })
  fireEvent.click(items[items.length - 1])
  expect(pickerBtn.getAttribute('aria-expanded')).toBe('false')
})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd packages/capstone-app && npx vitest run src/WorkbenchShell.test.tsx`
Expected: FAIL with `Cannot find module './WorkbenchShell'`

- [ ] **Step 3: Implement `workbenchChrome.css`, `WorkbenchShell.tsx`, and `WorkbenchInspectorDrawer.tsx`**

Create `packages/capstone-app/src/workbenchChrome.css`:
```css
/* Shared Editorial Warm Paper Workbench Chrome (aligned with gatewayMap.css) */
.workspace-product-paper:has(> .wb-root) {
  height: 100%;
  min-height: 0;
  padding: 0;
  border: 0;
  box-shadow: none;
}

.wb-root {
  --wb-ink: #1f332b;
  --wb-ink-strong: #15251e;
  --wb-muted: #55645c;
  --wb-paper: #f4f3ed;
  --wb-canvas: #f6f5ef;
  --wb-surface: #fffef9;
  --wb-line: #d6dcd0;
  --wb-line-soft: #e4e8de;
  --wb-emerald: #245b47;
  --wb-emerald-deep: #1d392d;
  --wb-emerald-soft: #eaf1ec;
  --wb-slate: #345678;
  --wb-slate-soft: #eaf0f7;
  --wb-brass: #8a6220;
  --wb-brass-soft: #f5efe2;
  --wb-danger: #9e3628;
  --wb-danger-soft: #fbeee9;
  --wb-focus: #9a712e;
  --wb-font-sans: Inter, -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
  --wb-font-mono: "SF Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;

  flex: 1;
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: var(--wb-canvas);
  color: var(--wb-ink);
  font-family: var(--wb-font-sans);
  container-type: inline-size;
  container-name: workbench-pane;
  position: relative;
  overflow: hidden;
  -webkit-font-smoothing: antialiased;
}
.wb-root *, .wb-root *::before, .wb-root *::after { box-sizing: border-box; }
.wb-root :focus-visible { outline: 2px solid var(--wb-focus); outline-offset: 2px; }

.wb-topbar, .wb-doc-head {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  padding: 8px 12px;
  background: rgba(255, 254, 249, 0.96);
  border-bottom: 1px solid var(--wb-line-soft);
  z-index: 10;
}

.wb-body { flex: 1; min-height: 0; display: flex; position: relative; overflow: hidden; }
.wb-rail {
  flex: none;
  width: 248px;
  background: var(--wb-surface);
  border-right: 1px solid var(--wb-line);
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}
.wb-rail-head { flex: none; padding: 10px 10px 8px; border-bottom: 1px solid var(--wb-line-soft); display: grid; gap: 7px; }
.wb-rail-scroll { flex: 1; min-height: 0; overflow-y: auto; padding: 8px; overscroll-behavior: contain; }
.wb-rail-foot { flex: none; padding: 8px 10px; border-top: 1px solid var(--wb-line-soft); background: #f9faf5; display: flex; align-items: center; justify-content: space-between; gap: 8px; }

.wb-narrow-picker { display: none; position: relative; flex: none; }
.wb-narrow-trigger {
  width: 100%;
  min-height: 36px;
  padding: 6px 10px;
  border: 0;
  border-bottom: 1px solid var(--wb-line);
  background: #f3f6f1;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  text-align: left;
  font-size: 12px;
  color: var(--wb-ink-strong);
  cursor: pointer;
}
.wb-narrow-popover {
  position: absolute;
  top: 100%;
  left: 0;
  right: 0;
  max-height: min(62dvh, 420px);
  background: var(--wb-surface);
  border-bottom: 1px solid var(--wb-line);
  box-shadow: 0 14px 28px rgba(21, 37, 30, 0.16);
  z-index: 30;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.wb-stage-col { flex: 1; min-width: 0; min-height: 0; display: flex; flex-direction: column; overflow: hidden; }
.wb-stage {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 14px;
  overscroll-behavior: contain;
}
.wb-stage > * { min-width: 0; max-width: 100%; }
.wb-stage > * > * { min-width: 0; }
.wb-footer { flex: none; padding: 6px 12px; font-size: 11px; color: var(--wb-muted); border-top: 1px solid var(--wb-line-soft); background: #fafaf4; }

.wb-inspector {
  background: var(--wb-surface);
  border-left: 1px solid var(--wb-line);
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}
.wb-inspector-head {
  flex: none;
  padding: 10px 12px;
  border-bottom: 1px solid var(--wb-line-soft);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.wb-inspector-tabs {
  flex: none;
  display: flex;
  gap: 4px;
  padding: 6px 10px 0;
  border-bottom: 1px solid var(--wb-line-soft);
  background: #fafaf4;
}
.wb-inspector-tab {
  padding: 6px 8px;
  border: 0;
  border-bottom: 2px solid transparent;
  background: transparent;
  color: var(--wb-muted);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.wb-inspector-tab[aria-selected="true"] { color: var(--wb-emerald); border-bottom-color: var(--wb-emerald); font-weight: 600; }
.wb-inspector-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 12px;
  display: grid;
  gap: 10px;
  align-content: start;
  font-size: 12px;
  line-height: 1.58;
}

.wb-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 9px;
  border-radius: 6px;
  border: 1px solid var(--wb-line);
  background: var(--wb-surface);
  color: var(--wb-ink);
  font-size: 11.5px;
  font-weight: 500;
  white-space: nowrap;
  text-decoration: none;
  cursor: pointer;
}
.wb-btn:hover { background: var(--wb-emerald-soft); border-color: #b7cbbd; }
.wb-btn.is-primary { background: var(--wb-emerald); border-color: var(--wb-emerald); color: #fffef9; }
.wb-btn.is-primary:hover { background: var(--wb-emerald-deep); }
.wb-btn[aria-pressed="true"]:not(.is-primary) { background: var(--wb-emerald-soft); border-color: var(--wb-emerald); color: var(--wb-emerald-deep); }
.wb-btn:disabled { opacity: 0.48; cursor: not-allowed; }
.wb-icon-btn {
  width: 29px;
  height: 29px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  color: var(--wb-muted);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  cursor: pointer;
}
.wb-icon-btn:hover { background: var(--wb-emerald-soft); color: var(--wb-ink-strong); }
.wb-badge {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 6px;
  border-radius: 4px;
  font-size: 10.5px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  flex-shrink: 0;
  background: var(--wb-emerald-soft);
  color: var(--wb-emerald-deep);
}
.wb-badge.is-slate { background: var(--wb-slate-soft); color: var(--wb-slate); }
.wb-badge.is-brass { background: var(--wb-brass-soft); color: var(--wb-brass); }
.wb-badge.is-danger { background: var(--wb-danger-soft); color: var(--wb-danger); }

.wb-card {
  background: var(--wb-surface);
  border: 1px solid var(--wb-line);
  border-radius: 8px;
  padding: 10px 12px;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
  gap: 7px;
}
.wb-card-title { font-size: 12px; font-weight: 600; color: var(--wb-ink-strong); display: flex; align-items: center; justify-content: space-between; gap: 6px; flex-wrap: wrap; }

/* In-app one-click layout preset control */
.workspace-layout-presets {
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 2px;
  border-radius: 7px;
  background: #eef1ea;
  border: 1px solid #d6dcd0;
}
.workspace-layout-preset {
  padding: 3px 7px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: #55645c;
  font: inherit;
  font-size: 11px;
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
}
.workspace-layout-preset:hover { color: #15251e; }
.workspace-layout-preset[aria-pressed="true"] {
  background: #fffef9;
  color: #1d392d;
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(21, 37, 30, 0.08);
}
@media (max-width: 760px) {
  .workspace-layout-preset.is-desktop-split { display: none; }
}

@container workbench-pane (max-width: 639px) {
  .wb-rail { display: none; }
  .wb-rail-toggle { display: none !important; }
  .wb-narrow-picker { display: block; }
  .wb-body { flex-direction: column; }
  .wb-doc-btn span.wb-btn-label { display: none; }
  .wb-doc-btn { padding: 5px 8px; }
  .wb-inspector {
    position: absolute;
    left: 10px;
    right: 10px;
    bottom: 10px;
    width: auto;
    max-height: 58%;
    border: 1px solid var(--wb-line);
    border-radius: 12px;
    background: rgba(255, 254, 249, 0.96);
    backdrop-filter: blur(10px);
    box-shadow: 0 12px 32px rgba(21, 37, 30, 0.18);
    z-index: 25;
  }
  .wb-stage.is-drawer-open { scroll-padding-bottom: 240px; padding-bottom: 220px; }
}
@container workbench-pane (min-width: 640px) and (max-width: 959px) {
  .wb-rail { width: 228px; }
  .wb-inspector {
    position: absolute;
    top: 0;
    right: 0;
    bottom: 0;
    width: 320px;
    box-shadow: -8px 0 24px rgba(21, 37, 30, 0.12);
    z-index: 25;
  }
}
@container workbench-pane (min-width: 960px) {
  .wb-inspector { position: static; width: 320px; flex: none; }
}
@media (prefers-reduced-motion: reduce) {
  .wb-root *, .wb-root *::before, .wb-root *::after { transition: none !important; animation: none !important; scroll-behavior: auto !important; }
}
```

Create `packages/capstone-app/src/WorkbenchShell.tsx`:
```tsx
import { useId, type ReactNode } from 'react'
import { ChevronDown } from 'lucide-react'
import './workbenchChrome.css'

export default function WorkbenchShell({
  className = '',
  ariaLabel,
  topbar,
  documentHeader,
  railHeader,
  railContent,
  railFooter,
  railOpen = true,
  narrowSummary,
  narrowOpen = false,
  onNarrowOpenChange,
  inspector,
  inspectorOpen = false,
  footer,
  children,
}: {
  className?: string
  ariaLabel: string
  topbar?: ReactNode
  documentHeader?: ReactNode
  railHeader?: ReactNode
  railContent?: ReactNode
  railFooter?: ReactNode
  railOpen?: boolean
  narrowSummary?: ReactNode
  narrowOpen?: boolean
  onNarrowOpenChange?: (open: boolean) => void
  inspector?: ReactNode
  inspectorOpen?: boolean
  footer?: ReactNode
  children: ReactNode
}) {
  const narrowId = useId()
  return (
    <section className={`wb-root${className ? ` ${className}` : ''}`} aria-label={ariaLabel}>
      {narrowSummary && (
        <div className="wb-narrow-picker">
          <button
            type="button"
            className="wb-narrow-trigger"
            aria-expanded={narrowOpen}
            aria-controls={narrowId}
            onClick={() => onNarrowOpenChange?.(!narrowOpen)}
          >
            <span style={{ minWidth: 0, display: 'flex', alignItems: 'center', gap: 6, flex: 1 }}>
              {narrowSummary}
            </span>
            <ChevronDown size={14} aria-hidden="true" />
          </button>
          {narrowOpen && (
            <div id={narrowId} className="wb-narrow-popover">
              {railHeader && <div className="wb-rail-head">{railHeader}</div>}
              <div className="wb-rail-scroll">{railContent}</div>
              {railFooter && <div className="wb-rail-foot">{railFooter}</div>}
            </div>
          )}
        </div>
      )}
      {topbar && <header className="wb-topbar">{topbar}</header>}
      {documentHeader && <header className="wb-doc-head">{documentHeader}</header>}
      <div className="wb-body">
        {railOpen && railContent !== undefined && (
          <aside className="wb-rail" aria-label={`${ariaLabel}目录`}>
            {railHeader && <div className="wb-rail-head">{railHeader}</div>}
            <div className="wb-rail-scroll">{railContent}</div>
            {railFooter && <footer className="wb-rail-foot">{railFooter}</footer>}
          </aside>
        )}
        <div className="wb-stage-col">
          <div className={`wb-stage${inspectorOpen ? ' is-drawer-open' : ''}`}>
            {children}
          </div>
          {footer && <div className="wb-footer">{footer}</div>}
        </div>
        {inspectorOpen && inspector}
      </div>
    </section>
  )
}
```

Create `packages/capstone-app/src/WorkbenchInspectorDrawer.tsx`:
```tsx
import { useEffect, useId, type ReactNode, type RefObject } from 'react'
import { X } from 'lucide-react'

export type InspectorDrawerTab = {
  id: string
  label: string
  badge?: string | number
}

export default function WorkbenchInspectorDrawer({
  open,
  title,
  onClose,
  returnFocusTo,
  tabs,
  selectedTab,
  onSelectTab,
  children,
}: {
  open: boolean
  title: string
  onClose: () => void
  returnFocusTo?: RefObject<HTMLElement | null>
  tabs?: readonly InspectorDrawerTab[]
  selectedTab?: string
  onSelectTab?: (id: string) => void
  children: ReactNode
}) {
  const headingId = useId()
  useEffect(() => {
    if (!open) return
    const handleKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      event.preventDefault()
      event.stopPropagation()
      onClose()
      returnFocusTo?.current?.focus({ preventScroll: true })
    }
    document.addEventListener('keydown', handleKey, true)
    return () => document.removeEventListener('keydown', handleKey, true)
  }, [open, onClose, returnFocusTo])

  if (!open) return null
  return (
    <aside className="wb-inspector" aria-labelledby={headingId}>
      <header className="wb-inspector-head">
        <strong id={headingId} style={{ fontSize: 12.5 }}>{title}</strong>
        <button
          type="button"
          className="wb-icon-btn"
          aria-label={`关闭${title}`}
          title="关闭 (Esc)"
          onClick={() => {
            onClose()
            returnFocusTo?.current?.focus({ preventScroll: true })
          }}
        >
          <X size={15} aria-hidden="true" />
        </button>
      </header>
      {tabs && tabs.length > 0 && (
        <div className="wb-inspector-tabs" role="tablist" aria-label={`${title}分栏`}>
          {tabs.map(tab => (
            <button
              key={tab.id}
              type="button"
              role="tab"
              className="wb-inspector-tab"
              aria-selected={tab.id === selectedTab}
              onClick={() => onSelectTab?.(tab.id)}
            >
              <span>{tab.label}</span>
              {tab.badge !== undefined && <span className="wb-badge is-slate">{tab.badge}</span>}
            </button>
          ))}
        </div>
      )}
      <div className="wb-inspector-body">{children}</div>
    </aside>
  )
}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd packages/capstone-app && npx vitest run src/WorkbenchShell.test.tsx`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add packages/capstone-app/src/workbenchChrome.css packages/capstone-app/src/WorkbenchShell.tsx packages/capstone-app/src/WorkbenchInspectorDrawer.tsx packages/capstone-app/src/WorkbenchShell.test.tsx
git commit -m "feat(app): add shared warm-paper WorkbenchShell and inspector drawer"
```

---

### Task 2: One-Click Layout Presets (`完整三栏` / `对半两栏` / `中宽右栏` / `右栏全屏`)

**Files:**
- Create: `packages/capstone-app/src/WorkspaceLayoutPresets.tsx`
- Modify: `packages/capstone-app/src/workspaceNavigationContext.ts:5-16`
- Modify: `packages/capstone-app/src/WorkspaceNavigationFrame.tsx:68-73`
- Modify: `packages/capstone-app/src/ThreadWorkspace.tsx:62-107`
- Test: `packages/capstone-app/src/ThreadWorkspace.test.tsx`

**Interfaces:**
- Consumes: `WorkspaceNavigationContext` (`open`, `setOpen`)
- Produces:
  - `LayoutPresetId = 'three-column' | 'split-half' | 'wide-right' | 'fullscreen'`
  - `WorkspaceLayoutPresets(props: { activePreset: LayoutPresetId | null; onSelectPreset: (preset: LayoutPresetId) => void })`

- [ ] **Step 1: Write the failing test**

Append to `packages/capstone-app/src/ThreadWorkspace.test.tsx`:
```tsx
it('switches between one-click default layout presets and clears highlight when dragged away', () => {
  localStorage.setItem('capstone.workspace.navigation-open', 'true')
  const setOpen = vi.fn()
  render(
    <WorkspaceNavigationContext.Provider value={{
      open: true,
      setOpen,
      toggle: vi.fn(),
      panelId: 'nav-panel',
      toggleRef: { current: null },
      gateway: undefined,
      catalog: null,
      refreshCatalog: vi.fn(),
    }}>
      <ThreadWorkspace conversationOnly resourcePanel={<p>成果区</p>} resourcePanelOpen>
        <p>对话区</p>
      </ThreadWorkspace>
    </WorkspaceNavigationContext.Provider>
  )

  const threeCol = screen.getByRole('button', { name: '完整三栏' })
  const splitHalf = screen.getByRole('button', { name: '对半两栏' })
  const wideRight = screen.getByRole('button', { name: '中宽右栏' })
  const fullscreen = screen.getByRole('button', { name: '右栏全屏' })

  fireEvent.click(splitHalf)
  expect(setOpen).toHaveBeenLastCalledWith(false)
  expect(screen.getByRole('separator', { name: '调整对话与成果宽度' }).getAttribute('aria-valuenow')).toBe('50')
  expect(splitHalf.getAttribute('aria-pressed')).toBe('true')

  fireEvent.click(wideRight)
  expect(setOpen).toHaveBeenLastCalledWith(false)
  expect(screen.getByRole('separator', { name: '调整对话与成果宽度' }).getAttribute('aria-valuenow')).toBe('40')

  fireEvent.click(threeCol)
  expect(setOpen).toHaveBeenLastCalledWith(true)
  expect(screen.getByRole('separator', { name: '调整对话与成果宽度' }).getAttribute('aria-valuenow')).toBe('62')

  fireEvent.click(fullscreen)
  expect(fullscreen.getAttribute('aria-pressed')).toBe('true')
  expect(document.querySelector('.is-resource-expanded')).toBeTruthy()

  fireEvent.click(splitHalf)
  expect(document.querySelector('.is-resource-expanded')).toBeNull()
  fireEvent.keyDown(screen.getByRole('separator', { name: '调整对话与成果宽度' }), { key: 'ArrowRight' })
  fireEvent.keyDown(screen.getByRole('separator', { name: '调整对话与成果宽度' }), { key: 'ArrowRight' })
  expect(splitHalf.getAttribute('aria-pressed')).toBe('false')
})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd packages/capstone-app && npx vitest run src/ThreadWorkspace.test.tsx`
Expected: FAIL (`Unable to find role="button" and name "完整三栏"`)

- [ ] **Step 3: Implement `WorkspaceLayoutPresets.tsx` and update `workspaceNavigationContext.ts`, `WorkspaceNavigationFrame.tsx`, and `ThreadWorkspace.tsx`**

Create `packages/capstone-app/src/WorkspaceLayoutPresets.tsx`:
```tsx
export type LayoutPresetId = 'three-column' | 'split-half' | 'wide-right' | 'fullscreen'

export const LAYOUT_PRESETS: readonly {
  id: LayoutPresetId
  label: string
  accessibleLabel: string
  description: string
  share?: number
  navOpen?: boolean
  desktopOnly?: boolean
}[] = [
  { id: 'three-column', label: '三栏', accessibleLabel: '完整三栏', description: '完整三栏（左栏+对话+右栏）', share: 62, navOpen: true, desktopOnly: true },
  { id: 'split-half', label: '对半', accessibleLabel: '对半两栏', description: '对半两栏（50/50 平分）', share: 50, navOpen: false, desktopOnly: true },
  { id: 'wide-right', label: '宽右', accessibleLabel: '中宽右栏', description: '中宽右栏（40/60 宽表与图谱）', share: 40, navOpen: false, desktopOnly: true },
  { id: 'fullscreen', label: '全屏', accessibleLabel: '右栏全屏', description: '右栏全屏' },
]

export function detectActiveLayoutPreset({
  expanded,
  share,
  navigationOpen,
}: {
  expanded: boolean
  share: number
  navigationOpen?: boolean
}): LayoutPresetId | null {
  if (expanded) return 'fullscreen'
  for (const preset of LAYOUT_PRESETS) {
    if (preset.share === undefined) continue
    const shareMatch = Math.abs(share - preset.share) <= 2
    const navMatch = navigationOpen === undefined || preset.navOpen === undefined || navigationOpen === preset.navOpen
    if (shareMatch && navMatch) return preset.id
  }
  return null
}

export default function WorkspaceLayoutPresets({
  activePreset,
  onSelectPreset,
}: {
  activePreset: LayoutPresetId | null
  onSelectPreset: (preset: LayoutPresetId) => void
}) {
  return (
    <div className="workspace-layout-presets" role="group" aria-label="一键布局预设">
      {LAYOUT_PRESETS.map(preset => (
        <button
          key={preset.id}
          type="button"
          className={`workspace-layout-preset${preset.desktopOnly ? ' is-desktop-split' : ''}`}
          aria-label={preset.accessibleLabel}
          aria-pressed={activePreset === preset.id}
          title={preset.description}
          onClick={() => onSelectPreset(preset.id)}
        >
          {preset.label}
        </button>
      ))}
    </div>
  )
}
```

Edit `packages/capstone-app/src/workspaceNavigationContext.ts`:
```tsx
import {createContext,useContext,type RefObject} from 'react'
import type {GatewayConnectionStatus} from './threadInput'
import type {ThreadListPage} from './threadManagement'

export type WorkspaceNavigationState={
  enterprise?:boolean
  open:boolean
  setOpen?:(open:boolean)=>void
  toggle:()=>void
  panelId:string
  toggleRef:RefObject<HTMLButtonElement|null>
  gateway:GatewayConnectionStatus|undefined
  catalog:ThreadListPage|null
  refreshCatalog:()=>void
}
export const WorkspaceNavigationContext=createContext<WorkspaceNavigationState|null>(null)
export const useWorkspaceNavigation=()=>useContext(WorkspaceNavigationContext)
```

Edit `packages/capstone-app/src/WorkspaceNavigationFrame.tsx` line 71:
```tsx
const context=useMemo(()=>({enterprise,open,setOpen:changeOpen,panelId,toggleRef,gateway:gateway?.threadId===currentId?gateway.value:undefined,catalog:sessions,refreshCatalog,toggle:()=>changeOpen(!open)}),[enterprise,open,panelId,gateway,currentId,sessions,refreshCatalog])
```

Edit `packages/capstone-app/src/ThreadWorkspace.tsx` (import `WorkspaceLayoutPresets`, `detectActiveLayoutPreset`, `LAYOUT_PRESETS`, `type LayoutPresetId` and wire into `actions` of `WorkspaceProducts`):
```tsx
// Add imports at top:
import WorkspaceLayoutPresets, { detectActiveLayoutPreset, LAYOUT_PRESETS, type LayoutPresetId } from './WorkspaceLayoutPresets'
```
Inside `ThreadWorkspace`:
```tsx
  const currentNavOpen = sharedNavigation ? sharedNavigation.open : navigationOpen
  const setNavOpen = sharedNavigation?.setOpen ?? setNavigationOpen
  const activePreset = detectActiveLayoutPreset({ expanded, share, navigationOpen: currentNavOpen })
  const applyLayoutPreset = (presetId: LayoutPresetId) => {
    const preset = LAYOUT_PRESETS.find(item => item.id === presetId)
    if (!preset) return
    if (preset.id === 'fullscreen') {
      setExpanded(true)
      return
    }
    setExpanded(false)
    if (preset.share !== undefined) resize(preset.share)
    if (preset.navOpen !== undefined) setNavOpen(preset.navOpen)
  }
```
And replace the `actions` prop passed to `WorkspaceProducts` (lines 102–105 of `ThreadWorkspace.tsx`):
```tsx
          actions={<>
            <WorkspaceLayoutPresets activePreset={activePreset} onSelectPreset={applyLayoutPreset} />
            <button type="button" className="workspace-product-icon" aria-label={`关闭${resourceLabel}`} title={`关闭${resourceLabel}`} onClick={closeResource}><X aria-hidden="true" /></button>
          </>}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd packages/capstone-app && npx vitest run src/ThreadWorkspace.test.tsx src/App.test.tsx`
Expected: PASS (note: check if any existing test in `ThreadWorkspace.test.tsx` looked for `恢复默认比例` or `全屏` — update selector to `右栏全屏` / `完整三栏` if needed and keep green)

- [ ] **Step 5: Commit**

```bash
git add packages/capstone-app/src/WorkspaceLayoutPresets.tsx packages/capstone-app/src/workspaceNavigationContext.ts packages/capstone-app/src/WorkspaceNavigationFrame.tsx packages/capstone-app/src/ThreadWorkspace.tsx packages/capstone-app/src/ThreadWorkspace.test.tsx
git commit -m "feat(app): add one-click desktop layout presets to ThreadWorkspace"
```

---

### Task 3: Right-Panel Tab Governance (`ThreadWorkAdapter.tsx`)

**Files:**
- Modify: `packages/capstone-app/src/ThreadWorkAdapter.tsx:1130-1155, 1243-1262`
- Test: `packages/capstone-app/src/ThreadWorkAdapter.tabs.test.tsx`

**Interfaces:**
- Consumes: `debugThread`, `client.supportsProductIndex`, `contextPanel`, `taskPlan`
- Produces: Canonical right-panel `resourceViews` ordering:
  `[task-plan?] -> [gateway-map, instruction-context] -> [task-diagram?] -> [model?] -> products -> [source-topology?] -> [debug?]`
  (no permanent `process-products` when `supportsProductIndex` is true; no dynamic `deliveries` top-level tab; `debug` strictly last).

- [ ] **Step 1: Write the failing test**

Create `packages/capstone-app/src/ThreadWorkAdapter.tabs.test.tsx`:
```tsx
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import WorkspaceProducts from './WorkspaceProducts'
import { orderResourceViews } from './ThreadWorkAdapter'

afterEach(() => cleanup())

it('orders right-panel tabs canonically with debug strictly last and without process-products when product index is supported', () => {
  const views = orderResourceViews({
    supportsProductIndex: true,
    taskViews: [{ id: 'task-plan', label: '任务计划', content: <div /> }],
    contextViews: [
      { id: 'gateway-map', label: '数据导图', content: <div /> },
      { id: 'instruction-context', label: '上下文', content: <div /> },
    ],
    taskDiagramViews: [],
    formalModelPanel: null,
    productsPanel: <div />,
    processPanel: <div />,
    nativeChat: true,
    supportsProcessProducts: true,
    sourceTopologyView: null,
    debugView: { id: 'debug', label: 'Debug', content: <div /> },
  })
  expect(views.map(v => v.id)).toEqual(['task-plan', 'gateway-map', 'instruction-context', 'products', 'debug'])

  render(<WorkspaceProducts views={views} selectedId="products" onSelect={vi.fn()} actions={<span />} />)
  const tabs = screen.getAllByRole('tab').map(el => el.textContent)
  expect(tabs).toEqual(['任务计划', '数据导图', '上下文', '成果', 'Debug'])
})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd packages/capstone-app && npx vitest run src/ThreadWorkAdapter.tabs.test.tsx`
Expected: FAIL (`orderResourceViews is not exported`)

- [ ] **Step 3: Export `orderResourceViews` and update `ThreadWorkAdapter.tsx`**

In `packages/capstone-app/src/ThreadWorkAdapter.tsx`:
1. Add exported pure helper `orderResourceViews`:
```tsx
export function orderResourceViews({
  supportsProductIndex,
  taskViews,
  contextViews,
  taskDiagramViews,
  formalModelPanel,
  productsPanel,
  processPanel,
  nativeChat,
  supportsProcessProducts,
  sourceTopologyView,
  debugView,
}: {
  supportsProductIndex: boolean
  taskViews: WorkspaceProductView[]
  contextViews: WorkspaceProductView[]
  taskDiagramViews: WorkspaceProductView[]
  formalModelPanel: ReactNode
  productsPanel: ReactNode
  processPanel: ReactNode
  nativeChat: boolean
  supportsProcessProducts: boolean
  sourceTopologyView: WorkspaceProductView | null
  debugView: WorkspaceProductView | null
}): WorkspaceProductView[] {
  if (supportsProductIndex) {
    return [
      ...taskViews,
      ...contextViews,
      ...taskDiagramViews,
      ...(formalModelPanel ? [{ id: 'model', label: '电气拓扑', content: formalModelPanel, description: '注册计算模型的母线与支路；来源和修订保持实际绑定。' }] : []),
      { id: 'products', label: '成果', content: productsPanel, description: '任务交付与指令产物。' },
      ...(sourceTopologyView ? [sourceTopologyView] : []),
      ...(debugView ? [debugView] : []),
    ]
  }
  if (nativeChat) {
    return [
      ...taskViews,
      ...contextViews,
      ...(supportsProcessProducts ? [{ id: 'process-products', label: '过程制品', content: processPanel, description: '指令执行结果与未完成记录，保留原始归属。' }] : []),
      ...(debugView ? [debugView] : []),
    ]
  }
  return [...taskViews, ...contextViews, ...(debugView ? [debugView] : [])]
}
```
2. Remove `if(debugThread===currentId)taskViews.push(...)` from `taskViews`, build `debugView` separately, remove the `selectedDeliveryFile` top-level `deliveries` tab (adoption moves inside `ThreadProductsWorkspace` / `ProductInspectorDrawer`), and pass `orderResourceViews(...)` into `ThreadWorkspace.resourceViews`. Also pass `terminalRevision` and `selectedDeliveryFile` handler to `ThreadProductsWorkspace` so adoption works inside the drawer.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd packages/capstone-app && npx vitest run src/ThreadWorkAdapter.tabs.test.tsx src/App.test.tsx`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add packages/capstone-app/src/ThreadWorkAdapter.tsx packages/capstone-app/src/ThreadWorkAdapter.tabs.test.tsx
git commit -m "refactor(app): govern right-panel tab order and remove permanent process-products tab"
```

---

### Task 4: Backend Bounded Multi-Product ZIP Bundle Endpoint

**Files:**
- Modify: `packages/capstone-agent/src/capstone_agent/thread_products.py:630-680`
- Test: `packages/capstone-agent/tests/test_product_bundle_http.py`

**Interfaces:**
- Produces:
  - `bundle_products(service, objects, thread_id: str, value: dict, *, executor=None) -> tuple[bytes, str]`
  - `POST /api/v1/threads/{thread_id}/products/bundle` (request schema `capstone-product-bundle-request/1`)

- [ ] **Step 1: Write the failing test**

Create `packages/capstone-agent/tests/test_product_bundle_http.py`:
```python
from io import BytesIO
from hashlib import sha256
import zipfile

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from capstone_agent.thread_products import register_product_routes


class _FakeObjects:
    def __init__(self, blobs):
        self._blobs = blobs

    def get(self, key, limit):
        return self._blobs[key]


class _FakeEvent:
    def __init__(self, thread_id, seq, attempt_id, artifact_id, file_name, data, media='text/markdown'):
        self.thread_id = thread_id
        self.event_seq = seq
        self.attempt_id = attempt_id
        self.event_type = 'native_artifact_published'
        self.occurred_at = '2026-12-05T12:00:00Z'
        digest = sha256(data).hexdigest()
        self.payload = {
            'work_id': 'wrk_1',
            'artifact': {
                'thread_id': thread_id,
                'attempt_id': attempt_id,
                'producer_attempt_id': attempt_id,
                'work_id': 'wrk_1',
                'scope': 'instruction',
                'artifact_id': artifact_id,
                'file_name': file_name,
                'media_type': media,
                'size_bytes': len(data),
                'sha256': digest,
                'source_status': 'completed',
                'download_url': f'/api/v1/threads/{thread_id}/attempts/{attempt_id}/artifacts/{artifact_id}/content',
            },
        }


class _FakeService:
    def __init__(self, events, blobs):
        self._lock = True
        self._events = events
        self._blobs = blobs
        self._attempts = {}

    def snapshot(self, thread_id):
        if thread_id != 'thr_1':
            from capstone_agent.thread_service import ThreadNotFound
            raise ThreadNotFound(thread_id)
        from types import SimpleNamespace
        return SimpleNamespace(thread_id=thread_id, last_event_seq=len(self._events), active_model_context=None)


def _client():
    data1 = b'# Report v2\n'
    data2 = b'col1,col2\n1,2\n'
    from capstone_agent.native_artifact_projection import artifact_object_key
    ev1 = _FakeEvent('thr_1', 1, 'att_1', 'art_1', '../evil/report.md', data1)
    ev2 = _FakeEvent('thr_1', 2, 'att_1', 'art_2', '../evil/report.md', data2, media='text/csv')
    blobs = {
        artifact_object_key(ev1.payload['artifact']): data1,
        artifact_object_key(ev2.payload['artifact']): data2,
    }
    svc = _FakeService([ev1, ev2], blobs)
    objs = _FakeObjects(blobs)
    # Monkeypatch read_native_artifact via objects fallback by providing minimal executor=None
    app = FastAPI()

    def authorize(req):
        if req.headers.get('authorization') != 'Bearer ok':
            raise HTTPException(401, 'unauthorized')

    register_product_routes(app, service=svc, objects=objs, executor_provider=lambda: None, authorize=authorize)
    return TestClient(app), svc


def test_bundle_auth_bounds_and_zip_sanitization(monkeypatch):
    client, svc = _client()
    from capstone_agent import native_artifact_projection
    monkeypatch.setattr(
        native_artifact_projection,
        'read_native_artifact',
        lambda s, ex, tid, aid, art_id, objects=None: (
            None,
            svc._blobs[native_artifact_projection.artifact_object_key(
                next(e.payload['artifact'] for e in svc._events if e.payload['artifact']['artifact_id'] == art_id)
            )],
        ),
    )

    index_resp = client.get('/api/v1/threads/thr_1/product-index', headers={'authorization': 'Bearer ok'})
    assert index_resp.status_code == 200
    refs = [p['ref'] for p in index_resp.json()['products']]
    assert len(refs) == 2

    # Unauthenticated rejected
    assert client.post('/api/v1/threads/thr_1/products/bundle', json={'schema': 'capstone-product-bundle-request/1', 'refs': refs}).status_code == 401

    # Valid bundle downloads clean deduplicated sanitized ZIP
    resp = client.post(
        '/api/v1/threads/thr_1/products/bundle',
        headers={'authorization': 'Bearer ok'},
        json={'schema': 'capstone-product-bundle-request/1', 'bundle_name': '../bad/name', 'refs': refs},
    )
    assert resp.status_code == 200
    assert resp.headers['content-type'] == 'application/zip'
    assert resp.headers['x-content-type-options'] == 'nosniff'
    with zipfile.ZipFile(BytesIO(resp.content)) as zf:
        names = sorted(zf.namelist())
        assert names == ['report (2).md', 'report.md']
        assert zf.read('report.md') == b'# Report v2\n'
        assert zf.read('report (2).md') == b'col1,col2\n1,2\n'

    # Disallowed origin rejected
    bad_ref = {**refs[0], 'origin': 'process_record', 'scope': 'instruction'}
    assert client.post(
        '/api/v1/threads/thr_1/products/bundle',
        headers={'authorization': 'Bearer ok'},
        json={'schema': 'capstone-product-bundle-request/1', 'refs': [bad_ref]},
    ).status_code == 422

    # Cross-thread rejected
    foreign_ref = {**refs[0], 'thread_id': 'thr_other'}
    assert client.post(
        '/api/v1/threads/thr_1/products/bundle',
        headers={'authorization': 'Bearer ok'},
        json={'schema': 'capstone-product-bundle-request/1', 'refs': [foreign_ref]},
    ).status_code == 422

    # > 50 refs rejected
    too_many = [{**refs[0], 'product_id': f'product_{i:032d}'} for i in range(51)]
    assert client.post(
        '/api/v1/threads/thr_1/products/bundle',
        headers={'authorization': 'Bearer ok'},
        json={'schema': 'capstone-product-bundle-request/1', 'refs': too_many},
    ).status_code == 422
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run --project packages/capstone-agent pytest packages/capstone-agent/tests/test_product_bundle_http.py -v`
Expected: FAIL (404 Not Found on `/api/v1/threads/thr_1/products/bundle`)

- [ ] **Step 3: Implement `bundle_products` and `/products/bundle` route in `thread_products.py`**

Add constants and helpers in `packages/capstone-agent/src/capstone_agent/thread_products.py`:
```python
MAX_BUNDLE_FILES = 50
MAX_BUNDLE_BYTES = 100 * 1024 * 1024  # 100 MiB


def _safe_zip_member_name(raw_name: str, used: set[str]) -> str:
    from pathlib import PurePosixPath
    base = PurePosixPath((raw_name or 'artifact').replace('\\', '/')).name
    base = re.sub(r'[\x00-\x1f\x7f/\\]+', '_', base).strip('. ') or 'artifact'
    candidate = base
    if candidate in used:
        stem, dot, ext = base.rpartition('.')
        if not dot:
            stem, ext = base, ''
        counter = 2
        while True:
            suffix = f'.{ext}' if ext else ''
            candidate = f'{stem} ({counter}){suffix}'
            if candidate not in used:
                break
            counter += 1
    used.add(candidate)
    return candidate


def _safe_bundle_filename(bundle_name: str | None) -> str:
    from pathlib import PurePosixPath
    if not isinstance(bundle_name, str) or not bundle_name.strip():
        return 'capstone-products.zip'
    stem = PurePosixPath(bundle_name.replace('\\', '/')).name
    stem = re.sub(r'[^A-Za-z0-9._-]+', '-', stem).strip('.-')[:64] or 'capstone-products'
    if stem.lower().endswith('.zip'):
        return stem
    return f'{stem}.zip'


def bundle_products(service, objects, thread_id: str, value: dict, *, executor=None) -> tuple[bytes, str]:
    import io
    import zipfile
    if (not isinstance(value, dict) or value.get('schema') != 'capstone-product-bundle-request/1'
            or not isinstance(value.get('refs'), list) or set(value) - {'schema', 'refs', 'bundle_name'}):
        raise ValueError('invalid_bundle_request')
    raw_refs = value['refs']
    if not 1 <= len(raw_refs) <= MAX_BUNDLE_FILES:
        raise ValueError('bundle_file_count_exceeded')
    seen_ids: set[str] = set()
    refs: list[dict] = []
    for item in raw_refs:
        ref = checked_ref(item)
        if ref['thread_id'] != thread_id:
            raise ValueError('cross_thread_product_reference')
        if ref['origin'] not in {'native_file', 'task_delivery'}:
            raise ValueError('unsupported_bundle_origin')
        if ref['product_id'] in seen_ids:
            continue
        seen_ids.add(ref['product_id'])
        refs.append(ref)
    if not 1 <= len(refs) <= MAX_BUNDLE_FILES:
        raise ValueError('bundle_file_count_exceeded')

    snapshot = _snapshot(service, thread_id)
    total_bytes = 0
    used_names: set[str] = set()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode='w', compression=zipfile.ZIP_DEFLATED) as zf:
        for ref in refs:
            result = _read_product(service, objects, thread_id, ref, executor=executor, snapshot=snapshot)
            content = result.get('content')
            if content is None:
                raise ValueError('bundle_content_unavailable')
            total_bytes += len(content)
            if total_bytes > MAX_BUNDLE_BYTES:
                raise ValueError('bundle_size_exceeded')
            entry = result['entry']
            raw_name = entry['source'].get('file_name') if isinstance(entry['source'].get('file_name'), str) else entry['title']
            member = _safe_zip_member_name(raw_name, used_names)
            zf.writestr(member, content)
    return buf.getvalue(), _safe_bundle_filename(value.get('bundle_name'))
```
Register route inside `register_product_routes`:
```python
    @app.post('/api/v1/threads/{thread_id}/products/bundle')
    async def download_bundle(thread_id: str, request: Request):
        authorize(request)
        try:
            body = await request.body()
            require_capacity('control_document_bytes', len(body), phase='product.bundle.request')
            payload = json.loads(body, object_pairs_hook=unique_object)
            from starlette.concurrency import run_in_threadpool
            archive_bytes, file_name = await run_in_threadpool(
                bundle_products, service, objects, thread_id, payload, executor=executor_provider()
            )
            return Response(
                archive_bytes,
                media_type='application/zip',
                headers={
                    'Content-Disposition': f'attachment; filename="{file_name}"',
                    'Cache-Control': 'private, no-store',
                    'X-Content-Type-Options': 'nosniff',
                },
            )
        except ThreadNotFound:
            raise HTTPException(404, 'thread not found') from None
        except CapacityExceeded:
            raise
        except (ValueError, TypeError, KeyError, ThreadProtocolError) as error:
            raise HTTPException(422, {'code': str(error) or 'invalid_bundle_request'}) from None
        except OSError:
            raise HTTPException(410, {'code': 'bundle_content_unavailable'}) from None
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run --project packages/capstone-agent pytest packages/capstone-agent/tests/test_product_bundle_http.py packages/capstone-agent/tests/test_thread_products.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add packages/capstone-agent/src/capstone_agent/thread_products.py packages/capstone-agent/tests/test_product_bundle_http.py
git commit -m "feat(agent): add bounded POST /products/bundle ZIP endpoint"
```

---

### Task 5: Frontend Bundle Transport & Product Directory Rail

**Files:**
- Modify: `packages/capstone-app/src/threadHttpTransport.ts`
- Modify: `packages/capstone-app/src/threadClient.ts`
- Create: `packages/capstone-app/src/ProductDirectoryRail.tsx`
- Test: `packages/capstone-app/src/threadProductsTransport.test.ts`, `packages/capstone-app/src/ProductDirectoryRail.test.tsx`

**Interfaces:**
- Produces:
  - `HttpThreadTransport.downloadProductsBundle(threadId: string, refs: ProductRef[], bundleName?: string, signal?: AbortSignal): Promise<{ blob: Blob; fileName: string }>`
  - `ProductDirectoryRail` (rail header/content/footer + narrow summary helper `formatBytes(bytes: number | null): string` & `productFormatKind(entry: ProductEntry)`)

- [ ] **Step 1: Write the failing tests**

Append to `packages/capstone-app/src/threadProductsTransport.test.ts`:
```ts
it('posts bounded bundle request and extracts attachment filename', async () => {
  const fetcher = vi.fn(async () => new Response(new Uint8Array([80, 75, 3, 4]), {
    status: 200,
    headers: {
      'content-type': 'application/zip',
      'content-disposition': 'attachment; filename="report-bundle.zip"',
    },
  }))
  const transport = new HttpThreadTransport('', 'tok', fetcher)
  const res = await transport.downloadProductsBundle('thr_one', [sampleRef], 'report-bundle')
  expect(fetcher).toHaveBeenCalledWith(
    '/api/v1/threads/thr_one/products/bundle',
    expect.objectContaining({
      method: 'POST',
      body: JSON.stringify({ schema: 'capstone-product-bundle-request/1', refs: [sampleRef], bundle_name: 'report-bundle' }),
    }),
  )
  expect(res.fileName).toBe('report-bundle.zip')
  expect(res.blob.size).toBe(4)
})
```

Create `packages/capstone-app/src/ProductDirectoryRail.test.tsx`:
```tsx
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { ProductDirectoryControls, ProductDirectoryList, ProductDirectoryBundleBar, formatProductBytes } from './ProductDirectoryRail'
import type { ProductEntry } from './threadProducts'

afterEach(() => cleanup())

const baseRef = {
  schema: 'capstone-product-ref/1' as const,
  thread_id: 'thr_1',
  product_id: 'p1',
  origin: 'native_file' as const,
  scope: 'instruction' as const,
  event_seq: 1,
  revision: null,
  digest: 'a'.repeat(64),
  work_id: 'w1',
  attempt_id: 'att1',
  producer_attempt_id: 'att1',
}

const mdEntry: ProductEntry = {
  ref: baseRef,
  title: 'analysis.md',
  media_type: 'text/markdown',
  byte_size: 4096,
  source_status: 'completed',
  created_at: '2026-12-05T10:00:00Z',
  download_url: '/api/v1/threads/thr_1/a/content',
  source: { file_name: 'analysis.md', presentation_role: 'primary' },
  dependencies: [],
  presentation: { kind: 'native_file' },
  capabilities: { read: true, select: true },
  selection_unavailable_reason: null,
  historical_only: true,
}

const csvEntry: ProductEntry = {
  ...mdEntry,
  ref: { ...baseRef, product_id: 'p2', event_seq: 2 },
  title: 'metrics.csv',
  media_type: 'text/csv',
  byte_size: 128000,
  source: { file_name: 'metrics.csv', presentation_role: 'support' },
}

it('formats byte sizes and filters items by search query and category pill', () => {
  expect(formatProductBytes(4096)).toBe('4 KB')
  const onSearch = vi.fn()
  const onFilter = vi.fn()
  const onSelect = vi.fn()
  render(
    <>
      <ProductDirectoryControls
        totalCount={2}
        search=""
        onSearchChange={onSearch}
        filter="all"
        onFilterChange={onFilter}
        multiSelect={false}
        onMultiSelectChange={vi.fn()}
        bundleSupported
      />
      <ProductDirectoryList
        items={[mdEntry, csvEntry]}
        selectedKey=""
        multiSelect={false}
        checkedKeys={new Set()}
        onToggleCheck={vi.fn()}
        onSelect={onSelect}
      />
      <ProductDirectoryBundleBar count={1} totalBytes={4096} busy={false} onBundle={vi.fn()} />
    </>
  )
  expect(screen.getByText('4 KB')).toBeTruthy()
  expect(screen.getByText('125 KB')).toBeTruthy()
  fireEvent.change(screen.getByRole('searchbox', { name: '搜索产物' }), { target: { value: 'csv' } })
  expect(onSearch).toHaveBeenCalledWith('csv')
  fireEvent.click(screen.getByRole('button', { name: '表格' }))
  expect(onFilter).toHaveBeenCalledWith('table')
  fireEvent.click(screen.getByRole('button', { name: '打包下载 (1)' }))
})
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd packages/capstone-app && npx vitest run src/threadProductsTransport.test.ts src/ProductDirectoryRail.test.tsx`
Expected: FAIL

- [ ] **Step 3: Implement `downloadProductsBundle` and `ProductDirectoryRail.tsx`**

In `packages/capstone-app/src/threadHttpTransport.ts`:
Add `downloadProductsBundle`:
```ts
  async downloadProductsBundle(
    threadId: string,
    refs: readonly ProductRef[],
    bundleName?: string,
    signal?: AbortSignal,
  ): Promise<{ blob: Blob; fileName: string }> {
    const response = await this.rawRequest(
      `${this.resourcePath}/${encodeURIComponent(threadId)}/products/bundle`,
      {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          schema: 'capstone-product-bundle-request/1',
          refs,
          ...(bundleName ? { bundle_name: bundleName } : {}),
        }),
        signal,
      },
    )
    const disposition = response.headers.get('content-disposition') || ''
    const match = disposition.match(/filename="([^"]+)"/)
    return {
      blob: await response.blob(),
      fileName: match?.[1] || 'capstone-products.zip',
    }
  }
```
Expose `get supportsProductBundle(): boolean` and `downloadProductsBundle(...)` on `CapstoneThreadClient` in `packages/capstone-app/src/threadClient.ts`.

Create `packages/capstone-app/src/ProductDirectoryRail.tsx` with:
- `formatProductBytes(bytes: number | null)`
- `productCategoryFilter(entry: ProductEntry): 'delivery' | 'doc' | 'table' | 'chart' | 'code' | 'record'`
- `productBadgeLabel(entry: ProductEntry): string`
- `ProductDirectoryControls`, `ProductDirectoryList`, and `ProductDirectoryBundleBar` using crisp Lucide SVG icons (`FileText`, `Table`, `BarChart3`, `Code`, `FileArchive`, `Search`, `Archive`), semantic groups (`任务交付`, `主要产物`, `支撑图表与数据`, `过程产物与记录`, `历史版本`), and multi-select checkboxes for `native_file` / `task_delivery`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd packages/capstone-app && npx vitest run src/threadProductsTransport.test.ts src/ProductDirectoryRail.test.tsx`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add packages/capstone-app/src/threadHttpTransport.ts packages/capstone-app/src/threadClient.ts packages/capstone-app/src/ProductDirectoryRail.tsx packages/capstone-app/src/threadProductsTransport.test.ts packages/capstone-app/src/ProductDirectoryRail.test.tsx
git commit -m "feat(app): add ProductDirectoryRail and bounded ZIP bundle client support"
```

---

### Task 6: Unified Document Preview Stage & 3-Tab Product Inspector Drawer

**Files:**
- Create: `packages/capstone-app/src/ProductPreviewStage.tsx`
- Create: `packages/capstone-app/src/ProductInspectorDrawer.tsx`
- Modify: `packages/capstone-app/src/ProductComparison.tsx`
- Modify: `packages/capstone-app/src/ResourceReadSources.tsx`
- Modify: `packages/capstone-app/src/ProductParagraphPicker.tsx`
- Test: `packages/capstone-app/src/ProductPreviewStage.test.tsx`, `packages/capstone-app/src/ProductInspectorDrawer.test.tsx`

**Interfaces:**
- Produces:
  - `ProductPreviewHeader` (unified across HTML, PDF, PPTX, Markdown, CSV, XLSX, SVG, image, projection)
  - `ProductPreviewStage` (renders `ResultProjectionCard`, `NativeFileContent`, Markdown `72ch` wrapper + collapsible TOC when headings `>= 3`, SVG/Image zoom controls `- / 100% / +`)
  - `ProductInspectorDrawer` (3 tabs: `versions` | `sources` | `local`, embedding `ProductComparison`, `ResourceReadSources`, `dependencies`, and `ProductParagraphPicker`)

- [ ] **Step 1: Write the failing tests**

Create `packages/capstone-app/src/ProductPreviewStage.test.tsx` and `packages/capstone-app/src/ProductInspectorDrawer.test.tsx`:
```tsx
// ProductPreviewStage.test.tsx
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { ProductPreviewHeader, ProductPreviewBody } from './ProductPreviewStage'
import type { ProductEntry } from './threadProducts'

afterEach(() => cleanup())

const entry: ProductEntry = {
  ref: {
    schema: 'capstone-product-ref/1',
    thread_id: 'thr_1',
    product_id: 'p_md',
    origin: 'native_file',
    scope: 'instruction',
    event_seq: 1,
    revision: null,
    digest: 'a'.repeat(64),
    work_id: 'w1',
    attempt_id: 'att1',
    producer_attempt_id: 'att1',
  },
  title: 'report.md',
  media_type: 'text/markdown',
  byte_size: 2048,
  source_status: 'completed',
  created_at: '2026-12-05T10:00:00Z',
  download_url: '/api/v1/threads/thr_1/attempts/att1/artifacts/a1/content',
  source: { file_name: 'report.md' },
  dependencies: [],
  presentation: { kind: 'native_file' },
  capabilities: { read: true, select: true },
  selection_unavailable_reason: null,
  historical_only: true,
}

it('renders unified header with direct download_url and builds TOC for long markdown', () => {
  const onOpenDrawer = vi.fn()
  const md = '# Title\n\n## Section 1\n\nText\n\n## Section 2\n\nText\n\n## Section 3\n\nText'
  render(
    <>
      <ProductPreviewHeader
        entry={entry}
        statusLabel="已完成"
        railOpen
        onToggleRail={vi.fn()}
        inspectorOpen={false}
        onToggleInspector={onOpenDrawer}
        inspectorCount={2}
        onReference={vi.fn()}
        onLocate={vi.fn()}
      />
      <ProductPreviewBody entry={entry} previewMedia="text/markdown" text={md} textUnavailable={false} url="blob:x" />
    </>
  )
  const link = screen.getByRole('link', { name: '下载文件' })
  expect(link.getAttribute('href')).toBe('/api/v1/threads/thr_1/attempts/att1/artifacts/a1/content')
  expect(screen.getByText('文档大纲')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: /版本与来源/ }))
  expect(onOpenDrawer).toHaveBeenCalledTimes(1)
})
```

```tsx
// ProductInspectorDrawer.test.tsx
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import ProductInspectorDrawer from './ProductInspectorDrawer'
import type { ProductEntry } from './threadProducts'

afterEach(() => cleanup())

const entry: ProductEntry = {
  ref: {
    schema: 'capstone-product-ref/1',
    thread_id: 'thr_1',
    product_id: 'p_md',
    origin: 'native_file',
    scope: 'instruction',
    event_seq: 1,
    revision: null,
    digest: 'a'.repeat(64),
    work_id: 'w1',
    attempt_id: 'att1',
    producer_attempt_id: 'att1',
  },
  title: 'report.md',
  media_type: 'text/markdown',
  byte_size: 2048,
  source_status: 'completed',
  created_at: '2026-12-05T10:00:00Z',
  download_url: null,
  source: { file_name: 'report.md' },
  dependencies: [],
  presentation: { kind: 'native_file' },
  capabilities: { read: true, select: true },
  selection_unavailable_reason: null,
  historical_only: true,
}

it('switches between 版本与采用, 来源与依据, and 局部引用 tabs', async () => {
  const client = {
    supportsProductSeries: true,
    discoverProductSeries: vi.fn().mockResolvedValue(null),
    productSources: vi.fn().mockResolvedValue([]),
    commandProductSeries: vi.fn(),
    compareProducts: vi.fn(),
    seriesMembers: vi.fn(),
  }
  render(
    <ProductInspectorDrawer
      open
      onClose={vi.fn()}
      client={client as never}
      entry={entry}
      bytes={new TextEncoder().encode('# Title\n\nParagraph')}
      fileName="report.md"
      items={[entry]}
      threadId="thr_1"
      revision={1}
      onOpenSource={vi.fn()}
    />
  )
  expect(await screen.findByRole('region', { name: '成果对照与采用' })).toBeTruthy()
  fireEvent.click(screen.getByRole('tab', { name: /来源与依据/ }))
  expect(screen.getByText(/本产物没有上游依赖/)).toBeTruthy()
  fireEvent.click(screen.getByRole('tab', { name: /局部引用/ }))
  expect(screen.getByText(/段落|整份成果/)).toBeTruthy()
})
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd packages/capstone-app && npx vitest run src/ProductPreviewStage.test.tsx src/ProductInspectorDrawer.test.tsx`
Expected: FAIL

- [ ] **Step 3: Implement `ProductPreviewStage.tsx`, `ProductInspectorDrawer.tsx`, and align `ProductComparison.tsx` / `ResourceReadSources.tsx` / `ProductParagraphPicker.tsx`**

- `ProductPreviewStage.tsx`:
  - Renders `ProductPreviewHeader` with rail toggle (`PanelLeft`), format badge + `byte_size` + `statusLabel`, and labeled buttons (`引用到下一轮` / `引用开头摘录`, `下载文件` preferring `entry.download_url` or blob fallback, `定位指令`, `版本与来源` drawer toggle).
  - Extracts Markdown headings (`^#{1,3}\s+(.+)$`, rendered only when `headings.length >= 3`) into a collapsible `<details className="wb-toc">` above `.wb-prose-frame` (`max-width: 72ch; margin: 0 auto`).
  - Wraps `image/*` and `image/svg+xml` in a zoomable container (`60%`–`180%`, `100%` reset) while passing all other formats cleanly to `NativeFileContent`.
- `ProductInspectorDrawer.tsx`:
  - Uses `WorkbenchInspectorDrawer` with 3 tabs (`versions`, `sources`, `local`).
  - `versions` embeds `ProductComparison` (refactored to collapse `series_id` / hashes into a `<details>技术标识</details>` while preserving all existing test roles/labels like `成果对照与采用`, `以当前稿建立系列`, `采用当前稿`, `对照原稿与当前稿`) and optional `TaskDeliveriesWorkspace` adoption when `onAdopt` is supported.
  - `sources` renders `entry.dependencies` quick-jump buttons + `ResourceReadSources` (visual coverage bar `100%` vs partial + collapsed SHA-256).
  - `local` renders `ProductParagraphPicker` (for Markdown), `ResultRowSelection` guidance (for `domain_result`), or `select_excerpt` trigger.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd packages/capstone-app && npx vitest run src/ProductPreviewStage.test.tsx src/ProductInspectorDrawer.test.tsx src/ProductComparison.test.tsx src/ProductParagraphPicker.test.tsx`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add packages/capstone-app/src/ProductPreviewStage.tsx packages/capstone-app/src/ProductInspectorDrawer.tsx packages/capstone-app/src/ProductComparison.tsx packages/capstone-app/src/ResourceReadSources.tsx packages/capstone-app/src/ProductParagraphPicker.tsx packages/capstone-app/src/ProductPreviewStage.test.tsx packages/capstone-app/src/ProductInspectorDrawer.test.tsx
git commit -m "feat(app): add unified ProductPreviewStage and 3-tab ProductInspectorDrawer"
```

---

### Task 7: Wire `ThreadProductsWorkspace.tsx` End-to-End, Clean Up CSS & Verify Full Wave 1 Gate

**Files:**
- Modify: `packages/capstone-app/src/ThreadProductsWorkspace.tsx`
- Modify: `packages/capstone-app/src/threadProducts.css`
- Modify: `packages/capstone-app/src/ThreadProductsWorkspace.test.tsx`

**Interfaces:**
- Preserves exact external `ThreadProductsWorkspace` props (`client`, `threadId`, `workId`, `revision`, `requested`, `instructionScope`, `onClearInstructionScope`, `primaryAttemptId`, `runningAttemptId`, `followAvailable`, `onPrimaryReady`, `onIndexLoaded`, `onReference`, `onAdopt`, `onLocate`, `onBrowse`, `onFocusElement`, `fallback`).

- [ ] **Step 1: Update `ThreadProductsWorkspace.test.tsx` with Wave 1 behaviors**

Add test assertions in `packages/capstone-app/src/ThreadProductsWorkspace.test.tsx` verifying:
1. Search + type filter pills narrow the directory list without resetting selected preview.
2. Multi-select toggle + `打包下载 (1)` calls `client.downloadProductsBundle`.
3. Selecting an item in narrow mode automatically closes the narrow picker popover.
4. Opening `版本与来源` drawer renders `ProductComparison` + `ResourceReadSources`, and pressing `Escape` closes the drawer and returns focus to the toggle button.
5. Fullscreen mode (`ResourceFullscreenContext = true`) collapses the narrow picker cleanly while keeping the unified document header visible for HTML/PDF/PPTX.

- [ ] **Step 2: Run updated test to verify new assertions fail before wiring**

Run: `cd packages/capstone-app && npx vitest run src/ThreadProductsWorkspace.test.tsx`
Expected: FAIL on newly added Wave 1 assertions

- [ ] **Step 3: Refactor `ThreadProductsWorkspace.tsx` and `threadProducts.css`**

- Replace the top `<details className="thread-products-directory">` and inline `.thread-product-metadata` with `WorkbenchShell` + `ProductDirectoryControls` / `ProductDirectoryList` / `ProductDirectoryBundleBar` + `ProductPreviewHeader` / `ProductPreviewBody` + `ProductInspectorDrawer`.
- Remove all fragile `:has(iframe)` and `:has(.pptx-preview)` CSS selectors from `packages/capstone-app/src/threadProducts.css`, keeping full-height flex fill (`flex: 1; min-height: 0`) for HTML/PDF iframes and PPTX slides inside `.wb-stage`.
- Keep all existing `useSessionViewState`, `load()`, `resolveProduct()`, `primaryProduct()`, `runningPreviewProducts()`, and error recovery contracts intact.

- [ ] **Step 4: Run complete focused local verification gates**

Run:
1. Frontend targeted & regression tests + TypeScript + Vite build:
   ```bash
   cd packages/capstone-app && npx vitest run \
     src/WorkbenchShell.test.tsx \
     src/ThreadWorkspace.test.tsx \
     src/ThreadWorkAdapter.tabs.test.tsx \
     src/ProductDirectoryRail.test.tsx \
     src/ProductPreviewStage.test.tsx \
     src/ProductInspectorDrawer.test.tsx \
     src/ThreadProductsWorkspace.test.tsx \
     src/threadProducts.test.ts \
     src/threadProductsTransport.test.ts \
     src/ProductComparison.test.tsx \
     src/ProductParagraphPicker.test.tsx \
     src/App.test.tsx \
   && npm run check && npm run build
   ```
   Expected: All Vitest tests PASS, `tsc --noEmit` 0 errors, `vite build` succeeds.
2. Backend product & bundle tests + canary guard:
   ```bash
   uv run --project packages/capstone-agent pytest \
     packages/capstone-agent/tests/test_product_bundle_http.py \
     packages/capstone-agent/tests/test_thread_products.py \
     packages/capstone-agent/tests/test_product_series_http.py \
     packages/capstone-agent/tests/test_product_index_http.py -v \
   && python3 deploy/canary_compatibility_guard.py
   ```
   Expected: All Pytest cases PASS and `canary_compatibility_guard.py` exits 0.

- [ ] **Step 5: Commit & Prepare `local-dev` Browser Verification**

```bash
git add packages/capstone-app/src/ThreadProductsWorkspace.tsx packages/capstone-app/src/threadProducts.css packages/capstone-app/src/ThreadProductsWorkspace.test.tsx
git commit -m "feat(app): complete Wave 1 Products workbench redesign on WorkbenchShell"
```
After commit, rebuild `local-dev` via `make capstone-local-rebuild` and verify real multi-format previews (Markdown TOC, wide HTML table, ZIP bundle download, one-click `三栏 / 对半 / 宽右 / 全屏` layout switches, and `390px` mobile drawer focus behavior) in the live `http://127.0.0.1:5174` browser tab before opening the scoped Wave 1 PR to `dev`.

---

## Self-Review Checklist

- **Spec coverage**:
  - Shared tokens & `@container` 3 breakpoints → Task 1
  - 4 one-click layout presets (`完整三栏` / `对半两栏` / `中宽右栏` / `右栏全屏`) → Task 2
  - Tab governance (remove permanent `process-products`, fold `deliveries` into drawer, pin `debug` last) → Task 3
  - Bounded ZIP `/products/bundle` endpoint → Task 4
  - Frontend bundle transport + directory rail (search, type pills, `byte_size`, multi-select) → Task 5
  - Unified header (all formats), direct `download_url`, Markdown TOC + `72ch`, SVG zoom, 3-tab drawer → Task 6 & Task 7
- **Placeholder scan**: Zero `TBD`/`TODO`, concrete code and exact test commands provided in every task.
- **Type consistency**: `LayoutPresetId` (`'three-column' | 'split-half' | 'wide-right' | 'fullscreen'`), `WorkbenchShell` / `WorkbenchInspectorDrawer` props, `downloadProductsBundle`, and `orderResourceViews` match across all tasks.
