"""Preserve prior selectors, bind the reviewed v22 source, and replay its gate."""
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
assert campaign.gate_is_current(ROOT, 'freeze-source')
freeze_ref = ref('evidence/source/freeze.json')
assert freeze_ref['sha256'] == 'e6be8f2f3ce1e73fa1928bd407ef0ad751ac559b328a0a1da520f5f0b24fb7e1'
assert ref('evidence/build/manifest.json')['sha256'] == '8f366f6d11a95b7ab385b666b34954522064a008e1c57824908ca82d07f5936b'
preflight_path = 'Q/runtime99-controller-allowlist-v22/candidate-v1/preflight-raw-v1.json'
assert ref(preflight_path)['sha256'] == '23863b8947be25b10bfbd5f441dff84cf14e46e865b55201c0fe4fdf1b6fc83c'
preflight = json.loads((ROOT / preflight_path).read_bytes())
allocation = json.loads((ROOT / 'config/telemetry-allocation-contract-v2.json').read_bytes())
assert gate.preflight_runtime99_controller_successor(ROOT, allocation, preflight['staged_manifest_ref']) == preflight
parent_path = 'evidence/build/history/manifest.json.2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b.json'
parent_ref = ref(parent_path)
assert parent_ref['sha256'] == '2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b'
build = json.loads((ROOT / parent_path).read_bytes())
build.update(source_freeze_sha256=freeze_ref['sha256'], previous_build_manifest_sha256=parent_ref['sha256'],
             controller_transition={'authority_sha256': '335eef2895f713f0f1365522ac0fb59bb02d9397153b52c43d1ece43148a53bd',
                                    'parent_build_sha256': parent_ref['sha256']})
build_path = 'Q/runtime99-controller-allowlist-v22/postfreeze-build-candidate-v1.json'
create(ROOT / build_path, encode(build))
build_ref = ref(build_path)
candidate_path = gate.RUNTIME99_SOURCE_CANDIDATE_PATH
review_path = gate.RUNTIME99_SOURCE_REVIEW_PATH
old_candidate = (ROOT / candidate_path).read_bytes()
old_review = (ROOT / review_path).read_bytes()
assert sha(old_candidate) == 'e2abcca7eb30ec474e8463ac77c82def2cdf34d7b99d417f79c5c402fe92299c'
candidate = json.loads(old_candidate)
review = json.loads(old_review)
for name, raw in [('source-candidate-before-f69.json', old_candidate), ('source-review-before-f69.json', old_review)]:
    create(HERE / name, raw)
candidate.update(successor_freeze_ref=freeze_ref, successor_build_ref=build_ref,
                 source_patch_map=preflight['source_patch_map'], source_patch_paths=preflight['source_patch_paths'],
                 native_parent_proof_refs=preflight['prior_native_proof_refs'])
assert candidate['runtime_parent'] == preflight['runtime_parent']
for path, raw in [(candidate_path, encode(candidate))]:
    temporary = ROOT / (path + '.v22.tmp')
    create(temporary, raw)
    os.replace(temporary, ROOT / path)
review.update(candidate_ref=ref(candidate_path), successor_freeze_ref=freeze_ref, successor_build_ref=build_ref,
              source_patch_paths=preflight['source_patch_paths'], native_parent_proof_refs=preflight['prior_native_proof_refs'],
              reviewed_utc=datetime.now(timezone.utc).isoformat(),
              root_review_scope='Exact twelve-path runtime99 controller successor; installed three-file correction,807 Python tests and reviewed hosted native evidence passed public gate963b6f89803c4ca9980bc7e47467e786. Actual e6be freeze and native2731 three-field build candidate. No campaign admission, deployment or dispatch.')
assert review['campaign_admission'] is False and review['dispatch_authorized'] is False
temporary = ROOT / (review_path + '.v22.tmp')
create(temporary, encode(review))
os.replace(temporary, ROOT / review_path)
result = gate.verify(ROOT, allocation)
assert result['status'] == 'QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION'
assert result['campaign_admission'] is False and result['deployment_authorized'] is False
result_path = 'Q/runtime99-controller-allowlist-v22/strict-source-transition-result-v1.json'
create(ROOT / result_path, encode(result))
print(json.dumps({'status': result['status'], 'freeze': freeze_ref, 'build_candidate': build_ref,
                  'candidate': ref(candidate_path), 'review': ref(review_path), 'strict_result': ref(result_path)}))
