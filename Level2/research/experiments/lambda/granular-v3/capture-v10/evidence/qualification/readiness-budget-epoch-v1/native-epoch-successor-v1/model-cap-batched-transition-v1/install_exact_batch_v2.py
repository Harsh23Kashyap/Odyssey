"""Inactive finite-scope batch installer. Dry-run default; no AWS, freeze or build writes."""
import argparse,hashlib,importlib.util,json,os,re,sys
from pathlib import Path
H=Path(__file__).resolve().parent
LIB='evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/native-readiness-epoch-v1/migration/migrate_exact_controller.py'
LIB_SHA='6b2d17a97c56cedbf990334823ed1474e630feacd0184df0f367cbd617835f95'
REQUIRED={'config/model-protocol.json','python/models.py','python/model_production_adapter/analysis/model-protocol.json','python/model_production_adapter/runtime/core.py','python/model_production_adapter/runtime/schema4.py','python/model_production_adapter/runtime/adapter-pins.json','python/current_native_qualification_transition.py'}
CAP_CODE={'python/readiness_budget_epoch_admission.py','python/readiness_cell_cap_extension.py','python/readiness_budget_epoch_policy.py','python/local_native_qualification_compatibility.py','tests/test_readiness_budget_epoch_admission.py','tests/test_readiness_budget_epoch_policy.py'}
CAP='evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-q3-sf2-n1-v1/candidate.json'
CAP_SHA='d696d5a8b621057a2c522abf02e2685fc1a61bc81f28fc87eddf2301cd0ba3b9'
OLD_AUTH='evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/native-transition-authority-v1.json'
OLD_SHA='2b368caa28c9845f283e77c4222f54b1ffc72c2846ffc436c02418d63ef870ca'
def need(ok,msg):
 if not ok:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def safe(root,rel):
 p=Path(rel);need(not p.is_absolute()and '..'not in p.parts and p.parts,'RELATIVE_SCOPE');frozen_prefix=tuple('evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/model-cap-batched-transition-v1/combined-validation-v6/preserved-tests'.split('/'))
 for index,part in enumerate(p.parts):
  if 'reserve'in part.casefold()or 'sealed'in part.casefold():
   allowed=(part=='preserved-tests'and index==len(frozen_prefix)-1 and tuple(p.parts[:len(frozen_prefix)])==frozen_prefix and len(p.parts)==len(frozen_prefix)+1 and p.parts[-1].startswith('test')and p.parts[-1].endswith('.py'))
   need(allowed,'PROTECTED_SCOPE')
 q=root/p;need(not any(x.is_symlink()for x in(q,*q.parents)),'SYMLINK');return q
def bound(root,ref):
 q=safe(root,ref['path']);need(q.is_file()and q.stat().st_nlink==1,'REGULAR_SINGLE_LINK_FILE');b=q.read_bytes();need(len(b)==ref['bytes']and sha(b)==ref['sha256'],'REFERENCE_DRIFT');return b
