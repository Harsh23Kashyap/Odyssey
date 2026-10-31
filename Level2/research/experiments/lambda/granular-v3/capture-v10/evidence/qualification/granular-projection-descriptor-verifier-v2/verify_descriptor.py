"""Verify a recorded successful projection using its recorded interpreter identity."""
import argparse,hashlib,importlib.util,json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
BASE='evidence/qualification/granular-projection-native-action-adapter-v4'
BASE_INVENTORY_SHA='ad9593ccb8cfe1182efc8951f540b40a38fdebba4501b37e510de7950791068a'
def need(ok,message):
 if not ok:raise ValueError(message)
def load_base(root):
 path=root/BASE/'inventory.json';need(hashlib.sha256(path.read_bytes()).hexdigest()==BASE_INVENTORY_SHA,'ORIGINAL_ADAPTER_INVENTORY_CHANGED');inventory=json.loads(path.read_bytes())
 def checked(ref):
  path=root/ref['path'];need('..'not in Path(ref['path']).parts and path.is_relative_to(root) and not any(p.is_symlink()for p in [path,*path.parents]),'SOURCE_PATH_SCOPE');raw=path.read_bytes();need(len(raw)==ref['bytes'] and hashlib.sha256(raw).hexdigest()==ref['sha256'],'ORIGINAL_FROZEN_SOURCE_CHANGED')
 for ref in inventory['files']:checked(ref)
 spec=importlib.util.spec_from_file_location('original_successful_projection_adapter',root/BASE/'adapter.py');base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base);return base,inventory

def execution_records(root,terminal_ref,base,inventory):
 terminal=json.loads(base.checked(root,terminal_ref));directory=root/terminal_ref['path'];need(directory.name=='terminal.json' and directory.parent.parent==root/'evidence/actions' and len(directory.parent.name)==32 and all(c in '0123456789abcdef'for c in directory.parent.name),'NATIVE_ACTION_PATH_REQUIRED');directory=directory.parent
 started=json.loads((directory/'started.json').read_bytes());child=json.loads((directory/'projected-native-equality-started.json').read_bytes());exited=json.loads((directory/'projected-native-equality-exit.json').read_bytes());argv=terminal.get('argv')
 need(isinstance(argv,list) and len(argv)==3 and isinstance(argv[0],str) and Path(argv[0]).is_absolute() and argv[1:]==['-B',str(root/base.PROOF/'validate.py')],'EXACT_RECORDED_PROOF_COMMAND_REQUIRED')
 need(terminal.get('status')=='SUCCEEDED' and terminal.get('operation')=='projected-native-equality' and terminal.get('exit_code')==0 and terminal.get('cwd')==str(root),'SUCCEEDED_NATIVE_ACTION_REQUIRED')
 need(started.get('status')=='STARTED' and started.get('action_id')==terminal.get('action_id')==directory.name and started.get('operation')==terminal['operation'] and started.get('inputs')==terminal.get('inputs') and started.get('argv')==argv and started.get('cwd')==str(root),'NATIVE_STARTED_TERMINAL_JOIN')
 need(child.get('status')=='STARTED' and child.get('argv')==exited.get('argv')==argv and child.get('cwd')==str(root) and exited.get('exit_code')==0,'NATIVE_SUBPROCESS_RECORD_JOIN')
 need(started['started_utc_ns']==terminal['started_utc_ns'],'NATIVE_ACTION_START_TIME_CHANGED')
 need(started['started_utc_ns']<=child['started_utc_ns']<=exited['completed_utc_ns']<=terminal['completed_utc_ns'],'NATIVE_RECORD_TIME_ORDER')
 for stream in ('stdout','stderr'):need(hashlib.sha256((directory/('projected-native-equality.'+stream+'.log')).read_bytes()).hexdigest()==exited[stream+'_sha256'],'SUBPROCESS_LOG_CHANGED')
  # Explicit original adapter and frozen proof/bound-plan input hashes, not the
 # verifier's interpreter path or a recreated ephemeral virtual environment.
 for path in (root/BASE/'adapter.py',root/base.PROOF/'validate.py',root/base.PROOF/'inventory.json',root/base.BOUND):
  actual=hashlib.sha256(path.read_bytes()).hexdigest();need(any(row.get('path')==str(path.resolve()) and row.get('sha256')==actual for row in terminal['inputs']),'ORIGINAL_ACTION_SOURCE_INPUT_MISSING')
 return terminal,{'recorded_interpreter':argv[0],'recorded_interpreter_exists_now':Path(argv[0]).exists(),'interpreter_recreated':False,'records':[base.reference(root,directory/name)for name in ('started.json','projected-native-equality-started.json','projected-native-equality-exit.json','projected-native-equality.stdout.log','projected-native-equality.stderr.log')]}

def descriptor(root,terminal_ref,derived_ref):
 root=Path(root).resolve();base,inventory=load_base(root);terminal,provenance=execution_records(root,terminal_ref,base,inventory);bound=base.load_bound(root)
 need(hashlib.sha256((root/'evidence/source/freeze.json').read_bytes()).hexdigest()==bound['current_source_sha256'],'CURRENT_SOURCE_FREEZE_CHANGED');need(derived_ref in terminal['outputs'],'DERIVED_OUTPUT_NOT_ACTION_BOUND');value=json.loads(base.checked(root,derived_ref))
 for ref in (value['raw_result_ref'],value['native_map_ref']):need(ref in terminal['outputs'],'ALL_RAW_OUTPUTS_ACTION_BOUND_REQUIRED');base.checked(root,ref)
 need(base.derive(root,root/value['raw_result_ref']['path'],root/value['native_map_ref']['path'],bound)==value,'FRESH_DERIVED_PROOF_CHANGED')
 return {'composition_inventory_ref':bound['bundle_inventory_ref'],'staged_pointer_ref':bound['genuine_pointer_ref'],'action_terminal_ref':terminal_ref,'proof_artifact_ref':derived_ref,'scope':'PROJECTED_FOUNDATION_ONLY_NOT_INSTALL_AUTHORIZATION','execution_provenance':provenance}
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--terminal-ref',required=True,type=Path);p.add_argument('--derived-ref',required=True,type=Path);p.add_argument('--output',required=True,type=Path);args=p.parse_args();result=descriptor(ROOT,json.loads(args.terminal_ref.read_bytes()),json.loads(args.derived_ref.read_bytes()));output=args.output if args.output.is_absolute()else ROOT/args.output;need(output.is_relative_to(HERE) and '..'not in output.parts and all(not x.is_symlink()for x in [output,*output.parents]),'OUTPUT_SCOPE')
 with output.open('x')as f:json.dump(result,f,sort_keys=True,indent=2);f.write('\n')
