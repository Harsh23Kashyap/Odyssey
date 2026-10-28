"""Source-conditioned exact fault error policies; never learn acceptable errors from them."""
from pathlib import Path
import hashlib,json,re
CASES=('checksum_mismatch','input_corruption','storage_guard','trace_cap','collector_sink_failure','incorrect_reference','missing_object','reference_hash_mismatch')
PARTIAL={'trace_cap','collector_sink_failure'}
SELECTOR='INDEPENDENT_PARTIAL_IDENTITY_AND_NATIVE_QUERY_V1'
POLICY={case:({'selector':SELECTOR,'query_false_or_identity_complete':[],'query_true_identity_incomplete':['TRACE_IDENTITY_COVERAGE_INVALID']} if case in PARTIAL else ['PROVENANCE_REFERENCE'] if case=='reference_hash_mismatch' else []) for case in CASES}
def need(v,c):
 if not v:raise ValueError(c)
def errors_for(case,observation,auditor_proof=None):
 need(case in CASES,'UNSUPPORTED_FAULT_CASE')
 if case not in PARTIAL:return list(POLICY[case])
 need(type(observation.get('query_success')) is bool,'NATIVE_QUERY_SUCCESS_UNAVAILABLE');need(isinstance(auditor_proof,dict) and auditor_proof.get('byte_verification_complete') is True and auditor_proof.get('trace_integrity_status')=='INCOMPLETE','DELIBERATE_PARTIAL_BYTES_NOT_INDEPENDENTLY_PROVEN')
 audit=auditor_proof.get('trace_audit');need(isinstance(audit,dict) and audit.get('complete') is False,'PARTIAL_AUDIT_UNAVAILABLE');identity=audit.get('identity_coverage');need(isinstance(identity,dict) and type(identity.get('complete')) is bool,'INDEPENDENT_IDENTITY_AUDIT_UNAVAILABLE');need(observation.get('trace_identity_coverage')==identity,'ORIGINAL_IDENTITY_AUDIT_CHANGED')
 return ['TRACE_IDENTITY_COVERAGE_INVALID'] if observation['query_success'] and not identity['complete'] else []
def bytes_from_proof(root,ref):
 root=Path(root).resolve();relative=Path(ref['path']);need(not relative.is_absolute() and '..' not in relative.parts and not any('reserve' in x.lower() for x in relative.parts),'FAULT_PROOF_PATH_SCOPE');path=root
 for name in relative.parts:path=path/name;need(not path.is_symlink(),'FAULT_PROOF_SYMLINK')
 raw=path.read_bytes();need(len(raw)==ref['bytes'] and hashlib.sha256(raw).hexdigest()==ref['sha256'] and ref.get('verification')=='DOWNLOADED_FULL_OBJECT_SHA256','FULL_GET_PROOF_BYTES_CHANGED');value=json.loads(raw);need(isinstance(value,dict),'FAULT_PROOF_NOT_OBJECT');return value

def independent_job_proof(root,request,observation,report,binding,client):
 need(report.get('status')=='FAULT_AVAILABLE_EVIDENCE_FULLGET_VERIFIED' and report.get('query_ids')==[request['attempt_id']],'EXACT_FAULT_ARCHIVE_REPORT_REQUIRED');objects=report.get('objects');need(isinstance(objects,list),'FAULT_ARCHIVE_OBJECT_PROOFS_MISSING');matches=[]
 for ref in objects:
  match=re.fullmatch(r'job(\d+)',ref.get('role',''))
  if match is None:continue
  job=bytes_from_proof(root,ref);manifest=job.get('manifest',{})
  if manifest.get('attempt_id')!=request['attempt_id']:continue
  sid=ref['session_id'];number=int(match[1]);results=[r for r in objects if r.get('session_id')==sid and r.get('role')=='result'+str(number)];need(len(results)==1,'FAULT_RESULT_NOT_UNIQUE');result=bytes_from_proof(root,results[0]);need(job.get('mode')=='ANALYSIS' and manifest.get('audit_mode')=='ANALYSIS' and manifest.get('block')==request.get('block')=='faults' and manifest.get('expected_source_identities')==observation.get('identities') and manifest.get('expected_request_id')==observation.get('request_id'),'FAULT_JOB_SOURCE_BINDING_CHANGED');need(all(manifest.get(k)==request.get(k) for k in ('campaign_id','cell_id','attempt_id','artifact_prefix')),'FAULT_JOB_REQUEST_CHANGED');matches.append(client.validate_audit_result(result,sid,number,manifest,binding))
 need(len(matches)==1,'FAULT_INDEPENDENT_JOB_NOT_UNIQUE');return matches[0]

def classify(case,cell,request,outcome,validate_fault,qualify,base_classify,report,root,binding,client):
 observation=outcome.get('observation') or {};proof=independent_job_proof(root,request,observation,report,binding,client);need(proof.get('byte_verification_complete') is True,'FAULT_BYTES_NOT_FULLY_VERIFIED')
 if case not in PARTIAL:need(proof.get('trace_integrity_status')=='COMPLETE' and isinstance(proof.get('trace_audit'),dict) and proof['trace_audit'].get('complete') is True,'NONRECORDER_FAULT_TRACE_NOT_COMPLETE')
 allowed=errors_for(case,observation,proof)
 # Recompute the pinned original qualification, then its existing controller-only
 # identity suffix. Missing helper/source/archive evidence remains an error.
 q=qualify(request,observation,outcome.get('platform') or {},archive_complete=(outcome.get('qualification') or {}).get('archive_complete'))
 expected=list(q['qualification_errors'])
 if request.get('trace_enabled') and observation.get('query_success') and observation.get('trace_identity_coverage',{}).get('complete') is not True:
  need(proof.get('trace_integrity_status')!='NOT_RUN','AUDIT_NOT_RUN_CANNOT_VALIDATE_FAULT');expected.append('TRACE_IDENTITY_COVERAGE_INVALID')
 need(expected==allowed,'NATIVE_QUALIFICATION_ERRORS_OUTSIDE_SOURCE_PROTOCOL');need((outcome.get('qualification') or {}).get('qualification_errors')==expected,'SAVED_QUALIFICATION_ERRORS_CHANGED')
 verdict=base_classify(cell,request,outcome,validate_fault,allowed);return dict(verdict,error_protocol=SELECTOR,selected_exact_errors=allowed,independent_identity_complete=(proof.get('trace_audit')or{}).get('identity_coverage',{}).get('complete'))
