from pathlib import Path
import io,json,hashlib,tarfile,boto3
from botocore.config import Config
from botocore.exceptions import ClientError
P=Path(__file__).resolve().parent
names=['dispatch-original.json','outcome-original.json','preserved-request.json','preserved-invoke-response.bin','preserved-invoke-metadata.json','preserved-invoke-controller-timing.json','preserved-artifact-index.json','preserved-platform-tail.log','preserved-trace-audit.json','preserved-collector-s3-audit.json','local-preservation-v1.json','remote-artifact-verification-v1.json','assessment-and-preservation-v1.json','two-pool-failures-comparison-v1.json','related-cell-accounting-v1.json','proposed-unavailable-disposition-v1.json','disposition-independent-review-v1.json','controller-terminal-v1.log','overhead-terminal-projection-v1.json']
refs=[];buffer=io.BytesIO()
with tarfile.open(fileobj=buffer,mode='w') as tar:
 for name in names:
  f=P/name
  if f.is_symlink() or not f.is_file():raise ValueError('invalid incident member')
  raw=f.read_bytes();refs.append({'path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()});info=tarfile.TarInfo(name);info.size=len(raw);info.mtime=0;tar.addfile(info,io.BytesIO(raw))
raw=buffer.getvalue();sha=hashlib.sha256(raw).hexdigest();cfg=Config(connect_timeout=5,read_timeout=30,retries={'total_max_attempts':1});session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
if session.client('sts',config=cfg).get_caller_identity()['Account']!='356764711652':raise ValueError('wrong account')
s3=session.client('s3',config=cfg);bucket='harsh-lambda-full-v1-356764711652';key='campaigns/lambda-granular-v3-capture-r10/engineering/settled-engine-memory-e39203c5-v1/'+sha+'/incident-v1.tar'
try:s3.put_object(Bucket=bucket,Key=key,Body=raw,IfNoneMatch='*',Metadata={'sha256':sha})
except ClientError as error:
 if error.response.get('ResponseMetadata',{}).get('HTTPStatusCode')!=412:raise
response=s3.get_object(Bucket=bucket,Key=key);body=response['Body']
try:remote=body.read(len(raw)+1)
finally:body.close()
if len(remote)!=len(raw) or hashlib.sha256(remote).hexdigest()!=sha:raise ValueError('remote mismatch')
result={'status':'INCIDENT_METADATA_BUNDLE_FULL_GET_SHA256_VERIFIED','bucket':bucket,'key':key,'bytes':len(raw),'sha256':sha,'members':refs,'scope':'Stopped failure response, raw ledger pair and original worker object verification references; not full campaign closure','query_invoked':False,'reserve_accessed':False}
out=P/'incident-remote-preservation-v1.json'
with out.open('x') as f:json.dump(result,f,indent=2);f.write('\n')
print(json.dumps({'status':result['status'],'bytes':len(raw),'members':len(refs),'sha256':sha}))
