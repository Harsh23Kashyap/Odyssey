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
    need(isinstance(ref, dict) and set(ref) in ({'path', 'sha256'}, {'path', 'sha256', 'bytes'}), 'T_REFERENCE_FIELDS')
    if 'bytes' in ref:
        need(type(ref['bytes']) is int and ref['bytes'] >= 0, 'T_REFERENCE_SIZE_INVALID')
    rel = Path(ref['path'])
    need(not rel.is_absolute() and '..' not in rel.parts and not any('reserve' in p or 'confirmation' in p for p in rel.parts), 'T_REFERENCE_SCOPE')
    current = Path(root)
    for part in rel.parts:
        current /= part
        need(not current.is_symlink(), 'T_REFERENCE_SYMLINK')
    need(current.is_file() and sha(current) == ref['sha256'], 'T_REFERENCE_CHANGED')
    if 'bytes' in ref:
        need(current.stat().st_size == ref['bytes'], 'T_REFERENCE_SIZE_CHANGED')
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
    expected_claims = {'bounded_digest_witness': True, 'local_t_fixture_witness': True,
                       'aws_t_tested': False, 'aws_w_tested': False}
    if 'current_w_t01_bootstrap_chain' in qualification:
        expected_claims['current_w_t01_bootstrap_witness'] = True
    need(qualification.get('claims') == expected_claims, 'T_QUALIFICATION_CLAIMS_INVALID')
    import t_witness
    need(Path(t_witness.__file__).resolve()==Path(__file__).with_name("t_witness.py").resolve(), "T_WITNESS_MODULE_ORIGIN_CHANGED")
    witness_refs = t_witness.validate(root, qualification, identity, bound)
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
        need(reference.get('identity') == f"{cell['template_id']}-SF{cell['scale_factor']}" and reference.get('scale_factor') == cell['scale_factor'] and reference.get('sql_sha256') == template['sql_sha256'] and isinstance(reference.get('digest'), dict), 'T_REFERENCE_BINDING_CHANGED')
        by_id[cell['cell_id']] = row
    return {'role': 'auxiliary_t', 'manifest_sha256': manifest_ref['sha256'], 'manifest': m, 'cells': by_id, 'functions': output_role['functions'], 'witness_refs': witness_refs}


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
    ref = require_t_gate_binding(root)
    t_role = load_t_role(root, ref, workloads, main_identity, output)
    return output, t_role

def role_bindings_for_order(order, workloads, main_by_memory, output, t_role, original_selector):
    return {cell['cell_id']: select_auxiliary_role('auxiliary', cell, workloads, main_by_memory, output, t_role, original_selector) for cell in order}


def require_t_gate_binding(root):
    from campaign import require_gate
    gate = require_gate(root, 'qualification')
    receipt = json.loads(bound(root, {'path': gate['receipt_path'], 'sha256': gate['receipt_sha256']}).read_bytes())
    need(receipt.get('status') == 'SUCCEEDED', 'T_GATE_NOT_SUCCESSFUL')
    refs = [r for r in receipt.get('inputs', []) + receipt.get('outputs', []) if r.get('path') == T_MANIFEST]
    need(len(refs) == 1, 'T_MANIFEST_GATE_BINDING_REQUIRED')
    ref = {'path': T_MANIFEST, 'sha256': refs[0]['sha256']}
    bound(root, ref)
    return ref


def t_witness_artifact_refs(qualification):
    """Return explicit old and current T witness refs for the qualification action."""
    legacy = qualification.get('local_t_witness_chain')
    need(isinstance(legacy, dict) and legacy, 'T_LEGACY_WITNESS_CHAIN_REQUIRED')
    current = qualification.get('current_w_t01_bootstrap_chain')
    need(isinstance(current, dict) and current, 'CURRENT_W_T01_CHAIN_REQUIRED')
    audit = qualification.get('current_w_t01_raw_audit')
    need(audit == {'path': 'Q/current-t01-bootstrap-witness-v7-raw-audit-v1/root-execution-v4/proof-v1.json',
                   'bytes': 31094,
                   'sha256': '5e1bd9894dae32f5ece5ee48d61c985fc0741c83f9d68604750e2f4d172b1b69'},
         'CURRENT_W_T01_RAW_AUDIT_REF_REQUIRED')
    rows = list(legacy.values())
    rows.extend(current.values())
    rows.append(audit)
    out = {}
    for ref in rows:
        need(isinstance(ref, dict) and {'path', 'sha256'} <= set(ref), 'T_WITNESS_REFERENCE_FIELDS')
        path, sha = ref['path'], ref['sha256']
        need(isinstance(path, str) and isinstance(sha, str) and len(sha) == 64,
             'T_WITNESS_REFERENCE_INVALID')
        previous = out.get(path)
        need(previous is None or previous['sha256'] == sha, 'T_WITNESS_REFERENCE_CONFLICT')
        out[path] = {'path': path, 'sha256': sha}
    return [out[path] for path in sorted(out)]


