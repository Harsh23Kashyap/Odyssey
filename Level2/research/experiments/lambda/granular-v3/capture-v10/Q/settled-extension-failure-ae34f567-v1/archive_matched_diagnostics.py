from pathlib import Path
import json,hashlib,tarfile,io,boto3
from botocore.config import Config
P=Path(__file__).resolve().parent
names=['q1_matched_pair_diagnostics_v1.py','q3_matched_pair_diagnostics_v1.py','verify_historical_q3_traced_cohort.py','q1-sf10-m10240-n1-matched-diagnostics-v1.json','q3-sf2-m10240-n1-matched-diagnostics-v1.json','q3-sf2-m10240-n1-on-retained-cohort-v1.json','three-matched-configurations-diagnostic-summary-v1.json']
refs=[];bundle=P/'matched-diagnostics-preservation-v1.tar'
with tarfile.open(bundle,'x') as tar:
 for name in names:
  raw=(P/name).read_bytes(); refs.append({'path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()});info=tarfile.TarInfo(name);info.size=len(raw);info.mtime=0;tar.addfile(info,io.BytesIO(raw))
raw=bundle.read_bytes();sha=hashlib.sha256(raw).hexdigest();s=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1');cfg=Config(connect_timeout=5,read_timeout=30,retries={'total_max_attempts':1})
assert s.client('sts',config=cfg).get_caller_identity()['Account']=='356764711652'
s3=s.client('s3',config=cfg);bucket='harsh-lambda-full-v1-356764711652';key='campaigns/lambda-granular-v3-capture-r10/engineering/settled-extension-failure-ae34f567-v1/'+sha+'/matched-diagnostics-preservation-v1.tar'
s3.put_object(Bucket=bucket,Key=key,Body=raw,IfNoneMatch='*',Metadata={'sha256':sha})
r=s3.get_object(Bucket=bucket,Key=key);body=r['Body']
try:remote=body.read(len(raw)+1)
finally:body.close()
assert len(remote)==len(raw) and hashlib.sha256(remote).hexdigest()==sha
out={'status':'SCOPED_MATCHED_DIAGNOSTICS_BUNDLE_FULL_GET_SHA256_VERIFIED','bucket':bucket,'key':key,'bytes':len(raw),'sha256':sha,'members':refs,'query_invoked':False,'reserve_accessed':False,'scope':'Two scoped new matched comparisons and historical tracing-on cohort verification; not full study or campaign archive closure'}
with (P/'matched-diagnostics-remote-preservation-v1.json').open('x') as f:json.dump(out,f,indent=2);f.write('\n')
print(json.dumps({'status':out['status'],'members':len(refs),'bytes':len(raw),'sha256':sha}))
