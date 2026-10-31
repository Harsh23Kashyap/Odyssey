"""Finite root-reviewed epoch subject and effective-delta contract, no issuer."""
import hashlib
import importlib
import json
import sys
from pathlib import Path

REQUIRED_MODULES = {'campaign', 'controller', 'archive_auditor_session', 'archive',
                    'deployment_generation', 'platform_logs', 'calibration_epoch_admission',
                    'calibration_epoch_platform','calibration_epoch_runtime','calibration_epoch_reference_map'}
REQUIRED_SUBJECTS = {'python/archive.py', 'python/campaign.py', 'python/controller.py',
    'python/platform_logs.py', 'python/archive_auditor_session.py',
    'python/calibration_epoch_admission.py', 'python/calibration_epoch_platform.py',
    'python/calibration_epoch_binding.json', 'python/calibration_epoch_auditor_contract.json',
    'python/calibration_epoch_auditor_review.json','python/calibration_epoch_runtime.py',
    'python/calibration_epoch_reference_map.py','python/calibration_epoch_runtime_binding.json'}


def need(ok, code):
    if not ok:
        raise ValueError(code)


def regular(root, relative):
    root = Path(root).resolve()
    path = Path(relative)
    need(not path.is_absolute() and '..' not in path.parts and bool(path.parts), 'EPOCH_UNSAFE_PATH')
    need(not any('reserve' in p.lower() or 'confirmation' in p.lower() for p in path.parts), 'EPOCH_PROTECTED_PATH')
    current = root
    for part in path.parts:
        current /= part
        need(not current.is_symlink(), 'EPOCH_SOURCE_SYMLINK')
    need(current.is_file(), 'EPOCH_FILE_MISSING')
    return current


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def bound(root, reference):
    path = regular(root, reference['path'])
    need(type(reference.get('bytes')) is int and path.stat().st_size == reference['bytes']
         and sha(path) == reference.get('sha256'), 'EPOCH_REFERENCE_CHANGED')
    return path


def verify_plan(root, plan, *, require_promoted):
    need(plan.get('schema_version') == 1
         and plan.get('status') == 'ROOT_REVIEWED_EPOCH_CANONICAL_RENEWAL_PLAN', 'EPOCH_PLAN_SCOPE')
    tools=plan.get('tool_refs',{})
    need(set(tools)=={'prepare_epoch_renewal.py','issue_epoch_qualification.py','renewal_contract.py'}, 'EPOCH_TOOL_SET')
    for name, reference in tools.items():
        need(Path(reference['path']).name==name, 'EPOCH_TOOL_REFERENCE_NAME')
        bound(root,reference)
    rows = plan.get('source_files')
    need(isinstance(rows, list) and rows, 'EPOCH_SOURCE_SUBJECTS_MISSING')
    paths = [row['active_path'] for row in rows]
    need(len(paths) == len(set(paths)) and set(paths) == set(plan['exact_subject_paths'])
         and REQUIRED_SUBJECTS <= set(paths), 'EPOCH_EXACT_SUBJECT_SET')
    for row in rows:
        need(row['active_path'].startswith(('python/', 'tests/')), 'EPOCH_NATIVE_SUBJECT_FORBIDDEN')
        candidate = bound(root, {'path': row['candidate_path'], 'bytes': row['candidate_bytes'],
                                 'sha256': row['candidate_sha256']})
        if require_promoted:
            active = regular(root, row['active_path'])
            need(active.stat().st_size == candidate.stat().st_size and sha(active) == sha(candidate),
                 'EPOCH_PROMOTED_SUBJECT_CHANGED')
    actions = plan.get('installation_actions')
    need(isinstance(actions, list) and bool(actions), 'EPOCH_INSTALLATION_EVIDENCE_MISSING')
    for reference in actions:
        value = json.loads(bound(root, reference).read_bytes())
        need(value.get('schema_version') == 3 and value.get('status') == 'SUCCEEDED'
             and value.get('exit_code') == 0, 'EPOCH_INSTALLATION_NOT_SUCCESSFUL')
    modules = plan.get('active_module_sha256', {})
    need(REQUIRED_MODULES <= set(modules), 'EPOCH_MODULE_SET_INCOMPLETE')
    for name, expected in modules.items():
        need(name.isidentifier() and len(expected) == 64, 'EPOCH_MODULE_IDENTITY_INVALID')
        need(sha(regular(root, 'python/' + name + '.py')) == expected, 'EPOCH_MODULE_CHANGED')
    need(isinstance(plan.get('expected_effective_delta_sha256'), str)
         and len(plan['expected_effective_delta_sha256']) == 64, 'EPOCH_DELTA_PIN_MISSING')
    need(type(plan.get('expected_effective_delta_count')) is int
         and plan['expected_effective_delta_count'] > 0, 'EPOCH_DELTA_COUNT_MISSING')
    return plan


def load_active_modules(root, plan):
    root = Path(root).resolve()
    sys.path.insert(0, str(root / 'python'))
    result = {}
    for name, expected in plan['active_module_sha256'].items():
        path = regular(root, 'python/' + name + '.py')
        need(sha(path) == expected, 'EPOCH_ACTIVE_MODULE_CHANGED')
        module = importlib.import_module(name)
        need(Path(module.__file__).resolve() == path.resolve() and sha(path) == expected,
             'EPOCH_ACTIVE_MODULE_ORIGIN_CHANGED')
        result[name] = {'path': str(path.relative_to(root)), 'sha256': expected}
    return result


def verify_effective_delta(root, plan, compatibility):
    delta = compatibility.get('effective_controller_only_changed_paths')
    need(isinstance(delta, list) and delta == sorted(set(delta)), 'EPOCH_EFFECTIVE_DELTA_INVALID')
    raw = (json.dumps(delta, sort_keys=True, separators=(',', ':')) + '\n').encode()
    need(len(delta) == plan['expected_effective_delta_count']
         and hashlib.sha256(raw).hexdigest() == plan['expected_effective_delta_sha256'],
         'EPOCH_EFFECTIVE_DELTA_CHANGED')
    # The original receipt's declared legacy delta is not relabeled as this approval.
    metadata = compatibility.get('calibration_epoch_source_contract')
    need(isinstance(metadata, dict) and metadata.get('cloud_admission') is False,
         'EPOCH_SOURCE_CONTRACT_SCOPE')
    for key in ('contract_ref', 'review_pointer_ref', 'review_ref'):
        need(metadata.get(key) == plan['source_contract_references'][key], 'EPOCH_SOURCE_CONTRACT_BINDING')
        bound(root, metadata[key])
    return delta
