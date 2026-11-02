"""Reclaim exact debug cache after S3-native full SHA plus byte-identical member replay."""
import json,hashlib,os,sys,shutil,stat,subprocess,base64
from pathlib import Path
import boto3
from botocore.config import Config
ROOT=Path.cwd().resolve();sys.path.insert(0,str(ROOT/'python'))
from actions import campaign_lock
OUT=ROOT/'evidence/qualification/canonical-debug-cache-native-reclaim-v1'
ORIGINAL=ROOT/'evidence/qualification/canonical-debug-cache-preservation-v3'
PROOF=ROOT/'evidence/qualification/cache-archive-local-regeneration-v2/actual-run-v1'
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
 native_terminal=json.loads((ROOT/review['native_copy_terminal']).read_text())
 assert native_terminal['status']=='SUCCEEDED'
 combined=json.loads((PROOF/'combined-proof.json').read_text())
 assert combined['status']=='NATIVE_S3_FULL_SHA_AND_LOCAL_IDENTICAL_ARCHIVE_MEMBERS_VERIFIED'
 assert combined['single_full_get'] is False and combined['deleted'] is False
 proof=combined['archive'];replay=combined['local_replay']
 assert proof['status']=='S3_NATIVE_COPY_FULL_OBJECT_SHA256_VERIFIED' and proof['checksum_type']=='FULL_OBJECT'
 assert proof['service_computed'] is True and proof['user_metadata_digest'] is False
 assert base64.b64decode(proof['checksum_sha256_base64'],validate=True).hex()==proof['sha256']
 assert replay['status']=='LOCAL_REGENERATION_MATCHED_PINNED_COMPRESSED_ARCHIVE'
 i=json.loads((ORIGINAL/'intent.json').read_text());completion=json.loads((ORIGINAL/'complete-intent.json').read_text())
 assert (proof['bytes'],proof['sha256'])==(completion['bytes'],completion['sha256'])==(replay['bytes'],replay['sha256'])
 assert proof['bucket']==i['bucket'] and proof['key'].startswith('campaigns/lambda-granular-v3-capture-r10/qualification/canonical-debug-cache/native-sha256-v1/')
 copy_intent=json.loads((ROOT/'evidence/qualification/cache-archive-native-checksum-v1/copy-intent.json').read_text())
 assert (proof['bucket'],proof['key'])==(copy_intent['bucket'],copy_intent['destination_key'])
 assert copy_intent['source_key']==i['key'] and (copy_intent['expected_bytes'],copy_intent['expected_sha256'])==(proof['bytes'],proof['sha256'])
 assert str(TARGET)==i['source']['source']
 expected={r['path']:r for r in i['source']['files']}
 assert replay['files']==len(expected)==15426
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
 args=dict(Bucket=proof['bucket'],Key=proof['key'],ExpectedBucketOwner='356764711652',IfMatch=proof['etag'],ChecksumMode='ENABLED')
 if proof['version_id'] is not None:args['VersionId']=proof['version_id']
 head=s.client('s3',config=cfg).head_object(**args)
 assert head['ContentLength']==proof['bytes'] and head['ETag']==proof['etag'] and head.get('VersionId')==proof['version_id']
 assert head['ChecksumType']=='FULL_OBJECT' and base64.b64decode(head['ChecksumSHA256'],validate=True).hex()==proof['sha256']
 assert head['ResponseMetadata']['HTTPStatusCode']==200 and head['ResponseMetadata'].get('RetryAttempts',0)==0
 write('fresh-object-identity.json',dict(status='FRESH_NATIVE_FULL_SHA_BOUND_TO_IDENTICAL_LOCAL_MEMBER_REPLAY',head=head,proof_sha256=sha(PROOF/'combined-proof.json'),fresh_single_full_get=False))
 no_users();local_ok()
 assert all(sha(Path(p))==h for p,h in protected.items())
 write('reclaim-started.json',dict(status='STARTED',path=str(TARGET),files=len(expected),logical_bytes=i['source']['source_bytes'],free_before=shutil.disk_usage(ROOT).free,proof_basis='Fresh service-computed S3 FULL_OBJECT SHA and byte-identical complete local archive/member replay, rechecked with native checksum HEAD',protected_hashes=protected))
 shutil.rmtree(TARGET)
 assert not TARGET.exists() and all(sha(Path(p))==h for p,h in protected.items())
 write('reclaim-done.json',dict(status='EXACT_ARCHIVED_DEBUG_CACHE_RECLAIMED',path=str(TARGET),free_after=shutil.disk_usage(ROOT).free,protected_sources_unchanged=True,single_full_get=False,archive_proof=str(PROOF/'combined-proof.json'),build_admission=False))
 print('EXACT_ARCHIVED_DEBUG_CACHE_RECLAIMED',shutil.disk_usage(ROOT).free)
