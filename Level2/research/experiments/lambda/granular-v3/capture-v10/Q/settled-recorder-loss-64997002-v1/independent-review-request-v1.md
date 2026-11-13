You are an independent scientific-capture and engineering reviewer. Use only this supplied material. Do not use tools, read files, mutate state, contact anyone, or dispatch anything. Return concrete blockers and a verdict, not a rubber stamp.

Task: review a proposed EXACT engineering acknowledgement of one settled recorder loss, allowing only separately charged ordinary future attempts within unchanged existing caps. No missing-cell disposition, trace promotion, budget refund, cap extension, lowered completeness criterion, retry of the original attempt, or automatic future recovery is proposed.

Owner context: user delegates routine engineering decisions to the lead and wants full plan completed. Specific earlier off/on Q18 unavailable dispositions were explicitly approved; they do not cover this different cell. Owner says 'No automatic future exceptions'. This case needs its own fresh review; do not reuse prior permissions as authority. Determine whether fresh bounded engineering acknowledgement under the existing generic validator suffices, or whether some concrete change still requires owner approval. Any actual coverage/cap change remains outside this proposal.

Observed exact case: Q3-sf5-m6144-n1-on, attempt64997002-9107-4576-b0a8-19e7821f6c17. Two lifetime charges (one qualifying conditioning and this excluded outcome); cap8, six slots unused. Shared overhead2291/global15584 unchanged. Query/correctness succeeded; producer attempted741175 events, wrote724526, rejected16649. Fixed producer wait100ms. Failure reasons REMOTE_PRODUCER_INCOMPLETE, PRODUCER_BACKPRESSURE_TIMEOUT, EVENT_COUNT_MISMATCH. Qualification trace/archive/cleanup false, benchmark false, collector/platform/identity true; qualification_errors=[TRACE_ARCHIVE_AUDIT_INCOMPLETE], no query failure and no cleanup errors. No OOM/infeasibility inference. Controller automatically stopped before any next dispatch. All19new dispatches settled (18eligible/oneexcluded).

Preservation: raw pair hashes and29local artifact hashes recorded. Read-only full S3 GET/SHA verification is IN PROGRESS for13declared index objects+54trace chunks (127517008 trace bytes). No remote-complete claim yet. Full declared-object preservation proof and exact raw-evidence assessment MUST pass before any acknowledgement is published. Your approval must be conditional on that evidence; flag any additional needed independent checks. No lost event can be reconstructed or imputed.

Below is the existing generic factual-assessment implementation and read-only preservation verifier. Review whether this exact case fits the established policy, whether verifier preserves exclusion/charges, and minimum conditions for a safe bounded acknowledgement. Distinguish engineering advice from authority to change fixed owner requirements. Return JSON-like structured sections: verdict; blockers; required_conditions; permissible_scope; must_not_do.


