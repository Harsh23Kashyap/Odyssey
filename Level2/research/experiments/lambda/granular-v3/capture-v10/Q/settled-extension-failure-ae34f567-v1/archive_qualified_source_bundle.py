"""Preserve exact qualified controller identities; no Lambda or reserve reads."""
from pathlib import Path
import json,hashlib,tarfile,io,gzip,boto3,sys
from botocore.config import Config
P=Path(__file__).resolve().parent;ROOT=P.parents[1]
def need(ok,msg):
 if not ok:raise ValueError(msg)
need(not sys.flags.optimize,'OPTIMIZED_ARCHIVE_FORBIDDEN')
paths=['evidence/source/freeze.json','evidence/build/manifest.json','python/controller.py','python/q18_n1_crash_recovery.py','python/expected_failure_accounting.py','python/expected_fault_accounting.py','python/campaign.py','tests/test_q18_n1_crash_recovery.py','tests/test_q18_n1_post_recovery_stop.py','evidence/actions/63e7f9f823624cee9f8d1cc358ece37a/terminal.json','evidence/actions/98eef60aa374439588238676de2d1cc2/terminal.json',str((P/'implementation-review-conclusion-v1.json').relative_to(ROOT)),str((P/'recovery-preservation-binding-v1.json').relative_to(ROOT))]
refs=[];rawtar=P/'qualified-source-bundle-v1.tar'
with tarfile.open(rawtar,'x') as tar:
 for rel in paths:
  source=ROOT/rel;need(source.resolve()==source and source.is_file(),'SOURCE_PATH');raw=source.read_bytes();need(len(raw)<=32*1024*1024,'SOURCE_SIZE');refs.append({'path':rel,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()});info=tarfile.TarInfo(rel);info.size=len(raw);info.mtime=0;tar.addfile(info,io.BytesIO(raw))
compressed=P/'qualified-source-bundle-v1.tar.gz'
with rawtar.open('rb') as src,compressed.open('xb') as dst:
 with gzip.GzipFile(filename='',mode='wb',fileobj=dst,mtime=0) as zipped:zipped.write(src.read())
raw=compressed.read_bytes();sha=hashlib.sha256(raw).hexdigest();session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1');cfg=Config(connect_timeout=5,read_timeout=30,retries={'total_max_attempts':1})
need(session.client('sts',config=cfg).get_caller_identity()['Account']=='356764711652','ACCOUNT')
s3=session.client('s3',config=cfg);bucket='harsh-lambda-full-v1-356764711652';key='campaigns/lambda-granular-v3-capture-r10/engineering/settled-extension-failure-ae34f567-v1/'+sha+'/qualified-source-bundle-v1.tar.gz'
s3.put_object(Bucket=bucket,Key=key,Body=raw,IfNoneMatch='*',Metadata={'sha256':sha})
response=s3.get_object(Bucket=bucket,Key=key);body=response['Body']
try:remote=body.read(len(raw)+1)
finally:body.close()
need(len(remote)==len(raw) and hashlib.sha256(remote).hexdigest()==sha,'REMOTE_SHA')
need(hashlib.sha256(gzip.decompress(remote)).hexdigest()==hashlib.sha256(rawtar.read_bytes()).hexdigest(),'DECODE_SHA')
result={'status':'QUALIFIED_SOURCE_BUNDLE_FULL_GET_AND_DECODE_SHA_VERIFIED','bucket':bucket,'key':key,'bytes':len(raw),'sha256':sha,'members':refs,'query_invoked':False,'reserve_accessed':False,'full_campaign_archive_closed':False}
with (P/'qualified-source-remote-preservation-v1.json').open('x') as f:json.dump(result,f,indent=2);f.write('\n')
print(json.dumps({'status':result['status'],'bytes':len(raw),'members':len(refs)}))
