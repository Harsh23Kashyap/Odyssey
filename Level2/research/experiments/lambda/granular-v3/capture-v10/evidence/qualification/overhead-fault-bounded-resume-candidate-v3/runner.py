"""Exact ordinary overhead/fault CLI transaction, source-only candidate."""
import argparse,ast,contextlib,copy,hashlib,importlib.util,json,os,sys,time,uuid
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
CONTROLLER_SHA='9b75ca536d8f524139267d5e64b420710cbc41cb7ef39193a096e09a0b796c15'
GUARD='evidence/qualification/calibration-epoch-zero-dispatch-renewal-v2/renew_zero.py'
GUARD_SHA='fe7ca888dd4f3c881771d1b3be5d28c718c17bc79b986a70bcc76d5a19045f24'
CURRENT_SOURCE='68bf377ede264fbcdc77e3013b244ca868d2c3b116cbc7f10f813d61dcf3ea69'
PINS='evidence/qualification/overhead-fault-bounded-resume-candidate-v3/context-pins.json'
PINS_SHA='4bbeae367364de9969c01becf624e95c661ffee446532bcdd37a6f9784cc8cd1'
GENERIC='8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f'
GATES=('verify-local','freeze-source','build','references','forecast','inputs','input-heads','deploy','readiness','stress','platform-readiness','platform-stress','operator-mapping','calibration','platform-calibration')
def need(ok,code):
 if not ok:raise ValueError(code)

def digest(raw):return hashlib.sha256(raw).hexdigest()

def encoded(value):return (json.dumps(value,sort_keys=True,indent=2)+'\n').encode()

def contained(root,name):
 rel=Path(name);need(not rel.is_absolute() and '..' not in rel.parts and not any('reserve' in p.lower() or 'confirmation' in p.lower() for p in rel.parts),'ONE_CALL_REFERENCE_SCOPE')
 path=root
 for part in rel.parts:path/=part;need(not path.is_symlink(),'ONE_CALL_SYMLINK')
 return path

def checked(root,ref):
 p=contained(root,ref['path']);raw=p.read_bytes();need(len(raw)==ref['bytes'] and digest(raw)==ref['sha256'],'ONE_CALL_REFERENCE_CHANGED:'+ref['path']);return raw

def fsync_dir(path):
 fd=os.open(path,os.O_RDONLY)
 try:os.fsync(fd)
 finally:os.close(fd)

def create(path,raw):
 path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('xb') as out:out.write(raw);out.flush();os.fsync(out.fileno())
 fsync_dir(path.parent)

def snapshot(root,block):
 need(block in ('overhead','faults'),'EXACT_BLOCK_SCOPE');p=root/'evidence/raw'/(block+'.jsonl')
 need(not p.is_symlink(),'ONE_CALL_LEDGER_SYMLINK');raw=p.read_bytes() if p.exists() else b''
 need(not raw or raw.endswith(b'\n'),'ONE_CALL_TORN_LEDGER')
 rows=[json.loads(r) for r in raw.splitlines()]
 dispatches=[r['attempt_id'] for r in rows if r.get('record_type')=='DISPATCH']
 need(len(dispatches)==len(set(dispatches)),'ONE_CALL_DUPLICATE_DISPATCH')
 return raw,dispatches

def require_clean(root):
 ack=root/'evidence/control/stop-resumed.json'
 need(not ack.exists() and not ack.is_symlink(),'ONE_CALL_LEFTOVER_ACK_REQUIRES_RECOVERY')
 for name in ('calibration-one-call','calibration-bounded-batch','calibration-bounded-batch-v2','calibration-bounded-batch-v3','calibration-bounded-batch-v4','overhead-fault-bounded-batch-v1','overhead-fault-bounded-batch-v2','overhead-fault-bounded-batch-v3'):
  folder=root/'evidence/control'/name
  if folder.exists():
   need(not folder.is_symlink(),'ONE_CALL_TRANSACTION_SYMLINK')
   for directory in folder.iterdir():
    need(directory.is_dir() and not directory.is_symlink(),'ONE_CALL_TRANSACTION_FORMAT')
    need((directory/'terminal.json').is_file(),'ONE_CALL_UNFINISHED_INTENT_REQUIRES_RECOVERY')

