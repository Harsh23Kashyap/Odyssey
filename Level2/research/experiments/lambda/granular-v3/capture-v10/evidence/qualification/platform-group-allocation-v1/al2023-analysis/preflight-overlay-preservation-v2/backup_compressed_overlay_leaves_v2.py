#!/usr/bin/env python3
"""Conditional compressed S3 backup with compressed GET and raw round-trip checks.

This is the reviewed execution recipe only. Do not run until root review and
AWS credentials are intentionally available. It never deletes local files.
"""
import base64, gzip, hashlib, importlib.util, json, os, tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[4]
PLAN=HERE/'selection-manifest-v2.json'
INVENTORY=HERE.parent/'preflight-overlay-preservation-v1/inventory-v1.json'
OUT=HERE/'remote-backup-v2'
UTILITY=PROJECT/'evidence/qualification/memory-probe/full-bootstrap-sf1-q9-v2b/archive-v1/archive-q9-v2b-success.py'
UTILITY_SHA='8efa3d88f4e608eeb7e8b147ffc9e7ffda11778e5eece713baf6b0f7ff4ba578'
OWNER='356764711652';BUCKET='harsh-lambda-full-v1-356764711652';REGION='us-west-1';PROFILE='edinburgh-shyam'
BLOCK=8*1024*1024

def ident(p):
 h=hashlib.sha256();n=0
 with p.open('rb') as f:
  for b in iter(lambda:f.read(BLOCK),b''):h.update(b);n+=len(b)
 return h.hexdigest(),n
def canonical(v):return (json.dumps(v,indent=2,sort_keys=True,ensure_ascii=False,allow_nan=False)+'\n').encode()
def load(p):
 if p.is_symlink() or not p.is_file() or p.stat().st_size>32*1024*1024:raise ValueError('unsafe or oversized JSON '+str(p))
 return json.loads(p.read_text())
def load_utility():
 if ident(UTILITY)[0]!=UTILITY_SHA:raise ValueError('conditional S3 utility hash mismatch')
 spec=importlib.util.spec_from_file_location('reviewed_overlay_s3_utility',UTILITY)
 if spec is None or spec.loader is None:raise ValueError('S3 utility import failed')
 mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
 if (mod.OWNER,mod.BUCKET,mod.REGION,mod.PROFILE)!=(OWNER,BUCKET,REGION,PROFILE):raise ValueError('S3 destination binding mismatch')
 return mod
def upload_get_and_verify(mod,source,key,digest,size,scratch):
 checksum=base64.b64encode(bytes.fromhex(digest)).decode('ascii')
 try:
  result=mod.aws(['s3api','put-object','--bucket',BUCKET,'--key',key,'--body',str(source),'--expected-bucket-owner',OWNER,'--if-none-match','*','--checksum-algorithm','SHA256','--checksum-sha256',checksum,'--metadata',json.dumps({'sha256':digest,'bytes':str(size)},separators=(',',':'))])
  state='CREATED_IF_NONE_MATCH';version=result.get('VersionId')
 except RuntimeError:
  head=mod.aws(['s3api','head-object','--bucket',BUCKET,'--key',key,'--expected-bucket-owner',OWNER,'--checksum-mode','ENABLED'])
  if head.get('ContentLength')!=size or head.get('Metadata',{}).get('sha256')!=digest or head.get('ChecksumSHA256')!=checksum:raise RuntimeError('IMMUTABLE_OBJECT_IDENTITY_CONFLICT '+key)
  state='EXISTING_IDENTITY_RECONCILED';version=head.get('VersionId')
 dst=scratch/(hashlib.sha256(key.encode()).hexdigest()+'.fullget')
 args=['s3api','get-object','--bucket',BUCKET,'--key',key,'--expected-bucket-owner',OWNER,'--checksum-mode','ENABLED']
 if version:args+=['--version-id',version]
 mod.aws(args+[str(dst)])
 got,n=ident(dst)
 if (got,n)!=(digest,size):raise RuntimeError('COMPRESSED_FULL_GET_SHA_LENGTH_MISMATCH '+key)
 return dst,{'key':key,'sha256':got,'bytes':n,'put_state':state,'version_id':version,'compressed_full_get_sha256_verified':True}
def compress_deterministically(source,dst,expected_sha,expected_bytes):
 raw=hashlib.sha256();raw_n=0
 with source.open('rb') as fi,dst.open('wb') as fo:
  with gzip.GzipFile(filename='',mode='wb',compresslevel=6,fileobj=fo,mtime=0) as gz:
   for b in iter(lambda:fi.read(BLOCK),b''):raw.update(b);raw_n+=len(b);gz.write(b)
 d,n=raw.hexdigest(),raw_n
 if (d,n)!=(expected_sha,expected_bytes):raise ValueError('raw source changed during compression '+str(source))
 return ident(dst)
def decompress_hash(p):
 h=hashlib.sha256();n=0
 with gzip.open(p,'rb') as f:
  for b in iter(lambda:f.read(BLOCK),b''):h.update(b);n+=len(b)
 return h.hexdigest(),n
