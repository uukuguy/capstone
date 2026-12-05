# Enterprise Workbench Wave 2 ("上下文"双视角观察台 + 单条 Token 估算) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver Wave 2 of the unified enterprise workbench redesign: backward-compatible per-entry `estimated_tokens` in `model_context_diagnostics.py`, dual-lens `ContextWorkbench` (`任务上下文` vs `模型请求`) hosted on `WorkbenchShell`, smart-entry routing (`上下文` tab -> `任务上下文`, composer Token indicator / trace icon -> `模型请求`), unified input material & product reference inspection, dual-scope KPIs, full-history scrollable SVG/flex timeline with inline compaction markers, and upgraded `RequestContextEntries` (search, sort, multi-expand, token badges with byte fallback, and any-two-request diff).

**Architecture:** Keep zero PostgreSQL schema changes (`canary_compatibility_guard.py` compliant). Add deterministic `estimate_tokens(redacted)` in `checked_snapshot` alongside `projected_bytes` so historical snapshots remain 100% readable via byte-size fallback. Build `ContextWorkbench.tsx` over `WorkbenchShell` (shared `--wb-*` Editorial Warm Paper tokens), enhance `InstructionContextPanel.tsx`, `RequestContextEntries.tsx`, and `TaskContextPanel.tsx` while preserving every existing accessibility/test contract, and add controlled draft sync callbacks on `CapstoneAssistantThread.tsx` without altering the composer UI.

**Tech Stack:** Python (`model_context_diagnostics.py`, Pytest), React 19, TypeScript, CSS Container Queries, Lucide SVG icons, Vitest + Testing Library.

---

## Global Constraints

- Design tokens match `packages/capstone-app/src/workbenchChrome.css` and `gatewayMap.css`. Zero emoji, Lucide SVG icons only, WCAG AA contrast, `:focus-visible`, `@media (prefers-reduced-motion: reduce)`.
- Preserve every existing public contract in `RequestContextEntries.test.tsx`, `TaskContextPanel.test.tsx`, `ThreadWorkAdapter.tsx`, `CapstoneAssistantThread.tsx`, and `test_attempt_records.py` / `test_native_resources.py`.
- Compute `estimated_tokens` strictly on the redacted string inside `checked_snapshot` (never expose raw credentials or `text` inside the index response).

---

## File Structure

| Action | File Path | Responsibility |
| --- | --- | --- |
| Modify | `packages/capstone-agent/src/capstone_agent/model_context_diagnostics.py` | Add `estimate_tokens(text)` and attach `estimated_tokens` per entry in `checked_snapshot` |
| Create | `packages/capstone-agent/tests/test_model_context_diagnostics.py` | Pytest verification for token estimation, redaction-first invariant, index passthrough, and legacy snapshot compatibility |
| Modify | `packages/capstone-app/src/RequestContextEntries.tsx` | Search, `SDK 顺序 / Token 降序` sort, truncated/redacted filter, multi-entry simultaneous expand, `estimated_tokens` + byte fallback badge, `compareCandidates` selector, line-level diff highlight |
| Modify | `packages/capstone-app/src/RequestContextEntries.test.tsx` | Keep existing 7 tests intact + add Wave 2 explorer tests |
| Modify | `packages/capstone-app/src/InstructionContextPanel.tsx` | Dual-scope KPIs (selected vs cumulative), full-history scrollable timeline (no `.slice(-12)`), inline compaction cut markers, `ArrowLeft`/`ArrowRight` navigation, `compareCandidates` forwarding |
| Modify | `packages/capstone-app/src/instructionContext.css` | Editorial Warm Paper styling with `min-width: 0; max-width: 100%` containment |
| Create | `packages/capstone-app/src/InstructionContextPanel.test.tsx` | Tests for dual-scope KPIs, >12 full-history timeline, inline compaction chain, keyboard nav, and `contextIndicator` |
| Modify | `packages/capstone-app/src/TaskContextPanel.tsx` | Structured warm-paper status & change badges while preserving all existing test roles/labels |
| Create | `packages/capstone-app/src/ContextWorkbench.tsx` | Dual-lens `WorkbenchShell` wrapper (`任务上下文` \| `模型请求`), active inputs (materials, model directory choices, referenced products, environment summary), and smart-entry `resolveContextEntryLens` |
| Create | `packages/capstone-app/src/ContextWorkbench.test.tsx` | Tests for dual-lens switching, material/model/product controls, and smart-entry routing |
| Modify | `packages/capstone-app/src/CapstoneAssistantThread.tsx` & `packages/capstone-app/src/ThreadWorkAdapter.tsx` | Wire `ContextWorkbench`, smart entry (`contextLens`), live draft synchronization (`onInputDraftObserved` + `externalDraftPatch`), and product reference cross-tab navigation |

