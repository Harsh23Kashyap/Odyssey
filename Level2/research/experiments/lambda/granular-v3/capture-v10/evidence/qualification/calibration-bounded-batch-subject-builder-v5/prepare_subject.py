"""Prepare a proposal from actual admitted evidence; never approve or resume it."""
import argparse,ast,copy,hashlib,importlib.util,json,sys,uuid
from pathlib import Path
RUNNER='evidence/qualification/calibration-bounded-batch-resume-v5/resume_batch.py'
RUNNER_SHA='316abdd09ba1271079a8a95f75620c3ad9fc745450ae8ae833c7ab43c795d28a'
GATES=('verify-local','freeze-source','build','forecast','inputs','input-heads','references','deploy','readiness','stress','platform-readiness','platform-stress','operator-mapping')

def need(ok,code):
 if not ok:raise ValueError(code)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def reference(root,path):
 path=Path(path);path=path if path.is_absolute() else root/path
 need(path.is_relative_to(root),'SUBJECT_REF_OUTSIDE_ROOT');relative=path.relative_to(root)
 need('..' not in relative.parts and not any('reserve' in p.lower() or 'confirmation' in p.lower() for p in relative.parts),'SUBJECT_PROTECTED_PATH')
 current=root
 for part in relative.parts:current/=part;need(not current.is_symlink(),'SUBJECT_REF_SYMLINK')
 raw=path.read_bytes();return {'path':str(relative),'bytes':len(raw),'sha256':sha(raw)}

def load_runner(root):
 path=root/RUNNER;need(sha(path.read_bytes())==RUNNER_SHA,'SUBJECT_RUNNER_CHANGED')
 spec=importlib.util.spec_from_file_location('subject_builder_pinned_runner',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def capture_preflight(runner,source):
 """Execute pinned native preflight, deferring only comparison to not-yet-built hash.

 The frozen routine ends with need(digest(encoded(state))==subject[...]) then
 return cfg. A proposal has no expected state hash yet. All preceding native
 checks remain identical; only return the measured state to form that hash.
 """
 tree=ast.parse(source);original=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='native_preflight');node=copy.deepcopy(original)
 expected=ast.parse("need(digest(encoded(state))==subject['native_state_sha256'],'ONE_CALL_NATIVE_STATE_CHANGED')").body[0]
 need(ast.dump(node.body[-2],include_attributes=False)==ast.dump(expected,include_attributes=False),'SUBJECT_PREFLIGHT_TERMINAL_CHECK_CHANGED')
 need(ast.dump(node.body[-1],include_attributes=False)==ast.dump(ast.parse('return cfg').body[0],include_attributes=False),'SUBJECT_PREFLIGHT_RETURN_CHANGED')
 node.body[-2:]=ast.parse('return cfg,state').body
 env=dict(runner.__dict__);exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'pinned_native_preflight_for_subject','exec'),env)
 return env['native_preflight']

def collect_context(root,campaign,runner):
 """Current controller refs and separately mapped pinned runtime refs."""
 metadata,actual_refs=runner.runtime_metadata(root)
 paths={RUNNER,runner.CONDITIONS}
 for gate_name in GATES:
  path=campaign.gate_path(root,gate_name);need(path.is_file() and not path.is_symlink(),'SUBJECT_ACTUAL_GATE_REQUIRED:'+gate_name)
  gate=json.loads(path.read_bytes());paths.add(str(path.relative_to(root)));paths.add(gate['receipt_path'])
 refs=actual_refs+[reference(root,name) for name in sorted(paths)]
 by_path={}
 for ref in refs:
  runner.checked(root,ref);need(ref['path'] not in by_path or by_path[ref['path']]==ref,'SUBJECT_CONTEXT_IDENTITY_CONFLICT');by_path[ref['path']]=ref
 return metadata,[by_path[p]for p in sorted(by_path)]


