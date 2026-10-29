"""One owner-authorized ambiguity resolution; no AWS, Invoke, retry or cap edit.

Default is offline preflight. Apply requires the exact root-reviewed plan and
an already terminal original auditor session with all three jobs verified.
"""
from pathlib import Path
from contextlib import contextmanager
import argparse,fcntl,hashlib,json,os,time

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
ATTEMPT='9a538fe3-9ff1-4a94-9c04-08c21a48120c'
CELL='Q3-sf1-m3072-n1'
SESSION='2f2e9de9-9d58-4b16-97eb-7a575bc85241'
CAMPAIGN='lambda-granular-v3-capture-r10'
OWNER_REL='evidence/qualification/calibration-r4-recovery-v1/owner-decision.approved.json'
OWNER_SHA='830baab832aa70abf0b31aeef5ec09666b59f23b8e52d5b2d8782ffa271c4ab6'
BASELINE_REL='evidence/qualification/measurement-fault-context-v2/calibration-r4.reviewed.json'
BASELINE_SHA='28689bf672ceb91bfebe11b8161d373aa1943e7d7302333c7862c4f14ae38892'
ANALYSIS_REL='evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/analysis-ledger.jsonl'
REGISTRY_REL='evidence/qualification/in-region-archive-auditor/job-registry.jsonl'
BUDGET_REL='evidence/qualification/in-region-archive-auditor/job-budget.jsonl'
LEDGER_REL='evidence/raw/calibration.jsonl'
SNAPSHOT_REL='evidence/qualification/calibration-owner-ambiguity-resolution-v1/original-inputs.json'
SNAPSHOT_SHA='f6a8f54abb167d12810e8dedbf31024a718178ca8a724126254e4516c4fdee64'
JOBS=[('85ad469a-9f4e-4918-a935-c83afe77d035','8ed55544334bed7d5a8358b0c2b2e202428141dfd35c2a34ef0b370b11a06480'),('b0d6b53a-aec2-47ad-8609-35c4d02f8025','8c1f62b3a0acd382c83eb6fdd8177bc3fe51cc70fc9f6388fe2fa5f85b8fcc73'),('df98acfd-eb3d-4818-b4db-fb69c5630c87','0f5aa9f0a5f5ca82ae6df7f23818b404d818f7340df9907afbd9eb37a4e124e8')]

def need(ok,reason):
    if not ok:raise ValueError(reason)

def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
def digest(raw):return hashlib.sha256(raw).hexdigest()
def safe(root,rel):
    rel=Path(rel);need(not rel.is_absolute() and '..' not in rel.parts and not any('reserve' in p.lower() or 'confirmation' in p.lower() for p in rel.parts),'PATH_SCOPE')
    p=root
    for part in rel.parts:p/=part;need(not p.is_symlink(),'PATH_SYMLINK')
    need(p.is_file(),'FILE_REQUIRED:'+str(rel));return p

def bytes_at(root,rel,sha=None):
    p=safe(root,rel);raw=p.read_bytes();need(sha is None or digest(raw)==sha,'BYTES_CHANGED:'+str(rel));return raw

def json_at(root,rel,sha=None):return json.loads(bytes_at(root,rel,sha))
def rows_at(root,rel):
    p=root/rel
    if not p.exists():return []
    raw=bytes_at(root,rel);need(not raw or raw.endswith(b'\n'),'TORN_LEDGER')
    rows=[json.loads(v) for v in raw.splitlines()];need(all(isinstance(v,dict) for v in rows),'LEDGER_ROW_SHAPE');return rows

def save_new(path,value):
    need(not path.exists() and not path.is_symlink(),'EXCLUSIVE_RECEIPT_REQUIRED')
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as f:f.write(canonical(value)+b'\n');f.flush();os.fsync(f.fileno())

@contextmanager
def locks(root):
    # Acquire in the same campaign-then-shared order as native controller work.
    cfg=json_at(root,'config/campaign.json');roots={root.resolve(),*((root/x).resolve() for x in cfg.get('related_campaign_roots',[]))};common=Path(os.path.commonpath([str(x) for x in roots]));paths=[root/'evidence/locks/campaign.lock',common/'evidence/locks/shared-dispatch-budget.lock'];handles=[]
    try:
        for p in paths:
            need(p.is_file() and not p.is_symlink(),'EXISTING_LOCK_REQUIRED')
            f=p.open('rb');handles.append(f)
            try:fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise ValueError('LIVE_CONTROLLER_OR_SHARED_ADMISSION') from None
        yield
    finally:
        for f in reversed(handles):fcntl.flock(f.fileno(),fcntl.LOCK_UN);f.close()

