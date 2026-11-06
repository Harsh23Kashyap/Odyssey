"""Bind the actual reviewed v22 inputs for read-only build rekey validation."""
import hashlib
import json
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

def ref(path):
    raw = (ROOT / path).read_bytes()
    return {'path': path, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}

bridge = 'evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1/'
v22 = 'Q/runtime99-controller-allowlist-v22/'
document = {'schema': 'runtime99-build-rekey-v3-input-ref-manifest-v1', 'schema_version': 1,
            'status': 'ROOT_REVIEWED_RUNTIME99_BUILD_REKEY_V3_INPUT_REFS', 'reviewed_by': 'root',
            'campaign_id': 'lambda-granular-v3-capture-r10',
            'baseline': {'canonical_build': ref('evidence/build/manifest.json'),
                         'source_closure': ref('Q/runtime99-source-delta-v1/composite-remote-closure-v5-candidate.json'),
                         'native_parent': ref('evidence/build/history/manifest.json.2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b.json')},
            'successor': {'source_freeze': ref('evidence/source/freeze.json'),
                          'source_candidate': ref(bridge + 'source-transition-candidate-v1.json'),
                          'source_review': ref(bridge + 'source-transition-root-review-v1.json'),
                          'strict_source_result': ref(v22 + 'strict-source-transition-result-v1.json'),
                          'build_candidate': ref(v22 + 'postfreeze-build-candidate-v1.json')}}
for flag in ('campaign_admission', 'deployment_authorized', 'dispatch_authorized', 'query_invoked', 'reserve_opened'):
    document[flag] = False
assert document['baseline']['canonical_build']['sha256'] == '8f366f6d11a95b7ab385b666b34954522064a008e1c57824908ca82d07f5936b'
assert document['successor']['build_candidate']['sha256'] == 'ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504'
assert document['successor']['strict_source_result']['sha256'] == '6d1a63d3cba1ab1c5f58d02798480ba1295831bbc5004b95fc1323ff0a8fa8fa'
path = HERE / 'root-reviewed-input-refs-v1.json'
with path.open('xb') as stream:
    stream.write((json.dumps(document, indent=2, sort_keys=True) + '\n').encode())
print(json.dumps(ref(str(path.relative_to(ROOT)))))