EXISTING ASSESSOR:
def _recorder_review_assess(dispatch,outcome,request,index,helper,auditor,preservation,raw_evidence):
 objects={'dispatch':dispatch,'outcome':outcome,'request':request,'artifact_index':index,'helper':helper,'auditor':auditor,'preservation':preservation}
 _recorder_review_need(isinstance(raw_evidence,dict) and set(raw_evidence)==set(objects),'RAW_EVIDENCE_SET')
 for key,obj in objects.items():
  _recorder_review_need(type(raw_evidence[key]) is bytes and _recorder_review_digest(_recorder_review_strict_json(raw_evidence[key]))==_recorder_review_digest(obj),'RAW_BINDING:'+key)
 _recorder_review_need(preservation.get('artifact_index_sha256')==hashlib.sha256(raw_evidence['artifact_index']).hexdigest(),'RAW_INDEX_HASH')
 _recorder_review_need(index.get('trace_auditor_receipt',{}).get('sha256')==hashlib.sha256(raw_evidence['auditor']).hexdigest(),'RAW_AUDITOR_HASH')
 _recorder_review_need(outcome.get('observation',{}).get('helper_capture',{}).get('evidence',{}).get('sha256')==hashlib.sha256(raw_evidence['helper']).hexdigest(),'RAW_HELPER_HASH')
 before=_recorder_review_digest(outcome);o=outcome['observation'];q=outcome['qualification'];t=o['trace_index'];aid=outcome['attempt_id']
 _recorder_review_need(dispatch.get('record_type')=='DISPATCH' and outcome.get('record_type')=='OUTCOME','ROW_TYPES')
 _recorder_review_need(all(x.get('attempt_id')==aid for x in [dispatch,request,helper,preservation]),'ATTEMPT_ID')
 _recorder_review_need(all(x.get('block')==outcome['block'] and x.get('cell_id')==outcome['cell_id'] for x in [dispatch,request]),'CELL_BLOCK')
 _recorder_review_need(outcome['block']!='reserve' and request.get('fault_case') is None,'SCOPE')
 prefix=request.get('artifact_prefix')
 _recorder_review_need(isinstance(prefix,str) and not prefix.startswith('/') and PurePosixPath(prefix).as_posix()==prefix and all(part not in ('','.','..') for part in prefix.split('/')) and prefix.endswith('/'+outcome['block']+'/'+outcome['cell_id']+'/'+aid),'ATTEMPT_PREFIX')
 _recorder_review_need(outcome.get('cohort')=='excluded','EXCLUDED_COHORT')
 _recorder_review_need(index['trace_auditor_receipt'].get('path','').endswith('/'+outcome['block']+'/'+outcome['cell_id']+'/'+aid+'/trace-auditor-receipt.json'),'AUDITOR_ATTEMPT_PATH')
 _recorder_review_need(request.get('trace_enabled') is True and t.get('enabled') is True,'TRACE_ENABLED')
 _recorder_review_need(request['expected_identities']['build']==dispatch['deployment_identity']['package_sha256'],'BUILD')
 _recorder_review_need(_recorder_review_digest(o.get('identities'))==_recorder_review_digest(request['expected_identities']) and _recorder_review_digest(o.get('original_identities'))==_recorder_review_digest(request['expected_identities']),'IDENTITY_FIELDS')
 for key in ['query_success','query_correct','correctness_success','identity_complete','platform_join_complete','collector_s3_capture_complete']:
  _recorder_review_need(o.get(key) is True,'OBSERVATION:'+key)
 for key in ['query_correct','identity_complete','platform_join_complete','collector_s3_capture_complete']:
  _recorder_review_need(q.get(key) is True,'QUALIFICATION:'+key)
 for key in ['benchmark_eligible','trace_complete','archive_complete','cleanup_success']:
  _recorder_review_need(o.get(key) is False and q.get(key) is False,'EXCLUSION:'+key)
 _recorder_review_need(o.get('qualification_errors')==q.get('qualification_errors')==['TRACE_ARCHIVE_AUDIT_INCOMPLETE'],'QUALIFICATION_ERRORS')
 _recorder_review_need(o.get('cleanup_errors')==[] and o.get('failure') is None and o.get('controller_terminal_failure') is not True,'OTHER_FAILURE')
 _recorder_review_need(outcome.get('platform',{}).get('join_complete') is True and outcome['platform'].get('request_id')==o.get('request_id')==helper.get('aws_request_id'),'PLATFORM_JOIN')
 _recorder_review_need(t.get('complete') is False and set(t.get('failure_reasons',[]))==_RECORDER_REVIEW_REASONS and len(t['failure_reasons'])==3,'_RECORDER_REVIEW_REASONS')
 for k in ['attempted_events','written_events','rejected_events','configured_producer_wait_ms']:
  _recorder_review_need(type(t.get(k)) is int and 0<=t[k]<2**64,'COUNTER:'+k)
 _recorder_review_need(t['configured_producer_wait_ms']==100,'WAIT')
 _recorder_review_need(t['rejected_events']>0 and t['written_events']>0 and t['attempted_events']==t['written_events']+t['rejected_events'],'COUNTER_BALANCE')
 _recorder_review_need(helper.get('status')=='INCOMPLETE' and helper.get('trace_complete') is False and helper.get('final_workspace_cleanup') is False,'RETAINED_WORKSPACE')
 _recorder_review_need(all(helper.get(k) is True for k in ['archive_complete','resources_complete','declared_resources_complete','worker_prefix_unchanged']),'HELPER_FLAGS')
 for key in ['retention_integrity_audit','resource_identity_audit']:
  _recorder_review_need(helper.get(key,{}).get('complete') is True and helper[key].get('errors')==[],'HELPER_AUDIT:'+key)
 _recorder_review_need(helper['retention_integrity_audit'].get('chunk_count')==len(t['chunks']),'CHUNK_COUNT')
 _recorder_review_need(auditor.get('trace_integrity_status')=='NOT_RUN' and auditor.get('trace_audit') is None,'AUDITOR_STATUS')
 _recorder_review_need(preservation.get('status')=='DECLARED_PARTIAL_EVIDENCE_BYTES_VERIFIED_TRACE_STILL_INCOMPLETE' and preservation.get('trace_complete') is False and preservation.get('benchmark_eligible') is False,'PRESERVATION_STATUS')
 expected={}
 def add(key,sha,size):
  _recorder_review_need(type(size) is int and size>0 and isinstance(key,str) and key.startswith(request['artifact_prefix']+'/'),'OBJECT_IDENTITY')
  _recorder_review_need(not key.startswith('/') and PurePosixPath(key).as_posix()==key and all(part not in ('','.','..') for part in key.split('/')),'OBJECT_PATH')
  _recorder_review_need(isinstance(sha,str) and re.fullmatch('[0-9a-f]{64}',sha) is not None,'OBJECT_HASH')
  _recorder_review_need(key not in expected,'DUPLICATE_DECLARATION');expected[key]=(sha,size)
 for a in index['artifacts']:
  s=a['source'];_recorder_review_need(s.get('bucket',request['artifact_bucket'])==request['artifact_bucket'],'BUCKET');add(s.get('key',s.get('s3_key')),a['sha256'],a['bytes'])
 for ch in t['chunks']:
  _recorder_review_need(type(ch.get('ordinal')) is int and 0<=ch['ordinal']<2048 and ch.get('filename')==f"chunk-{ch['ordinal']:08d}.gtrace",'CHUNK_FILENAME')
  add(request['artifact_prefix']+'/trace/'+ch['filename'],ch['sha256'],ch['bytes'])
 actual={}
 for obj in preservation['objects']:
  key=obj['key'];_recorder_review_need(key not in actual,'DUPLICATE_PROOF');_recorder_review_need(obj.get('verification')=='DOWNLOADED_FULL_OBJECT_SHA256' and obj.get('bucket')==request['artifact_bucket'],'GET_PROOF');actual[key]=(obj['sha256'],obj['bytes'])
 _recorder_review_need(expected==actual,'OBJECT_INVENTORY')
 _recorder_review_need(type(preservation.get('total_bytes')) is int and preservation['total_bytes']==sum(size for sha,size in actual.values()),'PROOF_TOTAL_BYTES')
 _recorder_review_need(type(preservation.get('trace_chunks')) is int and preservation['trace_chunks']==len(t['chunks']),'PROOF_TRACE_CHUNKS')
 _recorder_review_need(_recorder_review_digest(outcome)==before,'OUTCOME_MUTATED')
 return {'status':'ELIGIBLE_FOR_EXPLICIT_REVIEW_ONLY','attempt_id':aid,'raw_evidence_sha256':{key:hashlib.sha256(raw).hexdigest() for key,raw in raw_evidence.items()},'canonical_outcome_sha256':before,'hash_convention':'Dispatch/outcome raw JSON record bytes excluding line delimiter; other evidence complete raw file bytes. Canonical hashes explicitly labelled separately.','trace_complete':False,'benchmark_eligible':False,'dispatch_authorized':False,'caps_changed':False}