def source_pins(root):
    baseline=json_at(root,BASELINE_REL,BASELINE_SHA)
    need(baseline.get('status')=='ROOT_REVIEWED_MEASUREMENT_BASELINE' and baseline.get('block')=='calibration' and baseline.get('global_ceiling')==15584 and baseline.get('shared_block_allocation')==634,'BASELINE_SCOPE')
    pins=baseline['required_file_pins'];need(isinstance(pins,dict) and pins,'SOURCE_PINS_REQUIRED')
    for rel,sha in pins.items():bytes_at(root,rel,sha)
    cfg=json_at(root,'config/campaign.json');need(cfg['campaign_id']==CAMPAIGN and cfg['blocks']['calibration']['cap']==8,'ORIGINAL_CONFIG_CAP_UNCHANGED_REQUIRED')
    need(not (root/'evidence/control/stop-resumed.json').exists() and not (root/'evidence/control/stop-resumed.json').is_symlink(),'NO_ACK_MUTATION_ALLOWED')
    return {**pins,BASELINE_REL:BASELINE_SHA}

def owner_decision(root):
    owner=json_at(root,OWNER_REL,OWNER_SHA);need(owner.get('status')=='OWNER_APPROVED_TRANSPORT_AMBIGUITY_CONTINUATION' and owner.get('approved_by')=='human_owner' and owner.get('selected_option')=='continue' and owner.get('attempt_id')==ATTEMPT and owner.get('cell_id')==CELL and bool(owner.get('owner_approval_evidence')),'EXPLICIT_EXACT_OWNER_APPROVAL_REQUIRED')
    c=owner['option_continue'];required={'attempt_cap_refunded':False,'benchmark_eligible':False,'cell_cap_current':8,'cell_cap_proposed':9,'classification':'TRANSPORT_AMBIGUITY','global_ceiling':15584,'original_attempt_retried':False,'requires_fresh_reviewed_protocol_before_append':True,'shared_calibration_allocation':634,'timing_values':None}
    need(all(c.get(k)==v and (v is not None or k in c) for k,v in required.items()),'OWNER_APPROVAL_SCOPE_CHANGED')
    proposal_rel='evidence/qualification/calibration-r4-recovery-v1/owner-decision.pending.json';proposal=json_at(root,proposal_rel,owner['pending_proposal_sha256']);need(proposal['option_continue']==c,'ORIGINAL_PROPOSAL_CHANGED')
    return owner

def audit_terminal(root):
    rows=rows_at(root,ANALYSIS_REL);ds=[v for v in rows if v.get('record_type')=='DISPATCH' and v.get('attempt_id')==SESSION];ts=[v for v in rows if v.get('record_type') in ('OUTCOME','RESOLUTION') and v.get('attempt_id')==SESSION]
    need(len(ds)==len(ts)==1 and ts[0].get('record_type')=='OUTCOME' and ts[0].get('terminal_status')=='PARTIAL','ORIGINAL_AUDITOR_PARTIAL_TERMINAL_REQUIRED')
    dispatch,terminal=ds[0],ts[0];need(terminal.get('dispatch_sha256')==digest(canonical(dispatch)+b'\n'),'ORIGINAL_ANALYSIS_DISPATCH_BINDING')
    evidence=json_at(root,terminal['evidence_path'],terminal['evidence_sha256']);need(evidence.get('session_id')==SESSION and evidence.get('terminal_status')=='PARTIAL' and evidence.get('session_end_status')=='EXPIRED_INSUFFICIENT_JOB_HEADROOM' and evidence.get('session_end_closed') is False and evidence.get('job_integrity_status')=='ALL_THREE_ORIGINAL_JOBS_VERIFIED_COMPLETE' and evidence.get('jobs_succeeded')==3 and evidence.get('jobs_failed')==0,'ORIGINAL_EXPIRED_THREE_JOB_EVIDENCE_REQUIRED')
    refs=evidence.get('job_refs',[]);need([(x.get('attempt_id'),x.get('manifest_sha256')) for x in refs]==JOBS,'EXACT_ORIGINAL_THREE_JOBS_REQUIRED')
    objects=evidence.get('objects',[]);need(len(objects)==8,'EIGHT_ORIGINAL_SESSION_OBJECT_PROOFS_REQUIRED')
    for ref in objects:
        need(ref.get('verification')=='DOWNLOADED_FULL_OBJECT_SHA256' and type(ref.get('bytes')) is int and ref['bytes']>0,'FULL_GET_PROOF_REQUIRED');raw=bytes_at(root,ref['path'],ref['sha256']);need(len(raw)==ref['bytes'],'FULL_GET_LENGTH_CHANGED')
    # Every original query remains a separately intact successful observation.
    worker=rows_at(root,LEDGER_REL)
    for aid,_ in JOBS:
        matches=[v for v in worker if v.get('record_type')=='OUTCOME' and v.get('attempt_id')==aid];need(len(matches)==1 and matches[0].get('qualification',{}).get('benchmark_eligible') is True,'ORIGINAL_SUCCESS_OUTCOME_CHANGED')
    return {'analysis_terminal_sha256':digest(canonical(terminal)+b'\n'),'evidence_path':terminal['evidence_path'],'evidence_sha256':terminal['evidence_sha256'],'session_id':SESSION,'terminal_status':'PARTIAL','session_end_status':evidence['session_end_status']}

