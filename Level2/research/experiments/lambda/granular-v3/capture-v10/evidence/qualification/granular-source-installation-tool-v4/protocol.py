"""Future-only exact auxiliary source install context; no context is created on import."""
import hashlib,importlib.util,json,os,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];MIN_FREE=51539607552
BINDINGS_SHA='e7f73202650a532027c28754f065035736b0a400739f1d0ab3c7c171608314c5'
CORE_SHA='8fe7521665c940ccabbd9e9778cebdddc4c20ad9bbf537becea7dc663f1eff2e'
COMPOSITION='evidence/qualification/granular-complete-controller-model-successor-v4'
COMPOSITION_SHA='47a74d7b6cddb6b6babd257ee16bb7c0dc9586b411b109e9810afa8cbb059859'
CONTRACT_REVIEW='evidence/qualification/granular-finite63-source-review-v4/source-compatibility-review.json';REVIEW_SHA='97beddaf3e5e196df52af6d1c14119ba60396142454d0850b851a6b3078cb61c'
POINTER='evidence/qualification/granular-finite63-source-review-v4/review-pointer.staged.json';POINTER_SHA='d3b8438035b4369636161b267f4f5f014db81c67c97b6d58f1fd81b36f5963c0'
INDEPENDENT='evidence/qualification/granular-finite63-independent-parser-review-v4/review.json';INDEPENDENT_SHA='234e17a92e66a68c4d29794a93648f67449c206dfe89cf84f51f98782370ee6a'
BLOCKS=('readiness','stress','calibration','overhead','faults','auxiliary','discovery')
GATES=('references','verify-local','freeze-source','build','inputs','input-heads','forecast','deploy','readiness','stress','platform-readiness','platform-stress','operator-mapping','calibration','platform-calibration','qualification')
def need(ok,code):
 if not ok:raise ValueError(code)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def encoded(value):return (json.dumps(value,sort_keys=True,indent=2)+'\n').encode()