PRESERVATION VERIFIER:
"""Independently verify saved partial evidence; never declares trace complete."""
import json,hashlib,concurrent.futures,datetime,sys
from pathlib import Path
import boto3
from botocore.config import Config
OUT=Path(__file__).resolve().parent;CAP=OUT.parents[1];AID='64997002-9107-4576-b0a8-19e7821f6c17';now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
(OUT/'archive-check-started.json').write_text(json.dumps({'started_utc':now(),'attempt_id':AID,'operation':'Exact read-only S3 GETs; no Lambda invocation, trace promotion, retry or ledger mutation'},indent=2)+'\n')
try:
 row=next(json.loads(l) for l in (CAP/'evidence/raw/overhead.jsonl').open() if json.loads(l).get('record_type')=='OUTCOME' and json.loads(l).get('attempt_id')==AID)
 base=(CAP/row['artifact_index_path']).parent;req=json.loads((base/'request.json').read_text());ix=json.loads((base/'artifact-index.json').read_text());obs=row['observation'];assert obs['trace_complete'] is False and obs['query_success'] is True
 expected={}
 def add(key,sha,size):
  assert key.startswith(req['artifact_prefix']+'/') and type(size) is int and 0<size<=16*1024*1024
  assert len(sha)==64 and all(x in '0123456789abcdef' for x in sha)
  if key in expected:assert expected[key]==(sha,size)
  expected[key]=(sha,size)
 for a in ix['artifacts']:
  s=a['source'];add(s.get('key',s.get('s3_key')),a['sha256'],a['bytes'])
 for ch in obs['trace_index']['chunks']:add(req['artifact_prefix']+'/trace/'+ch['filename'],ch['sha256'],ch['bytes'])
 session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1');cfg=Config(connect_timeout=8,read_timeout=30,retries={'max_attempts':2},s3={'addressing_style':'path'});identity=session.client('sts',config=cfg).get_caller_identity();assert identity['Account']=='356764711652';s3=session.client('s3',config=cfg)
 def verify(item):
  key,(expected_sha,expected_bytes)=item;resp=s3.get_object(Bucket=req['artifact_bucket'],Key=key);body=resp['Body'];h=hashlib.sha256();size=0
  try:
   while chunk:=body.read(1024*1024):
    size+=len(chunk);assert size<=expected_bytes;h.update(chunk)
  finally:body.close()
  assert size==expected_bytes and h.hexdigest()==expected_sha
  return {'key':key,'bucket':req['artifact_bucket'],'bytes':size,'sha256':h.hexdigest(),'verification':'DOWNLOADED_FULL_OBJECT_SHA256','version_id':resp.get('VersionId')}
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:proofs=list(pool.map(verify,sorted(expected.items())))
 result={'status':'DECLARED_PARTIAL_EVIDENCE_BYTES_VERIFIED_TRACE_STILL_INCOMPLETE','finished_utc':now(),'attempt_id':AID,'objects':proofs,'total_bytes':sum(x['bytes'] for x in proofs),'trace_chunks':len(obs['trace_index']['chunks']),'trace_complete':False,'benchmark_eligible':False,'query_invoked':False,'artifact_index_sha256':hashlib.sha256((base/'artifact-index.json').read_bytes()).hexdigest(),'limits':['Only declared partial artifacts are verified; lost events cannot be recovered.','GET hashes prove current object bytes; unversioned objects require verification again on future restoration.','This is preservation proof, not campaign admission or permission to retry.']}
except Exception as e:result={'status':'FAILED','finished_utc':now(),'attempt_id':AID,'exception_type':type(e).__name__,'error':str(e),'query_invoked':False}
(OUT/'archive-check-result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:v for k,v in result.items() if k!='objects'}));sys.exit(0 if result['status'].startswith('DECLARED_') else 1)
