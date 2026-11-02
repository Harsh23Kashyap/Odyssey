"""Reclaim only exact archived canonical debug outputs after fresh full S3 verification."""
import hashlib,json,os,shutil,stat,subprocess
from pathlib import Path
import boto3
from botocore.config import Config
ROOT=Path.cwd().resolve()
import sys
sys.path.insert(0,str(ROOT/'python'))
from actions import campaign_lock
with campaign_lock(ROOT):
 OUT=ROOT/'evidence/qualification/canonical-debug-cache-preservation-v3'
 TARGET=ROOT/'target/debug'
 def sha(p):
  h=hashlib.sha256()
  with p.open('rb') as f:
   for b in iter(lambda:f.read(1048576),b''):h.update(b)
  return h.hexdigest()
 def write(name,x):
  with (OUT/name).open('x') as f:
   json.dump(x,f,indent=2,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
  directory_fd=os.open(OUT,os.O_RDONLY)
  try:os.fsync(directory_fd)
  finally:os.close(directory_fd)
 stream_intent=json.loads((OUT/'intent.json').read_text())
 intent=stream_intent['source']
 proof=json.loads((OUT/'remote-proof.json').read_text())
 assert proof['status']=='REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED'
 complete_intent=json.loads((OUT/'complete-intent.json').read_text())
 assert (proof['bytes'],proof['sha256'])==(complete_intent['bytes'],complete_intent['sha256'])
 assert (OUT/'complete-result.json').is_file() or (OUT/'complete-uncertainty.json').is_file()
 assert proof['files']==len(intent['files']) and proof['source_logical_bytes']==intent['source_bytes']
 assert proof['bucket']==stream_intent['bucket'] and proof['key']==stream_intent['key']
 assert not TARGET.is_symlink() and str(TARGET)==intent['source']
 st=TARGET.stat();assert (st.st_dev,st.st_ino)==(intent['dev'],intent['inode'])
 protected=[ROOT/'Cargo.toml',ROOT/'Cargo.lock',ROOT/'src/bin/remote_trace_session.rs',ROOT/'src/bin/telemetry_limit_launcher.c',ROOT/'src/worker_chunk_ipc.rs']
 protected_hashes={str(p):sha(p) for p in protected}
 def verify_source():
  paths=list(TARGET.rglob('*'))
  assert all(not p.is_symlink() for p in paths)
  actual={str(p.relative_to(TARGET)) for p in paths if p.is_file()}
  expected={r['path'] for r in intent['files']}
  assert actual==expected
  for r in intent['files']:
   p=TARGET/r['path']
   assert p.is_relative_to(TARGET) and '..' not in Path(r['path']).parts
   assert stat.S_ISREG(p.stat().st_mode)
   assert p.stat().st_size==r['bytes'] and sha(p)==r['sha256']
 def no_users():
  ps=subprocess.check_output(['ps','-axo','comm='],text=True)
  names={Path(s.strip()).name for s in ps.splitlines()}
  assert not names.intersection({'cargo','rustc','cargo-lambda','zig'}),names.intersection({'cargo','rustc','cargo-lambda','zig'})
  check=subprocess.run(['/usr/sbin/lsof','-t','+D',str(TARGET)],capture_output=True,text=True)
  assert check.returncode==1 and not check.stdout.strip(),{'returncode':check.returncode,'pids':check.stdout}
 no_users();verify_source()
 cfg=Config(connect_timeout=10,read_timeout=90,retries={'total_max_attempts':1})
 s=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
 who=s.client('sts',config=cfg).get_caller_identity()
 assert who['Account']=='356764711652' and who['Arn'].endswith(':user/harsh')
 assert proof['bucket']=='harsh-lambda-full-v1-356764711652'
 assert proof['key'].startswith('campaigns/lambda-granular-v3-capture-r10/qualification/canonical-debug-cache/v3/') and proof['key'].endswith('/debug-cache.tar.gz')
 obj=s.client('s3',config=cfg).get_object(Bucket=proof['bucket'],Key=proof['key'],IfMatch=proof['etag'],ExpectedBucketOwner='356764711652')
 assert obj['ContentLength']==proof['bytes']
 h=hashlib.sha256();n=0
 try:
  while b:=obj['Body'].read(1048576):
   n+=len(b);assert n<=proof['bytes'];h.update(b)
 finally:obj['Body'].close()
 assert n==proof['bytes'] and h.hexdigest()==proof['sha256']
 write('reclaim-remote-proof.json',dict(status='FRESH_FULL_BODY_VERIFIED',bytes=n,sha256=h.hexdigest(),request_id=obj['ResponseMetadata'].get('RequestId')))
 no_users();verify_source()
 final_stat=TARGET.stat();assert (final_stat.st_dev,final_stat.st_ino)==(intent['dev'],intent['inode'])
 assert all(sha(Path(p))==h for p,h in protected_hashes.items())
 write('reclaim-started.json',dict(status='STARTED',path=str(TARGET),inode=intent['inode'],files=len(intent['files']),source_logical_bytes=intent['source_bytes'],free_before=shutil.disk_usage(ROOT).free,protected_hashes=protected_hashes))
 shutil.rmtree(TARGET)
 assert not TARGET.exists()
 assert all(sha(Path(p))==h for p,h in protected_hashes.items())
 write('reclaim-done.json',dict(status='EXACT_ARCHIVED_DEBUG_CACHE_RECLAIMED',path=str(TARGET),free_after=shutil.disk_usage(ROOT).free,protected_sources_unchanged=True,remote_proof=str(OUT/'remote-proof.json'),build_admission=False))
 print('EXACT_ARCHIVED_DEBUG_CACHE_RECLAIMED',shutil.disk_usage(ROOT).free)
