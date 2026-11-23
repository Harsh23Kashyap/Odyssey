"""Bind the approved exact controller delta after official qualification/freeze."""
from pathlib import Path
import json,sys,datetime
ROOT=Path(__file__).resolve().parents[2];CASE=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'python'))
from combined_allocation_qualification import file_ref,read_ref,source_rows,PARENT_INDEX_REF,verify_controller_patch,require
import campaign
campaign.require_verified_sources(ROOT);campaign.require_gate(ROOT,'freeze-source')
binding=read_ref(ROOT,file_ref(ROOT,str((CASE/'approved-working-source-binding-v2.json').relative_to(ROOT))))
for ref in binding['production_refs']+binding['owner_approval_refs']:
    require(file_ref(ROOT,ref['path'])['sha256']==ref['sha256'],'approved source or owner decision changed')
current_ref=file_ref(ROOT,'evidence/source/freeze.json');current=read_ref(ROOT,current_ref)
previous=json.loads((CASE/'pre-transition-freeze.json').read_bytes());oldrows=source_rows(previous);newrows=source_rows(current)
delta={p for p in oldrows.keys()|newrows.keys() if oldrows.get(p)!=newrows.get(p)}
require(delta==set(binding['expected_changed_paths_since_previous_freeze']),'unexpected source delta: '+repr(sorted(delta)))
parent=read_ref(ROOT,PARENT_INDEX_REF)['references'];parentrows=source_rows(read_ref(ROOT,parent['evidence/source/freeze.json']))
patch={p:{'before':parentrows.get(p),'after':newrows.get(p)} for p in sorted(parentrows.keys()|newrows.keys()) if parentrows.get(p)!=newrows.get(p)}
changed=verify_controller_patch(ROOT,parent['evidence/source/freeze.json'],current_ref,patch)
gate=campaign.require_gate(ROOT,'verify-local');receipt=read_ref(ROOT,file_ref(ROOT,gate['receipt_path']));require(receipt['status']=='SUCCEEDED','official qualification failed')
review={'status':'REVIEWED_COMBINED_ALLOCATION_CONTROLLER_PATCH','parent':PARENT_INDEX_REF,'source_freeze':current_ref,'source_patch':patch,'changed_paths':changed,'new_changes_since_previous_review':sorted(delta),'previous_review':file_ref(ROOT,'Q/settled-extension-failure-ae34f567-v1/combined-controller-review-v1.json'),'official_verification_ref':file_ref(ROOT,gate['receipt_path']),'independent_implementation_review_ref':file_ref(ROOT,str((CASE/'inactive-candidate-v1/integration-review-v2.json').relative_to(ROOT))),'exact_owner_source_binding_ref':file_ref(ROOT,str((CASE/'approved-working-source-binding-v2.json').relative_to(ROOT))),'reviewer':'root','reviewed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'Only the two directly owner-approved amendments and reviewed source-bound activation; all previous charges and shared/global ceilings preserved. Native runtime unchanged.','campaign_admission':False,'query_invoked':False,'reserve_accessed':False}
with (CASE/'combined-controller-review-v1.json').open('x') as f:json.dump(review,f,indent=2,sort_keys=True);f.write('\n')
print(json.dumps({'status':'EXACT_COMBINED_REVIEW_CREATED','new_delta':sorted(delta)}))
