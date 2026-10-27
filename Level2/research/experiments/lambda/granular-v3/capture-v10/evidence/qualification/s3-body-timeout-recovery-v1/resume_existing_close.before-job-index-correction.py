"""Publish only the exact missed CLOSE marker for an existing charged session."""
import hashlib,importlib.util,json,os
from pathlib import Path
ROOT=Path.cwd(); SID='93a699ab-5cb5-4624-8cac-eb4aac7f0d73'
def need(x,m):
 if not x:raise RuntimeError(m)
def readrows(p):return [json.loads(x)for x in p.read_bytes().splitlines()]
p=ROOT/'python/archive_auditor_binding.json';need(hashlib.sha256(p.read_bytes()).hexdigest()=='7a77b389f8dce2522ba6285fe997ba22d0cb12cfc272e7404fd0da2f6c2147ff','BINDING_DRIFT');binding=json.loads(p.read_bytes())['binding']
ledger=ROOT/'evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/analysis-ledger.jsonl';rs=readrows(ledger)
need(sum(r.get('record_type')=='DISPATCH'and r.get('attempt_id')==SID for r in rs)==1 and not any(r.get('record_type')in('OUTCOME','RESOLUTION')and r.get('attempt_id')==SID for r in rs),'NOT_EXISTING_PENDING_SESSION')
jobs=readrows(ROOT/'evidence/qualification/in-region-archive-auditor/job-registry.jsonl');jobs=[r for r in jobs if r.get('session_id')==SID];need(len(jobs)==1 and jobs[0]['job_number']==1,'EXACT_ONE_REGISTERED_JOB_REQUIRED')
rows=readrows(ROOT/'evidence/raw/readiness.jsonl');out=[r for r in rows if r.get('record_type')=='OUTCOME'and r.get('attempt_id')=='777b21a0-ee55-475d-8f53-07f8cb675e5f'];need(len(out)==1 and out[0]['qualification']['benchmark_eligible']is True,'WORKER_NOT_SETTLED_ELIGIBLE')
p=ROOT/'evidence/qualification/partial-audit-continuation-v1/auto-terminal-readiness-v2/audit_auto_terminal_sessions.py';need(hashlib.sha256(p.read_bytes()).hexdigest()=='b51ba97f74feae8fdc7d680417a000d5a70b7addfe35f9a44c2228ed01a47442','PROFILE_FACTORY_DRIFT')
spec=importlib.util.spec_from_file_location('profile_factory',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);s3=m.configured_s3_client(ROOT,binding)
value={'schema_version':1,'session_id':SID,'next_job_number':1};raw=json.dumps(value,sort_keys=True,separators=(',',':')).encode();key=binding['session_prefix'].rstrip('/')+'/'+SID+'/CLOSE.json'
put='CREATED'
try:s3.put_object(Bucket=binding['bucket'],Key=key,Body=raw,ContentType='application/json',IfNoneMatch='*')
except Exception as e:
 if getattr(e,'response',{}).get('ResponseMetadata',{}).get('HTTPStatusCode')!=412:raise
 put='EXISTING_CONDITIONALLY_PRESERVED'
r=s3.get_object(Bucket=binding['bucket'],Key=key);body=r['Body']
try:data=body.read(65537);need(len(data)<=65536 and data==raw,'CLOSE_FULL_BYTES_MISMATCH')
finally:body.close()
receipt={'status':'EXISTING_SESSION_CLOSE_FULLGET_VERIFIED','session_id':SID,'key':key,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),'put':put,'worker_invocations':0,'lambda_invocations':0,'ledger_writes':0}
p=ROOT/'evidence/qualification/s3-body-timeout-recovery-v1/auditor93-close-publication.json'
with p.open('x')as f:json.dump(receipt,f,indent=2);f.flush();os.fsync(f.fileno())
print(json.dumps(receipt,sort_keys=True))
