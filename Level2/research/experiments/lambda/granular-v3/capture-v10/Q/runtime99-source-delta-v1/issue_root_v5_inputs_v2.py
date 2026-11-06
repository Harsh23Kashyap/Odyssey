"""Renew root's package review to include its complete input bytes and recipe."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
old_path = HERE / 'package-v5-inputs/root-reviewed-input-manifest-v1.json'
old = old_path.read_bytes()
assert hashlib.sha256(old).hexdigest() == 'cadfe47b3dcefaa26b95186352dd4c1aa51a58f96aab18781e179c2176223209'
value = json.loads(old)

def ref(path):
    relative = Path(path).relative_to(ROOT).as_posix()
    assert not ({'reserve', 'sealed', 'sealed-reserve'} & set(Path(relative).parts))
    assert not Path(path).is_symlink()
    raw = Path(path).read_bytes()
    return {'path': relative, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}

builder = HERE / 'prepare_runtime99_source_delta_v7_candidate.py'
builder_ref = ref(builder)
assert builder_ref['sha256'] == '5ed108c240a4e3474a55b1c2fd5a0dcb0bbc6cc06b8a3316baa8693c69ac8bde'
value['builder_ref'] = builder_ref
value['previous_reviewed_input_ref'] = ref(old_path)
for name, path in [('builder-v7.py', builder), ('input-proposal.json', HERE / 'package-v5-inputs/input-manifest-proposal-v1.json'),
                   ('root-input-v1.json', old_path), ('root-input-issuer-v1.py', HERE / 'issue_root_v5_inputs_v1.py'),
                   ('root-input-issuer-v2.py', Path(__file__).resolve())]:
    value['evidence_refs'].append({'kind': 'source_package_recipe_body',
                                   'archive_member': 'proofs/v22/package-review/' + name, 'ref': ref(path)})
value.update(reviewed_utc=datetime.now(timezone.utc).isoformat(),
             review_scope='Same reviewed source/build/history inputs. Root inspected exact two-line V6-to-V7 addition embedding the complete input manifest. Preserve both builder versions and review input/issuer bytes. Local archive preparation only; no network or campaign admission.')
assert value['campaign_admission'] is False and value['deployment_authorized'] is False
path = HERE / 'package-v5-inputs/root-reviewed-input-manifest-v2.json'
with path.open('x') as stream:
    json.dump(value, stream, indent=2, sort_keys=True)
    stream.write('\n')
print(json.dumps({'input_manifest_ref': ref(path), 'evidence_refs': len(value['evidence_refs'])}))
