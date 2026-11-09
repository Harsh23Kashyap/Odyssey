"""Read one restored, hash-verified qualification trace; preserve overlap semantics."""
import json,sys,hashlib
from pathlib import Path
from datetime import datetime,timezone
OUT=Path(__file__).resolve().parent;CAP=OUT.parents[1];sys.path.insert(0,str(CAP/'python'))
from trace_reader import inspect,events
now=lambda:datetime.now(timezone.utc).isoformat()
(OUT/'trace-analysis-started.json').write_text(json.dumps({'started_utc':now(),'scope':'One readiness invocation, no reserve or model data'},indent=2)+'\n')
rest=json.loads((OUT/'restore-resumed-result.json').read_text());assert rest['status']=='RESTORED_HASH_VERIFIED';cache=Path(rest['cache']);audit=inspect(cache);assert audit['complete'],audit
index=json.loads((cache/'trace-index.json').read_text());begins={};sums={};intervals={};counts={};page_bytes={};page_spans={};byte_totals=[0,0];join_sums={}
for e in events(cache,index):
 n=e['boundary']
 if e['kind']==1:begins[e['span_id']]=e
 elif e['kind']==2:
  start=begins.pop(e['span_id']);assert start['boundary']==n;assert e['offset_ns']>=start['offset_ns'];sums[n]=sums.get(n,0)+e['duration_ns'];counts[n]=counts.get(n,0)+1
  if n in ['parquet.codec.decompress','parquet.values.decode','parquet.batch.decode_to_arrow']:
   intervals.setdefault(n,[]).append((start['offset_ns'],e['offset_ns']))
  if n=='parquet.codec.decompress':page_spans.setdefault(e['page_id'],[]).append({'span_id':e['span_id'],'begin_ns':start['offset_ns'],'end_ns':e['offset_ns'],'duration_ns':e['duration_ns'],'file_id':e['file_id'],'row_group_id':e['row_group_id'],'column_id':e['column_id']})
  if n.startswith('join.'):
   key=(e['node_id'],e['partition_id'],n);join_sums[key]=join_sums.get(key,0)+e['duration_ns']
 elif e['kind']==4 and n=='parquet.codec.bytes':
  assert e['page_id'] not in page_bytes;page_bytes[e['page_id']]={'compressed_codec_input_bytes':e['value_a'],'expected_decoded_payload_bytes':e['value_b']};byte_totals[0]+=e['value_a'];byte_totals[1]+=e['value_b']
assert not begins
assert set(page_bytes)==set(page_spans)
def union(v):
 total=0;left=right=None
 for a,b in sorted(v):
  if left is None:left,right=a,b
  elif a>right:total+=right-left;left,right=a,b
  else:right=max(right,b)
 return total+(0 if left is None else right-left)
page=min(page_bytes);example={'page_id':page,**page_bytes[page],'codec_calls':page_spans[page]}
result={'status':'COMPLETE_TRACE_PARSED','finished_utc':now(),'attempt_id':'da1848c1-6792-4acf-aeaa-b709477920f0','integrity_audit':audit,'codec_totals':{'calls':counts['parquet.codec.decompress'],'pages':len(page_bytes),'compressed_codec_input_bytes':byte_totals[0],'expected_decoded_payload_bytes':byte_totals[1]},'timings':{k:{'calls':counts[k],'inclusive_overlapping_duration_sum_ns':sums[k],'interval_union_elapsed_ns':union(v)} for k,v in intervals.items()},'page_example':example,'join_spans':[{'node_id':k[0],'partition_id':k[1],'boundary':k[2],'inclusive_overlapping_duration_sum_ns':v} for k,v in sorted(join_sums.items(),key=lambda x:str(x[0]))],'limits':['Single qualification invocation; not generalization or model validation.','Duration sums overlap across nested and concurrent work; never add them to handler stages.','Interval unions measure elapsed coverage, not CPU time or causal slowdown.','Codec input bytes are page payload, not S3 object-transfer bytes.','Codec algorithm identity has not been resolved by this analysis.']}
(OUT/'trace-analysis-result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:result[k] for k in ['status','codec_totals','timings','page_example']},indent=2))
