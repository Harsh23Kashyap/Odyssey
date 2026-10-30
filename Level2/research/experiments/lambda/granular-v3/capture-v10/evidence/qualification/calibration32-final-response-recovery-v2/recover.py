"""Exact saved f3 response settlement; offline preflight, no worker Invoke route."""
import sys
sys.dont_write_bytecode=True
import argparse,contextlib,hashlib,importlib,inspect,json,os,shutil,types
from pathlib import Path
from invoke_guard import InvokeGuard,LambdaProxy,SessionProxy
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
CONTEXT=ROOT/'evidence/qualification/measurement-context32-cap9-v2'
PINS_SHA='9d18d905ca17880263ddfc584307be6ca1af544a1c8346bc6909004dc3366e88'
ATTEMPT='f3c7b052-a658-4c60-9a31-5c7aca28761b';CELL='Q3-sf1-m6144-n1';OLD_SESSION='7346ad8c-becf-41c2-ba88-8ee266176464'
PROOF='evidence/qualification/calibration32-recovery-v1/final-invoke-response-proof.json'
RESPONSE='e07eab5b835fa7c4b91f56489d4a1a8f9a3b37303b3ec3ad4e3901c50e151039';METADATA='ce6e0a39ca71d1d463731c822a3902165a69201bf8bb8afd83fc5ab4eb9ae36e'
END_SHA='d60bdf9469e41b2064d228ff22649c8e5c48696fca7c2e378b49c3c584501237'
GATES=('prepare','references','verify-local','freeze-source','build','forecast','inputs','input-heads','deploy','readiness','platform-readiness','operator-mapping','stress','platform-stress')
MODULES=('fault_contract','budget_adapter','context_contract','retry_verifier','cap_policy','lambda_metadata','session_s3_proxy','postresponse_scope','measurement_adapter')
def need(ok,code):
 if not ok:raise ValueError(code)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def path(root,rel):
 r=Path(rel);need(not r.is_absolute() and '..' not in r.parts and r.parts and not any('reserve' in s.lower() or 'confirmation' in s.lower() for s in r.parts),'RECOVERY_PATH_SCOPE');p=Path(root)
 for s in r.parts:p/=s;need(not p.is_symlink(),'RECOVERY_SYMLINK')
 need(p.is_file(),'RECOVERY_FILE_MISSING');return p
def read(p):return json.loads(Path(p).read_bytes())
def rows(p):
 if not p.exists():return []
 need(not p.is_symlink(),'LEDGER_SYMLINK');raw=p.read_bytes();need(not raw or raw.endswith(b'\n'),'TORN_LEDGER');return [json.loads(l) for l in raw.splitlines() if l]
