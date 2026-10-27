"""Dedicated machine-only reserve capture. Do not launch through generic record_command."""
from pathlib import Path
import argparse,contextlib,hashlib,importlib.util,json,os,socket,sys,traceback,uuid
from unittest.mock import patch
GATES=('prepare','references','verify-local','freeze-source','build','forecast','inputs','input-heads','deploy','readiness','platform-readiness','operator-mapping','stress','platform-stress','calibration','platform-calibration','overhead','platform-overhead','faults','platform-faults','qualification','auxiliary','platform-auxiliary','discovery','platform-discovery','freeze','confirmation','platform-confirmation','report')
LEDGER='evidence/sealed-reserve/reserve.jsonl'
POLICY={'cells':160,'conditioning':2,'retained':10,'cap':24}
METADATA='evidence/qualification/postresponse-transport-v17/lambda_metadata.py'
METADATA_SHA='5ea9b4d8fcd0e8a28590d7134740dc03420833b76a63284a55f08092f0c27e3f'
DNS='evidence/qualification/postresponse-transport-v17/transport_entrypoint.py'
RETRY='evidence/qualification/postresponse-transport-v17/retry_verifier.py'
RETRY_SHA='0a8f291f466e7a48c731501b7fe3abf8437c23a1e884df4ccea258b1f0e10ce8'
DNS_SHA='8ab32e5886b693632c8099ae6c459e1cd2bae5386aea5e15cad3da90f9abdcd8'
def need(ok,code):
 if not ok:raise ValueError(code)
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def raw_json(value):return (json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def path(root,rel,exists=True,sealed=False):
 rel=Path(rel);need(not rel.is_absolute() and '..' not in rel.parts,'PATH_SCOPE')
 if not sealed:need(not any(x in ('reserve','sealed-reserve') or 'confirmation' in x for x in rel.parts),'NONSEALED_INPUT_SCOPE')
 out=Path(root)
 for x in rel.parts:out=out/x;need(not out.is_symlink(),'SYMLINK_REFUSED')
 if exists:need(out.is_file(),'PINNED_FILE_MISSING')
 return out
def checked_destination(target):
 target=Path(target).absolute();cursor=Path(target.anchor)
 for part in target.parts[1:]:cursor=cursor/part;need(not cursor.is_symlink(),'DESTINATION_SYMLINK')
 return target
def create(target,value):
 target=checked_destination(target)
 target.parent.mkdir(parents=True,exist_ok=True)
 with target.open('xb') as f:f.write(raw_json(value));f.flush();os.fsync(f.fileno())
def load(name,target):
 spec=importlib.util.spec_from_file_location(name,target);module=importlib.util.module_from_spec(spec);sys.modules[name]=module;spec.loader.exec_module(module);return module

def admission(root,manifest,expected):
 root=Path(root).resolve();mp=Path(manifest);mp=mp if mp.is_absolute() else root/mp;need(mp.is_relative_to(root),'MANIFEST_OUTSIDE_ROOT');mp=path(root,mp.relative_to(root));need(sha(mp)==expected,'MANIFEST_CHANGED');v=json.loads(mp.read_bytes())
 need(v.get('schema_version')==1 and v.get('status')=='ROOT_REVIEWED_FINAL_SEALED_RESERVE_CAPTURE' and v.get('reviewer'),'PENDING_FINAL_CAPTURE_ADMISSION')
 need(v.get('mode')=='MACHINE_INTEGRITY_ONLY' and v.get('unseal') is False and v.get('consumes_independence') is False,'RESERVE_SCOPE')
 need(v.get('operation') in ('capture','platform','reconcile-worker','reconcile-session'),'OPERATION_NOT_ADMITTED')
 lower=1 if v['operation']=='capture' else 0
 upper=8 if v['operation']=='capture' else 0
 need(v.get('gates')==list(GATES) and v.get('policy')==POLICY and type(v.get('max_new_attempts')) is int and lower<=v['max_new_attempts']<=upper and type(v.get('max_new_sessions')) is int and 0<=v['max_new_sessions']<=9,'CAPTURE_POLICY_CHANGED')
 pins=v.get('pins');need(isinstance(pins,dict),'PINS_PENDING')
 required={'config/campaign.json','python/campaign.py','python/controller.py','python/models.py','python/archive_auditor_session.py','python/archive_auditor_binding.json','evidence/source/freeze.json','evidence/build/manifest.json','evidence/qualification/telemetry-allocation-x86.json','evidence/orders/reserve.json','evidence/models/frozen.json',METADATA,DNS,RETRY,'python/trace_reader.py','evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/admission.py','evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/package/source-manifest.json','evidence/qualification/sealed-reserve-capture-v3/sealed_recovery.py','evidence/qualification/sealed-reserve-capture-v3/reserve_privacy.py','python/archive.py','python/actions.py'}
 # Confirmation/report identities are permitted here as gate/model provenance,
 # never as raw confirmation observations or timing outputs.
 need(required.issubset(pins),'FINAL_CAPTURE_PINS_INCOMPLETE')
 for rel,h in pins.items():
  p=Path(rel);need(not p.is_absolute() and '..' not in p.parts and not any(x in ('reserve','sealed-reserve') for x in p.parts) and not rel.startswith(('evidence/raw/confirmation','evidence/derived/confirmation','evidence/predictions/confirmation','evidence/raw/reserve','evidence/derived/reserve','evidence/predictions/reserve')),'PIN_SCOPE')
 for rel,h in pins.items():need(sha(path(root,rel,sealed=True))==h,'CONTEXT_PIN_CHANGED')
 need(pins[METADATA]==METADATA_SHA and pins[DNS]==DNS_SHA and pins[RETRY]==RETRY_SHA,'TRANSPORT_CONTEXT_CHANGED')
 need(v.get('supervisor_sha256')==sha(Path(__file__)),'SUPERVISOR_CHANGED')
 need(not (root/'evidence/access-audit/reserve-consumed.json').exists(),'RESERVE_ALREADY_CONSUMED')
 return root,mp,v

def nonreserve_snapshot(root,config,controller,expected):
 required={str(controller.ledger_path(root,block).relative_to(root)) for block in config['blocks'] if block!='reserve'}
 need(isinstance(expected,dict) and set(expected)==required,'NONRESERVE_LEDGER_COVERAGE')
 for rel,wanted in expected.items():
  target=path(root,rel,exists=False,sealed=True);present=target.exists();need(wanted.get('exists') is present,'NONRESERVE_LEDGER_EXISTENCE_CHANGED')
  raw=target.read_bytes() if present else b'';need(wanted.get('sha256')==hashlib.sha256(raw).hexdigest(),'NONRESERVE_LEDGER_CHANGED')
  records=[json.loads(line) for line in raw.splitlines() if line];ds=[r['attempt_id'] for r in records if r.get('record_type')=='DISPATCH'];ts=[r['attempt_id'] for r in records if r.get('record_type') in ('OUTCOME','RESOLUTION')]
  need(len(ds)==len(set(ds)) and len(ts)==len(set(ts)) and set(ds)==set(ts),'PENDING_NONRESERVE_WORKER')
 return expected

def exact_origins(root,campaign,controller):
 need(Path(campaign.__file__).resolve()==root/'python/campaign.py' and Path(controller.__file__).resolve()==root/'python/controller.py','FOREIGN_PRODUCTION_MODULE_ORIGIN')

def create_owned_ack(target,value,ownership):
 target=checked_destination(target);target.parent.mkdir(parents=True,exist_ok=True);raw=raw_json(value)
 fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 ownership.update(created=True,expected_sha256=hashlib.sha256(raw).hexdigest())
 with os.fdopen(fd,'wb') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())

