import json,hashlib,sys,datetime,concurrent.futures
from pathlib import Path
import boto3
from botocore.config import Config
cap=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10')
out=cap/'Q/worked-invocation-20261109-v1'; receipt=out/'restore-resumed-started.json'
assert not receipt.exists()
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
aid='da1848c1-6792-4acf-aeaa-b709477920f0'
r=next(json.loads(l) for l in (cap/'evidence/raw/readiness.jsonl').open() if json.loads(l).get('record_type')=='OUTCOME' and json.loads(l).get('attempt_id')==aid)
ix=json.loads((cap/r['artifact_index_path']).read_text());chunks=[a for a in ix['artifacts'] if a.get('source',{}).get('key','').endswith('.gtrace')]
cache=Path('/Users/harshkashyap/.cache/edinburgh-granular-v3/worked-invocation-v1')
receipt.write_text(json.dumps({'started_utc':now(),'operation':'read-only exact S3 GETs; no benchmark invocation','chunks':len(chunks),'max_decoded_bytes':sum(a['bytes'] for a in chunks),'cache':str(cache)},indent=2)+'\n')
try:
 session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1');cfg=Config(connect_timeout=8,read_timeout=30,retries={'max_attempts':2});identity=session.client('sts',config=cfg).get_caller_identity();assert identity['Account']=='356764711652'
 s3=session.client('s3',config=cfg);cache.mkdir(parents=True,exist_ok=True)
 def fetch(a):
  src=a['source'];dest=cache/Path(src['key']).name
  if dest.exists():raw=dest.read_bytes()
  else:
   response=s3.get_object(Bucket=src['bucket'],Key=src['key']);raw=response['Body'].read();response['Body'].close()
  assert len(raw)==a['bytes'] and hashlib.sha256(raw).hexdigest()==a['sha256']
  if not dest.exists():
   with dest.open('xb') as f:f.write(raw)
  return {'filename':dest.name,'bytes':len(raw),'sha256':a['sha256']}
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:proof=list(pool.map(fetch,chunks))
 (cache/'trace-index.json').write_text(json.dumps(r['observation']['trace_index']))
 result={'status':'RESTORED_HASH_VERIFIED','finished_utc':now(),'chunks':proof,'cache':str(cache),'account':identity['Account']}
except Exception as e:result={'status':'FAILED','finished_utc':now(),'exception_type':type(e).__name__,'error':str(e)}
(out/'restore-resumed-result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:v for k,v in result.items() if k!='chunks'}));sys.exit(0 if result['status']=='RESTORED_HASH_VERIFIED' else 1)
