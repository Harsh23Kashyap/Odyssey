"""Readiness-only current Lambda walkthrough; local pinned artifacts and trace only."""
import hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
ATTEMPT='da1848c1-6792-4acf-aeaa-b709477920f0'
BASE='evidence/attempts/readiness/Q3-sf2-m10240-n1/'+ATTEMPT
INDEX='evidence/deployment/generations/551bea9dfff1b32bdbfe7fe1531cb9009a4797bcb40563885949c106c588a4b0/e2a178a23c76b881cfd607a17c5a8d742ef9e7222ff8b79c5bbd5b83d15e0cfb/index.json'
def sha(raw):return hashlib.sha256(raw).hexdigest()
def need(v,c):
 if not v:raise ValueError(c)
def read(rel,cap=32*1024**2):
 p=ROOT/rel;need(not any(x.is_symlink()for x in(p,*p.parents))and p.is_file()and p.stat().st_size<=cap,'BOUNDED_REGULAR_LOCAL_INPUT_REQUIRED:'+rel);return p.read_bytes()
def reference(rel):b=read(rel);return {'path':rel,'bytes':len(b),'sha256':sha(b)}
def build():
 sys.path.insert(0,str(ROOT/'python'));import trace_reader
 freeze=json.loads(read('evidence/source/freeze.json'));frozen={x['path']:x for x in freeze['artifacts']}
 pinned=['python/trace_reader.py','vendor/measurement-dictionary.json','vendor/instrumented-hook-catalog.json','config/worker-measurement-catalog.json','crates/granular-trace/src/lib.rs']
 for rel in pinned:need(sha(read(rel))==frozen[rel]['sha256'],'FROZEN_READER_OR_CATALOG_DRIFT:'+rel)
 policy=json.loads(read('python/current_generation_archive_auditor_policy.json'));need(sha(read('python/trace_reader.py'))==policy['parser']['sha256'],'PARSER_POLICY_PIN')
 index=json.loads(read(INDEX));request=json.loads(read(BASE+'/request.json'));timing=json.loads(read(BASE+'/application-timing-join.json'));audit=json.loads(read(BASE+'/trace-audit.json'));artifacts=json.loads(read(BASE+'/artifact-index.json'))
 need(audit['complete']and not audit['errors']and timing['audit']['model_partition_complete'],'ACTUAL_AUDIT_NOT_COMPLETE')
 obsrow=next(x for x in artifacts['artifacts']if x.get('source',{}).get('key','').endswith('/observation.json'));obsraw=read(obsrow['path']);need(sha(obsraw)==obsrow['sha256']and len(obsraw)==obsrow['bytes'],'OBSERVATION_ARTIFACT_PIN');obs=json.loads(obsraw)
 function=next(x for x in index['functions']if x['memory_mb']==10240);need(function['package_sha256']==request['expected_identities']['build']==obs['identities']['build'],'ACTUAL_DEPLOYMENT_PACKAGE_BINDING')
 selected_lines=[];dispatch=None;outcome=None
 for line in read('evidence/raw/readiness.jsonl').splitlines(keepends=True):
  row=json.loads(line)
  if row.get('attempt_id')==ATTEMPT:
   selected_lines.append({'record_type':row['record_type'],'raw_line_sha256':sha(line)})
   if row['record_type']=='DISPATCH':dispatch=row
   if row['record_type']=='OUTCOME':outcome=row
 need(dispatch is not None and outcome is not None,'CURRENT_READINESS_OUTCOME_REQUIRED');need(dispatch['deployment_identity']=={k:function[k]for k in ('function_name','version','package_sha256')},'ACTUAL_FUNCTION_VERSION_BINDING')
 traceindex=json.loads(read(BASE+'/trace/trace-index.json'));chunks=traceindex['chunks'];need(len(chunks)<=128 and sum(x['bytes']for x in chunks)<=256*1024**2 and traceindex['attempted_events']<=1000000,'LOCAL_TRACE_WALKTHROUGH_BOUND')
 selections={};counters=[];targetnames={'parquet.codec.decompress':'codec','join.probe.hash_table_lookup':'join'};seen=0
 for event in trace_reader.events(ROOT/BASE/'trace',traceindex):
  seen+=1;need(seen<=1000000,'EVENT_CAP')
  label=targetnames.get(event['boundary'])
  if label:
   if label not in selections and event['kind']==1:selections[label]={'begin':event}
   elif label in selections and 'end'not in selections[label]and event['kind']==2 and event['span_id']==selections[label]['begin']['span_id']:selections[label]['end']=event
  if event['boundary']in ('parquet.codec.bytes','parquet.page.sizes')and len(counters)<64:counters.append(event)
 need(seen==audit['events']==traceindex['written_events'],'FULL_LOCAL_STREAM_EVENT_COUNT')
 for label,span in selections.items():
  need('end'in span,'SELECTED_SPAN_END_MISSING');span['wall_duration_ns']=span['end']['duration_ns'];span['offset_delta_ns']=span['end']['offset_ns']-span['begin']['offset_ns'];span['offset_and_duration_semantics']='End.duration_ns is SpanGuard start.elapsed; emitted event offset delta includes distinct emission boundaries, so equality is not assumed';span['thread_cpu_ns']=span['end']['thread_cpu_ns'];span['cpu_availability']='MEASURED'if span['thread_cpu_ns']is not None else 'UNAVAILABLE_NOT_ZERO'
 codec=selections.get('codec');page=None
 if codec:
  identitykeys=('file_id','row_group_id','column_id','page_id');identity={k:codec['begin'][k]for k in identitykeys}
  page={'identity':identity,'matching_counters':[x for x in counters if all(x[k]==v for k,v in identity.items())]}
 join=selections.get('join');node=next((x for x in obs['nodes']if join and x['node_id']==join['begin']['node_id']),None)
 refs=[reference(x)for x in pinned+[INDEX,BASE+'/request.json',BASE+'/application-timing-join.json',BASE+'/trace-audit.json',BASE+'/artifact-index.json',BASE+'/trace/trace-index.json',obsrow['path']]]
 result={'schema':'first-current-lambda-readiness-walkthrough-v1','status':'LOCAL_READINESS_SAMPLE_ONLY_NOT_MAIN_CAMPAIGN_RESULT','attempt_id':ATTEMPT,'cell_id':'Q3-sf2-m10240-n1','memory_mb':10240,'function':{k:function[k]for k in ('function_name','version','package_sha256')},'request_id':obs['request_id'],'query_success':obs['query_success'],'correctness_success':obs['correctness_success'],'saved_qualification':outcome.get('qualification'),'direct_model_stages_ns':timing['model_stages_ns'],'stage_boundary':timing['audit'],'observation_legacy_handler_prefix_ns':obs['stages_ns'].get('handler_ns'),'actual_spans':selections,'codec_page':page,'join_node_metrics':None if node is None else {'node_id':node['node_id'],'operator':node['name'],'metrics':node['metrics']},'local_trace_full_stream':{'events':seen,'chunk_count':len(chunks),'raw_bytes':sum(x['bytes']for x in chunks),'all_chunk_raw_sha_bytes_counts_verified_by_pinned_reader':True},'provenance':refs,'selected_ledger_lines':selected_lines,'limitations':['One readiness seed, not discovery/main/confirmation result or model validation.','Nested spans and operator metrics overlap; do not add them to handler wall time.','Emitted begin/end offset difference is not substituted for SpanGuard measured duration.','CPU null remains unavailable; no missing measurement is replaced by zero.','No extrapolation to other configurations or performance claims.'],'aws_called':False,'reserve_accessed':False}
 stages=timing['model_stages_ns'];lines=['# First current Lambda readiness example','',f'Attempt `{ATTEMPT}` ran Q3/SF2, 10,240 MB, N1 on the actual published function/version recorded below. This is one readiness sample, not a main campaign result.','',f"Function `{function['function_name']}:{function['version']}`; query success `{obs['query_success']}`, correctness `{obs['correctness_success']}`.",'','The application-future handler boundary includes the measured finalization suffix. The older observation handler field is the prefix, not the full handler.','', '| Direct stage | Measured milliseconds |','|---|---:|']
 lines += [f'| {k} | {v/1000000:.6f} |'for k,v in stages.items()]
 lines+=['','Stage intervals follow the frozen application timing contract. Do not add the handler total to its components.','']
 for label,span in selections.items():lines += [f"The selected `{span['begin']['boundary']}` span `{span['begin']['span_id']}` lasted **{span['wall_duration_ns']} ns**, with thread CPU `{span['thread_cpu_ns']}` ({span['cpu_availability']}). Node `{span['begin']['node_id']}`, partition `{span['begin']['partition_id']}`, file `{span['begin']['file_id']}`, row group `{span['begin']['row_group_id']}`, column `{span['begin']['column_id']}`, page `{span['begin']['page_id']}`.",'']
 lines+=['The JSON preserves raw begin/end records, page-associated codec/page byte counters, actual join node metrics, input hashes and ledger line hashes. Codec-byte values follow the frozen dictionary: compressed bytes and expected decompressed bytes; page-size counters follow the page header. Missing associated counters remain absent.','',f'The pinned reader streamed all **{seen:,}** events across **{len(chunks)}** local chunks and checked each chunk’s decoded bytes, count and SHA. Saved complete trace/identity audits remain separately referenced.','','No cloud calls, downloads, query dispatch, source/journal edits or reserve access occurred.','']
 return result,'\n'.join(lines)
if __name__=='__main__':
 sys.path.insert(0,str(ROOT/'python'))
 from actions import atomic_create
 result,md=build();here=Path(__file__).resolve().parent;atomic_create(here/'walkthrough.json',(json.dumps(result,indent=2,sort_keys=True)+'\n').encode());atomic_create(here/'walkthrough.md',md.encode());print(json.dumps({'status':result['status'],'events':result['local_trace_full_stream']['events'],'spans':list(result['actual_spans']),'handler_ns':result['direct_model_stages_ns']['handler_ns']}))
