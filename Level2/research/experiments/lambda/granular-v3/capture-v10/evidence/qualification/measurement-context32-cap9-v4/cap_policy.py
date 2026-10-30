import source_hook
"""Exact owner-authorized calibration exception; no raw configuration rewrite."""
import contextlib,copy,hashlib,json,os,runpy
from pathlib import Path
CAMPAIGN_SHA='30ba3fcd299e83c31f0a5b86809ed56a48c3977bd0b456a872c0607bbd000252'
POLICY_PATH='evidence/qualification/calibration-r4-recovery-v1/owner-decision.approved.json'
POLICY_SHA='830baab832aa70abf0b31aeef5ec09666b59f23b8e52d5b2d8782ffa271c4ab6'
CELL='Q3-sf1-m3072-n1'
ATTEMPT='9a538fe3-9ff1-4a94-9c04-08c21a48120c'
REQUEST_SHA='a5635abbd3721da346b1db4018b5fd83fac6a0e8fe79b1acab48fbd1f637c508'
OVERRIDES={CELL:9}
RESOLUTION_SHA='f4b4db9f27cd031fde86a1184867350c82ad9743d461d4b6d4939cca6be523c4'
RECOVERY_REFS={'evidence/qualification/calibration-owner-ambiguity-resolution-v1/resolution-evidence.json':'438002426d22c3519b58a61d7e26ebd64917b010116500844cdfa511ee8b0975','evidence/qualification/calibration-owner-ambiguity-resolution-v1/append-result.json':'864b68110d6a6df13068da351c8cc6c2258d71c83ae05d873aae5a56643504bc'}
BASE={'cap':8,'cells':48,'conditioning':2,'retained':3,'seed':3103}
def need(ok,code):
 if not ok:raise ValueError(code)
def reference():return {'path':POLICY_PATH,'sha256':POLICY_SHA}
def regular(root,rel):
 p=Path(rel);need(not p.is_absolute() and '..' not in p.parts and not any('reserve' in v.lower() or 'confirmation' in v.lower() for v in p.parts),'CAP_POLICY_PATH_SCOPE');current=Path(root)
 for part in p.parts:current/=part;need(not current.is_symlink(),'CAP_POLICY_SYMLINK')
 need(current.is_file(),'CAP_POLICY_MISSING');return current
def validate(root):
 p=regular(root,POLICY_PATH);raw=p.read_bytes();need(hashlib.sha256(raw).hexdigest()==POLICY_SHA,'OWNER_POLICY_CHANGED');v=json.loads(raw)
 need(v.get('status')=='OWNER_APPROVED_TRANSPORT_AMBIGUITY_CONTINUATION' and v.get('approved_by')=='human_owner' and v.get('selected_option')=='continue' and bool(v.get('owner_approval_evidence')) and type(v.get('approved_unix_ns')) is int,'OWNER_APPROVAL_REQUIRED')
 need(v.get('cell_id')==CELL and v.get('attempt_id')==ATTEMPT and v.get('request_sha256')==REQUEST_SHA,'OWNER_POLICY_IDENTITY_CHANGED');x=v.get('option_continue',{})
 need(x.get('cell_cap_current')==8 and x.get('cell_cap_proposed')==9 and x.get('global_ceiling')==15584 and x.get('shared_calibration_allocation')==634 and x.get('attempt_cap_refunded') is False and x.get('benchmark_eligible') is False and x.get('original_attempt_retried') is False and x.get('timing_values') is None,'OWNER_POLICY_SCOPE_CHANGED')
 for rel,h in RECOVERY_REFS.items():need(hashlib.sha256(regular(root,rel).read_bytes()).hexdigest()==h,'ORIGINAL_RESOLUTION_PROOF_CHANGED')
 return v
def normalized(config):
 value=copy.deepcopy(config);definition=value['blocks']['calibration'];expected=dict(BASE,approved_cell_caps=OVERRIDES)
 need(definition==BASE or definition==expected,'CALIBRATION_DEFINITION_CHANGED');value['blocks']['calibration']=expected
 need(value['attempt_ceiling']==15584,'GLOBAL_CEILING_CHANGED');return value
