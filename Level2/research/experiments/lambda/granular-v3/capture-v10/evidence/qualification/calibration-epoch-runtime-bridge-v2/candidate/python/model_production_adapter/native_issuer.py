"""Offline issuer from original native evidence; never invokes or fits anything."""
import copy,hashlib,importlib.util,json,sys
from pathlib import Path
try:from . import pipeline as p
except ImportError:import pipeline as p
H=Path(__file__).resolve().parent
AUTHORIZED_READINESS_ATTEMPT='ca3e2071-96fa-4d68-9bf5-aaad24b52b2e'
def native_modules(root):
 root=Path(root);pins=json.loads((H/'issuer-pins.json').read_bytes())
 for relative,sha in pins.items():p.f.need(p.file_sha(root/relative)==sha,'NATIVE_ISSUER_SOURCE_DRIFT')
 sys.path.insert(0,str(root/'python'))
 modules=[]
 for name in ('qualification','archive_auditor_session'):
  path=root/'python'/(name+'.py');spec=importlib.util.spec_from_file_location('_native_issuer_'+name+'_'+p.file_sha(path),path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);modules.append(module)
 return tuple(modules)

def selected_pair(root,ledger_relative,attempt_id,expected_block):
 p.f.need(expected_block in ('discovery','confirmation','confirmation_current','readiness','auxiliary'),'ISSUER_BLOCK_SCOPE');p.f.need(expected_block!='readiness'or attempt_id==AUTHORIZED_READINESS_ATTEMPT,'READINESS_EXACT_SUBJECT_ONLY');path=p.scoped(root,ledger_relative,expected_block in ('confirmation','confirmation_current'));matches=[]
 # Parse only the exact selected subject; hash source bytes for native export binding.
 with path.open('rb')as stream:
  for number,line in enumerate(stream,1):
   if attempt_id.encode()not in line:continue
   value=json.loads(line)
   if value.get('attempt_id')==attempt_id:matches.append((number,line,value))
 dispatches=[x for x in matches if x[2].get('record_type')=='DISPATCH'];outcomes=[x for x in matches if x[2].get('record_type')=='OUTCOME'];p.f.need(len(dispatches)==len(outcomes)==1,'NATIVE_EXACT_DISPATCH_OUTCOME');d,o=dispatches[0],outcomes[0];p.f.need(d[2]['block']==o[2]['block']==expected_block and d[2]['cell_id']==o[2]['cell_id'],'NATIVE_LEDGER_JOIN');return d[2],o[2],{'path':ledger_relative,'sha256':p.file_sha(path),'dispatch_line':d[0],'dispatch_line_sha256':hashlib.sha256(d[1]).hexdigest(),'outcome_line':o[0],'outcome_line_sha256':hashlib.sha256(o[1]).hexdigest()}

def validate_export_subject(record,outcome,ledger_proof):
 obs=outcome['observation'];flags=outcome['qualification'];p.f.need(record['attempt_id']==outcome['attempt_id']and record['cell_id']==outcome['cell_id']and record['block']==outcome['block']and record['cohort']==outcome['cohort'],'NATIVE_EXPORT_SUBJECT');p.f.need(record['source_ledger']==ledger_proof['path']and record['source_sha256']==ledger_proof['sha256'],'NATIVE_EXPORT_LEDGER_BINDING')
 for key in ('feature_snapshots','stages_ns','nodes','spec','identities','outer_stage_names','model_stages_ns','model_outer_stage_names','model_target_boundary','application_completion','application_timing_audit','application_completion_provenance','plan_comparison','plan_parity_status','query_success','correctness_success','dispatch_started_utc_ns','prediction_receipt_sha256'):
  p.f.need(record.get(key)==obs.get(key),'NATIVE_EXPORT_FIELD_'+key)
 for key,value in flags.items():p.f.need(record.get(key)==value,'NATIVE_EXPORT_QUALIFICATION_'+key)
 p.f.need(record.get('request_id')==obs.get('request_id')and record.get('platform')==outcome['platform'],'NATIVE_EXPORT_PLATFORM')

