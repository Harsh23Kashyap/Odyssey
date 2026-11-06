"""Bind root's reviewed source-package inputs and retained execution history."""
import hashlib
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
builder_path = HERE / 'prepare_runtime99_source_delta_v6_candidate.py'
assert hashlib.sha256(builder_path.read_bytes()).hexdigest() == '6a5598e628198f4b73db5e998b7608b33f6f7aea19152f18650a2c37006d057d'
spec = importlib.util.spec_from_file_location('root_reviewed_source_builder_v6', builder_path)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
proposal_path = HERE / 'package-v5-inputs/input-manifest-proposal-v1.json'
raw = proposal_path.read_bytes()
assert hashlib.sha256(raw).hexdigest() == '34f1c048242397f6c77482121e07a1208a351a2a7f6de1250590bb95ce432aeb'
value = json.loads(raw)
assert value['status'] == 'V5_SOURCE_DELTA_INPUTS_PREPARED_PENDING_ROOT_REVIEW'
for key, ref in value.items():
    if key.endswith('_ref'):
        builder.checked_ref(ref, key)
for index, row in enumerate(value['evidence_refs']):
    builder.checked_ref(row['ref'], 'proposal-evidence-' + str(index))

def ref(path):
    body = builder.read_rel(path)
    return {'path': path, 'bytes': len(body), 'sha256': hashlib.sha256(body).hexdigest()}

extra = [
    ('publication_recipe_body', 'publisher-focused-test.py', 'Q/runtime99-native-build-rekey-v3/test_publisher_v3_predecessor.py'),
    ('source_package_recipe_body', 'package-builder-v6.py', str(builder_path.relative_to(ROOT))),
    ('source_issuance_beforeimage', 'source-candidate-before-f69.json', 'Q/runtime99-controller-allowlist-v22/source-candidate-before-f69.json'),
    ('source_issuance_beforeimage', 'source-review-before-f69.json', 'Q/runtime99-controller-allowlist-v22/source-review-before-f69.json'),
]
for filename in ('started.json', 'terminal.json', 'command-started.json', 'command-exit.json', 'command.stdout.log', 'command.stderr.log'):
    extra.append(('publication_review_execution', 'publication-review-' + filename,
                  'evidence/actions/e9d6308757b0494890f8b7e14462cdd3/' + filename))
for kind, name, path in extra:
    value['evidence_refs'].append({'kind': kind, 'archive_member': 'proofs/v22/additional/' + name, 'ref': ref(path)})
value.update(status='ROOT_REVIEWED_RUNTIME99_SOURCE_DELTA_V5_INPUTS', reviewed_by='root',
             reviewed_utc=datetime.now(timezone.utc).isoformat(),
             builder_ref=ref(str(builder_path.relative_to(ROOT))),
             proposal_ref=ref(str(proposal_path.relative_to(ROOT))),
             review_scope='Root read complete V5 builder and exact V6 correction, every proposed reference, actual publication and source bindings. Preserve history, test logs and recipe bytes. Local bounded archive preparation only; no network, deployment, dispatch or scientific admission.')
path = HERE / 'package-v5-inputs/root-reviewed-input-manifest-v1.json'
with path.open('x') as stream:
    json.dump(value, stream, indent=2, sort_keys=True)
    stream.write('\n')
print(json.dumps({'input_manifest_ref': ref(str(path.relative_to(ROOT))), 'evidence_refs': len(value['evidence_refs'])}))
