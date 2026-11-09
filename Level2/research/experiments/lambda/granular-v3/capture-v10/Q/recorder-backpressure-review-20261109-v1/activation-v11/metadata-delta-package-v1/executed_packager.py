from pathlib import Path
import json,hashlib,datetime,gzip,tarfile,os
cap=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10');base=cap/'Q/recorder-backpressure-review-20261109-v1/activation-v11';out=base/'metadata-delta-package-v1';out.mkdir(exist_ok=False);now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def js(p,v):
 with p.open('x') as f:json.dump(v,f,sort_keys=True,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
js(out/'STARTED.json',{'started_utc':now(),'purpose':'Preserve final normal-freeze build rekey and current never-admitted selector supersession; no source/native change'})
paths=[cap/'evidence/source/freeze.json',cap/'evidence/build/manifest.json']
for d in ['source-transition','bridge','cap']:paths.extend((base/d).glob('*.json'))
paths.extend([base/'graph-emission-v4/result.json',base/'graph-emission-v4/verification-result.json',base/'successor-draft-v4/result.json'])
members={str(p.relative_to(cap)):{'bytes':p.stat().st_size,'sha256':digest(p)} for p in paths};freeze=json.loads((cap/'evidence/source/freeze.json').read_bytes());build=json.loads((cap/'evidence/build/manifest.json').read_bytes());assert build['source_freeze_sha256']==digest(cap/'evidence/source/freeze.json')
js(out/'members.json',{'schema':'source-native-metadata-delta-v1','campaign_id':'lambda-granular-v3-capture-r10','members':members,'source_entries':len(freeze['artifacts']),'native_artifacts':{},'base_package_result_ref':{'path':str((base/'closed-source-package-v1/result.json').relative_to(cap)),'sha256':digest(base/'closed-source-package-v1/result.json')},'base_member_overrides':['evidence/build/manifest.json'],'source_bytes_changed':False,'query_invoked':False})
p=out/'metadata-delta.tar.gz'
with p.open('xb') as raw:
 with gzip.GzipFile(fileobj=raw,mode='wb',mtime=0,compresslevel=1) as gz:
  with tarfile.open(fileobj=gz,mode='w|') as tar:
   for rel,row in sorted(members.items()):
    item=tarfile.TarInfo(rel);item.size=row['bytes'];item.mode=0o644;item.mtime=0
    with (cap/rel).open('rb') as f:tar.addfile(item,f)
 raw.flush();os.fsync(raw.fileno())
seen=set()
with tarfile.open(p,'r|gz') as tar:
 for item in tar:
  assert item.name in members and item.name not in seen;seen.add(item.name);b=tar.extractfile(item).read();assert len(b)==members[item.name]['bytes'] and hashlib.sha256(b).hexdigest()==members[item.name]['sha256']
assert seen==set(members)
def ref(p):return {'path':str(p.relative_to(cap)),'bytes':p.stat().st_size,'sha256':digest(p)}
js(out/'result.json',{'status':'FINAL_METADATA_DELTA_LOCALLY_HASH_VERIFIED','finished_utc':now(),'archive_ref':ref(p),'manifest_ref':ref(out/'members.json'),'source_entries':len(freeze['artifacts']),'members_verified':len(members),'native_artifacts':0,'query_invoked':False});print((out/'result.json').read_text())
