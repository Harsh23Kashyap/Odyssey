"""Strict offline qualification + exactly two canonical role writes; no SDK service."""
import argparse,hashlib,importlib.util,json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
W='evidence/qualification/output-only-deployment-v2/output-role.json'
T='evidence/qualification/auxiliary-controller-integration-v1/auxiliary-t-role.json'
PAIR='evidence/qualification/auxiliary-archived-role-pair-v1'
GENERIC='8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f'
PINS_SHA='69b0bffc00300d52efbce0a1087d761b7d170551acc74220bd5ab92ac37a3458'
CORE_SHA='7e5a4ae4a8c0430305b85c7340a9f9ebbdb33b00fec93cadf3aeddb9c0fec438'
BUILD='223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8'
def sha(raw):return hashlib.sha256(raw).hexdigest()
def encoded(v):return (json.dumps(v,sort_keys=True,indent=2)+'\n').encode()
def need(v,c):
 if not v:raise ValueError(c)
def safe(root,name):
 p=Path(name);need(not p.is_absolute() and '..'not in p.parts and not any('reserve'in x.lower()or'confirmation'in x.lower()for x in p.parts),'UNSAFE_ROLE_PATH');q=root
 for part in p.parts:q/=part;need(not q.is_symlink(),'ROLE_SYMLINK')
 return q
def ref(root,name):
 p=safe(root,name);raw=p.read_bytes();return {'path':name,'bytes':len(raw),'sha256':sha(raw)}
def checked(root,r):
 need(ref(root,r['path'])==r,'ROLE_REFERENCE_CHANGED');return safe(root,r['path']).read_bytes()