def build_plan(root):
    root=Path(root).resolve();pins=source_pins(root);owner=owner_decision(root);snapshot=json_at(root,SNAPSHOT_REL,SNAPSHOT_SHA)
    raw=bytes_at(root,LEDGER_REL,snapshot['calibration_ledger_sha256']);rows=rows_at(root,LEDGER_REL)
    ds=[v for v in rows if v.get('record_type')=='DISPATCH'];ts=[v for v in rows if v.get('record_type') in ('OUTCOME','RESOLUTION')];need(len(ds)==28 and len(ts)==27,'EXACT_WORKER_PREFIX_COUNTS_REQUIRED')
    seen={v['attempt_id'] for v in ts};pending=[v for v in ds if v['attempt_id'] not in seen];need(len(pending)==1 and pending[0]['attempt_id']==ATTEMPT and pending[0]['cell_id']==CELL,'ONLY_EXACT_PENDING_ATTEMPT_ALLOWED')
    dispatch=pending[0];need(digest(canonical(dispatch)+b'\n')==snapshot['dispatch_sha256'],'ORIGINAL_DISPATCH_CHANGED')
    for ref in snapshot['files']:need(len(bytes_at(root,ref['path'],ref['sha256']))==ref['bytes'],'ORIGINAL_INPUT_SIZE_CHANGED')
    request=json_at(root,dispatch['request_path'],dispatch['request_sha256']);error=json_at(root,str(Path(dispatch['request_path']).with_name('controller-error.json')),owner['error_sha256']);need(dispatch['request_sha256']==owner['request_sha256'] and request.get('attempt_id')==ATTEMPT and error.get('attempt_id')==ATTEMPT and error.get('type')=='ConnectionClosedError' and error.get('pending') is True,'ORIGINAL_TRANSPORT_AMBIGUITY_REQUIRED')
    timing=Path(dispatch['controller_timing_directory']);seal=json_at(root,str(timing/'sealed.json'));events=bytes_at(root,str(timing/'events.jsonl'));need(seal.get('status')=='TIMING_EVENTS_SEALED' and seal.get('unfinished_scopes')==0 and seal.get('events_sha256')==digest(events) and seal.get('events_bytes')==len(events),'ORIGINAL_CONTROLLER_TIMINGS_NOT_SEALED')
    cfg=json_at(root,'config/campaign.json');worker_pins={}
    for block in cfg['blocks']:
        if block=='reserve':continue
        rel='evidence/raw/'+block+'.jsonl';items=rows_at(root,rel);d={x['attempt_id'] for x in items if x.get('record_type')=='DISPATCH'};t={x['attempt_id'] for x in items if x.get('record_type') in ('OUTCOME','RESOLUTION')};need(d-t==({ATTEMPT} if block=='calibration' else set()),'OTHER_PENDING_WORKER_FORBIDDEN')
        if (root/rel).exists():worker_pins[rel]=digest(bytes_at(root,rel))
    terminal=audit_terminal(root)
    return {'protocol_sha256':digest(Path(__file__).read_bytes()),'status':'PENDING_ROOT_REVIEW_OWNER_ACCEPTED_AMBIGUITY','attempt_id':ATTEMPT,'cell_id':CELL,'owner_decision_sha256':OWNER_SHA,'snapshot_sha256':SNAPSHOT_SHA,'source_context_gate_pins':pins,'worker_ledger_pins':worker_pins,'analysis_ledger_sha256':digest(bytes_at(root,ANALYSIS_REL)),'job_registry_sha256':digest(bytes_at(root,REGISTRY_REL)),'job_budget_sha256':digest(bytes_at(root,BUDGET_REL)),'original_analysis_terminal':terminal,'ledger_bytes_before':len(raw),'worker_invocations':0,'timing_values':None,'attempt_cap_refunded':False,'config_or_cap_modified':False,'reserve_access':False}