def verify_independent_assessment(root,runner,assessment_ref):
 """Bind a substantive single-attempt assessment, without inventing completeness."""
 assessment=json.loads(runner.checked(root,assessment_ref))
 review_ref=assessment.get('independent_review_ref')
 need(isinstance(review_ref,dict),'BATCH_SUBJECT_INDEPENDENT_ASSESSMENT_REVIEW_REQUIRED')
 review=json.loads(runner.checked(root,review_ref))
 subject={k:v for k,v in assessment.items() if k!='independent_review_ref'}
 need(review.get('status')=='INDEPENDENT_REVIEW_OF_FIRST_CALIBRATION_CALL_FOR_BOUNDED_CONTINUATION' and review.get('assessment_subject_sha256')==runner.digest(runner.encoded(subject)) and review.get('decision')=='ALLOW_BOUNDED_CONTINUATION_WITH_NATIVE_STOPPING_RULES','BATCH_SUBJECT_ASSESSMENT_REVIEW_NOT_BOUND')
 need(assessment.get('scope')=='SINGLE_CALIBRATION_ATTEMPT_ONLY','BATCH_SUBJECT_ASSESSMENT_SCOPE')
 roles=assessment.get('evidence_roles');required={'outcome','trace_integrity','archive','platform_report_reconciliation'}
 need(isinstance(roles,dict) and set(roles)==required,'BATCH_SUBJECT_PER_ATTEMPT_EVIDENCE_ROLES_REQUIRED')
 evidence=assessment.get('outcome_evidence_refs',[]);deferred=[]
 for role,item in roles.items():
  need(isinstance(item,dict),'BATCH_SUBJECT_EVIDENCE_ROLE_FORMAT')
  availability=item.get('availability')
  need(availability in ('MEASURED','PARTIAL','NOT_PRESENT_IN_NATIVE_OUTCOME','DEFERRED'),'BATCH_SUBJECT_EVIDENCE_AVAILABILITY')
  refs=item.get('refs',[]);need(isinstance(refs,list),'BATCH_SUBJECT_EVIDENCE_REFS')
  if availability in ('MEASURED','PARTIAL'):need(bool(refs),'BATCH_SUBJECT_RECORDED_EVIDENCE_REF_REQUIRED')
  else:
   need(bool(item.get('reason')),'BATCH_SUBJECT_DEFERRED_REASON_REQUIRED');deferred.append(role)
  for ref in refs:
   need(ref in evidence,'BATCH_SUBJECT_ROLE_REF_NOT_IN_ASSESSMENT');runner.checked(root,ref)
 need(roles['outcome']['availability']=='MEASURED','BATCH_SUBJECT_ACTUAL_OUTCOME_REQUIRED')
 native_outcomes=[]
 for ref in roles['outcome'].get('refs',[]):
  value=json.loads(runner.checked(root,ref))
  if isinstance(value,dict) and value.get('record_type')=='OUTCOME':native_outcomes.append(value)
 need(len(native_outcomes)==1,'BATCH_SUBJECT_ONE_NATIVE_OUTCOME_REQUIRED')
 outcome=native_outcomes[0]
 need(outcome.get('attempt_id')==assessment.get('first_call_attempt_id') and outcome.get('block')=='calibration','BATCH_SUBJECT_NATIVE_OUTCOME_JOIN')
 if outcome.get('platform'):
  need(roles['platform_report_reconciliation']['availability'] in ('MEASURED','PARTIAL'),'BATCH_SUBJECT_EXISTING_NATIVE_PLATFORM_EVIDENCE_REQUIRED')
 need(review.get('deferred_roles')==sorted(deferred),'BATCH_SUBJECT_DEFERRED_ROLES_NOT_REVIEWED')
 return assessment

def propose(root,runner,campaign,controller,run_id,max_new_attempts,assessment_ref,previous_assessment_ref,previous_independent_ref):
 runner.require_clean(root);runner.require_restored_cache(root,campaign.configuration(root))
 metadata,refs=collect_context(root,campaign,runner)
 conditions_ref=reference(root,runner.CONDITIONS);need(conditions_ref['sha256']==runner.CONDITIONS_SHA,'SUBJECT_CONDITIONS_CHANGED')
 conditions=json.loads(runner.checked(root,conditions_ref));runner.checked(root,conditions['controller_ref'])
 need(reference(root,'evidence/control/stop-request.json')==conditions['stop_request_ref'],'SUBJECT_ORIGINAL_STOP_CHANGED')
 subject={'schema_version':1,'run_id':run_id,'max_new_attempts':max_new_attempts,'first_call_assessment_ref':assessment_ref,'previous_batch_assessment_ref':previous_assessment_ref,'previous_batch_independent_ref':previous_independent_ref,'runner_ref':reference(root,RUNNER),'conditions_ref':conditions_ref,'stop_request_ref':reference(root,'evidence/control/stop-request.json'),**metadata,'command':['calibration','--root',str(root),'--limit',str(max_new_attempts)],'context_refs':refs,'native_state_sha256':None}
 runner.reviewed_limit(subject);runner.check_first_assessment(root,subject);runner.check_previous_batch(root,subject)
 assessment=verify_independent_assessment(root,runner,assessment_ref)
 pause_refs=[conditions['empty_cache_pause_predecessor']['assessment_ref'],conditions['empty_cache_pause_predecessor']['native_action_terminal_ref'],*conditions['empty_cache_pause_predecessor']['evidence_refs']]
 recovery_refs=pause_refs+[v for k,v in conditions.get('recovered_predecessor',{}).items() if k.endswith('_ref')]
 extra=recovery_refs+[previous_assessment_ref,previous_independent_ref,assessment_ref,assessment['independent_review_ref'],assessment['first_call_terminal_ref'],assessment['first_call_intent_ref'],*assessment['outcome_evidence_refs']]
 by_path={r['path']:r for r in subject['context_refs']}
 for ref in extra:
  runner.checked(root,ref)
  need(ref['path'] not in by_path or by_path[ref['path']]==ref,'BATCH_SUBJECT_CONTEXT_IDENTITY_CONFLICT')
  by_path[ref['path']]=ref
 subject['context_refs']=[by_path[p] for p in sorted(by_path)]
 capture=capture_preflight(runner,(root/RUNNER).read_text());cfg,state=capture(root,subject,campaign,controller)
 # The captured native routine checks all thirteen actual gates, including operator mapping.
 subject['native_state_sha256']=runner.digest(runner.encoded(state))
 # Check all collected bytes again after native validation. No approvals or ACK.
 for ref in subject['context_refs']:runner.checked(root,ref)
 runner.checked(root,subject['stop_request_ref']);runner.require_clean(root);runner.require_restored_cache(root,campaign.configuration(root))
 return subject,state


