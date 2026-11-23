from pathlib import Path
import json,hashlib,boto3
from botocore.config import Config
P=Path(__file__).resolve().parent
cap=P.parents[1]
index=json.loads((P/'preserved-artifact-index.json').read_bytes())
s=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
c=Config(connect_timeout=5,read_timeout=30,retries={'total_max_attempts':1})
assert s.client('sts',config=c).get_caller_identity()['Account']=='356764711652'
s3=s.client('s3',config=c); refs=[]
for a in index['artifacts']:
 src=a['source']; assert '/overhead/Q18-sf10-m1769-n1-off/e39203c5-7d05-4b77-94f1-0f22e2b35446/' in src['key']
 local=cap/a['path']; raw=local.read_bytes(); assert len(raw)==a['bytes'] and hashlib.sha256(raw).hexdigest()==a['sha256']
 r=s3.get_object(Bucket=src['bucket'],Key=src['key'],IfMatch=src['etag']); body=r['Body']
 try: remote=body.read(a['bytes']+1)
 finally: body.close()
 assert len(remote)==a['bytes'] and hashlib.sha256(remote).hexdigest()==a['sha256']
 refs.append({'path':a['path'],'bytes':len(remote),'sha256':a['sha256'],'source':src,'verification':'LOCAL_AND_FULL_CONDITIONAL_GET_SHA256_MATCH'})
out={'status':'DECLARED_CAPTURE_ARTIFACTS_REVERIFIED','artifacts':refs,'trace_complete':False,'query_invoked':False,'reserve_accessed':False,'failure_not_promoted':True}
with (P/'remote-artifact-verification-v1.json').open('x') as f: json.dump(out,f,indent=2);f.write('\n')
print(json.dumps({'status':out['status'],'objects':len(refs)}))
