from pathlib import Path
import gzip,hashlib,json,subprocess,time,shutil,sys
import boto3
root=Path.cwd(); out=root/'evidence/qualification/disk-headroom-recovery-v1';out.mkdir(exist_ok=True)
assert not any('qemu-system' in x for x in subprocess.check_output(['ps','-axo','comm='],text=True).splitlines())
s=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1');assert s.client('sts').get_caller_identity()['Account']=='356764711652'
s3=s.client('s3');bucket='harsh-lambda-full-v1-356764711652'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  while b:=f.read(4*1024*1024):h.update(b)
 return h.hexdigest()
# Inactive terminal fixture leaf disks only. Parent/base images are never selected.
base=root/'evidence/qualification/platform-group-allocation-v1'
files=sorted(base.rglob('fresh-overlay.qcow2'),key=lambda p:p.stat().st_size,reverse=True)
manifest=[]
for p in files:
 if shutil.disk_usage(root).free>=54*1024**3:break
 if p.is_symlink():raise RuntimeError('SYMLINK')
 info=json.loads(subprocess.check_output(['/opt/homebrew/bin/qemu-img','info','--backing-chain','--output=json',str(p)],text=True))
 # Ensure no other current qcow2 directly names this leaf as its backing file.
 for other in (root/'evidence/qualification').rglob('*.qcow2'):
  if other==p:continue
  metadata=json.loads(subprocess.check_output(['/opt/homebrew/bin/qemu-img','info','--output=json',str(other)],text=True))
  if metadata.get('full-backing-filename')==str(p):raise RuntimeError('NOT_A_LEAF')
 original={'path':str(p.relative_to(root)),'sha256':sha(p),'bytes':p.stat().st_size,'backing_chain':info}
 tag=original['sha256'];path_tag=hashlib.sha256(original['path'].encode()).hexdigest()[:16];receipt=out/(tag+'-'+path_tag+'.json');packed=out/(tag+'.gz')
 with p.open('rb') as f,packed.open('wb') as raw,gzip.GzipFile(fileobj=raw,mode='wb',compresslevel=1,mtime=0) as z:shutil.copyfileobj(f,z,4*1024*1024)
 compressed=sha(packed);key='campaigns/lambda-granular-v3-capture-r10/qualification-host/disk-headroom-recovery-v1/'+tag+'.qcow2.gz'
 try:
  with packed.open('rb') as f:s3.put_object(Bucket=bucket,Key=key,Body=f,IfNoneMatch='*',Metadata={'sha256':compressed,'original-sha256':tag},ExpectedBucketOwner='356764711652')
 except s3.exceptions.ClientError as e:
  if e.response['Error']['Code'] not in ('PreconditionFailed','412'):raise
 response=s3.get_object(Bucket=bucket,Key=key,ExpectedBucketOwner='356764711652');h=hashlib.sha256()
 downloaded=out/(tag+'.verify.gz')
 with downloaded.open('wb') as f:
  while b:=response['Body'].read(4*1024*1024):h.update(b);f.write(b)
 assert h.hexdigest()==compressed
 h=hashlib.sha256();n=0
 with gzip.open(downloaded,'rb') as f:
  while b:=f.read(4*1024*1024):h.update(b);n+=len(b)
 assert (h.hexdigest(),n)==(tag,original['bytes'])
 assert sha(p)==tag
 proof={**original,'bucket':bucket,'key':key,'compressed_sha256':compressed,'version_id':response.get('VersionId'),'full_get_and_reconstruction_verified':True,'local_prune_started_ns':time.time_ns()}
 receipt.write_text(json.dumps(proof,indent=2)+'\n');p.unlink();packed.unlink();downloaded.unlink();proof['local_prune_completed_ns']=time.time_ns();receipt.write_text(json.dumps(proof,indent=2)+'\n');manifest.append(str(receipt.relative_to(root)));print(json.dumps({'archived_and_pruned':original['path'],'free_bytes':shutil.disk_usage(root).free}),flush=True)
(out/'summary.json').write_text(json.dumps({'receipts':manifest,'free_bytes':shutil.disk_usage(root).free},indent=2))
