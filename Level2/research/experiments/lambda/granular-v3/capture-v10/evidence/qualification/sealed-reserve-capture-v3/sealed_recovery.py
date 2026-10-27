"""Fixed-scope reserve session reconciliation: S3/STS only, no Lambda client."""
from pathlib import Path
import hashlib,json,time,uuid

def need(x,c):
 if not x:raise ValueError(c)
def canonical(x):return (json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def sha(x):return hashlib.sha256(x).hexdigest()
def rows(data):return [json.loads(x) for x in data.splitlines() if x]
def explicit_s3(config):
 import boto3
 from botocore.config import Config
 aws=config['aws'];session=boto3.Session(profile_name=aws['profile'],region_name=aws['region']);cfg=Config(connect_timeout=5,read_timeout=10,retries={'total_max_attempts':3,'mode':'standard'})
 need(session.client('sts',config=cfg).get_caller_identity()['Account']==aws['account'],'RECOVERY_ACCOUNT_MISMATCH');return session.client('s3',config=cfg)

def get_json(s3,bucket,key,private,ordinal,proofs,max_bytes=32*1024*1024):
 response=s3.get_object(Bucket=bucket,Key=key);body=response['Body'];raw=bytearray()
 try:
  need(response.get('ResponseMetadata',{}).get('HTTPStatusCode')==200 and 'ContentRange' not in response and 'content-range' not in response.get('ResponseMetadata',{}).get('HTTPHeaders',{}),'SESSION_NOT_FULL_OBJECT_GET')
  for chunk in iter(lambda:body.read(65536),b''):
   raw.extend(chunk);need(len(raw)<=max_bytes,'SESSION_OBJECT_CAP')
 finally:body.close()
 need(type(response.get('ContentLength')) is int and len(raw)==response['ContentLength'],'SESSION_OBJECT_LENGTH')
 value=json.loads(raw);need(isinstance(value,dict),'SESSION_OBJECT_JSON')
 target=private/f'object-{ordinal:04d}.json'
 with target.open('xb') as f:f.write(raw)
 proofs.append({'key_sha256':sha(key.encode()),'sha256':sha(raw),'bytes':len(raw),'version_id':response.get('VersionId'),'etag':response.get('ETag')});return value

def reconcile_session(root,config,proof,private,audit_module,controller,read_integrity,audit,s3=None,terminal_wrapper=None):
 need(proof.get('kind')=='SEALED_SESSION_PROTOCOL_TERMINAL','SESSION_PROOF_KIND');sid=proof['session_id'];need(str(uuid.UUID(sid))==sid,'SESSION_ID_INVALID')
 binding=json.loads((root/'python/archive_auditor_binding.json').read_bytes());need(binding['campaign_id']==config['campaign_id'],'SESSION_CAMPAIGN_BINDING')
 ledger=read_integrity(controller.ARCHIVE_AUDITOR_SESSION_LEDGER);ds=[r for r in rows(ledger) if r.get('record_type')=='DISPATCH' and r.get('attempt_id')==sid];ts=[r for r in rows(ledger) if r.get('record_type') in ('OUTCOME','RESOLUTION') and r.get('attempt_id')==sid];need(len(ds)==1 and not ts,'SESSION_NOT_EXACT_PENDING')
 dispatch=ds[0]
 expected={'record_type':'DISPATCH','schema_version':1,'block':'analysis','campaign_id':config['campaign_id'],'dispatch_kind':'ARCHIVE_AUDITOR_SESSION','function_arn':binding['function_arn'],'published_function_version':str(binding['version']),'package_sha256':binding['code_sha256'],'source_manifest_sha256':binding['source_sha256'],'charge':'CONSUMED_NO_REFUND','global_attempt_ceiling':15584}
 need(all(dispatch.get(k)==v for k,v in expected.items()),'SESSION_DISPATCH_IDENTITY_CHANGED')
 guard_raw=read_integrity(proof['dispatch_guard_path']);need(sha(guard_raw)==proof['dispatch_guard_sha256'],'SEALED_DISPATCH_GUARD_CHANGED');guards=[r for r in rows(guard_raw) if r.get('session_id')==sid];need(len(guards)==1 and guards[0].get('mode')=='INTEGRITY_ONLY' and guards[0].get('sealed_mode') is True and guards[0].get('dispatch_row_sha256')==sha(canonical(dispatch)),'SEALED_DISPATCH_GUARD_MISSING_OR_CHANGED')
 registry=rows(read_integrity(controller.ARCHIVE_AUDITOR_JOB_REGISTRY));budget=rows(read_integrity(controller.ARCHIVE_AUDITOR_JOB_LEDGER));jobs=sorted((r for r in registry if r.get('session_id')==sid),key=lambda r:r['job_number']);charged=sorted((r for r in budget if r.get('session_id')==sid),key=lambda r:r['job_number'])
 need(jobs==charged and [r['job_number'] for r in jobs]==list(range(len(jobs))) and len(jobs)<=64,'SESSION_JOB_CHARGES_CHANGED')
 expected=proof['jobs'];need(len(expected)==len(jobs) and [r['attempt_id'] for r in jobs]==[r['attempt_id'] for r in expected],'SESSION_JOB_PROOF_SCOPE')
 for row,wanted in zip(jobs,expected):need(row['manifest_sha256']==wanted['manifest_sha256'],'SESSION_JOB_MANIFEST_CHANGED')
 worker=rows(read_integrity('evidence/sealed-reserve/reserve.jsonl'));worker_dispatch={r['attempt_id']:r for r in worker if r.get('record_type')=='DISPATCH'}
 s3=s3 or explicit_s3(config);bucket=binding['bucket'];prefix=binding['session_prefix'].rstrip('/')+'/'+sid;proofs=[]
 def get(suffix):return get_json(s3,bucket,prefix+suffix,private,len(proofs),proofs)
 start=get('/START.json');need(start.get('session_id')==sid and start.get('schema_version')==1 and start.get('auditor_code_sha256')==binding['code_sha256'] and start.get('auditor_source_sha256')==binding['source_sha256'] and start.get('session_source_sha256')==binding['session_runtime_source_sha256'] and start.get('max_jobs')==64,'START_BINDING_CHANGED');audit_id=start.get('audit_request_id');need(isinstance(audit_id,str) and audit_id,'START_AUDIT_REQUEST_MISSING')
 complete=partial=0
 for assignment,wanted in zip(jobs,expected):
  number=assignment['job_number'];job=get(f'/jobs/job-{number:08d}.json');manifest=job.get('manifest',{});need(job.get('schema_version')==1 and job.get('session_id')==sid and job.get('job_number')==number and job.get('mode')=='INTEGRITY_ONLY' and manifest.get('audit_mode')=='INTEGRITY_ONLY' and manifest.get('block')=='reserve','SESSION_JOB_MODE_CHANGED')
  need(audit_module.sha256_bytes(audit_module.canonical_bytes(manifest))==assignment['manifest_sha256'] and manifest.get('attempt_id')==assignment['attempt_id'],'SESSION_MANIFEST_CHANGED')
  qd=worker_dispatch.get(assignment['attempt_id']);need(qd is not None,'SESSION_QUERY_DISPATCH_MISSING');reqraw=read_integrity(qd['request_path']);need(sha(reqraw)==qd['request_sha256']==wanted['request_sha256'],'SESSION_QUERY_REQUEST_CHANGED');request=json.loads(reqraw)
  obsraw=read_integrity(wanted['observation_path']);need(sha(obsraw)==wanted['observation_sha256'],'SESSION_QUERY_OBSERVATION_CHANGED');observation=json.loads(obsraw)
  for key in ('campaign_id','block','cell_id','attempt_id'):need(manifest.get(key)==request.get(key),'SESSION_QUERY_IDENTITY_CHANGED')
  scope=config['aws']['artifact_prefix'].rstrip('/')+'/sealed-reserve/'+request['cell_id']+'/'+request['attempt_id'];need(request.get('artifact_prefix')==manifest.get('artifact_prefix')==scope and manifest.get('bucket')==request.get('artifact_bucket')==bucket and observation.get('request_id')==manifest.get('expected_request_id') and observation.get('identities')==manifest.get('expected_source_identities'),'SESSION_QUERY_SCOPE_CHANGED')
  result=get(f'/results/job-{number:08d}.json');need(result.get('audit_request_id')==audit_id,'SESSION_AUDIT_REQUEST_CHANGED');validated=audit_module.validate_audit_result(result,sid,number,manifest,binding);need(validated.get('integrity_only') is True,'SESSION_NOT_INTEGRITY_ONLY')
  if validated.get('byte_verification_complete') and validated.get('trace_complete') and validated.get('identity_coverage_complete'):complete+=1
  else:partial+=1
 close_value={'schema_version':1,'session_id':sid,'next_job_number':len(jobs)}
 if proof.get('publish_close') is True:
  try:s3.put_object(Bucket=bucket,Key=prefix+'/CLOSE.json',Body=audit_module.canonical_bytes(close_value),IfNoneMatch='*')
  except Exception as error:
   response=getattr(error,'response',None);code=(response or {}).get('Error',{}).get('Code') if isinstance(response,dict) else None
   need(code in ('PreconditionFailed','412'),'CLOSE_PUBLICATION_UNRECONCILED')
 close=get('/CLOSE.json');need(close==close_value,'CLOSE_BINDING_CHANGED')
 end=get('/END.json');need(end.get('session_id')==sid and end.get('schema_version')==1 and end.get('status')=='CLOSED' and end.get('next_job_number')==len(jobs) and end.get('jobs_succeeded')==complete and end.get('jobs_failed')==partial and end.get('auditor_code_sha256')==binding['code_sha256'] and end.get('session_source_sha256')==binding['session_runtime_source_sha256'] and end.get('audit_request_id')==audit_id,'END_BINDING_CHANGED')
 status='COMPLETED' if partial==0 else 'PARTIAL';details={'schema_version':1,'status':'SEALED_S3_SESSION_RECONCILED','session_id':sid,'objects':proofs,'mode':'INTEGRITY_ONLY','worker_invocations':0,'lambda_invocations':0}
 # Use the existing safe terminal callback: details are sealed, ordinary ledger gets hashes/counts only.
 callback=audit_module.existing_admission_terminal_callback(root,_admission(root),expected_ledger_path=root/controller.ARCHIVE_AUDITOR_SESSION_LEDGER)
 need(callable(terminal_wrapper),'SEALED_TERMINAL_WRAPPER_REQUIRED');callback=terminal_wrapper(callback)
 callback(sid,status,{'schema_version':1,'session_id':sid,'terminal_status':status,'session_verified_job_count':complete,'session_partial_job_count':partial,'session_end_counts_consistent':True,'session_end_closed':True,'reserve_human_readable':False,'sealed_integrity_only':True,'_sealed_details':details})
 audit({'status':'PASS','mode':'INTEGRITY_ONLY','object_count':len(proofs),'proof_sha256':sha(canonical(details)),'consumes_independence':False});return {'status':'PASS','object_count':len(proofs)}

def _admission(root):
 import importlib.util
 target=root/'evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/admission.py';spec=importlib.util.spec_from_file_location('sealed_terminal_admission',target);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
