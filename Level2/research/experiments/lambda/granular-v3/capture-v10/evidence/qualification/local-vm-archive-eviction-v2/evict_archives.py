"""Fixed five evictions: three whole-object and two chunk/index service proofs.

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
CHUNK_ROOT=ROOT/'evidence/qualification/local-vm-chunk-archive-v1'
CHUNK_PREFIX='campaigns/lambda-granular-v3-capture-r10/local-cache/vm-chunks/'
def service_part(v,key,digest,size,require_request=True):
 need(v.get('key')==key and v.get('sha256')==digest and v.get('bytes')==size and v.get('checksum_type')=='FULL_OBJECT' and v.get('service_sha256_base64')==base64.b64encode(bytes.fromhex(digest)).decode() and bool(v.get('etag')) and (not require_request or bool(v.get('head_request_id'))),'CHUNK_SERVICE_PROOF')
def chunked(row):
 directory=CHUNK_ROOT/('parts-'+row['archive_sha256']);receipt=safe(directory/'receipt.json');v=json.loads(receipt.read_bytes())
 need(v.get('status')=='CHUNKED_ARCHIVE_PARTS_AND_INDEX_SERVICE_SHA256_VERIFIED' and v.get('original_archive_sha256')==row['archive_sha256'] and v.get('original_archive_bytes')==row['archive_bytes'] and v.get('whole_remote_archive_sha256_verified') is False and v.get('independent_download_verification') is False,'CHUNKED_STATUS_OR_SUBJECT')
 index_path=safe(directory/'index.json');raw=index_path.read_bytes();index=json.loads(raw);digest=hashlib.sha256(raw).hexdigest();service_part(v['index_service_proof'],CHUNK_PREFIX+'indices/'+digest,digest,len(raw))
 need(index.get('schema_version')==1 and index.get('status')=='CHUNKED_ARCHIVE_RECONSTRUCTION_INDEX' and index.get('original_archive_sha256')==row['archive_sha256'] and index.get('original_archive_bytes')==row['archive_bytes'] and index.get('whole_remote_archive_sha256_verified') is False,'CHUNK_INDEX_SUBJECT')
 parts=index['parts'];need(len(parts)==v['parts'] and bool(parts),'CHUNK_COUNT');offset=0
 for i,part in enumerate(parts):
  need(part['index']==i and part['offset']==offset and 0<part['bytes']<=8*1024**2,'CHUNK_COVERAGE');service_part(part,CHUNK_PREFIX+part['sha256'],part['sha256'],part['bytes'],False);offset+=part['bytes']
  local=safe(directory/f'part-{i:05}.json');pv=json.loads(local.read_bytes());need(pv.get('status')=='PART_SERVICE_VERIFIED' and {k:v for k,v in pv.get('part',{}).items() if k!='head_request_id'}==part,'PART_RECEIPT_CHANGED');service_part(pv['part'],part['key'],part['sha256'],part['bytes'])
 need(offset==row['archive_bytes'],'CHUNK_TOTAL_BYTES')
 archive=safe(ROOT/row['archive_path'])
 with archive.open('rb') as stream:
  for part in parts:
   data=stream.read(part['bytes']);need(len(data)==part['bytes'] and hashlib.sha256(data).hexdigest()==part['sha256'],'LOCAL_PART_IDENTITY_CHANGED')
  need(stream.read(1)==b'','LOCAL_ARCHIVE_EXTRA_BYTES')
 reference={'kind':'CHUNKED_SERVICE_VERIFIED_RECONSTRUCTION','receipt':v,'index':index,'local_index_path':str(index_path),'local_index_sha256':digest,'bucket':BUCKET,'whole_remote_archive_sha256_verified':False,'independent_download_verification':False}
 return receipt,reference
def preflight():
 manifest=safe(STORE/'archive-result.json');need(sha(manifest)==MANIFEST_SHA,'MANIFEST_CHANGED');v=json.loads(manifest.read_bytes());rows=v['files'];need(v['status']=='LOSSLESS_LOCAL_VM_ARCHIVAL_COMPLETE' and len(rows)==5,'MANIFEST_STATUS')
 need([Path(r['archive_path']).name for r in rows]==list(NAMES),'EXACT_FIVE_REQUIRED');plans=[]
 for row,name in zip(rows,NAMES):
  p=safe(STORE/name);need(row['archive_path']==str(p.relative_to(ROOT)) and p.stat().st_size==row['archive_bytes'] and sha(p)==row['archive_sha256'],'ARCHIVE_CHANGED')
  if name in NAMES[:3]:
   receipt=safe(p.with_name(name+'.s3-service-receipt.json'));r=json.loads(receipt.read_bytes());validate_service(r,row)
  else:receipt,r=chunked(row)
  rel=Path(row['original_path']);need(not rel.is_absolute() and '..' not in rel.parts and str(rel).startswith('evidence/qualification/platform-group-allocation-v1/') and rel.name=='fresh-overlay.qcow2','ORIGINAL_POINTER_SCOPE')
  pointer=safe(ROOT/rel.with_name(rel.name+'.local-archive.json'));pv=json.loads(pointer.read_bytes());need(all(pv.get(k)==row.get(k)for k in ('original_path','original_sha256','original_bytes','archive_path','archive_sha256','archive_bytes')),'RESTORE_POINTER_CHANGED')
  remote=pointer.with_name(pointer.name+'.remote.json');need(not remote.exists() and not remote.is_symlink(),'REMOTE_POINTER_EXISTS')
  plans.append({'archive':str(p),'archive_sha256':row['archive_sha256'],'archive_bytes':row['archive_bytes'],'receipt':str(receipt),'receipt_sha256':sha(receipt),'local_pointer':str(pointer),'local_pointer_sha256':sha(pointer),'remote_pointer':str(remote),'service_reference':r})
 return {'status':'SERVICE_VERIFIED_FIXED_CACHE_EVICTION_PLAN','manifest_sha256':MANIFEST_SHA,'archives':plans,'independent_download_verification':False,'aws_calls':0}
def apply(plan):
 need(preflight()==plan,'PLAN_CHANGED');create(STORE/'remote-cache-eviction-v2-intent.json',plan)
 for item in plan['archives']:
  p=safe(Path(item['archive']));receipt=safe(Path(item['receipt']));pointer=safe(Path(item['local_pointer']));need(sha(receipt)==item['receipt_sha256'] and sha(pointer)==item['local_pointer_sha256'] and sha(p)==item['archive_sha256'] and p.stat().st_size==item['archive_bytes'],'PREUNLINK_CHANGED')
  # Make previously supplied service evidence durable, including its directory.
  with receipt.open('rb')as f:os.fsync(f.fileno())
  syncdir(receipt.parent)
  create(Path(item['remote_pointer']),{'status':'REMOTE_SERVICE_CHECKSUM_VERIFIED_ARCHIVE_RESTORE_POINTER','archive_sha256':item['archive_sha256'],'archive_bytes':item['archive_bytes'],'service_reference':item['service_reference'],'service_receipt_path':item['receipt'],'service_receipt_sha256':item['receipt_sha256'],'original_local_pointer':item['local_pointer'],'original_local_pointer_sha256':item['local_pointer_sha256'],'independent_download_verification':False,'restore':'For CHUNKED_SERVICE_VERIFIED_RECONSTRUCTION download the exact index and each ordered part using version or conditional ETag, verify each service-reference SHA/size, concatenate contiguous offsets and verify original compressed archive SHA/size. For whole-object references download version or conditional ETag and verify archive SHA/size. Then decompress and verify original image SHA/size from retained local pointer. No whole-archive remote HEAD or independent download is claimed for chunked representation.'})
  p.unlink();syncdir(p.parent)
 result={'status':'FIVE_REDUNDANT_LOCAL_ARCHIVES_EVICTED_SERVICE_VERIFIED_REMOTE_BYTES_RETAINED','manifest_sha256':MANIFEST_SHA,'archives':plan['archives'],'independent_download_verification':False,'aws_calls':0};create(STORE/'remote-cache-eviction-v2-result.json',result);return result
def main():
 p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');a=p.parse_args();plan=preflight();print(json.dumps(apply(plan)if a.apply else plan,sort_keys=True))
if __name__=='__main__':main()
