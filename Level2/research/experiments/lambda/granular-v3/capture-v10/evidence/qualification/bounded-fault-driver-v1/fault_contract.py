"""Case-specific fault verdicts; ordinary measurement qualification is never rewritten."""
import hashlib,json
CASES=('checksum_mismatch','input_corruption','storage_guard','trace_cap','collector_sink_failure','incorrect_reference','missing_object','reference_hash_mismatch')
PARTIAL={'trace_cap','collector_sink_failure'}
class FaultGuardError(RuntimeError):pass
def need(ok,code):
 if not ok:raise FaultGuardError(code)
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def classify(cell,request,outcome,validate_fault,allowed_errors):
 case=cell['fault_case'];need(case in CASES,'UNKNOWN_FAULT_CASE')
 need(cell['query']=='Q6'and cell['scale_factor']==1 and cell['memory_mb']==10240 and cell['target_partitions']in(1,2),'FAULT_RESOURCE_SCOPE')
 need(request.get('block')==outcome.get('block')=='faults'and outcome.get('record_type')=='OUTCOME','FAULT_BLOCK_SCOPE')
 for key in ('attempt_id','cell_id'):
  need(request.get(key)==outcome.get(key),'FAULT_REQUEST_OUTCOME_IDENTITY')
 need(request.get('cell_id')==cell['cell_id']and request.get('fault_case')==case,'FAULT_CASE_NOT_REQUESTED')
 need(request.get('spec')=={k:cell[k]for k in ('query','scale_factor','memory_mb','target_partitions')},'FAULT_REQUEST_SPEC')
 obs=outcome.get('observation')or{};q=outcome.get('qualification')or{}
 need(obs.get('fault_case')==case,'WORKER_FAULT_CASE_MISSING_OR_WRONG')
 for key in ('attempt_id','cell_id','block','campaign_id'):need(obs.get(key)==request.get(key),'WORKER_FAULT_IDENTITY')
 need(obs.get('spec')==request['spec'],'WORKER_RESOURCE_MISMATCH')
 need(obs.get('original_identities')==request.get('expected_identities'),'WORKER_ORIGINAL_SOURCE_IDENTITY_MISMATCH')
 expected_ids=dict(request.get('expected_identities')or{})
 if case=='reference_hash_mismatch':expected_ids['reference']='0'*64
 need(obs.get('identities')==expected_ids,'WORKER_EFFECTIVE_SOURCE_IDENTITY_MISMATCH')
 need(bool(obs.get('request_id'))and q.get('platform_join_complete')is True and q.get('cleanup_success')is True,'FAULT_PLATFORM_OR_CLEANUP_MISSING')
 need(q.get('benchmark_eligible')is False,'FAULT_MUST_NOT_BE_BENCHMARK')
 errors=q.get('qualification_errors');need(isinstance(errors,list)and set(errors)==set(allowed_errors),'UNEXPECTED_QUALIFICATION_ERRORS')
 calculated=validate_fault(case,obs);stored=outcome.get('fault_validation')or{}
 need(calculated.get('passed')is True and stored==calculated and calculated.get('benchmark_sample')is False,'EXPECTED_FAULT_DID_NOT_MATCH')
 if case=='incorrect_reference':need(obs.get('query_success')is True and obs.get('correctness_success')is False,'INCORRECT_REFERENCE_NOT_REJECTED')
 elif case not in PARTIAL:need(obs.get('query_success')is False,'EARLY_FAILURE_QUERY_SUCCEEDED')
 if case in PARTIAL:need(obs.get('trace_complete')is False,'PARTIAL_TRACE_NOT_OBSERVED')
 return {'classification':'EXPECTED_FAULT_VALIDATED','case':case,'benchmark_sample':False,'query_success':obs.get('query_success'),'correctness_success':obs.get('correctness_success'),'trace_complete':obs.get('trace_complete'),'expected_archive_kind':'DURABLE_PREFIX_BYTES_VERIFIED_TRACE_INCOMPLETE'if case in PARTIAL else'AVAILABLE_EVIDENCE_BYTES_VERIFIED','original_qualification_errors':errors}

