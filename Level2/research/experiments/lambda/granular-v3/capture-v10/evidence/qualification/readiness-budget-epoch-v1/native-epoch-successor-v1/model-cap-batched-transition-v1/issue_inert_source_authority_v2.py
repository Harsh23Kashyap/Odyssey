"""Evidence-only inert native-authority issuance adapter; dry-run default."""
import argparse,ast,copy,hashlib,importlib.util,json,re,sys
from pathlib import Path
H=Path(__file__).resolve().parent
def load(name,path):
 sp=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
i=load('inert_exact_installer',H/'install_exact_batch.py')
def encode(d):return(json.dumps(d,indent=2,sort_keys=True)+'\n').encode()
def bind_gate(raw,pin):
 i.need(re.fullmatch('[0-9a-f]{64}',pin),'PIN_HEX_REQUIRED')
 fixed,count=re.subn(rb'(?m)^AUTHORITY_SHA256=None$',b'AUTHORITY_SHA256="'+pin.encode()+b'"',raw)
 i.need(count==1,'EXACT_ONE_BINDING_LINE');ast.parse(fixed);return fixed
def issue_material(root,decision_ref):
 d=json.loads(i.bound(root,decision_ref));i.need(d.get('status')==i.INERT_MODE and d.get('authority_issuance_authorized')is True and d.get('cap_activation_authorized')is False and d.get('query_dispatch_authorized')is False and d.get('owner_consent')is None,'INERT_ISSUANCE_DECISION_REQUIRED')
 i.need(d.get('issuer_sha256')==i.sha(Path(__file__).read_bytes())and d.get('installer_sha256')==i.sha((H/'install_exact_batch.py').read_bytes()),'ISSUER_INSTALLER_PIN')
 deriv=json.loads(i.bound(root,d['derivation']));result=json.loads(i.bound(root,d['tested_source_summary']));i.need(result.get('status')=='COMBINED_BATCH_LOCAL_TESTS_PASSED_NOT_APPROVED'and result['baseline']['tests']==753 and result['baseline']['failures']==result['baseline']['errors']==result['baseline']['skipped']==0 and result.get('canonical_bytes_unchanged')is True,'REAL_COMBINED_TEST_SUMMARY_REQUIRED')
 flow=result.get('actual_flow_tests');i.need(isinstance(flow,dict)and flow.get('tests')==19,'EXACT_NINETEEN_ACTUAL_FLOW_TESTS_REQUIRED')
 flow_terminal=json.loads(i.bound(root,flow['terminal_ref']));flow_stderr=i.bound(root,flow['stderr_ref']).decode();i.need(flow_terminal.get('status')=='SUCCEEDED'and flow_terminal.get('exit_code')==0,'ACTUAL_FLOW_ACTION_FAILED')
 import re
 i.need(re.search(r'Ran 19 tests in [0-9.]+s\s+OK\s*$',flow_stderr),'ACTUAL_FLOW_NINETEEN_PASSED_LOG')
 i.bound(root,flow['test_ref']);i.need(flow['test_ref']['path']in flow_terminal.get('argv',[]),'ACTUAL_FLOW_ACTION_TEST_SUBJECT');i.need(flow['stderr_ref']['path']==str(Path(flow['terminal_ref']['path']).parent/'command.stderr.log'),'ACTUAL_FLOW_LOG_PATH')
 bindings=flow.get('source_bindings');i.need(isinstance(bindings,dict)and set(bindings)=={'python/readiness_budget_epoch_policy.py','python/readiness_budget_epoch_admission.py'}and list(bindings.values())==flow['source_refs'],'ACTUAL_FLOW_EXACT_SOURCE_BINDINGS')
 subjects={x['path']:x for x in result['files']}
 for name,ref in bindings.items():i.need(subjects[name]['bytes']==ref['bytes']and subjects[name]['sha256']==ref['sha256'],'ACTUAL_FLOW_SOURCE_DIFFERS_FROM_TESTED_BATCH')
 for ref in (flow['test_ref'],flow['terminal_ref'],flow['stderr_ref'],*flow['source_refs']):i.need(ref in d.get('test_files',[]),'ACTUAL_FLOW_REF_MISSING_FROM_TEST_CLOSURE');i.bound(root,ref)
 paths=i.REQUIRED|i.CAP_CODE;i.need(set(deriv['exact_current_to_staged'])==paths and {x['path']for x in result['files']}==paths,'EXACT_THIRTEEN_SOURCE_SET')
 raw={};before={}
 for x in result['files']:
  b=i.safe(root,x['staged_path']).read_bytes();i.need(len(b)==x['bytes']and i.sha(b)==x['sha256'],'TESTED_STAGED_SOURCE_DRIFT');raw[x['path']]=b;before[x['path']]=x['canonical_before'];p=i.safe(root,x['path'])
  if before[x['path']]is None:i.need(not p.exists(),'NEW_SOURCE_EXISTS')
  else:i.need({'bytes':p.stat().st_size,'sha256':i.sha(p.read_bytes())}==before[x['path']],'ACTIVE_SOURCE_CHANGED')
 authority=copy.deepcopy(deriv['authority_draft']);i.need(authority.get('status')=='DRAFT_NOT_APPROVED','DRAFT_STATUS');oldraw=i.safe(root,i.OLD_AUTH).read_bytes();i.need(i.sha(oldraw)==i.OLD_SHA,'OLD_AUTHORITY_CHANGED');original=json.loads(oldraw);i.need(set(authority)==set(original),'AUTHORITY_FIELD_SET_CHANGED');mutable={'status','normalized_gate_sha256','readiness_epoch_controller_patches','cumulative_controller_patches'};i.need(all(authority[k]==original[k]for k in original if k not in mutable),'ORIGINAL_NATIVE_OR_BUDGET_SCOPE_CHANGED');i.need(set(authority['readiness_epoch_controller_patches'])==paths,'EXACT_AUTHORITY_PATCH_SET');lib=i.loadlib(root);gate=raw['python/current_native_qualification_transition.py'];i.need(gate.splitlines().count(b'AUTHORITY_SHA256=None')==1,'ONE_UNBOUND_GATE_PIN');target=lib.literal_string(gate,'AUTHORITY_PATH');i.need(target!=i.OLD_AUTH and target.startswith('evidence/qualification/'),'NEW_AUTHORITY_PATH')
 for x in paths:
  expected={'bytes':len(raw[x]),'sha256':i.sha(raw[x])}
  if x=='python/current_native_qualification_transition.py':expected={'bytes':len(raw[x])+62,'normalized_sha256':i.sha(raw[x])}
  i.need(authority['readiness_epoch_controller_patches'][x]['after']==expected,'DRAFT_AFTER_TABLE_DRIFT')
 authority['status']='ROOT_APPROVED_NATIVE_READINESS_EPOCH_AUTHORITY';authraw=encode(authority);pin=i.sha(authraw);raw['python/current_native_qualification_transition.py']=bind_gate(gate,pin);return d,authority,target,authraw,raw,before
