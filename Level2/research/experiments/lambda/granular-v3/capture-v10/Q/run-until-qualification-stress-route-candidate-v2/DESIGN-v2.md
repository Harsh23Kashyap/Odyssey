# Qualification stress-route candidate v2: design only

Status: **DESIGN FOR REVIEW ONLY**. Candidate v1 is preserved as rejected; it must not be installed. No core source, configuration, gate, reserve, deployment, or campaign state is changed by this document.

## Problem and invariant

The current `run --until qualification` expands to `stress`, `platform:stress`, calibration/platform-calibration, overhead/platform-overhead, faults/platform-faults, operator-mapping, and qualification. The standalone `platform:stress` child rejects the pinned historical sentinel gate; the final qualification validator already has an exact accounting branch for that sentinel. The fix must preserve the standalone platform-stress command and the alias's ordinary behavior whenever the gate is current, missing, or different from the exact historical sentinel.

The only exception is: when the current platform-stress gate's bytes equal the exact historical sentinel, run the exact existing stress-proof branch from frozen `campaign.qualification_platform_evidence` and allow the alias to continue only if that branch returns its expected-failure-accounted, platform-incomplete, not-admitted state. Do not mark or rewrite the platform-stress gate. The ordinary final `qualification` command remains mandatory and unchanged before auxiliary or discovery.

## Isolated facade design

Implement a versioned local facade outside the frozen `python/` tree and outside `python/campaign.py`, for example `Q/run-until-qualification-stress-route-candidate-v2/facade.py`. It invokes the existing `python/campaign.py` child commands in their existing order. For the `platform:stress` step only:

1. Read the gate path, refusing symlinks and malformed/missing files. If gate SHA differs from the exact historical sentinel SHA, invoke the ordinary `campaign.py platform --block stress` command and propagate any failure unchanged.
2. If gate SHA equals the sentinel, load the exact frozen campaign module after verifying its source identity pin, parse its AST, and project only the contiguous statements in `qualification_platform_evidence` from `gate_path_value = gate_path(root)` through the end of the historical/current stress branch, immediately before `fault_module` is initialized. Compile those statements with the original campaign module globals and a local `root` binding. Do not reimplement their guards. Require the actual gate SHA to equal the source module's historical constant before evaluating the projection.
3. The projected validator must return the exact historical stress-accounting mode and exact consumed-reference list. The facade records only validation status and source/input hashes. If extraction, source pin, route result, or references differ, fail closed and do not continue.
4. Continue with the normal calibration, platform-calibration, overhead, platform-overhead, faults, platform-faults, operator-mapping, and qualification child commands. Propagate every failure. Do not catch errors broadly, retry, write gates, or authorize auxiliary/discovery until the normal qualification gate exists and passes its usual validator.

This avoids a second copy of the historical-proof predicate. It also keeps the old parent `python/campaign.py` path untouched. The facade can be a new separately named local/operator entrypoint in a candidate package. Whether the proposed production single-entrypoint packaging can ship a wrapper outside the frozen parent depends on the reviewed package manifest; it must use a new versioned entrypoint/module identity, never replace the old pinned path in-place. If the package cannot carry a sidecar entrypoint, this remains a local runbook workaround and not an alias fix.

## Required review pins and tests before implementation

- Resolve the exact frozen source-freeze/package pin for `campaign.py`; the live working-tree hash alone is not an acceptable frozen identity.
- Verify AST function name, exact source span boundaries, and current source digest before evaluating projected statements. Reject any AST shape/span drift.
- Live read-only integration: exact current historical gate, receipt, stress module, ledger/input refs must pass via the projection; output remains metadata-only; platform gate stays false/ineligible.
- Synthetic negative cases: current non-sentinel gate follows the ordinary platform command path; missing gate follows ordinary fail-closed path; wrong sentinel receipt/hash/binding, changed accounting counts, changed missing IDs, accounting incomplete, gate-write/admission true, malformed AST span, and source-pin mismatch all stop before later alias children.
- Positive normal route: a current valid platform-stress gate uses the ordinary command and preserves the full current route. Other platform gate child commands remain unchanged and mandatory.
- Final qualification remains the existing normal command; no `qualification` gate can be synthesized by the facade. Auxiliary/discovery commands must still fail their current prerequisite checks until qualification is genuinely passed.

## Existing individual-command route

Until a v2 facade is reviewed and source-bound, use the ordinary sequence after platform calibration: `python3 python/campaign.py overhead`; `python3 python/campaign.py platform --block overhead`; `python3 python/campaign.py faults`; `python3 python/campaign.py platform --block faults`; `python3 python/campaign.py operator-mapping`; `python3 python/campaign.py qualification`. Existing per-command prerequisite and gate checks remain active.
