#!/usr/bin/env python3
"""Bounded parallel ranged restore of the exact two VM ancestors; source candidate."""
from __future__ import annotations
import argparse, gzip, hashlib, io, json, os, shutil, tarfile, time
from pathlib import Path
import boto3
from botocore.config import Config
import ranges

ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
OUT=HERE/'actual-1'
FLOOR=51_539_607_552
HEADROOM=256*1024**2
INDEX='evidence/qualification/vm-three-body-preservation/after-v5-archive-2/index.json'
UPLOAD='evidence/qualification/vm-three-body-preservation/after-v5-offload-1/upload-intent.json'
REMOTE_PROOF='evidence/qualification/vm-archive-operator-executions-v1/qualification-1-invoke/remote-proof.bin'
INDEX_SHA='215d4adcab2c428a63af0c6964a2fea03546462bdb1b10f4d26871f4e67db472'
UPLOAD_SHA='735321de8aa8b3e3d018ea23a936f5ef7a2d36b75e07b050db56ce1b4a451561'
PROOF_SHA='3b359fa8ec096837116b8d801fa143a8f651be83728c51a4475ea5867b79983b'
RANGE_SOURCE_SHA='2ced5a16c8efb6d0102edf9fee99e522f38bcc14cf596a6f47243692a3ce0f1d'
ARCHIVE_SHA='89e69e7f5ed623e13468c075d33aa056d15e68995f9de922817ae491e7aa37db'
ARCHIVE_BYTES=1481913275
BUCKET='harsh-lambda-full-v1-356764711652'
ACCOUNT='356764711652'
REGION='us-west-1'
EXPECTED_HEAD={
 'ChecksumCRC32':'BMePnw==','ChecksumCRC32C':None,'ChecksumSHA1':None,'ChecksumSHA256':None,
 'ChecksumType':'FULL_OBJECT','ContentLength':1481913275,'ETag':'"8199ce0d9588786e84e4c8537bd42f0c"',
 'LastModified':'2026-11-01 06:55:48+00:00',
 'Metadata':{'sha256':ARCHIVE_SHA},'VersionId':None}
SELECTED={
 'db9f11e98c04e0ed17066de0f43b59c5a0bc801122cac985d508f88cd875bfbb',
 '04e8f2461a16a44e78a370284471f29616cdd9baf1893df25807b71f985b6c94'}
class HashReader:
 def __init__(self,stream,cap): self.stream=stream;self.cap=cap;self.n=0;self.h=hashlib.sha256()
 def read(self,n=-1):
  if n<0: raise ValueError('unbounded archive read')
  b=self.stream.read(n);self.n+=len(b)
  if self.n>self.cap: raise ValueError('archive length overflow')
  self.h.update(b);return b
