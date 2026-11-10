"""Focused in-memory selector check; authority reads are replaced before invocation."""
import hashlib
import importlib.util
import json
from pathlib import Path
import re

CAP = Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10')
Q = CAP / 'Q/auxiliary-source-transition-v12-preparation-20261110-v1'
STAGED = Q / 'staged/python'
EXPECTED_BRIDGE_SHA = 'd05e51c8ff08755f54815fc30ba165ce963e72740f84ecd7b49af0342747ea86'
EXPECTED_NORMALIZED_GATE_SHA = '20d1b91f9e1ea49425f41320f87da777d5d0a2122f5def08ff0609ceefd4248c'

spec = importlib.util.spec_from_file_location('staged_readiness_cell_cap_extension_probe', STAGED / 'readiness_cell_cap_extension.py')
if spec is None or spec.loader is None:
    raise RuntimeError('STAGED_CAP_IMPORT_SPEC_MISSING')
cap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cap)

class StopAtRead(Exception):
    def __init__(self, path):
        self.path = path

cases = [
    ('bootstrap_present_no_review_or_activation', False, False, True, cap.TRI_BOOTSTRAP_CANDIDATE_REL),
    ('bootstrap_absent_no_review_or_activation', False, False, False, cap.TRI_CANDIDATE_REL),
    ('review_present', True, False, True, cap.TRI_CANDIDATE_REL),
    ('activation_present', False, True, True, cap.TRI_CANDIDATE_REL),
]
results = []
for label, review, activation, bootstrap, expected in cases:
    calls = {'present': [], 'read': []}
    def present(root, rel):
        calls['present'].append(rel)
        return {cap.TRI_REVIEW_REL: review,
                cap.TRI_ACTIVATION_REL: activation,
                cap.TRI_BOOTSTRAP_CANDIDATE_REL: bootstrap}.get(rel, False)
    def read(root, rel, limit=256*1024):
        calls['read'].append({'path': rel, 'limit': limit})
        raise StopAtRead(rel)
    cap._present = present
    cap._read = read
    try:
        cap._tri_validate_candidate(object(), {})
    except StopAtRead as stopped:
        actual = stopped.path
    else:
        raise RuntimeError('EXPECTED_SENTINEL_STOP:' + label)
    if actual != expected or len(calls['read']) != 1:
        raise RuntimeError('BOOTSTRAP_SELECTION_MISMATCH:' + label + ':' + repr(calls))
    results.append({'case': label, 'expected_path': expected, 'observed_path': actual,
                    'present_calls': calls['present'], 'read_calls': calls['read'], 'passed': True})

bridge_raw = (STAGED / 'runtime99_controller_bridge.py').read_bytes()
cap_source = (STAGED / 'readiness_cell_cap_extension.py').read_bytes()
if hashlib.sha256(bridge_raw).hexdigest() != EXPECTED_BRIDGE_SHA:
    raise RuntimeError('STAGED_BRIDGE_PIN_MISMATCH')
bridge_pin = cap.TRI_EXPECTED_SOURCE_PINS['python/runtime99_controller_bridge.py']
if bridge_pin != {'bytes': len(bridge_raw), 'sha256': hashlib.sha256(bridge_raw).hexdigest()}:
    raise RuntimeError('CAP_BRIDGE_SOURCE_PIN_MISMATCH')

source = (STAGED / 'current_native_qualification_transition.py').read_bytes()
source_sha = lambda raw: hashlib.sha256(raw).hexdigest()
namespace = {'re': re, 'need': lambda ok, code: (_ for _ in ()).throw(ValueError(code)) if not ok else None, 'sha': source_sha}
import ast
parsed = ast.parse(source)
fn = next(node for node in parsed.body if isinstance(node, ast.FunctionDef) and node.name == 'normalized_runtime99_gate_sha256')
exec(compile(ast.Module(body=[fn], type_ignores=[]), 'staged-current-native-normalizer', 'exec'), namespace)
normalized_actual = namespace['normalized_runtime99_gate_sha256'](source)
if normalized_actual != EXPECTED_NORMALIZED_GATE_SHA:
    raise RuntimeError('NORMALIZED_GATE_PIN_MISMATCH:' + normalized_actual)

result = {
    'status': 'PASS_STAGED_BOOTSTRAP_SELECTOR_AND_SOURCE_PIN_CHECKS',
    'cases': results,
    'bridge': {'staged_sha256': hashlib.sha256(bridge_raw).hexdigest(), 'bytes': len(bridge_raw),
               'cap_expected_pin': bridge_pin, 'matches': True},
    'normalized_gate': {'actual_staged_method_sha256': normalized_actual,
                        'result_expected_sha256': EXPECTED_NORMALIZED_GATE_SHA, 'matches': True},
    'authority_reads': 'Only _read was invoked after replacing it with a sentinel; no underlying file access occurred. _present was also stubbed.',
}
(Q / 'bootstrap-selection-result.json').write_text(json.dumps(result, sort_keys=True, indent=2) + '\n')
print(json.dumps(result, sort_keys=True, indent=2))