def integrity_read(root,relative,audit):
 target=path(root,relative,exists=False,sealed=True);need(relative==LEDGER or relative.startswith('evidence/sealed-reserve/'),'MACHINE_READ_SCOPE')
 audit({'status':'ALLOWED','mode':'INTEGRITY_ONLY','path_sha256':hashlib.sha256(relative.encode()).hexdigest(),'consumes_independence':False})
 return target.read_bytes() if target.exists() else b''

def state(root,config,controller,audit,allowed_pending=()):
 raw=integrity_read(root,LEDGER,audit);records=[json.loads(line) for line in raw.splitlines() if line]
 ds=[r['attempt_id'] for r in records if r.get('record_type')=='DISPATCH'];term=[r['attempt_id'] for r in records if r.get('record_type') in ('OUTCOME','RESOLUTION')]
 need(len(ds)==len(set(ds)) and len(term)==len(set(term)) and set(term).issubset(ds) and set(ds)-set(term)==set(allowed_pending),'UNRESOLVED_OR_DUPLICATE_RESERVE_ATTEMPT')
 order=json.loads(path(root,'evidence/orders/reserve.json').read_bytes());need(len(order)==160 and len({r['cell_id'] for r in order})==160,'RESERVE_ORDER_CHANGED')
 cells=controller.cell_terminal_states(config['blocks']['reserve'],order,records)
 return {'raw':raw,'records':records,'dispatches':len(ds),'terminals':len(term),'complete_cells':sum(r['feasibility_status']=='FEASIBLE_COMPLETE' for r in cells.values()),'confirmed_infeasible_cells':sum(r['feasibility_status']=='CONFIRMED_INFEASIBLE_IN_CAPTURE' for r in cells.values()),'dispatchable_cells':sum(r['terminal_status']=='INCOMPLETE' for r in cells.values()),'known_terminal_cells':sum(r['feasibility_status'] in ('FEASIBLE_COMPLETE','CONFIRMED_INFEASIBLE_IN_CAPTURE') for r in cells.values()),'ledger_sha256':hashlib.sha256(raw).hexdigest(),'pending':set(ds)-set(term)}

