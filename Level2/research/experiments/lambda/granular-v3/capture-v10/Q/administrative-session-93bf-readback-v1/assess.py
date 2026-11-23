"""Assess exact nonreserve readback without mutating administrative accounting."""
from pathlib import Path
import json,hashlib
P=Path(__file__).resolve().parent;ROOT=P.parents[1];SID='93bf9536-5889-47b7-bd5b-1a990588c657'
def need(ok,reason):
 if not ok:raise ValueError(reason)
readback=json.loads((P/'readback-result-v1.json').read_bytes());docs={}
for ref in readback['objects']:
 raw=(P/ref['name']).read_bytes();need(len(raw)==ref['bytes'] and hashlib.sha256(raw).hexdigest()==ref['sha256'],'readback changed');docs[ref['name']]=json.loads(raw)
ledger=ROOT/'evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/analysis-ledger.jsonl';session=[]
with ledger.open('rb') as f:
 for raw in f:
  if SID.encode() in raw:
   row=json.loads(raw)
   if row.get('attempt_id')==SID:session.append((row,hashlib.sha256(raw).hexdigest()))
need(len(session)==1 and session[0][0]['record_type']=='DISPATCH','session is no longer exactly unresolved');dispatch=session[0][0]
start=docs['START.json'];end=docs['END.json'];need(start['session_id']==end['session_id']==SID,'session changed')
need(start['auditor_code_sha256']==end['auditor_code_sha256']==dispatch['package_sha256'] and start['auditor_source_sha256']==dispatch['source_manifest_sha256'],'source/package identity changed')
need(start['audit_request_id']==end['audit_request_id'] and start['session_source_sha256']==end['session_source_sha256'],'runtime/request binding changed')
need(end['status']=='EXPIRED_INSUFFICIENT_JOB_HEADROOM' and end['next_job_number']==end['jobs_succeeded']==2 and end['jobs_failed']==0,'END status/counts changed')
registry=[]
with (ROOT/'evidence/qualification/in-region-archive-auditor/job-registry.jsonl').open('rb') as f:
 for raw in f:
  if SID.encode() in raw:
   row=json.loads(raw)
   if row.get('session_id')==SID:registry.append(row)
need(len(registry)==2 and [r['job_number'] for r in registry]==[0,1],'assignment registry changed');jobs=[]
for assigned in registry:
 job=docs['results/job-%08d.json'%assigned['job_number']];audit=job['audit'];attempt=audit['attempt']
 need(job['session_id']==SID and job['audit_request_id']==end['audit_request_id'] and job['job_number']==assigned['job_number'] and job['status']=='VERIFIED' and job['error_code'] is None and job['mode']=='ANALYSIS','job terminal identity changed')
 need(attempt['block']=='overhead' and attempt['attempt_id']==assigned['attempt_id'] and audit['manifest_sha256']==assigned['manifest_sha256'],'job assignment changed')
 need(audit['byte_verification_complete'] is True and audit['expected_object_count']==audit['object_count']==audit['verified_object_count'] and audit['expected_total_bytes']==audit['total_bytes_full_get_verified'] and audit['trace_integrity_status']=='COMPLETE','job proof incomplete')
 need(audit['auditor_code_sha256']==dispatch['package_sha256'] and audit['auditor_source_sha256']==dispatch['source_manifest_sha256'],'job auditor identity changed')
 jobs.append({'job_number':assigned['job_number'],'attempt_id':assigned['attempt_id'],'block':'overhead','manifest_sha256':assigned['manifest_sha256'],'reported_verified_objects':audit['verified_object_count'],'reported_full_get_bytes':audit['total_bytes_full_get_verified']})
result={'status':'BOUND_REMOTE_END_AND_TWO_JOB_PROOFS_VALIDATED_NOT_TERMINALIZED','session_id':SID,'dispatch_raw_sha256':session[0][1],'remote_end_status':end['status'],'jobs':jobs,'reported_verified_objects':sum(j['reported_verified_objects'] for j in jobs),'reported_verified_bytes':sum(j['reported_full_get_bytes'] for j in jobs),'lambda_invoke_response_available':False,'lambda_status_code':None,'lambda_payload_sha256':None,'session_closed_claim':False,'session_charge_preserved':True,'ledger_modified':False,'query_invoked':False,'reserve_accessed':False,'limitation':'Fresh GET verifies four historical session/proof objects, not a new GET of all underlying worker objects. Missing Invoke response remains explicit; no COMPLETED or CLOSED claim.'}
with (P/'assessment-v1.json').open('x') as f:json.dump(result,f,indent=2);f.write('\n')
print(json.dumps(result))