def execute(root,decision_ref,output,publish=False):
 sys.path.insert(0,str(root/'python'));from actions import campaign_lock,run_action,atomic_create,atomic_create_json
 with campaign_lock(root):
  state=i.inert_snapshot(root);d,authority,target,authraw,raw,before=issue_material(root,decision_ref);dest=i.safe(root,str(output));i.need(str(output).startswith(str(H.relative_to(root))+'/')and d.get('output_path')==str(output)and d.get('authority_output_path')==target,'ISSUANCE_EXACT_EVIDENCE_OUTPUT_SCOPE');i.need(not dest.exists()and not i.safe(root,target).exists(),'ISSUANCE_OUTPUT_EXISTS')
  if not publish:return {'status':'INERT_AUTHORITY_ISSUANCE_DRY_RUN_PASSED','source_files':len(raw),'authority_path':target,'authority_sha256':i.sha(authraw),'cap_activation_authorized':False,'query_dispatch_authorized':False}
  def owned(directory):
   i.need(i.inert_snapshot(root)==state,'INERT_STATE_CHANGED');issue_material(root,decision_ref);atomic_create(root/target,authraw);dest.mkdir(parents=True);rows=[]
   for name,b in sorted(raw.items()):
    p=dest/'staged'/name;p.parent.mkdir(parents=True,exist_ok=True);atomic_create(p,b);rows.append({'path':name,'before':None if before[name]is None else {'path':name,**before[name]},'after':{'path':str(p.relative_to(root)),'bytes':len(b),'sha256':i.sha(b)}})
   manifest={'status':'EXACT_BATCH_PINNED_NOT_INSTALLED','files':rows,'authority_sha256':i.sha(authraw),'issued_authority_ref':{'path':target,'bytes':len(authraw),'sha256':i.sha(authraw)},'starting_freeze':{'path':'evidence/source/freeze.json','bytes':(root/'evidence/source/freeze.json').stat().st_size,'sha256':i.sha((root/'evidence/source/freeze.json').read_bytes())},'starting_build':{'path':'evidence/build/manifest.json','bytes':(root/'evidence/build/manifest.json').stat().st_size,'sha256':i.sha((root/'evidence/build/manifest.json').read_bytes())},'unbound_test_summary':d['tested_source_summary'],'test_files':d['test_files']}
   atomic_create_json(dest/'patch-manifest.json',manifest);i.need(i.inert_snapshot(root)==state,'INERT_STATE_CHANGED_AFTER_ISSUANCE');return {'artifact_paths':[root/target,dest/'patch-manifest.json',*[root/x['after']['path']for x in rows]],'status':'INERT_AUTHORITY_ISSUED_PINNED_SOURCE_REQUIRES_FINAL_TESTS_NO_INSTALL'}
  return run_action(root,'inert-source-authority-issuance',[sys.executable,__file__,'--issue'],owned,inputs=[root/decision_ref['path'],Path(__file__),H/'install_exact_batch.py'],why='Issue root-reviewed exact native controller-source authority only; no cap permission, install or query')
def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--decision-ref',required=True);p.add_argument('--output',required=True);p.add_argument('--issue',action='store_true');a=p.parse_args();print(json.dumps(execute(a.root.resolve(),json.loads(a.decision_ref),a.output,a.issue),default=str))
if __name__=='__main__':main()
