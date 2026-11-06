"""Install only the two reviewed readiness adapter/test files and retain beforeimages."""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

here=Path(__file__).resolve().parent
root=here.parents[1]
rows=[("python/readiness_budget_epoch_admission.py",
       "beb35d45f4b0b5588f504427dbd229d3e513511a7a735e9506c7ebfd38cf85a9",
       "90f785a27f53ee58f4b45e534a6431e60ceca67b6d645570cc2720eb0b014499"),
      ("tests/test_readiness_budget_epoch_admission.py",
       "28ba7d85acd0161132dc2bec148cc86779c48437a51d93f1960654979ba9a6b0",
       "d8ac8bab10a8be9b10ce13092bdbd77878ba4349180e3f98b3db148a08a78aa7")]
def digest(raw):return hashlib.sha256(raw).hexdigest()
def encode(value):return (json.dumps(value,sort_keys=True,indent=2)+"\n").encode()
contents=[]
for relative,before,after in rows:
    old=(root/relative).read_bytes();new=(here/"candidate"/relative).read_bytes()
    assert digest(old)==before and digest(new)==after
    contents.append((relative,old,new))
out=here/"materialization-v1"
out.mkdir(exist_ok=False)
started={"status":"STARTED_TWO_FILE_CONTROLLER_INSTALL","started_utc":datetime.now(timezone.utc).isoformat(),
         "scope":"Only readiness adapter and its direct test; no source freeze, native build or query admission",
         "test_action":"c25710c6b354410780f03be8b26e2938","rows":rows,"query_invoked":False}
(out/"started.json").write_bytes(encode(started))
for relative,old,new in contents:
    saved=out/"beforeimages"/relative;saved.parent.mkdir(parents=True,exist_ok=True)
    saved.write_bytes(old)
    assert saved.read_bytes()==old
for relative,old,new in contents:
    target=root/relative;temporary=target.with_name(target.name+".reviewed-adapter.tmp")
    with temporary.open("xb") as stream:
        stream.write(new);stream.flush();os.fsync(stream.fileno())
    os.replace(temporary,target)
    assert target.read_bytes()==new
terminal=dict(started,status="TWO_REVIEWED_FILES_INSTALLED_REQUALIFICATION_REQUIRED",completed_utc=datetime.now(timezone.utc).isoformat())
(out/"terminal.json").write_bytes(encode(terminal))
print(json.dumps({"status":terminal["status"],"changed_paths":[r[0]for r in rows],"query_invoked":False}))
