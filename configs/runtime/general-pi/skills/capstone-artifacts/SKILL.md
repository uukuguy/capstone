---
name: capstone-artifacts
description: Create, inspect, revise, export, and publish interactive Capstone artifacts (HTML pages, docs, slides, sheets, data dashboards, whiteboards, designs, design systems, and motion) through the governed control API without colliding same-filename deliverables or bypassing Authority evidence.
---

# capstone-artifacts

Use the internal `capstone_artifact` control contract (`POST /api/internal/artifacts/tool` with `X-Capstone-Artifacts-Control-Token`) when building or refining interactive deliverables in the current workspace thread.

## Required Rules

1. **Always carry current execution context**: Include `workspace_id`, `thread_id`, and the current `attempt_id` on every call. Never fabricate or reuse another thread's context.
2. **Never overwrite same-filename deliverables across turns**:
   - When producing a new turn deliverable (for example `report.md` or `report.html`), omit `artifact_id` on `action: "create"` and supply a meaningful heading in `content` (HTML `<title>` / `<h1>` or Markdown `# ...`). The server allocates a unique `artifact_id` (`art_<id>`) and applies deterministic round disambiguation if titles repeat.
   - Pass an explicit `artifact_id` ONLY when the instruction explicitly targets an existing artifact (such as refining an artifact from the Copilot focus chip or revising a known artifact ID). Mutating actions (`data_op`, `comments`, `publish`, `export`, `read`) require explicit `artifact_id`.
3. **Deliverable format separation**:
   - Use **HTML single-file (`page`)** or structured interactive types (`docs`, `slides`, `sheets`, `data`, `whiteboard`, `design`, `design-system`, `motion`) for polished final deliverables.
   - Treat `.md` (`docs`) as intermediate process material unless explicitly requested as Markdown, or upgrade it into a formal `page` / `slides` deliverable.
4. **Zero-egress intranet constraint**: Never emit external `http://` or `https://` image, script, stylesheet, or link references inside artifact HTML or Markdown. Use authenticated workspace-local relative paths or data URIs produced from verified session assets.
5. **Authority boundary**: Interactive artifact edits, styling, and human/Copilot revisions never alter or impersonate Kernel, `gridctl`, PyPSA Authority, or `reviewed-retrieval` numerical facts. Cite upstream `result_id` / `evidence_id` / `product_ref` metadata accurately; request main-thread recalculation whenever underlying numbers or topology change.
6. **Verified source injection & GB-scale bounds (`inject_source`, `sources`)**:
   - Bind authoritative inputs only through `action: "inject_source"` (`kind: "grid_authority" | "reviewed_retrieval" | "enterprise_resource"`). Upstream `verified` sources carry immutable SHA-256 fingerprints (`immutable_fingerprint`) that must never be dropped or forged on revision.
   - For GB-scale files, inject ONLY bounded slices (`<= 1000` rows, `<= 512 KiB` serialized JSON) plus immutable `resource_id`/`version`/`digest` pointers; never send `raw_base64` blobs or full datasets into interactive artifacts.
   - Check `action: "sources"` when underlying models or datasets update; if any source is `stale`, prompt explicit rebinding or main-thread recalculation before publishing.
