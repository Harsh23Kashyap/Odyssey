"""Seven-operation context successor; source-only until actual review/proof exist."""
import argparse,importlib.util,json,sys
from unittest.mock import patch
from pathlib import Path
from bind import ROOT,HERE,need,checked,ref,canonical,path
from subjects import configure_bound,load_bound,resolve_composition
import run_proof
PROTOCOL='evidence/qualification/prequalification-controller-repair-installation-tool-v2/protocol.py'
PROTOCOL_SHA='d1ce7fdb23df83d165606cf2f111f57e09a71b75ab1b4bd88593253ec98334d4'
def protocol(root):
 import hashlib
 raw=path(root,PROTOCOL).read_bytes();need(hashlib.sha256(raw).hexdigest()==PROTOCOL_SHA,'EXACT_FULL_SOURCE_GUARD_PROTOCOL_CHANGED')
 spec=importlib.util.spec_from_file_location('original_source_body_guard',root/PROTOCOL);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def authority(root,bound,expected,descriptor_ref):
 configure_bound(bound,expected);plan=load_bound(root);resolve_composition(root,plan);descriptor=json.loads(checked(root,descriptor_ref))
 need(descriptor==run_proof.descriptor(bound,expected,descriptor['action_terminal_ref']),'GENUINE_ACTUAL_PROOF_DESCRIPTOR_REQUIRED')
 rows=[{'target':r['target'],'before_expected':r['before_ref'],'after_candidate_ref':r['after_ref'],'operation':'REPLACE'}for r in plan['changed_source_rows']]
 rows.append({'target':'python/calibration_epoch_auditor_review.json','before_expected':plan['baseline_pointer_ref'],'after_candidate_ref':plan['genuine_pointer_ref'],'operation':'REPLACE'})
 need(len(rows)==7 and {r['target']for r in rows}=={'python/worker_roles.py','python/calibration_epoch_admission.py','python/calibration_epoch_auditor_contract.json','python/calibration_epoch_auditor_review.json','python/controller.py','python/model_production_adapter/runtime/adapter-pins.json','python/platform_logs.py'},'EXACT_SEVEN_SOURCE_OPERATIONS_REQUIRED')
 return plan,rows
def capture(root,bound,expected,descriptor_ref,output):
 root=Path(root).resolve();p=protocol(root);sys.path.insert(0,str(root/'python'))
 import campaign,archive
 relative=Path(output);need(relative.is_relative_to('evidence/qualification/worker-role-timing-platform-install-contexts')and relative.name=='context.json','INSTALL_CONTEXT_NAMESPACE');dest=path(root,output);need(not dest.parent.exists(),'EXCLUSIVE_NEW_INSTALL_CONTEXT')
 with p.core.campaign_lock(root):
  plan,rows=authority(root,bound,expected,descriptor_ref)
  for name in p.GATES:campaign.require_gate(root,name)
  need(archive.verify_sources(root)==plan['baseline_source_freeze_ref']['sha256'],'ACTUAL_CURRENT_SOURCE_REQUIRED')
  for row in rows:need(p.core.reference(root,path(root,row['target']))==row['before_expected'],'INSTALL_FRESH_BEFOREIMAGE_REQUIRED')
  paths=p.protected_paths(root);state=p.capture_state(root,paths);budget=p.fresh_budget(root)
  context={'status':'CAPTURED_EXACT_SEVEN_SOURCE_REPAIR_CONTEXT_NOT_APPROVAL','bound_plan':bound,'bound_plan_sha256':expected,'descriptor_ref':descriptor_ref,'original_freeze_ref':plan['baseline_source_freeze_ref'],'source_freeze_sha256':plan['baseline_source_freeze_ref']['sha256'],'operations':rows,'captured_state':state,'budget_snapshot':budget,'guard_protocol_ref':ref(root,PROTOCOL),'context_tool_ref':ref(root,str(Path(__file__).resolve().relative_to(root))),'source_authority':{'inventory_ref':plan['bundle_inventory_ref'],'review_ref':plan['genuine_source_review_ref'],'pointer_ref':plan['genuine_pointer_ref'],'parser_ref':plan['independent_parser_ref']},'scientific_gates_waived':False}
  p.validate_original_source_transaction(root,context,rows)
  need(p.capture_state(root,paths)==state and p.fresh_budget(root)==budget,'STATE_CHANGED_DURING_CONTEXT_CAPTURE')
  p.core.create(dest,canonical(context));return ref(root,output)
