"""Evict only two verified compressed cache bodies; preserve restoration receipts."""
from pathlib import Path
import base64,hashlib,json,os,subprocess,sys
import boto3
from botocore.config import Config
ROOT=Path.cwd().resolve()
sys.path.insert(0,str(ROOT/'python'))
from actions import campaign_lock
OUT=ROOT/'evidence/qualification/closed-compressed-cache-preservation-v1'
EXPECTED={
'evidence/qualification/memory-probe/q3-localcapture-archive-v1/q3-localcapture-packet.tar.gz':('e3c94068d337a5625883984eb23b7d185517884f967ce289ea1438fc83c3e92b',637058888),
'evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/current-protocol-pressure-archive-v1/prepared-local-v2/current-protocol-pressure-evidence.tar.gz':('a3258778edaf6063356a5ba8c1be4b23a7ecaccaf2af0bb8b8738f86fa9b60b5',265261012)}
def digest(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def emit(path,value):
 with path.open('x') as f:json.dump(value,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
 fd=os.open(path.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
def main():
 if not __debug__ or sys.argv[1:]!=['--execute-reviewed-exact-offload']:raise RuntimeError('EXPLICIT_REVIEWED_EXECUTION_REQUIRED')
 PINNED_PROOFS={'evidence/qualification/closed-compressed-cache-preservation-v1/proof.json': 'fb315d967ba0e032459f94c237bd19fc5ace20c97464a9b9693bad26f43f37fe', 'evidence/qualification/closed-compressed-cache-preservation-v1/copy-1-proof.json': 'c617b65a69688fc239e8a7d67f59cbb48cbae2d03c8106751c633500446cc757', 'evidence/qualification/closed-compressed-cache-preservation-v1/copy-2-proof.json': '91be8c365f9aabbf5277d2852cfc6a8e0baed41335fb22c86d6b9ec36dd68ea9', 'evidence/actions/fac5ec236bb741da84d429b7247852a1/terminal.json': 'bfa911adf0cfc1644ebd1591fad59c555b3e4294f0029ce60de246c8b5a452a5'}
 for rel,h in PINNED_PROOFS.items():
  if digest(ROOT/rel)!=h:raise RuntimeError("REVIEWED_COPY_PROOF_CHANGED")
 proof=OUT/'proof.json';data=json.loads(proof.read_text());rows=data['files']
 if data['status']!='TWO_EXACT_COMPRESSED_CACHE_BODIES_NATIVE_SHA_VERIFIED_NOT_EVICTED' or set(x['local_path'] for x in rows)!=set(EXPECTED):raise RuntimeError('PROOF_SCOPE_MISMATCH')
 if len(rows)!=2 or len({x['local_path'] for x in rows})!=2:raise RuntimeError('EXACT_TWO_UNIQUE_ROWS_REQUIRED')
 singles=[json.loads((OUT/f'copy-{i}-proof.json').read_text()) for i in (1,2)]
 if rows!=singles:raise RuntimeError('AGGREGATE_PROOF_DOES_NOT_MATCH_INDIVIDUAL_COPY_PROOFS')
 terminal=json.loads((ROOT/'evidence/actions/fac5ec236bb741da84d429b7247852a1/terminal.json').read_text())
 if terminal['status']!='SUCCEEDED':raise RuntimeError('COPY_ACTION_NOT_SUCCESSFUL')
 for row in rows:
  h,n=EXPECTED[row['local_path']]
  if (row['sha256'],row['bytes'])!=(h,n) or row['bucket']!='harsh-lambda-full-v1-356764711652' or not row['key'].startswith('campaigns/lambda-granular-v3-capture-r10/qualification/closed-compressed-cache-preservation-v1/'+h+'/') or row['checksum_type']!='FULL_OBJECT' or row.get('source_packet_scope_unchanged') is not True:raise RuntimeError('FIXED_COPY_DESTINATION_SCOPE_MISMATCH')
 protected=[ROOT/'evidence/source/freeze.json',ROOT/'evidence/build/manifest.json',ROOT/'evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2']
 protected_hashes={str(p.relative_to(ROOT)):digest(p) for p in protected}
 with campaign_lock(ROOT):
  session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
  cfg=Config(connect_timeout=10,read_timeout=20,retries={'total_max_attempts':1})
  who=session.client('sts',config=cfg).get_caller_identity()
  if who['Account']!='356764711652' or not who['Arn'].endswith(':user/harsh'):raise RuntimeError('AWS_IDENTITY_MISMATCH')
  s3=session.client('s3',config=cfg)
  for row in rows:
   p=ROOT/row['local_path'];st=p.stat();expected=EXPECTED[row['local_path']]
   if p.is_symlink() or (st.st_size,digest(p))!=(expected[1],expected[0]) or (st.st_dev,st.st_ino,st.st_mtime_ns)!=(row['dev'],row['inode'],row['mtime_ns']):raise RuntimeError('LOCAL_ARCHIVE_CHANGED')
   l=subprocess.run(['/usr/sbin/lsof','-t','--',str(p)],capture_output=True,text=True)
   if l.returncode!=1 or l.stdout.strip() or l.stderr.strip():raise RuntimeError('ARCHIVE_OPEN_OR_LSOF_FAILED')
   h=s3.head_object(Bucket=row['bucket'],Key=row['key'],IfMatch=row['etag'],ChecksumMode='ENABLED',ExpectedBucketOwner='356764711652')
   if h.get('ETag')!=row['etag'] or h.get('VersionId')!=row.get('version_id'):raise RuntimeError('REMOTE_VERSION_CHANGED')
   if h['ContentLength']!=expected[1] or h.get('ChecksumType')!='FULL_OBJECT' or base64.b64decode(h['ChecksumSHA256'],validate=True).hex()!=expected[0]:raise RuntimeError('REMOTE_FULL_SHA_MISMATCH')
  emit(OUT/'RESTORE-REQUIRED.json',{'status':'RESTORE_EXACT_COMPRESSED_FILES_BEFORE_LOCAL_REUSE','files':rows,'packet_scope_unchanged':True,'full_research_closure_claimed':False})
  emit(OUT/'offload-started.json',{'status':'STARTED_EXACT_TWO_ARCHIVE_CACHE_OFFLOAD','proof_sha256':digest(proof),'files':rows,'protected_hashes':protected_hashes})
  for row in rows:
   p=ROOT/row['local_path']
   if digest(p)!=row['sha256'] or p.stat().st_ino!=row['inode']:raise RuntimeError('LOCAL_CHANGED_BEFORE_UNLINK')
   p.unlink();fd=os.open(p.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
  if any(digest(ROOT/p)!=h for p,h in protected_hashes.items()):raise RuntimeError('PROTECTED_IDENTITY_CHANGED')
  emit(OUT/'offload-done.json',{'status':'TWO_EXACT_COMPRESSED_CACHE_BODIES_OFFLOADED','bytes':sum(x['bytes'] for x in rows),'protected_identities_unchanged':True,'raw_evidence_retained_in_S3':True,'packet_scope_unchanged':True,'lambda_dispatch':False})
 print('TWO_EXACT_COMPRESSED_CACHE_BODIES_OFFLOADED')
if __name__=='__main__':main()
