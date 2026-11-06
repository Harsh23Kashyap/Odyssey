"""Record actual hosted status and explain the reviewed W checkout repair."""
from pathlib import Path
from datetime import datetime, timezone
import subprocess
import json
import hashlib

here = Path(__file__).resolve().parent
root = here.parents[2]
state = json.loads(subprocess.run(["gh", "run", "view", "42251752090", "--repo", "Harsh23Kashyap/Odyssey", "--json", "status,conclusion,headSha,url,jobs"], check=True, capture_output=True, text=True, timeout=30).stdout)
assert state["headSha"] == "9b03d7a34000a46e0071b1e839dd2ef4f9bac3ad"
proof_path = here / "actual-sparse-corrected-v5-positive.json"
assert hashlib.sha256(proof_path.read_bytes()).hexdigest() == "362bf788fa4b2f9863df2fc81cb37689100b3d4a3a578b3f392238b250410163"
checkpoint = {"schema": "W-v5-hosted-run-checkpoint-v1", "observed_utc": datetime.now(timezone.utc).isoformat(), "actual_github_state": state, "prior_failed_run": "42249553324", "actual_sparse_preflight_sha256": hashlib.sha256(proof_path.read_bytes()).hexdigest(), "readiness_verified_cells": 37, "readiness_required_cells": 40, "output_worker_qualified": False, "main_campaign_admitted": False, "reserve_opened": False, "lambda_invocations_by_this_action": 0}
(here / "live-run-42251752090-checkpoint-v1.json").write_text(json.dumps(checkpoint, indent=2) + "\n")
journal = root.parent / "ENGINEERING-JOURNAL.md"
with journal.open("a") as handle:
    handle.write("\n\n### Complete W-only port and exact sparse preflight, 6 November 2026\n\n")
    handle.write("The complete output-worker interface was restored in isolated source-overlay-v3: typed fixture descriptor validation, embedded catalog binding, complete S3 object fetch and SHA verification, Arrow fixture loading, direct output writing, and the bounded 128-row digest. A W-only event sidecar documents the three additional hook names without changing the main event catalog. The packet passed 29 offline checks. New native bootstrap request tests are mandatory before the Lambda worker build; their execution is not inferred from the offline checks.\n\n")
    handle.write("Hosted run 42249553324 stopped before compilation because sparse checkout omitted fixture-source-inputs.json. The failed logs are retained under action 32c96d3a58384450897a906f14f11aee. Review then traversed every recursive contract and review reference, reproduced the old failure using the exact Git commit, and passed both unchanged driver CLI preflights using the exact corrected sparse tree at commit 9b03d7a34000a46e0071b1e839dd2ef4f9bac3ad. All 79 references were present and hash-checked. Only the Linux/x86 platform predicates were mocked on this Mac; compilation and native runtime behavior remain separate requirements. The proof is capture-v10/evidence/qualification/current-output-w-hosted-v4/actual-sparse-corrected-v5-positive.json.\n\n")
    handle.write(f"The separately reviewed corrected run is {state['url']}; observed state {state['status']}, conclusion {state['conclusion'] or 'not terminal'}. Its actual job/step state is saved in live-run-42251752090-checkpoint-v1.json. No W qualification, main admission, discovery result, fitted coefficient, confirmation result or reserve opening is claimed. Main readiness remains 37/40 while the exact controller source bridge and public verify-local integration are completed.\n\n")
    handle.write("The 138,215,456-byte duplicate old W build-fixture-handoff.tar.gz cache member was evicted only after checking its exact SHA, descriptor, and containing raw ZIP's completed S3 full-readback proof. All small metadata and failed evidence remain available; the complete raw ZIP remains on S3. This applies the owner's approved S3 archive plus bounded local cache amendment, rather than deleting research evidence.\n")
study = root.parents[4] / "reports/study-guide/edinburgh-study-guide.html"
text = study.read_text()
start = text.index('<div class="callout" id="approved-three-cell-20261106">')
end = text.index('</div>', start) + len('</div>')
replacement = '<div class="callout" id="approved-three-cell-20261106"><p><b>Current continuation, 6 November:</b> The current main runtime has 37/40 readiness cells verified. The owner approved up to two additional attempts for each remaining cell, with shared readiness 231 and global ceiling 15,584 unchanged. The controller bridge and its actual public verification route remain under review before dispatch. The complete isolated output-worker fixture interface is now restored. Its packet passed 29 offline checks and the corrected exact Git sparse tree passed both build and qualification preflights with all 79 referenced files checked. <a href="https://github.com/Harsh23Kashyap/Odyssey/actions/runs/42251752090">The reviewed Linux build and local functional matrix</a> has been launched; native qualification remains unproven pending its results. The earlier missing-interface and sparse-checkout failures are retained. No discovery, fitted model or confirmation result is claimed; the reserve remains unopened.</p></div>'
study.write_text(text[:start] + replacement + text[end:])
print(json.dumps({"run": "42251752090", "status": state["status"], "conclusion": state["conclusion"], "journal_and_study_updated": True, "qualification_claimed": False}))
