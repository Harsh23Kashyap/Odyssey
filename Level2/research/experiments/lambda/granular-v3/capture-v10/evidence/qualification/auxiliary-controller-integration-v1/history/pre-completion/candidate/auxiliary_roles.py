"""Staged exact-T role contract; unchanged strict W selector is injected explicitly."""
import hashlib
import json
from pathlib import Path


def need(value, code):
    if not value:
        raise ValueError(code)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def bound(root, ref):
    need(isinstance(ref, dict) and set(ref) == {'path', 'sha256'}, 'T_REFERENCE_FIELDS')
    rel = Path(ref['path'])
    need(not rel.is_absolute() and '..' not in rel.parts and not any('reserve' in p or 'confirmation' in p for p in rel.parts), 'T_REFERENCE_SCOPE')
    current = Path(root)
    for part in rel.parts:
        current /= part
        need(not current.is_symlink(), 'T_REFERENCE_SYMLINK')
    need(current.is_file() and sha(current) == ref['sha256'], 'T_REFERENCE_CHANGED')
    return current


def load_t_role(root, manifest_ref, workloads, main_identity, output_role):
    """Validate separate T evidence, explicitly aliasing the strictly qualified W worker."""
    manifest_path = bound(root, manifest_ref)
    m = json.loads(manifest_path.read_bytes())
    need(m.get('schema_version') == 1 and m.get('status') == 'QUALIFIED_AUXILIARY_T_ROLE', 'T_ROLE_PENDING_OR_INVALID')
    need(m.get('main_identity') == main_identity, 'T_MAIN_IDENTITY_CHANGED')
    need(output_role is not None and output_role.get('role') == 'output', 'T_SHARED_WORKER_NOT_QUALIFIED')
    need(m.get('output_role_manifest_sha256') == output_role['manifest_sha256'], 'T_W_ALIAS_CHANGED')
    identity = {key: output_role['manifest'][key] for key in ('source_freeze_sha256', 'build_manifest_sha256', 'package_sha256', 'telemetry_layer_sha256')}
    need(m.get('shared_worker_identity') == identity, 'T_SHARED_NATIVE_IDENTITY_CHANGED')
    expected = {c['cell_id']: c for c in workloads['operator_cells']}
    templates = {t['template_id']: t for t in workloads['operator_templates']}
    need(len(expected) == 112 and set(c['memory_mb'] for c in expected.values()) == {1769, 10240}, 'T_FROZEN_SCOPE_CHANGED')
    need(m.get('scope') == {'kind': 'exact_operator_cells', 'cells': sorted(expected)}, 'T_SCOPE_CHANGED')
    need(set(output_role['functions']) == {1769, 10240}, 'T_SHARED_MEMORY_BINDING_CHANGED')
    need(m.get('workloads_sha256') == sha(Path(root) / 'config/workloads.json'), 'T_WORKLOADS_CHANGED')
    qualification = json.loads(bound(root, m['qualification']).read_bytes())
    need(qualification.get('status') == 'PASSED_LOCAL_AUXILIARY_PREQUALIFICATION', 'T_LOCAL_QUALIFICATION_REQUIRED')
    need(qualification.get('shared_worker_identity') == identity, 'T_QUALIFICATION_IDENTITY_CHANGED')
    need(qualification.get('claims') == {'bounded_digest_witness': True, 'local_t_fixture_witness': True, 'aws_t_tested': False, 'aws_w_tested': False}, 'T_QUALIFICATION_CLAIMS_INVALID')
    for ref in qualification.get('evidence', []):
        bound(root, ref)
    need(bool(qualification.get('evidence')), 'T_QUALIFICATION_EVIDENCE_REQUIRED')
    rows = m.get('cells', [])
    need(len(rows) == 112 and len({r['cell_id'] for r in rows}) == 112, 'T_CELL_COVERAGE_INVALID')
    by_id = {}
    for row in rows:
        cell = expected.get(row['cell_id'])
        need(cell is not None and row.get('cell') == cell, 'T_CELL_CHANGED')
        template = templates[cell['template_id']]
        need(row.get('template') == template and template['sink'] == 'streaming_validate', 'T_TEMPLATE_CHANGED')
        need(hashlib.sha256(template['sql'].encode()).hexdigest() == template['sql_sha256'], 'T_SQL_CHANGED')
        plan = json.loads(bound(root, row['preinvoke_plan']).read_bytes())
        reference = json.loads(bound(root, row['reference']).read_bytes())
        need(all(plan.get('cell', {}).get(k) == v for k, v in cell.items()) and plan['cell'].get('template') == template and plan.get('sql_sha256') == template['sql_sha256'] and plan.get('query_executed') is False, 'T_PLAN_BINDING_CHANGED')
        need(reference.get('identity') == cell['template_id'] and reference.get('scale_factor') == cell['scale_factor'] and reference.get('sql_sha256') == template['sql_sha256'] and isinstance(reference.get('digest'), dict), 'T_REFERENCE_BINDING_CHANGED')
        by_id[cell['cell_id']] = row
    return {'role': 'auxiliary_t', 'manifest_sha256': manifest_ref['sha256'], 'manifest': m, 'cells': by_id, 'functions': output_role['functions']}


def select_auxiliary_role(block, cell, workloads, main_by_memory, output_role, t_role, original_selector):
    """Nonaux invokes original selection unchanged; W keeps its strict fixture contract."""
    if block != 'auxiliary':
        return original_selector(cell, workloads, main_by_memory, None)
    expected = {c['cell_id']: c for c in workloads['operator_cells']}
    if cell.get('cell_id') not in expected:
        return original_selector(cell, workloads, main_by_memory, output_role)
    need(all(cell.get(k) == v for k, v in expected[cell['cell_id']].items()), 'T_REQUEST_CELL_CHANGED')
    need(t_role is not None and cell['cell_id'] in t_role['cells'], 'T_ROLE_NOT_QUALIFIED')
    deployment = t_role['functions'].get(cell['memory_mb'])
    need(deployment is not None, 'T_MEMORY_NOT_DEPLOYED')
    m = t_role['manifest']
    return {'role': 'auxiliary_t', 'deployment': deployment, 'package_sha256': m['shared_worker_identity']['package_sha256'], 'role_manifest_sha256': t_role['manifest_sha256'], 'source_freeze_sha256': m['shared_worker_identity']['source_freeze_sha256'], 'build_manifest_sha256': m['shared_worker_identity']['build_manifest_sha256'], 'cell_binding': t_role['cells'][cell['cell_id']], 'fixture': None}


T_MANIFEST = 'evidence/qualification/auxiliary-controller-integration-v1/auxiliary-t-role.json'

def load_auxiliary_roles(root, config, workloads, main_identity, main_by_memory, load_output_role, original_selector):
    # Always run the unchanged strict W loader; T is a separately pinned alias.
    output = load_output_role(root, config, Path('evidence/qualification/output-only-deployment-v2/output-role.json'), main_identity=main_identity)
    ref = {'path': T_MANIFEST, 'sha256': sha(Path(root) / T_MANIFEST)}
    t_role = load_t_role(root, ref, workloads, main_identity, output)
    return output, t_role

def role_bindings_for_order(order, workloads, main_by_memory, output, t_role, original_selector):
    return {cell['cell_id']: select_auxiliary_role('auxiliary', cell, workloads, main_by_memory, output, t_role, original_selector) for cell in order}
