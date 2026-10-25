"""Snapshot the latest failed readiness attempt without changing campaign state."""
from pathlib import Path
import hashlib,json,tarfile,io
R=Path('.').resolve(); H=Path(__file__).resolve().parent; O=H/'packet-v1'
O.mkdir(exist_ok=False)
A=R/'evidence/attempts/readiness/Q3-sf2-m10240-n1/c961ce7f-29ad-4ea5-99bd-b308b49c4be3'
files={str(p.relative_to(R)):p.read_bytes() for p in sorted(A.rglob('*')) if p.is_file() and not p.is_symlink()}
ledger=R/'evidence/raw/readiness.jsonl';raw=ledger.read_bytes();rows=[json.loads(x) for x in raw.splitlines() if x]
assert len(rows)==8 and b'c961ce7f-29ad-4ea5-99bd-b308b49c4be3' in raw
files['snapshots/readiness-ledger-eight-rows.jsonl']=raw
for rel in ['evidence/qualification/telemetry-allocation-x86.json','evidence/reviews/deployment-generation-restarts/readiness.json']:
 files[rel]=(R/rel).read_bytes()
assert all(len(v)<16*1024*1024 for v in files.values())
index={'status':'FAILED_READINESS_INCIDENT_SNAPSHOT','attempt_id':A.name,'request_id':'5d7f493b-f457-4b82-a5ec-dc1e2c28733e','ledger_rows':8,'main_campaign_admitted':False,'model_sample':False,'scope':'Failure evidence only; no successful query or complete trace claimed','files':[{'path':k,'bytes':len(v),'sha256':hashlib.sha256(v).hexdigest()} for k,v in files.items()]}
with tarfile.open(O/'incident.tar.gz','w:gz') as t:
 for k,v in files.items():
  info=tarfile.TarInfo(k);info.size=len(v);info.mtime=0;info.mode=0o600;t.addfile(info,io.BytesIO(v))
(O/'index.json').write_text(json.dumps(index,indent=2,sort_keys=True)+'\n')
print(json.dumps({'status':index['status'],'files':len(files),'archive_bytes':(O/'incident.tar.gz').stat().st_size,'archive_sha256':hashlib.sha256((O/'incident.tar.gz').read_bytes()).hexdigest()}))