def sha_file(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def pin(path,digest):
 p=ROOT/path
 if p.is_symlink() or not p.is_file() or sha_file(p)!=digest: raise ValueError('pinned input mismatch: '+str(path))
 return p
def selected_rows(index):
 rows=index.get('rows')
 if not isinstance(rows,list) or len(rows)!=3: raise ValueError('three-body index shape')
 bysha={r.get('sha256'):r for r in rows}
 if len(bysha)!=3 or set(bysha)!=SELECTED|{'e402423b3f2cdbd97d582d3a4e750bc36e4b8d61129f58df921c6d5e3d73da79'}: raise ValueError('three-body index identities')
 chosen=[bysha[h] for h in SELECTED]
 if {r['path'] for r in chosen}!={'evidence/qualification/memory-probe/full-system-x86-v1/run-003/guest.qcow2','evidence/qualification/memory-probe/full-system-x86-v1/downloads-001/noble-server-cloudimg-amd64.img'}: raise ValueError('selected ancestor paths')
 return chosen
def assert_destination_absent(row):
 p=ROOT/row['path']
 if p.is_symlink() or p.exists(): raise ValueError('restore destination exists')
 for parent in p.parents:
  if parent==ROOT.parent: break
  if parent.is_symlink(): raise ValueError('symlink in destination parent')
 return p
def decode_archive(path,index_raw,rows,wanted,stage_dir,free=lambda:shutil.disk_usage(ROOT).free):
 """Hash the compressed bytes while streaming gzip/tar; stage only selected members."""
 stage_dir=Path(stage_dir);stage_dir.mkdir(mode=0o700,parents=True,exist_ok=False)
 expected=json.loads(index_raw);seen=set();decoded=[];staged=[]
 source=Path(path)
 with source.open('rb') as f:
  hashed=HashReader(f,ARCHIVE_BYTES)
  with gzip.GzipFile(fileobj=hashed,mode='rb') as gz:
   with tarfile.open(fileobj=gz,mode='r|') as tar:
    for member in tar:
     if not member.isfile() or member.name in seen: raise ValueError('unexpected tar member')
     seen.add(member.name);src=tar.extractfile(member)
     if member.name=='index.json':
      raw=src.read(4097)
      if raw!=index_raw: raise ValueError('archive index mismatch')
      continue
     row=next((r for r in rows if member.name=='objects/'+r['sha256']),None)
     if row is None or member.size!=row['bytes']: raise ValueError('unindexed tar member')
     dest=stage_dir/(row['sha256']+'.partial') if row['sha256'] in wanted else None
     out=dest.open('xb') if dest else None;h=hashlib.sha256();n=0
     try:
      while True:
       b=src.read(1024*1024)
       if not b: break
       if free()<FLOOR+len(b): raise ValueError('disk floor/write reserve reached during decode')
       n+=len(b);h.update(b)
       if out: out.write(b)
      if out: out.flush();os.fsync(out.fileno())
     finally:
      if out: out.close()
     if n!=row['bytes'] or h.hexdigest()!=row['sha256']: raise ValueError('decoded member hash/size mismatch')
     decoded.append({'path':row['path'],'bytes':n,'sha256':h.hexdigest()})
     if dest: staged.append((dest,row))
   while gz.read(1024*1024): pass
  while hashed.read(1024*1024): pass
 if hashed.n!=ARCHIVE_BYTES or hashed.h.hexdigest()!=ARCHIVE_SHA: raise ValueError('whole compressed archive mismatch')
 if seen!={'index.json',*('objects/'+r['sha256'] for r in rows)} or len(decoded)!=3 or len(staged)!=2: raise ValueError('archive member coverage mismatch')
 return {'compressed_bytes':hashed.n,'compressed_sha256':hashed.h.hexdigest(),'decoded':decoded,'gzip_eof':True},staged
def promote(staged):
 promoted=[]
 for src,row in staged:
  dst=assert_destination_absent(row);dst.parent.mkdir(parents=True,exist_ok=True)
  if dst.parent.is_symlink(): raise ValueError('destination parent symlink')
  os.link(src,dst);src.unlink();dst.chmod(row['mode'])
  st=dst.lstat()
  if st.st_size!=row['bytes'] or st.st_mode&0o777!=row['mode'] or st.st_nlink!=1 or sha_file(dst)!=row['sha256']: raise ValueError('promoted file verification failed')
  promoted.append({'path':row['path'],'bytes':row['bytes'],'sha256':row['sha256'],'mode':row['mode'],'link_count':st.st_nlink})
 return promoted
def reclaim_download(path,proof):
 p=Path(path);st=p.lstat()
 if p.is_symlink() or not p.is_file() or st.st_nlink!=1 or st.st_size!=ARCHIVE_BYTES: raise ValueError('download spool changed before reclaim')
 fd=os.open(p,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
 try:
  opened=os.fstat(fd)
  if (opened.st_dev,opened.st_ino,opened.st_size,opened.st_nlink)!=(st.st_dev,st.st_ino,ARCHIVE_BYTES,1): raise ValueError('download spool inode changed')
  h=hashlib.sha256()
  while True:
   b=os.read(fd,1024*1024)
   if not b: break
   h.update(b)
  if h.hexdigest()!=ARCHIVE_SHA: raise ValueError('download spool SHA changed')
 finally: os.close(fd)
 started={'status':'STARTED','path':str(p),'bytes':st.st_size,'sha256':ARCHIVE_SHA,'device':st.st_dev,'inode':st.st_ino,'reason':'full range proof, whole archive SHA, all three decoded members, and both selected destination SHA checks completed'}
 (OUT/'download-reclaim-started.json').write_text(json.dumps(started,indent=2,sort_keys=True)+'\n')
 now=p.lstat()
 if (now.st_dev,now.st_ino,now.st_size)!=(st.st_dev,st.st_ino,st.st_size): raise ValueError('download spool replaced before unlink')
 p.unlink()
 if p.exists() or p.is_symlink(): raise ValueError('download spool still present')
 done={'status':'DONE','path':str(p),'bytes':st.st_size,'sha256':ARCHIVE_SHA,'absent':True,'range_proof_sha256':proof['sha256'],'legacy_paths_deleted':[]}
 (OUT/'download-reclaim-done.json').write_text(json.dumps(done,indent=2,sort_keys=True)+'\n')
 return done
def main():
 if OUT.exists() or OUT.is_symlink(): raise SystemExit('actual-1 already exists; refusing reuse')
 if sha_file(HERE/'ranges.py')!=RANGE_SOURCE_SHA: raise SystemExit('range helper source changed')
 idxp=pin(INDEX,INDEX_SHA);upl=pin(UPLOAD,UPLOAD_SHA);prp=pin(REMOTE_PROOF,PROOF_SHA)
 raw=idxp.read_bytes();index=json.loads(raw);rows=selected_rows(index);wanted={r['sha256'] for r in rows}
 if wanted!=SELECTED: raise SystemExit('selected ancestor identities differ')
 archive_ref={'bytes':ARCHIVE_BYTES,'sha256':ARCHIVE_SHA}
 for row in rows: assert_destination_absent(row)
 selected_bytes=sum(r['bytes'] for r in rows)
 free=shutil.disk_usage(ROOT).free
 if free<FLOOR+selected_bytes+archive_ref['bytes']+HEADROOM: raise SystemExit('disk floor/restore headroom unavailable')
 intent=json.loads(upl.read_text());remote=json.loads(prp.read_bytes())
 if intent['bucket']!=BUCKET or intent['archive_ref']['sha256']!=ARCHIVE_SHA or intent['archive_ref']['bytes']!=ARCHIVE_BYTES or remote.get('status')!='REMOTE_IN_REGION_FULL_GET_SHA_AND_TAR_RESTORE_PROOF_NOT_UNLINK' or remote['archive']['bucket']!=BUCKET or remote['archive']['key']!=intent['key'] or remote['archive']['bytes']!=ARCHIVE_BYTES or remote['archive']['sha256']!=ARCHIVE_SHA or remote['full_get']['bytes']!=ARCHIVE_BYTES or remote['full_get']['sha256']!=ARCHIVE_SHA or remote['decode']['decoded_original_count']!=3 or {k:remote['before_head_identity'].get(k) for k in EXPECTED_HEAD}!=EXPECTED_HEAD or {k:remote['after_head_identity'].get(k) for k in EXPECTED_HEAD}!=EXPECTED_HEAD: raise SystemExit('pinned archive identity/proof mismatch')
 OUT.mkdir(mode=0o700)
 (OUT/'intent.json').write_text(json.dumps({'status':'STARTED','bucket':BUCKET,'key':intent['key'],'archive_ref':archive_ref,'index_sha256':INDEX_SHA,'selected':rows,'workers':8,'range_bytes':32*1024**2,'window_bytes':256*1024**2,'sdk_automatic_retries':0,'explicit_read_attempt_cap':3,'verified_prior_ranges_only':True,'legacy_paths_deleted':[]},indent=2,sort_keys=True)+'\n')
 session=boto3.Session(profile_name='edinburgh-shyam',region_name=REGION)
 cfg=Config(connect_timeout=10,read_timeout=120,retries={'total_max_attempts':1},max_pool_connections=8)
 identity=session.client('sts',config=cfg).get_caller_identity()
 if identity.get('Account')!=ACCOUNT or not identity.get('Arn','').endswith(':user/harsh'): raise RuntimeError('AWS identity mismatch')
 client=session.client('s3',config=cfg);request={'Bucket':BUCKET,'Key':intent['key'],'ExpectedBucketOwner':ACCOUNT}
 ranged=OUT/'ranged'
 proof=ranges.verify(client,request,archive_ref,ranged,lambda:shutil.disk_usage(ROOT).free-FLOOR-selected_bytes-HEADROOM,[0,0],EXPECTED_HEAD,prior_dir=ROOT/'evidence/qualification/warm-off-ancestor-restore-v2/actual-1/ranged')
 staged=OUT/'stage';decode,items=decode_archive(ranged/'fresh-object.tar.gz',raw,json.loads(raw)['rows'],wanted,staged)
 (OUT/'decoded-proof.json').write_text(json.dumps(decode,indent=2,sort_keys=True)+'\n')
 files=promote(items)
 result={'status':'RANGED_ARCHIVE_AND_ANCESTORS_FULLY_VERIFIED','archive_sha256':proof['sha256'],'archive_bytes':proof['bytes'],'range_workers':8,'range_bytes':32*1024**2,'explicit_read_attempt_cap':3,'verified_prior_ranges_only':True,'decoded_original_count':len(decode['decoded']),'decoded_original_bytes':sum(x['bytes'] for x in decode['decoded']),'restored_files':files,'legacy_paths_deleted':[],'query_invocations':0}
 (OUT/'restore-proof.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
 reclaim_download(ranged/'fresh-object.tar.gz',proof)
 if shutil.disk_usage(ROOT).free<FLOOR: raise RuntimeError('post-restore disk floor violated')
 (OUT/'terminal.json').write_text(json.dumps({**result,'status':'RESTORED_TWO_ANCESTORS_AND_RECLAIMED_NEW_ARCHIVE_SPOOL','download_spool_reclaimed':True},indent=2,sort_keys=True)+'\n')
if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--execute',action='store_true')
 args=parser.parse_args()
 if not args.execute: raise SystemExit('source-only candidate; explicit --execute required after review')
 main()
