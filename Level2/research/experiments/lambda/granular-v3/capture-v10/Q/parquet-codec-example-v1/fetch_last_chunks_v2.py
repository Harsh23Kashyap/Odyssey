import hashlib,importlib.util,json,os,time,uuid
from collections import Counter
from pathlib import Path
import boto3
from botocore.config import Config

ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'Q/parquet-codec-example-v1'
base=Path('evidence/attempts/readiness/Q3-sf2-m10240-n1/3772403c-53a1-45b0-a022-eaa56a94a849')
candidate=OUT/'candidate.json'; prior=OUT/'bounded-not-found.json'
assert hashlib.sha256(candidate.read_bytes()).hexdigest()=='74b0eef4427e45504d91f5b34249cddfd681485b3e6436907c37cceeb3860389'
assert hashlib.sha256(prior.read_bytes()).hexdigest()=='59f6fa3ee0c7cbfffa7bb8b462c6b3b24e35a84c61e3e995c00141fac8d4145e'
prior_data=json.loads(prior.read_text()); assert prior_data['verified_get_count']==2 and prior_data['verified_total_bytes']==2780992
candidate_data=json.loads(candidate.read_text()); idx=json.loads((ROOT/base/'trace/trace-index.json').read_text()); art=json.loads((ROOT/base/'artifact-index.json').read_text())
dispatch=None
for line in (ROOT/'evidence/raw/readiness.jsonl').open('rb'):
 if b'3772403c-53a1-45b0-a022-eaa56a94a849' in line:
  d=json.loads(line)
  if d.get('record_type')=='DISPATCH':dispatch=d;break
assert dispatch and dispatch['deployment_identity']['function_name'].startswith('harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75-')
proofs={x['remote_verification']['key']:x['remote_verification'] for x in art['artifacts'] if 'remote_verification' in x}
selected=[x for x in idx['chunks'] if x['ordinal'] in (25,26)]
assert [x['ordinal'] for x in selected]==[25,26]
prefix=f"campaigns/lambda-granular-v3-capture-r10/readiness/Q3-sf2-m10240-n1/3772403c-53a1-45b0-a022-eaa56a94a849/trace/"
targets=[]
for chunk in selected:
 key=prefix+chunk['filename']; proof=proofs[key]
 assert proof['bytes']==chunk['bytes'] and proof['sha256']==chunk['sha256']
 targets.append({'ordinal':chunk['ordinal'],'remote_key':key,'bucket':proof['bucket'],'expected_bytes':proof['bytes'],'expected_sha256':proof['sha256'],'etag':proof['etag'],'version_id':proof['version_id'],'events':chunk['events'],'first_sequence':chunk['first_sequence'],'last_sequence':chunk['last_sequence']})