def transaction(root,subject,invoke,validate,lock,approval=None):
 """Own the genuine native lock; borrow it once inside ordinary campaign.main."""
 root=Path(root).resolve();limit=reviewed_limit(subject);run_id=subject['run_id'];need(len(run_id)==32 and all(c in '0123456789abcdef' for c in run_id),'ONE_CALL_RUN_ID')
 with lock(root):
  require_clean(root);validate()
  stop=root/'evidence/control/stop-request.json';stop_raw=checked(root,subject['stop_request_ref'])
  before,ids=snapshot(root,subject['block']);directory=root/'evidence/control/overhead-fault-bounded-batch-v3'/run_id
  need(not directory.exists(),'ONE_CALL_INTENT_ALREADY_EXISTS')
  intent={'status':'STARTED','started_utc_ns':time.time_ns(),'subject_sha256':digest(encoded(subject)),'subject':subject,'actual_review':approval,'before_ledger_sha256':digest(before),'before_dispatches':ids}
  create(directory/'intent.json',encoded(intent))
  ack={'operation':'RESUME_AFTER_REVIEW','stop_request_sha256':digest(stop_raw),'scope':'ONE_EXACT_OVERHEAD_OR_FAULTS_CLI_BATCH','source_generation':subject['generation'],'controller_identity':subject.get('controller_identity'),'block':subject['block'],'max_new_attempts':limit,'run_id':run_id,'subject_sha256':digest(encoded(subject)),'actual_review_sha256':digest(encoded(approval)) if approval is not None else None,'epoch_manifest_ref':subject.get('runtime_reference_bindings',{}).get('epoch_manifest',{}).get('snapshot'),'documentary_fields_not_native_enforcement':True}
  ack_created=False
  ack_raw=encoded(ack);ack_path=root/'evidence/control/stop-resumed.json';error=None;after_info=None
  try:
   # The intent is durable before ACK. No other ordinary CLI can hold this lock.
   create(ack_path,ack_raw);ack_created=True
   invoke()
  except BaseException as exc:
   error=exc
  finally:
   # Archive exact observed bytes first; never erase a changed ACK or stop.
   need(ack_created,'ONE_CALL_ACK_CREATION_FAILED_REQUIRES_RECOVERY')
   need(ack_path.exists() or ack_path.is_symlink(),'ONE_CALL_ACK_MISSING_REQUIRES_RECOVERY')
   if ack_path.exists() or ack_path.is_symlink():
    need(not ack_path.is_symlink(),'ONE_CALL_ACK_TAMPERED_SYMLINK')
    observed=ack_path.read_bytes();create(directory/'ack-observed.json',observed)
    need(observed==ack_raw,'ONE_CALL_ACK_CHANGED_REQUIRES_RECOVERY')
    ack_path.unlink();fsync_dir(ack_path.parent)
   need(stop.read_bytes()==stop_raw,'ONE_CALL_ORIGINAL_STOP_CHANGED')
   after,newids=snapshot(root,subject['block'])
   need(after.startswith(before),'ONE_CALL_LEDGER_PREFIX_CHANGED')
   added=[i for i in newids if i not in ids];need(len(added)<=limit,'ONE_CALL_DISPATCH_LIMIT_EXCEEDED')
   after_info={'status':'FAILED' if error else 'COMPLETED','completed_utc_ns':time.time_ns(),'subject_sha256':digest(encoded(subject)),'new_attempt_ids':added,'before_dispatch_count':len(ids),'after_dispatch_count':len(newids),'after_ledger_sha256':digest(after),'ack_removed':not ack_path.exists(),'stop_request_unchanged':True,'error':{'type':type(error).__name__,'message':str(error)} if error else None}
   create(directory/'terminal.json',encoded(after_info))
  if error:raise error
  return after_info

