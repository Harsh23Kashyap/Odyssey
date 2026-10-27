"""Finite postqualification phase and frozen-prediction contracts; reserve excluded."""
import hashlib,importlib.util,json,sys
from pathlib import Path
BLOCKS=('auxiliary','discovery','confirmation')
BASE_GATES=('prepare','references','verify-local','freeze-source','build','forecast','inputs','input-heads','deploy','readiness','platform-readiness','operator-mapping','stress','platform-stress','calibration','platform-calibration','overhead','platform-overhead','faults','platform-faults','qualification')
BUDGET_REL='evidence/qualification/bounded-fault-driver-v1/budget_adapter.py'
CONTRACT_REL='evidence/qualification/bounded-fault-driver-v1/fault_contract.py'
MODELS_SHA256='d45d3316e49512686e73259291a577300cbc727c5680eb40b88217b0df9bdd83'
PINS={BUDGET_REL:'5b46860d7b3eae542f2c5d93b35cdc4a4cea38f81771de2d6588c704d1c2b4e1',CONTRACT_REL:'df1748ed512445a432ebb27399e9f991b4d61a93047706f9a5911901d4c15706'}
def need(ok,code):
 if not ok:raise RuntimeError(code)
def sha(path):
 path=Path(path);need(path.is_file()and not path.is_symlink(),'PHASE_FILE_MISSING_OR_SYMLINK');return hashlib.sha256(path.read_bytes()).hexdigest()
def regular(root,relative):
 rel=Path(relative);need(not rel.is_absolute()and '..'not in rel.parts and not any('reserve'in p.lower()for p in rel.parts),'PHASE_PATH_SCOPE');p=Path(root)
 for part in rel.parts:p=p/part;need(not p.is_symlink(),'PHASE_PATH_SYMLINK')
 need(p.is_file(),'PHASE_FILE_MISSING:'+str(relative));return p

def required_gates(block):
 need(block in BLOCKS,'POSTQUALIFICATION_BLOCK_ONLY')
 return BASE_GATES+(('auxiliary','platform-auxiliary')if block in('discovery','confirmation')else())+(('discovery','platform-discovery','freeze')if block=='confirmation'else())

def guard_phase_access(root,block,config):
 need(block in BLOCKS,'POSTQUALIFICATION_BLOCK_ONLY');root=Path(root).resolve()
 for directory in {root,*((root/rel).resolve()for rel in config.get('related_campaign_roots',[]))}:
  for rel in ('evidence/sealed-reserve/reserve.jsonl','evidence/raw/reserve.jsonl'):
   p=directory/rel;need(not p.exists()and not p.is_symlink(),'RESERVE_LEDGER_EXISTS_NO_READ')
  if block!='confirmation':
   for rel in ('evidence/raw/confirmation.jsonl','evidence/sealed-confirmation/confirmation.jsonl','evidence/predictions/confirmation.jsonl'):
    p=directory/rel;need(not p.exists()and not p.is_symlink(),'CONFIRMATION_DATA_NOT_ALLOWED_BEFORE_FROZEN_EVALUATION')

def no_reserve_budget(root,controller,block):
 root=Path(root).resolve()
 for rel,h in PINS.items():need(sha(regular(root,rel))==h,'REVIEWED_PRIVATE_BUDGET_SOURCE_CHANGED')
 original=list(sys.path)
 try:
  existing=sys.modules.get('fault_contract')
  need(existing is None or Path(existing.__file__).resolve()==(root/CONTRACT_REL).resolve(),'PRIVATE_CONTRACT_MODULE_ORIGIN_CHANGED')
  sys.path.insert(0,str((root/BUDGET_REL).parent));spec=importlib.util.spec_from_file_location('postqualification_private_budget',root/BUDGET_REL);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);counter=m.load(controller)
 finally:sys.path[:]=original
 def bounded(directory,config):guard_phase_access(directory,block,config);return counter(directory,config)
 return bounded
class ControllerView:
 def __init__(self,original,counter):self.original,self.counter=original,counter
 def __getattr__(self,name):return getattr(self.original,name)
 def shared_budget_summary(self,root,config):return self.counter(root,config)
def controller_view(root,controller,block):return ControllerView(controller,no_reserve_budget(root,controller,block))

def production_models(root):
 root=Path(root).resolve();path=regular(root,'python/models.py')
 need(sha(path)==MODELS_SHA256,'PRODUCTION_MODELS_SOURCE_CHANGED')
 existing=sys.modules.get('models')
 need(existing is None or Path(getattr(existing,'__file__','')).resolve()==path.resolve(),'PRODUCTION_MODELS_MODULE_ORIGIN_CHANGED')
 original=list(sys.path)
 try:
  sys.path.insert(0,str(root/'python'));import models
  need(Path(models.__file__).resolve()==path.resolve(),'PRODUCTION_MODELS_MODULE_ORIGIN_CHANGED')
  return models
 finally:sys.path[:]=original

