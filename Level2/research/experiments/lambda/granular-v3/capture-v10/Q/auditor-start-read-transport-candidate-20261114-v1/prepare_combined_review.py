"""Create exact controller review after successful official verification and freeze."""
from pathlib import Path
import json,sys,datetime
ROOT=Path(__file__).resolve().parents[2];CASE=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'python'))
from combined_allocation_qualification import file_ref,read_ref,source_rows,PARENT_INDEX_REF,verify_controller_patch
import campaign
campaign.require_verified_sources(ROOT);campaign.require_gate(ROOT,'freeze-source')
current_ref=file_ref(ROOT,'evidence/source/freeze.json');current=read_ref(ROOT,current_ref)
previous=json.loads((CASE/'pre-transition-freeze.json').read_text());oldrows=source_rows(previous);newrows=source_rows(current)
delta={p for p in oldrows.keys()|newrows.keys() if oldrows.get(p)!=newrows.get(p)}
expected={'python/campaign.py','python/archive_auditor_session.py','python/current_generation_archive_auditor.py','python/current_generation_archive_auditor_policy.json','tests/test_archive_auditor_start_transport.py'}
assert delta==expected,delta
parent=read_ref(ROOT,PARENT_INDEX_REF)['references'];parentrows=source_rows(read_ref(ROOT,parent['evidence/source/freeze.json']))
patch={p:{'before':parentrows.get(p),'after':newrows.get(p)} for p in sorted(parentrows.keys()|newrows.keys()) if parentrows.get(p)!=newrows.get(p)}
changed=verify_controller_patch(ROOT,parent['evidence/source/freeze.json'],current_ref,patch)
gate=campaign.require_gate(ROOT,'verify-local');receipt=read_ref(ROOT,file_ref(ROOT,gate['receipt_path']));assert receipt['status']=='SUCCEEDED'
review={'status':'REVIEWED_COMBINED_ALLOCATION_CONTROLLER_PATCH','parent':PARENT_INDEX_REF,'source_freeze':current_ref,'source_patch':patch,'changed_paths':changed,'new_changes_since_previous_review':sorted(delta),'previous_review':file_ref(ROOT,'Q/q6-sf10-m3072-n2-off-cap-proposal-20261114-v1/combined-controller-review-v1.json'),'official_verification_ref':file_ref(ROOT,gate['receipt_path']),'reviewer':'root','reviewed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'Existing reviewed controller changes plus bounded START GET retry, exact validator pins and focused tests. Native binaries, budgets, prior charges and scientific coverage unchanged.','campaign_admission':False,'query_invoked':False,'reserve_accessed':False}
target=CASE/'combined-controller-review-v1.json'
with target.open('x') as f:json.dump(review,f,indent=2,sort_keys=True);f.write('\n')
print(json.dumps({'status':'EXACT_COMBINED_REVIEW_CREATED','new_delta':sorted(delta),'path':str(target.relative_to(ROOT))}))