def reviewed_limit(subject):
 value=subject.get('max_new_attempts')
 need(type(value) is int and 1<=value<=50,'BATCH_REVIEWED_LIMIT_1_TO_50_REQUIRED')
 return value

def source_ref(root,path):
 path=Path(path);path=path if path.is_absolute()else root/path;need(path.is_relative_to(root),'SOURCE_REF_SCOPE');checked_path=contained(root,str(path.relative_to(root)));raw=checked_path.read_bytes();return {'path':str(path.relative_to(root)),'bytes':len(raw),'sha256':digest(raw)}
def native_prefix(controller,source):
 tree=ast.parse(source);node=copy.deepcopy(next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='run_block'));position=next(i for i,n in enumerate(node.body)if isinstance(n,ast.Assign)and isinstance(n.value,ast.Call)and isinstance(n.value.func,ast.Name)and n.value.func.id=='session_clients');node.body=node.body[:position]
 class ReadonlyReturns(ast.NodeTransformer):
  def visit_Return(self,n):return ast.Raise(exc=ast.Call(func=ast.Name(id='ValueError',ctx=ast.Load()),args=[ast.Constant('NATIVE_RECORDER_PAUSE_REQUIRES_REVIEW')],keywords=[]),cause=None)
 node=ReadonlyReturns().visit(node);node.body+=ast.parse('return generation,cohort,states,records').body;env=dict(controller.__dict__);exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'exact_native_prefix_before_session_clients','exec'),env);return env['run_block']
def preflight(root,block,limit):
 import campaign,controller
 need(block in ('overhead','faults'),'EXACT_BLOCK_SCOPE');need(digest((root/'python/controller.py').read_bytes())==CONTROLLER_SHA,'PINNED_CURRENT_CONTROLLER_REQUIRED');need(digest((root/'evidence/source/freeze.json').read_bytes())==CURRENT_SOURCE,'EXACT_CURRENT_SOURCE_REQUIRED')
 verify_context_pins(root)
 campaign.launch_preconditions(root)
 for name in GATES:campaign.require_gate(root,name)
 generation,cohort,states,records=native_prefix(controller,(root/'python/controller.py').read_text())(root,campaign.configuration(root),block,limit=limit)
 verify_generic_generation(generation);budget=controller.shared_budget_summary(root,campaign.configuration(root));raw,ids=snapshot(root,block)
 from deployment_generation import generation_index_path
 context=[source_ref(root,PINS),source_ref(root,generation_index_path(generation))]
 for name in GATES:
  gate=campaign.gate_path(root,name);context.append(source_ref(root,gate));receipt=json.loads(gate.read_bytes())['receipt_path'];context.append(source_ref(root,receipt))
 for reference in json.loads(checked(root,{'path':PINS,'bytes':contained(root,PINS).stat().st_size,'sha256':PINS_SHA}))['references']:context.append(reference)
 for name in ('python/controller.py','python/campaign.py','python/archive_auditor_binding.json','python/calibration_epoch_auditor_contract.json','python/calibration_epoch_auditor_review.json','evidence/source/freeze.json','evidence/build/manifest.json','config/campaign.json','evidence/orders/'+block+'.json'):
  context.append(source_ref(root,name))
 return {'block':block,'limit':limit,'generation':{k:getattr(generation,k)for k in ('source_freeze_sha256','build_manifest_sha256','worker_package_sha256','telemetry_layer_sha256','function_prefix')},'ledger_sha256':digest(raw),'dispatch_ids':ids,'budget':budget,'context_refs':context}
def reserve_guard(root):
 reference={'path':GUARD,'bytes':(root/GUARD).stat().st_size,'sha256':GUARD_SHA};checked(root,reference);spec=importlib.util.spec_from_file_location('exact_existing_reserve_guard',root/GUARD);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);need(module.ROOT==root,'GUARD_ROOT_CHANGED');return module

