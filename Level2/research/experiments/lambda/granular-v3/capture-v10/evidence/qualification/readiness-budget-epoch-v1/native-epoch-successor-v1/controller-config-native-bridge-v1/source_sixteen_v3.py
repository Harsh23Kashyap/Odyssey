"""Finite16 source-only bridge issuer/installer. No native build, gates or cloud."""
import argparse,ast,copy,hashlib,importlib.util,json,re,shutil,sys
from pathlib import Path
H=Path(__file__).resolve().parent;OLD=H.parent/'model-cap-batched-transition-v1'
def load(name,path):s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
i=load('preserved_inert_installer_v2',OLD/'install_exact_batch_v2.py');pin=load('anchored_pin_library',OLD/'issue_inert_source_authority_v2.py')
MODE='ROOT_REVIEWED_INERT_SIXTEEN_CANONICAL_BRIDGE_SOURCE'
PATHS=i.REQUIRED|i.CAP_CODE|{'python/campaign.py','python/hosted_native_adoption/hosted_native_adoption_candidate.py','python/controller.py'}
def enc(x):return(json.dumps(x,indent=2,sort_keys=True)+'\n').encode()
def prepare(root,dref):
 d=json.loads(i.bound(root,dref));i.need(d.get('status')==MODE and d.get('cap_activation_authorized')is False and d.get('query_dispatch_authorized')is False and d.get('deployment_authorized')is False and d.get('canonical_full_verify_required_before_freeze')is True,'SOURCE_ONLY_ROOT_DECISION_REQUIRED');i.need(d['tool_sha256']==i.sha(Path(__file__).read_bytes())and i.sha((OLD/'install_exact_batch_v2.py').read_bytes())=='67e1743eca92e47400a7dbb16e474d4fb0212af2da45d357fc625740bc4b01d5','HELPER_PIN')
 m=json.loads(i.bound(root,d['stage_manifest']));a=json.loads(i.bound(root,d['authority_draft']));i.need(a['status']=='DRAFT_NOT_APPROVED'and set(x['path']for x in m['files'])==PATHS and len(m['files'])==16,'EXACT16');i.need(i.sha(i.bound(root,d['previous_authority_v2']))=='190fba375ab279d5c2e6faf749295f2064fde328fccf89c1ab32e4bc7e06de5b','PRESERVE_PREVIOUS_AUTHORITY_V4');previous=json.loads(i.bound(root,d['previous_authority_v2']));mutable={'status','normalized_gate_sha256','readiness_epoch_controller_patches','cumulative_controller_patches'};i.need(set(a)==set(previous)and all(a[k]==previous[k]for k in a if k not in mutable),'PRESERVE_NATIVE_BUDGET_SCOPE')
 parent=json.loads(i.bound(root,d['prior_13_test_packet']));i.need(parent['status']=='FINAL_PINNED_13_SOURCE_TESTS_PASSED_NOT_INSTALLED'and parent['counts']=={'baseline':753,'model':72,'cap':19},'HONEST_PRIOR13_TESTS');oldm=json.loads(i.bound(root,parent['manifest']))
 for row in oldm['files']:i.bound(root,row['after']) # Archived13 proof, not current15 source; currentbefore rows checked below.
 for kind,count in parent['counts'].items():
  result=json.loads(i.bound(root,parent['receipts'][kind]));i.need(result['status']=='BATCH_CONTROLLER_STAGED_TESTS_PASSED'and result['tests']==count and result['manifest_sha256']==parent['manifest']['sha256']and result['failures']==result['errors']==result['skipped']==0,'PRIOR_TEST_RECEIPT')
 frontdoor=json.loads(i.bound(root,d['frontdoor_terminal']));frontdoor_stderr=i.bound(root,d['frontdoor_stderr']).decode();i.need(frontdoor['status']=='SUCCEEDED'and frontdoor['exit_code']==0 and re.search(r'Ran 5 tests in [0-9.]+s\s+OK\s*$',frontdoor_stderr),'FIVE_REAL_FRONTDOOR_FLOW_TESTS');i.bound(root,d['frontdoor_test_source'])
 terminal=json.loads(i.bound(root,d['focused_terminal']));stderr=i.bound(root,d['focused_stderr']).decode();i.need(terminal['status']=='SUCCEEDED'and terminal['exit_code']==0 and re.search(r'Ran 9 tests in [0-9.]+s\s+OK\s*$',stderr),'NINE_FOCUSED_BRIDGE_TESTS');i.bound(root,d['focused_test_source'])
 raw={}
 for row in m['files']:
  p=i.safe(root,row['candidate_path']);b=p.read_bytes();i.need(len(b)==row['after_unbound']['bytes']and i.sha(b)==row['after_unbound']['sha256'],'CANDIDATE_DRIFT');current=i.safe(root,row['path']);i.need({'bytes':current.stat().st_size,'sha256':i.sha(current.read_bytes())}==row['before_installed'],'SOURCE_BEFORE_DRIFT');raw[row['path']]=b
 i.need(i.sha(raw['python/hosted_native_adoption/hosted_native_adoption_candidate.py'])==d['focused_checker_sha256'],'FOCUSED_CHECKER_SUBJECT');a['status']='ROOT_APPROVED_NATIVE_READINESS_EPOCH_AUTHORITY';authority_raw=enc(a);sha=i.sha(authority_raw);i.need(sha==d['authority_sha256'],'ISSUED_STATUS_ONLY_AUTHORITY_PIN');gate='python/current_native_qualification_transition.py';i.need(i.sha(raw[gate])==a['normalized_gate_sha256'],'UNBOUND_GATE_IDENTITY');raw[gate]=pin.bind_gate(raw[gate],sha);target=i.loadlib(root).literal_string(raw[gate],'AUTHORITY_PATH');i.need(target==d['authority_output_path'],'AUTHORITY_PATH')
 for name,b in raw.items():
  if name.endswith('.py'):ast.parse(b)
  expected={'bytes':len(b),'sha256':i.sha(b)}
  if name==gate:expected={'bytes':len(b),'normalized_sha256':a['normalized_gate_sha256']}
  i.need(a['readiness_epoch_controller_patches'][name]['after']==expected,'AUTHORITY_AFTER_TABLE')
 return d,m,a,target,authority_raw,raw