---

### Task 1: Backend `estimated_tokens` in `model_context_diagnostics.py`

- [ ] Write `packages/capstone-agent/tests/test_model_context_diagnostics.py` testing `estimate_tokens`, redaction-before-count invariant in `checked_snapshot`, index emission without `text`, and legacy snapshots lacking `estimated_tokens`.
- [ ] Run pytest to confirm failure (`ImportError: cannot import name 'estimate_tokens'`).
- [ ] Implement `estimate_tokens` and add `'estimated_tokens': estimate_tokens(redacted)` in `checked_snapshot`.
- [ ] Verify pytest (`test_model_context_diagnostics.py`, `test_attempt_records.py`, `test_native_resources.py`) and `python3 deploy/canary_compatibility_guard.py`.
- [ ] Commit `feat(agent): add deterministic estimated_tokens to model context snapshot entries`.

### Task 2: Upgrade `RequestContextEntries.tsx`

- [ ] Add Wave 2 assertions in `packages/capstone-app/src/RequestContextEntries.test.tsx` for `estimated_tokens` / byte fallback, keyword search, sort toggle (`SDK 顺序` / `Token 降序`), `仅看截断/遮蔽`, simultaneous multi-expand, and `compareCandidates` selector while preserving all existing assertions.
- [ ] Run vitest to confirm new assertions fail.
- [ ] Refactor `RequestContextEntries.tsx` to support multi-expand `Map`, search/sort/filter controls, token badge, `compareCandidates`, and line-level diff highlight.
- [ ] Verify `npx vitest run src/RequestContextEntries.test.tsx` passes cleanly.
- [ ] Commit `feat(app): add search, sort, multi-expand, token badges, and any-two diff to RequestContextEntries`.

### Task 3: Upgrade `InstructionContextPanel.tsx` & `instructionContext.css`

- [ ] Create `packages/capstone-app/src/InstructionContextPanel.test.tsx` covering dual-scope KPIs, full-history (>12) scrollable timeline with inline compaction markers, `ArrowLeft`/`ArrowRight` navigation, `compareCandidates`, and `contextIndicator`.
- [ ] Run vitest to confirm failure.
- [ ] Implement dual-scope KPIs, full-history scrollable timeline, keyboard nav, and warm-paper CSS containment.
- [ ] Verify `npx vitest run src/InstructionContextPanel.test.tsx src/RequestContextEntries.test.tsx` passes.
- [ ] Commit `feat(app): upgrade InstructionContextPanel with dual-scope KPIs and full-history compaction timeline`.

### Task 4: Build `ContextWorkbench.tsx` & Upgrade `TaskContextPanel.tsx`

- [ ] Create `packages/capstone-app/src/ContextWorkbench.test.tsx` verifying `WorkbenchShell` segmented switcher (`任务上下文` \| `模型请求`), active inputs section (materials, model directory choices, product refs, environment summary), embedded `TaskContextPanel`, and `resolveContextEntryLens`.
- [ ] Run vitest to confirm failure.
- [ ] Polish `TaskContextPanel.tsx` and implement `ContextWorkbench.tsx`.
- [ ] Verify `npx vitest run src/TaskContextPanel.test.tsx src/ContextWorkbench.test.tsx` passes.
- [ ] Commit `feat(app): build dual-lens ContextWorkbench on WorkbenchShell and upgrade TaskContextPanel`.

### Task 5: Smart Entry Wiring & Full Wave 2 Verification Gate

- [ ] Wire `onInputDraftObserved` + `externalDraftPatch` in `CapstoneAssistantThread.tsx` and integrate `ContextWorkbench` + `contextLens` smart entry + product jump in `ThreadWorkAdapter.tsx`.
- [ ] Run full frontend Vitest suite + `npm run check` + `npm run build` + backend Pytest + `canary_compatibility_guard.py`.
- [ ] Commit `feat(app): wire dual-lens ContextWorkbench and smart entry in ThreadWorkAdapter`.
