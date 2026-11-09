from pathlib import Path
import json,hashlib,datetime,sys,os
cap=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10');r=cap/'Q/recorder-backpressure-review-20261109-v1';out=r/'activation-v11/installation-v2';out.mkdir(exist_ok=False);sys.path.insert(0,str(cap/'python'))
from actions import campaign_lock
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
def write(name,v):
 with (out/name).open('x') as f:json.dump(v,f,sort_keys=True,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
write('STARTED.json',{'started_utc':now(),'purpose':'Install reviewed controller-only delta for installed-origin tests; do not activate or invoke'})
pkg=json.loads((r/'activation-v11/actual-byte-package-v2/package.json').read_bytes());audit=json.loads((r/'activation-v11/successor-draft-v2/object-audit-result.json').read_bytes());assert audit['status']=='PASS' and not audit['errors']
changed=[x for x in pkg['files'] if x['changed_from_installed']];assert len(changed)==9
write('root-review.json',{'status':'ROOT_REVIEWED_CONTROLLER_DELTA_FOR_LOCAL_INSTALLATION_ONLY','reviewed_utc':now(),'reviewed_by':'root','basis':['Exact preimage and staged source hash checks','Classifier AST unchanged except pinned source identities','Budget constants unchanged; locator-only cap update','28 focused integration methods passed','24 portable methods passed with live evidence reads denied','Final 33-path contract accepts valid scope and rejects duplicate','All successor source objects hash-verified'],'files':changed,'known_pending':['Full installed-source test suite','Canonical freeze and activation contracts','Normal admission'],'deployment_authorized':False,'campaign_admission':False,'query_invoked':False})
with campaign_lock(cap):
 for row in changed:
  p=cap/row['path'];old=p.read_bytes() if p.exists() else None;assert (hashlib.sha256(old).hexdigest() if old is not None else None)==row['installed_before_sha256'],row['path']
  b=(cap/row['object_path']).read_bytes();assert len(b)==row['bytes'] and hashlib.sha256(b).hexdigest()==row['sha256']
 for row in changed:
  p=cap/row['path'];p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_name(p.name+'.recovery-v11.tmp')
  with tmp.open('xb') as f:f.write((cap/row['object_path']).read_bytes());f.flush();os.fsync(f.fileno())
  os.chmod(tmp,row['mode']);os.replace(tmp,p)
 for row in changed:assert hashlib.sha256((cap/row['path']).read_bytes()).hexdigest()==row['sha256']
write('result.json',{'status':'INSTALLED_FOR_LOCAL_VERIFICATION_NOT_ACTIVATED','finished_utc':now(),'installed_files':len(changed),'canonical_freeze_changed':False,'build_manifest_changed':False,'campaign_admission':False,'query_invoked':False})
print((out/'result.json').read_text())
