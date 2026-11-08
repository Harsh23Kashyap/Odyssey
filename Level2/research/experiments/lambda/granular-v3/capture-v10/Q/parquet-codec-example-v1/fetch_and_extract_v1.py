import gzip,hashlib,importlib.util,json,os,time,uuid
from pathlib import Path
import boto3
from botocore.config import Config

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'Q/parquet-codec-example-v1'
CANDIDATE=OUT/'candidate.json'
assert hashlib.sha256(CANDIDATE.read_bytes()).hexdigest()=='74b0eef4427e45504d91f5b34249cddfd681485b3e6436907c37cceeb3860389'
c=json.loads(CANDIDATE.read_text()); plan=c['bounded_read_plan']
assert c['attempt_id']=='3772403c-53a1-45b0-a022-eaa56a94a849'
assert plan['profile']=='edinburgh-shyam' and plan['region']=='us-west-1' and plan['account']=='356764711652' and plan['bucket']=='harsh-lambda-full-v1-356764711652'
assert len(c['candidate_chunks'])==2 and sum(x['expected_bytes'] for x in c['candidate_chunks'])==2780992
forecast=ROOT/plan['saved_forecast']['path']; forecast_bytes=forecast.read_bytes()
assert hashlib.sha256(forecast_bytes).hexdigest()==plan['saved_forecast']['sha256']
forecast_data=json.loads(forecast_bytes)
assert forecast_data['rates_usd']['s3_get']==4.4e-7 and forecast_data['rates_usd']['internet_egress_gb_first_tier']==0.09
cost={'source_path':plan['saved_forecast']['path'],'source_sha256':plan['saved_forecast']['sha256'],'request_count':2,'max_bytes':2780992,'request_cost_usd':2*forecast_data['rates_usd']['s3_get'],'egress_cost_usd':2780992/1024**3*forecast_data['rates_usd']['internet_egress_gb_first_tier'],'cost_upper_bound_usd':plan['cost_upper_bound_usd'],'hard_cap_usd':0.01}
assert cost['cost_upper_bound_usd']<cost['hard_cap_usd']
runid=uuid.uuid4().hex; run=OUT/'runs'/runid; payload=run/'payload'; payload.mkdir(parents=True)
def durable(path,obj):
 path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('xb') as f:f.write((json.dumps(obj,sort_keys=True,indent=2)+'\n').encode());f.flush();os.fsync(f.fileno())
 fd=os.open(path.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
durable(run/'cost-forecast.json',cost)
durable(run/'started.json',{'schema_version':1,'status':'STARTED','run_id':runid,'started_utc_ns':time.time_ns(),'attempt_id':c['attempt_id'],'cell_id':c['cell_id'],'profile':plan['profile'],'region':plan['region'],'expected_account':plan['account'],'bucket':plan['bucket'],'max_gets':2,'max_bytes':2780992,'sdk_attempts_per_get':1,'cost_forecast_ref':{'path':str((run/'cost-forecast.json').relative_to(ROOT)),'sha256':hashlib.sha256((run/'cost-forecast.json').read_bytes()).hexdigest()},'candidate_sha256':hashlib.sha256(CANDIDATE.read_bytes()).hexdigest(),'targets':c['candidate_chunks']})

def sha_file(path):
 h=hashlib.sha256(); n=0
 with path.open('rb') as f:
  while data:=f.read(1024*1024):h.update(data);n+=len(data)
 return n,h.hexdigest()

session=boto3.Session(profile_name=plan['profile'],region_name=plan['region'])
s3=session.client('s3',config=Config(retries={'mode':'standard','total_max_attempts':1}))
receipts=[]
for item in c['candidate_chunks']:
 target=payload/f"chunk-{item['ordinal']:08d}.gtrace"; temp=target.with_suffix('.part')
 response=s3.get_object(Bucket=item['bucket'],Key=item['remote_key'],IfMatch=item['etag'],ExpectedBucketOwner=plan['account'])
 h=hashlib.sha256(); size=0
 with temp.open('xb') as f:
  body=response['Body']
  try:
   while size<item['expected_bytes']:
    b=body.read(min(1024*1024,item['expected_bytes']-size))
    if not b:break
    f.write(b);h.update(b);size+=len(b)
   if body.read(1):raise RuntimeError('RESPONSE_EXCEEDS_EXPECTED_SIZE')
  finally:body.close()
  f.flush();os.fsync(f.fileno())
 if size!=item['expected_bytes'] or h.hexdigest()!=item['expected_sha256'] or response.get('ETag')!=item['etag'] or response.get('VersionId') not in (None,item['version_id']):
  raise RuntimeError('FULL_GET_IDENTITY_MISMATCH')
 os.replace(temp,target);fd=os.open(payload,os.O_RDONLY);os.fsync(fd);os.close(fd)
 receipts.append({'key':item['remote_key'],'expected_bytes':item['expected_bytes'],'actual_bytes':size,'expected_sha256':item['expected_sha256'],'actual_sha256':h.hexdigest(),'etag':response.get('ETag'),'version_id':response.get('VersionId'),'request_id':response.get('ResponseMetadata',{}).get('RequestId'),'http_status':response.get('ResponseMetadata',{}).get('HTTPStatusCode'),'sdk_attempts':response.get('ResponseMetadata',{}).get('RetryAttempts',0)+1,'local_path':str(target.relative_to(ROOT))})
durable(run/'get-receipts.json',{'schema_version':1,'status':'BOTH_FULL_GETS_VERIFIED','gets':receipts})

reader_path=ROOT/'python/trace_reader.py'; reader_raw=reader_path.read_bytes()
assert hashlib.sha256(reader_raw).hexdigest()=='8f2bef1fd2d20572a6d5d3e1ece985d55d09e364bad3fc0df4ecf9488e2d3501'
spec=importlib.util.spec_from_file_location('pinned_trace_reader',reader_path);reader=importlib.util.module_from_spec(spec);spec.loader.exec_module(reader)
source_index=json.loads((ROOT/'evidence/attempts/readiness/Q3-sf2-m10240-n1/3772403c-53a1-45b0-a022-eaa56a94a849/trace/trace-index.json').read_text())
selected={**source_index,'chunks':[x for x in source_index['chunks'] if x['ordinal']<2]}
for chunk in selected['chunks']:
 chunk['filename']=f"chunk-{chunk['ordinal']:08d}.gtrace"
sample_dir=run/'assembled';sample_dir.mkdir()
for x in selected['chunks']:
 src=payload/x['filename']; dst=sample_dir/x['filename']; dst.write_bytes(src.read_bytes())
(sample_dir/'trace-index.json').write_text(json.dumps(selected))
events=list(reader.events(sample_dir,selected))
pages={}
for e in events:
 if e['page_id'] is None:continue
 key=(e['file_id'],e['row_group_id'],e['column_id'],e['page_id'])
 r=pages.setdefault(key,{'ids':dict(zip(('file_id','row_group_id','column_id','page_id'),key)),'events':{}})
 name=e['boundary']
 if name in ('parquet.page.reader_ordinal','parquet.page.native_type','parquet.page.offsets','parquet.page.sizes') and e['kind']==4:r['events'][name]={'value_a':e['value_a'],'value_b':e['value_b']}
 elif name=='parquet.codec.bytes' and e['kind']==4:r['events'][name]={'compressed_bytes':e['value_a'],'decompressed_bytes':e['value_b']}
 elif name in ('parquet.codec.decompress','parquet.values.decode') and e['kind']==2:r['events'][name]={'duration_ns':e['duration_ns'],'offset_ns':e['offset_ns']}
chosen=None
for key,r in sorted(pages.items()):
 if all(k in r['events'] for k in ('parquet.page.sizes','parquet.codec.bytes','parquet.codec.decompress')):
  sizes=r['events']['parquet.page.sizes']; codec=r['events']['parquet.codec.bytes']
  if sizes['value_a']==codec['compressed_bytes'] and sizes['value_b']==codec['decompressed_bytes']:
   chosen={'ids':r['ids'],'reader_ordinal':r['events'].get('parquet.page.reader_ordinal'),'native_type':r['events'].get('parquet.page.native_type'),'offsets':r['events'].get('parquet.page.offsets'),'compressed_bytes':sizes['value_a'],'decompressed_bytes':sizes['value_b'],'codec_decompress':r['events']['parquet.codec.decompress'],'values_decode':r['events'].get('parquet.values.decode'),'source_boundaries':['parquet.page.sizes','parquet.codec.bytes','parquet.codec.decompress']};break
if chosen is None:
 result={'schema_version':1,'status':'BOUNDED_CHUNKS_VERIFIED_BUT_NO_COMPLETE_PAGE_CODEC_JOIN','verified_gets':receipts,'reader_sha256':hashlib.sha256(reader_raw).hexdigest(),'events_read':len(events),'page_candidates_observed':len(pages),'max_gets':2}
else:
 result={'schema_version':1,'status':'VERIFIED_REAL_PARQUET_PAGE_CODEC_EXAMPLE','attempt_id':c['attempt_id'],'cell_id':c['cell_id'],'dispatch_identity':c['dispatch_identity'],'sample':chosen,'interpretation':'Byte counts are from the page-size and codec-byte counter boundaries; decompressor duration is the measured codec call. Codec implementation name is not emitted in these per-page records, so no specific codec algorithm is asserted. This is a trace event sample, not per-row or total query time.','remote_receipts':receipts,'trace_reader':{'path':'python/trace_reader.py','sha256':hashlib.sha256(reader_raw).hexdigest(),'events_read':len(events),'selected_ordinals':[0,1]},'source_refs':[{'path':str((ROOT/'evidence/attempts/readiness/Q3-sf2-m10240-n1/3772403c-53a1-45b0-a022-eaa56a94a849/trace/trace-index.json').relative_to(ROOT)),'sha256':hashlib.sha256((ROOT/'evidence/attempts/readiness/Q3-sf2-m10240-n1/3772403c-53a1-45b0-a022-eaa56a94a849/trace/trace-index.json').read_bytes()).hexdigest()}]}
durable(run/'terminal.json',{'schema_version':1,'status':result['status'],'completed_utc_ns':time.time_ns(),'result':result})
(OUT/'candidate-result.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
print(json.dumps({'run_id':runid,'status':result['status'],'events_read':len(events),'page_candidates':len(pages),'result_file':str((OUT/'candidate-result.json').relative_to(ROOT))},sort_keys=True))