def canonical(v):return (json.dumps(v,sort_keys=True,separators=(',',':'))+'\n').encode()
def save(p,v):
 with p.open('x') as f:json.dump(v,f,sort_keys=True,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
def ref(root,value):
 need(isinstance(value,dict) and set(value)=={'path','sha256'},'EXACT_HASH_REFERENCE_REQUIRED');p=path(root,value['path']);need(sha(p)==value['sha256'],'RECOVERY_REFERENCE_CHANGED');return p
@contextlib.contextmanager
def runtime(root):
 need(sha(HERE/'runtime-pins.json')==PINS_SHA,'RECOVERY_PINS_CHANGED');pins=read(HERE/'runtime-pins.json')
 for rel,h in pins.items():need(sha(path(root,rel))==h,'RECOVERY_SOURCE_OR_GATE_CHANGED:'+rel)
 oldpath=sys.path[:];old={n:sys.modules.get(n) for n in MODULES};present={n:n in sys.modules for n in MODULES}
 try:
  sys.path.insert(0,str(root/'python'));core={n:importlib.import_module(n) for n in ('actions','archive','controller','campaign','archive_auditor_session')}
  for n,m in core.items():need(Path(m.__file__).resolve()==root/'python'/(n+'.py'),'CORE_MODULE_ORIGIN')
  helpers={}
  for n in MODULES:
   p=CONTEXT/(n+'.py');need(sha(p)==pins[str(p.relative_to(root))],'HELPER_SOURCE_CHANGED');m=types.ModuleType(n);m.__file__=str(p);m.__package__='';sys.modules[n]=m;exec(compile(p.read_bytes(),str(p),'exec'),m.__dict__);helpers[n]=m
  yield core,helpers
 finally:
  sys.path[:]=oldpath
  for n in MODULES:
   if present[n]:sys.modules[n]=old[n]
   else:sys.modules.pop(n,None)
def absent_reserve(root,cfg):
 for directory in [root,*[(root/r).resolve() for r in cfg.get('related_campaign_roots',[])]]:
  for rel in ('evidence/raw/reserve.jsonl','evidence/sealed-reserve/reserve.jsonl'):
   p=directory/rel;need(not p.exists() and not p.is_symlink(),'RESERVE_EXISTS_NO_READ')
def calibration_session_validator(helper):
 # The original proof validator fixes readiness in exactly two scope literals.
 source=inspect.getsource(helper.validate_nonreserve_session)
 old_block='manifest.get("block") == "readiness"';old_ledger='"evidence/raw/readiness.jsonl"'
 need(source.count(old_block)==1 and source.count(old_ledger)==1,'CALIBRATION_VALIDATOR_SEAM_CHANGED')
 namespace=dict(helper.__dict__)
 exec(compile(source.replace(old_block,'manifest.get("block") == "calibration"').replace(old_ledger,'"evidence/raw/calibration.jsonl"'),str(helper.__file__)+'#exact-calibration-scope','exec'),namespace)
 return namespace['validate_nonreserve_session']

def original_closed(root,terminal_ref,analysis,cal,binding,helpers,core):
 terminal_path=ref(root,terminal_ref);terminal=read(terminal_path)
 # terminal_ref names the established native terminal evidence, not a fabricated HTTP response.
 matches=[r for r in analysis if r.get('record_type')=='OUTCOME' and (r.get('session_id') or r.get('attempt_id'))==OLD_SESSION]
 need(len(matches)==1 and matches[0].get('terminal_status')=='COMPLETED' and matches[0].get('evidence_path')==terminal_ref['path'] and matches[0].get('evidence_sha256')==terminal_ref['sha256'],'ORIGINAL_SESSION_NOT_NATIVE_COMPLETED')
 proof=helpers['measurement_adapter'].validate_terminal_proofs(root,matches[0]);need(proof==terminal and proof['session_id']==OLD_SESSION and proof['jobs_succeeded']==19 and proof['jobs_failed']==0,'ORIGINAL_NINETEEN_FULLGET_REQUIRED')
 need(proof.get('auditor_code_sha256')==binding['code_sha256'] and proof.get('source_manifest_sha256')==binding['source_sha256'] and proof.get('session_source_sha256')==binding['session_runtime_source_sha256'],'ORIGINAL_AUDITOR_SOURCE_CHANGED')
 base=binding['session_prefix'].rstrip('/')+'/'+OLD_SESSION;objects={r['key']:r for r in proof['objects']};expected={base+'/START.json',base+'/END.json'}|{base+f'/{kind}/job-{i:08d}.json' for i in range(19) for kind in ('jobs','results')};need(set(objects)==expected and len(objects)==40 and all(x.get('bucket')==binding['bucket'] for x in proof['objects']),'ORIGINAL_FULLGET_OBJECT_SET_CHANGED')
 end=read(path(root,objects[base+'/END.json']['path']));need(objects[base+'/END.json']['sha256']==END_SHA and end.get('status')=='CLOSED' and end.get('next_job_number')==end.get('jobs_succeeded')==19 and end.get('jobs_failed')==0,'ORIGINAL_END_CHANGED')
 dispatch={r['attempt_id']:r for r in cal if r.get('record_type')=='DISPATCH'};outcomes={r['attempt_id']:r for r in cal if r.get('record_type')=='OUTCOME'}
 need([j['job_number'] for j in proof['job_refs']]==list(range(19)),'ORIGINAL_JOB_SEQUENCE')
 for j in proof['job_refs']:
  aid=j['attempt_id'];need(aid!=ATTEMPT and aid in dispatch and aid in outcomes,'ORIGINAL_JOB_NOT_SETTLED');d,o=dispatch[aid],outcomes[aid];need(sha(path(root,j['request_path']))==j['request_sha256']==d['request_sha256'] and hashlib.sha256(canonical(d)).hexdigest()==j['query_dispatch_sha256'] and hashlib.sha256(canonical(o)).hexdigest()==j['query_outcome_sha256'],'ORIGINAL_QUERY_PROVENANCE_CHANGED');i=j['job_number'];job=read(path(root,objects[base+f'/jobs/job-{i:08d}.json']['path']));result=read(path(root,objects[base+f'/results/job-{i:08d}.json']['path']));request=read(path(root,j['request_path']));manifest=job['manifest'];need(hashlib.sha256(core['archive_auditor_session'].canonical_bytes(manifest)).hexdigest()==j['manifest_sha256'],'ORIGINAL_MANIFEST_CHANGED');need(sha(path(root,j['trace_receipt_path']))==j['trace_receipt_sha256'],'ORIGINAL_TRACE_RECEIPT_CHANGED');need(job.get('session_id')==OLD_SESSION and job.get('job_number')==i and job.get('mode')=='ANALYSIS' and manifest.get('attempt_id')==aid and manifest.get('block')=='calibration' and request.get('attempt_id')==aid,'ORIGINAL_JOB_SCOPE_CHANGED');core['archive_auditor_session'].validate_audit_result(result,OLD_SESSION,i,manifest,binding)
 original_dispatch=[r for r in analysis if r.get('record_type')=='DISPATCH' and r.get('attempt_id')==OLD_SESSION];need(len(original_dispatch)==1,'ORIGINAL_SESSION_DISPATCH_NOT_UNIQUE')
 calibration_session_validator(helpers['measurement_adapter'])(root,original_dispatch[0],matches[0],proof,OLD_SESSION,{j['attempt_id'] for j in proof['job_refs']})
 return proof

def state(root,review,core,helpers):
 c=core['controller'];campaign=core['campaign'];cfg=campaign.configuration(root);absent_reserve(root,cfg);ack=root/'evidence/control/stop-resumed.json';need(not ack.exists() and not ack.is_symlink(),'ACTIVE_ACK_FORBIDDEN')
 for name in GATES:campaign.require_gate(root,name)
 image={};allrows={}
 for block in cfg['blocks']:
  if block=='reserve':continue
  p=c.ledger_path(root,block);raw=p.read_bytes() if p.exists() else b'';rr=rows(p);dispatch_ids=[r['attempt_id'] for r in rr if r.get('record_type')=='DISPATCH'];need(len(dispatch_ids)==len(set(dispatch_ids)),'DUPLICATE_DISPATCH');ds=set(dispatch_ids);ts=[r['attempt_id'] for r in rr if r.get('record_type')in('OUTCOME','RESOLUTION')];need(len(ts)==len(set(ts)),'DUPLICATE_TERMINAL');pending=ds-set(ts);need(pending==({ATTEMPT} if block=='calibration' else set()),'UNEXPECTED_PENDING_WORKER:'+block);image[str(p.relative_to(root))]=raw;allrows[block]=rr
 cal=allrows['calibration'];helpers['cap_policy'].validate_resolution(cal);d=[r for r in cal if r.get('record_type')=='DISPATCH' and r.get('attempt_id')==ATTEMPT];need(len(d)==1 and d[0]['cell_id']==CELL,'EXACT_PENDING_DISPATCH_REQUIRED');d=d[0];request_path=path(root,d['request_path']);need(sha(request_path)==d['request_sha256'],'ORIGINAL_REQUEST_CHANGED');request=read(request_path);need(request.get('attempt_id')==ATTEMPT and request.get('cell_id')==CELL and request.get('block')=='calibration','ORIGINAL_REQUEST_SCOPE');base=request_path.parent
 for name,h in (('invoke-response.bin',RESPONSE),('invoke-metadata.json',METADATA)):need(sha(base/name)==h,'ORIGINAL_RESPONSE_CHANGED')
 metadata=read(base/'invoke-metadata.json');need(metadata.get('StatusCode')==200 and str(metadata.get('ExecutedVersion'))=='1' and not metadata.get('FunctionError'),'FINAL_HTTP200_VERSION_REQUIRED');timing=read(base/'invoke-controller-timing.json');need(type(timing.get('controller_round_trip_ns'))is int and timing['controller_round_trip_ns']>=0,'ORIGINAL_TIMING_REQUIRED');proof=read(path(root,PROOF));need(proof=={'attempt_id':ATTEMPT,'kind':'FINAL_INVOKE_RESPONSE','response_sha256':RESPONSE,'metadata_sha256':METADATA},'NATIVE_FINAL_PROOF_CHANGED')
 ap=root/c.ARCHIVE_AUDITOR_SESSION_LEDGER;analysis=rows(ap);ds={r['attempt_id'] for r in analysis if r.get('record_type')=='DISPATCH'};ts=[r.get('session_id')or r['attempt_id'] for r in analysis if r.get('record_type')in('OUTCOME','RESOLUTION')];need(ds==set(ts) and len(ts)==len(set(ts)),'ANALYSIS_MUST_BE_SETTLED_FIRST');binding=read(root/'python/archive_auditor_binding.json')['binding'];original_closed(root,review['original_session_terminal'],analysis,cal,binding,helpers,core)
 registry=rows(root/c.ARCHIVE_AUDITOR_JOB_REGISTRY);need(not any(r.get('attempt_id')==ATTEMPT for r in registry),'PENDING_WORKER_ALREADY_ASSIGNED_REQUIRES_SEPARATE_REVIEW');budget=helpers['context_contract'].budget(c)(root,cfg);need(budget['attempt_ceiling']==15584 and budget['blocks']['calibration']['allocation']==634 and budget['remaining_global']>=1 and budget['auditor_session_dispatches']<1536 and budget['auditor_job_assignments']<46752,'RECOVERY_AUDITOR_CAPACITY');need(shutil.disk_usage(root).free>=48*1024**3,'AWS_PREDISPATCH_48GIB_REQUIRED');counts={'global_dispatches':budget['total_dispatches'],'shared_calibration_dispatches':budget['blocks']['calibration']['dispatches'],'analysis_dispatches':len(ds),'calibration_dispatches':sum(r.get('record_type')=='DISPATCH' for r in cal)}
 images={rel:hashlib.sha256(raw).hexdigest() for rel,raw in image.items()};snapshot={'counts':counts,'worker_ledger_hashes':images,'analysis_ledger_sha256':sha(ap),'request_sha256':d['request_sha256'],'original_timing_sha256':sha(base/'invoke-controller-timing.json'),'original_proof_sha256':sha(path(root,PROOF))}
 return cfg,snapshot,image,analysis,binding

def delta(before,after):
 need(after.startswith(before),'LEDGER_PREFIX_CHANGED');suffix=after[len(before):];need(not suffix or suffix.endswith(b'\n'),'TORN_APPEND');return [json.loads(l) for l in suffix.splitlines() if l]
def validate_calibration_delta(before,after):
 added=delta(before,after);need(len(added)<=1 and all(r.get('record_type')=='OUTCOME' and r.get('attempt_id')==ATTEMPT and r.get('cell_id')==CELL and r.get('block')=='calibration' for r in added),'ONLY_EXACT_NATIVE_F3_OUTCOME_APPEND_ALLOWED');return added
def validate_analysis_delta(before,after,binding,used):
 added=delta(before,after);dispatch=[r for r in added if r.get('record_type')=='DISPATCH'];terminal=[r for r in added if r.get('record_type')=='OUTCOME'];need(len(dispatch)<=1 and len(terminal)<=1 and len(added)==len(dispatch)+len(terminal),'ONLY_NEW_NATIVE_SESSION_ROWS_ALLOWED')
 ids={r.get('attempt_id') for r in dispatch};old={r.get('attempt_id') for r in [json.loads(l) for l in before.splitlines() if l]};need(not ids&old and (used is None or ids=={used}),'NEW_SESSION_ID_REQUIRED')
 for r in dispatch:need(r.get('charge')=='CONSUMED_NO_REFUND' and r.get('function_arn')==binding['function_arn'] and r.get('package_sha256')==binding['code_sha256'] and r.get('source_manifest_sha256')==binding['source_sha256'] and r.get('published_function_version')==str(binding['version']),'NEW_SESSION_CHARGE_IDENTITY_CHANGED')
 for r in terminal:need((r.get('session_id')or r.get('attempt_id')) in ids,'ONLY_NEW_SESSION_OUTCOME_ALLOWED')
 return ids

def check_review(review):
 need(Path(sys.modules[InvokeGuard.__module__].__file__).resolve()==HERE/'invoke_guard.py','GUARD_MODULE_ORIGIN')
 need(review.get('status')=='ROOT_REVIEWED_EXACT_FINAL_RESPONSE_RECOVERY' and review.get('attempt_id')==ATTEMPT and review.get('max_worker_invocations')==0 and review.get('max_new_auditor_invocations')==1 and review.get('executor_sha256')==sha(Path(__file__)) and review.get('guard_sha256')==sha(HERE/'invoke_guard.py'),'ROOT_REVIEWED_RECOVERY_REQUIRED');need(isinstance(review.get('original_session_terminal'),dict) and isinstance(review.get('snapshot'),dict),'ORIGINAL_SESSION_PROOF_PENDING')
def execute(root,review,out=None,review_path=None,review_sha=None):
 root=Path(root).resolve();need(root==ROOT,'EXACT_ROOT');need(review_path is not None and review_sha is not None,'IMMUTABLE_REVIEW_HASH_REQUIRED');review_path=path(root,str(Path(review_path).relative_to(root)) if Path(review_path).is_absolute() else str(review_path));need(sha(review_path)==review_sha and read(review_path)==review,'REVIEW_RECEIPT_CHANGED');check_review(review)
 with runtime(root) as (core,helpers),helpers['cap_policy'].installed_policy(root,core['campaign'],core['controller']):
  c=core['controller'];campaign=core['campaign'];cfg=campaign.configuration(root)
  with core['actions'].campaign_lock(root):
   with c.shared_budget_lock(root,cfg):cfg,snapshot,images,analysis,binding=state(root,review,core,helpers);need(snapshot==review['snapshot'],'RECOVERY_STATE_CHANGED')
   if out is None:return {'status':'OFFLINE_PREFLIGHT_NO_SDK','attempt_id':ATTEMPT,'snapshot':snapshot,'worker_invocations':0,'max_new_auditor_invocations':1}
   out=Path(out);need(out.parent==HERE and not out.exists() and not out.is_symlink(),'FRESH_OUTPUT_REQUIRED');out.mkdir();events=out/'events.jsonl'
   def journal(value):
    with events.open('ab') as f:f.write(canonical(value));f.flush();os.fsync(f.fileno())
   dispatch=next(r for r in rows(c.ledger_path(root,'calibration')) if r.get('record_type')=='DISPATCH' and r.get('attempt_id')==ATTEMPT);attempt_dir=path(root,dispatch['request_path']).parent
   immutable_inputs={p:sha(p) for p in [path(root,dispatch['request_path']),attempt_dir/'invoke-response.bin',attempt_dir/'invoke-metadata.json',attempt_dir/'invoke-controller-timing.json']}
   analysis_before=(root/c.ARCHIVE_AUDITOR_SESSION_LEDGER).read_bytes()
   before_ids={r['attempt_id']for r in analysis if r.get('record_type')=='DISPATCH'};safe_budget=helpers['context_contract'].budget(c)
   def budget_check():
    with c.shared_budget_lock(root,cfg):
     need(shutil.disk_usage(root).free>=48*1024**3,'AWS_PREDISPATCH_48GIB_REQUIRED');now=safe_budget(root,cfg);need(now['total_dispatches']==snapshot['counts']['global_dispatches']+1 and now['auditor_session_dispatches']==snapshot['counts']['analysis_dispatches']+1 and now['blocks']['calibration']['dispatches']==snapshot['counts']['shared_calibration_dispatches'] and now['total_dispatches']<=15584 and now['auditor_session_dispatches']<=1536,'EXACT_SINGLE_AUDITOR_CHARGE_REQUIRED')
   guard=InvokeGuard(binding,before_ids,lambda:rows(root/c.ARCHIVE_AUDITOR_SESSION_LEDGER),budget_check,journal);primary=None;result=None
   args=['--root',str(root),'reconcile','--block','calibration','--attempt-id',ATTEMPT,'--proof',PROOF]
   try:
    with helpers['postresponse_scope'].installed(root,args,out/'full-get-events.jsonl'):
     original=c.session_clients
     def guarded_clients(actual):
      session,invoke,s3,identity=original(actual);return SessionProxy(session,guard),LambdaProxy(invoke,guard),s3,identity
     c.session_clients=guarded_clients
     try:result=c.resolve_attempt(root,'calibration',ATTEMPT,path(root,PROOF),config=cfg)
     finally:c.session_clients=original
   except BaseException as error:primary=error
   finally:
    post_error=None;terminal=[];new_ids=set()
    try:
     after=rows(c.ledger_path(root,'calibration'));terminal=[r for r in after if r.get('record_type')in('OUTCOME','RESOLUTION') and r.get('attempt_id')==ATTEMPT]
     for rel,raw in images.items():
      current=(root/rel).read_bytes() if (root/rel).exists() else b''
      if rel=='evidence/raw/calibration.jsonl':validate_calibration_delta(raw,current)
      else:need(current==raw,'OTHER_WORKER_LEDGER_CHANGED')
     analysis_now=(root/c.ARCHIVE_AUDITOR_SESSION_LEDGER).read_bytes();new_ids=validate_analysis_delta(analysis_before,analysis_now,binding,guard.used)
     need(sha(review_path)==review_sha and read(review_path)==review,'POST_REVIEW_RECEIPT_CHANGED')
     for p,h in immutable_inputs.items():need(not p.is_symlink() and sha(p)==h,'ORIGINAL_SAVED_INPUT_CHANGED')
     for rel,h in read(HERE/'runtime-pins.json').items():need(sha(path(root,rel))==h,'POST_SOURCE_CHANGED:'+rel)
    except BaseException as error:post_error=error
    report={'status':'NATIVE_FINAL_RESPONSE_RECOVERED' if primary is None and post_error is None else 'NATIVE_RECOVERY_FAILED_PRESERVE_ALL_EVIDENCE','attempt_id':ATTEMPT,'worker_invocations':0,'new_auditor_session':guard.used,'new_charged_session_ids':sorted(new_ids),'native_outcome_durable':bool(terminal),'repeat_allowed':False,'attempt_cap_refunded':False,'review_path':str(review_path.relative_to(root)),'review_sha256':review_sha,'result':result,'error_class':type(primary).__name__ if primary else None,'postcheck_error_class':type(post_error).__name__ if post_error else None};save(out/'terminal.json',report)
    if primary is None and post_error is not None:primary=post_error
   if primary is not None:raise primary
   need(len(terminal)==1,'NATIVE_OUTCOME_MISSING');return report

def prepare(root,terminal_ref):
 root=Path(root).resolve();need(root==ROOT,'EXACT_ROOT')
 with runtime(root) as (core,helpers),helpers['cap_policy'].installed_policy(root,core['campaign'],core['controller']):
  cfg=core['campaign'].configuration(root)
  with core['actions'].campaign_lock(root):
   with core['controller'].shared_budget_lock(root,cfg):
    _,snapshot,_,_,_=state(root,{'original_session_terminal':terminal_ref},core,helpers)
 return {'status':'PENDING_ROOT_REVIEW','attempt_id':ATTEMPT,'max_worker_invocations':0,'max_new_auditor_invocations':1,'executor_sha256':sha(Path(__file__)),'guard_sha256':sha(HERE/'invoke_guard.py'),'original_session_terminal':terminal_ref,'snapshot':snapshot}

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--review',type=Path);p.add_argument('--review-sha');p.add_argument('--output',type=Path);p.add_argument('--apply',action='store_true');p.add_argument('--prepare-terminal',type=Path);p.add_argument('--terminal-sha');a=p.parse_args()
 if a.prepare_terminal is not None:
  need(not a.apply and a.review is None and a.output is not None and a.output.parent.resolve()==HERE and not a.output.is_symlink(),'PREPARE_ONLY_FRESH_PACKAGE_OUTPUT');v=prepare(a.root,{'path':str(a.prepare_terminal),'sha256':a.terminal_sha});save(a.output,v);print(json.dumps(v,sort_keys=True));return
 if a.review is None:print(json.dumps({'status':'PENDING_ROOT_REVIEW_AND_ORIGINAL_SESSION_COMPLETED19_PROOF','worker_invocations':0,'sdk_calls':0}));return
 need(a.review_sha is not None,'IMMUTABLE_REVIEW_HASH_REQUIRED');review_file=path(a.root,str(a.review));need(sha(review_file)==a.review_sha,'REVIEW_RECEIPT_CHANGED');review=read(review_file);need(not a.apply or a.output is not None,'FRESH_OUTPUT_REQUIRED');print(json.dumps(execute(a.root,review,a.output if a.apply else None,review_file,a.review_sha),sort_keys=True))
if __name__=='__main__':main()