def sessions(root,controller,audit,allowed_pending=()):
 relative=controller.ARCHIVE_AUDITOR_SESSION_LEDGER
 audit({'status':'ALLOWED','mode':'INTEGRITY_ONLY','path_sha256':hashlib.sha256(relative.encode()).hexdigest(),'consumes_independence':False})
 target=path(root,relative,exists=False,sealed=True);records=[json.loads(x) for x in target.read_bytes().splitlines() if x] if target.exists() else []
 ds=[r['attempt_id'] for r in records if r.get('record_type')=='DISPATCH'];ts=[r['attempt_id'] for r in records if r.get('record_type') in ('OUTCOME','RESOLUTION')]
 need(len(ds)==len(set(ds)) and len(ts)==len(set(ts)) and set(ts).issubset(ds) and set(ds)-set(ts)==set(allowed_pending),'UNRESOLVED_OR_DUPLICATE_AUDITOR_SESSION')
 return len(ds)

class SealedAuditor:
 def __init__(self,owner,config,audit):
  need(owner.sealed_mode is True,'AUDITOR_NOT_SEALED');self.owner=owner;self.config=config;self.audit=audit
 def audit_trace(self,request,observation,receipt_observation,*,mode='ANALYSIS',**kwargs):
  prefix=self.config['aws']['artifact_prefix'].rstrip('/')+'/sealed-reserve/'+request['cell_id']+'/'+request['attempt_id']
  need(mode=='INTEGRITY_ONLY' and request.get('block')=='reserve' and request.get('artifact_prefix')==prefix,'AUDITOR_RESERVE_NAMESPACE_OR_MODE')
  proof=self.owner.audit_trace(request,observation,receipt_observation,mode=mode,**kwargs)
  need(type(proof.get('object_count')) is int and proof['object_count']>=0,'AUDITOR_OBJECT_COUNT_INVALID')
  need(proof.get('integrity_only') is True,'NONINTEGRITY_AUDITOR_RESULT')
  self.audit({'status':'PASS' if proof.get('byte_verification_complete') and proof.get('trace_complete') and proof.get('identity_coverage_complete') else 'FAIL','mode':'INTEGRITY_ONLY','object_count':proof.get('object_count',0),'proof_sha256':hashlib.sha256(raw_json(proof)).hexdigest(),'consumes_independence':False})
  return proof
 def __getattr__(self,name):return getattr(self.owner,name)

