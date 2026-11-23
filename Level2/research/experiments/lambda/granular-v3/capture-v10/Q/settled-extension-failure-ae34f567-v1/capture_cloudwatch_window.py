from pathlib import Path
import json,boto3,hashlib
from botocore.config import Config
P=Path(__file__).resolve().parent
d=json.loads((P/'dispatch-original.json').read_bytes());start=d['dispatch_started_utc_ns']//1000000
client=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1').client('logs',config=Config(connect_timeout=5,read_timeout=30,retries={'total_max_attempts':1}))
args={'logGroupName':'/aws/lambda/'+d['deployment_identity']['function_name'],'startTime':start-60000,'endTime':start+300000,'filterPattern':'"323b76c0-a613-40e5-8bcc-4115e5e8b379"','limit':100}
pages=[];token=None
for i in range(10):
 if token:args['nextToken']=token
 response=client.filter_log_events(**args);pages.append(response)
 nxt=response.get('nextToken')
 if not nxt or nxt==token:break
 token=nxt
else:raise RuntimeError('BOUNDED_PAGINATION_EXHAUSTED')
events=[e for page in pages for e in page.get('events',[])]
result={'status':'REQUEST_SCOPED_CLOUDWATCH_WINDOW_CAPTURED','events':events,'pages':pages,'start_time_ms':start-60000,'end_time_ms':start+300000,'query_invoked':False,'reserve_accessed':False,'nonexecution_inferred':False}
with (P/'cloudwatch-window-events-v2.json').open('x') as f:json.dump(result,f,indent=2);f.write('\n')
print(json.dumps({'status':result['status'],'pages':len(pages),'events':len(events)}))
