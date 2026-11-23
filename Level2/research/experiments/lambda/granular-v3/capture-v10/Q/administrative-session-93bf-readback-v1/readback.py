"""Read four exact known nonreserve session objects; never invokes or terminalizes."""
from pathlib import Path
import json,hashlib,datetime,boto3
from botocore.config import Config
P=Path(__file__).resolve().parent
cfg=Config(connect_timeout=5,read_timeout=30,retries={'total_max_attempts':1});session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
if session.client('sts',config=cfg).get_caller_identity()['Account']!='356764711652':raise ValueError('wrong AWS account')
s3=session.client('s3',config=cfg);bucket='harsh-lambda-full-v1-356764711652';prefix='campaigns/lambda-granular-v3-capture-r10/auditor-sessions/v1/93bf9536-5889-47b7-bd5b-1a990588c657/'
objects=[('START.json','"5880bd760c86dae82f32ebb04fd03950"',441),('END.json','"548e90fda673e679a1c5b1d9decd6238"',410),('results/job-00000000.json','"40de3b87d618a4151778bf30f30d525b"',21809),('results/job-00000001.json','"56207a89183ed26223a79da2f9379598"',22442)]
refs=[]
for name,etag,length in objects:
 r=s3.get_object(Bucket=bucket,Key=prefix+name,IfMatch=etag);body=r['Body']
 try:raw=body.read(length+1)
 finally:body.close()
 if len(raw)!=length or r['ETag']!=etag:raise ValueError('object length/identity changed')
 target=P/name;target.parent.mkdir(parents=True,exist_ok=True)
 with target.open('xb') as f:f.write(raw)
 value=json.loads(raw);refs.append({'name':name,'bucket':bucket,'key':prefix+name,'etag':etag,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'top_level_keys':sorted(value)})
 print(name,sorted(value),hashlib.sha256(raw).hexdigest())
result={'status':'EXACT_NONRESERVE_SESSION_OBJECTS_FULL_GET_VERIFIED','checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'objects':refs,'lambda_invoked':False,'close_written':False,'ledger_modified':False,'terminal_outcome_inferred':False,'reserve_accessed':False}
with (P/'readback-result-v1.json').open('x') as f:json.dump(result,f,indent=2);f.write('\n')
