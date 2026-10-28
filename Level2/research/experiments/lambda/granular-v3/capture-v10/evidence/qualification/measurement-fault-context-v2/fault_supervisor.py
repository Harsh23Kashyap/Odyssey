"""Pending, one-attempt fault supervisor. No automatic campaign admission."""
import argparse,hashlib,json,pathlib,sys,uuid
from fault_contract import CASES,need,FaultGuardError,classify
HERE=pathlib.Path(__file__).resolve().parent
REQUIRED_GATES={'readiness','platform-readiness','stress','platform-stress','calibration','platform-calibration','overhead','platform-overhead','deploy','operator-mapping'}

def sha(p):return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
def unique(rows,kind):
 rs=[r for r in rows if r.get('record_type')==kind];d={r.get('attempt_id'):r for r in rs};need(len(d)==len(rs)and None not in d,'DUPLICATE_OR_INVALID_LEDGER');return d

def baseline(value):
 need(value.get('status')=='ROOT_REVIEWED_FAULT_BASELINE'and value.get('reviewer'),'FAULT_BASELINE_PENDING_ROOT_REVIEW')
 expected={'scope':'FAULTS_ONE_ATTEMPT_ONLY','max_worker_attempts':1,'cell_cap':1,'fault_cells':16,'fault_allocation':16,'global_ceiling':15584,'max_new_sessions':2,'analysis_ceiling':1536,'main_campaign_admitted':False,'reserve_access':False}
 need(all(type(value.get(k))is type(v)and value[k]==v for k,v in expected.items()),'FAULT_BASELINE_LIMIT_CHANGED')
 need(isinstance(value.get('pins'),dict)and value['pins']and isinstance(value.get('counters'),dict),'FAULT_BASELINE_IDENTITIES_PENDING')
 from fault_case_protocol import POLICY
 need(value.get('allowed_qualification_errors')==POLICY,'FAULT_EXPECTED_SOURCE_PROTOCOL_PENDING')
 need(set(value.get('required_gates')or[])>=REQUIRED_GATES,'FAULT_PREDECESSOR_GATES_PENDING')
 for key in('global_dispatches','shared_fault_dispatches','fault_dispatches','fault_outcomes','analysis_dispatches','analysis_outcomes'):need(type(value['counters'].get(key))is int and value['counters'][key]>=0,'FAULT_BASELINE_COUNTER_INVALID')
 need(value['counters']['fault_dispatches']==value['counters']['fault_outcomes']and value['counters']['analysis_dispatches']==value['counters']['analysis_outcomes'],'FAULT_BASELINE_UNSETTLED')
 return value

def owned_interval(owner,batch,cfg,create,action):
 ack=owner.root/'evidence/control/stop-resumed.json';need(not ack.exists(),'UNOWNED_ACK_PRESENT');owner._fault_ack_create_attempted=False;primary=None
 try:create();return action()
 except BaseException as e:
  primary=e;owner._retire_owned_ack_after_exception(ack,batch,cfg,e,created_by_this_locked_call=owner._fault_ack_create_attempted);raise
 finally:
  if owner._fault_ack_create_attempted and ack.exists():
   try:owner._archive_ack_under_locks(ack,batch,cfg)
   except BaseException as e:
    owner._retire_owned_ack_after_exception(ack,batch,cfg,e,created_by_this_locked_call=True)
    if primary:primary.add_note('FAULT_ACK_RETIREMENT_FAILED:'+type(e).__name__)
    else:raise

