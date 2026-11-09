"""Staged pure validator. Assessment is not a receipt or dispatch authorization."""
import hashlib,json,re
from pathlib import PurePosixPath
# Literal worker diagnostics: attempted != written is accounted for by rejected events.
REASONS={'REMOTE_PRODUCER_INCOMPLETE','PRODUCER_BACKPRESSURE_TIMEOUT','EVENT_COUNT_MISMATCH'}
def need(ok,code):
 if not ok:raise ValueError('CAPACITY_REVIEW:'+code)
def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def strict_json(raw):
 def pairs(items):
  obj={}
  for key,value in items:
   need(key not in obj,'DUPLICATE_JSON_KEY');obj[key]=value
  return obj
 return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda value:need(False,'NONFINITE_JSON'))
def assess(dispatch,outcome,request,index,helper,auditor,preservation,raw_evidence):
 objects={'dispatch':dispatch,'outcome':outcome,'request':request,'artifact_index':index,'helper':helper,'auditor':auditor,'preservation':preservation}
 need(isinstance(raw_evidence,dict) and set(raw_evidence)==set(objects),'RAW_EVIDENCE_SET')
 for key,obj in objects.items():
  need(type(raw_evidence[key]) is bytes and digest(strict_json(raw_evidence[key]))==digest(obj),'RAW_BINDING:'+key)
 need(preservation.get('artifact_index_sha256')==hashlib.sha256(raw_evidence['artifact_index']).hexdigest(),'RAW_INDEX_HASH')
 need(index.get('trace_auditor_receipt',{}).get('sha256')==hashlib.sha256(raw_evidence['auditor']).hexdigest(),'RAW_AUDITOR_HASH')
 need(outcome.get('observation',{}).get('helper_capture',{}).get('evidence',{}).get('sha256')==hashlib.sha256(raw_evidence['helper']).hexdigest(),'RAW_HELPER_HASH')
 before=digest(outcome);o=outcome['observation'];q=outcome['qualification'];t=o['trace_index'];aid=outcome['attempt_id']
 need(dispatch.get('record_type')=='DISPATCH' and outcome.get('record_type')=='OUTCOME','ROW_TYPES')
 need(all(x.get('attempt_id')==aid for x in [dispatch,request,helper,preservation]),'ATTEMPT_ID')
 need(all(x.get('block')==outcome['block'] and x.get('cell_id')==outcome['cell_id'] for x in [dispatch,request]),'CELL_BLOCK')
 need(outcome['block']!='reserve' and request.get('fault_case') is None,'SCOPE')
 prefix=request.get('artifact_prefix')
 need(isinstance(prefix,str) and not prefix.startswith('/') and PurePosixPath(prefix).as_posix()==prefix and all(part not in ('','.','..') for part in prefix.split('/')) and prefix.endswith('/'+outcome['block']+'/'+outcome['cell_id']+'/'+aid),'ATTEMPT_PREFIX')
 need(outcome.get('cohort')=='excluded','EXCLUDED_COHORT')
 need(index['trace_auditor_receipt'].get('path','').endswith('/'+outcome['block']+'/'+outcome['cell_id']+'/'+aid+'/trace-auditor-receipt.json'),'AUDITOR_ATTEMPT_PATH')
 need(request.get('trace_enabled') is True and t.get('enabled') is True,'TRACE_ENABLED')
 need(request['expected_identities']['build']==dispatch['deployment_identity']['package_sha256'],'BUILD')
 need(digest(o.get('identities'))==digest(request['expected_identities']) and digest(o.get('original_identities'))==digest(request['expected_identities']),'IDENTITY_FIELDS')
 for key in ['query_success','query_correct','correctness_success','identity_complete','platform_join_complete','collector_s3_capture_complete']:
  need(o.get(key) is True,'OBSERVATION:'+key)
 for key in ['query_correct','identity_complete','platform_join_complete','collector_s3_capture_complete']:
  need(q.get(key) is True,'QUALIFICATION:'+key)
 for key in ['benchmark_eligible','trace_complete','archive_complete','cleanup_success']:
  need(o.get(key) is False and q.get(key) is False,'EXCLUSION:'+key)
 need(o.get('qualification_errors')==q.get('qualification_errors')==['TRACE_ARCHIVE_AUDIT_INCOMPLETE'],'QUALIFICATION_ERRORS')
 need(o.get('cleanup_errors')==[] and o.get('failure') is None and o.get('controller_terminal_failure') is not True,'OTHER_FAILURE')
 need(outcome.get('platform',{}).get('join_complete') is True and outcome['platform'].get('request_id')==o.get('request_id')==helper.get('aws_request_id'),'PLATFORM_JOIN')
 need(t.get('complete') is False and set(t.get('failure_reasons',[]))==REASONS and len(t['failure_reasons'])==3,'REASONS')
 for k in ['attempted_events','written_events','rejected_events','configured_producer_wait_ms']:
  need(type(t.get(k)) is int and 0<=t[k]<2**64,'COUNTER:'+k)
 need(t['configured_producer_wait_ms']==100,'WAIT')
 need(t['rejected_events']>0 and t['written_events']>0 and t['attempted_events']==t['written_events']+t['rejected_events'],'COUNTER_BALANCE')
 need(helper.get('status')=='INCOMPLETE' and helper.get('trace_complete') is False and helper.get('final_workspace_cleanup') is False,'RETAINED_WORKSPACE')
 need(all(helper.get(k) is True for k in ['archive_complete','resources_complete','declared_resources_complete','worker_prefix_unchanged']),'HELPER_FLAGS')
 for key in ['retention_integrity_audit','resource_identity_audit']:
  need(helper.get(key,{}).get('complete') is True and helper[key].get('errors')==[],'HELPER_AUDIT:'+key)
 need(helper['retention_integrity_audit'].get('chunk_count')==len(t['chunks']),'CHUNK_COUNT')
 need(auditor.get('trace_integrity_status')=='NOT_RUN' and auditor.get('trace_audit') is None,'AUDITOR_STATUS')
 need(preservation.get('status')=='DECLARED_PARTIAL_EVIDENCE_BYTES_VERIFIED_TRACE_STILL_INCOMPLETE' and preservation.get('trace_complete') is False and preservation.get('benchmark_eligible') is False,'PRESERVATION_STATUS')
 expected={}
 def add(key,sha,size):
  need(type(size) is int and size>0 and isinstance(key,str) and key.startswith(request['artifact_prefix']+'/'),'OBJECT_IDENTITY')
  need(not key.startswith('/') and PurePosixPath(key).as_posix()==key and all(part not in ('','.','..') for part in key.split('/')),'OBJECT_PATH')
  need(isinstance(sha,str) and re.fullmatch('[0-9a-f]{64}',sha) is not None,'OBJECT_HASH')
  need(key not in expected,'DUPLICATE_DECLARATION');expected[key]=(sha,size)
 for a in index['artifacts']:
  s=a['source'];need(s.get('bucket',request['artifact_bucket'])==request['artifact_bucket'],'BUCKET');add(s.get('key',s.get('s3_key')),a['sha256'],a['bytes'])
 for ch in t['chunks']:
  need(type(ch.get('ordinal')) is int and 0<=ch['ordinal']<2048 and ch.get('filename')==f"chunk-{ch['ordinal']:08d}.gtrace",'CHUNK_FILENAME')
  add(request['artifact_prefix']+'/trace/'+ch['filename'],ch['sha256'],ch['bytes'])
 actual={}
 for obj in preservation['objects']:
  key=obj['key'];need(key not in actual,'DUPLICATE_PROOF');need(obj.get('verification')=='DOWNLOADED_FULL_OBJECT_SHA256' and obj.get('bucket')==request['artifact_bucket'],'GET_PROOF');actual[key]=(obj['sha256'],obj['bytes'])
 need(expected==actual,'OBJECT_INVENTORY')
 need(type(preservation.get('total_bytes')) is int and preservation['total_bytes']==sum(size for sha,size in actual.values()),'PROOF_TOTAL_BYTES')
 need(type(preservation.get('trace_chunks')) is int and preservation['trace_chunks']==len(t['chunks']),'PROOF_TRACE_CHUNKS')
 need(digest(outcome)==before,'OUTCOME_MUTATED')
 return {'status':'ELIGIBLE_FOR_EXPLICIT_REVIEW_ONLY','attempt_id':aid,'raw_evidence_sha256':{key:hashlib.sha256(raw).hexdigest() for key,raw in raw_evidence.items()},'canonical_outcome_sha256':before,'hash_convention':'Dispatch/outcome raw JSON record bytes excluding line delimiter; other evidence complete raw file bytes. Canonical hashes explicitly labelled separately.','trace_complete':False,'benchmark_eligible':False,'dispatch_authorized':False,'caps_changed':False}
