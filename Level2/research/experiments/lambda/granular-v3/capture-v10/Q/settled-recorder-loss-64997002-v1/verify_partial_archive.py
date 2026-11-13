"""Independently verify saved partial evidence; never declares trace complete."""
import json,hashlib,concurrent.futures,datetime,sys
from pathlib import Path
import boto3
from botocore.config import Config
OUT=Path(__file__).resolve().parent;CAP=OUT.parents[1];AID='64997002-9107-4576-b0a8-19e7821f6c17';now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
(OUT/'archive-check-started.json').write_text(json.dumps({'started_utc':now(),'attempt_id':AID,'operation':'Exact read-only S3 GETs; no Lambda invocation, trace promotion, retry or ledger mutation'},indent=2)+'\n')
try:
 row=next(json.loads(l) for l in (CAP/'evidence/raw/overhead.jsonl').open() if json.loads(l).get('record_type')=='OUTCOME' and json.loads(l).get('attempt_id')==AID)
 base=(CAP/row['artifact_index_path']).parent;req=json.loads((base/'request.json').read_text());ix=json.loads((base/'artifact-index.json').read_text());obs=row['observation'];assert obs['trace_complete'] is False and obs['query_success'] is True
 expected={}
 def add(key,sha,size):
  assert key.startswith(req['artifact_prefix']+'/') and type(size) is int and 0<size<=16*1024*1024
  assert len(sha)==64 and all(x in '0123456789abcdef' for x in sha)
  if key in expected:assert expected[key]==(sha,size)
  expected[key]=(sha,size)
 for a in ix['artifacts']:
  s=a['source'];add(s.get('key',s.get('s3_key')),a['sha256'],a['bytes'])
 for ch in obs['trace_index']['chunks']:add(req['artifact_prefix']+'/trace/'+ch['filename'],ch['sha256'],ch['bytes'])
 session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1');cfg=Config(connect_timeout=8,read_timeout=30,retries={'max_attempts':2},s3={'addressing_style':'path'});identity=session.client('sts',config=cfg).get_caller_identity();assert identity['Account']=='356764711652';s3=session.client('s3',config=cfg)
 def verify(item):
  key,(expected_sha,expected_bytes)=item;resp=s3.get_object(Bucket=req['artifact_bucket'],Key=key);body=resp['Body'];h=hashlib.sha256();size=0
  try:
   while chunk:=body.read(1024*1024):
    size+=len(chunk);assert size<=expected_bytes;h.update(chunk)
  finally:body.close()
  assert size==expected_bytes and h.hexdigest()==expected_sha
  return {'key':key,'bucket':req['artifact_bucket'],'bytes':size,'sha256':h.hexdigest(),'verification':'DOWNLOADED_FULL_OBJECT_SHA256','version_id':resp.get('VersionId')}
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:proofs=list(pool.map(verify,sorted(expected.items())))
 result={'status':'DECLARED_PARTIAL_EVIDENCE_BYTES_VERIFIED_TRACE_STILL_INCOMPLETE','finished_utc':now(),'attempt_id':AID,'objects':proofs,'total_bytes':sum(x['bytes'] for x in proofs),'trace_chunks':len(obs['trace_index']['chunks']),'trace_complete':False,'benchmark_eligible':False,'query_invoked':False,'artifact_index_sha256':hashlib.sha256((base/'artifact-index.json').read_bytes()).hexdigest(),'limits':['Only declared partial artifacts are verified; lost events cannot be recovered.','GET hashes prove current object bytes; unversioned objects require verification again on future restoration.','This is preservation proof, not campaign admission or permission to retry.']}
except Exception as e:result={'status':'FAILED','finished_utc':now(),'attempt_id':AID,'exception_type':type(e).__name__,'error':str(e),'query_invoked':False}
(OUT/'archive-check-result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:v for k,v in result.items() if k!='objects'}));sys.exit(0 if result['status'].startswith('DECLARED_') else 1)
