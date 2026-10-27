# Output-only worker role candidate

This package stages separate role selection for the 12 Arrow output cells. It is a candidate only: the sidecar is pending, the fixture archive catalog is `NOT_ARCHIVED`, and no output-specific worker source freeze, built package, deployment index, or qualification receipt exists. Nothing here changes the active campaign, main deployment, gates, budgets, or worker.

## Plan fit and scope

The approved plan says: “We will also run a small set of controlled operator and output-writing probes.” It does not prohibit a role-specific worker. The existing `config/workloads.json` enumerates the 12 `Wipc/Wparquet-{1000,10000,100000}-m{1769,10240}` cells; the operator `T` probes remain on the main worker.

The output runtime candidate implements literal archived Arrow IPC fixture loading. This package adds the deployment identity and routing boundary around that worker. It uses a separate `output-role.json` sidecar and leaves `config/campaign.json` byte-for-byte unchanged. The candidate never routes a non-output cell to the output role, and an output cell cannot fall back to the main role when output qualification is missing.

## Identity bindings

The main role is the actual bridged deployment generation recorded by the compatibility receipt, not the current controller build:

- deployed source freeze: `8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f`
- deployed build manifest: `223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8`
- worker package: `8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea`
- telemetry layer: `613d82e995075e5712363269d3f56a577908a34fa0ee6edb7a8dbbe7faa29db7`
- existing main deployment index: `evidence/deployment/generations/8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f/223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8/index.json` (SHA-256 `115868ff5590cc9ac94bcd90aa439bf17c075095fbf3423726ee14a9612b039d`)
- active campaign config: `config/campaign.json` (SHA-256 `68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da`)

`role-source-closure.json` also records the current controller freeze/build identity and the compatibility receipt, so those are not conflated with the deployed native worker. The output role needs its own source freeze, build manifest, build recipe receipt, package SHA, deployment index, and qualification receipt. Those fields remain null in the pending sidecar rather than borrowing the main worker's package hash.

## Candidate behavior

- `worker_roles.py` selects a role only by exact membership in the frozen output-cell catalog and verifies the row's format, row count, scale factor, memory, and partitions.
- The output role loader binds the exact main generation and shared telemetry layer, separate function prefix, source freeze, build manifest, build recipe, package bytes, output cell map, archived fixture catalog, three unique immutable fixture identities and their full-object receipts, output deployment index, function versions/configurations, and output-only qualification receipt.
- `run_block` continues to use the existing main deployment rows for query and operator cells. For output cells it selects the independent output binding, validates the live Lambda configuration with the same complete `validate_function` contract used by the main role, records role manifest identity in `DISPATCH`, and passes the output package SHA into the existing output-fixture request identity. The Rust request wire schema is unchanged.
- The auxiliary ledger cohort classifier handles main and output attempts by cell role. Old main-worker results for output cells become historical once the output role is qualified; they require the existing immutable-prefix restart review and do not satisfy output fixture repetitions. Dispatches continue to count against the existing per-cell and shared caps.
- If the output manifest is missing or pending, existing main-role operator history remains current, old main-worker output history is not classified as output-role history, and the first output cell that can dispatch fails closed. A block cannot be reported complete as an output suite while the output role is unqualified.

## Verification

Run from the capture root:

```sh
PYTHONPATH=evidence/qualification/output-only-deployment-v1/sources/candidate/python:python:evidence/qualification/output-only-deployment-v1/tests python3 -m unittest discover -s evidence/qualification/output-only-deployment-v1/tests -v
```

The 19 offline tests cover all 160 main and 112 operator request byte comparisons, all 12 output and all operator catalog routes, strict pending/qualified role manifests, fake SDK configuration mismatches, the actual candidate `run_block` handoff to main/output bindings, dual-role cohort classification, historical-output review, and no cap refund. They do not run AWS calls or a production campaign.

## Required before any output dispatch

1. Archive the exact three prepared Arrow IPC byte strings and obtain versioned objects plus actual full-object GET receipts. The existing r3 preparation manifest is local-only and has null object versions.
2. Build the strict `config/output-fixture-catalog.json` from those receipts and verify its source manifest, SQL, reference, row/schema/digest identities. No archive or receipt is supplied here.
3. Produce a separate output worker source freeze and build manifest that include the runtime, routing code, native changes, Cargo lock/vendor closure, and exact output fixture catalog.
4. Build and test that output package independently. Produce output deployment rows only for memories 1769 and 10240, with a prefix distinct from the main role, while binding the same verified telemetry layer identity.
5. Complete the output-only native and Lambda qualification, issue a receipt bound to the final manifest/index/package/catalog, then replace the pending sidecar under a new immutable candidate identity.
6. Re-run ordinary source, build, deployment, request, cohort, and gate checks. Keep all main/query/operator observations and campaign limits under their existing identities; do not claim output or main campaign admission from this staging candidate.

No active sources or gates were edited. No AWS API, deployment, invocation, reserve access, cap changes, or campaign dispatch was performed.
