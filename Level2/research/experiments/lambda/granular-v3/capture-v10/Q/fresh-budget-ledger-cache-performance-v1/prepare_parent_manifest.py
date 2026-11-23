"""Preserve the current manifest and activate the exact allocation build parent."""
from pathlib import Path
import json,sys
ROOT=Path(__file__).resolve().parents[2];CASE=Path(__file__).resolve().parent
BINDING=json.loads((CASE/'installation-v1.json').read_bytes())
PRIOR_MANIFEST=ROOT/BINDING['prior_state_path']/'evidence/build/manifest.json'
sys.path.insert(0,str(ROOT/'python'))
import actions,campaign
from combined_allocation_qualification import read_ref,file_ref,PARENT_INDEX_REF,verify_controller_patch,require

def execute(directory):
    campaign.require_verified_sources(ROOT);campaign.require_gate(ROOT,'freeze-source')
    review=read_ref(ROOT,file_ref(ROOT,str((CASE/'combined-controller-review-v1.json').relative_to(ROOT))))
    require(review['status']=='REVIEWED_COMBINED_ALLOCATION_CONTROLLER_PATCH','review status changed')
    parent=read_ref(ROOT,PARENT_INDEX_REF)['references']
    verify_controller_patch(ROOT,parent['evidence/source/freeze.json'],file_ref(ROOT,'evidence/source/freeze.json'),review['source_patch'])
    target=ROOT/'evidence/build/manifest.json'
    require(target.read_bytes()==PRIOR_MANIFEST.read_bytes(),'current manifest changed')
    actions.atomic_create(directory/'prior-manifest.json',target.read_bytes())
    value=read_ref(ROOT,parent['evidence/build/manifest.json'])
    actions.supersede_json(target,value,CASE/'parent-manifest-history-v1')
    require(actions.digest(target)==parent['evidence/build/manifest.json']['sha256'],'parent manifest restore mismatch')
    return {'status':'PRESERVED_ALLOCATION_PARENT_MANIFEST_RESTORED_FOR_EXACT_SUCCESSOR_BUILD','query_invoked':False,'campaign_admission':False}
with actions.campaign_lock(ROOT):
    receipt=actions.run_action(ROOT,'prepare-allocation-parent-manifest',sys.argv,execute,inputs=[CASE/'combined-controller-review-v1.json',ROOT/'evidence/source/freeze.json',PRIOR_MANIFEST],why='Prepare the exact reviewed controller successor; preserve active manifest and native identities.')
    print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status'],'result':receipt['result']}))