def core():
 need(sha((HERE/'transaction_core.py').read_bytes())==CORE_SHA,'ROLE_TRANSACTION_CORE_CHANGED')
 s=importlib.util.spec_from_file_location('exact_role_transaction',HERE/'transaction_core.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def verify_readbacks(root,proof,output,verify_configuration):
 need(proof.get('status')=='ACTUAL_QUALIFIED_OUTPUT_CONFIG_READBACKS' and len(proof.get('rows',[]))==2,'REAL_TWO_MEMORY_READBACKS_REQUIRED')
 seen=set()
 for item in proof['rows']:
  memory=item['memory_mb'];need(memory in (1769,10240)and memory not in seen,'READBACK_MEMORY_SET');seen.add(memory)
  deployment=output['functions'][memory];terminal=json.loads(checked(root,item['action_terminal_ref']));actual=json.loads(checked(root,item['response_ref']))
  need(terminal.get('schema_version')==3 and terminal.get('status')=='SUCCEEDED' and terminal.get('exit_code')==0 and item['response_ref']in terminal.get('outputs',[]),'READBACK_NATIVE_ACTION_OUTPUT_JOIN')
  need(item['request']=={'operation':'GetFunctionConfiguration','account':output['manifest']['account'],'region':output['manifest']['region'],'FunctionName':deployment['function_name'],'Qualifier':deployment['version']},'READBACK_QUALIFIED_REQUEST_JOIN')
  need(terminal.get('operation')=='auxiliary-qualified-config-readback' and terminal.get('result',{}).get('request')==item['request'],'READBACK_ACTION_REQUEST_NOT_BOUND')
  metadata=actual.get('ResponseMetadata',{});need(metadata.get('HTTPStatusCode')==200 and bool(metadata.get('RequestId')),'READBACK_RESPONSE_METADATA')
  verify_configuration(actual,{'role':'output','deployment':deployment,'package_sha256':output['manifest']['package_sha256']})
 return True
def qualify(root,readback_ref):
 root=Path(root).resolve();sys.path.insert(0,str(root/'python'))
 pins=(HERE/'source-pins.json').read_bytes();need(sha(pins)==PINS_SHA,'ROLE_SOURCE_PINS_CHANGED')
 for r in json.loads(pins)['references']:checked(root,r)
 import campaign,controller,worker_roles,auxiliary_roles
 for module in (campaign,controller,worker_roles,auxiliary_roles):need(Path(module.__file__).resolve()==root/'python'/(module.__name__+'.py'),'ROLE_LOADER_MODULE_ORIGIN')
 from deployment_generation import load_generation_index,generation_index_path
 cfg=campaign.configuration(root);package=controller.build_artifact_path(root,'worker_package_path','worker.zip');layer=controller.build_artifact_path(root,'telemetry_layer_path','telemetry-layer.zip')
 generation,bridge=controller.resolve_controller_generation(root,cfg,package,layer)
 need(generation.source_freeze_sha256==GENERIC and generation.build_manifest_sha256==BUILD,'GENERIC_PARENT_RUNTIME_REQUIRED')
 index=load_generation_index(generation,cfg)
 identity={'source_freeze_sha256':generation.source_freeze_sha256,'build_manifest_sha256':generation.build_manifest_sha256,'worker_package_sha256':generation.worker_package_sha256,'telemetry_layer_sha256':generation.telemetry_layer_sha256,'telemetry_layer_arn':(index.get('telemetry_layer')or{}).get('arn')}
 wpath=PAIR+'/output-role.candidate.json';tpath=PAIR+'/auxiliary-t-role.candidate.json'
 output=worker_roles.load_output_role(root,cfg,Path(wpath),main_identity=identity)
 workloads=json.loads(safe(root,'config/workloads.json').read_bytes());tref=ref(root,tpath)
 role=auxiliary_roles.load_t_role(root,{'path':tpath,'sha256':tref['sha256']},workloads,identity,output)
 proof=json.loads(checked(root,readback_ref));verify_readbacks(root,proof,output,worker_roles.verify_output_runtime_configuration)
 return {'status':'STRICT_CURRENT_ROLE_LOADERS_AND_SUPPLIED_CONFIG_EVIDENCE_VALIDATED_NOT_PROMOTED','w_ref':ref(root,wpath),'t_ref':tref,'parent_identity':identity,'readback_ref':readback_ref,'runtime_index_ref':ref(root,str(generation_index_path(generation).relative_to(root))),'w_cells':len(output['catalog']),'t_cells':len(role['cells']),'bridge':bridge}
def prepare(root,readback_ref):
 result=qualify(root,readback_ref);rows=[]
 for target,key in ((W,'w_ref'),(T,'t_ref')):
  path=safe(root,target);before=ref(root,target)if path.exists()else None
  rows.append({'operation':'REPLACE'if before else'ADD','target':target,'before_expected':before,'after_candidate_ref':result[key]})
 need(any(row['before_expected']is None or row['before_expected']['sha256']!=row['after_candidate_ref']['sha256']for row in rows),'ROLES_ALREADY_PROMOTED_NO_NEW_TRANSACTION')
 return {'status':'PROPOSED_EXACT_TWO_ROLE_PROMOTION_NOT_APPROVED','qualification':result,'operations':rows}
def execute(root,plan,review,resume=None):
 root=Path(root).resolve();c=core()
 with c.campaign_lock(root):
  need(review.get('status')=='ROOT_APPROVED_EXACT_TWO_ROLE_MANIFEST_PROMOTION'and review.get('plan_sha256')==sha(encoded(plan))and review.get('tool_ref')==ref(root,str(Path(__file__).resolve().relative_to(root))),'EXACT_ROLE_ROOT_REVIEW_REQUIRED')
  need(plan['status']=='PROPOSED_EXACT_TWO_ROLE_PROMOTION_NOT_APPROVED'and [x['target']for x in plan['operations']]==[W,T],'EXACT_TWO_ROLE_TARGETS')
  need(qualify(root,plan['qualification']['readback_ref'])==plan['qualification'],'ROLE_QUALIFICATION_CHANGED')
  need([x['after_candidate_ref']for x in plan['operations']]==[plan['qualification']['w_ref'],plan['qualification']['t_ref']],'ROLE_PLAN_PAYLOAD_CHANGED')
  if not resume:
   for row in plan['operations']:
    current=safe(root,row['target']);need((ref(root,row['target'])if current.exists()else None)==row['before_expected'],'ROLE_BEFOREIMAGE_CHANGED')
  paths={r['path']:safe(root,r['path'])for r in json.loads((HERE/'source-pins.json').read_bytes())['references']}
  paths.update({x:safe(root,x)for x in ('evidence/source/freeze.json','evidence/build/manifest.json','config/campaign.json','config/workloads.json')})
  return c.transaction(root,plan['operations'],paths,{'root_review':review,'plan_sha256':sha(encoded(plan))},resume=resume)
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--readback-ref',type=Path);p.add_argument('--plan',type=Path);p.add_argument('--review',type=Path);p.add_argument('--apply',action='store_true');p.add_argument('--resume');a=p.parse_args();root=a.root.resolve()
 def input_json(path):
  relative=path.relative_to(root)if path.is_absolute()else path;return json.loads(safe(root,str(relative)).read_bytes())
 if a.apply:
  need(a.plan and a.review,'ACTUAL_PLAN_REVIEW_REQUIRED');result=execute(root,input_json(a.plan),input_json(a.review),a.resume)
 else:
  need(a.readback_ref and not a.resume,'REAL_READBACK_REFERENCE_REQUIRED');result=prepare(root,input_json(a.readback_ref))
 print(json.dumps(result,sort_keys=True,indent=2))
