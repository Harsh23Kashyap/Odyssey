"""Reconcile a timed-out deployment; optionally create exact missing workers from S3."""
import argparse,importlib.util,json,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4]
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'python'))
from actions import digest,atomic_create_json,run_action
from campaign import configuration,launch_preconditions,campaign_lock
from controller import build_artifact_path,session_clients,function_config,validate_function,deploy_layer
from deployment_generation import resolve_generation
EXPECTED_FREEZE='a1e6b5b1be3556b473d8ab41e8d658ef2fc79d39b7fc33c7b9719c7b38f5fac1'
EXPECTED_BUILD='b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da'
UTILITY=ROOT/'evidence/qualification/memory-probe/full-bootstrap-sf1-q9-v2b/archive-v1/archive-q9-v2b-success.py'
UTILITY_SHA='8efa3d88f4e608eeb7e8b147ffc9e7ffda11778e5eece713baf6b0f7ff4ba578'
def execute(apply,action_dir):
 c=configuration(ROOT);launch_preconditions(ROOT)
 package=build_artifact_path(ROOT,'worker_package_path','worker.zip')
 layer_package=build_artifact_path(ROOT,'telemetry_layer_path','telemetry-layer.zip')
 g=resolve_generation(ROOT,c,package,layer_package)
 if g.source_freeze_sha256!=EXPECTED_FREEZE or g.build_manifest_sha256!=EXPECTED_BUILD:raise RuntimeError('CURRENT_GENERATION_CHANGED')
 _,client,s3,account=session_clients(c)
 if account['Account']!='356764711652' or c['aws']['region']!='us-west-1':raise RuntimeError('ACCOUNT_REGION_CHANGED')
 layer_path=g.directory/'telemetry-layer.json'
 layer=json.loads(layer_path.read_text())
 if layer['source_freeze_sha256']!=EXPECTED_FREEZE or layer['build_manifest_sha256']!=EXPECTED_BUILD or layer['package_sha256']!=digest(layer_package):raise RuntimeError('LAYER_RECEIPT_CHANGED')
 # This only verifies the already recorded layer; no duplicate layer publish.
 verified_layer=deploy_layer(ROOT,c,client,EXPECTED_FREEZE,g)
 if verified_layer!=layer:raise RuntimeError('LAYER_STATE_CHANGED')
 states=[]
 for memory in c['matrix']['memory_mb']:
  expected=function_config(c,memory,g.worker_package_sha256,layer['arn'],layer['package_sha256'],g.function_prefix)
  name=expected['FunctionName']
  try:actual=client.get_function_configuration(FunctionName=name)
  except client.exceptions.ResourceNotFoundException:
   states.append({'function_name':name,'memory_mb':memory,'state':'ABSENT_CONFIRMED','expected':expected});continue
  tags=client.list_tags(Resource=actual['FunctionArn']).get('Tags',{})
  if tags.get('campaign')!=c['campaign_id'] or tags.get('source_freeze')!=EXPECTED_FREEZE:raise RuntimeError('EXISTING_FUNCTION_OWNERSHIP_MISMATCH')
  if actual.get('State')=='Pending':
   client.get_waiter('function_active_v2').wait(FunctionName=name)
   actual=client.get_function_configuration(FunctionName=name)
  validate_function(actual,expected,g.worker_package_sha256)
  versions=client.list_versions_by_function(FunctionName=name)['Versions']
  matches=[v['Version'] for v in versions if v['Version']!='$LATEST' and v.get('CodeSha256')==actual['CodeSha256']]
  if len(matches)!=1:raise RuntimeError('PUBLISHED_VERSION_AMBIGUOUS')
  states.append({'function_name':name,'memory_mb':memory,'state':'EXACT_EXISTING_PUBLISHED','version':matches[0],'expected':expected,'configuration':actual})
 report={'status':'RECONCILED_WITHOUT_INVOCATION','source_freeze_sha256':EXPECTED_FREEZE,'build_manifest_sha256':EXPECTED_BUILD,'functions':states,'account':account['Account'],'apply_requested':apply,'invoked':False}
 atomic_create_json(action_dir/'pre-mutation-reconciliation.json',report)
 if not apply:return {'status':'INSPECTED_NO_MUTATIONS','artifact_paths':[action_dir/'pre-mutation-reconciliation.json'],'functions':[{k:r[k] for k in ['function_name','state']} for r in states]}
 if digest(UTILITY)!=UTILITY_SHA:raise RuntimeError('REVIEWED_S3_UTILITY_CHANGED')
 spec=importlib.util.spec_from_file_location('verified_s3_stage',UTILITY);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
 if (m.BUCKET,m.OWNER,m.REGION,m.PROFILE)!=(c['aws']['bucket'],c['aws']['account'],c['aws']['region'],c['aws']['profile']):raise RuntimeError('S3_DESTINATION_MISMATCH')
 key=f"campaigns/{c['campaign_id']}/deployment/{EXPECTED_FREEZE}/{EXPECTED_BUILD}/{g.worker_package_sha256}/worker.zip"
 receipt_path=BASE/'s3-worker-package-v1.json'
 if receipt_path.exists():
  package_receipt=json.loads(receipt_path.read_text())
  if package_receipt.get('sha256')!=g.worker_package_sha256 or package_receipt.get('key')!=key or package_receipt.get('full_get_sha256_verified') is not True:raise RuntimeError('S3_PACKAGE_RECEIPT_CHANGED')
 else:
  with tempfile.TemporaryDirectory(prefix='lambda-package-full-get-') as scratch:
   package_receipt=m.put_get(package,key,g.worker_package_sha256,package.stat().st_size,Path(scratch))
  atomic_create_json(receipt_path,package_receipt)
 code={'S3Bucket':c['aws']['bucket'],'S3Key':key}
 if package_receipt.get('version_id'):code['S3ObjectVersion']=package_receipt['version_id']
 for row in states:
  if row['state']!='ABSENT_CONFIRMED':continue
  expected=row['expected'];name=row['function_name']
  # Recheck just before creating. Any concurrent or ambiguous state stops.
  try:client.get_function_configuration(FunctionName=name)
  except client.exceptions.ResourceNotFoundException:pass
  else:raise RuntimeError('FUNCTION_APPEARED_AFTER_RECONCILIATION')
  atomic_create_json(action_dir/(str(row['memory_mb'])+'-create-started.json'),{'function_name':name,'code':code,'publish':True,'expected':expected,'tags':{'campaign':c['campaign_id'],'source_freeze':EXPECTED_FREEZE}})
  response=client.create_function(**expected,Code=code,Publish=True,Tags={'campaign':c['campaign_id'],'source_freeze':EXPECTED_FREEZE})
  atomic_create_json(action_dir/(str(row['memory_mb'])+'-create-response.json'),response)
  client.get_waiter('function_active_v2').wait(FunctionName=name)
  actual=client.get_function_configuration(FunctionName=name,Qualifier=response['Version'])
  validate_function(actual,expected,g.worker_package_sha256)
  row.update(state='S3_CREATED_AND_VERIFIED',version=response['Version'],configuration=actual)
 atomic_create_json(action_dir/'completed.json',report)
 return {'status':'EXACT_S3_DEPLOYMENT_RECONCILED_NOT_INVOKED','artifact_paths':[action_dir/'pre-mutation-reconciliation.json',action_dir/'completed.json',receipt_path],'functions':[{k:r[k] for k in ['function_name','state','version']} for r in states]}
def main():
 p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');a=p.parse_args()
 with campaign_lock(ROOT):
  result=run_action(ROOT,'recover-current-generation-s3-deployment' if a.apply else 'inspect-current-generation-deployment',sys.argv,lambda d:execute(a.apply,d),inputs=[Path(__file__).resolve(),ROOT/'evidence/source/freeze.json',ROOT/'evidence/build/manifest.json',ROOT/'evidence/qualification/telemetry-allocation-x86.json',UTILITY],why='Reconcile exact function identities after direct ZIP upload timeout; optionally create only confirmed missing workers from the same full-GET-verified S3 package. No Lambda invocations and no source/binary changes.')
 print(json.dumps({'action_id':result['action_id'],'status':result['status'],'result':result['result']},default=str))
if __name__=='__main__':main()