def execute(root,dref,operation):
 i.need(shutil.disk_usage(root).free>=48*1024**3,'DISK_BELOW_FLOOR');sys.path.insert(0,str(root/'python'));from actions import campaign_lock,run_action,atomic_create,atomic_create_json
 with campaign_lock(root):
  d,m,a,target,ab,raw=prepare(root,dref);state=i.inert_snapshot(root);out=i.safe(root,d['issued_stage_output']);i.need(out.is_relative_to(H),'EVIDENCE_OUTPUT_SCOPE')
  if operation=='dry-run':return {'status':'INERT_SIXTEEN_SOURCE_DRY_RUN_PASSED','files':16,'authority_sha256':i.sha(ab),'prior_tests_only':{'baseline':753,'model':72,'cap':19},'new_focused_tests':9,'fresh_canonical_full_verification_required':True,'cap_activation_authorized':False,'deployment_authorized':False}
  def owned(directory):
   prepare(root,dref);i.need(i.inert_snapshot(root)==state,'INERT_STATE_CHANGED')
   if operation=='issue':
    i.need(d.get('authority_issuance_authorized')is True and not out.exists()and not i.safe(root,target).exists(),'ISSUANCE_AUTHORIZATION_OR_OUTPUT');atomic_create(root/target,ab);out.mkdir(parents=True);rows=[]
    for name,b in sorted(raw.items()):p=out/'staged'/name;p.parent.mkdir(parents=True,exist_ok=True);atomic_create(p,b);rows.append({'path':name,'after':{'path':str(p.relative_to(root)),'bytes':len(b),'sha256':i.sha(b)}})
    atomic_create_json(out/'manifest.json',{'status':'ROOT_ISSUED_SIXTEEN_SOURCE_PINNED_NOT_INSTALLED','files':rows,'authority_sha256':i.sha(ab),'source_review':dref,'fresh_canonical_full_verification_required':True});return {'artifact_paths':[root/target,out/'manifest.json',*[root/x['after']['path']for x in rows]]}
   i.need(operation=='install'and d.get('install_authorized')is True,'INSTALL_AUTHORIZATION');i.need(i.safe(root,target).read_bytes()==ab,'ISSUED_AUTHORITY_DRIFT');pm=json.loads((out/'manifest.json').read_bytes());i.need(pm['authority_sha256']==i.sha(ab)and set(x['path']for x in pm['files'])==PATHS,'PINNED16_MANIFEST');
   for x in pm['files']:i.need(i.bound(root,x['after'])==raw[x['path']],'PINNED_SOURCE_DRIFT')
   lib=i.loadlib(root);backups=lib.preserve_cas(root,[(i.sha(i.safe(root,name).read_bytes()),i.safe(root,name).read_bytes())for name in raw],atomic_create)
   import os
   for name,b in sorted(raw.items()):p=i.safe(root,name);tmp=p.with_name(p.name+'.bridge15-'+directory.name+'.tmp');lib.write_checked_temp(tmp,b,i.sha(b));os.replace(tmp,p);fd=os.open(p.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
   i.need(i.inert_snapshot(root)==state,'INERT_BUDGET_OR_LEDGER_CHANGED');import campaign;i.need(not campaign.gate_is_current(root,'verify-local'),'FRESH_CANONICAL_VERIFICATION_STILL_REQUIRED');receipt=directory/'installed-inert-sixteen.json';atomic_create_json(receipt,{'status':'INERT_SIXTEEN_SOURCE_INSTALLED_CANONICAL_FULL_VERIFICATION_REQUIRED','files':16,'authority_sha256':i.sha(ab),'cap_activation_authorized':False,'query_dispatch_authorized':False,'deployment_authorized':False,'fresh_canonical_full_verification_required':True});return {'artifact_paths':[*backups,receipt,*[root/name for name in raw]]}
  return run_action(root,'inert-sixteen-source-'+operation,[sys.executable,__file__,operation],owned,inputs=[root/dref['path'],Path(__file__)],why='Root-reviewed finite16 source-only bridge; prior13 proofplus9focused, canonicalfullverifyrequired beforefreeze/query')
def main():
 p=argparse.ArgumentParser();p.add_argument('operation',choices=('dry-run','issue','install'));p.add_argument('--root',type=Path,required=True);p.add_argument('--decision-ref',required=True);a=p.parse_args();print(json.dumps(execute(a.root.resolve(),json.loads(a.decision_ref),a.operation),default=str))
if __name__=='__main__':main()
