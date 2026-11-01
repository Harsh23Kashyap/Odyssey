"""One standalone qualification charge in genuine analysis schemas; no fake SessionClient."""
import hashlib,json,os,time,uuid,fcntl
from pathlib import Path

def need(v,c):
 if not v:raise ValueError(c)
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def append(path,row):
 path=Path(path);need(not path.is_symlink(),'ACCOUNTING_SYMLINK');path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('ab')as f:f.write(canonical(row)+b'\n');f.flush();os.fsync(f.fileno())
def prefix(path):
 path=Path(path);need(not path.is_symlink(),'ACCOUNTING_SYMLINK');raw=path.read_bytes()if path.exists()else b'';need(not raw or raw.endswith(b'\n'),'ACCOUNTING_TORN');return {'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'exists':path.exists()}
def transition(path,before,expected_rows):
 path=Path(path);need(not path.is_symlink(),'ACCOUNTING_SYMLINK');raw=path.read_bytes()if path.exists()else b'';n=before['bytes'];need(len(raw)>=n and hashlib.sha256(raw[:n]).hexdigest()==before['sha256'],'ACCOUNTING_PREFIX_CHANGED');need(raw[n:]==b''.join(canonical(x)+b'\n'for x in expected_rows),'ACCOUNTING_FOREIGN_SUFFIX');return prefix(path)
def charge(root,cfg,controller,paths,session_id,attempt_id,package_sha,source_sha,function_arn,version,manifest_sha):
 """Caller holds actual campaign lock and has durable no-replay intent before this."""
 need(str(uuid.UUID(session_id))==session_id and str(uuid.UUID(attempt_id))==attempt_id,'UUID_REQUIRED')
 need(len(package_sha)==len(source_sha)==len(manifest_sha)==64,'HASH_REQUIRED')
 row={'record_type':'DISPATCH','schema_version':1,'block':'analysis','campaign_id':cfg['campaign_id'],'attempt_id':session_id,'dispatch_kind':'STANDALONE_ARCHIVE_PRESERVATION_QUALIFICATION','qualification_purpose':'ARCHIVE_RESTORE_ONLY_NOT_TRACE_QUERY_OR_MODEL','function_arn':function_arn,'published_function_version':str(version),'package_sha256':package_sha,'source_manifest_sha256':source_sha,'global_attempt_ceiling':15584,'analysis_session_ceiling':1536,'charge':'CONSUMED_NO_REFUND'}
 assignment=[None]
 def durable_charge():
  lock=Path(paths['job_ledger_path']).with_suffix('.jsonl.lock');need(not lock.is_symlink(),'JOB_LOCK_SYMLINK');lock.parent.mkdir(parents=True,exist_ok=True)
  with lock.open('a+b')as f:
   fcntl.flock(f.fileno(),fcntl.LOCK_EX)
   session_raw=Path(paths['session_ledger_path']).read_bytes()if Path(paths['session_ledger_path']).exists()else b'';need(not session_raw or session_raw.endswith(b'\n'),'SESSION_TORN');need(not any(json.loads(x).get('attempt_id')==session_id for x in session_raw.splitlines()),'SESSION_REPLAY')
   prior=controller._auditor_job_assignment_rows(paths['job_ledger_path'],paths['job_registry_path']);need(len(prior)<controller.ARCHIVE_AUDITOR_JOB_CEILING,'JOB_CAP');need(not any(x['session_id']==session_id or x['attempt_id']==attempt_id for x in prior),'JOB_REPLAY')
   a={'schema_version':1,'record_type':'AUDIT_JOB_ASSIGNMENT','attempt_id':attempt_id,'manifest_sha256':manifest_sha,'session_id':session_id,'job_number':0,'ordinal':len(prior),'charge':'CONSUMED_NO_REFUND'}
   append(paths['session_ledger_path'],row);append(paths['job_ledger_path'],a);append(paths['job_registry_path'],a);assignment[0]=a
 # Genuine API serializes global/session ceiling and adds native pre-dispatch counts.
 budget=controller.admit_archive_auditor_session_dispatch(root,cfg,row,durable_charge)
 return {'session_dispatch':row,'job_assignment':assignment[0],'pre_dispatch_budget':budget}
def job_status(paths,assignment,verified):
 """Byte qualification status, explicitly no trace or model completeness claim."""
 identity={k:assignment[k]for k in ('attempt_id','manifest_sha256','session_id','job_number')}
 row={'schema_version':1,'record_type':'AUDIT_JOB_EVENT','assignment_sha256':hashlib.sha256(canonical(identity)).hexdigest(),'attempt_id_sha256':hashlib.sha256(assignment['attempt_id'].encode()).hexdigest(),'session_id_sha256':hashlib.sha256(assignment['session_id'].encode()).hexdigest(),'job_number':0,'manifest_sha256':assignment['manifest_sha256'],'status':'BYTE_VERIFIED_TRACE_INCOMPLETE'if verified else'PARTIAL_BYTE_PROOF','byte_verification_complete':bool(verified),'trace_integrity_status':'NOT_APPLICABLE_STANDALONE_ARCHIVE_QUALIFICATION','identity_coverage_complete':None,'verified_object_count':3 if verified else 0,'expected_object_count':3,'error_code':None if verified else'ARCHIVE_QUALIFICATION_FAILED','event_index':0}
 lock=Path(paths['job_status_path']).with_suffix('.jsonl.lock');need(not lock.is_symlink(),'JOB_STATUS_LOCK_SYMLINK');lock.parent.mkdir(parents=True,exist_ok=True)
 with lock.open('a+b')as f:
  fcntl.flock(f.fileno(),fcntl.LOCK_EX)
  target=Path(paths['job_status_path']);raw=target.read_bytes()if target.exists()else b'';need(not raw or raw.endswith(b'\n'),'JOB_STATUS_TORN');need(not any(json.loads(x).get('assignment_sha256')==row['assignment_sha256']for x in raw.splitlines()),'JOB_STATUS_ALREADY_TERMINAL');append(target,row)
 return row
