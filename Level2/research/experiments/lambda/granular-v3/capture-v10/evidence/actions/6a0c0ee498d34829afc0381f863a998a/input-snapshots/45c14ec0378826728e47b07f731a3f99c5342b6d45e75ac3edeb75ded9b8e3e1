"""Root-only actual proof ActionReceipt bridge; no success before child succeeds."""
import argparse,hashlib,json,sys
from pathlib import Path
from subjects import configure_bound,load_bound,checked,resolve_composition
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
def need(v,c):
 if not v:raise ValueError(c)
def ref(path):
 raw=path.read_bytes();return {'path':str(path.relative_to(ROOT)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
def derive(plan,raw,mapref):
 resolve_composition(ROOT,plan)
 result=json.loads(checked(ROOT,raw));native=json.loads(checked(ROOT,mapref));need(len(native)==24413 and len(result.get('passes',[]))==2,'ACTUAL_TWO_FRESH_24413_PASSES_REQUIRED')
 h=hashlib.sha256((json.dumps(native,sort_keys=True,separators=(',',':'))+'\n').encode()).hexdigest()
 for index,row in enumerate(result['passes'],1):need(row.get('pass')==index and row.get('native_input_files')==24413 and row.get('native_map_sha256')==h,'ACTUAL_NATIVE_MAP_BINDING')
 need({k:v for k,v in result['passes'][0].items()if k!='pass'}=={k:v for k,v in result['passes'][1].items()if k!='pass'},'FRESH_MAPS_CHANGED')
 need(result.get('status')=='PROJECTED_FINAL64_FOUNDATION_NATIVE_EQUALITY_NOT_INSTALLED_POSTFREEZE_PROOF'and result.get('all_zip_native_member_bytes_verified')is True and result.get('composition_inventory_ref')==plan['bundle_inventory_ref']and result.get('actual_genuine_64_review_pointer')==plan['genuine_pointer_ref']and result.get('actual_review_ref')==plan['genuine_source_review_ref']and result.get('source_freeze_sha256')==plan['baseline_source_freeze_ref']['sha256']and result.get('current_build_manifest_ref')==plan['baseline_build_ref']and result.get('bound_plan_sha256')==plan['bound_plan_sha256'],'ACTUAL_PROOF_SUBJECT_JOIN')
 need(result.get('exact_overrides')==[r['target']for r in plan['changed_source_rows']]+['python/calibration_epoch_auditor_review.json']and result.get('runtime_identity')==plan['runtime_identity']and result.get('finite_controller_only_source_dependencies')==plan['controller_only_dependency_refs'],'EXACT_PROJECTED_RUNTIME_AND_SOURCE_SET')
 need(result.get('active_source_modified')is False and result.get('new_digest_or_validator_cache_used')is False and result.get('native_build_cloud_sdk_calls')==0,'PROOF_SCOPE_CHANGED')
 need(set(result.get('artifact_refs',{}))=={'worker_package_path','telemetry_layer_path'},'ACTUAL_NATIVE_ARTIFACT_SET')
 for reference in result['artifact_refs'].values():checked(ROOT,reference)
 for reference in [*[r['candidate_ref']for r in plan['candidate_source_rows']],*plan['tool_refs'].values(),plan['bundle_inventory_ref'],plan['genuine_pointer_ref'],plan['genuine_source_review_ref'],plan['independent_parser_ref'],plan['baseline_source_freeze_ref'],plan['baseline_build_ref']]:checked(ROOT,reference)
 return {'status':'DERIVED_PROJECTED_NATIVE_EQUALITY_NOT_INSTALLED_QUALIFICATION','native_input_count':24413,'native_inputs_equal':True,'composition_inventory_ref':plan['bundle_inventory_ref'],'staged_pointer_ref':plan['genuine_pointer_ref'],'source_review_ref':plan['genuine_source_review_ref'],'bound_plan_sha256':plan['bound_plan_sha256'],'raw_result_ref':raw,'native_map_ref':mapref,'two_fresh_passes':True,'cloud_admission':False}
def execute(bound,expected):
 configure_bound(bound,expected);plan=load_bound(ROOT);resolve_composition(ROOT,plan);output=ROOT/plan['output_directory'];need(output.is_dir()and not any(output.iterdir()),'EMPTY_EXCLUSIVE_PROOF_OUTPUT_REQUIRED')
 sys.path.insert(0,str(ROOT/'python'));from actions import run_action,subprocess_checked,atomic_create_json
 command=[sys.executable,'-B',str(HERE/'validate.py'),'--bound-plan',bound,'--bound-plan-sha256',expected]
 def callback(directory):
  subprocess_checked(command,ROOT,directory,'native-proof')
  raw=ref(output/'result.json');mapref=ref(output/'native-input-map.json');derived=derive(plan,raw,mapref);path=output/'derived-equality.json';atomic_create_json(path,derived)
  return {'artifact_paths':[ROOT/raw['path'],ROOT/mapref['path'],path],'proof_status':derived['status']}
 return run_action(ROOT,'worker-role-projected-native-equality',command,callback,inputs=[ROOT/bound,*[ROOT/r['path']for r in plan['tool_refs'].values()]],why='Two fresh current/retained/projected native passes; no cloud or installed qualification')
def descriptor(bound,expected,terminal_ref):
 configure_bound(bound,expected);plan=load_bound(ROOT);resolve_composition(ROOT,plan);terminal=json.loads(checked(ROOT,terminal_ref));directory=ROOT/terminal_ref['path'];need(directory.name=='terminal.json'and directory.parent.parent==ROOT/'evidence/actions','EXACT_ACTION_TERMINAL_NAMESPACE')
 directory=directory.parent;started=json.loads((directory/'started.json').read_bytes());child=json.loads((directory/'native-proof-started.json').read_bytes());exited=json.loads((directory/'native-proof-exit.json').read_bytes())
 command=terminal.get('argv');need(isinstance(command,list)and len(command)==7 and command[1:]==['-B',str(HERE/'validate.py'),'--bound-plan',bound,'--bound-plan-sha256',expected],'EXACT_RECORDED_PROOF_COMMAND')
 need(terminal.get('status')=='SUCCEEDED'and terminal.get('exit_code')==0 and terminal.get('operation')=='worker-role-projected-native-equality'and started.get('argv')==child.get('argv')==exited.get('argv')==command and exited.get('exit_code')==0,'ACTUAL_SUCCESSFUL_ACTION_AND_CHILD_REQUIRED')
 need(ref(directory/'native-proof.stdout.log')['sha256']==exited.get('stdout_sha256')and ref(directory/'native-proof.stderr.log')['sha256']==exited.get('stderr_sha256'),'ACTUAL_CHILD_LOGS_CHANGED')
 output=ROOT/plan['output_directory'];raw=ref(output/'result.json');mapref=ref(output/'native-input-map.json');derivedref=ref(output/'derived-equality.json');derived=json.loads(checked(ROOT,derivedref));need(derived==derive(plan,raw,mapref),'DERIVED_PROOF_CHANGED')
 need(all(r in terminal.get('outputs',[])for r in (raw,mapref,derivedref)),'ACTUAL_PROOF_OUTPUTS_NOT_BOUND')
 return {'composition_inventory_ref':plan['bundle_inventory_ref'],'staged_pointer_ref':plan['genuine_pointer_ref'],'action_terminal_ref':terminal_ref,'proof_artifact_ref':derivedref}
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--bound-plan',required=True);p.add_argument('--bound-plan-sha256',required=True);p.add_argument('--describe-terminal-ref',type=Path);p.add_argument('--write-descriptor',type=Path);a=p.parse_args()
 if a.describe_terminal_ref:
  result=descriptor(a.bound_plan,a.bound_plan_sha256,json.loads(a.describe_terminal_ref.read_bytes()))
  if a.write_descriptor:
   configure_bound(a.bound_plan,a.bound_plan_sha256);plan=load_bound(ROOT);target=ROOT/a.write_descriptor;need(target.parent==ROOT/plan['output_directory']and target.name=='installer-descriptor.json','EXACT_DESCRIPTOR_OUTPUT')
   sys.path.insert(0,str(ROOT/'python'));from actions import atomic_create_json;atomic_create_json(target,result)
 else:need(a.write_descriptor is None,'SUCCESSFUL_TERMINAL_REQUIRED');result=execute(a.bound_plan,a.bound_plan_sha256)
 print(json.dumps(result,sort_keys=True,indent=2))
