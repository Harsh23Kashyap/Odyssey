"""Root may capture a fresh source-install context for necessary local repair BEFORE scientific qualification; no installation."""
import argparse,json
from pathlib import Path
from protocol import *
def build(root,output,projected_proof_ref):
 root=Path(root).resolve();output=core.safe(root,output);need(output.relative_to(root).is_relative_to('evidence/qualification/prequalification-controller-repair-contexts') and not output.parent.exists(),'NEW_CONTEXT_DIRECTORY_REQUIRED');need(free(root)>=MIN_FREE,'APPROVED_DISK_HEADROOM_REQUIRED')
 with core.campaign_lock(root):
  plan,authority=source_authority(root,projected_proof_ref)
  import campaign,archive
  for name in GATES:campaign.require_gate(root,name)
  repair_resolution=validate_repair_resolution(root,plan)
  budget=fresh_budget(root);current_source=archive.verify_sources(root);paths=protected_paths(root);before=capture_state(root,paths);operations=[];unchanged=[]
  for item in plan['source_files']:
   core.checked(root,item['candidate_ref']);
   if item['before_ref']is not None:core.checked(root,item['before_ref'])
   if item['active_path'] in plan['changed_paths']:
    need(item['active_path'].startswith('python/'),'AUXILIARY_ROLE_PROMOTION_FORBIDDEN');operations.append({'target':item['active_path'],'before_expected':item['before_ref'],'after_candidate_ref':item['candidate_ref'],'operation':'REPLACE'if item['before_ref']is not None else 'CREATE'})
   else:unchanged.append(item['before_ref'])
  pointer_target='python/calibration_epoch_auditor_review.json';operations.append({'target':pointer_target,'before_expected':core.reference(root,core.safe(root,pointer_target)),'after_candidate_ref':authority['staged_pointer_ref'],'operation':'REPLACE'})
  need(all(core.state(root,row)in ('BEFORE','UNCHANGED')for row in operations),'SOURCE_BASELINE_CHANGED');need([r['target'] for r in operations]==plan['changed_paths']+[pointer_target],'OPERATION_ORDER_CHANGED');need(capture_state(root,paths)==before,'STATE_CHANGED_DURING_CONTEXT_CAPTURE')
  value={'schema_version':1,'status':'CAPTURED_PRE_QUALIFICATION_CONTROLLER_REPAIR_CONTEXT_NOT_CLOUD_ADMISSION','purpose':PURPOSE,'scientific_gate_waiver':False,'repair_resolution':repair_resolution,'post_repair_gates':{name:'REQUIRES_POST_REPAIR_NATIVE_VALIDATION'for name in POST_REPAIR_GATES},'source_authority':authority,'operations':operations,'unchanged_before_refs':unchanged,'protected_paths':{k:str(p.relative_to(root)) for k,p in paths.items()},'captured_state':before,'budget_snapshot':budget,'source_freeze_sha256':current_source,'original_freeze_ref':core.reference(root,core.safe(root,'evidence/source/freeze.json')),'builder_ref':core.reference(root,Path(__file__).resolve()),'installer_ref':core.reference(root,HERE/'install.py'),'transaction_core_ref':core.reference(root,HERE/'transaction_core.py'),'protocol_ref':core.reference(root,HERE/'protocol.py'),'calibration_completion_required_for_local_repair':False,'all_query_attempts_settled':True,'auditor_accounting_metadata_preserved_not_resolved':True,'new_source_freeze_or_gates_issued':False,'W_T_role_promotion_included':False}
  need(free(root)>=MIN_FREE,'APPROVED_DISK_HEADROOM_REQUIRED');core.create(output,encoded(value));return core.reference(root,output)
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--output',required=True);p.add_argument('--projected-proof',required=True);p.add_argument('--projected-proof-sha256',required=True);a=p.parse_args();deny_external_and_reserve(a.root);print(json.dumps(build(a.root,a.output,dict(core.reference(a.root,core.safe(a.root,a.projected_proof)),sha256=a.projected_proof_sha256)),sort_keys=True,indent=2))
