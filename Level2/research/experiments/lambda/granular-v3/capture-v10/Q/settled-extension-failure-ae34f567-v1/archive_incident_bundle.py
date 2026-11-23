from pathlib import Path
import json,hashlib,tarfile,io,boto3
from botocore.config import Config
P=Path(__file__).resolve().parent
names=['dispatch-original.json','outcome-original.json','local-preservation-v1.json','preserved-request.json','preserved-invoke-response.bin','preserved-invoke-metadata.json','preserved-invoke-controller-timing.json','preserved-platform-tail.log','preserved-artifact-index.json','original-controller-terminal.log','remote-artifact-verification-v1.json','cloudwatch-window-events-v2.json','cell-accounting-snapshot-v1.json','independent-review-panel.json','recovery-review-prompt.txt']
refs=[];bundle=P/'incident-preservation-v1.tar'
with tarfile.open(bundle,'x') as tar:
 for name in names:
  raw=(P/name).read_bytes(); refs.append({'path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()});info=tarfile.TarInfo(name);info.size=len(raw);info.mtime=0;tar.addfile(info,io.BytesIO(raw))
raw=bundle.read_bytes();sha=hashlib.sha256(raw).hexdigest();s=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1');cfg=Config(connect_timeout=5,read_timeout=30,retries={'total_max_attempts':1})
assert s.client('sts',config=cfg).get_caller_identity()['Account']=='356764711652'
s3=s.client('s3',config=cfg);bucket='harsh-lambda-full-v1-356764711652';key='campaigns/lambda-granular-v3-capture-r10/engineering/settled-extension-failure-ae34f567-v1/'+sha+'/incident-preservation-v1.tar'
s3.put_object(Bucket=bucket,Key=key,Body=raw,IfNoneMatch='*',Metadata={'sha256':sha})
r=s3.get_object(Bucket=bucket,Key=key);body=r['Body']
try:remote=body.read(len(raw)+1)
finally:body.close()
assert len(remote)==len(raw) and hashlib.sha256(remote).hexdigest()==sha
out={'status':'INCIDENT_BUNDLE_FULL_GET_SHA256_VERIFIED','bucket':bucket,'key':key,'bytes':len(raw),'sha256':sha,'members':refs,'query_invoked':False,'reserve_accessed':False,'scope':'Exact settled incident evidence, not full campaign archive closure'}
with (P/'incident-remote-preservation-v1.json').open('x') as f:json.dump(out,f,indent=2);f.write('\n')
print(json.dumps({'status':out['status'],'members':len(refs),'bytes':len(raw),'sha256':sha}))
