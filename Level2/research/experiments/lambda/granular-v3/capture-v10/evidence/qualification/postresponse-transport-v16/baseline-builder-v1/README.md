# Fresh pending stress baseline builder

This builder is staged for review. It has not generated an actual stress baseline, created an ACK, invoked AWS, or admitted a run. The original immutable `baseline.pending.json` remains unchanged.

After normal deploy, zero-dispatch readiness finalization, platform-readiness and operator-mapping have all refreshed successfully:

```sh
python3 evidence/qualification/postresponse-transport-v16/baseline-builder-v1/prepare_stress_baseline.py --root "$PWD" --output evidence/qualification/postresponse-transport-v16/stress-baseline-v14-r1.pending.json
```

The output must be fresh and directly inside the transport package. It always has `status=PENDING_ROOT_REVIEW`, `reviewer=null`, actual counters, current V14 context hashes, source/gate pins and the planned first dispatchable stress cell. It cannot approve its output. Root must independently review and create a separate reviewed baseline before the original supervisor's normal preflight/apply interface can accept it.

The builder checks the already reviewed V14 package index and every indexed byte; pins the actual issued V14 canonical; rejects an existing ACK; checks each required current gate; and uses normal campaign/shared-budget locks while taking the snapshot. It calls the unchanged production stress supervisor's readonly snapshot on the pending data without changing its status or invoking its constructor/apply method. No artificial ROOT_REVIEWED status is created.

For shared counters it reuses the exact previously reviewed `bounded-fault-driver-v1/budget_adapter.py` and `fault_contract.py`. This private copy preserves native accounting but returns reserve count zero only when that ledger is absent; any existing/symlink reserve ledger stops before reading it. This avoids the ordinary controller's integrity-count reserve access. There is no active controller function replacement. All related-root reserve paths receive existence checks only. Those two exact dependency hashes are included in the pending baseline pins.

The published baseline becomes stale if another attempt/gate/source changes afterward; the unchanged supervisor rechecks its expected counters, source pins and gates before operation. A pending file is not operational permission. The first stress run remains one worker attempt with the existing global/shared/per-cell/session limits.

Four focused offline tests cover package-identity failure before production imports, reserve existence/broken-symlink rejection without protected reads, output freshness/containment, and inability to emit a reviewed status. They do not replace the actual root-run snapshot against the completed gates. The actual baseline has deliberately not been prepared by this agent.
