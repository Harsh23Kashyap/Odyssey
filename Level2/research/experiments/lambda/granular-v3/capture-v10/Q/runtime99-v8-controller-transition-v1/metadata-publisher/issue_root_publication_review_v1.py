"""Root review of the successful actual V5 six-reference preflight; no publication."""
from pathlib import Path
import datetime
import hashlib
import json

cap=Path(__file__).resolve().parents[3]
here=Path(__file__).resolve().parent
action=cap/'evidence/actions/4399dd0033ca4d3cada89f96ae51b286'
terminal=json.loads((action/'terminal.json').read_bytes())
assert terminal['status']=='SUCCEEDED' and terminal['exit_code']==0
raw=(action/'command.stdout.log').read_bytes()
prepared=json.loads(raw)
assert prepared['status']=='RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_READY_NOT_PUBLISHED'
assert prepared['successor_build_manifest_sha256']=='60f33b3f881838e0a48f7b49b16196ee9ad334c72b77cdc113451d7af16d0648'
assert prepared['successor_source_freeze_sha256']=='75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5'
assert prepared['publisher_ref']['sha256']=='a421f1d8027f90186de7e96247fec9fa8d60e545925236b94693d70aa8a7a8bb'
for key in ('campaign_admission','deployment_authorized','dispatch_authorized','fresh_native_build_performed','generation_index_created','query_invoked','reserve_opened'):
    assert prepared[key] is False
assert len(prepared['actual_native_artifacts'])==5
assert hashlib.sha256((cap/'evidence/build/manifest.json').read_bytes()).hexdigest()=='38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a'
def ref(path):
    content=path.read_bytes()
    return {'path':path.relative_to(cap).as_posix(),'bytes':len(content),'sha256':hashlib.sha256(content).hexdigest()}
preflight_path=here/'actual-publication-preflight-result-v1.json'
with preflight_path.open('xb') as stream: stream.write(raw)
provenance={'schema':'exact-recorded-publication-preflight-copy-v1','source_ref':ref(action/'command.stdout.log'),'terminal_ref':ref(action/'terminal.json'),'copied_ref':ref(preflight_path),'copied_bytes_equal':True,'new_execution_claimed':False}
with (here/'actual-publication-preflight-provenance-v1.json').open('x') as stream:
    json.dump(provenance,stream,sort_keys=True,indent=2);stream.write('\n')
keys=('input_manifest_ref','v4_preflight_verifier_ref','build_candidate_ref','source_freeze_ref','source_contract_ref','source_candidate_ref','source_transition_review_ref','strict_source_result_ref','publisher_ref','runtime_parent_build_ref','canonical_predecessor_build_ref','predecessor_closure_ref','predecessor_history_destination','successor_source_freeze_sha256','successor_build_manifest_sha256','strict_gate_status','actual_native_artifacts')
decision={key:prepared[key] for key in keys}
decision.update({'schema':'runtime99-native-preserving-build-rekey-publication-v4','status':'ROOT_REVIEWED_RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_WITH_V6_PREDECESSOR_CLOSURE','reviewed_by':'root','reviewed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'fresh_native_build_performed':False,'deployment_authorized':False,'generation_index_created':False,'campaign_admission':False,'dispatch_authorized':False,'query_invoked':False,'reserve_opened':False,'actual_preflight_ref':ref(preflight_path),'preflight_test_action':'4399dd0033ca4d3cada89f96ae51b286','review_scope':'V5 publisher implementation of the V4 metadata protocol, complete actual six-reference chain and five actual native bodies. Preserve 38aa predecessor; publish only the exact2731 three-field rekey. No new native build, deployment, generation index, query, or scientific admission.'})
decision_path=here/'root-publication-review-v1.json'
with decision_path.open('x') as stream:
    json.dump(decision,stream,sort_keys=True,indent=2);stream.write('\n')
print(json.dumps({'status':'ACTUAL_METADATA_PUBLICATION_ROOT_REVIEW_ISSUED_NOT_PUBLISHED','decision_ref':ref(decision_path),'preflight_ref':ref(preflight_path)}))
