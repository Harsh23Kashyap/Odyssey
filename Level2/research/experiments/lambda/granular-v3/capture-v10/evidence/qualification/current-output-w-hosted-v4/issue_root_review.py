"""Root-reviewed issuance for one bounded native W build and local qualification."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil

here = Path(__file__).resolve().parent
root = here.parents[2]
repo = root.parents[5]
draft = json.loads((here / "root-execution-review-DRAFT-v4.json").read_bytes())
assert draft["status"] == "DRAFT_NOT_APPROVED"
assert draft["driver_sha256"] == "3fbc6ec4227ec42af84eb3e9500854680bf6d5c9030641377d61020dfe26ff82"
assert draft["contract_sha256"] == "da78804cce7066a0bbb1ed658b70431a17722100c2e81b0a2b5ce2e564556b55"
assert draft["offline_test_action_id"] == "c5952d615ec6494abb83cd4cae70f1a3"
assert draft["aws_invocation_authorized"] is False
for row in draft["files"]:
    path = root / row["path"]
    raw = path.read_bytes()
    assert not path.is_symlink() and len(raw) == row["bytes"]
    assert hashlib.sha256(raw).hexdigest() == row["sha256"], row["path"]
    assert not re.search(rb"(?:AKIA|ASIA)[A-Z0-9]{16}|X-Amz-Signature=|BEGIN [A-Z ]*PRIVATE KEY|gh[pousr]_[A-Za-z0-9]{20,}", raw), row["path"]
workflow = repo / ".github/workflows/edinburgh-granular-v3-output-w-native-v4.yml"
assert not workflow.exists(), "Preserve any pre-existing workflow; do not overwrite"
shutil.copyfile(here / "output-w-native-candidate-v4.yml", workflow)
assert hashlib.sha256(workflow.read_bytes()).hexdigest() == draft["workflow_sha256"]
draft.update(
    status=draft["required_root_status"],
    reviewed_by="root",
    reviewed_utc=datetime.now(timezone.utc).isoformat(),
    root_review_scope="Complete isolated W-only Rust interface port, pinned current99 fixture source, mandatory native request tests, focused auxiliary tests, and six-positive/five-negative local AL2023 functional matrix. No Lambda deployment or dispatch.",
    reviewed_source_overlay_sha256="dfade65889d8e8d49283b790a86acc487dfd583b8b25b9a57895c654fca1d49e",
    reviewed_against_failed_run="42244629873",
    historical_failed_worker_6af_not_qualified=True,
    root_reviewed_driver_v3_to_v4_diff=True,
    root_reviewed_bootstrap_and_s3_diffs=True,
    root_reviewed_auxiliary_archived_W_diff=True,
    deployment_authorized=False,
    additional_reviewed_launches_max=1,
    automatic_rerun_authorized=False,
)
target = here / "root-execution-review-v4.json"
with target.open("x") as handle:
    handle.write(json.dumps(draft, indent=2, sort_keys=True) + "\n")
print(json.dumps({"status": draft["status"], "review_sha256": hashlib.sha256(target.read_bytes()).hexdigest(), "files_rehashed": len(draft["files"]), "lambda_invoked": False}))