def admitted_terminal(root,receipt,terminal_ref,allow=False):
 ledger_relative='evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/analysis-ledger.jsonl'
 path=p.scoped(root,ledger_relative,allow);selected=[];sid=receipt['session_id']
 with path.open('rb')as stream:
  for number,line in enumerate(stream,1):
   if sid.encode()not in line:continue
   row=json.loads(line)
   if row.get('attempt_id')==sid:selected.append((number,line,row))
 dispatch=[x for x in selected if x[2].get('record_type')=='DISPATCH'];outcomes=[x for x in selected if x[2].get('record_type')in ('OUTCOME','RESOLUTION')]
 p.f.need(len(dispatch)==len(outcomes)==1,'NATIVE_UNIQUE_AUDITOR_TERMINAL_ADMISSION');d,t=dispatch[0],outcomes[0];row=t[2]
 p.f.need(row['record_type']=='OUTCOME'and row.get('session_id')==sid and row.get('terminal_status')in ('COMPLETED','PARTIAL'),'NATIVE_ADMITTED_TERMINAL_STATE')
 p.f.need(row.get('dispatch_sha256')==hashlib.sha256(d[1]).hexdigest()and row.get('package_sha256')==d[2].get('package_sha256')and row.get('published_function_version')==d[2].get('published_function_version'),'NATIVE_AUDITOR_TERMINAL_SOURCE')
 p.f.need(terminal_ref['path']==row['evidence_path']and terminal_ref['sha256']==row['evidence_sha256'],'NATIVE_CANONICAL_ADMITTED_TERMINAL')
 terminal=p.document(root,terminal_ref,allow);p.f.need(terminal['session_id']==sid and terminal['terminal_status']==row['terminal_status'],'NATIVE_SESSION_TERMINAL')
 proof={'ledger_path':ledger_relative,'dispatch_line':d[0],'dispatch_line_sha256':hashlib.sha256(d[1]).hexdigest(),'terminal_line':t[0],'terminal_line_sha256':hashlib.sha256(t[1]).hexdigest(),'dispatch':d[2],'terminal_admission':row}
 return terminal,proof

