# Enterprise Workbench Wave 4 Implementation Plan

> **For agentic workers:** Follow strict TDD (write failing test -> verify red -> implement -> verify green -> commit per task). Strictly zero edits to `LargeNetworkView.tsx` or `NetworkView.tsx`. Preserve `SessionNavigation.test.tsx`, `ElectricalModelWorkspace.test.tsx`, `ThreadWorkExecution.test.tsx`, and `App.test.tsx`.

**Goal:** Deliver Wave 4 of the Enterprise Workbench UI Redesign (`docs/superpowers/specs/2026-12-05-enterprise-workbench-ui-design.md` §6):
1. Left sidebar search + filter pills (`全部` | `置顶`) + running pulse dot + 2-row compact footer + global `⌘K` `WorkspaceQuickPalette`.
2. Wrap `GridSourceWorkspace.tsx` and `ElectricalModelWorkspace.tsx` in `WorkbenchShell` + `GridInspectorDrawer` (3 tabs: `选中元件` / `来源与缺口` / `视图提问`) releasing ~220px vertical canvas space without modifying `LargeNetworkView.tsx` or `NetworkView.tsx`.
3. Unify `.thread-work-status` banners in `ThreadWorkAdapter.tsx` with warm-paper `WorkspaceStatusBanner.tsx`.

---

### Task 1: `WorkspaceQuickPalette.tsx` (`⌘K`) & Sidebar Efficiency
- **Files:** `WorkspaceQuickPalette.test.tsx`, `WorkspaceQuickPalette.tsx`, `wave4Workbench.css`, `SessionNavigation.tsx`, `SessionRow.tsx`, `WorkspaceNavigationFrame.tsx`, `ThreadWorkAdapter.tsx`
- **Verify:** `npx vitest run src/WorkspaceQuickPalette.test.tsx src/SessionNavigation.test.tsx && npm run check`

### Task 2: `GridInspectorDrawer.tsx` & `WorkbenchShell` Wrapping (`GridSourceWorkspace.tsx` + `ElectricalModelWorkspace.tsx`)
- **Files:** `GridInspectorDrawer.test.tsx`, `GridInspectorDrawer.tsx`, `GridSourceWorkspace.tsx`, `ElectricalModelWorkspace.tsx`, `GridSourceWorkspace.test.tsx`, `ThreadWorkAdapter.tsx`
- **Verify:** `npx vitest run src/GridInspectorDrawer.test.tsx src/GridSourceWorkspace.test.tsx src/ElectricalModelWorkspace.test.tsx && npm run check`

### Task 3: `WorkspaceStatusBanner.tsx` & `.thread-work-status` Unification
- **Files:** `WorkspaceStatusBanner.test.tsx`, `WorkspaceStatusBanner.tsx`, `ThreadWorkAdapter.tsx`, `wave4Workbench.css`
- **Verify:** `npx vitest run src/WorkspaceStatusBanner.test.tsx src/ThreadWorkExecution.test.tsx src/App.test.tsx && npm run check`

### Task 4: Full Verification Gate & Live E2E (`1440×900`, `1280×800`, `390×844`)
- Run `npm test && npm run check && npm run build` in `WT4/packages/capstone-app`.
- Verify `git diff feat/enterprise-workbench-wave3..HEAD -- packages/capstone-app/src/LargeNetworkView.tsx packages/capstone-app/src/NetworkView.tsx` is empty.
- Run `python3 deploy/canary_compatibility_guard.py`.
- Switch `:5174` Vite to `WT4` and verify `⌘K` palette, sidebar search/filters, compact footer, and zero overflow across `1440×900`, `1280×800`, `390×844`.
