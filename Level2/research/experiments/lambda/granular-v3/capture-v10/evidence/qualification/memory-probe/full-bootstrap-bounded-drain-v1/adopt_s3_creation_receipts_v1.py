"""Adopt exact published versions from recorded successful CreateFunction replies."""
import json,re,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4]
sys.path.insert(0,str(ROOT/'python'))
from actions import digest,atomic_create_json,run_action
from campaign import configuration,launch_preconditions,campaign_lock
from controller import build_artifact_path,session_clients,function_config,validate_function,platform_capture_mode
from deployment_generation import resolve_generation
CREATE_ACTION='5d4c70e91a584a288f0f28133cd2a852'
SOURCE='a1e6b5b1be3556b473d8ab41e8d658ef2fc79d39b7fc33c7b9719c7b38f5fac1'
BUILD='b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da'
def execute(action_dir):
 c=configuration(ROOT);launch_preconditions(ROOT)
 package=build_artifact_path(ROOT,'worker_package_path','worker.zip');lp=build_artifact_path(ROOT,'telemetry_layer_path','telemetry-layer.zip')
 g=resolve_generation(ROOT,c,package,lp)
 if (g.source_freeze_sha256,g.build_manifest_sha256)!=(SOURCE,BUILD):raise RuntimeError('GENERATION_CHANGED')
 directory=ROOT/'evidence/actions'/CREATE_ACTION
 terminal=json.loads((directory/'terminal.json').read_text())
 completed=json.loads((directory/'completed.json').read_text())
 if terminal.get('status')!='SUCCEEDED' or terminal.get('operation')!='recover-current-generation-s3-deployment' or terminal.get('result',{}).get('status')!='EXACT_S3_DEPLOYMENT_RECONCILED_NOT_INVOKED':raise RuntimeError('CREATE_ACTION_NOT_SUCCESSFUL')
 if completed.get('source_freeze_sha256')!=SOURCE or completed.get('build_manifest_sha256')!=BUILD or completed.get('invoked') is not False:raise RuntimeError('CREATE_CONTEXT_CHANGED')
 layer=json.loads((g.directory/'telemetry-layer.json').read_text())
 _,client,_,identity=session_clients(c)
 refs=[];outputs=[]
 for memory in c['matrix']['memory_mb']:
  reply_path=directory/(str(memory)+'-create-response.json')
  started_path=directory/(str(memory)+'-create-started.json')
  if reply_path.is_symlink() or started_path.is_symlink():raise RuntimeError('CREATION_RECEIPT_SYMLINK')
  reply=json.loads(reply_path.read_text());started=json.loads(started_path.read_text())
  expected=function_config(c,memory,g.worker_package_sha256,layer['arn'],layer['package_sha256'],g.function_prefix)
  name=expected['FunctionName'];version=reply.get('Version')
  if not isinstance(version,str) or re.fullmatch('[1-9][0-9]*',version) is None:raise RuntimeError('CREATION_DID_NOT_RETURN_PUBLISHED_VERSION')
  if (reply.get('FunctionName')!=name or started.get('function_name')!=name or started.get('publish') is not True or started.get('expected')!=expected or started.get('tags')!={'campaign':c['campaign_id'],'source_freeze':SOURCE}):raise RuntimeError('CREATION_REQUEST_RESPONSE_IDENTITY_MISMATCH')
  reported=next((r for r in terminal['result']['functions'] if r['function_name']==name),{})
  observed=next((r for r in completed['functions'] if r['function_name']==name),{})
  if any(r.get('state')!='S3_CREATED_AND_VERIFIED' or r.get('version')!=version for r in [reported,observed]):raise RuntimeError('CREATION_COMPLETION_DISAGREES')
  actual=client.get_function_configuration(FunctionName=name,Qualifier=version)
  validate_function(actual,expected,g.worker_package_sha256)
  tags=client.list_tags(Resource=actual['FunctionArn'].rsplit(':',1)[0]).get('Tags',{})
  if tags.get('campaign')!=c['campaign_id'] or tags.get('source_freeze')!=SOURCE:raise RuntimeError('LIVE_OWNERSHIP_MISMATCH')
  row={'function_name':name,'version':version,'memory_mb':memory,'telemetry_layer_arn':layer['arn'],'telemetry_layer_sha256':layer['package_sha256'],'platform_capture_mode':platform_capture_mode(c),'telemetry_extension_status':'DEPLOYED','package_sha256':g.worker_package_sha256,'configuration':actual,'source_freeze_sha256':SOURCE,'build_manifest_sha256':BUILD}
  path=g.directory/(str(memory)+'.json')
  if path.exists():
   prior=json.loads(path.read_text())
   for key in ['function_name','version','package_sha256','source_freeze_sha256','build_manifest_sha256']:
    if prior.get(key)!=row[key]:raise RuntimeError('EXISTING_LOCAL_DEPLOYMENT_RECEIPT_CONFLICT')
  else:atomic_create_json(path,row)
  outputs.append(path)
  refs.append({'function_name':name,'version':version,'create_response_sha256':digest(reply_path),'create_started_sha256':digest(started_path),'get_qualified_configuration_sha256':digest(path)})
 report=action_dir/'version-provenance.json'
 atomic_create_json(report,{'status':'PUBLISHED_VERSIONS_DIRECTLY_VERIFIED','creation_action_id':CREATE_ACTION,'creation_action_sha256':digest(directory/'terminal.json'),'account':identity['Account'],'functions':refs,'list_versions_used':False,'cloud_mutations':False,'invoked':False})
 return {'status':'EXACT_PUBLISHED_CREATION_RECEIPTS_ADOPTED','functions':len(refs),'artifact_paths':[report,*outputs]}
def main():
 with campaign_lock(ROOT):
  r=run_action(ROOT,'adopt-recorded-published-deployment-versions',sys.argv,execute,inputs=[Path(__file__).resolve(),ROOT/'evidence/actions'/CREATE_ACTION/'terminal.json',ROOT/'evidence/actions'/CREATE_ACTION/'completed.json'],why='Use exact successful Publish=True CreateFunction replies and fresh qualified GetFunctionConfiguration plus ownership checks to populate immutable per-function receipts. Version listing was denied; no permission change, cloud mutation or Lambda invocation is performed.')
 print(json.dumps({'action_id':r['action_id'],'status':r['status'],'result':r['result']},default=str))
if __name__=='__main__':main()