def prepare(root,block,limit):
 root=Path(root).resolve();sys.path.insert(0,str(root/'python'));import campaign
 reviewed_limit({'max_new_attempts':limit});need(block in ('overhead','faults'),'EXACT_BLOCK_SCOPE');guard=reserve_guard(root)
 with campaign.campaign_lock(root),guard.reserve_guards(campaign.configuration(root)):
  require_clean(root);state=preflight(root,block,limit);stop=source_ref(root,'evidence/control/stop-request.json');need(stop==next(x for x in verify_context_pins(root)['references'] if x['path']=='evidence/control/stop-request.json'),'EXACT_ORIGINAL_STOP_REQUIRED');return {'schema_version':1,'run_id':uuid.uuid4().hex,'block':block,'max_new_attempts':limit,'runner_ref':source_ref(root,Path(__file__)),'stop_request_ref':stop,'generation':state['generation'],'command':[block,'--root',str(root),'--limit',str(limit)],'state':state,'state_sha256':digest(encoded(state))}
def execute(root,subject,review):
 root=Path(root).resolve();sys.path.insert(0,str(root/'python'));import campaign
 block=subject['block'];limit=reviewed_limit(subject);need(block in ('overhead','faults')and subject['command']==[block,'--root',str(root),'--limit',str(limit)],'EXACT_COMMAND_SCOPE');need(subject['runner_ref']==source_ref(root,Path(__file__)),'RUNNER_CHANGED');need(review.get('status')=='ROOT_APPROVED_EXACT_GENERIC_OVERHEAD_FAULT_BATCH'and review.get('subject_sha256')==digest(encoded(subject))and review.get('command')==subject['command']and review.get('block')==block and review.get('max_new_attempts')==limit and type(review.get('max_new_attempts'))is int,'EXACT_ROOT_SUBJECT_REVIEW_REQUIRED')
 guard=reserve_guard(root);original=campaign.campaign_lock;held={'active':False,'borrowed':0}
 @contextlib.contextmanager
 def own(selected):
  with original(selected):
   held['active']=True
   try:yield
   finally:held['active']=False
 @contextlib.contextmanager
 def borrow(selected,*args,**kwargs):
  need(held['active']and Path(selected).resolve()==root and not args and not kwargs and held['borrowed']==0,'NATIVE_LOCK_OWNERSHIP');held['borrowed']+=1;yield
 def validate():
  for ref in subject['state']['context_refs']:checked(root,ref)
  need(digest(encoded(subject['state']))==subject['state_sha256']and preflight(root,block,limit)==subject['state'],'CURRENT_NATIVE_PREFLIGHT_STATE_CHANGED')
 def invoke():
  with patch.object(campaign,'campaign_lock',borrow):campaign.main(subject['command'])
 with guard.reserve_guards(campaign.configuration(root)):result=transaction(root,subject,invoke,validate,own,approval=review)
 need(held['borrowed']==1,'NATIVE_LOCK_NOT_USED');return result
def verify_generic_generation(generation):
 need(generation.source_freeze_sha256==GENERIC and generation.build_manifest_sha256=='223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8','EXACT_GENERIC8E_RUNTIME_REQUIRED')

def verify_context_pins(root):
 pins=json.loads(checked(root,{'path':PINS,'bytes':contained(root,PINS).stat().st_size,'sha256':PINS_SHA}))
 for reference in pins['references']:checked(root,reference)
 return pins

if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('mode',choices=['prepare','execute']);parser.add_argument('--root',type=Path,default=ROOT);parser.add_argument('--block',choices=['overhead','faults']);parser.add_argument('--limit',type=int);parser.add_argument('--subject',type=Path);parser.add_argument('--review',type=Path);parser.add_argument('--output',type=Path);args=parser.parse_args()
 if args.mode=='prepare':
  need(args.block and args.limit and args.output,'PREPARATION_FIELDS_REQUIRED');result=prepare(args.root,args.block,args.limit);output=contained(args.root,str(args.output));need(output.is_relative_to(HERE),'OUTPUT_SCOPE');create(output,encoded(result))
 else:need(args.subject and args.review,'SUBJECT_REVIEW_REQUIRED');print(json.dumps(execute(args.root,json.loads(args.subject.read_bytes()),json.loads(args.review.read_bytes())),sort_keys=True,indent=2))