@contextlib.contextmanager
def installed(root,config,controller,metadata,dns,private,audit,limit,max_sessions):
 journal=lambda event:append(private/'metadata-events.jsonl',event)
 factory=controller.create_archive_auditor_client;execute=controller.execute_attempt;read=controller.read_records;calls=[0];sessions=[0];owners=[]
 def reserved_factory(r,c,s,b):
  need(Path(r).resolve()==root and c==config and b=='reserve','AUDITOR_FACTORY_SCOPE');owner=factory(r,c,s,b);need(owner is not None,'AUDITOR_REQUIRED')
  original=owner.dispatch_admission
  def admit(*args,**kwargs):
   need(sessions[0]<max_sessions,'RESERVE_SESSION_BOUND');sessions[0]+=1
   row=args[0] if args else kwargs['row'];append(private/'session-dispatch-guards.jsonl',{'schema_version':1,'session_id':row['attempt_id'],'mode':'INTEGRITY_ONLY','sealed_mode':True,'dispatch_row_sha256':hashlib.sha256(raw_json(row)).hexdigest()})
   return original(*args,**kwargs)
  owner.dispatch_admission=admit
  original_terminal=owner.terminal_admission;privacy_module=load('sealed_owned_terminal_privacy',Path(__file__).with_name('reserve_privacy.py'));owner.terminal_admission=privacy_module.wrap_terminal(original_terminal,root,private)
  owners.append((owner,original,original_terminal));return SealedAuditor(owner,config,audit)
 def guarded_execute(r,c,b,*args,**kwargs):
  need(Path(r).resolve()==root and b=='reserve' and c==config and calls[0]<limit,'BOUNDED_RESERVE_DISPATCH_SCOPE');calls[0]+=1;return execute(r,c,b,*args,**kwargs)
 def machine_records(target):
  if Path(target).resolve()==root/LEDGER:
   audit({'status':'ALLOWED','mode':'INTEGRITY_ONLY','path_sha256':hashlib.sha256(LEDGER.encode()).hexdigest(),'consumes_independence':False})
  return read(target)
 adapter=dns.DNSRetryAdapter(log_path=private/'dns-events.jsonl')
 with patch.object(controller,'create_archive_auditor_client',reserved_factory),patch.object(controller,'execute_attempt',guarded_execute),patch.object(controller,'read_records',machine_records),patch.object(socket,'getaddrinfo',adapter.getaddrinfo),metadata.installed_metadata_clients(controller,config,journal):
  try:yield
  finally:
   for owner,original,terminal in owners:owner.dispatch_admission=original;owner.terminal_admission=terminal

def append(target,value):
 target=checked_destination(target)
 target.parent.mkdir(parents=True,exist_ok=True)
 with target.open('ab') as f:f.write(raw_json(value));f.flush();os.fsync(f.fileno())

@contextlib.contextmanager
def sealed_stdio(private):
 # Redirect descriptors too: existing logging handlers and inherited subprocess
 # streams must not bypass Python's stdout/stderr redirectors.
 with (private/'stdout.bin').open('xb') as out,(private/'stderr.bin').open('xb') as err:
  saved_out,saved_err=os.dup(1),os.dup(2)
  try:
   os.dup2(out.fileno(),1);os.dup2(err.fileno(),2)
   with contextlib.redirect_stdout(__import__('io').TextIOWrapper(out,encoding='utf-8',write_through=True)),contextlib.redirect_stderr(__import__('io').TextIOWrapper(err,encoding='utf-8',write_through=True)):yield
  finally:
   os.dup2(saved_out,1);os.dup2(saved_err,2);os.close(saved_out);os.close(saved_err)

def recheck(root,mp,v,manifest_identity,campaign):
 need(sha(mp)==manifest_identity,'ADMISSION_CHANGED_DURING_OPERATION')
 for rel,h in v['pins'].items():need(sha(path(root,rel,sealed=True))==h,'SOURCE_OR_GATE_CHANGED_DURING_OPERATION')
 for name in GATES:campaign.require_gate(root,name)

@contextlib.contextmanager
def privacy_context(root,private,audit,controller):
 module=load('owned_reserve_privacy',Path(__file__).with_name('reserve_privacy.py'))
 with module.installed(root,private,audit,controller):yield module

