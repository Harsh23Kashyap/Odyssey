"""Prepare the V23 runtime99 source successor after successful public verify/freeze gates."""
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'python'))
import campaign
import current_native_qualification_transition as gate

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def ref(path):
    raw = (ROOT / path).read_bytes()
    return {'path': path, 'bytes': len(raw), 'sha256': sha(raw)}

def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()

def create(path, raw):
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())

campaign.require_verified_sources(ROOT)
assert campaign.gate_is_current(ROOT, 'verify-local'), 'V23_VERIFY_LOCAL_GATE_NOT_CURRENT'
assert campaign.gate_is_current(ROOT, 'freeze-source'), 'V23_FREEZE_SOURCE_GATE_NOT_CURRENT'
campaign.require_gate(ROOT, 'verify-local')
campaign.require_gate(ROOT, 'freeze-source')
freeze_ref = ref('evidence/source/freeze.json')
assert freeze_ref['sha256'] == 'c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c'
assert ref('evidence/build/manifest.json')['sha256'] == 'ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504'
preflight_path = 'Q/runtime99-controller-allowlist-v23/candidate-v1/preflight-raw-v1.json'
assert ref(preflight_path)['sha256'] == '13a21ba8080570f902ce9f5d4e17b28c165150c5a3e2f64c9038c8c62f8a9c32'
preflight = json.loads((ROOT / preflight_path).read_bytes())
allocation = json.loads((ROOT / 'config/telemetry-allocation-contract-v2.json').read_bytes())
assert gate.preflight_runtime99_controller_successor(ROOT, allocation, preflight['staged_manifest_ref']) == preflight
assert preflight['runtime_parent']['source_freeze_sha256'] == gate.RUNTIME99_SOURCE_PARENT['source_freeze_sha256']
assert preflight['runtime_parent']['build_manifest_sha256'] == gate.RUNTIME99_SOURCE_PARENT['build_manifest_sha256']
assert preflight['campaign_admission'] is False and preflight['deployment_authorized'] is False
parent_path = 'evidence/build/history/manifest.json.2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b.json'
parent_ref = ref(parent_path)
assert parent_ref['sha256'] == '2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b'
build = json.loads((ROOT / parent_path).read_bytes())
assert ref(parent_path)['sha256'] == '2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b'
build.update(source_freeze_sha256=freeze_ref['sha256'], previous_build_manifest_sha256=parent_ref['sha256'],
             controller_transition={'authority_sha256': '335eef2895f713f0f1365522ac0fb59bb02d9397153b52c43d1ece43148a53bd',
                                    'parent_build_sha256': parent_ref['sha256']})
build_path = 'Q/runtime99-controller-allowlist-v23/postfreeze-build-candidate-v1.json'
create(ROOT / build_path, encode(build))
build_ref = ref(build_path)
candidate_path = gate.RUNTIME99_SOURCE_CANDIDATE_PATH
review_path = gate.RUNTIME99_SOURCE_REVIEW_PATH
old_candidate = (ROOT / candidate_path).read_bytes()
old_review = (ROOT / review_path).read_bytes()
assert sha(old_candidate) == '73bdd2f990be93582f47e6bb7cbfa0fab1c76ecedb4a730186b57e6432b7d093'
assert sha(old_review) == '37a96fc60af0cb51a9a7a9c73c95921f2c5ebccd76228b36720d6741555f784c'
candidate = json.loads(old_candidate)
review = json.loads(old_review)
history = HERE / 'selector-beforeimages-v1'
history.mkdir(exist_ok=False)
before_refs = []
for label, raw in [('candidate', old_candidate), ('review', old_review)]:
    digest = sha(raw)
    saved = history / (label + '-' + digest + '.json')
    create(saved, raw)
    before_refs.append({'path': str(saved.relative_to(ROOT)), 'bytes': len(raw), 'sha256': digest})
create(history / 'manifest.json', encode({'schema': 'runtime99-v23-selector-beforeimages-v1',
    'status': 'PRESERVED_BEFORE_V23_SELECTOR_SUCCESSOR', 'refs': before_refs,
    'campaign_admission': False, 'deployment_authorized': False, 'dispatch_authorized': False}))
candidate.update(successor_freeze_ref=freeze_ref, successor_build_ref=build_ref,
                 source_patch_map=preflight['source_patch_map'], source_patch_paths=preflight['source_patch_paths'],
                 native_parent_proof_refs=preflight['prior_native_proof_refs'])
assert candidate['runtime_parent'] == preflight['runtime_parent']
for path, raw in [(candidate_path, encode(candidate))]:
    temporary = ROOT / (path + '.v23.tmp')
    create(temporary, raw)
    os.replace(temporary, ROOT / path)
review.update(candidate_ref=ref(candidate_path), successor_freeze_ref=freeze_ref, successor_build_ref=build_ref,
              source_patch_map=preflight['source_patch_map'],
              source_patch_paths=preflight['source_patch_paths'], native_parent_proof_refs=preflight['prior_native_proof_refs'],
              reviewed_utc=datetime.now(timezone.utc).isoformat(),
              root_review_scope='Exact twelve-path runtime99 controller successor; public verify-local and freeze-source gates are current. Successor freeze and native2731 three-field build candidate are bound with the V23 preflight patch map. No campaign admission, deployment or dispatch.')
assert review['campaign_admission'] is False and review['deployment_authorized'] is False and review['dispatch_authorized'] is False
temporary = ROOT / (review_path + '.v23.tmp')
create(temporary, encode(review))
os.replace(temporary, ROOT / review_path)
result = gate.verify(ROOT, allocation)
assert result['status'] == 'QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION'
assert result['campaign_admission'] is False and result['deployment_authorized'] is False
result_path = 'Q/runtime99-controller-allowlist-v23/strict-source-transition-result-v1.json'
create(ROOT / result_path, encode(result))
print(json.dumps({'status': result['status'], 'freeze': freeze_ref, 'build_candidate': build_ref,
                  'candidate': ref(candidate_path), 'review': ref(review_path), 'strict_result': ref(result_path),
                  'selector_beforeimages': before_refs, 'query_invoked': False,
                  'campaign_admission': False, 'deployment_authorized': False}))