def loadlib(root):
 p=safe(root,LIB);need(sha(p.read_bytes())==LIB_SHA,'DURABLE_LIBRARY_DRIFT');sp=importlib.util.spec_from_file_location('preserved_exact_installer',p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
def consent(root,ref):
 proposal=safe(root,CAP).read_bytes();need(sha(proposal)==CAP_SHA,'CAP_PROPOSAL_DRIFT');p=json.loads(proposal);need(isinstance(ref,dict),'ACTUAL_OWNER_CONSENT_REQUIRED');c=json.loads(bound(root,ref));need(ref['path']==str(Path(CAP).with_name('owner-consent.json')),'CONSENT_CANONICAL_PATH');need(set(c)=={'schema','status','approval_id','approval_source','scope'}and c.get('schema')=='readiness-cell-cap-extension-owner-consent-v1'and c.get('status')=='OWNER_APPROVED'and c.get('scope')==p['owner_consent_requirement']['exact_scope'],'CAP_CONSENT_SCOPE');need(isinstance(c.get('approval_id'),str)and len(c['approval_id'])>=8,'CONSENT_APPROVAL_ID');source=c.get('approval_source');need(isinstance(source,dict)and isinstance(source.get('call_id'),str)and source['call_id']and type(source.get('response_index'))is int and source['response_index']>=0 and isinstance(source.get('approved_date'),str)and source['approved_date'],'CONSENT_SOURCE');return c
INERT_MODE='ROOT_REVIEWED_INERT_CONTROLLER_SOURCE_ONLY'
def fresh_module(path,name):
 sp=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(sp);sys.modules[name]=m
 try:sp.loader.exec_module(m)
 except BaseException:sys.modules.pop(name,None);raise
 return m
def inert_snapshot(root):
 # No reserve paths, contents, outcomes, counters or metadata are inspected.
 directory=Path(CAP).parent
 for name in ('root-review.json','activation.json'):
  need(not safe(root,str(directory/name)).exists(),'CAP_ACTIVATION_DOCUMENT_PRESENT')
 raw=safe(root,CAP).read_bytes();need(sha(raw)==CAP_SHA,'CAP_PROPOSAL_DRIFT');candidate=json.loads(raw)
 config=json.loads(safe(root,'config/campaign.json').read_bytes());need(config.get('attempt_ceiling')==15584,'GLOBAL_CEILING_CHANGED')
 sys.path.insert(0,str(root/'python'))
 module=fresh_module(safe(root,'python/readiness_budget_epoch_admission.py'),'_source_only_admission_guard')
 try:
  contract,_approval,_raw=module.load_epoch_inputs(root)
  baseline=dict(contract['scope']['other_allocations_after'],readiness=181)
  allocations,_policy=module.overlay_readiness_allocation(root,config,baseline,{})
  need(allocations['readiness']==231,'SHARED_READINESS_CEILING_CHANGED')
  prior={'Q3-sf2-m10240-n1':6,'Q6-sf2-m10240-n1':4,'Q1-sf5-m10240-n1':4}
  caps=module.approved_absolute_cell_caps(root,config,prior)
 finally:sys.modules.pop('_source_only_admission_guard',None)
 expected=candidate['scope']['current_absolute_cell_caps']
 need(len(caps)==40 and caps==expected and caps.get('Q3-sf2-m10240-n1')==7,'INERT_EFFECTIVE_CAP_MAP_CHANGED')
 ledgers={}
 for block in ('readiness','stress','calibration','overhead','auxiliary','discovery','confirmation','faults'):
  rel='evidence/raw/'+block+'.jsonl';p=safe(root,rel)
  if not p.exists():ledgers[rel]=None;continue
  need(p.is_file(),'LEDGER_REGULAR_FILE_REQUIRED');before=p.stat();data=p.read_bytes();after=p.stat();need((before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)==(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns),'LEDGER_CHANGED_DURING_INERT_CHECK');ledgers[rel]={'bytes':len(data),'sha256':sha(data)}
 return {'campaign_config_sha256':sha(safe(root,'config/campaign.json').read_bytes()),'effective_caps':caps,'shared_readiness_ceiling':231,'global_ceiling':15584,'non_reserve_ledgers':ledgers,'reserve_accessed':False,'cap_activation_authorized':False,'query_dispatch_authorized':False}
def decision_mode(root,d):
 mode=d.get('status');need(mode in ('ROOT_APPROVED_EXACT_MODEL_CAP_BATCH_INSTALL',INERT_MODE)and d.get('install_authorized')is True,'ROOT_DECISION_REQUIRED')
 if mode==INERT_MODE:
  need(d.get('cap_activation_authorized')is False and d.get('query_dispatch_authorized')is False and d.get('owner_consent')is None,'INERT_SOURCE_ONLY_SCOPE')
  return inert_snapshot(root)
 consent(root,d.get('owner_consent'));return None
def verify(root,manifest_ref,decision_ref):
 m=json.loads(bound(root,manifest_ref));d=json.loads(bound(root,decision_ref));decision_mode(root,d);need(d.get('manifest')==manifest_ref and d.get('installer_sha256')==sha(Path(__file__).read_bytes()),'ROOT_MANIFEST_INSTALLER_BINDING');need(sha(safe(root,OLD_AUTH).read_bytes())==OLD_SHA,'OLD_AUTHORITY_CHANGED')
 need(m.get('status')in ('EXACT_BATCH_STAGED_TESTED_NOT_INSTALLED','EXACT_BATCH_PINNED_NOT_INSTALLED'),'TESTED_MANIFEST_STATUS');rows=m.get('files');need(isinstance(rows,list)and len(rows)==len({x['path']for x in rows}),'DUPLICATE_PATCH');paths={x['path']for x in rows};need(REQUIRED<=paths and paths<=REQUIRED|CAP_CODE and set(d.get('exact_paths',[]))==paths,'FINITE_EXACT_PATCH_SCOPE');need(d.get('cap_source_paths')==sorted(paths&CAP_CODE),'CAP_SOURCE_SET_REVIEW')
 # Evidence-only cap validation is not an operational amendment. Root must bind executable cap enforcement.
 need(CAP_CODE<=paths,'PRODUCTION_CAP_PATCH_REQUIRED')
 for x in rows:
  
  if x['before'] is None:need(not safe(root,x['path']).exists(),'NEW_TARGET_EXISTS')
  else:need(x['before']['path']==x['path'],'BEFORE_PATH_BINDING');bound(root,x['before'])
  bound(root,x['after'])
 need(m.get('test_files'),'TEST_FILES_REQUIRED')
 for ref in m['test_files']:bound(root,ref)
 for name,minimum in (('baseline',743),('model',72),('cap',9)):
  receipt=json.loads(bound(root,d['test_receipts'][name]));need(receipt.get('status')=='BATCH_CONTROLLER_STAGED_TESTS_PASSED'and receipt.get('manifest_sha256')==manifest_ref['sha256']and receipt.get('tests',0)>=minimum and receipt.get('failures')==receipt.get('errors')==receipt.get('skipped')==0,'FINAL_TESTED_BATCH_REQUIRED:'+name);need(receipt.get('active_source_edited')is False and receipt.get('lambda_invoked')is False,'TEST_SCOPE')
 for key,path in (('starting_freeze','evidence/source/freeze.json'),('starting_build','evidence/build/manifest.json')):
  need(m[key]['path']==path,'CURRENT_IDENTITY_PATH');bound(root,m[key])
 gate=next(x for x in rows if x['path']=='python/current_native_qualification_transition.py');raw=bound(root,gate['after']);lib=loadlib(root);authpath=lib.literal_string(raw,'AUTHORITY_PATH');pin=lib.literal_string(raw,'AUTHORITY_SHA256');need(authpath!=OLD_AUTH and re.fullmatch('[0-9a-f]{64}',pin),'FRESH_AUTHORITY_REQUIRED');need(d['issued_authority']['path']==authpath and d['issued_authority']['sha256']==pin,'AUTHORITY_PIN');authority=json.loads(bound(root,d['issued_authority']));need(authority.get('status')=='ROOT_APPROVED_NATIVE_READINESS_EPOCH_AUTHORITY','AUTHORITY_NOT_ISSUED')
 patches=authority.get('readiness_epoch_controller_patches');need(isinstance(patches,dict)and set(patches)==paths,'AUTHORITY_EXACT_BATCH_SET')
 for x in rows:
  data=bound(root,x['after']);expected={'bytes':len(data),'sha256':sha(data)}
  if x['path']=='python/current_native_qualification_transition.py':
   normalized,count=re.subn(rb'(?m)^AUTHORITY_SHA256="[0-9a-f]{64}"$',b'AUTHORITY_SHA256=None',data);need(count==1,'ONE_FINAL_GATE_PIN');expected={'bytes':len(data),'normalized_sha256':sha(normalized)}
  need(patches[x['path']]['after']==expected,'AUTHORITY_STAGED_AFTER_BINDING')
 return m,d,lib
def execute(root,manifest_ref,decision_ref,publish=False):
 sys.path.insert(0,str(root/'python'));from actions import run_action,atomic_create,atomic_create_json,campaign_lock
 with campaign_lock(root):
  m,d,lib=verify(root,manifest_ref,decision_ref)
  inert_before=inert_snapshot(root)if d['status']==INERT_MODE else None
  if not publish:return {'status':'EXACT_BATCH_INSTALL_DRY_RUN_PASSED','files':len(m['files']),'mode':d['status'],'inert_snapshot':inert_before}
  def owned(directory):
   verify(root,manifest_ref,decision_ref);backups=lib.preserve_cas(root,[(x['before']['sha256'],bound(root,x['before']))for x in m['files']if x['before']is not None],atomic_create)
   for x in m['files']:
    dest=safe(root,x['path']);tmp=dest.with_name(dest.name+'.exact-batch-'+directory.name+'.tmp');lib.write_checked_temp(tmp,bound(root,x['after']),x['after']['sha256']);os.replace(tmp,dest);fd=os.open(dest.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
   inert_after=inert_snapshot(root)if inert_before is not None else None
   need(inert_before==inert_after,'INERT_BUDGET_OR_LEDGER_CHANGED_AFTER_INSTALL')
   receipt=directory/'installed-exact-batch.json';atomic_create_json(receipt,{'status':'EXACT_CONTROLLER_BATCH_INSTALLED_REQUIRES_VERIFY_FREEZE_REKEY','files':m['files'],'mode':d['status'],'inert_before':inert_before,'inert_after':inert_after,'freeze_changed':False,'build_changed':False,'cap_activation_authorized':False,'query_dispatch_authorized':False,'deployment_authorized':False});return {'artifact_paths':[*backups,receipt,*[root/x['path']for x in m['files']]]}
  return run_action(root,'model-cap-exact-controller-install',[sys.executable,__file__,'--publish'],owned,inputs=[root/manifest_ref['path'],root/decision_ref['path'],Path(__file__)],why='Install only exact root-reviewed tested controller batch; no native build/deploy or new cap permission')
def offline_rekey_plan(root,manifest_ref,decision_ref):
 # Planning only. Source freeze itself remains the existing canonical command.
 sys.path.insert(0,str(root/'python'));from actions import campaign_lock
 with campaign_lock(root):
  d=json.loads(bound(root,decision_ref));need(d.get('status')==INERT_MODE and d.get('offline_rekey_allowed')is True,'INERT_OFFLINE_REKEY_DECISION_REQUIRED');decision_mode(root,d)
  m=json.loads(bound(root,manifest_ref));need(d.get('manifest')==manifest_ref and d.get('installer_sha256')==sha(Path(__file__).read_bytes()),'REKEY_MANIFEST_INSTALLER_BINDING')
  for x in m['files']:need(safe(root,x['path']).read_bytes()==bound(root,x['after']),'INSTALLED_SOURCE_DIFFERS_FROM_REVIEW')
  import campaign
  need(campaign.gate_is_current(root,'verify-local')and campaign.gate_is_current(root,'freeze-source'),'FRESH_VERIFY_AND_FREEZE_REQUIRED')
  gate=next(x for x in m['files']if x['path']=='python/current_native_qualification_transition.py');lib=loadlib(root);raw=safe(root,gate['path']).read_bytes();pin=lib.literal_string(raw,'AUTHORITY_SHA256');need(d['issued_authority']['sha256']==pin,'OFFLINE_REKEY_AUTHORITY_PIN');bound(root,d['issued_authority'])
  result=lib.rekey_plan(root,pin);result.update(cap_activation_authorized=False,query_dispatch_authorized=False,publication_authorized=False);return result
def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--manifest-ref',required=True);p.add_argument('--decision-ref',required=True);p.add_argument('--publish',action='store_true');p.add_argument('--offline-rekey-plan',action='store_true');a=p.parse_args();need(not(a.publish and a.offline_rekey_plan),'ONE_OPERATION_ONLY');result=offline_rekey_plan(a.root.resolve(),json.loads(a.manifest_ref),json.loads(a.decision_ref))if a.offline_rekey_plan else execute(a.root.resolve(),json.loads(a.manifest_ref),json.loads(a.decision_ref),a.publish);print(json.dumps(result,default=str))
if __name__=='__main__':main()
