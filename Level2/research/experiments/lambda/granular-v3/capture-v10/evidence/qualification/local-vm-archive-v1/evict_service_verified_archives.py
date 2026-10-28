"""Fixed five cache evictions after durable S3 service FULL_OBJECT SHA256 receipts.

No AWS calls. Original image pointers and all receipts remain unchanged. Service
checksums are not relabelled as independent download verification.
"""
import argparse,base64,hashlib,json,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
STORE=ROOT/'evidence/build/inactive-vm-local-archives-r1'
MANIFEST_SHA='ec79e899191476c8023f8390d50116670da72633de0ee8e52df0393e000417d6'
NAMES=('q9-checksum-fresh-overlay.qcow2.gz',*(f'output-{i:02}.qcow2.zst' for i in range(1,5)))
BUCKET='harsh-lambda-full-v1-356764711652'
def need(ok,code):
 if not ok:raise ValueError(code)
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def safe(p):
 need(p.is_relative_to(ROOT),'PATH_SCOPE');q=ROOT
 for x in p.relative_to(ROOT).parts:q/=x;need(not q.is_symlink(),'PATH_SYMLINK')
 need(p.is_file() and p.stat().st_nlink==1,'REGULAR_SINGLE_LINK_REQUIRED');return p
def syncdir(p):
 fd=os.open(p,os.O_RDONLY)
 try:os.fsync(fd)
 finally:os.close(fd)
def create(p,v):
 with p.open('x') as f:json.dump(v,f,sort_keys=True,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
 syncdir(p.parent)
def validate_service(v,row):
 need(v.get('status')=='S3_SERVICE_FULL_OBJECT_SHA256_VERIFIED' and v.get('independent_download_verification') is False,'SERVICE_STATUS')
 need(v.get('bucket')==BUCKET and v.get('key')=='campaigns/lambda-granular-v3-capture-r10/local-cache/objects/'+row['archive_sha256'],'REMOTE_SCOPE')
 need(v.get('sha256')==row['archive_sha256'] and v.get('bytes')==row['archive_bytes'] and v.get('checksum_type')=='FULL_OBJECT' and v.get('service_sha256_base64')==base64.b64encode(bytes.fromhex(row['archive_sha256'])).decode(),'SERVICE_IDENTITY')
 need(v.get('source_manifest_sha256')==MANIFEST_SHA and v.get('original_image')==row and isinstance(v.get('etag'),str) and bool(v['etag']) and bool(v.get('head_request_id')),'SERVICE_PROVENANCE')
def preflight():
 manifest=safe(STORE/'archive-result.json');need(sha(manifest)==MANIFEST_SHA,'MANIFEST_CHANGED');v=json.loads(manifest.read_bytes());rows=v['files'];need(v['status']=='LOSSLESS_LOCAL_VM_ARCHIVAL_COMPLETE' and len(rows)==5,'MANIFEST_STATUS')
 need([Path(r['archive_path']).name for r in rows]==list(NAMES),'EXACT_FIVE_REQUIRED');plans=[]
 for row,name in zip(rows,NAMES):
  p=safe(STORE/name);need(row['archive_path']==str(p.relative_to(ROOT)) and p.stat().st_size==row['archive_bytes'] and sha(p)==row['archive_sha256'],'ARCHIVE_CHANGED')
  receipt=safe(p.with_name(name+'.s3-service-receipt.json'));r=json.loads(receipt.read_bytes());validate_service(r,row)
  rel=Path(row['original_path']);need(not rel.is_absolute() and '..' not in rel.parts and str(rel).startswith('evidence/qualification/platform-group-allocation-v1/') and rel.name=='fresh-overlay.qcow2','ORIGINAL_POINTER_SCOPE')
  pointer=safe(ROOT/rel.with_name(rel.name+'.local-archive.json'));pv=json.loads(pointer.read_bytes());need(all(pv.get(k)==row.get(k)for k in ('original_path','original_sha256','original_bytes','archive_path','archive_sha256','archive_bytes')),'RESTORE_POINTER_CHANGED')
  remote=pointer.with_name(pointer.name+'.remote.json');need(not remote.exists() and not remote.is_symlink(),'REMOTE_POINTER_EXISTS')
  plans.append({'archive':str(p),'archive_sha256':row['archive_sha256'],'archive_bytes':row['archive_bytes'],'receipt':str(receipt),'receipt_sha256':sha(receipt),'local_pointer':str(pointer),'local_pointer_sha256':sha(pointer),'remote_pointer':str(remote),'service_reference':r})
 return {'status':'SERVICE_VERIFIED_FIXED_CACHE_EVICTION_PLAN','manifest_sha256':MANIFEST_SHA,'archives':plans,'independent_download_verification':False,'aws_calls':0}
def apply(plan):
 need(preflight()==plan,'PLAN_CHANGED');create(STORE/'remote-cache-eviction-intent.json',plan)
 for item in plan['archives']:
  p=safe(Path(item['archive']));receipt=safe(Path(item['receipt']));pointer=safe(Path(item['local_pointer']));need(sha(receipt)==item['receipt_sha256'] and sha(pointer)==item['local_pointer_sha256'] and sha(p)==item['archive_sha256'] and p.stat().st_size==item['archive_bytes'],'PREUNLINK_CHANGED')
  # Make previously supplied service evidence durable, including its directory.
  with receipt.open('rb')as f:os.fsync(f.fileno())
  syncdir(receipt.parent)
  create(Path(item['remote_pointer']),{'status':'REMOTE_SERVICE_CHECKSUM_VERIFIED_ARCHIVE_RESTORE_POINTER','archive_sha256':item['archive_sha256'],'archive_bytes':item['archive_bytes'],'service_reference':item['service_reference'],'service_receipt_path':item['receipt'],'service_receipt_sha256':item['receipt_sha256'],'original_local_pointer':item['local_pointer'],'original_local_pointer_sha256':item['local_pointer_sha256'],'independent_download_verification':False,'restore':'Download exact version if non-null, otherwise conditional ETag; verify compressed SHA/size, then decompress and verify original image SHA/size from retained local pointer before restoring image.'})
  p.unlink();syncdir(p.parent)
 result={'status':'FIVE_REDUNDANT_LOCAL_ARCHIVES_EVICTED_SERVICE_VERIFIED_REMOTE_BYTES_RETAINED','manifest_sha256':MANIFEST_SHA,'archives':plan['archives'],'independent_download_verification':False,'aws_calls':0};create(STORE/'remote-cache-eviction-result.json',result);return result
def main():
 p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');a=p.parse_args();plan=preflight();print(json.dumps(apply(plan)if a.apply else plan,sort_keys=True))
if __name__=='__main__':main()
