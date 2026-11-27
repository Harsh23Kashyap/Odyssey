"""Typed excluded provenance. This module never manufactures a successful sample."""
import hashlib,json
from pathlib import Path
try:from . import pipeline as p
except ImportError:import pipeline as p
H=Path(__file__).resolve().parent
OWNER_ATTEMPT='9a538fe3-9ff1-4a94-9c04-08c21a48120c'
OWNER_CELL='Q3-sf1-m3072-n1'
OWNER_SHA='830baab832aa70abf0b31aeef5ec09666b59f23b8e52d5b2d8782ffa271c4ab6'
def issue(root,ledger_ref,attempt_id,record,source_freeze_ref,evidence_refs,owner_ref=None,evidence_mode='NATIVE_CAPTURE'):
 p.f.need(evidence_mode in ('NATIVE_CAPTURE','SYNTHETIC_ONLY'),'EVIDENCE_MODE_ENUM')
 p.f.need(record.get('block')in ('discovery','confirmation','confirmation_current','auxiliary','calibration','readiness'),'EXCLUDED_BLOCK_SCOPE');raw=p.read_bound(root,ledger_ref,record['block']in ('confirmation','confirmation_current'));rows=[]
 for line in raw.splitlines():
  if attempt_id.encode()not in line:continue
  value=json.loads(line)
  if value.get('attempt_id')==attempt_id:rows.append(value)
 dispatch=[r for r in rows if r.get('record_type')=='DISPATCH'];terminal=[r for r in rows if r.get('record_type')in ('OUTCOME','RESOLUTION')];p.f.need(len(dispatch)==len(terminal)==1,'EXCLUDED_EXACT_NATIVE_TERMINAL');d,t=dispatch[0],terminal[0];allow=record['block']in ('confirmation','confirmation_current');request_path=p.scoped(root,d['request_path'],allow);p.f.need(p.file_sha(request_path)==d['request_sha256'],'EXCLUDED_ORIGINAL_REQUEST');request=json.loads(request_path.read_bytes());p.f.need(all(record[k]==d[k]==t[k]==request[k]for k in ('cell_id','attempt_id','block')),'EXCLUDED_SUBJECT_JOIN');p.f.need(all(record.get(key)is None or type(record[key])is bool for key in ('query_success','correctness_success','trace_complete','archive_complete','benchmark_eligible')),'EXCLUDED_BOOLEAN_OR_MISSING_FLAGS');p.f.need(record.get('benchmark_eligible')is False and t.get('qualification',{}).get('benchmark_eligible')is False,'EXCLUDED_NEVER_ELIGIBLE');p.f.need(t.get('attempt_cap_refunded')is not True,'EXCLUDED_NO_CAP_REFUND');obs=t.get('observation',{});qualification=t.get('qualification',{});p.f.need(record.get('query_success')==obs.get('query_success')and record.get('correctness_success')==obs.get('correctness_success'),'EXCLUDED_SUCCESS_FLAGS');p.f.need(record.get('stages_ns',{})==obs.get('stages_ns',{})and record.get('model_stages_ns')==obs.get('model_stages_ns'),'EXCLUDED_RAW_PARTIAL_TIMINGS_CHANGED');p.f.need(record.get('identities')==obs.get('identities')and record.get('spec',{})==obs.get('spec',{}),'EXCLUDED_OBSERVED_IDENTITY_CHANGED')
 for key,value in qualification.items():p.f.need(record.get(key)==value,'EXCLUDED_NATIVE_QUALIFICATION_CHANGED')
 available={};objects={}
 for name,ref in evidence_refs.items():
  if ref is None:available[name]={'availability':'NOT_AVAILABLE'};continue
  
  if evidence_mode=='NATIVE_CAPTURE':
   fixed={'invoke_response':'invoke-response.bin','metadata':'invoke-metadata.json','error_response':'aws-error-response.json','platform':'platform-tail.log','archive_index':'artifact-index.json'}
   if name in fixed:p.f.need(p.scoped(root,ref['path'],allow)==request_path.parent/fixed[name],'EXCLUDED_EVIDENCE_EXACT_ATTEMPT')
  data=p.read_bound(root,ref,allow);available[name]={'availability':'PRESERVED','reference':ref};objects[name]=data
 failure=obs.get('failure');p.f.need(failure is None or isinstance(failure,dict),'EXCLUDED_FAILURE_FIELD_TYPE')
 category=(failure or {}).get('category','EXCLUDED_NATIVE_OUTCOME')
 if t['record_type']=='RESOLUTION':
  p.f.need(t.get('attempt_cap_refunded')is False,'RESOLUTION_CHARGE_PRESERVED')
  if t.get('outcome')=='OWNER_ACCEPTED_TRANSPORT_AMBIGUITY':
   p.f.need(owner_ref is not None,'EXACT_OWNER_DECISION_REQUIRED');owner=p.document(root,owner_ref,allow)
   if evidence_mode=='NATIVE_CAPTURE':p.f.need(attempt_id==OWNER_ATTEMPT and record['cell_id']==OWNER_CELL and record['block']=='calibration'and owner_ref['sha256']==OWNER_SHA,'OWNER_WAIVER_EXACT_ORIGINAL_ONLY')
   else:p.f.need(evidence_mode=='SYNTHETIC_ONLY'and owner.get('policy_scope')=='EXACT_SYNTHETIC_ATTEMPT_ONLY','SYNTHETIC_OWNER_POLICY_LABEL')
   p.f.need(owner.get('attempt_id')==attempt_id and owner.get('cell_id')==record['cell_id']and owner.get('approved_by')=='human_owner'and owner.get('status')=='OWNER_APPROVED_TRANSPORT_AMBIGUITY_CONTINUATION','OWNER_DECISION_SUBJECT');p.f.need(t.get('owner_decision_sha256')==owner_ref['sha256']and t.get('original_attempt_retried')is False and t.get('execution_proven')is False and t.get('nonexecution_proven')is False and t.get('conditioning_reset')is True,'OWNER_RESOLUTION_PRESERVES_UNCERTAINTY');p.f.need(not record.get('stages_ns')and record.get('model_stages_ns')is None and t.get('timing_values')is None,'OWNER_RESOLUTION_NO_TIMING');category='TRANSPORT_AMBIGUITY'
  elif t.get('outcome')=='PROVEN_NONEXECUTION_BEFORE_SEND':
   from presend_resolution import validate
   validate(root,t,d);category='PROVEN_NONEXECUTION_BEFORE_SEND'
  elif t.get('outcome')=='DEFINITE_REJECTION_NO_EXECUTION':
   p.f.need('error_response'in objects,'DEFINITE_REJECTION_RESPONSE_REQUIRED');error=json.loads(objects['error_response']);p.f.need(error.get('Error',{}).get('Code')in ('AccessDeniedException','ResourceNotFoundException','InvalidParameterValueException','TooManyRequestsException')and error.get('ResponseMetadata',{}).get('HTTPStatusCode')in (400,403,404,429),'DEFINITE_REJECTION_NATIVE_RESPONSE');category='DEFINITE_REJECTION_NO_EXECUTION'
  else:raise ValueError('UNKNOWN_NATIVE_RESOLUTION_NOT_A_WAIVER')
 p.read_bound(root,source_freeze_ref,allow);inputs={'ledger_ref':ledger_ref,'attempt_id':attempt_id,'source_freeze_ref':source_freeze_ref,'evidence_refs':evidence_refs,'owner_ref':owner_ref,'evidence_mode':evidence_mode};return {'record_sha256':p.c.digest(record),'request_sha256':d['request_sha256'],'source_freeze_sha256':source_freeze_ref['sha256'],'target_boundary':request.get('application_timing_contract','LEGACY_PREFIX_TIMING'),'archive_index_sha256':evidence_refs['archive_index']['sha256']if evidence_refs.get('archive_index')else None,'flags':{k:record.get(k)for k in ('query_success','correctness_success','trace_complete','archive_complete','benchmark_eligible')},'native_issuer':{'schema':'EXCLUDED_NATIVE_RECORD_V2','native_dispatch_sha256':p.c.digest(d),'native_terminal_sha256':p.c.digest(t),'issuer_source_sha256':p.file_sha(H/'excluded.py'),'inputs':inputs,'category':category,'timing_availability':'EXCLUDED_NO_VALID_MODEL_TARGET','deployment_identity':d.get('deployment_identity'),'deployment_identity_availability':'DISPATCH_EXPECTED_ONLY','expected_execution_identities':request['expected_identities'],'observed_execution_identities':obs.get('identities'),'observed_identity_availability':'MEASURED'if obs.get('identities')else 'NOT_AVAILABLE','evidence':available,'attempt_charged':True,'attempt_cap_refunded':False,'worker_retried_by_issuer':False,'qualification_success_claimed':False,'valid_model_timing_values':None}}
