"""Inactive exact Q6 second cap amendment; never increments a future cap."""
import json
from pathlib import Path
from q18_crash_recovery import checked_path,checked_ledger_prefix,require
CELL='Q6-sf10-m3072-n2-off'
BASE='Q/settled-engine-memory-e39203c5-v1/'
APPROVAL_SHA='8c6d997db3be90a3025159ed9cac182dbc48cf7f3bfbc186f0de44f1078f529e'
PROPOSAL_PATH='Q/q6-sf10-m3072-n2-off-cap-proposal-20261114-v2/proposal-v1.json'
PROPOSAL_SHA='46c2eb8cea9832ed72faad5f7062ae4e02883f4272a51c98455483f4154199c8'
SNAPSHOT_SHA='e70993fd8b6bdcf2d2a72a6bbc988186f8fa818c09fc2bf3451d2bd450172be7'
def apply_q6_cap16(root,config,caps, *, effective_allocations=None):
    result=dict(caps)
    if config.get('campaign_id')!='lambda-granular-v3-capture-r10':return result
    root=Path(root).resolve();path=root/(BASE+'owner-q6-cap16-approval.json')
    if not path.exists() and not path.is_symlink():return result
    require(isinstance(effective_allocations,dict) and type(effective_allocations.get('overhead')) is int and effective_allocations['overhead']==2291,'effective overhead allocation changed')
    approval=json.loads(checked_path(root,{'path':BASE+'owner-q6-cap16-approval.json','sha256':APPROVAL_SHA}).read_bytes())
    expected={'status':'EXPLICIT_OWNER_APPROVAL','campaign_id':'lambda-granular-v3-capture-r10','block':'overhead','cell_id':CELL,'proposal_sha256':PROPOSAL_SHA,'previous_cap':12,'cell_cap':16,'maximum_additional_attempts':4,'prior_charges_preserved':12,'retained_target':3,'retained_before_amendment':2,'shared_overhead_ceiling':2291,'global_ceiling':15584,'all_prior_charges_preserved':True,'excluded_recovery_remains_excluded':True,'unused_slots_stay_unused':True,'stop_when_retained_complete':True,'automatic_future_extensions':False,'other_limits_changed_by_this_amendment':False}
    require(all(type(approval.get(k)) is type(v) and approval[k]==v for k,v in expected.items()),'Q6 cap16 owner scope changed')
    require(type(config.get('attempt_ceiling')) is int and config['attempt_ceiling']==15584 and type(result.get(CELL)) is int and result[CELL]==12,'Q6 cap16 requires approved cap12 predecessor and unchanged global ceiling')
    control=config.get('blocks',{}).get('overhead',{})
    require(type(control.get('retained')) is int and control['retained']==3,'Q6 active retained target changed')
    checked_path(root,{'path':'Q/q6-sf10-m3072-n2-off-cap-proposal-20261114-v1/owner-approval-v1.json','sha256':'e4db0a8062b7e9a1103f53292a72570b52154c3c734382ac31f15aa2c7cbe8db'})
    checked_path(root,{'path':'Q/q6-sf10-m3072-n2-off-cap-proposal-20261114-v1/proposal-v1.json','sha256':'7e96de73c5249aa46d093eccea71770b708e6a87cbc0aca4298ffa99407618ab'})
    proposal=json.loads(checked_path(root,{'path':PROPOSAL_PATH,'sha256':PROPOSAL_SHA}).read_bytes())
    require(proposal['cell_id']==CELL and proposal['current_cap']==12 and proposal['proposed_cap']==16 and proposal['maximum_additional_attempts']==4 and proposal['charged_current']==12 and proposal['retained_current']==2,'Q6 cap16 proposal changed')
    snapshot=json.loads(checked_path(root,{'path':BASE+'related-cell-accounting-v1.json','sha256':SNAPSHOT_SHA}).read_bytes())[CELL]
    require(snapshot['dispatches']==snapshot['outcomes']==12 and snapshot['cohorts']=={'conditioning':9,'excluded':1,'retained':2},'Q6 cap16 original charges or cohorts changed')
    checked_ledger_prefix(root,{'path':'evidence/raw/overhead.jsonl','bytes':862721955,'sha256':'f8da5f6ac03990265bcdf06ae3a351fb8e5a4a47ca002791288301ff1fb68295'})
    result[CELL]=16
    return result