def run_capture(root,mp,v,campaign,controller,metadata,dns):
 # All private logs are created only after final reviewed admission and gates.
 manifest_identity=sha(mp)
 config=campaign.configuration(root);need(config['campaign_id']==v['campaign_id'] and {k:config['blocks']['reserve'].get(k) for k in POLICY}==POLICY and config['attempt_ceiling']==15584,'CAMPAIGN_POLICY_CHANGED')
 for name in GATES:
  gate=campaign.require_gate(root,name);rel='evidence/gates/'+name+'.json';need(rel in v['pins'] and sha(path(root,rel,sealed=True))==v['pins'][rel] and gate['receipt_path'] in v['pins'] and gate['receipt_sha256']==v['pins'][gate['receipt_path']],'GATE_NOT_BOUND')
 run_id=uuid.uuid4().hex;private=path(root,'evidence/sealed-reserve/capture-control/'+run_id,exists=False,sealed=True);private.mkdir(parents=True,exist_ok=False)
 access=root/'evidence/access-audit/reserve-access.jsonl';audit=lambda x:append(access,dict(x,controller_source_sha256=v['pins']['python/controller.py']))
 public={'status':'FAIL','integrity_only':True,'consumes_independence':False};owned_ack={}
 ack=path(root,'evidence/control/stop-resumed.json',exists=False,sealed=True);need(not ack.exists() and not ack.is_symlink(),'PREEXISTING_ACK')
 with sealed_stdio(private),privacy_context(root,private,audit,controller) as privacy:
  try:
   before=state(root,config,controller,audit);before_sessions=sessions(root,controller,audit);need(before_sessions==v['baseline']['auditor_dispatches'],'AUDITOR_BASELINE_CHANGED');need(before['ledger_sha256']==v['baseline']['reserve_ledger_sha256'] and before['dispatches']==v['baseline']['reserve_dispatches'],'RESERVE_BASELINE_CHANGED')
   nonreserve_snapshot(root,config,controller,v['nonreserve_ledgers'])
   if before['known_terminal_cells']==160:
    recheck(root,mp,v,manifest_identity,campaign)
    public.update(status='PASS',capture_already_terminal=True,new_attempt_count=0,terminal_count=before['terminals'],complete_cell_count=before['complete_cells'],confirmed_infeasible_cell_count=before['confirmed_infeasible_cells'],known_terminal_cell_count=before['known_terminal_cells'],ledger_sha256=before['ledger_sha256'])
   else:
    need(before['dispatchable_cells']>0,'UNKNOWN_EXHAUSTED_CAPTURE_REQUIRES_REVIEW')
    import models
    need(Path(models.__file__).resolve()==root/'python/models.py','MODEL_RUNTIME_ORIGIN_CHANGED');model=json.loads(path(root,'evidence/models/frozen.json').read_bytes());models.validate_bundle(model);need(model['model_sha256']==v['model_sha256'],'FROZEN_MODEL_CHANGED')
    budget=controller.shared_budget_summary(root,config);need(budget['total_dispatches']==v['baseline']['global_dispatches'] and budget['remaining_global']>=v['max_new_attempts']+v['max_new_sessions'],'GLOBAL_BUDGET_CHANGED_OR_INSUFFICIENT')
    stop=path(root,'evidence/control/stop-request.json',exists=False)
    if stop.exists():
     need(sha(stop)==v.get('stop_request_sha256'),'STOP_REQUEST_CHANGED')
     stop_record=json.loads(stop.read_bytes());need(stop_record.get('campaign_id')==config['campaign_id'] and stop_record.get('operation')=='STOP_AFTER_CURRENT_ATTEMPT','STOP_REQUEST_SCOPE')
     ack_record={'campaign_id':config['campaign_id'],'operation':'RESUME_AFTER_REVIEW','stop_request_sha256':sha(stop),'review_path':str(mp.relative_to(root)),'review_sha256':sha(mp),'scope':'SEALED_RESERVE_ONLY','query_attempt_limit':v['max_new_attempts']}
     create_owned_ack(ack,ack_record,owned_ack)
    need(sha(mp)==manifest_identity,'ADMISSION_CHANGED_DURING_PREFLIGHT')
    # Observe the original dispatch result without changing its values or gate logic.
    results=[];original_dispatch=campaign.dispatch
    def observed_dispatch(args,*args2,**kwargs):
     need(args.command=='reserve','CAMPAIGN_COMMAND_SCOPE');result=original_dispatch(args,*args2,**kwargs);results.append(result);return result
    # Original campaign/controller retains conditioning, per-cell24 caps and failures.
    with patch.object(campaign,'dispatch',observed_dispatch),installed(root,config,controller,metadata,dns,private,audit,v['max_new_attempts'],v['max_new_sessions']):campaign.main(['--root',str(root),'reserve','--limit',str(v['max_new_attempts'])])
    need(len(results)==1 and results[0].get('block')=='reserve' and results[0].get('state') in ('PARTIAL','CAPTURE_COMPLETE'),'CAPTURE_PAUSED_OR_NO_DISPATCH_RESULT')
    after=state(root,config,controller,audit);after_sessions=sessions(root,controller,audit);need(0<=after_sessions-before_sessions<=v['max_new_sessions'],'AUDITOR_SESSION_DELTA_BOUND')
    nonreserve_snapshot(root,config,controller,v['nonreserve_ledgers'])
    after_budget=controller.shared_budget_summary(root,config);need(after_budget['total_dispatches']-budget['total_dispatches']==after['dispatches']-before['dispatches']+after_sessions-before_sessions,'UNRELATED_GLOBAL_DISPATCH_CHANGE')
    need(after['raw'].startswith(before['raw']) and (1<=after['dispatches']-before['dispatches']<=v['max_new_attempts'] or after['known_terminal_cells']==160),'RESERVE_PREFIX_OR_ATTEMPT_BOUND')
    # A new unresolved attempt stops before any further invocation; no retry here.
    recheck(root,mp,v,manifest_identity,campaign)
    public.update(status='PASS',new_attempt_count=after['dispatches']-before['dispatches'],terminal_count=after['terminals'],complete_cell_count=after['complete_cells'],confirmed_infeasible_cell_count=after['confirmed_infeasible_cells'],known_terminal_cell_count=after['known_terminal_cells'],ledger_sha256=after['ledger_sha256'])
  except BaseException:
   traceback.print_exc()
  finally:
   if owned_ack.get('created'):
    if ack.is_file() and not ack.is_symlink() and sha(ack)==owned_ack['expected_sha256']:
     (private/'retired-ack.bin').write_bytes(ack.read_bytes());ack.unlink();public['owned_ack_retired']=True
    else:
     public.update(status='FAIL',owned_ack_retired=False)
 # Never propagate an exception whose original text may include measurements.
 logs={x.name:sha(x) for x in private.iterdir() if x.is_file()}
 create(private/'log-index.json',logs)
 public.update(sealed_log_count=len(logs),sealed_log_index_sha256=sha(private/'log-index.json'))
 create(root/'evidence/qualification/sealed-reserve-capture-v3/public'/('capture-'+run_id+'.json'),public)
 return public


