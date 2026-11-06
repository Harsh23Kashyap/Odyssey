"""Bind root's three-file source review to the exact raw preflight result."""
import hashlib
import json
import os
from datetime import datetime,timezone
from pathlib import Path

here=Path(__file__).resolve().parent
root=here.parents[1]
relative="evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1/prefreeze-source-root-review-v1.json"
target=root/relative
def sha(raw):return hashlib.sha256(raw).hexdigest()
def ref(path):
    raw=(root/path).read_bytes()
    return {"path":path,"bytes":len(raw),"sha256":sha(raw)}
old=target.read_bytes()
assert sha(old)=="35bafa1e4fc9a428112f5574677dd460c22d61881e380ce4b4c2f5ffe9bfc6ee"
manifest_ref=ref("Q/runtime99-controller-allowlist-v22/candidate-v1/staged-manifest-v22.json")
assert manifest_ref["sha256"]=="5aab391b3166a89dec030fd9a203ca35da6a97af72e75d9c0487e24f64b106af"
preflight_ref=ref("Q/runtime99-controller-allowlist-v22/candidate-v1/preflight-raw-v1.json")
assert preflight_ref["sha256"]=="23863b8947be25b10bfbd5f441dff84cf14e46e865b55201c0fe4fdf1b6fc83c"
preflight=json.loads((root/preflight_ref["path"]).read_bytes())
assert preflight["staged_manifest_ref"]==manifest_ref
assert preflight["status"]=="RUNTIME99_CONTROLLER_SUCCESSOR_PREFLIGHT_VALIDATED_PENDING_ROOT_REVIEW"
manifest=json.loads((root/manifest_ref["path"]).read_bytes())
for row in manifest["files"]:
    actual=(root/row["path"]).read_bytes()
    assert len(actual)==row["staged_bytes"] and sha(actual)==row["staged_sha256"]
review=json.loads(old)
review.update({"staged_manifest_ref":manifest_ref,"preflight_result_ref":preflight_ref,
               "source_patch_map":preflight["source_patch_map"],
               "allowed_source_paths":preflight["source_patch_paths"],
               "native_parent_proof_refs":preflight["prior_native_proof_refs"],
               "parent_runtime":preflight["runtime_parent"],
               "focused_python_tests":807,"focused_test_action_id":"f6b7f485460d45f08e341f35f214ab1e",
               "materializer_ref":ref("Q/readiness-native-runtime-bridge-fix-v1/retire_graph_refresh_pin_v1.py"),
               "prior_materialization_action_ids":["9f7a1d7d477f4ce98734a4010a15b30b","a78c8bd31b8f48e6a01fd2f785cac309"],
               "reviewed_utc":datetime.now(timezone.utc).isoformat(),
               "review_scope":"Same twelve-path cumulative controller plan from runtime99; exactly three after-rows changed from f693: native/controller readiness separation, matching admission-source pin, and direct tests.807canonical Python tests passed. Native artifacts and user attempt limits are unchanged. This approves local source verification/freeze preparation only; source/build publication, archive closure and new graph remain required before query dispatch."})
assert review["campaign_admission"]is False and review["deployment_authorized"]is False
(here/"prefreeze-review-before-f69.json").write_bytes(old)
raw=(json.dumps(review,sort_keys=True,indent=2)+"\n").encode()
temporary=target.with_name(target.name+".v22.tmp")
with temporary.open("xb")as stream:
    stream.write(raw);stream.flush();os.fsync(stream.fileno())
os.replace(temporary,target)
print(json.dumps({"status":review["status"],"review_ref":ref(relative),"source_paths":len(review["allowed_source_paths"])}))