class Supervisor:
 def __init__(self,root,baseline_path,baseline_sha):
  self.root=pathlib.Path(root).resolve();self.path=pathlib.Path(baseline_path).resolve();self.baseline_sha=baseline_sha;need(self.path.is_relative_to(HERE)and not self.path.is_symlink()and sha(self.path)==baseline_sha,'FAULT_BASELINE_PATH_OR_HASH');self.base=baseline(json.loads(self.path.read_bytes()))
  # No production imports or operational objects before reviewed baseline validation.
  old_path=sys.path[:]
  try:
   sys.path.insert(0,str(self.root/'python'));import campaign,controller,archive_auditor_session
   need(all(pathlib.Path(m.__file__).resolve()==self.root/'python'/n for m,n in ((campaign,'campaign.py'),(controller,'controller.py'),(archive_auditor_session,'archive_auditor_session.py'))),'PRODUCTION_MODULE_ORIGIN_CHANGED')
  finally:sys.path[:]=old_path
  import helper_adapter,budget_adapter
  self.budget=budget_adapter.load(controller)
  self.campaign,self.controller,self.client=campaign,controller,archive_auditor_session;self.helper=helper_adapter.load(self.root)
  self.run_id=str(uuid.uuid4());self.run_dir=HERE/'runs'/self.run_id;self.progress=self.run_dir/'progress.jsonl';self.owner=object.__new__(self.helper.SupervisedReadinessDriver)
  for k,v in {'root':self.root,'run_id':self.run_id,'run_dir':self.run_dir,'progress_path':self.progress,'campaign':campaign,'controller':controller}.items():setattr(self.owner,k,v)
 def snapshot(self):
  need(sha(self.path)==self.baseline_sha,'FAULT_BASELINE_CHANGED')
  for rel,h in self.base['pins'].items():
   p=pathlib.Path(rel);need(not p.is_absolute()and '..'not in p.parts and not any('reserve'in x for x in p.parts),'FAULT_PIN_PATH');p=self.root/p;need(p.is_file()and not p.is_symlink()and sha(p)==h,'FAULT_PIN_CHANGED:'+rel)
  required={'config/campaign.json','python/controller.py','python/campaign.py','python/qualification.py','python/archive_auditor_session.py','python/archive_auditor_binding.json','evidence/source/freeze.json','evidence/build/manifest.json','evidence/qualification/telemetry-allocation-x86.json','evidence/orders/faults.json','evidence/control/stop-request.json',*[str(p.relative_to(self.root))for p in HERE.glob('*.py')]};need(required<=set(self.base['pins']),'FAULT_REQUIRED_PIN_MISSING')
  for gate in self.base.get('required_gates',[]):self.campaign.require_gate(self.root,gate)
  need(set(self.base.get('required_gates',[]))>={'readiness','platform-readiness','stress','platform-stress','calibration','platform-calibration','overhead','platform-overhead','deploy','operator-mapping'},'FAULT_PREDECESSOR_GATES_PENDING')
  cfg=self.campaign.configuration(self.root);need(cfg['blocks']['faults']=={'cap':1,'cells':16,'conditioning':0,'retained':1,'seed':3109},'FAULT_DEFINITION_CHANGED')
  order=json.loads((self.root/'evidence/orders/faults.json').read_bytes());need(order==self.controller.cells(cfg,'faults'),'FAULT_ORDER_CHANGED')
  rows=self.controller.read_records(self.controller.ledger_path(self.root,'faults'));ds=unique(rows,'DISPATCH');ts={**unique(rows,'OUTCOME'),**unique(rows,'RESOLUTION')};need(set(ds)==set(ts)and len(ts)==len(unique(rows,'OUTCOME'))+len(unique(rows,'RESOLUTION')),'FAULT_UNSETTLED_OR_DUPLICATE_TERMINAL')
  analysis=self.controller.read_records(self.root/self.controller.ARCHIVE_AUDITOR_SESSION_LEDGER);ad=unique(analysis,'DISPATCH');at=unique(analysis,'OUTCOME');need(set(ad)==set(at),'FAULT_UNSETTLED_ANALYSIS')
  protected={}
  for block in cfg['blocks']:
   if block in('reserve','faults'):continue
   p=self.controller.ledger_path(self.root,block);r=self.controller.read_records(p);need(set(unique(r,'DISPATCH'))==set({**unique(r,'OUTCOME'),**unique(r,'RESOLUTION')}),'OTHER_PENDING_WORKER')
   protected[str(p.relative_to(self.root))]={'exists':p.exists(),'bytes':p.read_bytes()if p.exists()else None}
  budget=self.budget(self.root,cfg);counts={'global_dispatches':budget['total_dispatches'],'shared_fault_dispatches':budget['blocks']['faults']['dispatches'],'fault_dispatches':len(ds),'fault_outcomes':len(ts),'analysis_dispatches':len(ad),'analysis_outcomes':len(at)};need(counts==self.base['counters'],'FAULT_BASELINE_COUNTER_CHANGED')
  need(budget['attempt_ceiling']==15584 and budget['blocks']['faults']['allocation']==16 and budget['remaining_global']>=3 and budget['blocks']['faults']['remaining']>=1 and len(ad)+2<=1536,'FAULT_BUDGET')
  planned=next((c for c in order if c['cell_id']not in {r['cell_id']for r in ds.values()}),None);need(planned is not None,'NO_UNATTEMPTED_FAULT_CELL')
  return {'cfg':cfg,'rows':rows,'analysis':analysis,'counts':counts,'planned':planned,'protected':protected,'fault_raw':self.controller.ledger_path(self.root,'faults').read_bytes()if self.controller.ledger_path(self.root,'faults').exists()else b'','analysis_raw':(self.root/self.controller.ARCHIVE_AUDITOR_SESSION_LEDGER).read_bytes()}
 def preflight(self):s=self.snapshot();return {'status':'FAULT_PREFLIGHT_ONLY','planned':s['planned'],'aws_calls':0}
 def apply(self):
  self.run_dir.mkdir(parents=True,exist_ok=False);batch=self.run_dir/'batch-01';batch.mkdir();state=self.snapshot();cfg=state['cfg']
  def create():
   with self.campaign.campaign_lock(self.root),self.controller.shared_budget_lock(self.root,cfg):
    again=self.snapshot();need(again['counts']==state['counts']and again['planned']==state['planned'],'FAULT_CHANGED_BEFORE_ACK');ack=self.root/'evidence/control/stop-resumed.json';need(not ack.exists(),'UNOWNED_ACK_UNDER_LOCK')
    review={'run_id':self.run_id,'batch':1,'scope':'FAULTS_ONLY','operation':'ROOT_REVIEWED_FAULT_ONE_ATTEMPT','planned_cell':state['planned']['cell_id'],'limit':1,'baseline_sha256':sha(self.path),'main_campaign_admitted':False};rp=batch/'root-reviewed-batch.json';self.campaign.atomic_create_json(rp,review)
    self.owner._fault_ack_create_attempted=True;self.campaign.atomic_create_json(ack,{'campaign_id':cfg['campaign_id'],'operation':'RESUME_AFTER_REVIEW','stop_request_sha256':sha(self.root/'evidence/control/stop-request.json'),'review_path':str(rp.relative_to(self.root)),'review_sha256':sha(rp),'scope':'FAULTS_ONLY','query_attempt_limit':1});need(self.controller.stop_requested(self.root,cfg)is None,'FAULT_ACK_NOT_ACCEPTED')
  result=owned_interval(self.owner,batch,cfg,create,lambda:self.owner._invoke(batch,'faults-cli','python/campaign.py',['--root',str(self.root),'faults','--limit','1']))
  for rel,old in state['protected'].items():
   p=self.root/rel;need(p.exists()==old['exists']and(not old['exists']or p.read_bytes()==old['bytes']),'OTHER_LEDGER_CHANGED')
  fp=self.controller.ledger_path(self.root,'faults');ap=self.root/self.controller.ARCHIVE_AUDITOR_SESSION_LEDGER;need(fp.read_bytes().startswith(state['fault_raw'])and ap.read_bytes().startswith(state['analysis_raw']),'FAULT_LEDGER_PREFIX_MUTATED')
  rows=self.controller.read_records(fp);ds=unique(rows,'DISPATCH');outs=unique(rows,'OUTCOME');new=set(ds)-set(unique(state['rows'],'DISPATCH'));newout=set(outs)-set(unique(state['rows'],'OUTCOME'))
  if not new and not newout:
   need(ap.read_bytes()==state['analysis_raw'],'ZERO_PROGRESS_ANALYSIS_CHANGED');raise FaultGuardError('FAULT_ZERO_PROGRESS_NO_RETRY_REVIEW')
  need(len(new)==1 and new==newout,'FAULT_DISPATCH_OUTCOME_DELTA');aid=next(iter(new));dispatch=ds[aid];request_path=self.root/dispatch['request_path'];need(request_path.resolve().is_relative_to(self.root)and not request_path.is_symlink()and sha(request_path)==dispatch['request_sha256'],'FAULT_REQUEST_CHANGED');request=json.loads(request_path.read_bytes())
  analysis=self.controller.read_records(ap);newids=set(unique(analysis,'DISPATCH'))-set(unique(state['analysis'],'DISPATCH'));need(1<=len(newids)<=2 and newids<=set(unique(analysis,'OUTCOME')),'FAULT_SESSION_PENDING_OR_DELTA')
  live=self.budget(self.root,cfg);need(live['total_dispatches']==state['counts']['global_dispatches']+1+len(newids)and live['blocks']['faults']['dispatches']==state['counts']['shared_fault_dispatches']+1,'FAULT_CHARGE_DELTA')
  registry=self.controller.read_records(self.root/'evidence/qualification/in-region-archive-auditor/job-registry.jsonl');jobbudget=self.controller.read_records(self.root/'evidence/qualification/in-region-archive-auditor/job-budget.jsonl');jobs=[r for r in registry if r.get('session_id')in newids];need(jobs==[r for r in jobbudget if r.get('session_id')in newids]and {r.get('attempt_id')for r in jobs}=={aid},'FAULT_JOB_SCOPE')
  from fault_archive import audit
  _,_,s3,_=self.controller.session_clients(cfg);binding=self.client.validate_auditor_binding(self.controller.load_archive_auditor_policy(self.root)['binding'])
  before_audit_fault=fp.read_bytes();before_audit_analysis=ap.read_bytes()
  proof=audit(self.root,batch/'archive-proof',s3,binding,[r for r in analysis if(r.get('session_id')or r.get('attempt_id'))in newids],jobs,{aid:request},{aid:outs[aid]},self.client)
  need(fp.read_bytes()==before_audit_fault and ap.read_bytes()==before_audit_analysis,'FAULT_AUDIT_MUTATED_LEDGER')
  from fault_case_protocol import classify as protocol_classify
  from qualification import qualify
  verdict=protocol_classify(state['planned']['fault_case'],state['planned'],request,outs[aid],self.controller.validate_fault_outcome,qualify,classify,proof,self.root,binding,self.client)
  # Recheck original source/gates and exact new settled baseline through immutable pins.
  need(sha(self.path)==self.baseline_sha,'FAULT_BASELINE_CHANGED_AFTER_SLICE')
  for rel,h in self.base['pins'].items():need(sha(self.root/rel)==h,'FAULT_PIN_CHANGED_AFTER_SLICE')
  for rel,old in state['protected'].items():
   p=self.root/rel;need(p.exists()==old['exists']and(not old['exists']or p.read_bytes()==old['bytes']),'OTHER_LEDGER_CHANGED_DURING_AUDIT')
  report={'status':'FAULT_SLICE_SETTLED_REVIEW_BEFORE_NEXT','attempt_id':aid,'verdict':verdict,'archive':proof,'new_worker_attempts':1,'new_sessions':len(newids),'main_campaign_admitted':False};self.campaign.atomic_create_json(batch/'slice-result.json',report);return report

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=pathlib.Path,default=pathlib.Path.cwd());p.add_argument('--baseline',type=pathlib.Path,default=HERE/'baseline.pending.json');p.add_argument('--baseline-sha',required=True);p.add_argument('--apply',action='store_true');a=p.parse_args();s=Supervisor(a.root,a.baseline,a.baseline_sha);print(json.dumps(s.apply()if a.apply else s.preflight(),sort_keys=True))
if __name__=='__main__':main()
