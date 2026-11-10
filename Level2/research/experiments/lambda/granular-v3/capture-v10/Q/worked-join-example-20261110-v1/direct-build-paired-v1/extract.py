import pathlib,json,hashlib,sys,datetime,shutil,collections
import boto3
from botocore.config import Config
Q=pathlib.Path(__file__).resolve().parent;CAP=Q.parents[2];sys.path.insert(0,str(CAP/'python'));from trace_reader import events
record=json.loads((Q.parent/'outcome.raw.json').read_text());idx=record['observation']['trace_index'];inventory=json.loads((CAP/record['artifact_index_path']).read_text())
chunk=idx['chunks'][79];assert chunk['bytes']<=4194304
ref=next(x['remote_verification'] for x in inventory['remote_only_trace_objects'] if x['remote_verification']['sha256']==chunk['sha256'])
s3=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1').client('s3',config=Config(connect_timeout=5,read_timeout=30,retries={'total_max_attempts':1}))
response=s3.get_object(Bucket=ref['bucket'],Key=ref['key'],IfMatch=ref['etag']);raw=response['Body'].read();response['Body'].close();assert len(raw)==chunk['bytes'] and hashlib.sha256(raw).hexdigest()==chunk['sha256']
with (Q/chunk['filename']).open('xb') as f:f.write(raw)
c80=idx['chunks'][80];raw80=(Q.parent/'direct-build-v3'/c80['filename']).read_bytes();assert len(raw80)==c80['bytes'] and hashlib.sha256(raw80).hexdigest()==c80['sha256']
with (Q/c80['filename']).open('xb') as f:f.write(raw80)
subset=dict(idx,chunks=[chunk,c80]);decoded=list(events(Q,subset));selected=[e for e in decoded if e['node_id']==33 and e['boundary'].startswith('join.build.')]
begins={};ends={}
for e in selected:
 if e['kind']==1:
  assert e['span_id'] not in begins;begins[e['span_id']]=e
 elif e['kind']==2:
  assert e['span_id'] not in ends;ends[e['span_id']]=e
pairs=[]
for sid,end in ends.items():
 begin=begins.get(sid)
 if begin is None:continue
 assert end['outcome']==1 and begin['sequence']<end['sequence'] and begin['offset_ns']<=end['offset_ns']
 for key in ('boundary','node_id','partition_id','parent_span_id','task_id'):assert begin[key]==end[key],(sid,key)
 pairs.append({'span_id':sid,'parent_span_id':end['parent_span_id'],'boundary':end['boundary'],'partition_id':end['partition_id'],'task_id':end['task_id'],'begin_sequence':begin['sequence'],'end_sequence':end['sequence'],'begin_offset_ns':begin['offset_ns'],'end_offset_ns':end['offset_ns'],'begin_thread_id':begin['thread_id'],'end_thread_id':end['thread_id'],'elapsed_ns':end['duration_ns'],'thread_cpu_ns':end['thread_cpu_ns']})
roots=[p for p in pairs if p['span_id'] in (130595,130613)];assert len(roots)==2
rows={p:sum(e['value_a'] for e in selected if e['kind']==4 and e['boundary']=='join.build.rows_keys' and e['partition_id']==p) for p in (0,1)}
probe_path=Q.parent/'direct-probe-v1/result.json';probe=json.loads(probe_path.read_text());assert probe['attempt_id']==record['attempt_id'] and probe['node_id']==33 and probe['partition_id']==0
native_rows=next(int(m['value']) for m in probe['native_partition_metrics'] if m['name']=='build_input_rows');assert rows[0]==native_rows==54573
root0=next(p for p in roots if p['partition_id']==0);assert root0['end_offset_ns']<min(e['offset_ns'] for e in probe['events'])
examples=[]
for parent in pairs:
 if parent['boundary']=='join.build.hash_and_insert' and parent['partition_id']==0:
  children=[p for p in pairs if p['parent_span_id']==parent['span_id']]
  if {p['boundary'] for p in children}=={'join.build.evaluate_keys','join.build.hash_keys','join.build.table_insert'}:
   examples=[parent,*sorted(children,key=lambda p:p['begin_sequence'])];break
assert len(examples)==4
r={'schema_version':1,'campaign_id':'lambda-granular-v3-capture-r10','status':'PAIRED_DIRECT_BUILD_AND_EXISTING_PROBE_CONNECTED','finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'attempt_id':record['attempt_id'],'cell_id':record['cell_id'],'node_id':33,'chunks':[chunk,c80],'new_download_reference':ref,'new_download_bytes':len(raw),'local_chunk80_reused_bytes':len(raw80),'decoded_events':len(decoded),'build_events':selected,'paired_build_span_count':len(pairs),'root_build_spans':roots,'build_rows_by_partition':rows,'native_partition0_build_input_rows':native_rows,'example_hash_batch_tree':examples,'existing_probe_ref':{'path':str(probe_path.relative_to(CAP)),'sha256':hashlib.sha256(probe_path.read_bytes()).hexdigest(),'bytes':probe_path.stat().st_size},'existing_probe_root_span_id':probe['root_span_id'],'checks':['Exact full chunk bytes and SHA verified for79 and reused80; trace_reader verified both.','Both node33 build roots have matching successful begin/end records; labels and chronological ordering checked.','All selected paired spans match boundary/node/partition/parent/task; thread changes retained explicitly.','Partition0 build row counters sum to54573, matching native metric.','Partition0 build completion precedes the same invocation/node/partition probe and output example.'],'limitations':['Illustrative overhead invocation only, not discovery or aggregate performance.','Async collect_and_construct includes input collection and waiting; it is not exclusive hash-build CPU.','Build spans here have no thread-CPU value; elapsed durations must not be relabeled CPU.','Nested build/probe/output durations must not be summed or added to native operator metrics.','Native partition build_time and direct async build have different scopes.','Selected chunks reverified only; this does not repeat whole-trace archive verification.'],'cloud_dispatch':False,'reserve_access':False}
with (Q/'trace-index-subset.json').open('x') as f:json.dump(subset,f,indent=2)
with (Q/'result.json').open('x') as f:json.dump(r,f,indent=2)
print(json.dumps({'status':r['status'],'roots':roots,'build_rows':rows,'example':examples}))
