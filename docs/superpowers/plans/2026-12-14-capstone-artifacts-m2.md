# Capstone Artifacts M2 Implementation Plan

> **Baseline**: `dev` @ `0bd9aa4a` (M1 PR #696 + Control Sync PR #697 merged)
> **Design Spec**: [2026-12-14-capstone-artifacts-design.md](../specs/2026-12-14-capstone-artifacts-design.md)
> **Target Branch**: `feat/capstone-artifacts-m2` -> `dev`

## Scope

M2 delivers all 9 interactive artifact types, unified Copilot integration (`artifact-editor` scene with Single Focus Chip + Three Outcome Cards), deterministic multi-turn same-filename collision prevention, HTML single-file `page` formal deliverable governance, intranet `.md` local image resolution/inlining, `成果 -> 制品工坊` one-click conversion, immutable publish/revisions/export, and the governed `general-pi` `capstone-artifacts` skill.

## Task Breakdown

1. **Task 2.1 — M2 Implementation Plan**: Record architecture contracts and acceptance checks in this plan document.
2. **Task 2.2 — Backend Store, Bridge, HTTP Routes & Internal Control Endpoint** (`packages/capstone-agent/src/capstone_agent/artifacts_{store,bridge,http}.py`):
   - `extract_semantic_title`, `create_or_revise_artifact` (`explicit_artifact_id` guard against overwriting same-filename `report.md`), `list_revisions`, `update_folder` (subtree depth `<= 8` guard), `set_pending_comment_count`, `restore_trashed`, multi-facet `list_artifacts` filtering (`artifact_type`, `origin_channel`, `lifecycle_state`, `folder_id`, `query`).
   - `pack_artifact_bundle` (deterministic `.oa.zip` + SHA-256), `is_external_url`, `inline_local_markdown_images`, `inspect_html_self_contained` + `sanitize_html_external_refs`, `build_published_product_ref` (`capstone-product-ref/1`), `verify_control_token`.
   - Routes: `GET/POST .../artifacts` filters + `explicit_artifact_id`, `POST .../publish`, `GET .../revisions`, `GET .../export`, `POST .../from-product`, `POST .../dispatch-comments`, `PATCH .../artifact-folders/{folder_id}`, and `POST /api/internal/artifacts/tool` (requiring `X-Capstone-Artifacts-Control-Token` + explicit `artifact_id` on mutations).
3. **Task 2.3 — Artifacts Host Embed Bridge & All 9 Types** (`services/capstone-artifacts/capstone-host/src/embed-shell.ts`, `test/isolation.test.ts`):
   - Export `ALL_ARTIFACT_TYPES` (all 9 types) and `CAPSTONE_EMBED_SCHEMA = 'capstone-artifact-embed/1'`.
   - Origin-verified `parseEmbedMessage` and `createHostCommand` blocking native `ask` and external URLs.
4. **Task 2.4 — `ArtifactCopilotScene.tsx` (`artifact-editor`)**:
   - Single Focus Chip + Three Outcome Cards (`edit-receipt` with `定位`/`撤回`, `new-artifact` opening right studio, `escalate-main-thread` draft handoff), `viewer` write denial, and picker focus switching.
5. **Task 2.5 — Full `ArtifactStudioWorkspace`, `ArtifactDirectoryView` & State B Smart Collapse**:
   - Compact (`简洁版` with collapsible `.md` intermediate group and `转为正式制品`) vs Full (`完整版` with 8-level folders, all 9 type filters, channel filter, cross-folder search, pin/lock/trash + 10s undo).
   - Creation menu for all 9 types, version drawer, publish, export, `发给副驾`/`发给主会话`, `postMessage` origin bridge, splitter `pointer-events: none` guard, and `< 1600px` State B collapse with restore toggle.
6. **Task 2.6 — `成果 -> 制品工坊` Conversion & `.md` Intranet Local Image Rendering**:
   - `resolveMarkdownImageSrc` in `NativeArtifactsWorkspace.tsx` + `ThreadProductsWorkspace.tsx` sibling image blob lookup + `onOpenInArtifacts` header button in `ProductPreviewStage.tsx` (strictly inactive when `artifactsEnabled=false`).
7. **Task 2.7 — Governed `general-pi` Skill** (`configs/runtime/general-pi/skills/capstone-artifacts/SKILL.md`).
8. **Task 2.8 — M2 Gate Script, CI Routing & PR**:
   - `scripts/verify_capstone_artifacts_m2.sh`, `tools/ci_scope.py`, `.github/workflows/verify.yml`, full local + focused macOS CI verification.