def validate_output(root,output):
 """Reject traversal and symlink ancestors before imports, locks or creation."""
 root=Path(root).resolve(strict=True);raw=Path(output)
 need('..' not in raw.parts,'SUBJECT_OUTPUT_TRAVERSAL')
 target=raw if raw.is_absolute() else root/raw
 need(target.is_relative_to(root),'SUBJECT_OUTPUT_OUTSIDE_ROOT')
 relative=target.relative_to(root)
 need(relative.is_relative_to('evidence/qualification/calibration-bounded-batch-subjects-v5'),'SUBJECT_OUTPUT_SCOPE')
 need(relative!=Path('evidence/qualification/calibration-bounded-batch-subjects-v5'),'SUBJECT_OUTPUT_FILE_REQUIRED')
 current=root
 for part in relative.parts:
  current/=part;need(not current.is_symlink(),'SUBJECT_OUTPUT_SYMLINK')
 resolved=target.resolve(strict=False)
 need(resolved.is_relative_to(root),'SUBJECT_OUTPUT_RESOLVED_OUTSIDE_ROOT')
 need(resolved.is_relative_to(root/'evidence/qualification/calibration-bounded-batch-subjects-v5'),'SUBJECT_OUTPUT_RESOLVED_SCOPE')
 return resolved

def prepare(root,max_new_attempts,assessment,previous_assessment,previous_independent,output=None,write=False,run_id=None):
 root=Path(root).resolve(strict=True)
 if write:
  need(output is not None,'SUBJECT_OUTPUT_REQUIRED');output=validate_output(root,output)
 runner=load_runner(root)
 runner.reviewed_limit({'max_new_attempts':max_new_attempts})
 assessment_ref=reference(root,assessment);previous_assessment_ref=reference(root,previous_assessment);previous_independent_ref=reference(root,previous_independent)
 sys.path.insert(0,str(root/'python'));import campaign,controller
 guard_path=root/runner.GUARD;guard_ref=reference(root,guard_path);need(guard_ref['sha256']==runner.GUARD_SHA,'SUBJECT_RESERVE_GUARD_CHANGED')
 spec=importlib.util.spec_from_file_location('subject_builder_reserve_guard',guard_path);guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard);need(guard.ROOT==root,'SUBJECT_GUARD_ROOT')
 with campaign.campaign_lock(root),guard.reserve_guards(campaign.configuration(root)):
  identifier=run_id or uuid.uuid4().hex;need(len(identifier)==32 and all(c in '0123456789abcdef' for c in identifier),'SUBJECT_RUN_ID')
  subject,state=propose(root,runner,campaign,controller,identifier,max_new_attempts,assessment_ref,previous_assessment_ref,previous_independent_ref)
  if write:
   # Recheck immediately before exclusive creation as well as at entry.
   output=validate_output(root,output)
   runner.create(output,runner.encoded(subject))
  return {'status':'ACTUAL_SUBJECT_PROPOSED_NOT_APPROVED','subject':subject,'subject_sha256':runner.digest(runner.encoded(subject)),'operator_mapping_gate_included':True,'native_state':state,'subject_written':bool(write),'resume_authorized':False,'ack_created':False,'cloud_calls':0}

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True,type=Path);p.add_argument('--max-new-attempts',type=int,required=True);p.add_argument('--previous-assessment',required=True,type=Path);p.add_argument('--previous-independent',required=True,type=Path);p.add_argument('--first-call-assessment',type=Path,required=True);p.add_argument('--output',type=Path);p.add_argument('--write',action='store_true');p.add_argument('--run-id');args=p.parse_args();need(not args.write or args.output is not None,'SUBJECT_OUTPUT_REQUIRED');print(json.dumps(prepare(args.root,args.max_new_attempts,args.first_call_assessment,args.previous_assessment,args.previous_independent,args.output,args.write,args.run_id),sort_keys=True,indent=2))
if __name__=='__main__':main()
