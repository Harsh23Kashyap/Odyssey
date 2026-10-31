"""Prepare a proposal from actual admitted evidence; never approve or resume it."""
import argparse,ast,copy,hashlib,importlib.util,json,sys,uuid
from pathlib import Path
RUNNER='evidence/qualification/calibration-one-call-resume-v1/resume_once.py'
RUNNER_SHA='1550a30b893a640baea0f9c175ad6bcf84f26c390ebe4508b234a6c0f21f9096'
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
 """Require all future gates and epoch metadata to exist before preparing state."""
 core=['config/campaign.json','evidence/source/freeze.json','evidence/build/manifest.json','evidence/orders/calibration.json']
 freeze_ref=reference(root,core[1]);build_ref=reference(root,core[2]);directory=root/'evidence/deployment/generations'/freeze_ref['sha256']/build_ref['sha256']
 manifest_path=directory/'calibration-epoch.json';need(manifest_path.is_file() and not manifest_path.is_symlink(),'SUBJECT_ACTUAL_EPOCH_REQUIRED')
 # No fallback to an older epoch or old gate; exact current files and native
 # validators below determine whether they are genuinely current.
 paths=set(core+[str(manifest_path.relative_to(root)),RUNNER,runner.CONDITIONS])
 for gate_name in GATES:
  path=campaign.gate_path(root,gate_name);need(path.is_file() and not path.is_symlink(),'SUBJECT_ACTUAL_GATE_REQUIRED:'+gate_name)
  gate=json.loads(path.read_bytes());paths.add(str(path.relative_to(root)));paths.add(gate['receipt_path'])
 manifest=json.loads(manifest_path.read_bytes());identity=manifest['generation']
 need(identity['source_freeze_sha256']==freeze_ref['sha256'] and identity['build_manifest_sha256']==build_ref['sha256'],'SUBJECT_CURRENT_EPOCH_REQUIRED')
 for key in ('native_equivalence_ref','native_equivalence_action_ref','deployment_index_ref','config_ref','source_freeze_ref','build_manifest_ref'):
  runner.checked(root,manifest[key]);paths.add(manifest[key]['path'])
 refs=[reference(root,name) for name in sorted(paths)]
 return identity,refs

def propose(root,runner,campaign,controller,run_id):
 runner.require_clean(root)
 identity,refs=collect_context(root,campaign,runner)
 conditions_ref=reference(root,runner.CONDITIONS);need(conditions_ref['sha256']==runner.CONDITIONS_SHA,'SUBJECT_CONDITIONS_CHANGED')
 conditions=json.loads(runner.checked(root,conditions_ref));runner.checked(root,conditions['controller_ref'])
 need(reference(root,'evidence/control/stop-request.json')==conditions['stop_request_ref'],'SUBJECT_ORIGINAL_STOP_CHANGED')
 subject={'schema_version':1,'run_id':run_id,'runner_ref':reference(root,RUNNER),'conditions_ref':conditions_ref,'stop_request_ref':reference(root,'evidence/control/stop-request.json'),'generation':identity,'command':['calibration','--root',str(root),'--limit','1'],'context_refs':refs,'native_state_sha256':None}
 capture=capture_preflight(runner,(root/RUNNER).read_text());cfg,state=capture(root,subject,campaign,controller)
 # Additional required scientific gate is deliberately stronger than native
 # calibration CLI prerequisites. Its exact file and receipt are context refs.
 campaign.require_gate(root,'operator-mapping')
 subject['native_state_sha256']=runner.digest(runner.encoded(state))
 # Check all collected bytes again after native validation. No approvals or ACK.
 for ref in subject['context_refs']:runner.checked(root,ref)
 runner.checked(root,subject['stop_request_ref']);runner.require_clean(root)
 return subject,state


def validate_output(root,output):
 """Reject traversal and symlink ancestors before imports, locks or creation."""
 root=Path(root).resolve(strict=True);raw=Path(output)
 need('..' not in raw.parts,'SUBJECT_OUTPUT_TRAVERSAL')
 target=raw if raw.is_absolute() else root/raw
 need(target.is_relative_to(root),'SUBJECT_OUTPUT_OUTSIDE_ROOT')
 relative=target.relative_to(root)
 need(relative.is_relative_to('evidence/qualification/calibration-one-call-subjects'),'SUBJECT_OUTPUT_SCOPE')
 need(relative!=Path('evidence/qualification/calibration-one-call-subjects'),'SUBJECT_OUTPUT_FILE_REQUIRED')
 current=root
 for part in relative.parts:
  current/=part;need(not current.is_symlink(),'SUBJECT_OUTPUT_SYMLINK')
 resolved=target.resolve(strict=False)
 need(resolved.is_relative_to(root),'SUBJECT_OUTPUT_RESOLVED_OUTSIDE_ROOT')
 need(resolved.is_relative_to(root/'evidence/qualification/calibration-one-call-subjects'),'SUBJECT_OUTPUT_RESOLVED_SCOPE')
 return resolved

def prepare(root,output=None,write=False,run_id=None):
 root=Path(root).resolve(strict=True)
 if write:
  need(output is not None,'SUBJECT_OUTPUT_REQUIRED');output=validate_output(root,output)
 runner=load_runner(root)
 sys.path.insert(0,str(root/'python'));import campaign,controller
 guard_path=root/runner.GUARD;guard_ref=reference(root,guard_path);need(guard_ref['sha256']==runner.GUARD_SHA,'SUBJECT_RESERVE_GUARD_CHANGED')
 spec=importlib.util.spec_from_file_location('subject_builder_reserve_guard',guard_path);guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard);need(guard.ROOT==root,'SUBJECT_GUARD_ROOT')
 with campaign.campaign_lock(root),guard.reserve_guards(campaign.configuration(root)):
  identifier=run_id or uuid.uuid4().hex;need(len(identifier)==32 and all(c in '0123456789abcdef' for c in identifier),'SUBJECT_RUN_ID')
  subject,state=propose(root,runner,campaign,controller,identifier)
  if write:
   # Recheck immediately before exclusive creation as well as at entry.
   output=validate_output(root,output)
   runner.create(output,runner.encoded(subject))
  return {'status':'ACTUAL_SUBJECT_PROPOSED_NOT_APPROVED','subject':subject,'subject_sha256':runner.digest(runner.encoded(subject)),'operator_mapping_gate_included':True,'native_state':state,'subject_written':bool(write),'resume_authorized':False,'ack_created':False,'cloud_calls':0}

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True,type=Path);p.add_argument('--output',type=Path);p.add_argument('--write',action='store_true');p.add_argument('--run-id');args=p.parse_args();need(not args.write or args.output is not None,'SUBJECT_OUTPUT_REQUIRED');print(json.dumps(prepare(args.root,args.output,args.write,args.run_id),sort_keys=True,indent=2))
if __name__=='__main__':main()
