#!/usr/bin/env python3
"""Save a bounded v2 design for review; do not implement or execute it."""
import hashlib
import json
import shutil
from pathlib import Path

root = Path(__file__).resolve().parents[2]
out = Path(__file__).resolve().parent
readiness = root / "Q/post-qualification-runbook-readiness-v1/READINESS.md"
backup = out / "READINESS-v3-before-v2-design.md"
versioned = out / "READINESS-v4.md"

design = r'''# Qualification stress-route candidate v2: design only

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
'''

target = out / "DESIGN-v2.md"
target.write_text(design)
digest = hashlib.sha256(target.read_bytes()).hexdigest()
record = {
    "schema_version": 1,
    "status": "DESIGN_ONLY_NOT_IMPLEMENTED",
    "candidate_v1_disposition": "REJECTED_AND_PRESERVED",
    "design_path": str(target.relative_to(root)),
    "design_bytes": target.stat().st_size,
    "design_sha256": digest,
    "parent_campaign_source_path_preserved": "python/campaign.py",
    "requires_frozen_campaign_source_pin_before_implementation": True,
    "gate_written": False,
    "dispatch_performed": False,
}
(out / "design-record-v2.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")

old = readiness.read_text()
old_block = "The current cumulative `run --until qualification` alias remains blocked by its standalone `platform:stress` step: that step rejects the intentionally retained historical stress-gate sentinel before the final `qualification` command can apply the exact expected-failure accounting route. The final qualification validator accepts only the pinned old gate/receipt plus accounting 14 accepted, 4 expected failures, 18 historical exclusions, exact missing runtime IDs, and explicit non-admission; it does not pass or rewrite `platform-stress`. An isolated candidate at `Q/run-until-qualification-stress-route-candidate-v1/` skips only that redundant alias step and leaves the validator and every other gate strict. It is NOT INSTALLED and NOT ADMISSION evidence."
new_block = "The cumulative `run --until qualification` alias currently stops at its standalone `platform:stress` step on the retained historical sentinel, before final qualification can apply the exact accounting route. Candidate v1, which unconditionally omitted that step and copied its predicate, was rejected and preserved at `Q/run-until-qualification-stress-route-candidate-v1/`. Candidate v2 is design only at `Q/run-until-qualification-stress-route-candidate-v2/DESIGN-v2.md`: preserve ordinary/current platform-stress behavior, and allow only the exact sentinel route after evaluating a source-hash-pinned AST projection of the existing frozen qualification validator. It remains NOT IMPLEMENTED, NOT INSTALLED, and NOT ADMISSION evidence; do not implement until the exact frozen campaign source pin and AST span are reviewed. Final normal qualification remains mandatory before auxiliary/discovery."
assert old.count(old_block) == 1
assert not backup.exists() and not versioned.exists()
shutil.copyfile(readiness, backup)
readiness.write_text(old.replace(old_block, new_block, 1))
versioned.write_text(readiness.read_text())
assert versioned.read_bytes() == readiness.read_bytes()
assert readiness.read_text().count("Candidate v1, which unconditionally omitted") == 1
record["readiness_v4_path"] = str(versioned.relative_to(root))
record["readiness_v4_sha256"] = hashlib.sha256(versioned.read_bytes()).hexdigest()
record["readiness_v3_backup_path"] = str(backup.relative_to(root))
(out / "design-record-v2.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
print(json.dumps({"status": record["status"], "design_path": record["design_path"],
                  "design_sha256": digest, "readiness_v4_sha256": record["readiness_v4_sha256"]}, sort_keys=True))
