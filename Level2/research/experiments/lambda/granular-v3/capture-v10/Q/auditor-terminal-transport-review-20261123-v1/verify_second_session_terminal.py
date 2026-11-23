"""Verify one overhead auditor terminal and re-download its exact END document."""
from pathlib import Path
import datetime,hashlib,json
import boto3
from botocore.config import Config
ROOT=Path(__file__).resolve().parents[2];CASE=Path(__file__).resolve().parent
sid='f002cdc5-005c-4b74-896e-43b7ccc4d81f'
ledger=ROOT/'evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/analysis-ledger.jsonl'
with ledger.open('rb') as stream:
    size=ledger.stat().st_size;begin=max(0,size-262144);stream.seek(begin);raw=stream.read()
lines=raw.splitlines()[1:] if begin else raw.splitlines();rows=[]
for line in lines:
    if sid.encode() in line:
        row=json.loads(line)
        if row.get('attempt_id')==sid:rows.append((row,line))
assert [r['record_type'] for r,_ in rows]==['DISPATCH','OUTCOME']
dispatch,dispatch_raw=rows[0];outcome,outcome_raw=rows[1]
assert hashlib.sha256(dispatch_raw+b'\n').hexdigest()==outcome['dispatch_sha256']
p=ROOT/outcome['evidence_path'];blob=p.read_bytes();assert hashlib.sha256(blob).hexdigest()==outcome['evidence_sha256']
terminal=json.loads(blob);binding=json.loads((ROOT/'python/archive_auditor_binding.json').read_bytes())['binding']
assert dispatch['function_arn']==binding['function_arn']
assert dispatch['published_function_version']==outcome['published_function_version']==terminal['lambda_executed_version']==binding['version']
assert dispatch['package_sha256']==outcome['package_sha256']==binding['code_sha256']
assert outcome['terminal_status']==terminal['terminal_status']=='COMPLETED' and terminal['session_id']==sid
assert terminal['lambda_status_code']==200 and terminal['session_end_status']=='CLOSED'
assert terminal['session_end_closed'] is True and terminal['session_end_counts_consistent'] is True
assert terminal['session_verified_job_count']==terminal['session_end_next_job_number']==2 and terminal['session_partial_job_count']==0
assert terminal['sealed_integrity_only'] is False
aws=json.loads((ROOT/'config/campaign.json').read_bytes())['aws']
assert binding['region']==aws['region'] and binding['bucket']==aws['bucket']
client=boto3.Session(profile_name='edinburgh-shyam',region_name=aws['region']).client('s3',config=Config(connect_timeout=5,read_timeout=30,retries={'total_max_attempts':2,'mode':'standard'}))
key=binding['session_prefix'].rstrip('/')+'/'+sid+'/END.json'
args={'Bucket':binding['bucket'],'Key':key,'IfMatch':terminal['end_full_get']['etag']}
if terminal['end_full_get']['version_id'] is not None:args['VersionId']=terminal['end_full_get']['version_id']
response=client.get_object(**args);body=response['Body']
try:end_raw=body.read(65537)
finally:body.close()
assert len(end_raw)==response['ContentLength']==terminal['end_full_get']['bytes'] and len(end_raw)<=65536
assert hashlib.sha256(end_raw).hexdigest()==terminal['end_document_sha256']==terminal['end_full_get']['sha256']
end=json.loads(end_raw);assert end['session_id']==sid and end['status']=='CLOSED' and end.get('error_code') is None
assert end['next_job_number']==end['jobs_succeeded']==2 and end['jobs_failed']==0
assert end['session_source_sha256']==binding['session_runtime_source_sha256'] and end['auditor_code_sha256']==binding['code_sha256']
end_path=CASE/'second-post-repair-session-end-document-v1.json'
with end_path.open('xb') as stream:stream.write(end_raw)
proof={'status':'SECOND_POST_REPAIR_AUDITOR_SESSION_COMPLETED_AND_END_FULL_GET_REVERIFIED','observed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'session_id':sid,'verified_jobs':2,'partial_jobs':0,'lambda_status_code':200,'lambda_executed_version':binding['version'],'terminal_receipt_ref':{'path':str(p.relative_to(ROOT)),'bytes':len(blob),'sha256':hashlib.sha256(blob).hexdigest()},'dispatch_ledger_line_sha256_including_newline':hashlib.sha256(dispatch_raw+b'\n').hexdigest(),'outcome_ledger_line_sha256_including_newline':hashlib.sha256(outcome_raw+b'\n').hexdigest(),'end_document_ref':{'path':str(end_path.relative_to(ROOT)),'bytes':len(end_raw),'sha256':hashlib.sha256(end_raw).hexdigest()},'end_remote':{'bucket':binding['bucket'],'key':key,'etag':response['ETag'],'version_id':response.get('VersionId'),'verification':'DOWNLOADED_FULL_OBJECT_SHA256'},'scope':'One completed post-repair auditor session; no universal reliability or prior-failure root-cause claim.','query_invoked':False,'reserve_accessed':False}
with (CASE/'second-post-repair-session-terminal-verified-v1.json').open('x') as stream:json.dump(proof,stream,indent=2,sort_keys=True);stream.write('\n')
print(json.dumps({k:proof[k] for k in ['status','session_id','verified_jobs','partial_jobs','lambda_status_code']}))
