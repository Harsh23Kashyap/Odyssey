"""Acknowledge only the reviewed repair stop after all current gates and activations."""
from pathlib import Path
import json,sys
ROOT=Path(__file__).resolve().parents[2];CASE=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'python'))
import actions,campaign,recovery_activation
from archive import verify_sources
from q18_crash_recovery import require
STOP_SHA='d3cf002bf3a1d2f39b1a82859fce2617aebe39c6c2d84d597b41aea87ec85075'
def execute(directory):
    for gate in recovery_activation.GATES:campaign.require_gate(ROOT,gate)
    verify_sources(ROOT);campaign.require_verified_sources(ROOT)
    config=campaign.configuration(ROOT);recovery_activation.require_activation(ROOT,config,'overhead')
    require(actions.digest(ROOT/'evidence/control/stop-request.json')==STOP_SHA,'exact supported stop changed')
    require(not (ROOT/'evidence/control/stop-resumed.json').exists(),'resume already exists; preserve and review explicitly')
    review=json.loads((CASE/'combined-controller-review-v1.json').read_bytes())
    require(review['source_freeze']['sha256']==actions.digest(ROOT/'evidence/source/freeze.json'),'repair review source changed')
    value={'operation':'RESUME_AFTER_REVIEW','stop_request_sha256':STOP_SHA,'campaign_id':config['campaign_id'],'reason':'Exact approved Q6 cap propagation repaired and fully qualified; current source/build/deployment and both unchanged owner decisions activated','source_freeze_sha256':actions.digest(ROOT/'evidence/source/freeze.json'),'build_manifest_sha256':actions.digest(ROOT/'evidence/build/manifest.json'),'repair_review_sha256':actions.digest(CASE/'combined-controller-review-v1.json'),'global_ceiling':15584,'overhead_ceiling':2291,'q6_absolute_cap':16,'all_prior_charges_preserved':True,'new_exceptions':False,'query_invoked':False}
    target=ROOT/'evidence/control/stop-resumed.json';actions.atomic_create_json(target,value)
    require(json.loads(target.read_bytes())==value,'resume readback changed')
    return {'status':'SUPPORTED_STOP_ACKNOWLEDGED_AFTER_QUALIFIED_REPAIR','artifact_paths':[target],'query_invoked':False}
if __name__=='__main__':
    with actions.campaign_lock(ROOT):
        receipt=actions.run_action(ROOT,'resume-after-qualified-budget-repair',sys.argv,execute,inputs=[Path(__file__),CASE/'combined-controller-review-v1.json'],why='Resume ordinary gated overhead under unchanged approved limits after exact repair and source-bound activations')
        print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status'],'result':receipt['result']}))
