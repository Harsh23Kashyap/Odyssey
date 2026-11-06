"""Preserve the old graph and renew only the readiness adapter source pin locally."""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

here=Path(__file__).resolve().parent
root=here.parents[1]
out=here/"retired-f69-graph-v1"
decision=root/"Q/runtime99-bridge-cap-graph-issuer-v2/root-decision-v1.json"
assert hashlib.sha256(decision.read_bytes()).hexdigest()=="7fd6d39ad34a150b6f8249238088dcaba348b85cc83d78dbb5fa686c59e0a9c0"
allowed=json.loads(decision.read_bytes())["allowed_write_paths"]
assert len(allowed)==7
paths=[p for p in allowed if p.startswith("evidence/qualification/")]
assert len(paths)==len(set(paths))==6
cap_path=next(p for p in paths if p.endswith("/candidate-v4.json"))
source_rows=[("python/readiness_cell_cap_extension.py","ddf5bb9b2f2d6a2ada352dde700a7224ec2928288ef3870ecc3a725af0c7262b","dcc57c03d1dd84f6ad9d19e188d842c4ceacf7909763620509e3582f01715c2a"),
             ("tests/test_readiness_budget_epoch_admission.py","d8ac8bab10a8be9b10ce13092bdbd77878ba4349180e3f98b3db148a08a78aa7","abc87a35bb58b2dce3fcd6ee22fed41b59c702a4f748efe7c364b00c7da69d2e")]
def sha(raw):return hashlib.sha256(raw).hexdigest()
def encode(value):return (json.dumps(value,sort_keys=True,indent=2)+"\n").encode()
before={}
for relative in paths+[r[0] for r in source_rows]:
    path=root/relative
    assert path.is_file() and not path.is_symlink()
    before[relative]=path.read_bytes()
after={}
for relative,old_digest,new_digest in source_rows:
    assert sha(before[relative])==old_digest
    raw=(here/"candidate"/relative).read_bytes()
    assert sha(raw)==new_digest
    after[relative]=raw
assert sha((root/"python/readiness_budget_epoch_admission.py").read_bytes())=="90f785a27f53ee58f4b45e534a6431e60ceca67b6d645570cc2720eb0b014499"
candidate=json.loads(before[cap_path])
old_pin=candidate["source_pins"]["python/readiness_budget_epoch_admission.py"]
assert old_pin=={"bytes":56420,"sha256":"beb35d45f4b0b5588f504427dbd229d3e513511a7a735e9506c7ebfd38cf85a9"}
candidate["source_pins"]["python/readiness_budget_epoch_admission.py"]={"bytes":67992,"sha256":"90f785a27f53ee58f4b45e534a6431e60ceca67b6d645570cc2720eb0b014499"}
assert candidate["status"]=="OWNER_APPROVED_ROOT_REVIEW_PENDING"
after[cap_path]=encode(candidate)
out.mkdir(exist_ok=False)
started={"status":"STARTED_LOCAL_GRAPH_RETIREMENT_AND_PIN_REFRESH","started_utc":datetime.now(timezone.utc).isoformat(),
         "before_refs":[{"path":p,"bytes":len(b),"sha256":sha(b)}for p,b in before.items()],
         "after_refs":[{"path":p,"bytes":len(b),"sha256":sha(b)}for p,b in after.items()],
         "query_invoked":False,"campaign_admission":False,"attempt_caps_changed":False}
(out/"started.json").write_bytes(encode(started))
for relative,raw in before.items():
    saved=out/"beforeimages"/relative;saved.parent.mkdir(parents=True,exist_ok=True)
    saved.write_bytes(raw);assert saved.read_bytes()==raw
for relative in paths:
    if relative!=cap_path:(root/relative).unlink()
for relative,raw in after.items():
    target=root/relative;temporary=target.with_name(target.name+".source-renewal.tmp")
    with temporary.open("xb")as stream:
        stream.write(raw);stream.flush();os.fsync(stream.fileno())
    os.replace(temporary,target);assert target.read_bytes()==raw
terminal=dict(started,status="OLD_GRAPH_PRESERVED_PENDING_NEW_SOURCE_QUALIFICATION",completed_utc=datetime.now(timezone.utc).isoformat())
(out/"terminal.json").write_bytes(encode(terminal))
print(json.dumps({"status":terminal["status"],"retired_graph_documents":5,"pending_candidate_sha256":sha(after[cap_path]),"query_invoked":False}))
