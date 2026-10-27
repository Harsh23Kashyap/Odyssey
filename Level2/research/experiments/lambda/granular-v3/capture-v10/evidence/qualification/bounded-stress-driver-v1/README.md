# Bounded stress continuation candidate

This evidence-only package is prepared for review after all 40 readiness cells, platform-readiness and operator-mapping have passed. `baseline.pending.json` is deliberately non-executable: it has no reviewer, counters or file-pin map. It refuses before loading a helper, writing an ACK or making a network call. No stress dispatch has been performed by this package.

Each approved slice permits exactly one `campaign.py stress --limit 1` invocation. A fresh reviewed baseline is required for the next slice. Main benchmark, confirmation and reserve are outside scope. The global cap remains 15,584; shared stress cap remains 51, which includes historical charges. The local 16-cell/two-attempt policy is unchanged. At most two additional auditor sessions are allowed per slice and all sessions must settle before completion.

`source-reuse-pins.json` pins the exact reviewed V6 readiness helper d45d33d7c7289eb24544daa9f7082450dc266f5fb6a7b94ba43e8fa832f72d7a. Legacy `v5_path` and `v5_sha256` keys now contain V6 values for internal compatibility. Its exact stdout-linked command attribution and owned-ACK cleanup are reused; no worker/controller/source gates are changed. Original V5 pins and supervisor bytes are retained in `review-originals`.

The full-object audit seam accepts only stress session/query identities. It validates actual deployed auditor wire/output schema, reads the final S3 object bytes and checks their hashes. It does not create sessions, invoke a worker, append outcomes, or alter an existing ledger. The slice requires exact dispatch/outcome deltas, preserves ledger prefixes and other block bytes, verifies combined budget charges, and rejects duplicate outcomes. A successful query requires all eight qualification flags, no qualification errors, query/correctness success, production FEASIBLE_COMPLETE state and a settled auditor session. Typed resource failures use the actual production cell classifier; the first failure stops for review before a second attempt. Unknown/cap-exhausted or identity/platform-incomplete outcomes require recovery.

The owned ACK is retired on every ordinary or exceptional exit, including a CLI/cache hold. A zero-dispatch PAUSED_LOCAL_ARCHIVE_CACHE remains a recovery stop, never a silently retried query. Every future slice must use new actual baseline counters and hashes rather than replaying prior dispatches.

## Offline tests actually executed

- 12 tests passed before V6 migration, action f32f810fff254cd39687905b48d5ce59.
- 12 passed after V6 migration, action 1f02f9b479904728be9d730187c03bac.
- 13 passed after adding exact V6 stress-attribution and wrong-operation regression, action 35746c416d9d4d68a003e4df0b04914a.

Coverage includes pending-baseline refusal, explicit caps, actual CellState one/two resource failures, unknown failure rejection, successful slice plus fullGET seam, ACK cleanup on failures, zero-dispatch cache hold, duplicate outcome protection, wire block restrictions and exact budget deltas. Fixtures are synthetic except source/wire contract checks; these tests do not claim a deployed stress run.

Independent root pass before supplemental scope hardening: action 4c9e6af50fd14551b26c6e0808007232, 14 tests. Final supplemental fullGET source/request/ledger scope validation is now explicit inside the stress auditor; no readiness-specific validator is applied to stress evidence. Fifteen tests passed action 614c926fec774b88b50aad68e5c3f358, including START source/request, wrong block, altered row hashes, role/order and duplicate terminal rejection. The analysis prefix is freshly derived from actual ledger bytes, not claimed as a field in the historical SessionClient receipt.

## Admission still required

Protected future ledger snapshots retain both existence and bytes; creating an empty previously absent ledger is a change. The actual current absent nonreserve ledgers and synthetic appearance/deletion scenarios are covered by the 14-test pass action 8afc6dd4052c4f16bda4b899a25c7ed8.

The owner must freeze a fresh reviewed baseline containing actual settled counts and current hashes for this package, V6 helper, source/build/canonical qualification, stop request, stress and readiness orders, readiness/platform-readiness/operator-mapping/deploy and all existing campaign prerequisites. Run read-only preflight first. Obtain independent candidate review and keep one controller. Never use the pending manifest for execution. Readiness continuation and the V13 native worker remain unchanged.

The CLI interface is `stress_supervisor.py --root <capture-root> --baseline <reviewed-json> --baseline-sha <actual-sha>` for preflight; only an explicitly admitted owner invocation adds `--apply`. These are interface descriptions, not claims of executed cloud commands.