def validate_session_wire(sid,dispatch,terminal,assignments,documents,binding,requests,outcomes,audit):
 """Pure supplemental fault scope over full-GET objects, including partial traces."""
 start,end,close=(documents[k]for k in('START','END','CLOSE'))
 need(dispatch.get('block')==terminal.get('block')=='analysis'and terminal.get('session_id')==sid,'ANALYSIS_SCOPE')
 need(dispatch.get('dispatch_kind')=='ARCHIVE_AUDITOR_SESSION'and dispatch.get('charge')=='CONSUMED_NO_REFUND'and dispatch.get('function_arn')==binding['function_arn']and dispatch.get('published_function_version')==str(binding['version'])and dispatch.get('package_sha256')==binding['code_sha256'],'ANALYSIS_DISPATCH_BINDING')
 need(terminal.get('terminal_status')in('COMPLETED','PARTIAL'),'ANALYSIS_NOT_SETTLED')
 need(all(x.get('session_id')==sid for x in(start,end,close)),'SESSION_IDENTITY')
 need(start.get('auditor_code_sha256')==end.get('auditor_code_sha256')==binding['code_sha256']and start.get('session_source_sha256')==end.get('session_source_sha256')==binding['session_runtime_source_sha256'],'SESSION_SOURCE')
 need(start.get('auditor_source_sha256')==dispatch.get('source_manifest_sha256')==binding['source_sha256'],'SESSION_AUDITOR_SOURCE')
 need(end.get('status')=='CLOSED'and end.get('error_code')is None,'SESSION_NOT_CLOSED')
 count=len(assignments);need(1<=count<=64 and[ar.get('job_number')for ar in assignments]==list(range(count)),'SESSION_JOBS')
 need(end.get('next_job_number')==close.get('next_job_number')==count and end.get('jobs_succeeded',-1)+end.get('jobs_failed',-1)==count,'SESSION_COUNTS')
 covered=set();partial=0
 for n,assignment in enumerate(assignments):
  need(assignment.get('session_id')==sid and assignment.get('charge')=='CONSUMED_NO_REFUND','JOB_CHARGE')
  job,result=documents[f'job{n}'],documents[f'result{n}'];m=job.get('manifest')or{};aid=m.get('attempt_id')
  need(job.get('mode')==result.get('mode')=='ANALYSIS'and job.get('session_id')==result.get('session_id')==sid and job.get('job_number')==result.get('job_number')==n,'JOB_WIRE_SCOPE')
  need(aid in requests and aid in outcomes and aid not in covered and assignment.get('attempt_id')==aid,'JOB_QUERY_SET')
  req=requests[aid];obs=outcomes[aid]['observation'];need(req['block']==m.get('block')=='faults'and m.get('audit_mode')=='ANALYSIS','FAULT_MANIFEST_SCOPE')
  need(all(x.get('reserve_integrity_only')is not True for x in(job,result,m)),'RESERVE_FORBIDDEN')
  need(hashlib.sha256(canonical(m)).hexdigest()==assignment.get('manifest_sha256'),'JOB_MANIFEST_HASH')
  need(m.get('expected_request_id')==obs.get('request_id')and m.get('expected_source_identities')==obs.get('identities')and m.get('cell_id')==req['cell_id']and m.get('campaign_id')==req['campaign_id']and m.get('artifact_prefix')==req['artifact_prefix']and m.get('bucket')==req['artifact_bucket']==binding['bucket'],'JOB_QUERY_BINDING')
  need(start.get('audit_request_id')==end.get('audit_request_id')==result.get('audit_request_id')and isinstance(start.get('audit_request_id'),str),'AUDIT_REQUEST_ID')
  proof=audit.validate_audit_result(result,sid,n,m,binding)
  need(proof.get('byte_verification_complete')is True,'AVAILABLE_BYTES_NOT_FULLY_VERIFIED')
  incomplete=req['fault_case']in PARTIAL
  if incomplete:
   need(proof.get('trace_integrity_status')=='INCOMPLETE'and result.get('status')=='VERIFIED_BYTES_TRACE_INCOMPLETE'and isinstance(proof.get('trace_audit'),dict)and proof['trace_audit'].get('complete')is False,'EXPECTED_PARTIAL_TRACE_NOT_PROVEN');partial+=1
  else:need(proof.get('trace_integrity_status')=='COMPLETE'and result.get('status')=='VERIFIED'and isinstance(proof.get('trace_audit'),dict)and proof['trace_audit'].get('complete')is True,'NONRECORDER_FAULT_TRACE_NOT_COMPLETE')
  covered.add(aid)
 need(end.get('jobs_failed')==partial and end.get('jobs_succeeded')==count-partial,'SESSION_PARTIAL_COUNTS')
 need(terminal['terminal_status']==('PARTIAL'if partial else'COMPLETED'),'TERMINAL_PARTIAL_CLASSIFICATION')
 return covered
