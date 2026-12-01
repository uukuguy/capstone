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

## DeepSeek Flash catalog and product reuse receipt

The isolated candidate used source `9acc6633`. Each arm used the same gateway
source, Sichuan grid, and requested CSV fields. The prompt specified the
dispatch mode. The program arm allowed only the registered metric-listing tool.
The direct arm excluded gateway programs. Provider cache history was uncontrolled.

| Observation | Program | Direct |
| --- | ---: | ---: |
| Completed model responses | 9 | 12 |
| Model phase elapsed seconds from host events | 45.651 | 41.309 |
| Submission to observed completion, seconds | 50.449 | 50.401 |
| Gateway calls | 2 | 3 |
| Composition calls / errors | 3 / 2 | 0 / 0 |

Both downloaded CSV files matched their published byte count and SHA-256. The
three requested fields matched after projection to common columns. The direct
arm included extra columns. This single-object test showed fewer model responses
and no wall-clock gain. It did not exercise multi-partition execution.

A follow-up selected the program CSV by the exact product reference. DeepSeek
Flash completed in 15.246 seconds with four model responses and zero gateway
calls. The downloaded Markdown matched its published digest and included all
three source values. This verifies across-instruction file reuse in one Thread.

The program arm tried the object discovery tool in a program through two
aliases. Both calls were blocked before invocation. Make program-scope feedback
distinct from a missing task grant and direct the already admitted tool to its
available paths. Verify the change locally, then measure a multi-object workload
before claiming a performance gain. Private receipts are in
`runs/gateway-code-mode/` in the isolated worktree.

## Three-object catalog comparison

Use source `6e829a86` and DeepSeek Flash for Sichuan, Zhejiang and Fujian.
Both arms completed, made six gateway calls, and delivered the same three
province, indicator identity, name and unit rows. Download sizes and SHA-256
digests matched the corresponding publication records. The program arm used
13 model responses and 50.524 seconds. The direct arm used 10 responses and
30.467 seconds. Host model phase totals were 41.607 and 22.693 seconds,
respectively. The program arm had two composition errors. The direct arm had
one rejected composition attempt despite its empty program scope.

The live program scope message differentiated task grants from program eligibility.
The model recovered to direct object discovery. The other program failure was a
preflight rejection for a missing required field. The test demonstrates scoped
composition and equivalent catalog output. It does not support switching catalog
reads to programs by default. Prioritize fixed-scope dependent pages and bounded
data processing in the next comparison. Reuse already verified source references
and validate result coverage before drawing timing conclusions.

## Dependent page comparison and executor reopen

Source `ce8e0996` ran a Sichuan AC line sample with DeepSeek Flash. Both arms
queried the line source in ID order with offsets 0, 2 and 4 and two rows per
page. The projected source columns differed. The program read the returned
`/data/next_page/arguments` and issued the subsequent calls. Both downloaded
CSV files matched their publication digests and contained the same six ID and
name pairs.

| Observation | Program | Direct |
| --- | ---: | ---: |
| Completed model responses | 14 | 21 |
| Input tokens reported by model events | 50,012 | 105,122 |
| Model phase elapsed seconds | 81.409 | 76.669 |
| Submission to observed completion, seconds | 90.567 | 85.632 |
| Gateway calls including discovery | 6 | 9 |

These runs show lower model-round and input-token counts in the program arm.
They show no wall-clock gain. Keep the next performance comparison on identical
query arguments and use repeated runs. The private comparison and query
fingerprints are under `runs/gateway-code-mode/`.

The paged export fixture replaces the composition executor after saving one
page and supplies the host-admitted historical root and page receipts. It
continues the two unfinished pages and verifies the exact final CSV. Unadmitted
and digest-changed root receipts dispatch no calls. The fixture preserves the
task workspace across executor reopen. A Worker or container restart that
removes that workspace still requires durable checkpoint restoration and
separate live verification.
