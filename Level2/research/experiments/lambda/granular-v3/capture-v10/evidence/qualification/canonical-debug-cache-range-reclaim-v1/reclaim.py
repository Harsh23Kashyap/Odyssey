"""Reclaim exact debug cache after reviewed complete range-proof and fresh conditional HEAD."""
import json,hashlib,os,sys,shutil,stat,subprocess
from pathlib import Path
import boto3
from botocore.config import Config
ROOT=Path.cwd().resolve();sys.path.insert(0,str(ROOT/'python'))
from actions import campaign_lock
OUT=ROOT/'evidence/qualification/canonical-debug-cache-range-reclaim-v1'
ORIGINAL=ROOT/'evidence/qualification/canonical-debug-cache-preservation-v3'
PROOF=ROOT/'evidence/qualification/canonical-debug-cache-range-proof-v1'
TARGET=ROOT/'target/debug'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def write(name,x):
 with (OUT/name).open('x') as f:json.dump(x,f,indent=2,default=str);f.write('\n');f.flush();os.fsync(f.fileno())
 d=os.open(OUT,os.O_RDONLY)
 try:os.fsync(d)
 finally:os.close(d)
def no_users():
 names={Path(s.strip()).name for s in subprocess.check_output(['ps','-axo','comm='],text=True).splitlines()}
 assert not names.intersection({'cargo','rustc','cargo-lambda','zig'})
 r=subprocess.run(['/usr/sbin/lsof','-t','+D',str(TARGET)],capture_output=True,text=True)
 assert r.returncode==1 and not r.stdout.strip()
with campaign_lock(ROOT):
 review=json.loads((OUT/'root-review.json').read_text())
 assert review['status']=='GO_EXACT_DEBUG_CACHE_RECLAIM'
 assert sha(Path(__file__))==review['reclaimer_sha256']
 for path,h in review['evidence_hashes'].items():assert sha(ROOT/path)==h
 terminal=json.loads((ROOT/review['verification_terminal']).read_text())
 assert terminal['status']=='SUCCEEDED'
 proof=json.loads((PROOF/'remote-proof.json').read_text())
 assert proof['status']=='RANGE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED' and proof['single_full_get'] is False
 i=json.loads((ORIGINAL/'intent.json').read_text());completion=json.loads((ORIGINAL/'complete-intent.json').read_text());put=json.loads((ORIGINAL/'complete-result.json').read_text())
 assert (proof['bytes'],proof['sha256'],proof['bucket'],proof['key'],proof['etag'],proof['version_id'])==(completion['bytes'],completion['sha256'],i['bucket'],i['key'],put['etag'],put.get('version_id'))
 assert str(TARGET)==i['source']['source']
 expected={r['path']:r for r in i['source']['files']}
 assert proof['files']==len(expected) and proof['source_logical_bytes']==i['source']['source_bytes']
 accounting=json.loads((PROOF/'range-accounting.json').read_text())
 assert accounting['status']=='RANGE_GET_OBJECT_COMPLETE_NOT_SINGLE_FULL_GET' and accounting['eof_observed']
 assert accounting['completed_bytes']==proof['bytes'] and accounting['expected_bytes']==proof['bytes']
 assert accounting['completed_range_count']==accounting['range_count']==len(accounting['ranges'])
 position=0
 for r in accounting['ranges']:
  assert r['start']==position and r['end']-r['start']+1==r['bytes'] and r['retry_attempts']==0 and r['request_id']
  position=r['end']+1
 assert position==proof['bytes']
 protected={str(p):sha(p) for p in [ROOT/'Cargo.toml',ROOT/'Cargo.lock',ROOT/'src/bin/remote_trace_session.rs',ROOT/'src/worker_chunk_ipc.rs',ROOT/'src/bin/telemetry_limit_launcher.c']}
 def local_ok():
  assert not TARGET.is_symlink()
  st=TARGET.stat();assert (st.st_dev,st.st_ino)==(i['source']['dev'],i['source']['inode'])
  paths=list(TARGET.rglob('*'));assert not any(p.is_symlink() for p in paths)
  assert {str(p.relative_to(TARGET)) for p in paths if p.is_file()}==set(expected)
  for r in expected.values():
   p=TARGET/r['path'];st=p.stat()
   assert '..' not in Path(r['path']).parts and stat.S_ISREG(st.st_mode)
   assert st.st_size==r['bytes'] and sha(p)==r['sha256']
 no_users();local_ok()
 s=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1');cfg=Config(connect_timeout=10,read_timeout=10,retries={'total_max_attempts':1})
 who=s.client('sts',config=cfg).get_caller_identity();assert who['Account']=='356764711652' and who['Arn'].endswith(':user/harsh')
 args=dict(Bucket=proof['bucket'],Key=proof['key'],ExpectedBucketOwner='356764711652',IfMatch=proof['etag'])
 if proof['version_id'] is not None:args['VersionId']=proof['version_id']
 head=s.client('s3',config=cfg).head_object(**args)
 assert head['ContentLength']==proof['bytes'] and head['ETag']==proof['etag'] and head.get('VersionId')==proof['version_id']
 assert head['ResponseMetadata']['HTTPStatusCode']==200 and head['ResponseMetadata'].get('RetryAttempts',0)==0
 write('fresh-object-identity.json',dict(status='FRESH_HEAD_BOUND_TO_COMPLETE_RANGE_SHA_AND_MEMBER_PROOF',head=head,proof_sha256=sha(PROOF/'remote-proof.json'),fresh_single_full_get=False))
 no_users();local_ok()
 assert all(sha(Path(p))==h for p,h in protected.items())
 write('reclaim-started.json',dict(status='STARTED',path=str(TARGET),files=len(expected),logical_bytes=i['source']['source_bytes'],free_before=shutil.disk_usage(ROOT).free,proof_basis='Complete fresh conditional range read, full compressed SHA/every member verification and unchanged fresh object HEAD',protected_hashes=protected))
 shutil.rmtree(TARGET)
 assert not TARGET.exists() and all(sha(Path(p))==h for p,h in protected.items())
 write('reclaim-done.json',dict(status='EXACT_ARCHIVED_DEBUG_CACHE_RECLAIMED',path=str(TARGET),free_after=shutil.disk_usage(ROOT).free,protected_sources_unchanged=True,single_full_get=False,archive_proof=str(PROOF/'remote-proof.json'),build_admission=False))
 print('EXACT_ARCHIVED_DEBUG_CACHE_RECLAIMED',shutil.disk_usage(ROOT).free)
