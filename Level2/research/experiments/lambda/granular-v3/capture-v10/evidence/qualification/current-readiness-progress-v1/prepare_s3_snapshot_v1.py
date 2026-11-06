"""Create a bounded immutable readiness evidence snapshot, no AWS calls."""
from pathlib import Path
import json,hashlib,tarfile,io,re,sys
root=Path(__file__).resolve().parents[3];sys.path.insert(0,str(root/'python'))
from actions import atomic_create_json,digest,campaign_lock
here=Path(__file__).parent;dest=here/'s3-snapshot-v1';assert not dest.exists()
with campaign_lock(root):
 ledger=root/'evidence/raw/readiness.jsonl';assert digest(ledger)=='b74cd3b18ccd2c681acdbb024cd5d77045e36f8cd1ccdb0d562496ef9de2d9e8'
 baseline=here/'current-runtime-37-baseline-v1.json';assert digest(baseline)=='822db6308c242f82dd4c28ae6cfb96bfd1c6afd858c2782e16443222420509e7'
 b=json.loads(baseline.read_bytes());ids={x['attempt_id']for x in b['rows']};paths={ledger,baseline,here/'checkpoint-002.json'}
 dispatches=[json.loads(x)for x in ledger.read_bytes().splitlines()if json.loads(x).get('record_type')=='DISPATCH'and json.loads(x).get('attempt_id')in ids]
 assert len(dispatches)==37
 for d in dispatches:
  p=root/d['request_path'];assert digest(p)==d['request_sha256'];paths.add(p)
 for row in b['rows']:
  ref=row['artifact_index_ref'];p=root/ref['path'];assert p.stat().st_size==ref['bytes']and digest(p)==ref['sha256'];paths.add(p)
 scope=root/'evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1'
 paths.update([scope/'proposal-v2.json',scope/'owner-consent-v1.json'])
 assert len(paths)<=128 and sum(p.stat().st_size for p in paths)<=128*1024**2
 rows=[]
 for p in sorted(paths):
  assert p.is_file()and not p.is_symlink()and p.resolve().is_relative_to(root)
  raw=p.read_bytes();assert not re.search(rb'(?:AKIA|ASIA)[A-Z0-9]{16}|gh[pousr]_[A-Za-z0-9]{30,}|X-Amz-Signature=[a-fA-F0-9]{64}|-----BEGIN (?:RSA |EC )?PRIVATE KEY-----\r?\n[A-Za-z0-9+/]{40,}',raw)
  rows.append({'path':str(p.relative_to(root)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
 dest.mkdir();manifest={'schema':'bounded-runtime99-readiness-snapshot-v1','scope':'Settled controller ledger prefix,37 current request/artifact indexes,baseline and exact owner amendment; remote trace bytes referenced, not duplicated','rows':rows,'raw_bytes':sum(x['bytes']for x in rows),'query_invoked':False,'reserve_opened':False,'whole_project_archive_claimed':False}
 atomic_create_json(dest/'manifest.json',manifest);archive=dest/'snapshot.tar.gz'
 with tarfile.open(archive,'w:gz')as tf:
  tf.add(dest/'manifest.json',arcname='manifest.json',recursive=False)
  for row in rows:tf.add(root/row['path'],arcname=row['path'],recursive=False)
 assert archive.stat().st_size<=64*1024**2
 with tarfile.open(archive,'r:gz')as tf:
  ms=tf.getmembers();assert len(ms)==len(rows)+1 and all(m.isfile()for m in ms)
  for row in rows:
   raw=tf.extractfile(row['path']).read();assert len(raw)==row['bytes']and hashlib.sha256(raw).hexdigest()==row['sha256']
 assert digest(ledger)=='b74cd3b18ccd2c681acdbb024cd5d77045e36f8cd1ccdb0d562496ef9de2d9e8'
 descriptor={'schema':'bounded-runtime99-readiness-snapshot-descriptor-v1','archive_path':str(archive.relative_to(root)),'archive_bytes':archive.stat().st_size,'archive_sha256':digest(archive),'manifest_sha256':digest(dest/'manifest.json'),'files':len(rows),'all_payload_members_verified':True,'bucket':'harsh-lambda-full-v1-356764711652','key':'campaigns/lambda-granular-v3-capture-r10/qualification/current-runtime99-readiness-snapshot-v1/'+digest(archive)+'/snapshot.tar.gz','expected_bucket_owner':'356764711652','maximum_archive_bytes':64*1024**2,'network_used':False}
 atomic_create_json(dest/'descriptor.json',descriptor);print(json.dumps(descriptor,sort_keys=True))
