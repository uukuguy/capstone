# Gateway Code Mode Implementation Plan

**Goal**
Deliver indicator discovery, comparable sampling, and follow-up from a saved result.

**Architecture**
Use the existing gateway catalog, composition and artifact paths. Add a task-scoped composition selection and retain direct calls. Follow the [accepted design](../specs/2026-12-02-gateway-code-mode-design.md).

## First delivery slice

- [x] Establish discovery, batch and composition baselines with the Node fixtures in `packages/capstone-agent/tests/fixtures/`.
- [ ] In an isolated worktree, test the bootstrapped task policy at the `general-sdk.mjs` composition boundary. Verify a disabled trial, an enabled trial, and a selected registered subset. Preserve direct MCP calls and require current catalog and task grants for each leaf.
- [ ] Run an indicator exploration through existing discovery, exact contracts and bounded sampling. Use test data with known missing values and distributions. Check recorded input identities, coverage, quantiles, saved output and follow-up access.
- [ ] In local-dev, use a real model and the existing App to exercise natural-language indicator discovery and one follow-up. Check download, saved references and actual execution display. Record model requests, model activity, wall clock, and gateway requests against a same-scope baseline.

## Dependent delivery slices

- [ ] Verify the executor isolation boundary in the target deployment before expanding real-data exposure.
- [ ] Persist per-partition slices and checkpoints, then prove pause, process loss, selective replay and unknown-call handling. Test GB-scale streaming with the enterprise resource acceptance criteria.
- [ ] Verify conversation grouping, progress and refresh against actual host receipts. Run the remaining exploration cases and use the acceptance results to decide trial expansion.

## First implementation boundary

The Native Pi server accepts `CAPSTONE_GATEWAY_CODE_MODE_TOOLS` as a comma-separated
list of exact registered gateway names. An empty value excludes gateway calls from
programs. An unset variable preserves existing behavior. Structured batches keep
their existing grant. The first synthetic indicator test verifies identity, missing
and zero counts, median, and observation reuse within the same task.