def resolution_row(plan,evidence_rel,evidence_sha):
    return {'record_type':'RESOLUTION','schema_version':3,'block':'calibration','cell_id':CELL,'attempt_id':ATTEMPT,'cohort':'excluded','outcome':'OWNER_ACCEPTED_TRANSPORT_AMBIGUITY','qualification':{'benchmark_eligible':False,'query_correct':None},'observation':{'campaign_id':CAMPAIGN,'block':'calibration','cell_id':CELL,'attempt_id':ATTEMPT,'request_id':None,'process_uuid':None,'lifecycle':{'classification':'unknown','process_uuid':None},'query_success':None,'correctness_success':None,'stages_ns':{},'model_stages_ns':None,'timing_values':None,'failure':{'category':'TRANSPORT_AMBIGUITY','execution_status':'UNKNOWN','owner_accepted_operational_uncertainty':True}},'controller_round_trip_ns':None,'timing_values':None,'proof_path':evidence_rel,'proof_sha256':evidence_sha,'owner_decision_path':OWNER_REL,'owner_decision_sha256':OWNER_SHA,'attempt_cap_refunded':False,'original_attempt_retried':False,'execution_proven':False,'nonexecution_proven':False,'conditioning_reset':True}

def apply(root,review_path):
    root=Path(root).resolve();review_path=Path(review_path);need(review_path.is_relative_to(root),'REVIEW_PATH_SCOPE');review=json_at(root,str(review_path.relative_to(root)));need(review.get('status')=='ROOT_REVIEWED_OWNER_AMBIGUITY_RESOLUTION' and review.get('source_sha256')==digest(Path(__file__).read_bytes()),'ROOT_REVIEW_REQUIRED')
    with locks(root):
        plan=build_plan(root);need(review.get('plan')==plan,'REVIEWED_PLAN_CHANGED');before=bytes_at(root,LEDGER_REL)
        evidence=HERE/'resolution-evidence.json';intent=HERE/'append-intent.json';result=HERE/'append-result.json';need(not any(p.exists() or p.is_symlink() for p in (evidence,intent,result)),'FRESH_APPEND_RECEIPTS_REQUIRED')
        evidence_value={'status':'OWNER_ACCEPTED_UNKNOWN_NO_EXECUTION_CLAIM','plan':plan,'owner_approval_is_policy_exception_not_execution_evidence':True,'original_worker_retried':False,'timing_values':None};save_new(evidence,evidence_value);rel=str(evidence.relative_to(root));row=resolution_row(plan,rel,digest(evidence.read_bytes()));line=canonical(row)+b'\n'
        save_new(intent,{'status':'ONE_RESOLUTION_APPEND_INTENT','worker_ledger_sha256_before':digest(before),'append_sha256':digest(line),'attempt_id':ATTEMPT,'source_sha256':digest(Path(__file__).read_bytes())})
        need(build_plan(root)==plan,'SOURCE_CHANGED_BEFORE_APPEND');fd=os.open(safe(root,LEDGER_REL),os.O_WRONLY|os.O_APPEND)
        with os.fdopen(fd,'ab') as f:f.write(line);f.flush();os.fsync(f.fileno())
        # After append all source/context/gate bytes, other ledgers and charges stay unchanged.
        need(bytes_at(root,LEDGER_REL)==before+line,'EXACT_ONE_APPEND_FAILED');need(digest(Path(__file__).read_bytes())==review['source_sha256'],'PROTOCOL_SOURCE_CHANGED_AFTER_APPEND');bytes_at(root,SNAPSHOT_REL,SNAPSHOT_SHA);source_pins(root);owner_decision(root);audit_terminal(root)
        for rel,sha in plan['worker_ledger_pins'].items():
            if rel!=LEDGER_REL:bytes_at(root,rel,sha)
        for rel,key in ((ANALYSIS_REL,'analysis_ledger_sha256'),(REGISTRY_REL,'job_registry_sha256'),(BUDGET_REL,'job_budget_sha256')):bytes_at(root,rel,plan[key])
        save_new(result,{'status':'ONE_OWNER_ACCEPTED_AMBIGUITY_RESOLUTION_APPENDED','attempt_id':ATTEMPT,'calibration_ledger_sha256_after':digest(before+line),'worker_dispatches_unchanged':28,'worker_terminal_rows_after':28,'attempt_cap_refunded':False,'original_attempt_retried':False,'timing_values':None,'conditioning_reset':True,'config_or_cap_modified':False,'worker_invocations':0})
        return json.loads(result.read_bytes())

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--apply',action='store_true');p.add_argument('--review',type=Path);a=p.parse_args();root=a.root.resolve()
    if a.apply:need(a.review is not None,'ROOT_REVIEW_REQUIRED');print(json.dumps(apply(root,a.review if a.review.is_absolute() else root/a.review),sort_keys=True));return
    with locks(root):plan=build_plan(root)
    print(json.dumps({'status':'OFFLINE_PREFLIGHT_NO_NETWORK_NO_LEDGER_WRITE','plan':plan},sort_keys=True,indent=2))
if __name__=='__main__':main()