def qualification_artifacts(root, config, manifest_path):
    need(str(manifest_path) == T_MANIFEST, 'T_QUALIFICATION_MANIFEST_PATH')
    from deployment_generation import resolve_generation, load_generation_index
    from controller import build_artifact_path, resolve_operation_generation, platform_capture_mode
    from worker_roles import load_output_role, select_worker_role
    worker = build_artifact_path(root, 'worker_package_path', 'worker.zip')
    layer = None if platform_capture_mode(config) in ('cloudwatch_only', 'telemetry_api_internal') else build_artifact_path(root, 'telemetry_layer_path', 'telemetry-layer.zip')
    generation, _ = resolve_operation_generation(root, config, worker, layer, purpose='auxiliary')
    index = load_generation_index(generation, config)
    identity = {'source_freeze_sha256': generation.source_freeze_sha256, 'build_manifest_sha256': generation.build_manifest_sha256, 'worker_package_sha256': generation.worker_package_sha256, 'telemetry_layer_sha256': generation.telemetry_layer_sha256, 'telemetry_layer_arn': (index.get('telemetry_layer') or {}).get('arn')}
    workloads = json.loads((Path(root) / 'config/workloads.json').read_bytes())
    output = load_output_role(root, config, Path('evidence/qualification/output-only-deployment-v2/output-role.json'), main_identity=identity)
    ref = {'path': T_MANIFEST, 'sha256': sha(Path(root) / T_MANIFEST)}
    role = load_t_role(root, ref, workloads, identity, output)
    refs = [ref, role['manifest']['qualification']]
    for row in role['cells'].values():
        refs += [row['preinvoke_plan'], row['reference']]
    qualification = json.loads(bound(root, role['manifest']['qualification']).read_bytes())
    refs += qualification['evidence']
    refs += t_witness_artifact_refs(qualification)
    refs += role['witness_refs']
    # The ordinary qualification action must retain the W authority which T aliases.
    # Validation by the loader does not itself add these bytes to action outputs.
    manifest = output['manifest']
    refs.append({'path': 'evidence/qualification/output-only-deployment-v2/output-role.json',
                 'sha256': output['manifest_sha256']})
    for stem in ('package', 'catalog', 'fixture_catalog', 'index',
                 'qualification_receipt', 'source_freeze', 'build_manifest', 'build_recipe'):
        refs.append({'path': manifest[stem + '_path'], 'sha256': manifest[stem + '_sha256']})
    fixture_catalog = json.loads(bound(root, {'path': manifest['fixture_catalog_path'],
        'sha256': manifest['fixture_catalog_sha256']}).read_bytes())
    refs.append({'path': fixture_catalog['manifest_path'], 'sha256': fixture_catalog['manifest_sha256']})
    for fixture in fixture_catalog['fixtures']:
        refs.append({'path': fixture['archive_receipt_path'], 'sha256': fixture['archive_receipt_sha256']})
    w_qualification = json.loads(bound(root, {'path': manifest['qualification_receipt_path'],
        'sha256': manifest['qualification_receipt_sha256']}).read_bytes())
    # The current receipt has no evidence list. A declared list is explicit refs,
    # never a request to follow arbitrary nested strings or hash-only metadata.
    evidence = w_qualification.get('evidence', [])
    need(isinstance(evidence, list), 'W_QUALIFICATION_EVIDENCE_INVALID')
    refs += evidence
    by_path = {}
    for reference in refs:
        need(isinstance(reference, dict) and set(reference) in ({'path', 'sha256'}, {'path', 'sha256', 'bytes'}), 'T_REFERENCE_FIELDS')
        key = Path(reference['path']).as_posix()
        previous = by_path.get(key)
        need(previous is None or previous['sha256'] == reference['sha256'],
             'QUALIFICATION_REFERENCE_HASH_CONFLICT')
        path = bound(root, reference)
        by_path[key] = {'path': path, 'sha256': reference['sha256']}
    return sorted(item['path'] for item in by_path.values())
