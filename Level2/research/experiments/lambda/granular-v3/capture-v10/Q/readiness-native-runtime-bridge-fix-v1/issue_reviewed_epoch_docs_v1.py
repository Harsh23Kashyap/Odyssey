"""Issue only the reviewed readiness gate-reference successor documents locally."""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

here = Path(__file__).resolve().parent
root = here.parents[1]
draft = here / "successor-docs-draft-v2"
out = here / "root-issuance-v1"

def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def bind(path, raw):
    return {"path": path, "bytes": len(raw), "sha256": sha(raw)}

bindings = json.loads((draft / "beforeimages-and-bindings.json").read_bytes())
old = {}
for name in ("candidate", "review", "activation"):
    row = bindings["old_docs"][name]
    raw = (root / row["path"]).read_bytes()
    assert bind(row["path"], raw) == row
    saved = bindings["preserved_beforeimages"][name]
    assert (here / saved["path"]).read_bytes() == raw
    old[name] = json.loads(raw)
for row in (bindings["old_docs"]["restart_review"], bindings["owner_consent_ref"],
            bindings["current_controller"]["freeze"], bindings["current_controller"]["build"],
            bindings["current_controller"]["gate"], bindings["runtime_deployment_index"]):
    assert bind(row["path"], (root / row["path"]).read_bytes()) == row
candidate = json.loads((draft / "candidate-document-draft.json").read_bytes())["document"]
expected_candidate = dict(old["candidate"], native_transition_gate_ref=bindings["current_controller"]["gate"])
assert candidate == expected_candidate
candidate_raw = encode(candidate)
candidate_ref = bind(bindings["old_docs"]["candidate"]["path"], candidate_raw)
assert candidate_ref == bindings["candidate_ref_after_canonical_serialization"]
review = dict(old["review"], candidate_ref=candidate_ref)
review.update({"reviewed_by": "root", "reviewed_utc": datetime.now(timezone.utc).isoformat(),
               "review_scope": "Readiness metadata successor only: bind the live controller gate to the retained native runtime generation. Runtime99 source/build/index, deployment, restart charges, owner cap scope and all qualification requirements remain unchanged. Controller/native source integrity is independently enforced by the active source bridge. No query or deployment authority is conferred."})
assert review["status"] == "ROOT_REVIEWED_READINESS_NATIVE_EPOCH"
review_raw = encode(review)
activation = dict(old["activation"], candidate_ref=candidate_ref, root_review_sha256=sha(review_raw))
assert activation["status"] == "ACTIVE_FOR_READINESS_EPOCH"
activation_raw = encode(activation)
docs = {bindings["old_docs"]["candidate"]["path"]: candidate_raw,
        bindings["old_docs"]["review"]["path"]: review_raw,
        bindings["old_docs"]["activation"]["path"]: activation_raw}
out.mkdir(exist_ok=False)
started = {"status": "STARTED_LOCAL_EPOCH_DOC_ISSUANCE", "started_utc": datetime.now(timezone.utc).isoformat(),
           "beforeimages": bindings["old_docs"], "planned": [bind(p, b) for p, b in docs.items()],
           "owner_cap_scope": bindings["owner_cap_scope"], "query_invoked": False,
           "deployment_authorized": False, "campaign_admission": False}
(out / "started.json").write_bytes(encode(started))
for relative, raw in docs.items():
    target = root / relative
    temporary = target.with_name(target.name + ".root-epoch-successor.tmp")
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, target)
    assert target.read_bytes() == raw
terminal = dict(started, status="LOCAL_EPOCH_DOCS_ISSUED_NOT_QUERY_ADMISSION",
                completed_utc=datetime.now(timezone.utc).isoformat())
(out / "terminal.json").write_bytes(encode(terminal))
print(json.dumps({"status": terminal["status"], "written": terminal["planned"]}, sort_keys=True))
