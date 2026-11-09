from pathlib import Path
import json,hashlib,datetime,tarfile,gzip,io,os
cap=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10');out=cap/'Q/recorder-backpressure-review-20261109-v1/activation-v11/closed-source-package-v1';out.mkdir(exist_ok=False);now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
def write(p,v):
 with p.open('x') as f:json.dump(v,f,sort_keys=True,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
def digest(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  while b:=f.read(1048576):h.update(b)
 return h.hexdigest()
write(out/'STARTED.json',{'started_utc':now(),'purpose':'Archive exact complete successor source object set, metadata and five unchanged native artifacts; no query'})
freeze=json.loads((cap/'evidence/source/freeze.json').read_bytes());build=json.loads((cap/'evidence/build/manifest.json').read_bytes());objects={x['archived_path']:(x['bytes'],x['sha256']) for x in freeze['artifacts']};members={}
for rel,(n,h) in objects.items():members[rel]={'bytes':n,'sha256':h}
for rel in ['evidence/source/freeze.json','evidence/build/manifest.json']:
 p=cap/rel;members[rel]={'bytes':p.stat().st_size,'sha256':digest(p)}
artifact=cap/Path(build['worker_package_path']).parent
native={build['worker_package_path']:build['package_sha256'],build['telemetry_layer_path']:build['telemetry_layer_sha256'],str((artifact/'telemetry-limit-launcher').relative_to(cap)):build['launcher_sha256']}
for role,h in [('bootstrap_sha256',build['bootstrap_sha256']),('extension_sha256',build['extension_sha256'])]:
 found=[p for p in (artifact/'lambda').rglob('*') if p.is_file() and digest(p)==h];assert len(found)==1,(role,found);native[str(found[0].relative_to(cap))]=h
for rel,h in native.items():
 p=cap/rel;assert digest(p)==h;members[rel]={'bytes':p.stat().st_size,'sha256':h}
write(out/'members.json',{'schema':'granular-v3-source-native-byte-package-v1','campaign_id':'lambda-granular-v3-capture-r10','source_entries':len(freeze['artifacts']),'source_objects':len(objects),'native_artifacts':native,'members':members,'campaign_admission':False})
archive=out/'source-native.tar.gz'
with archive.open('xb') as raw:
 with gzip.GzipFile(fileobj=raw,mode='wb',mtime=0,compresslevel=1) as gz:
  with tarfile.open(fileobj=gz,mode='w|') as tar:
   for rel,meta in sorted(members.items()):
    p=cap/rel;assert p.stat().st_size==meta['bytes'];info=tarfile.TarInfo(rel);info.size=meta['bytes'];info.mode=0o644;info.mtime=0
    with p.open('rb') as f:tar.addfile(info,f)
 raw.flush();os.fsync(raw.fileno())
seen=set();total=0
with tarfile.open(archive,'r|gz') as tar:
 for item in tar:
  assert item.isfile() and item.name in members and item.name not in seen;seen.add(item.name);h=hashlib.sha256();n=0;f=tar.extractfile(item)
  while b:=f.read(1048576):h.update(b);n+=len(b)
  assert n==members[item.name]['bytes'] and h.hexdigest()==members[item.name]['sha256'],item.name;total+=n
assert seen==set(members)
write(out/'result.json',{'status':'COMPLETE_LOCAL_SOURCE_NATIVE_PACKAGE_HASH_VERIFIED_NOT_REMOTE_DURABLE','finished_utc':now(),'archive_ref':{'path':str(archive.relative_to(cap)),'bytes':archive.stat().st_size,'sha256':digest(archive)},'manifest_ref':{'path':str((out/'members.json').relative_to(cap)),'bytes':(out/'members.json').stat().st_size,'sha256':digest(out/'members.json')},'members_verified':len(seen),'uncompressed_bytes':total,'source_entries':len(freeze['artifacts']),'native_artifacts':len(native),'query_invoked':False,'reserve_access':False});print((out/'result.json').read_text())
