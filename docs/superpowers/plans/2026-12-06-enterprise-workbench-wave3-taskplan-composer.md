# Enterprise Workbench Wave 3 Implementation Plan

> **For agentic workers:** Follow strict TDD (write failing test -> verify red -> implement -> verify green -> commit per task). Keep all UI in editorial warm-paper styling (`workbenchChrome.css`) with zero emojis. Keep `.capstone-composer-root` unified white card + borderless small icon buttons intact.

**Goal:** Deliver Wave 3 of the Enterprise Workbench Redesign (`docs/superpowers/specs/2026-12-05-enterprise-workbench-ui-design.md` §5):
1. Replace the cramped `<details>` / `12rem` capped Goal & Mission plan view inside the right panel with `TaskPlanWorkbench` + `TaskPlanCriteriaList` on `WorkbenchShell` (full-height layout, step/subtask flow cards, clickable dependency chips, child-session & artifact jumps, completion criteria checklist, delivery download, and collapsible Goal settings).
2. Implement 3-layer Composer de-cluttering across `CapstoneAssistantThread.tsx`, `ThreadCommandMenu.tsx`, and `ThreadWorkAdapter.tsx`: conditional active context strip above the card with borderless `管理上下文` button routing to `上下文 → 任务上下文` on desktop, plus a lightweight borderless ghost `任务模式` switcher (`普通 / Goal / Mission`) inside `.capstone-composer-footer` while preserving slash commands and existing white-card ghost icon appearance.

---

### Task 1: `TaskPlanCriteriaList.tsx` & `taskPlanWorkbench.css`
- **Files:**
  - Create `packages/capstone-app/src/TaskPlanCriteriaList.test.tsx`
  - Create `packages/capstone-app/src/TaskPlanCriteriaList.tsx`
  - Create `packages/capstone-app/src/taskPlanWorkbench.css`
- **Verify:** `npx vitest run src/TaskPlanCriteriaList.test.tsx && npm run check`

### Task 2: `TaskPlanWorkbench.tsx`, `missions.ts` Optional Links & `ThreadWorkAdapter.tsx` Integration
- **Files:**
  - Modify `packages/capstone-app/src/missions.ts` (optional `childThreadId` and `products` on `MissionTask`)
  - Create `packages/capstone-app/src/TaskPlanWorkbench.test.tsx`
  - Create `packages/capstone-app/src/TaskPlanWorkbench.tsx`
  - Modify `packages/capstone-app/src/ThreadWorkAdapter.tsx` (mount `TaskPlanWorkbench` for `taskPlan` view with `onOpenChildSession` & `onOpenArtifact`)
- **Verify:** `npx vitest run src/TaskPlanCriteriaList.test.tsx src/TaskPlanWorkbench.test.tsx src/GoalControls.test.tsx src/ThreadWorkExecution.test.tsx && npm run check`

### Task 3: 3-Layer Composer De-cluttering
- **Files:**
  - Create `packages/capstone-app/src/ComposerWorkbench.test.tsx`
  - Modify `packages/capstone-app/src/ThreadCommandMenu.tsx` (borderless ghost `任务模式` toggle + desktop `onManageContext` for `/context`)
  - Modify `packages/capstone-app/src/CapstoneAssistantThread.tsx` (conditional Layer-1 active context chips bar + `onManageContext`)
  - Modify `packages/capstone-app/src/ThreadWorkAdapter.tsx` & `packages/capstone-app/src/taskPlanWorkbench.css` (wire `onManageContext` + responsive composer strip/footer layout)
- **Verify:** `npx vitest run src/ComposerWorkbench.test.tsx src/ThreadInputControls.test.tsx src/CapstoneAssistantThread.test.tsx src/ThreadWorkExecution.test.tsx && npm run check`

### Task 4: Full Wave 3 Verification & Live `1280×800` / `390×844` Browser Check
- Run `npm test && npm run check && npm run build` in `WT3/packages/capstone-app`.
- Run `python3 deploy/canary_compatibility_guard.py` in `WT3`.
- Check Wave 2 PR #611 CI status (`gh pr checks 611 --repo uukuguy/capstone`).
- Restart local Vite on `:5174` from `WT3`, verify `/__capstone-build` revision, and inspect Playwright screenshots at `1280×800` and `390×844`.
