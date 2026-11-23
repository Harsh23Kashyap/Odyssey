"""One exact owner-approved unavailable control; no samples or future exception."""
import hashlib
import json
from pathlib import Path
from q18_crash_recovery import checked_path, checked_ledger_prefix, require

CELL='Q18-sf10-m1769-n1-off'
STATUS='REVIEWED_CAPTURE_UNAVAILABLE'
BASE='Q/settled-engine-memory-e39203c5-v1/'
APPROVAL_SHA='3454f6dc020f0d74f6e3b3e32a07362ee68ae254875ff50a89e702ff33429f17'
PROPOSAL_SHA='2b9c1846e602378500703a69bfc305cabc7c8df1ef4fe9fc17c66b55b2ec536c'
ASSESSMENT_SHA='2648429f381d3136165ebf0706103c46096110063493ce6c11eff765f047a1e9'

def approved_n1_off_unavailable(root,config,block,records, *, effective_allocations=None):
    if block!='overhead' or config.get('campaign_id')!='lambda-granular-v3-capture-r10':
        return {}
    root=Path(root).resolve()
    approval_path=root/(BASE+'owner-unavailable-approval.json')
    if not approval_path.exists() and not approval_path.is_symlink():
        return {}
    require(isinstance(effective_allocations,dict) and type(effective_allocations.get('overhead')) is int and effective_allocations['overhead']==2291,'effective overhead allocation changed')
    approval=json.loads(checked_path(root,{'path':BASE+'owner-unavailable-approval.json','sha256':APPROVAL_SHA}).read_bytes())
    expected={'status':'EXPLICIT_OWNER_APPROVAL','campaign_id':'lambda-granular-v3-capture-r10','block':'overhead','cell_id':CELL,'disposition':STATUS,'proposal_sha256':PROPOSAL_SHA,'charged_attempts':3,'cell_cap':8,'unused_slots_left_unused':5,'overhead_ceiling':2291,'global_ceiling':15584,'automatic_future_exceptions':False,'charges_refunded':False,'excluded_attempts_promoted':False,'physical_infeasibility_inferred':False,'lambda_oom_inferred_from_pool_failure':False,'original_extension_crash_reclassified':False,'missing_control_comparison_disclosed':True}
    require(all(type(approval.get(k)) is type(v) and approval[k]==v for k,v in expected.items()),'N1 unavailable owner scope changed')
    control=config['blocks']['overhead']
    require(type(config.get('attempt_ceiling')) is int and config['attempt_ceiling']==15584 and control.get('approved_cell_caps',{}).get(CELL,control['cap'])==8,'N1 unavailable configured cap changed')
    proposal=json.loads(checked_path(root,{'path':BASE+'proposed-unavailable-disposition-v1.json','sha256':PROPOSAL_SHA}).read_bytes())
    require(proposal['cell_id']==CELL and proposal['charged_attempts_preserved']==3 and proposal['cell_cap_unchanged']==8 and proposal['automatic_future_exceptions'] is False,'N1 unavailable proposal scope changed')
    assessment=json.loads(checked_path(root,{'path':BASE+'assessment-and-preservation-v1.json','sha256':ASSESSMENT_SHA}).read_bytes())
    docs={k:json.loads(checked_path(root,ref).read_bytes()) for k,ref in assessment['evidence'].items()}
    require(docs['remote-artifact-verification-v1.json']['status']=='DECLARED_CAPTURE_ARTIFACTS_REVERIFIED' and len(docs['remote-artifact-verification-v1.json']['artifacts'])==13,'N1 capture preservation incomplete')
    archive=json.loads(checked_path(root,assessment['ledger_archive_ref']).read_bytes())
    proof=json.loads(checked_path(root,assessment['ledger_suffix_proof_ref']).read_bytes())
    require(archive['status']=='IMMUTABLE_LEDGER_SUFFIX_ARCHIVED_AND_FULL_GET_SHA_VERIFIED' and proof['closed_full_prefix_sha256']==assessment['ledger_source']['sha256'] and proof['end_offset']==assessment['ledger_source']['bytes'],'N1 ledger preservation incomplete')
    ledger=checked_ledger_prefix(root,assessment['ledger_source']);actual=[];selected=[]
    with ledger.open('rb') as stream:
        for raw in stream:
            if CELL.encode() not in raw:continue
            row=json.loads(raw)
            if row.get('cell_id')==CELL:
                actual.append({'record_type':row['record_type'],'attempt_id':row['attempt_id'],'raw_row_sha256':hashlib.sha256(raw).hexdigest()});selected.append(row)
    require(actual==assessment['settled_rows'] and [r for r in records if r.get('cell_id')==CELL]==selected,'N1 unavailable exact rows changed')
    outcomes=[r for r in selected if r['record_type']=='OUTCOME']
    require(len(selected)==6 and len(outcomes)==3 and [r['attempt_id'] for r in outcomes]==proposal['expected_failure_ids'] and all(r.get('cohort')=='excluded' and r.get('qualification',{}).get('benchmark_eligible') is False for r in outcomes),'N1 unavailable cannot promote or add attempts')
    require([r['observation']['failure']['category'] for r in outcomes]==['ENGINE_MEMORY_EXHAUSTED','TELEMETRY_EXTENSION_FAILURE','ENGINE_MEMORY_EXHAUSTED'],'N1 unavailable failure classification changed')
    return {CELL:{'status':STATUS,'approval_sha256':APPROVAL_SHA,'proposal_sha256':PROPOSAL_SHA,'charged_attempts':3,'cell_cap':8,'missing_control_comparison':True,'physical_infeasibility_claim':False,'lambda_oom_inferred_from_pool_failure':False,'attempt_ids':[r['attempt_id'] for r in outcomes]}}