def load_core():
 path=HERE/'transaction_core.py';need(sha(path.read_bytes())==CORE_SHA,'EXACT_REVIEWED_TRANSACTION_CORE_CHANGED');spec=importlib.util.spec_from_file_location('auxiliary_install_transaction_core',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
core=load_core()
def free(root):
 s=os.statvfs(root);return s.f_bavail*s.f_frsize
def source_authority(root,projected_proof_ref):
 need(all(isinstance(v,str)and v for v in (BINDINGS_SHA,CONTRACT_REVIEW,REVIEW_SHA,POINTER,POINTER_SHA,INDEPENDENT,INDEPENDENT_SHA)),'V4_ACTUAL_FINITE_REVIEW_BINDINGS_NOT_YET_ISSUED')
 root=Path(root).resolve();binding_raw=(HERE/'source-bindings.json').read_bytes();need(sha(binding_raw)==BINDINGS_SHA,'EXACT_SOURCE_BINDING_SET_CHANGED');bindings=json.loads(binding_raw)
 for ref in bindings['refs']:core.checked(root,ref)
 need(core.sha((root/COMPOSITION/'inventory.json').read_bytes())==COMPOSITION_SHA,'FROZEN_COMPOSITION_CHANGED')
 inventory=json.loads((root/COMPOSITION/'inventory.json').read_bytes())
 for ref in inventory['files']:core.checked(root,ref)
 review_path=core.safe(root,CONTRACT_REVIEW);pointer_path=core.safe(root,POINTER);independent_path=core.safe(root,INDEPENDENT)
 need(sha(review_path.read_bytes())==REVIEW_SHA and sha(pointer_path.read_bytes())==POINTER_SHA and sha(independent_path.read_bytes())==INDEPENDENT_SHA,'ACTUAL_SOURCE_REVIEW_CHANGED')
 review=json.loads(review_path.read_bytes());pointer=json.loads(pointer_path.read_bytes());independent=json.loads(independent_path.read_bytes());contract_path=root/COMPOSITION/'candidate/python/calibration_epoch_auditor_contract.json';contract_ref=core.reference(root,contract_path);canonical=dict(contract_ref,path='python/calibration_epoch_auditor_contract.json')
 need(review.get('status')=='BOUNDED_GO_FOR_CALIBRATION_EPOCH_AUDITOR_SOURCE_COMPATIBILITY_NOT_CLOUD_ADMISSION' and review.get('source_contract_ref')==canonical,'SOURCE_REVIEW_CONTRACT_JOIN')
 need(pointer=={'review_ref':core.reference(root,review_path)},'ACTUAL_POINTER_JOIN')
 candidate=json.loads((root/COMPOSITION/'composition.json').read_bytes());rows=[{'active_path':x['active_path'],'candidate_ref':x['candidate_ref'],'before_ref':x['before_ref']}for x in candidate['source_files']]
 changed=[x['active_path']for x in rows if x['before_ref']is None or x['before_ref']['sha256']!=x['candidate_ref']['sha256']]
 need(len(rows)==66 and len(changed)==20,'EXACT_SOURCE_SCOPE_CHANGED')
 need([x['active_path']for x in rows if x['before_ref']is None]==['python/model_production_adapter/population.py','python/model_production_adapter/population_assembler.py'],'EXACT_TWO_NEW_SOURCE_PATHS')
 validate_projected_proof(root,projected_proof_ref,core.reference(root,root/COMPOSITION/'inventory.json'),core.reference(root,pointer_path))
 plan={'source_files':rows,'changed_paths':changed}
 return plan,{'composition_inventory_ref':core.reference(root,root/COMPOSITION/'inventory.json'),'source_contract_review_ref':core.reference(root,review_path),'staged_pointer_ref':core.reference(root,pointer_path),'independent_source_review_ref':core.reference(root,independent_path),'source_bindings_ref':core.reference(root,HERE/'source-bindings.json'),'projected_native_proof_ref':projected_proof_ref}

def validate_projected_proof(root,projected_proof_ref,inventory_ref,pointer_ref):
 core.checked(root,projected_proof_ref);proof=json.loads(core.safe(root,projected_proof_ref['path']).read_bytes())
 need(proof.get('composition_inventory_ref')==inventory_ref and proof.get('staged_pointer_ref')==pointer_ref,'PROJECTED_PROOF_SUBJECT_JOIN')
 for name in ('action_terminal_ref','proof_artifact_ref'):core.checked(root,proof[name])
 terminal=json.loads(core.safe(root,proof['action_terminal_ref']['path']).read_bytes());need(terminal.get('status')=='SUCCEEDED','ACTUAL_PROJECTED_ACTION_REQUIRED')
 artifact=json.loads(core.safe(root,proof['proof_artifact_ref']['path']).read_bytes());need(artifact.get('native_input_count')==24413 and artifact.get('native_inputs_equal')is True and artifact.get('composition_inventory_ref')==proof['composition_inventory_ref']and artifact.get('staged_pointer_ref')==proof['staged_pointer_ref'],'ACTUAL_PROJECTED_NATIVE_EQUALITY_REQUIRED')
 need(proof['proof_artifact_ref']in terminal.get('outputs',[]),'PROJECTED_ARTIFACT_NOT_ACTION_BOUND')

def nonreserve(root,path):
 root=Path(root).resolve();path=Path(path);relative=path.relative_to(root) if path.is_absolute() else path
 need(str(relative) not in ('evidence/raw/reserve.jsonl','evidence/raw/confirmation.jsonl'),'SOURCE_INSTALL_PROTECTED_LEDGER_FORBIDDEN')
 return core.safe(root,str(relative))

def deny_external_and_reserve(root):
 root=Path(root).resolve()
 def audit(event,args):
  if event in ('socket.connect','subprocess.Popen','os.system'):raise RuntimeError('SOURCE_INSTALL_EXTERNAL_BOUNDARY_FORBIDDEN')
  if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
   path=Path(os.fsdecode(args[0])).absolute()
   need(tuple(path.parts[-3:])not in (('evidence','raw','reserve.jsonl'),('evidence','raw','confirmation.jsonl')),'SOURCE_INSTALL_PROTECTED_LEDGER_FORBIDDEN')
   if path.is_relative_to(root):nonreserve(root,path)
 sys.addaudithook(audit)

def protected_paths(root):
 paths=core.invariant_paths(root)
 for path in paths.values():nonreserve(root,path)
 for name in ('config/campaign.json','evidence/source/freeze.json','evidence/build/manifest.json','evidence/qualification/telemetry-allocation-x86.json'):paths['static:'+name]=core.safe(root,name)
 for name in GATES:
  path=core.safe(root,'evidence/gates/'+name+'.json');paths['gate:'+name]=path
  if path.is_file():
   gate=json.loads(path.read_bytes());need(isinstance(gate.get('receipt_path'),str),'GATE_RECEIPT_PATH_REQUIRED');paths['gate-receipt:'+name]=nonreserve(root,gate['receipt_path'])
 return paths

def capture_state(root,paths):
 for path in paths.values():nonreserve(root,path)
 snapshot=core.snapshot(root,paths);counts={}
 for block in BLOCKS:
  path=paths[block];rows=[json.loads(line) for line in path.read_bytes().splitlines()] if path.is_file() else []
  dispatched=[r['attempt_id']for r in rows if r.get('record_type')=='DISPATCH'];settled=[r['attempt_id']for r in rows if r.get('record_type')in ('OUTCOME','RESOLUTION')];need(len(dispatched)==len(set(dispatched))and len(settled)==len(set(settled))and set(dispatched)==set(settled),'SOURCE_INSTALL_PENDING_OR_ORPHAN_ATTEMPT')
  counts[block]={kind:sum(r.get('record_type')==kind for r in rows) for kind in ('DISPATCH','OUTCOME','RESOLUTION')}
 return {'protected_snapshot':snapshot,'ledger_counts':counts,'ack_absent':True,'reserve_or_confirmation_ledger_read':False}

def fresh_budget(root):
 import controller
 config=json.loads(core.safe(root,'config/campaign.json').read_bytes())
 for related in controller.campaign_roots(root,config):
  for block in ('reserve','confirmation'):
   path=Path(related)/'evidence/raw'/(block+'.jsonl');need(not path.exists()and not path.is_symlink(),'PROTECTED_LEDGER_MUST_REMAIN_ABSENT')
 return controller.shared_budget_summary(root,config)

SOURCE_DIRS=('.cargo','python','src','crates','tests','config','schemas','vendor')
SOURCE_ROOT_FILES=('Cargo.toml','Cargo.lock','requirements.txt','requirements-control.txt')
def automatic_source_names(root):
 names=set()
 for relative in SOURCE_DIRS:
  directory=core.safe(root,relative)
  if not directory.exists():continue
  need(directory.is_dir(),'SOURCE_NAMESPACE_NOT_DIRECTORY')
  for path in directory.rglob('*'):
   rel=path.relative_to(root)
   if '__pycache__'in rel.parts or 'target'in rel.parts or path.name.endswith('.pyc'):continue
   need(not path.is_symlink(),'TRANSACTION_SOURCE_NAMESPACE_SYMLINK')
   if path.is_file():core.safe(root,str(rel));names.add(str(rel))
 for relative in SOURCE_ROOT_FILES:
  path=core.safe(root,relative)
  if path.exists():need(path.is_file(),'SOURCE_ROOT_NOT_FILE');names.add(relative)
 return names

def validate_original_source_transaction(root,context,rows):
 """Fresh original byte proof with exact transaction exceptions, no active imports."""
 freeze_ref=context['original_freeze_ref'];need(freeze_ref['path']=='evidence/source/freeze.json'and freeze_ref['sha256']==context['source_freeze_sha256'],'ORIGINAL_FREEZE_IDENTITY')
 freeze=json.loads(core.checked(root,freeze_ref));artifacts=freeze['artifacts'];original={x['path']:x for x in artifacts};need(len(original)==len(artifacts),'DUPLICATE_FROZEN_SOURCE')
 targets={x['target']:x for x in rows};need(len(targets)==len(rows),'DUPLICATE_TRANSACTION_TARGET')
 for target,row in targets.items():
  if row['before_expected']is None:need(target not in original,'CREATE_WAS_ORIGINAL_SOURCE')
  else:
   need(target in original,'TARGET_NOT_ORIGINAL_SOURCE');old=original[target];need(row['before_expected']=={'path':target,'bytes':old['bytes'],'sha256':old['sha256']},'TARGET_ORIGINAL_FREEZE_MISMATCH')
  core.state(root,row);core.checked(root,row['after_candidate_ref'])
  live=core.safe(root,target)
  if live.exists():need(core.reference(root,live)in (row['before_expected'],dict(row['after_candidate_ref'],path=target)),'TRANSACTION_TARGET_SIZE_OR_BYTES_CHANGED')
 for name,item in original.items():
  # Archive snapshots are immutable even when the corresponding live target changes.
  core.checked(root,{'path':item['archived_path'],'bytes':item['bytes'],'sha256':item['sha256']})
  if name not in targets:core.checked(root,{'path':name,'bytes':item['bytes'],'sha256':item['sha256']})
 original_auto={name for name in original if Path(name).parts[0]in SOURCE_DIRS or name in SOURCE_ROOT_FILES}
 expected=set(original_auto)
 for target,row in targets.items():
  if row['before_expected']is None and core.safe(root,target).exists():expected.add(target)
 need(automatic_source_names(root)==expected,'TRANSACTION_SOURCE_NAMESPACE_CHANGED')
 return {'original_source_files':len(original),'transaction_targets':len(rows),'proof':'FRESH_FULL_BYTES_WITH_EXACT_BEFORE_AFTER_EXCEPTIONS'}

def validate_context(root,path,expected_sha,resume=None):
 root=Path(root).resolve();path=core.safe(root,str(Path(path).relative_to(root)) if Path(path).is_absolute() else path);raw=path.read_bytes();need(sha(raw)==expected_sha,'INSTALL_CONTEXT_CHANGED');context=json.loads(raw)
 need(context.get('status')=='CAPTURED_FUTURE_GRANULAR_SOURCE_INSTALL_CONTEXT_NOT_INSTALL_AUTHORIZATION','CONTEXT_SCOPE')
 if resume:
  need(len(resume)==32 and all(c in '0123456789abcdef' for c in resume),'INSTALL_RESUME_ID');need(not core.safe(root,'evidence/qualification/calibration-source-installations/'+resume+'/terminal.json').exists(),'INSTALL_TERMINAL_TRANSACTION_CANNOT_RESUME')
 need(fresh_budget(root)==context['budget_snapshot'],'FRESH_BUDGET_CHANGED');plan,authority=source_authority(root,context['source_authority']['projected_native_proof_ref']);need(context['source_authority']==authority,'CONTEXT_AUTHORITY_CHANGED')
 for field,name in (('builder_ref','build_context.py'),('installer_ref','install.py'),('transaction_core_ref','transaction_core.py'),('protocol_ref','protocol.py')):
  need(context.get(field)==core.reference(root,HERE/name),'EXACT_TOOL_CONTEXT_CHANGED:'+field)
 rows=context['operations'];validate_original_source_transaction(root,context,rows);expected_names=plan['changed_paths']+['python/calibration_epoch_auditor_review.json'];need([r['target'] for r in rows]==expected_names and len(rows)==21,'EXACT_TWENTY_ONE_SOURCE_OPERATIONS_REQUIRED')
 source_rows={r['active_path']:r for r in plan['source_files']}
 pointer_before=core.reference(root,root/'evidence/qualification/granular-complete-controller-model-successor-v1/history/calibration_epoch_auditor_review.json');pointer_before=dict(pointer_before,path='python/calibration_epoch_auditor_review.json')
 for row in rows:
  need(set(row)=={'target','before_expected','after_candidate_ref','operation'} and row['operation']==('REPLACE'if row['before_expected']is not None else 'CREATE'),'EXACT_SOURCE_ROW_FIELDS')
  expected_after=authority['staged_pointer_ref'] if row['target']=='python/calibration_epoch_auditor_review.json' else source_rows[row['target']]['candidate_ref']
  expected_before=pointer_before if row['target']=='python/calibration_epoch_auditor_review.json' else source_rows[row['target']]['before_ref']
  need(row['after_candidate_ref']==expected_after and row['before_expected']==expected_before,'ROW_NOT_BOUND_TO_REVIEWED_COMPOSITION')
  core.checked(root,row['after_candidate_ref']);need(core.state(root,row) in ('BEFORE','UNCHANGED') or resume,'INSTALL_BEFOREIMAGE_MISMATCH')
 need(context['unchanged_before_refs']==[r['before_ref'] for r in plan['source_files'] if r['active_path'] not in plan['changed_paths']],'UNCHANGED_SOURCE_REF_SET_CHANGED')
 for ref in context['unchanged_before_refs']:core.checked(root,ref)
 paths=protected_paths(root);need({name:str(p.relative_to(root)) for name,p in paths.items()}==context['protected_paths'],'PROTECTED_PATH_SET_CHANGED');need(capture_state(root,paths)==context['captured_state'],'PROTECTED_STATE_OR_COUNTS_CHANGED')
 return context,rows,paths,core.reference(root,path)
