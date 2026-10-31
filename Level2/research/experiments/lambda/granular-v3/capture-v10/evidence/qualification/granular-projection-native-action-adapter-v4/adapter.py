"""Root-only future execution adapter; import never runs proof or issues evidence."""
import argparse,hashlib,json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
PROOF='evidence/qualification/granular-successor-projected-native-equality-candidate-v4'
INVENTORY_SHA='72fee9ddd07bca9fbc7e9656429d8bb0acb6e3906e9a77b42613b0563c02aae1'
BOUND='evidence/qualification/granular-successor-v4-projection-bound-inputs-v1/bound-plan.json'
BOUND_SHA='91a3ec8401df208a17b1073e79003c888a2940133159a2d92cc1421dd762545e'
BASE='evidence/qualification/granular-projection-native-action-adapter-v4'
STATUS='PROJECTED_FINAL63_FOUNDATION_NATIVE_EQUALITY_NOT_INSTALLED_POSTFREEZE_PROOF'
def need(ok,message):
 if not ok:raise ValueError(message)
def canonical(value):return (json.dumps(value,sort_keys=True,separators=(',',':'))+'\n').encode()
def reference(root,path):
 path=Path(path);need(path.is_relative_to(root) and '..'not in path.parts,'REF_CONTAINMENT');current=root
 for part in path.relative_to(root).parts:current/=part;need(not current.is_symlink(),'REF_SYMLINK')
 b=path.read_bytes();return {'path':str(path.relative_to(root)),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
def checked(root,ref):
 path=root/ref['path'];need(reference(root,path)==ref,'BOUND_BYTES_CHANGED');return path.read_bytes()
def derive(root,raw_path,map_path,bound):
 raw=json.loads(raw_path.read_bytes());mapping=json.loads(map_path.read_bytes());need(raw['status']==STATUS,'RAW_STATUS_REQUIRED');passes=raw['passes'];need(len(passes)==2 and [p['pass'] for p in passes]==[1,2],'TWO_FRESH_PASSES_REQUIRED');need(all(p['native_input_files']==24413 for p in passes) and len(mapping)==24413,'NATIVE_COUNT_REQUIRED');need({k:v for k,v in passes[0].items() if k!='pass'}=={k:v for k,v in passes[1].items() if k!='pass'},'PASS_MAPS_CHANGED');digest=hashlib.sha256(canonical(mapping)).hexdigest();need(all(p['native_map_sha256']==digest for p in passes),'MAP_HASH_MISMATCH')
 need(raw['source_freeze_sha256']==bound['current_source_sha256'] and raw['composition_inventory_sha256']==bound['bundle_inventory_ref']['sha256'],'SOURCE_COMPOSITION_BINDING');need(raw['actual_genuine_63_review_pointer']==bound['genuine_pointer_ref'] and raw['actual_review_ref']==bound['genuine_source_review_ref'],'REVIEW_POINTER_BINDING')
 for ref in (bound['bundle_inventory_ref'],bound['genuine_pointer_ref'],bound['genuine_source_review_ref'],raw['current_build_manifest_ref'],*raw['artifact_refs'].values()):checked(root,ref)
 need(raw['real_installed_source_build_qualification_or_gate_admission_claimed']is False and raw['active_source_modified']is False and raw['native_build_cloud_sdk_calls']==0,'PROJECTED_SCOPE_REQUIRED')
 return {'status':'DERIVED_PROJECTED_NATIVE_EQUALITY_NOT_INSTALLED_QUALIFICATION','native_input_count':24413,'native_inputs_equal':True,'composition_inventory_ref':bound['bundle_inventory_ref'],'staged_pointer_ref':bound['genuine_pointer_ref'],'source_review_ref':bound['genuine_source_review_ref'],'source_freeze_sha256':bound['current_source_sha256'],'raw_result_ref':reference(root,raw_path),'native_map_ref':reference(root,map_path),'native_map_sha256':digest,'scope':'PROJECTED_FOUNDATION_ONLY','installed_postfreeze_proof':False,'cloud_admission':False}
def run(root=ROOT):
 root=Path(root).resolve();sys.path.insert(0,str(root/'python'));from actions import run_action,subprocess_checked,atomic_create_json
 proof=root/PROOF;inventory=proof/'inventory.json';need(hashlib.sha256(inventory.read_bytes()).hexdigest()==INVENTORY_SHA,'PROOF_INVENTORY_CHANGED')
 for ref in json.loads(inventory.read_bytes())['files']:checked(root,ref)
 bound_path=root/BOUND;bound=load_bound(root);raw=proof/'result.json';mapping=proof/'native-input-map.json';derived=HERE/'derived-equality.json'
 need(all(not p.exists() and not p.is_symlink() for p in (raw,mapping,derived)),'EXISTING_OR_PARTIAL_OUTPUT_REFUSED')
 command=[sys.executable,'-B',str(proof/'validate.py')]
 def body(directory):
  subprocess_checked(command,root,directory,'projected-native-equality')
  result=derive(root,raw,mapping,bound);atomic_create_json(derived,result)
  return {'status':result['status'],'artifact_paths':[raw,mapping,derived]}
 return run_action(root,'projected-native-equality',command,body,inputs=[inventory,bound_path,proof/'validate.py',Path(__file__).resolve()],why='Execute exact reviewed projection and preserve raw proof plus derived format; no installed qualification claim.')
def load_bound(root):
 path=root/BOUND;need(hashlib.sha256(path.read_bytes()).hexdigest()==BOUND_SHA,'PINNED_BOUND_PLAN_CHANGED');return json.loads(path.read_bytes())
def descriptor(root,terminal_ref,derived_ref):
 root=Path(root).resolve();bound=load_bound(root)
 need(hashlib.sha256((root/'evidence/source/freeze.json').read_bytes()).hexdigest()==bound['current_source_sha256'],'CURRENT_SOURCE_FREEZE_CHANGED')
 terminal=json.loads(checked(root,terminal_ref));need(terminal['status']=='SUCCEEDED' and derived_ref in terminal['outputs'],'SUCCEEDED_NATIVE_OUTPUT_BINDING_REQUIRED');need(terminal.get('operation')=='projected-native-equality' and isinstance(terminal.get('argv'),list) and len(terminal['argv'])==3 and Path(terminal['argv'][0]).is_absolute() and terminal['argv'][1:]==['-B',str(root/PROOF/'validate.py')] and terminal.get('cwd')==str(root) and terminal.get('exit_code')==0,'EXACT_RECORDED_NATIVE_ACTION_COMMAND_REQUIRED');value=json.loads(checked(root,derived_ref))
 need(value['composition_inventory_ref']==bound['bundle_inventory_ref'] and value['staged_pointer_ref']==bound['genuine_pointer_ref'] and value['source_review_ref']==bound['genuine_source_review_ref'] and value['source_freeze_sha256']==bound['current_source_sha256'],'DESCRIPTOR_BOUND_SUBJECT_MISMATCH')
 for ref in (value['raw_result_ref'],value['native_map_ref']):need(ref in terminal['outputs'],'ALL_RAW_OUTPUTS_ACTION_BOUND_REQUIRED');checked(root,ref)
 fresh=derive(root,root/value['raw_result_ref']['path'],root/value['native_map_ref']['path'],bound);need(fresh==value,'FRESH_DERIVED_PROOF_CHANGED')
 return {'composition_inventory_ref':bound['bundle_inventory_ref'],'staged_pointer_ref':bound['genuine_pointer_ref'],'action_terminal_ref':terminal_ref,'proof_artifact_ref':derived_ref,'scope':'PROJECTED_FOUNDATION_ONLY_NOT_INSTALL_AUTHORIZATION'}
if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute-reviewed-proof',action='store_true');parser.add_argument('--write-descriptor',type=Path);parser.add_argument('--terminal-ref',type=Path);parser.add_argument('--derived-ref',type=Path);args=parser.parse_args()
 if args.write_descriptor:
  need(args.terminal_ref and args.derived_ref and not args.execute_reviewed_proof,'DESCRIPTOR_ACTUAL_REFS_REQUIRED')
  result=descriptor(ROOT,json.loads(args.terminal_ref.read_bytes()),json.loads(args.derived_ref.read_bytes()));output=args.write_descriptor if args.write_descriptor.is_absolute() else ROOT/args.write_descriptor
  need(output.is_relative_to(HERE) and '..'not in output.parts,'DESCRIPTOR_OUTPUT_CONTAINMENT');need(all(not p.is_symlink() for p in [output,*output.parents]),'DESCRIPTOR_OUTPUT_SYMLINK')
  with output.open('x') as f:json.dump(result,f,sort_keys=True,indent=2);f.write('\n')
  print(json.dumps(reference(ROOT,output),sort_keys=True))
 else:need(args.execute_reviewed_proof,'EXPLICIT_ROOT_EXECUTION_REQUIRED');print(json.dumps(run(),sort_keys=True,indent=2))
