#!/usr/bin/env python3
"""Evict exactly three cache bodies only after verified lossless S3 preservation."""
import argparse,hashlib,json,os,shutil,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];HERE=Path(__file__).resolve().parent
DATA=HERE/'actual-1';OUT=HERE/'cache-eviction-1'
PACKET_SHA='f82bf29e20a0f63ba51642d6b40bf5db0874b9ee3923d8bcc0ce27fae82d0eb5'
INDEPENDENT_SHA='0ac51f86bc1130bae48d4a15da514e2d360c42440b5b4aa09198d24c4c6aa95b'
ACCOUNT='356764711652';FLOOR=51539607552
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def save(p,v):
 with p.open('xb') as f: f.write((json.dumps(v,indent=2,sort_keys=True,default=str)+'\n').encode());f.flush();os.fsync(f.fileno())
def state(p):
 s=p.lstat()
 return {k:getattr(s,k) for k in ['st_dev','st_ino','st_size','st_mode','st_nlink','st_uid','st_mtime_ns','st_ctime_ns']}
def main(review_path,review_sha):
 assert not OUT.exists() and not OUT.is_symlink()
 assert sha(DATA/'packet.json')==sha(DATA/'remote-packet-verified.json')==PACKET_SHA
 assert sha(DATA/'independent-review.json')==INDEPENDENT_SHA
 packet=json.loads((DATA/'packet.json').read_text());persisted=json.loads((DATA/'persisted.json').read_text())
 assert persisted['status']=='EXACT_LOSSLESS_ENCODING_PACKET_FULL_GET_VERIFIED_ON_S3' and persisted['sha256']==PACKET_SHA and persisted['bytes']==50135
 assert sha(Path(review_path))==review_sha
 review=json.loads(Path(review_path).read_text())
 assert review['reclaim_source_sha256']==sha(Path(__file__))
 assert review['status']=='ROOT_APPROVED_EXACT_LOSSLESS_CACHE_EVICTION' and review['packet_sha256']==PACKET_SHA and review['independent_review_sha256']==INDEPENDENT_SHA
 expected=[ROOT/f'evidence/qualification/warm-off-ancestor-restore-{v}/actual-1/ranged/fresh-object.tar.gz' for v in ['v2','v3','v4']]
 manifests={Path(m['failed_cache']['path']):m for m in packet['manifests']}
 assert set(manifests)==set(expected[:2])
 targets=[]
 for p in expected:
  digest=manifests[p]['failed_cache']['sha256'] if p in manifests else packet['source_archive']['sha256']
  assert p.is_file() and not p.is_symlink() and p.stat().st_size==1481913275 and p.stat().st_nlink==1 and p.stat().st_uid==os.getuid() and p.stat().st_mode&0o777==0o600 and sha(p)==digest
  opened=subprocess.run(['/usr/sbin/lsof','-t','--',str(p)],capture_output=True,text=True)
  assert opened.returncode==1 and not opened.stdout.strip(),'Cache is still open or lsof failed'
  targets.append({'path':str(p),'sha256':digest,'state':state(p)})
 assert review['target_refs']==[{'path':r['path'],'sha256':r['sha256'],'bytes':r['state']['st_size']} for r in targets]
 v4=ROOT/'evidence/qualification/warm-off-ancestor-restore-v4/actual-1'
 restore=json.loads((v4/'terminal.json').read_text());assert restore['status']=='RESTORED_TWO_ANCESTORS_VERIFIED_CANONICAL_CACHE_RETAINED'
 assert sha(v4/'terminal.json')==packet['restore_terminal_sha256'] and sha(v4/'decoded-proof.json')==packet['decoded_proof_sha256']
 assert restore['archive_sha256']==packet['source_archive']['sha256'] and restore['archive_bytes']==packet['source_archive']['bytes'] and restore['decoded_original_count']==3 and restore['query_invocations']==0
 index=ROOT/'evidence/qualification/vm-three-body-preservation/after-v5-archive-2/index.json'
 assert sha(index)==packet['original_index_sha256']=='215d4adcab2c428a63af0c6964a2fea03546462bdb1b10f4d26871f4e67db472'
 wanted={'db9f11e98c04e0ed17066de0f43b59c5a0bc801122cac985d508f88cd875bfbb','04e8f2461a16a44e78a370284471f29616cdd9baf1893df25807b71f985b6c94'}
 key=lambda r:(r['path'],r['bytes'],r['sha256'],r['mode'])
 assert sorted(map(key,restore['restored_files']))==sorted(key(r) for r in json.loads(index.read_text())['rows'] if r['sha256'] in wanted) and len(restore['restored_files'])==2

 for r in restore['restored_files']:
  p=ROOT/r['path'];assert p.is_file() and not p.is_symlink() and sha(p)==r['sha256']
 import boto3
 from botocore.config import Config
 config=Config(connect_timeout=10,read_timeout=60,retries={'total_max_attempts':1})
 session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
 identity=session.client('sts',config=config).get_caller_identity();assert identity['Account']==ACCOUNT and identity['Arn'].endswith(':user/harsh')
 client=session.client('s3',config=config);source=packet['source_archive']
 head=client.head_object(Bucket=source['bucket'],Key=source['key'],IfMatch=source['etag'],ExpectedBucketOwner=ACCOUNT)
 assert head['ContentLength']==source['bytes'] and head['ETag']==source['etag'] and head.get('VersionId')==source['version_id'] and head.get('Metadata',{}).get('sha256')==source['sha256']
 response=client.get_object(Bucket=persisted['bucket'],Key=persisted['key'],IfMatch=persisted['etag'],ExpectedBucketOwner=ACCOUNT)
 body=response['Body']
 try: data=body.read(1048577);assert body.read(1)==b''
 finally:body.close()
 assert len(data)==50135 and hashlib.sha256(data).hexdigest()==PACKET_SHA and response['ResponseMetadata']['HTTPStatusCode']==200 and response['ResponseMetadata'].get('RetryAttempts',0)==0
 OUT.mkdir(mode=0o700)
 save(OUT/'intent.json',{'status':'STARTED','targets':targets,'packet_ref':persisted,'source_archive':source,'independent_review_sha256':INDEPENDENT_SHA,'root_review_sha256':sha(Path(review_path)),'fresh_packet_get_request_id':response['ResponseMetadata']['RequestId'],'fresh_source_head_request_id':head['ResponseMetadata']['RequestId'],'free_before_bytes':shutil.disk_usage(ROOT).free,'representation':'Exact old bytes remain reconstructible on S3 from immutable canonical archive plus GET-verified lossless spans/zeros packet; all error receipts remain'})
 for i,r in enumerate(targets):
  p=Path(r['path'])
  assert state(p)==r['state'] and sha(p)==r['sha256']
  save(OUT/f'{i}-started.json',{'status':'STARTED',**r,'packet_sha256':PACKET_SHA})
  assert state(p)==r['state']
  p.unlink()
  assert not p.exists() and not p.is_symlink()
  save(OUT/f'{i}-done.json',{'status':'DONE','path':r['path'],'sha256':r['sha256'],'bytes':r['state']['st_size'],'absent':True,'lossless_s3_packet_sha256':PACKET_SHA})
 for r in restore['restored_files']:
  p=ROOT/r['path'];assert p.is_file() and sha(p)==r['sha256']
 free=shutil.disk_usage(ROOT).free;assert free>=FLOOR
 save(OUT/'terminal.json',{'status':'THREE_EXACT_CACHE_BODIES_EVICTED_AFTER_LOSSLESS_S3_PROOF','target_count':3,'packet_sha256':PACKET_SHA,'restored_ancestors_unchanged':True,'all_error_and_range_receipts_retained':True,'free_after_bytes':free,'hard_floor_bytes':FLOOR,'headroom_bytes':free-FLOOR,'lambda_invocations':0})
 print('Cache bytes durably represented on S3; exact ancestors retained; free',free)
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--review',required=True);a.add_argument('--review-sha256',required=True);v=a.parse_args();main(v.review,v.review_sha256)