assert targets[0]['expected_sha256']=='459f84d2b8c71df8b077ae91e7e1e3ec628bf7a23859446e911e32fd8be428c2' and targets[0]['expected_bytes']==4194264 and targets[0]['etag']=='"61c4ed7532125877fa9242a60cc52d75"'
assert targets[1]['expected_sha256']=='c121e91921b99c9eeb2e4d699c034bd68171bf9e4b9b7590263f71edb3afbc78' and targets[1]['expected_bytes']==2007992 and targets[1]['etag']=='"708f473893f544527a7d5b9827918ab6"'
forecast_path=ROOT/'Q/historical-inactive-artifact-preservation-v4/tariff-snapshots-v1/launch-forecast.json'; forecast_bytes=forecast_path.read_bytes(); forecast=json.loads(forecast_bytes)
assert hashlib.sha256(forecast_bytes).hexdigest()=='1e76170ea4ffd6b2c58a467ceed6b3d682c95f71c2da58cd210b31141a2c19c6'
new_bytes=sum(x['expected_bytes'] for x in targets); cumulative_bytes=prior_data['verified_total_bytes']+new_bytes
cost={'saved_forecast_path':str(forecast_path.relative_to(ROOT)),'saved_forecast_sha256':hashlib.sha256(forecast_bytes).hexdigest(),'prior_verified_gets':2,'new_gets':2,'cumulative_gets':4,'prior_verified_bytes':prior_data['verified_total_bytes'],'new_bytes':new_bytes,'cumulative_bytes':cumulative_bytes,'cumulative_byte_cap':16*1024*1024,'request_cost_usd':4*forecast['rates_usd']['s3_get'],'egress_cost_usd':cumulative_bytes/1024**3*forecast['rates_usd']['internet_egress_gb_first_tier'],'cumulative_upper_bound_usd':4*forecast['rates_usd']['s3_get']+cumulative_bytes/1024**3*forecast['rates_usd']['internet_egress_gb_first_tier'],'hard_cost_cap_usd':0.01}
assert cumulative_bytes==8983248 and cumulative_bytes<cost['cumulative_byte_cap'] and cost['cumulative_upper_bound_usd']<0.01
runid=uuid.uuid4().hex; run=OUT/'runs-second-v2'/runid; payload=run/'payload'; payload.mkdir(parents=True)
def durable(path,obj):
 path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('xb') as f:f.write((json.dumps(obj,sort_keys=True,indent=2)+'\n').encode());f.flush();os.fsync(f.fileno())
 fd=os.open(path.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
candidate_record={'schema_version':2,'candidate_id':'last-two-chunks-current-readiness-v2','attempt_id':candidate_data['attempt_id'],'cell_id':candidate_data['cell_id'],'dispatch_identity':dispatch['deployment_identity'],'target_prefix':prefix,'targets':targets,'prior_receipt_sha256':hashlib.sha256(prior.read_bytes()).hexdigest(),'cost_forecast':cost}
durable(run/'candidate-v2.json',candidate_record);durable(run/'cost-forecast-v2.json',cost)
durable(run/'started-v2.json',{'schema_version':2,'status':'STARTED','run_id':runid,'started_utc_ns':time.time_ns(),'profile':'edinburgh-shyam','region':'us-west-1','expected_account':'356764711652','expected_bucket':'harsh-lambda-full-v1-356764711652','max_new_gets':2,'max_new_bytes':6202256,'cumulative_get_cap':6,'cumulative_bytes_cap':16*1024*1024,'sdk_attempts_per_get':1,'candidate_sha256':hashlib.sha256((run/'candidate-v2.json').read_bytes()).hexdigest(),'cost_forecast_sha256':hashlib.sha256((run/'cost-forecast-v2.json').read_bytes()).hexdigest(),'targets':targets})

session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
s3=session.client('s3',config=Config(retries={'mode':'standard','total_max_attempts':1}))
receipts=[]
for item in targets:
 target=payload/f"chunk-{item['ordinal']:08d}.gtrace";temp=target.with_suffix('.part')
 response=s3.get_object(Bucket=item['bucket'],Key=item['remote_key'],IfMatch=item['etag'],ExpectedBucketOwner='356764711652')
 digest=hashlib.sha256(); size=0
 with temp.open('xb') as f:
  body=response['Body']
  try:
   while size<item['expected_bytes']:
    block=body.read(min(1024*1024,item['expected_bytes']-size))
    if not block:break
    f.write(block);digest.update(block);size+=len(block)
   if body.read(1):raise RuntimeError('RESPONSE_EXCEEDS_EXPECTED_SIZE')
  finally:body.close()
  f.flush();os.fsync(f.fileno())
 if size!=item['expected_bytes'] or digest.hexdigest()!=item['expected_sha256'] or response.get('ETag')!=item['etag'] or response.get('VersionId') not in (None,item['version_id']):raise RuntimeError('FULL_GET_IDENTITY_MISMATCH')
 os.replace(temp,target);fd=os.open(payload,os.O_RDONLY);os.fsync(fd);os.close(fd)
 receipts.append({'key':item['remote_key'],'bytes':size,'sha256':digest.hexdigest(),'etag':response.get('ETag'),'version_id':response.get('VersionId'),'http_status':response.get('ResponseMetadata',{}).get('HTTPStatusCode'),'request_id':response.get('ResponseMetadata',{}).get('RequestId'),'sdk_attempts':response.get('ResponseMetadata',{}).get('RetryAttempts',0)+1,'local_path':str(target.relative_to(ROOT))})
durable(run/'get-receipts-v2.json',{'schema_version':2,'status':'BOTH_FULL_GETS_VERIFIED','gets':receipts})

reader_path=ROOT/'python/trace_reader.py';reader_raw=reader_path.read_bytes();assert hashlib.sha256(reader_raw).hexdigest()=='8f2bef1fd2d20572a6d5d3e1ece985d55d09e364bad3fc0df4ecf9488e2d3501'
spec=importlib.util.spec_from_file_location('pinned_trace_reader',reader_path);reader=importlib.util.module_from_spec(spec);spec.loader.exec_module(reader)
assembled=run/'assembled';assembled.mkdir();subset={**idx,'chunks':selected}
for chunk in selected:(assembled/chunk['filename']).write_bytes((payload/chunk['filename']).read_bytes())
(assembled/'trace-index.json').write_text(json.dumps(subset))
events=list(reader.events(assembled,subset));counts=Counter(e['boundary'] for e in events)
event_names=sorted(k for k in counts if any(t in k.lower() for t in ('codec','decompress','decode','page')))
pages={}
for e in events:
 if e['page_id'] is None:continue
 key=(e['file_id'],e['row_group_id'],e['column_id'],e['page_id']);r=pages.setdefault(key,{'identity':dict(zip(('file_id','row_group_id','column_id','page_id'),key)),'boundaries':{}});name=e['boundary']
 if name in ('parquet.page.reader_ordinal','parquet.page.native_type','parquet.page.offsets','parquet.page.sizes') and e['kind']==4:r['boundaries'][name]={'value_a':e['value_a'],'value_b':e['value_b']}
 elif name=='parquet.codec.bytes' and e['kind']==4:r['boundaries'][name]={'compressed_bytes':e['value_a'],'decompressed_bytes':e['value_b']}
 elif name in ('parquet.codec.decompress','parquet.values.decode','parquet.page.decode_setup') and e['kind']==2:r['boundaries'][name]={'duration_ns':e['duration_ns'],'offset_ns':e['offset_ns']}
found=[]
for _,r in sorted(pages.items()):
 b=r['boundaries']
 if all(n in b for n in ('parquet.page.sizes','parquet.codec.bytes','parquet.codec.decompress')):
  s=b['parquet.page.sizes'];cbytes=b['parquet.codec.bytes']
  if s['value_a']==cbytes['compressed_bytes'] and s['value_b']==cbytes['decompressed_bytes']:
   found.append({'identity':r['identity'],'reader_ordinal':b.get('parquet.page.reader_ordinal'),'native_type':b.get('parquet.page.native_type'),'offsets':b.get('parquet.page.offsets'),'compressed_bytes':s['value_a'],'decompressed_bytes':s['value_b'],'decompress_duration_ns':b['parquet.codec.decompress']['duration_ns'],'values_decode':b.get('parquet.values.decode')})
   break
result={'schema_version':2,'status':'VERIFIED_REAL_PARQUET_PAGE_CODEC_EXAMPLE' if found else 'BOUNDED_NOT_FOUND_NO_COMPLETE_PAGE_CODEC_JOIN','attempt_id':candidate_data['attempt_id'],'cell_id':candidate_data['cell_id'],'dispatch_identity':dispatch['deployment_identity'],'selected_ordinals':[25,26],'decoded_events':len(events),'boundary_counts':{k:v for k,v in counts.items() if k in event_names},'codec_page_event_names':event_names,'page_candidate_count':len(pages),'sample':found[0] if found else None,'sample_units':{'compressed_bytes':'bytes','decompressed_bytes':'bytes','decompress_duration_ns':'ns'},'interpretation':'Page sizes and codec bytes are counters tied to the trace page identity. Decompress duration is an elapsed span; it is not OS CPU or whole-query wall. Codec algorithm name is not asserted unless directly represented by an event. IDs are existing trace identities, not inferred.','get_receipts':receipts,'reader_sha256':hashlib.sha256(reader_raw).hexdigest(),'cost_forecast':cost,'operation_refs':{'candidate':str((run/'candidate-v2.json').relative_to(ROOT)),'started':str((run/'started-v2.json').relative_to(ROOT)),'forecast':str((run/'cost-forecast-v2.json').relative_to(ROOT)),'get_receipts':str((run/'get-receipts-v2.json').relative_to(ROOT))},'run_id':runid}
durable(run/'terminal-v2.json',{'schema_version':2,'status':result['status'],'completed_utc_ns':time.time_ns(),'result':result})
(OUT/'candidate-result-v2.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
print(json.dumps({'run_id':runid,'status':result['status'],'events':len(events),'codec_page_event_names':event_names,'matched_sample':bool(found)},sort_keys=True))