@contextlib.contextmanager
def _installed_policy_original(root,campaign,controller,journal=None):
 validate(root);original_configuration=campaign.configuration;original_append=controller.append_jsonl;original_run_path=runpy.run_path
 def configuration(request_root):
  need(Path(request_root).resolve()==Path(root).resolve(),'CAP_POLICY_ROOT_CHANGED');validate(root);return normalized(original_configuration(request_root))
 def append(path,row):
  value=original_append(path,row)
  if row.get('record_type')=='DISPATCH' and row.get('block') in ('calibration','overhead') and journal is not None:journal({'event':'SOURCE_VERIFICATION_ADAPTER_DISPATCH','attempt_id':row['attempt_id'],'block':row['block'],'adapter':source_hook.reference(),'cache_used':False})
  if row.get('record_type')=='DISPATCH' and row.get('block')=='calibration' and journal is not None:
   journal({'event':'CALIBRATION_CELL_CAP_POLICY_DISPATCH','attempt_id':row['attempt_id'],'cell_id':row['cell_id'],'effective_cap':9 if row['cell_id']==CELL else 8,'policy':reference(),'dispatch_row_sha256':hashlib.sha256(json.dumps(row,sort_keys=True,separators=(',',':')).encode()).hexdigest(),'original_attempt_retried':False})
  return value
 def run_path(path,init_globals=None,run_name=None):
  if Path(path).resolve()!=Path(root).resolve()/'python/campaign.py' or run_name!='__main__':return original_run_path(path,init_globals=init_globals,run_name=run_name)
  source=regular(root,'python/campaign.py');need(hashlib.sha256(source.read_bytes()).hexdigest()==CAMPAIGN_SHA,'CAP_POLICY_CAMPAIGN_SOURCE_CHANGED')
  loaded=original_run_path(str(source),init_globals=init_globals,run_name='measurement_cap_policy_loaded')
  function=loaded.get('configuration');main=loaded.get('main');need(callable(function) and callable(main) and function.__globals__ is main.__globals__,'CAP_POLICY_MAIN_NAMESPACE_INVALID')
  namespace=function.__globals__;source_hook.assert_namespace(namespace);original_name=namespace.get('__name__')
  def main_configuration(request_root):
   need(Path(request_root).resolve()==Path(root).resolve(),'CAP_POLICY_ROOT_CHANGED');validate(root);return normalized(function(request_root))
  namespace['configuration']=main_configuration;namespace['__name__']='__main__'
  if journal is not None:journal({'event':'CAP_POLICY_MAIN_NAMESPACE','target_sha256':CAMPAIGN_SHA,'policy':reference(),'raw_config_changed':False,'native_request_fields_added':False})
  try:main();return dict(namespace)
  finally:namespace['configuration']=function;namespace['__name__']=original_name
 campaign.configuration=configuration;controller.append_jsonl=append;runpy.run_path=run_path
 try:yield
 finally:campaign.configuration=original_configuration;controller.append_jsonl=original_append;runpy.run_path=original_run_path

def validate_resolution(records):
 dispatch=[r for r in records if r.get('record_type')=='DISPATCH' and r.get('attempt_id')==ATTEMPT]
 terminal=[r for r in records if r.get('record_type') in ('OUTCOME','RESOLUTION') and r.get('attempt_id')==ATTEMPT]
 need(len(dispatch)==len(terminal)==1 and dispatch[0].get('cell_id')==CELL and dispatch[0].get('request_sha256')==REQUEST_SHA and terminal[0].get('cell_id')==CELL,'ORIGINAL_UNKNOWN_ATTEMPT_NOT_SETTLED')
 need(hashlib.sha256((json.dumps(terminal[0],sort_keys=True,separators=(',',':'))+'\n').encode()).hexdigest()==RESOLUTION_SHA,'ORIGINAL_RESOLUTION_CANONICAL_CHANGED')
 need(terminal[0]['record_type']=='RESOLUTION' and terminal[0].get('qualification',{}).get('benchmark_eligible') is not True and not terminal[0].get('observation',{}).get('query_success'),'ORIGINAL_UNKNOWN_RESOLUTION_NOT_EXCLUDED')

@contextlib.contextmanager
def installed_policy(root,campaign,controller,journal=None):
 need(Path(source_hook.__file__).resolve()==Path(__file__).resolve().with_name('source_hook.py') and hashlib.sha256(Path(source_hook.__file__).read_bytes()).hexdigest()=='208902d537d16c59b4e886dca516dcc4335d5b0b6c76103b0be3e905129355d7','SOURCE_HOOK_CHANGED')
 raw_controller=source_hook.canonical_controller(controller)
 with source_hook.installed(root,campaign,raw_controller,journal):
  with _installed_policy_original(root,campaign,raw_controller,journal):yield