def validate_context(root,context_ref,resume=None):
 p=protocol(root);context=json.loads(checked(root,context_ref));need(context.get('status')=='CAPTURED_EXACT_SEVEN_SOURCE_REPAIR_CONTEXT_NOT_APPROVAL'and context.get('scientific_gates_waived')is False,'EXACT_CONTEXT_SCOPE')
 need(context['guard_protocol_ref']==ref(root,PROTOCOL)and context['context_tool_ref']==ref(root,str(Path(__file__).resolve().relative_to(root))),'EXACT_CONTEXT_TOOLS_CHANGED')
 plan,rows=authority(root,context['bound_plan'],context['bound_plan_sha256'],context['descriptor_ref']);need(rows==context['operations'],'INSTALL_OPERATION_CHANGED')
 p.validate_original_source_transaction(root,context,rows) # FULL current+archived bodies and exact BEFORE/AFTER/namespace even during partial resume.
 need(p.capture_state(root,p.protected_paths(root))==context['captured_state']and p.fresh_budget(root)==context['budget_snapshot'],'INSTALL_PROTECTED_STATE_OR_BUDGET_CHANGED')
 if not resume:
  for row in rows:need(p.core.state(root,row)=='BEFORE','INSTALL_BEFOREIMAGE_NOT_EXACT')
 return context,rows,p
def execute(root,context_ref,review_ref,resume=None):
 root=Path(root).resolve();p=protocol(root)
 with p.core.campaign_lock(root):
  context,rows,p=validate_context(root,context_ref,resume);review=json.loads(checked(root,review_ref))
  need(review.get('status')=='ROOT_APPROVED_EXACT_SEVEN_SOURCE_REPAIR_CONTEXT'and review.get('context_ref')==context_ref and review.get('tool_ref')==context['context_tool_ref']and review.get('source_authority')==context['source_authority'],'ACTUAL_EXACT_ROOT_INSTALL_REVIEW_REQUIRED')
  original_snapshot=p.core.snapshot
  def full_body_snapshot(selected,paths):
   p.validate_original_source_transaction(selected,context,rows)
   return original_snapshot(selected,paths)
  # The original snapshot stays real; fullbodyguard also runs immediately before terminal, including all-AFTER resumes.
  with patch.object(p.core,'snapshot',side_effect=full_body_snapshot):
   result=p.core.transaction(root,rows,p.protected_paths(root),{'actual_review_ref':review_ref,'context_ref':context_ref,'source_authority':context['source_authority']},resume=resume)
  return result
if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--root',type=Path,required=True);parser.add_argument('--bound-plan');parser.add_argument('--bound-plan-sha256');parser.add_argument('--proof-descriptor-ref',type=Path);parser.add_argument('--output');parser.add_argument('--context-ref',type=Path);parser.add_argument('--root-review-ref',type=Path);parser.add_argument('--apply',action='store_true');parser.add_argument('--resume');a=parser.parse_args();root=a.root.resolve();protocol(root).deny_external_and_reserve(root)
 def doc(name):return json.loads(path(root,str(name)).read_bytes())
 if a.output:
  need(not a.apply and a.bound_plan and a.bound_plan_sha256 and a.proof_descriptor_ref,'ACTUAL_BOUND_PROOF_REQUIRED');result=capture(root,a.bound_plan,a.bound_plan_sha256,doc(a.proof_descriptor_ref),a.output)
 elif a.apply:
  need(a.context_ref and a.root_review_ref,'ACTUAL_CONTEXT_AND_ROOT_REVIEW_REQUIRED');result=execute(root,doc(a.context_ref),doc(a.root_review_ref),a.resume)
 else:
  need(a.context_ref,'CONTEXT_INSPECT_REQUIRED');p=protocol(root)
  with p.core.campaign_lock(root):context,rows,_=validate_context(root,doc(a.context_ref),a.resume)
  result={'status':'READ_ONLY_EXACT_SEVEN_SOURCE_CONTEXT_VALIDATED_NOT_INSTALLED','operations':len(rows)}
 print(json.dumps(result,sort_keys=True,indent=2))