def execute(action_dir):
 if OUT.exists() or OUT.is_symlink():raise FileExistsError('immutable v2 backup output exists')
 plan=load(PLAN);inv=load(INVENTORY);plan_sha,plan_bytes=ident(PLAN);inv_sha,_=ident(INVENTORY)
 if plan.get('status')!='REVIEW_READY_NOT_UPLOADED' or plan.get('schema_version')!=2 or plan.get('inventory_sha256')!=inv_sha:raise ValueError('plan/inventory binding mismatch')
 dest=plan.get('destination',{})
 if (dest.get('account'),dest.get('bucket'),dest.get('region'),dest.get('profile'))!=(OWNER,BUCKET,REGION,PROFILE):raise ValueError('destination identity mismatch')
 if inv.get('parent',{}).get('sha256')!='5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7' or inv.get('children_referencing_preflight_leaves')!=[]:raise ValueError('parent or child inventory mismatch')
 if len(plan.get('selected_files',[]))!=9:raise ValueError('exact nine selected leaves required')
 for row in plan['selected_files']:
  p=PROJECT/row['path']
  if p.is_symlink() or not p.is_file() or ident(p)!=(row['raw_sha256'],row['raw_bytes']):raise ValueError('raw leaf changed '+row['path'])
 if inv.get('running_qemu_system_processes'):raise ValueError('live qemu invalidates snapshot; refresh inventory')
 mod=load_utility();caller=mod.aws(['sts','get-caller-identity'])
 if caller.get('Account')!=OWNER:raise ValueError('AWS profile account mismatch')
 OUT.mkdir(mode=0o700);prefix=dest['prefix'];records=[]
 with tempfile.TemporaryDirectory(prefix='al2023-overlay-gzip-v2-') as td:
  scratch=Path(td)
  for row in plan['selected_files']:
   source=PROJECT/row['path'];compressed=scratch/(row['raw_sha256']+'.qcow2.gz')
   cd,cn=compress_deterministically(source,compressed,row['raw_sha256'],row['raw_bytes'])
   key=f"{prefix}/{row['raw_sha256']}/{cd}/{Path(row['path']).name}.gz"
   got_path,remote=upload_get_and_verify(mod,compressed,key,cd,cn,scratch)
   restored=decompress_hash(got_path)
   if restored!=(row['raw_sha256'],row['raw_bytes']):raise ValueError('decompressed full GET does not restore exact raw leaf '+row['path'])
   remote.update({'decompressed_raw_sha256':restored[0],'decompressed_raw_bytes':restored[1],'decompressed_full_get_raw_identity_verified':True})
   records.append({'run':row['run'],'path':row['path'],'raw_sha256':row['raw_sha256'],'raw_bytes':row['raw_bytes'],'compressed_sha256':cd,'compressed_bytes':cn,'remote':remote})
   got_path.unlink()
  plan_key=f'{prefix}/{plan_sha}/selection-manifest-v2.json'
  _,plan_remote=upload_get_and_verify(mod,PLAN,plan_key,plan_sha,plan_bytes,scratch)
  receipt={'schema_version':2,'status':'PREFLIGHT_OVERLAY_COMPRESSED_BACKUP_FULL_GET_AND_RAW_ROUNDTRIP_VERIFIED','classification':'AL2023_PREFLIGHT_QCOW_OVERLAY_COMPRESSED_BACKUP_ONLY','selection_manifest_sha256':plan_sha,'inventory_sha256':inv_sha,'destination':dest,'compressed_overlay_objects':records,'selection_manifest_object':plan_remote,'created_at_utc':datetime.now(timezone.utc).isoformat(),'source_raw_files_retained':True,'parent_uploaded':False,'datasets_uploaded':False,'vm_launched':False,'lambda_invoked':False,'local_deletion_performed':False}
  receipt_path=OUT/'upload-receipt-v2.json';receipt_bytes=canonical(receipt);receipt_path.write_bytes(receipt_bytes)
  verify={'schema_version':2,'status':'ALL_COMPRESSED_FULL_GETS_AND_RAW_ROUNDTRIPS_VERIFIED','receipt_sha256':hashlib.sha256(receipt_bytes).hexdigest(),'raw_object_count':len(records),'all_compressed_full_get_sha_length_verified':all(x['remote']['compressed_full_get_sha256_verified'] for x in records),'all_decompressed_raw_sha_length_verified':all(x['remote']['decompressed_full_get_raw_identity_verified'] for x in records),'eviction_authorized':False}
  (OUT/'upload-verification-v2.json').write_bytes(canonical(verify))
 return {'status':receipt['status'],'output':str(OUT.relative_to(PROJECT)),'objects':len(records),'raw_bytes':sum(x['raw_bytes'] for x in records),'compressed_bytes':sum(x['compressed_bytes'] for x in records),'full_get_and_raw_roundtrip':True,'local_deletion':False}
def main():
 import sys
 sys.path.insert(0,str(PROJECT/'python'))
 from actions import run_action
 plan=load(PLAN);inputs=[Path(__file__).resolve(),PLAN,INVENTORY,UTILITY]+[PROJECT / x['path'] for x in plan['selected_files']]
 r=run_action(PROJECT,'backup-al2023-preflight-overlay-leaves-compressed-full-get-v2',['python3',str(Path(__file__).resolve())],execute,inputs=inputs,why='After root review, create conditional compressed S3 backups of exact old preflight qcow leaves; verify compressed full GET and decompressed raw SHA/length; do not delete local leaves.')
 print(json.dumps({'action_id':r['action_id'],'status':r['status'],'result':r.get('result',{})},sort_keys=True))
if __name__=='__main__':main()
