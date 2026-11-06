"""Record the actual failed output qualification without changing admission."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

root = Path(__file__).resolve().parents[3]
folder = Path(__file__).resolve().parent
proof_path = folder / "run-42244629873/original-archive-preservation.json"
proof = json.loads(proof_path.read_text())
assert proof["full_get_verified"] is True
assert proof["archive_bytes"] == 179239796
assert proof["archive_sha256"] == "2f50f3312a039ca24b9fb59a9d8353ceee9da1c385cc7c52d1032703c3706756"
response_path = folder / "run-42244629873/fixture/linux-fixture-request-Wipc-1000-m1769.response.json"
response_bytes = response_path.read_bytes()
assert b"unknown field `output_fixture`" in response_bytes
checkpoint = {
    "schema": "output-worker-interface-failure-checkpoint-v1",
    "recorded_utc": datetime.now(timezone.utc).isoformat(),
    "status": "NATIVE_BUILD_PASSED_FUNCTIONAL_INTERFACE_FAILED",
    "readiness_verified_cells": 37,
    "readiness_required_cells": 40,
    "main_readiness_passed": False,
    "output_worker_qualified": False,
    "lambda_invocations_by_this_action": 0,
    "archive_proof_sha256": hashlib.sha256(proof_path.read_bytes()).hexdigest(),
    "worker_response_sha256": hashlib.sha256(response_bytes).hexdigest(),
    "repair": "Port the complete previously qualified frozen Arrow fixture interface into an isolated current-runtime output source, then rebuild and requalify. Preserve current main Rust source and all failed evidence.",
}
(folder / "verified-interface-failure-checkpoint-v1.json").write_text(json.dumps(checkpoint, indent=2) + "\n")
journal = root.parent / "ENGINEERING-JOURNAL.md"
with journal.open("a") as handle:
    handle.write("\n\n### Verified output-worker interface failure, 6 November 2026\n\n")
    handle.write("The isolated Linux output-worker build passed its 12 Rust auxiliary tests, but its actual functional fixture failed: the worker rejected the required `output_fixture` field. The candidate had retained the digest-window fix without the complete previously qualified frozen Arrow fixture loader. This is an implementation gap. The candidate is not qualified or admitted. The repair must restore typed descriptor validation, catalog binding, full-object S3 fetch and SHA verification, Arrow fixture loading, and output dispatch in an isolated source overlay, then rebuild and requalify. The main query-worker Rust source remains unchanged.\n\n")
    handle.write("The original 179,239,796-byte build-result ZIP was preserved on S3 and read back completely; the independently computed response-body SHA-256 matches `2f50f3312a039ca24b9fb59a9d8353ceee9da1c385cc7c52d1032703c3706756`. Its preservation proof is `capture-v10/evidence/qualification/current-output-w-qualification-reuse-v1/run-42244629873/original-archive-preservation.json`. Preservation does not establish functional qualification. The main readiness sweep remains 37/40; the owner's three-cell extension is recorded but requires reviewed controller integration before dispatch.\n")
study = root.parents[4] / "reports/study-guide/edinburgh-study-guide.html"
text = study.read_text()
start = text.index('<div class="callout" id="approved-three-cell-20261106">')
end = text.index('</div>', start) + len('</div>')
replacement = '<div class="callout" id="approved-three-cell-20261106"><p><b>Current continuation, 6 November:</b> The owner approved up to two additional attempts for each of the three remaining readiness cells; shared readiness stays 231 and the global ceiling stays 15,584. The current runtime has 37 of 40 readiness cells verified. Controller-policy integration remains under review before dispatch. The isolated output-worker Linux build passed 12 Rust auxiliary tests, but the actual functional fixture failed because the worker rejected the required <code>output_fixture</code> field. We are restoring the complete frozen Arrow fixture-loading interface in an isolated source overlay, then rebuilding and requalifying it. The failed candidate remains unqualified. Its complete build-result archive was preserved on S3 and verified by full readback. No discovery, fitted model or confirmation result is claimed; the reserve remains unopened.</p></div>'
study.write_text(text[:start] + replacement + text[end:])
print(json.dumps(checkpoint, indent=2))
