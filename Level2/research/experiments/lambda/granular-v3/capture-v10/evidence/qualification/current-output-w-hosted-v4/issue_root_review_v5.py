"""Issue the narrow sparse-checkout correction; retain v4 authority and failure."""
from pathlib import Path
import hashlib
import json
from datetime import datetime, timezone

here = Path(__file__).resolve().parent
root = here.parents[2]
repo = root.parents[5]
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
old = here / "root-execution-review-v4.json"
assert sha(old) == "856d93c96d38ba4ad60e546968ccfd1d303802dfc21f3ace47a14acc7c1ca5ff"
review = json.loads(old.read_bytes())
audit = json.loads((here / "recursive-sparse-audit-v5.json").read_bytes())
assert sha(here / "recursive-sparse-audit-v5.json") == "a88f679296729433f8ba6bb0d59859b2fd0ccbefdacca78e8a7d0631da5a7ec7"
assert len(audit["references"]) == 78
assert audit["original_sparse_missing"] == ["evidence/qualification/current-output-w-hosted-v1/fixture-source-inputs.json"]
assert all(x["corrected_sparse_included"] and x["git_tracked"] for x in audit["references"])
files = {row["path"]: row for row in review["files"]}
for item in audit["references"]:
    row = item["reference"]
    files[row["path"]] = row
candidate = here / "output-w-native-candidate-v5.yml"
assert sha(candidate) == "24fe90e626742579b4ac9bbbc8af93d971ee5ac250b90b4864ebde3ddb566174"
relative = str(candidate.relative_to(root))
files[relative] = {"path": relative, "bytes": candidate.stat().st_size, "sha256": sha(candidate)}
for row in files.values():
    p = root / row["path"]
    assert p.is_file() and not p.is_symlink()
    assert p.stat().st_size == row["bytes"] and sha(p) == row["sha256"], row["path"]
workflow = repo / ".github/workflows/edinburgh-granular-v3-output-w-native-v4.yml"
assert sha(workflow) == "4d766142bb38ba7368430d3b3662b8b26305d5466d85f27de4378bbe21d619b4"
workflow.write_bytes(candidate.read_bytes())
review.update(
    reviewed_utc=datetime.now(timezone.utc).isoformat(),
    workflow_sha256=sha(workflow),
    files=[files[p] for p in sorted(files)],
    prior_root_review_sha256=sha(old),
    prior_preflight_failed_run="42249553324",
    prior_preflight_failed_source_commit="2f3330f49272419f00e44d9b3983e4891b4fbb17",
    correction_scope="Add the one omitted fixture-source-inputs manifest in both sparse checkouts and select this separately issued review. Driver, Rust source and native test commands remain byte-identical.",
    all_recursive_contract_refs_reviewed=True,
    all_recursive_contract_refs_audit_sha256=sha(here / "recursive-sparse-audit-v5.json"),
    exact_git_sparse_positive_required_before_push=True,
    additional_reviewed_launches_max=1,
    automatic_rerun_authorized=False,
)
out = here / "root-execution-review-v5.json"
with out.open("x") as handle:
    handle.write(json.dumps(review, indent=2, sort_keys=True) + "\n")
print(json.dumps({"status": review["status"], "review_sha256": sha(out), "files_rehashed": len(files), "push_authorized_before_sparse_positive": False}))