def issue(root,ledger_relative,attempt_id,block,record,source_freeze_ref,job_ref,result_ref,terminal_ref):
 root=Path(root);qualifier,auditor=native_modules(root);dispatch,outcome,ledger=selected_pair(root,ledger_relative,attempt_id,block);allow=block in ('confirmation','confirmation_current');request_path=p.scoped(root,dispatch['request_path'],allow);p.f.need(p.file_sha(request_path)==dispatch['request_sha256'],'NATIVE_REQUEST_FILE');request=json.loads(request_path.read_bytes());base=request_path.parent;obs=outcome['observation'];platform=outcome['platform'];p.f.need(all(request[k]==outcome[k]for k in ('block','cell_id','attempt_id')),'NATIVE_REQUEST_OUTCOME_JOIN');p.f.need(request['campaign_id']==obs.get('campaign_id',obs.get('ids',{}).get('campaign_id')),'NATIVE_CAMPAIGN_JOIN');validate_export_subject(record,outcome,ledger)
 metadata=json.loads((base/'invoke-metadata.json').read_bytes());payload=json.loads((base/'invoke-response.bin').read_bytes());p.f.need(metadata.get('StatusCode')==200 and metadata.get('ExecutedVersion')==dispatch['deployment_identity']['version']and outcome.get('invoke_function_error')is None,'NATIVE_INVOKE_RESPONSE');p.f.need(payload['request_id']==obs['request_id']==platform['request_id']and all(payload[k]==request[k]for k in ('campaign_id','block','cell_id','attempt_id')),'NATIVE_RESPONSE_REQUEST_JOIN');parsed=qualifier.platform_report((base/'platform-tail.log').read_text(),obs['request_id']);p.f.need(parsed==platform and platform['memory_mb']==request['spec']['memory_mb'],'NATIVE_PLATFORM_REPORT_JOIN')
 index_path=p.scoped(root,outcome['artifact_index_path'],allow);index=json.loads(index_path.read_bytes());receipt_ref=index['trace_auditor_receipt'];receipt_path=p.scoped(root,receipt_ref['path'],allow);p.f.need(p.file_sha(receipt_path)==receipt_ref['sha256'],'NATIVE_AUDITOR_RECEIPT_HASH');receipt=json.loads(receipt_path.read_bytes());job=p.document(root,job_ref,allow);result=p.document(root,result_ref,allow)
 for raw,proof in ((job_ref,receipt['session_job_full_get']),(result_ref,receipt['result_full_get'])):p.f.need(raw['sha256']==proof['sha256']and raw['bytes']==proof['bytes'],'ORIGINAL_FULL_GET_SUBJECT')
 manifest=job['manifest'];p.f.need(job['schema_version']==1 and job['mode']==manifest['audit_mode']=='ANALYSIS'and job['session_id']==receipt['session_id']and job['job_number']==receipt['job_number'],'NATIVE_JOB_ANALYSIS_SCOPE');p.f.need(all(manifest[k]==request[k]for k in ('campaign_id','block','cell_id','attempt_id','artifact_prefix'))and manifest['expected_request_id']==obs['request_id']and manifest['expected_source_identities']==request['expected_identities'],'NATIVE_MANIFEST_QUERY_SCOPE');validated=auditor.validate_audit_result(result,receipt['session_id'],receipt['job_number'],manifest,receipt['auditor']);p.f.need(all(validated[k]==receipt[k]for k in ('manifest_sha256','session_id','job_number','audit_request_id','objects','trace_integrity_status','byte_verification_complete','trace_audit'))and validated['trace_integrity_status']=='COMPLETE'and validated['byte_verification_complete']is True,'NATIVE_COMPLETE_JOB_PROOF')
 expected_remote={(x['bucket'],x['key'],x['sha256'],x['bytes'])for x in validated['objects']}
 for item in index['artifacts']:
  local=p.scoped(root,item['path'],allow);p.f.need(local.stat().st_size==item['bytes']and p.file_sha(local)==item['sha256'],'NATIVE_LOCAL_ARTIFACT_BYTES');remote=item['remote_verification'];p.f.need(remote['verification']=='DOWNLOADED_FULL_OBJECT_SHA256'and remote['sha256']==item['sha256']and remote['bytes']==item['bytes'],'NATIVE_LOCAL_REMOTE_BINDING')
 for item in index['remote_only_trace_objects']:
  remote=item['remote_verification'];p.f.need((remote['bucket'],remote['key'],remote['sha256'],remote['bytes'])in expected_remote and remote['verification']=='DOWNLOADED_FULL_OBJECT_SHA256'and item['auditor_session']['session_id']==receipt['session_id']and item['auditor_session']['manifest_sha256']==receipt['manifest_sha256'],'NATIVE_REMOTE_TRACE_PROOF')
 qualification=qualifier.qualify(request,obs,platform,True);p.f.need(qualification==outcome['qualification']and qualification['benchmark_eligible']is True and qualification['qualification_errors']==[],'NATIVE_QUALIFICATION_RECOMPUTE');p.f.need(obs.get('trace_identity_coverage',{}).get('complete')is True and obs.get('helper_capture',{}).get('archive_complete')is True,'NATIVE_POSTRESPONSE_PROOFS');terminal,terminal_admission=admitted_terminal(root,receipt,terminal_ref,allow);p.read_bound(root,source_freeze_ref,allow)
 output={'record_sha256':p.c.digest(record),'request_sha256':dispatch['request_sha256'],'source_freeze_sha256':source_freeze_ref['sha256'],'target_boundary':obs['model_target_boundary'],'archive_index_sha256':p.file_sha(index_path),'flags':{k:record[k]for k in ('query_success','correctness_success','trace_complete','archive_complete','benchmark_eligible')},'native_issuer':{'schema':'NATIVE_QUALIFICATION_SIDECAR_V2','issuer_source_sha256':p.file_sha(H/'native_issuer.py'),'inputs':{'ledger_relative':ledger_relative,'attempt_id':attempt_id,'block':block,'source_freeze_ref':source_freeze_ref,'job_ref':job_ref,'result_ref':result_ref,'terminal_ref':terminal_ref},'subject_block':block,'subject_attempt_id':attempt_id,'source_pins':json.loads((H/'issuer-pins.json').read_bytes()),'ledger':ledger,'native_dispatch_sha256':p.c.digest(dispatch),'native_terminal_sha256':p.c.digest(outcome),'deployment_identity':copy.deepcopy(dispatch['deployment_identity']),'original_qualification_recomputed':True,'full_get_job_and_result_verified':True,'job_trace_status':validated['trace_integrity_status'],'session_terminal_admission':terminal_admission,'session_terminal_status':terminal['terminal_status'],'session_terminal_ref':terminal_ref,'job_ref':job_ref,'result_ref':result_ref,'raw_remote_trace_rehydrated':False,'worker_or_auditor_invocations':0,'readiness_training_allowed':False}}
 return output