def read_control(root,relative,controller,audit):
 allowed={LEDGER,controller.ARCHIVE_AUDITOR_SESSION_LEDGER,controller.ARCHIVE_AUDITOR_JOB_LEDGER,controller.ARCHIVE_AUDITOR_JOB_REGISTRY}
 need(relative in allowed or relative.startswith('evidence/sealed-reserve/'),'CONTROL_READ_SCOPE')
 audit({'status':'ALLOWED','mode':'INTEGRITY_ONLY','path_sha256':hashlib.sha256(relative.encode()).hexdigest(),'consumes_independence':False})
 target=path(root,relative,exists=False,sealed=True);return target.read_bytes() if target.exists() else b''

def run_control(root,mp,v,campaign,controller,metadata,dns):
 manifest_identity=sha(mp)
 config=campaign.configuration(root);need(config['campaign_id']==v['campaign_id'],'CAMPAIGN_CHANGED')
 for name in GATES:
  gate=campaign.require_gate(root,name);rel='evidence/gates/'+name+'.json';need(rel in v['pins'] and sha(path(root,rel,sealed=True))==v['pins'][rel] and gate['receipt_path'] in v['pins'] and gate['receipt_sha256']==v['pins'][gate['receipt_path']],'GATE_NOT_BOUND')
 need(not (root/'evidence/control/stop-resumed.json').exists(),'ACK_PRESENT_FOR_READONLY_CONTROL')
 run_id=uuid.uuid4().hex;private=path(root,'evidence/sealed-reserve/capture-control/'+run_id,exists=False,sealed=True);private.mkdir(parents=True,exist_ok=False)
 audit=lambda x:append(root/'evidence/access-audit/reserve-access.jsonl',dict(x,controller_source_sha256=v['pins']['python/controller.py']))
 public={'status':'FAIL','integrity_only':True,'consumes_independence':False};operation=v['operation']
 with sealed_stdio(private),privacy_context(root,private,audit,controller) as privacy:
  try:
   nonreserve_snapshot(root,config,controller,v['nonreserve_ledgers']);proof=None
   if operation!='platform':
    locator=v['proof'];raw=read_control(root,locator['path'],controller,audit);need(hashlib.sha256(raw).hexdigest()==locator['sha256'],'TYPED_PROOF_CHANGED');proof=json.loads(raw)
    expected_context={key:v['pins'][rel] for key,rel in {'configuration':'config/campaign.json','source_freeze':'evidence/source/freeze.json','build':'evidence/build/manifest.json','qualification':'evidence/qualification/telemetry-allocation-x86.json','auditor_binding':'python/archive_auditor_binding.json'}.items()};need(proof.get('context')==expected_context,'TYPED_PROOF_FROZEN_CONTEXT_CHANGED')
   pending_worker=[proof['attempt_id']] if operation=='reconcile-worker' else []
   related=v['baseline'].get('related_pending_worker_id')
   if operation=='reconcile-session' and related is not None:
    need(str(uuid.UUID(related))==related and sum(job.get('attempt_id')==related for job in proof.get('jobs',[]))==1,'RELATED_PENDING_WORKER_NOT_BOUND_TO_SESSION_PROOF');pending_worker=[related]
   pending_sessions=[proof['session_id']] if operation=='reconcile-session' else []
   before=state(root,config,controller,audit,pending_worker);before_sessions=sessions(root,controller,audit,pending_sessions);need(before['ledger_sha256']==v['baseline']['reserve_ledger_sha256'] and before['dispatches']==v['baseline']['reserve_dispatches'] and before_sessions==v['baseline']['auditor_dispatches'],'CONTROL_BASELINE_CHANGED')
   budget=controller.shared_budget_summary(root,config);need(budget['total_dispatches']==v['baseline']['global_dispatches'],'CONTROL_BUDGET_CHANGED')
   results=[];original=campaign.dispatch
   def observed(args,*args2,**kwargs):
    wanted='platform' if operation=='platform' else 'reconcile';need(args.command==wanted and args.block=='reserve','CONTROL_COMMAND_SCOPE');result=original(args,*args2,**kwargs);results.append(result);return result
   with patch.object(campaign,'dispatch',observed),installed(root,config,controller,metadata,dns,private,audit,0,v['max_new_sessions']):
    if operation=='platform':
     need(before['known_terminal_cells']==160,'PLATFORM_BEFORE_FULL_RESERVE_CAPTURE');campaign.main(['--root',str(root),'platform','--block','reserve']);need(len(results)==1 and results[0].get('platform_gate_eligible') is True and results[0].get('integrity_only') is True,'SEALED_PLATFORM_INCOMPLETE')
    elif operation=='reconcile-worker':
     need(proof.get('kind') in ('FINAL_INVOKE_RESPONSE','FINAL_WORKER_ARTIFACT'),'WORKER_PROOF_KIND');identity=proof['attempt_id'];__import__('uuid').UUID(identity)
     ds=next(r for r in before['records'] if r.get('record_type')=='DISPATCH' and r['attempt_id']==identity);need(proof.get('request_sha256')==ds['request_sha256'],'WORKER_PROOF_REQUEST_CHANGED')
     campaign.main(['--root',str(root),'reconcile','--block','reserve','--attempt-id',identity,'--proof',str(path(root,v['proof']['path'],sealed=True))]);need(len(results)==1,'WORKER_RECONCILIATION_RESULT_MISSING')
    else:
     need(operation=='reconcile-session','CONTROL_OPERATION_UNKNOWN');recovery_path='evidence/qualification/sealed-reserve-capture-v3/sealed_recovery.py';recovery=load('sealed_session_recovery_pinned',path(root,recovery_path,sealed=True));import archive_auditor_session as validator
     need(Path(validator.__file__).resolve()==root/'python/archive_auditor_session.py','AUDIT_VALIDATOR_ORIGIN_CHANGED')
     recovery.reconcile_session(root,config,proof,private,validator,controller,lambda rel:read_control(root,rel,controller,audit),audit,terminal_wrapper=lambda callback:privacy.wrap_terminal(callback,root,private))
   after=state(root,config,controller,audit,pending_worker if operation=='reconcile-session' else ());after_sessions=sessions(root,controller,audit);need(after['dispatches']==before['dispatches'] and after['raw'].startswith(before['raw']) and 0<=after_sessions-before_sessions<=v['max_new_sessions'],'CONTROL_INVOKED_WORKER_OR_CHANGED_PREFIX')
   if operation=='platform':need(after['raw']==before['raw'] and after_sessions==before_sessions,'PLATFORM_CHANGED_CAPTURE')
   if operation=='reconcile-session':need(after['raw']==before['raw'] and after_sessions==before_sessions,'SESSION_RECOVERY_CHANGED_WORKER_OR_CHARGES')
   nonreserve_snapshot(root,config,controller,v['nonreserve_ledgers']);after_budget=controller.shared_budget_summary(root,config);need(after_budget['total_dispatches']-budget['total_dispatches']==after_sessions-before_sessions,'CONTROL_UNRELATED_DISPATCH_CHANGE')
   recheck(root,mp,v,manifest_identity,campaign)
   public.update(status='PASS',new_attempt_count=0,terminal_count=after['terminals'],complete_cell_count=after['complete_cells'],confirmed_infeasible_cell_count=after['confirmed_infeasible_cells'],known_terminal_cell_count=after['known_terminal_cells'],ledger_sha256=after['ledger_sha256'])
  except BaseException:traceback.print_exc()
 logs={f.name:sha(f) for f in private.iterdir() if f.is_file()};create(private/'log-index.json',logs);public.update(sealed_log_count=len(logs),sealed_log_index_sha256=sha(private/'log-index.json'));create(root/'evidence/qualification/sealed-reserve-capture-v3/public'/('control-'+run_id+'.json'),public);return public

