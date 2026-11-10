import pathlib,json,hashlib,sys,datetime,collections
import boto3
from botocore.config import Config
Q=pathlib.Path(__file__).resolve().parent;CAP=Q.parents[2]
sys.path.insert(0,str(CAP/'python'));from trace_reader import events
record=json.loads((Q.parent/'outcome.raw.json').read_bytes());index=record['observation']['trace_index']
inventory=json.loads((CAP/record['artifact_index_path']).read_bytes())
refs={x['remote_verification']['sha256']:x['remote_verification'] for x in inventory['remote_only_trace_objects']}
s3=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1').client('s3',config=Config(connect_timeout=5,read_timeout=30,retries={'total_max_attempts':1}))
result={'schema_version':1,'campaign_id':'lambda-granular-v3-capture-r10','attempt_id':record['attempt_id'],'cell_id':record['cell_id'],'chunks':[],'join_build_events':[],'lambda_invocations':0,'whole_trace_reverified':False}
for n in (64,80,96):
 chunk=index['chunks'][n];assert chunk['bytes']<=4194304
 ref=refs[chunk['sha256']];response=s3.get_object(Bucket=ref['bucket'],Key=ref['key'],IfMatch=ref['etag']);raw=response['Body'].read();response['Body'].close()
 assert len(raw)==chunk['bytes'] and hashlib.sha256(raw).hexdigest()==chunk['sha256']
 with (Q/chunk['filename']).open('xb') as f:f.write(raw)
 subset=dict(index,chunks=[chunk]);decoded=list(events(Q,subset));selected=[e for e in decoded if e['boundary'].startswith('join.build.')]
 result['chunks'].append({'chunk':chunk,'remote_reference':ref,'events_decoded':len(decoded),'join_build_events':len(selected)})
 result['join_build_events'].extend(selected)
 if selected:break
result['status']='DIRECT_BUILD_EVENTS_FOUND' if result['join_build_events'] else 'NO_BUILD_EVENTS_IN_BOUNDED_SEARCH'
result['finished_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat()
with (Q/'result.json').open('x') as f:json.dump(result,f,indent=2)
print(result['status'],len(result['join_build_events']))
