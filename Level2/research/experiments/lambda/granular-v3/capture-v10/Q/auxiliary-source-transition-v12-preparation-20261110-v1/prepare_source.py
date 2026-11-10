"""Prepare isolated source candidates; never install source or issue authority."""
from pathlib import Path
import ast
import copy
import datetime
import difflib
import hashlib
import json
import re

OUT = Path(__file__).resolve().parent
CAP = OUT.parents[1]
V11 = 'Q/recorder-backpressure-review-20261109-v1/activation-v11'
FREEZE_SHA = 'b53adbfc06d7b44fa97d4477780b3cd346eaddecca44ec6c8fd9ed843ab6bbd5'
BUILD_SHA = 'ac9375302948882f61b84f4f32bfc9639458b0b9bf626f2a8a56d4f605e0228c'
PATHS = ('python/auxiliary_roles.py', 'python/current_native_qualification_transition.py',
         'python/runtime99_controller_bridge.py', 'python/readiness_cell_cap_extension.py',
         'tests/test_auxiliary_schema.py')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def put(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(raw)
    return {'path': str(path.relative_to(CAP)), 'bytes': len(raw), 'sha256': sha(raw)}


def assignment(text, name):
    found = [node for node in ast.parse(text).body if isinstance(node, ast.Assign)
             and any(isinstance(target, ast.Name) and target.id == name for target in node.targets)]
    if len(found) != 1:
        raise RuntimeError('ASSIGNMENT_NOT_UNIQUE:' + name)
    return found[0]


def replace_node(text, node, replacement):
    lines = text.splitlines(keepends=True)
    begin = sum(map(len, lines[:node.lineno - 1])) + node.col_offset
    end = sum(map(len, lines[:node.end_lineno - 1])) + node.end_col_offset
    return text[:begin] + replacement + text[end:]


def change_selector(text, name):
    node = assignment(text, name).value
    old = ast.get_source_segment(text, node)
    updated = old.replace('activation-v11', 'activation-v12').replace('-v11.json', '-v12.json')
    if updated == old:
        raise RuntimeError('SELECTOR_NOT_CHANGED:' + name)
    return replace_node(text, node, updated)


def normalized_gate(raw):
    normalized, count = re.subn(
        rb'(?m)^RUNTIME99_SOURCE_AUTHORITY_SHA256\s*=(?:None|"[0-9a-f]{64}")$',
        b'RUNTIME99_SOURCE_AUTHORITY_SHA256=None', raw)
    if count != 1:
        raise RuntimeError('AUTHORITY_LITERAL_NOT_UNIQUE')
    return sha(normalized)


def unchanged_except_assignments(before, after, permitted):
    old, new = ast.parse(before), ast.parse(after)
    for tree in (old, new):
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1:
                target = node.targets[0]
                if isinstance(target, ast.Name) and target.id in permitted:
                    node.value = ast.Constant(value='ALLOWED_CANDIDATE_ASSIGNMENT')
    if ast.dump(old) != ast.dump(new):
        raise RuntimeError('UNEXPECTED_SOURCE_AST_CHANGE')


freeze_raw = (CAP / 'evidence/source/freeze.json').read_bytes()
build_raw = (CAP / 'evidence/build/manifest.json').read_bytes()
if sha(freeze_raw) != FREEZE_SHA or sha(build_raw) != BUILD_SHA:
    raise RuntimeError('ACTIVE_CONTROLLER_PARENT_CHANGED')
freeze_rows = {row['path']: row for row in json.loads(freeze_raw)['artifacts']}
before = {}
for relative in PATHS:
    raw = (CAP / relative).read_bytes()
    if len(raw) != freeze_rows[relative]['bytes'] or sha(raw) != freeze_rows[relative]['sha256']:
        raise RuntimeError('INSTALLED_PREIMAGE_NOT_FROZEN:' + relative)
    before[relative] = raw
    put(OUT / 'preimages' / relative, raw)

v11_metadata = []
for relative in (
    'source-transition/source-contract-candidate-v11.json',
    'source-transition/source-transition-candidate-v11.json',
    'source-transition/source-transition-root-review-v11.json',
    'bridge/bridge-candidate-v11.json', 'bridge/bridge-root-review-v11.json',
    'bridge/bridge-activation-v11.json', 'cap/candidate-v11.json',
    'cap/root-review-v11.json', 'cap/activation-v11.json',
):
    path = CAP / V11 / relative
    raw = path.read_bytes()
    v11_metadata.append({'original_path': str(path.relative_to(CAP)),
                         'preserved_copy': put(OUT / 'v11-metadata-preimages' / relative, raw)})

after = dict(before)
candidate = CAP / 'Q/auxiliary-local-artifact-preflight-20261110-v1/candidate-v1/auxiliary_roles.py'
raw = candidate.read_bytes()
if sha(raw) != '2c99f4f0aca8b322bdda1fc0bca20484feccef5ff5a9c191eb4e8266a687d540':
    raise RuntimeError('AUXILIARY_CANDIDATE_CHANGED')
after['python/auxiliary_roles.py'] = raw
test = CAP / 'Q/auxiliary-tracked-test-merge-20261110-v1/tests/test_auxiliary_schema.py'
raw = test.read_bytes()
if sha(raw) != '0107fa39c0357fc743c4662b12f3cc8ebe48e3a4326524517b6522c22c9a0156':
    raise RuntimeError('COMBINED_TEST_CANDIDATE_CHANGED')
after['tests/test_auxiliary_schema.py'] = raw

selector_names = {
    'python/current_native_qualification_transition.py': (
        'RUNTIME99_SOURCE_CANDIDATE_PATH', 'RUNTIME99_SOURCE_REVIEW_PATH', 'RUNTIME99_SOURCE_CONTRACT_PATH'),
    'python/runtime99_controller_bridge.py': (
        'DIR', 'CANDIDATE_REL', 'REVIEW_REL', 'ACTIVATION_REL',
        'SOURCE_TRANSITION_CANDIDATE_REL', 'SOURCE_TRANSITION_REVIEW_REL'),
    'python/readiness_cell_cap_extension.py': (
        'TRI_CANDIDATE_REL', 'TRI_BOOTSTRAP_CANDIDATE_REL', 'TRI_REVIEW_REL',
        'TRI_ACTIVATION_REL', 'TRI_BRIDGE_DIR', 'TRI_BRIDGE_CANDIDATE_REL',
        'TRI_BRIDGE_REVIEW_REL', 'TRI_BRIDGE_ACTIVATION_REL'),
}
for relative, names in selector_names.items():
    text = before[relative].decode()
    for name in names:
        text = change_selector(text, name)
    after[relative] = text.encode()

bridge_raw = after['python/runtime99_controller_bridge.py']
relative = 'python/readiness_cell_cap_extension.py'
text = after[relative].decode()
mapping = assignment(text, 'TRI_EXPECTED_SOURCE_PINS').value
target = next(value for key, value in zip(mapping.keys, mapping.values)
              if isinstance(key, ast.Constant) and key.value == 'python/runtime99_controller_bridge.py')
text = replace_node(text, target, json.dumps({'bytes': len(bridge_raw), 'sha256': sha(bridge_raw)}, separators=(',', ':')))
after[relative] = text.encode()

relative = 'python/current_native_qualification_transition.py'
text = after[relative].decode()
authority = normalized_gate(text.encode())
text = replace_node(text, assignment(text, 'RUNTIME99_SOURCE_AUTHORITY_SHA256').value, json.dumps(authority))
after[relative] = text.encode()
if normalized_gate(after[relative]) != authority:
    raise RuntimeError('NORMALIZED_AUTHORITY_PIN_MISMATCH')

patch = []
for relative in PATHS:
    compile(after[relative], relative, 'exec')
    if relative in selector_names:
        allowed = set(selector_names[relative])
        allowed.add('RUNTIME99_SOURCE_AUTHORITY_SHA256' if 'current_native' in relative else 'TRI_EXPECTED_SOURCE_PINS' if 'cell_cap' in relative else '')
        unchanged_except_assignments(before[relative].decode(), after[relative].decode(), allowed)
    reference = put(OUT / 'staged' / relative, after[relative])
    patch.append({'path': relative, 'before': {'bytes': len(before[relative]), 'sha256': sha(before[relative])}, 'after': reference})
    put(OUT / 'diffs' / (relative + '.diff'), ''.join(difflib.unified_diff(
        before[relative].decode().splitlines(True), after[relative].decode().splitlines(True),
        fromfile='a/' + relative, tofile='b/' + relative)).encode())

for relative in PATHS:
    if (CAP / relative).read_bytes() != before[relative]:
        raise RuntimeError('LIVE_PREIMAGE_CHANGED_DURING_PREPARATION')
for row in v11_metadata:
    if sha((CAP / row['original_path']).read_bytes()) != row['preserved_copy']['sha256']:
        raise RuntimeError('V11_METADATA_CHANGED_DURING_PREPARATION')
result = {
    'schema_version': 1, 'campaign_id': 'lambda-granular-v3-capture-r10',
    'status': 'Q_ONLY_V12_SOURCE_CANDIDATES_PREPARED_NOT_INSTALLED_OR_ADMITTED',
    'finished_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'controller_parent_freeze_sha256': FREEZE_SHA, 'controller_parent_build_sha256': BUILD_SHA,
    'source_patch': patch, 'v11_metadata_preserved': v11_metadata,
    'normalized_authority_candidate_sha256': authority,
    'selector_names_changed': selector_names,
    'checks': {'syntax_compilation': True, 'selector_module_ast_changes_confined_to_named_assignments': True,
               'bridge_source_pin_matches_final_candidate': True, 'live_preimages_unchanged': True},
    'not_performed': ['installed source/test edits', 'ordinary verify-local', 'new freeze/build',
                      'review or activation issuance', 'canonical metadata promotion', 'cloud calls', 'dispatch', 'reserve access'],
    'remaining': ['Independent source review and focused selector/bootstrap checks',
                  'Finalize all installed source/test bytes after active action closes and pending guard passes',
                  'Ordinary references/verify-local/freeze/build, strict worker reuse, actual metadata reviews and admission'],
}
put(OUT / 'result.json', (json.dumps(result, indent=2, sort_keys=True) + '\n').encode())
print(json.dumps({'status': result['status'], 'source_paths': len(patch), 'v11_documents': len(v11_metadata)}))
