# Copilot source compatibility baseline

This document describes the public Copilot source interface in Capstone. The
interface is available from
[`packages/capstone-app/src/copilot/index.ts`](../../packages/capstone-app/src/copilot/index.ts).
The project can build a local `@capstone/copilot` development artifact.
No package has been published and no support period or upgrade guarantee has
been established.

## Baseline

The source baseline starts at `991be1d5ad52a9ff2b2cc8c4753672173848984e`
and uses Thread protocol version 2. Use the exact Capstone source revision
that built a development artifact. Private transitive imports are not public
interfaces. A supported release requires its own version and release receipt.

## Local artifact and host scope

Build and test a disposable local package from a prepared checkout:

```sh
npm --prefix packages/capstone-app run build:copilot
npm --prefix packages/capstone-app run verify:copilot-package
```

`dist-copilot` contains an ESM entry, TypeScript declarations, and
`style.css`. The private development manifest depends on `js-sha256` and
declares React 19.2.8 or a compatible later React 19 as a peer. A host imports
`@capstone/copilot` and `@capstone/copilot/style.css`. The stylesheet
uses `--sg-*` tokens when supplied and built-in defaults otherwise.

Pass `clientConfig.workspace` and `clientConfig.authMode` for an independent
host. Supported authentication modes are `open`, `operator`, and `account`.
Account mode sends cookies and the CSRF header. The host must supply its own
authorization and protect credentials. A non-default workspace response must
confirm the same workspace. Create a new client configuration when the
workspace or authentication mode changes. With both fields omitted, the
existing workspace application continues to use its own session state.

The package check builds one disposable artifact from the historical source
`772e0c65` and one from the current source, using the current package build
contract for each. It verifies that their JavaScript differs, then installs,
type-checks, builds and runs a host against the historical, current and restored
historical artifacts. The test covers their shared default-session interface,
including a lost proposal acknowledgment and access denial. The historical
source is a sample, not a published release. It does not support the newer
explicit `workspace` and `authMode` options.

The [two-host test](../../packages/capstone-app/src/copilot/dualHostContract.test.tsx)
checks separate current-version workspace and account settings, lifecycle
notifications, a repeated confirmation, permission refusal, an action failure,
and an unresolved action after reload. Its provider and host callbacks are
simulated. It does not establish cross-release server, persistent-data or
third-party application compatibility.

One local verification used Node 24.20.0 and npm 11.19.0 with current source
`bda6b0028ff3fcb95c99bad176a33932ac3a1d43`. The temporary historical and
current package archives had these SHA-256 values:

- Historical `772e0c65615c99dc9085c19e56200d4fedc64915`:
  `cd504a19934f21e5a6f84638b1f93655063b3aeefe3a1b688305470a791c7421`.
- Current `bda6b0028ff3fcb95c99bad176a33932ac3a1d43`:
  `4ce14ce4a5e6f14aad0872dd0d648630fc745d481dd251dce72ce172f1aae8ad`.

These are disposable build receipts. Run the test again to record the hashes
for the current toolchain and source revision. If a shallow checkout lacks the
historical commit, the check fetches that public commit into a temporary bare
repository without persisted credentials.

| Surface | Baseline | Compatibility check |
| --- | --- | --- |
| Source exports | `CapstoneCopilotClient`, `CapstoneCopilotPanel`, `useCapstoneCopilot`, scene APIs and exported TypeScript types | The source contract test imports from the public barrel and compiles a sample host. |
| Session | Thread v2 snapshots, commands and events | Commands carry the selected Thread and run identity, current Work revision and an idempotency key. A lost command acknowledgment reuses the same request. Event streams use a saved cursor and Attempt identity. |
| Application context | `capstone-app-context/1` | The host sends bounded context in the command. The backend admits and validates it. The context is advisory and is not authority evidence. |
| Action proposals | `capstone-action-proposal/1` | The host owns business authorization and confirmation. On a lost resolution response the client reads the saved proposal status before taking further action. |
| Client notifications | `capstone-copilot-event/1` | Notifications provide identity and state. A listener cannot veto execution. |
| Gateway call export | `capstone-thread-gateway-calls/1` | The client requests the authorized Thread and pages. A complete trace does not establish complete source-data coverage. |

The executable baseline uses synthetic values in
[`thread-v2.json`](../../packages/capstone-app/src/copilot/contract-fixtures/thread-v2.json)
and a host in
[`publicContract.test.tsx`](../../packages/capstone-app/src/copilot/publicContract.test.tsx).
Run it from a prepared worktree:

```sh
cd packages/capstone-app
npm run check
npx vitest run src/copilot/publicContract.test.tsx src/copilot/CapstoneCopilotPanel.test.tsx src/copilot/scenes.test.ts
```

The synthetic client tests do not prove server compatibility on their own.
Provider-side checks for proposal persistence, gateway trace pages and context
admission are listed in the
[application contract handoff](../handoffs/2026-12-12-capstone-supervision-contract-handoff.md).
Run the relevant provider checks when changing their protocol or persistence.

## Verified combinations

| Client and host | Provider input | Evidence and limit |
| --- | --- | --- |
| Public source exports at this change, pinned from `991be1d5` | Synthetic Thread v2 snapshots, receipts and events | The contract test checks the client. This is not an HTTP integration test. |
| Provider at `991be1d5` | Capstone-owned context and trace tests | The provider tests check context admission and trace pagination. They do not exercise the sample client against a running provider. |
| Earlier or later source revisions | Any provider | Not established by this baseline. Assess the exact pair before claiming support. |

## Change review

For every proposed change, compare a pinned host against both revisions and run
the tests above against each. Record the source revisions, protocol and schema
versions, test results and any external dependencies. Check the supported
authentication modes and the provider-side behavior affected by the change.
An added optional field is compatible only when older participants can ignore it
and the new participant has a safe default when it is absent. Changes to
required fields, field meaning, authorization, identity, cursor behavior,
effect semantics or exported types need explicit migration review.

The `/1` and `/2` markers identify distinct schemas and protocols. They do
not assert compatibility between their versions. Unsupported responses and
protocol negotiation failures must remain visible. Do not infer success from
an accepted command before its execution result is available.

## Migration and rollback

Before an incompatible change, specify supported old and new combinations,
the order of server and client deployment, any required data migration, and a
rollback path. Exercise each claimed combination with its pinned host and
provider. Preserve operation IDs, saved receipts, resource versions and event
cursors across an upgrade. A retried operation must retain its original
identity. Recheck access and resource ownership at use time.

If the new version fails, stop new operations that require it and restore the
last verified client and provider combination. Restore persisted data only when
the migration explicitly supports that rollback. An uncertain operation is
resolved from its existing receipt before a host issues another business
action. A source rollback alone does not establish that changed storage can
be read by the older version.

Publishing an independent client requires a release version, release receipt,
cross-version compatibility matrix and release verification. Those deliverables
remain open. Provider tests do not constitute acceptance by a consuming application.