def freeze_identity(root,block,campaign):
 root=Path(root);qgate=campaign.require_gate(root,'qualification');terminal=json.loads(regular(root,qgate['receipt_path']).read_bytes())
 need(terminal.get('status')=='SUCCEEDED'and terminal.get('result',{}).get('status')=='QUALIFIED_INSTRUMENTED_TIMINGS','FULL_QUALIFICATION_NOT_ESTABLISHED')
 if block!='confirmation':return None
 gate=campaign.require_gate(root,'freeze');path=regular(root,'evidence/models/frozen.json');bundle=json.loads(path.read_bytes())
 models=production_models(root);models.validate_bundle(bundle)
 return {'path':'evidence/models/frozen.json','file_sha256':sha(path),'model_sha256':bundle['model_sha256'],'freeze_gate_sha256':sha(root/'evidence/gates/freeze.json'),'freeze_receipt_sha256':gate['receipt_sha256']}

def validate_predictions(root,block,state,dispatches,terminals,requests):
 need(block in BLOCKS,'POSTQUALIFICATION_BLOCK_ONLY');root=Path(root)
 if block!='confirmation':
  need(all(d.get('prediction_receipt_sha256')is None for d in dispatches.values()),'CAPTURE_ONLY_UNEXPECTED_PREDICTION')
  return {'status':'CAPTURE_ONLY_NO_PREDICTION','count':0}
 frozen=state['frozen_model'];need(frozen and sha(regular(root,frozen['path']))==frozen['file_sha256'],'FROZEN_MODEL_CHANGED')
 models=production_models(root)
 bundle=json.loads((root/frozen['path']).read_bytes());models.validate_bundle(bundle);need(bundle['model_sha256']==frozen['model_sha256'],'FROZEN_MODEL_ID_CHANGED')
 path=regular(root,'evidence/predictions/confirmation.jsonl');raw=path.read_bytes();need(raw.startswith(state['prediction_raw']),'PREDICTION_LEDGER_PREFIX_CHANGED')
 delta=raw[len(state['prediction_raw']):];lines=delta.splitlines(keepends=True);need(all(x.endswith(b'\n')for x in lines),'PREDICTION_LEDGER_TORN')
 rows=[json.loads(x)for x in lines];indexed={x.get('attempt_id'):x for x in rows};need(len(indexed)==len(rows)and set(indexed)==set(dispatches),'PREDICTION_DISPATCH_SET_MISMATCH')
 for aid,d in dispatches.items():
  request=requests[aid];p=indexed[aid];outcome=terminals[aid];saved=regular(root,str(Path(d['request_path']).with_name('prediction.json')))
  need(json.loads(saved.read_bytes())==p,'PREDICTION_FILE_LEDGER_MISMATCH')
  need(p.get('record_type')=='PREDICTION_BEFORE_INVOKE'and p.get('model_sha256')==bundle['model_sha256']and p.get('receipt_sha256')==models.digest({k:v for k,v in p.items()if k!='receipt_sha256'}),'PREDICTION_MODEL_OR_RECEIPT_HASH_MISMATCH')
  need(type(p.get('issued_utc_ns'))is int and type(d.get('dispatch_started_utc_ns'))is int and p['issued_utc_ns']<=d['dispatch_started_utc_ns'],'PREDICTION_NOT_ANCHORED_BEFORE_DISPATCH')
  need(d.get('prediction_receipt_sha256')==p['receipt_sha256']==outcome.get('observation',{}).get('prediction_receipt_sha256'),'PREDICTION_DISPATCH_OUTCOME_BINDING_MISMATCH')
  expected=models.receipt(bundle,dict(request,feature_snapshots={'preinvoke':request['preinvoke_snapshot']}))
  ignored={'issued_utc','issued_utc_ns','receipt_sha256'}
  need({k:v for k,v in p.items()if k not in ignored}=={k:v for k,v in expected.items()if k not in ignored},'ORIGINAL_FROZEN_PREDICTION_SEMANTICS_MISMATCH')
 return {'status':'ORIGINAL_FROZEN_PREINVOKE_RECEIPTS_VALIDATED','count':len(rows),'model_sha256':bundle['model_sha256'],'receipts':{aid:p['receipt_sha256']for aid,p in indexed.items()},'recomputed_receipts_published':False}
