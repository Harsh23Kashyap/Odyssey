"""S3-only fixed zero-job session collector; no Invoke or ledger writes."""
from pathlib import Path
import argparse,hashlib,importlib.util,json,os
HERE=Path(__file__).resolve().parent
V2='evidence/qualification/partial-audit-continuation-v1/auto-terminal-readiness-v2/audit_auto_terminal_sessions.py'
V2_SHA='b51ba97f74feae8fdc7d680417a000d5a70b7addfe35f9a44c2228ed01a47442'
def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def write_new(path,raw):
 path.parent.mkdir(parents=True,exist_ok=True);fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
 with os.fdopen(fd,'wb') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
def local_state(root):
 driver=load('empty_session_strict_validator',HERE/'run_bounded_readiness.py');root=Path(root).resolve()
 driver.require(not (root/'evidence/raw/reserve.jsonl').exists(),'RESERVE_PHASE_PRESENT_STOP_BEFORE_REGISTRY_READ')
 class LocalController:
  @staticmethod
  def read_records(path):return [json.loads(line) for line in Path(path).read_bytes().splitlines() if line.strip()]
 rows=LocalController.read_records(root/driver.ANALYSIS_LEDGER_RELATIVE);out=[r for r in rows if r.get('record_type')=='OUTCOME' and (r.get('session_id') or r.get('attempt_id'))==driver.EMPTY_SESSION_ID]
 driver.require(len(out)==1 and out[0].get('terminal_status')=='COMPLETED','EMPTY_SESSION_NOT_ALREADY_CLOSED')
 terminal=out[0];metadata=driver._read_bound_json(root,terminal['evidence_path'],terminal['evidence_sha256']);binding=driver._v10_binding(root)
 registry=root/'evidence/qualification/in-region-archive-auditor/job-registry.jsonl';jobs=LocalController.read_records(registry);driver.require(not any(j.get('session_id')==driver.EMPTY_SESSION_ID for j in jobs),'EMPTY_SESSION_HAS_JOB_ASSIGNMENT')
 return driver,LocalController,terminal,metadata,binding

def collect(root,output,driver,controller,terminal,metadata,binding,s3):
 root=Path(root).resolve();relative=Path(output);driver.require(not relative.is_absolute() and '..' not in relative.parts and not any('reserve' in x.lower() or 'confirmation' in x.lower() for x in relative.parts),'EMPTY_PROOF_OUTPUT_OUTSIDE_SCOPE');directory=root/relative;cursor=root
 for part in relative.parts:cursor=cursor/part;driver.require(not cursor.is_symlink(),'EMPTY_PROOF_OUTPUT_SYMLINK_REFUSED')
 driver.require(not directory.exists(),'EMPTY_PROOF_OUTPUT_EXISTS');directory.mkdir(parents=True)
 objects=[];prefix=binding['session_prefix'].rstrip('/')+'/'+driver.EMPTY_SESSION_ID
 for role in ('START','END','CLOSE'):
  original=metadata.get(role.lower()+'_full_get') or {};args={'Bucket':binding['bucket'],'Key':prefix+'/'+role+'.json'}
  if original.get('version_id'):args['VersionId']=original['version_id']
  elif original.get('etag'):args['IfMatch']=original['etag']
  response=s3.get_object(**args);body=response['Body'];raw=bytearray()
  try:
   driver.require(response.get('ResponseMetadata',{}).get('HTTPStatusCode')==200 and response.get('ContentRange') is None and type(response.get('ContentLength')) is int and 0<response['ContentLength']<=65536,'EMPTY_SESSION_FULLGET_RESPONSE_INVALID')
   while chunk:=body.read(65536):raw.extend(chunk);driver.require(len(raw)<=65536,'EMPTY_SESSION_OBJECT_BYTE_CAP')
  finally:body.close()
  driver.require(len(raw)==response['ContentLength'],'EMPTY_SESSION_OBJECT_TRUNCATED');path=directory/(role+'.json');write_new(path,bytes(raw));objects.append({'bucket':binding['bucket'],'key':args['Key'],'path':str(path.relative_to(root)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'etag':response.get('ETag'),'version_id':response.get('VersionId'),'verification':'DOWNLOADED_FULL_OBJECT_SHA256'})
 validator_raw=Path(driver.__file__).read_bytes();write_new(directory/'validator-source.py',validator_raw)
 report={'validator_source_path':str((directory/'validator-source.py').relative_to(root)),'validator_source_sha256':hashlib.sha256(validator_raw).hexdigest(),'schema_version':1,'status':'ZERO_JOB_SESSION_FULLGET_AUDITED','session_id':driver.EMPTY_SESSION_ID,'query_ids':[],'job_assignment_count':0,'original_start_full_get_available':bool(metadata.get('start_full_get')),'objects':objects,'worker_invocations':0,'lambda_invocations':0,'ledger_writes_performed':0,'collector_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'named_profile_factory_sha256':V2_SHA}
 driver.validate_empty_session_audit(root,controller,report,terminal,metadata)
 write_new(directory/'proof.json',driver.json_bytes(report));return report

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,default=Path.cwd());parser.add_argument('--output',type=Path,required=True);parser.add_argument('--apply',action='store_true');args=parser.parse_args();root=args.root.resolve();driver,controller,terminal,metadata,binding=local_state(root)
 if not args.apply:print(json.dumps({'status':'ZERO_JOB_SESSION_PREFLIGHT_NO_NETWORK','session_id':driver.EMPTY_SESSION_ID,'original_start_full_get_available':bool(metadata.get('start_full_get')),'objects_to_get':3,'lambda_invocations':0,'ledger_writes_performed':0}));return
 path=root/V2;driver.require(driver.sha256(path)==V2_SHA,'EXPLICIT_PROFILE_FACTORY_CHANGED');tool=load('empty_explicit_profile_factory',path);s3=tool.configured_s3_client(root,binding);report=collect(root,args.output,driver,controller,terminal,metadata,binding,s3);print(json.dumps({'status':report['status'],'proof_path':str(args.output/'proof.json'),'proof_sha256':driver.sha256(root/args.output/'proof.json'),'objects':3,'bytes':sum(x['bytes'] for x in report['objects']),'lambda_invocations':0,'ledger_writes_performed':0},sort_keys=True))
if __name__=='__main__':main()
