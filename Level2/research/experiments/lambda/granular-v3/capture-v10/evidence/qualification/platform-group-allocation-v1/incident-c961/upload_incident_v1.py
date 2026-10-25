"""Conditionally preserve failure packet and verify every remote byte by GET."""
from pathlib import Path,PurePosixPath
import hashlib,json,tarfile,tempfile,importlib.util
R=Path('.').resolve();H=Path(__file__).resolve().parent;O=H/'packet-v1'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
idx=json.loads((O/'index.json').read_text()); expected={r['path']:r for r in idx['files']};seen=set()
assert idx['model_sample'] is False and idx['main_campaign_admitted'] is False
with tarfile.open(O/'incident.tar.gz') as t:
 for m in t:
  p=PurePosixPath(m.name);assert m.isfile() and not p.is_absolute() and '..' not in p.parts and m.name in expected and m.name not in seen
  b=t.extractfile(m).read();r=expected[m.name];assert len(b)==r['bytes'] and hashlib.sha256(b).hexdigest()==r['sha256'];seen.add(m.name)
assert seen==set(expected)
p=R/'evidence/qualification/memory-probe/full-bootstrap-sf1-q9-v2b/archive-v1/archive-q9-v2b-success.py'
assert sha(p)=='8efa3d88f4e608eeb7e8b147ffc9e7ffda11778e5eece713baf6b0f7ff4ba578'
spec=importlib.util.spec_from_file_location('reviewed_preserver',p);u=importlib.util.module_from_spec(spec);spec.loader.exec_module(u)
assert (u.OWNER,u.BUCKET,u.REGION,u.PROFILE)==('356764711652','harsh-lambda-full-v1-356764711652','us-west-1','edinburgh-shyam')
assert u.aws(['sts','get-caller-identity'])['Account']==u.OWNER
prefix='campaigns/lambda-granular-v3-capture-r10/qualification/failed-readiness/'+idx['attempt_id']+'/'+sha(O/'incident.tar.gz')
with tempfile.TemporaryDirectory(prefix='incident-fullget-') as tmp:
 refs=[u.put_get(p,prefix+'/'+p.name,sha(p),p.stat().st_size,Path(tmp)) for p in [O/'incident.tar.gz',O/'index.json']]
 out=O/'remote-verification.json'
 with out.open('x') as f:json.dump({'status':'INCIDENT_PACKET_FULL_GET_VERIFIED','objects':refs,'model_sample':False,'main_campaign_admitted':False},f,indent=2);f.write('\n')
print(json.dumps({'status':'INCIDENT_PACKET_FULL_GET_VERIFIED','objects':len(refs),'prefix':prefix}))
