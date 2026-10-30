# Independent peer review: measurement context v4

## Decision

**Conditional GO for root to run the fresh, read-only pending-baseline preparation after the current batch has settled.** This is not approval of the resulting baseline, and it does not authorize preflight, ACK creation, `--apply`, worker dispatch, SDK use, or activation. Root must inspect the fresh preparation and independently verify its counters, gates, pins, and protected-ledger state before deciding any next step.

## Reviewed evidence

- Candidate package: `evidence/qualification/measurement-context32-cap9-v4`
- Frozen `source-identities.json`: SHA-256 `35dd5e47a78acdfcab29b6a1cac580e9bb2dc75c5b3aca74787b99685aba75d9`
- Frozen `context-index.json`: SHA-256 `38260a555376b8d7812324b1bf655006b3a04ab9f91f9a9a409c0fe4e0921074`
- Offline test run: action `511fbde903e3470a801debe1e6ce1e3e`, terminal status `SUCCEEDED`, exit code 0; 35 tests passed.
- Reviewed source and tests for the view canonicalizer, owned verifier hook, cap-policy wrapper, supervisor constructor/snapshot path, builder collect-to-snapshot path, runpy campaign namespace assertion, and the existing batch/ACK/transport guard code.

The test action was offline. It did not run a real source-closure verification, read or validate live gates/ledgers, call an SDK, create an ACK, or invoke a worker.

## Findings

1. **The v3 view-alias defect is addressed in the staged adapter.** `canonical_controller` accepts the exact raw `sys.modules['controller']` object or unwraps only the two pinned `ControllerView` class definitions. It checks registered class identity, source-body digest, compiled method code/globals/closures, instance keys, cycles, and nesting depth. Both the public policy wrapper and source hook operate on the raw controller, so the budget-view instance and its counter callable remain intact.
2. **Ownership restoration is covered for normal and exceptional exits.** Nested scopes reuse the current same-thread ownership and wrapper. Foreign aliases, roots, threads, modified view methods, and stolen aliases are rejected. The hook restores all three original `verify_sources` aliases in `finally`; the cap policy also restores `campaign.configuration`, `controller.append_jsonl`, and `runpy.run_path`.
3. **The actual runpy-loaded campaign namespace is checked before its main function runs.** This closes the path where the CLI could otherwise execute with an unowned `verify_sources` alias. The builder and supervisor call paths use the canonical imported controller and their respective known views.
4. **No change to native measurement identities or stated limits was found in the reviewed adapter.** The package keeps the documented 32-attempt cadence, cap policy, shared/global/auditor ceilings, CellState and ACK lifecycle, and transport/fullGET guards. The source specialization still performs a full current and archived source hash on each call; it does not cache verification results. The optimization removes only the discarded first artifact-hash pass.

## Limits and conditions

- The two view integration tests use the real constructor/collect/snapshot wrapper path but replace expensive snapshot bodies and gate, ledger, and hash payloads. They demonstrate alias/context handoff and restoration; they do not validate current production gate or ledger state. A fresh root preparation is therefore necessary evidence and must remain pending-only.
- `source_hook.installed` uses a process-global `_OWNED` state and has no lock. Its check/build/set sequence is not safe against concurrent first-entry scopes. The conditional GO assumes the currently serialized builder/supervisor lifecycle enters the hook on one thread; do not broaden concurrent use without adding and testing synchronized ownership.
- Synthetic tests exercise verifier substitutions and temp-file equivalence cases. They do not prove current source closure, current cloud state, SDK behavior, or a controlled performance improvement. The prior one-off timing comparison is not repeated evidence for v4.
- This review does not establish that all runtime gate/ledger inputs are currently valid. It makes no statement about reserve contents; none were read.

## Root next step

Once the active batch is settled, root may run the package's documented preparation command to produce a new `PENDING_ROOT_REVIEW` baseline. Root should verify the action receipt and resulting file hash, inspect the exact current counters/gates/pins and `attempt_allowance`, and review that artifact separately. This peer review does not approve relabeling an older baseline or proceeding to preflight/ACK/apply.