def run(root,mp,v,campaign,controller,metadata,dns):
 return run_capture(root,mp,v,campaign,controller,metadata,dns) if v.get('operation','capture')=='capture' else run_control(root,mp,v,campaign,controller,metadata,dns)

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True);parser.add_argument('--admission',type=Path,required=True);parser.add_argument('--admission-sha',required=True);parser.add_argument('--apply',action='store_true');a=parser.parse_args()
 try:
  root,mp,v=admission(a.root,a.admission,a.admission_sha)
  if not a.apply:print(json.dumps({'status':'PASS','admission_only':True,'integrity_only':True}));return 0
  original_path=sys.path[:]
  try:
   sys.path.insert(0,str(root/'python'));import campaign,controller
   exact_origins(root,campaign,controller)
   import archive,actions,models
   need(all(Path(module.__file__).resolve()==root/'python'/name for module,name in ((archive,'archive.py'),(actions,'actions.py'),(models,'models.py'))),'FOREIGN_SUPPORT_MODULE_ORIGIN')
   load('retry_verifier',path(root,RETRY));metadata=load('reserve_metadata_pinned',path(root,METADATA));dns=load('reserve_dns_pinned',path(root,DNS));result=run(root,mp,v,campaign,controller,metadata,dns)
  finally:sys.path[:]=original_path
  print(json.dumps(result,sort_keys=True));return 0 if result['status']=='PASS' else 1
 except BaseException:
  print(json.dumps({'status':'FAIL','integrity_only':True,'consumes_independence':False}));return 1
if __name__=='__main__':raise SystemExit(main())
