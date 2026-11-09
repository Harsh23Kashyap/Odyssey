from pathlib import Path
import json,hashlib,datetime,os
cap=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10');r=cap/'Q/recorder-backpressure-review-20261109-v1';out=r/'activation-v11/successor-draft-v2';now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
def write(p,v):
 with p.open('x') as f:json.dump(v,f,sort_keys=True,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
write(out/'object-audit-started.json',{'started_utc':now(),'scope':'Hash every unique archived successor source object; add only missing staged source bytes, no source installation or dispatch'})
f=json.loads((out/'freeze-candidate.json').read_bytes());added=[];seen=set();total=0;errors=[]
for row in f['artifacts']:
 h=row['sha256'];p=cap/row['archived_path']
 if h in seen:continue
 seen.add(h)
 if not p.exists():
  src=r/'staged'/row['path']
  if not src.is_file():errors.append({'path':row['path'],'error':'SOURCE_OBJECT_MISSING'});continue
  b=src.read_bytes()
  if len(b)!=row['bytes'] or hashlib.sha256(b).hexdigest()!=h:errors.append({'path':row['path'],'error':'STAGED_IDENTITY_MISMATCH'});continue
  with p.open('xb') as z:z.write(b);z.flush();os.fsync(z.fileno())
  added.append(h)
 if p.is_symlink():errors.append({'path':row['path'],'error':'SYMLINK'});continue
 digest=hashlib.sha256();n=0
 with p.open('rb') as z:
  while b:=z.read(1048576):digest.update(b);n+=len(b)
 if digest.hexdigest()!=h or n!=row['bytes']:errors.append({'path':row['path'],'error':'ARCHIVED_IDENTITY_MISMATCH'})
 total+=n
write(out/'object-audit-result.json',{'status':'PASS' if not errors else 'FAIL','finished_utc':now(),'source_rows':len(f['artifacts']),'unique_objects':len(seen),'verified_bytes':total,'new_objects_archived':added,'errors':errors,'source_installation':False,'query_invoked':False,'scope':'Local successor source object closure only, not native dependency or remote full campaign closure'})
print(json.dumps({'status':'PASS' if not errors else 'FAIL','unique_objects':len(seen),'bytes':total,'new_objects':len(added),'errors':len(errors)}))
