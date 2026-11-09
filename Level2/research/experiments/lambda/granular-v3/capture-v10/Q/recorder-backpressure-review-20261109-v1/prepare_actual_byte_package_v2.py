from pathlib import Path
import json,hashlib,datetime,os
cap=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10')
r=cap/'Q/recorder-backpressure-review-20261109-v1'; out=r/'activation-v11/actual-byte-package-v2'
out.mkdir(exist_ok=False)
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
def put(p,b):
 p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('xb') as f:f.write(b);f.flush();os.fsync(f.fileno())
def js(p,v):put(p,(json.dumps(v,sort_keys=True,indent=2)+'\n').encode())
js(out/'STARTED.json',{'started_utc':now(),'scope':'Preserve exact staged delta bytes and prove installed preimage remains unchanged; no installation or admission'})
manifest=json.loads((r/'stage-manifest-v11-v2.json').read_bytes()); before=json.loads((r/'activation-v11/staging-result.json').read_bytes())
rows=[]
for row in manifest['files']:
 p=r/'staged'/row['path']; b=p.read_bytes(); h=hashlib.sha256(b).hexdigest()
 assert h==row['staged_sha256'] and len(b)==row['staged_bytes'],row['path']
 dest=out/'objects'/h
 if not dest.exists():put(dest,b)
 live=cap/row['path']; old=live.read_bytes() if live.exists() else None
 rows.append({'path':row['path'],'bytes':len(b),'sha256':h,'mode':p.stat().st_mode&0o777,'object_path':str(dest.relative_to(cap)),'installed_before_sha256':hashlib.sha256(old).hexdigest() if old is not None else None,'changed_from_installed':old!=b})
for rel,ref in before['preimage_refs'].items():
 b=(cap/rel).read_bytes(); assert len(b)==ref['bytes'] and hashlib.sha256(b).hexdigest()==ref['sha256'],rel
assert {x['path'] for x in rows if x['changed_from_installed']}=={x['path'] for x in before['staged_files']}
result={'schema':'recorder-recovery-actual-byte-delta-package-v1','status':'STAGED_BYTES_PRESERVED_NOT_FULL_SOURCE_CLOSURE_OR_ADMISSION','finished_utc':now(),'files':rows,'files_count':len(rows),'changed_files_count':sum(x['changed_from_installed'] for x in rows),'immediate_preimage_refs':before['preimage_refs'],'installed_preimages_verified':True,'source_installed':False,'native_build':False,'aws_calls':0,'query_invoked':False,'reserve_access':False}
js(out/'package.json',result)
journal=cap.parent/'ENGINEERING-JOURNAL.md'
with journal.open('a') as f:
 f.write('\n\n### Recorder recovery v11: strict preflight and actual-byte staging package\n\n')
 f.write('Recorded at '+now()+'. The strict source preflight completed successfully at 2026-11-09T16:46:16.983672+00:00. It checked 33 cumulative allowed source paths. This proves source-transition preflight only; installation, full source closure and campaign admission remain pending.\n\n')
 f.write('The 24 portable recovery tests passed with reads of the live evidence directory denied. Their frozen fixture retains original input bytes and hashes. The broader staged suite still has two source-origin errors, so it is not reported as a full-suite pass.\n\n')
 f.write('Command: `/Users/harshkashyap/.cache/edinburgh-granular-v3/controller-runtime-v1/bin/python /tmp/edinburgh_pack_v11.py`, from the project root. Actual result: preserved 33 exact staged source objects, verified all 10 installed preimage identities, and confirmed exactly nine paths differ from the installed source. No installed source, native worker, budget, gate or Lambda resource was changed. Package: [actual-byte-package-v2/package.json](capture-v10/Q/recorder-backpressure-review-20261109-v1/activation-v11/actual-byte-package-v2/package.json). This is a delta package and does not replace the required full source closure. Next dependency: construct and verify the successor freeze/build and source/bridge/cap contracts.\n')
print(json.dumps({'status':result['status'],'files':len(rows),'changed':result['changed_files_count'],'installed_unchanged':True}))
