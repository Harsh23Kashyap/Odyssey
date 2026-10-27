"""Fail-closed static admission for actual auxiliary plans and exact row references.

This verifies types/identities before execution. It does not validate result values.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path
from actions import atomic_create_json, digest
from rust_debug import normalize_debug
from workloads import catalog as declared_catalog

CONTRACT = 'auxiliary-exact-schema-v1'
_DIGEST_FIELDS = ('sorted_row_hashes_sha256', 'sum_sha256_mod_2_256',
                  'second_sum_sha256_mod_2_256', 'ordered_sha256')


def native_type(tree):
    if tree[:2] == ('atom', 'identifier'):
        return tree[2]
    if tree[0] == 'call':
        return tree[1] + '(' + ','.join(t[2] if t[0] == 'atom' else native_type(t)
                                      for t in tree[2]) + ')'
    raise ValueError('UNSUPPORTED_DEBUG_DATA_TYPE')


def family(native):
    if native in ('Int8', 'Int16', 'Int32', 'Int64', 'UInt8', 'UInt16', 'UInt32', 'UInt64'):
        return 'integer'
    if native.startswith(('Decimal128(', 'Decimal256(')):
        return 'decimal'
    if native in ('Utf8', 'LargeUtf8', 'Utf8View'):
        return 'string'
    if native in ('Date32', 'Date64'):
        return 'date'
    if native in ('Float16', 'Float32', 'Float64'):
        return 'float'
    if native == 'Boolean':
        return 'boolean'
    return 'unsupported'


def schema_fields(text):
    tree = normalize_debug(text, expected_root='Schema')
    if tree[:2] != ('struct', 'Schema'):
        raise ValueError('EXPECTED_SCHEMA')
    values = dict(tree[2])['fields']
    if values[0] != 'list':
        raise ValueError('EXPECTED_SCHEMA_FIELDS')
    fields = []
    for field in values[1]:
        if field[:2] != ('struct', 'Field'):
            raise ValueError('EXPECTED_FIELD')
        parts = dict(field[2])
        name = json.loads(parts['name'][2])
        native = native_type(parts['data_type'])
        fields.append({'name': name, 'native_type': native, 'family': family(native)})
    return fields


def contained(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError('SNAPSHOT_PATH_OUTSIDE_CAMPAIGN')
    return path


def audit(root):
    root = Path(root).resolve()
    workload_path = root / 'config/workloads.json'
    data_path = root / 'config/dataset-manifest.json'
    catalog_path = root / 'config/auxiliary-preinvoke-catalog.json'
    workload = json.loads(workload_path.read_text())
    declared = dict(workload)
    declared.pop('catalog_sha256', None)
    if declared != declared_catalog():
        raise ValueError('WORKLOAD_CATALOG_DIFFERS_FROM_SOURCE')
    definitions = {c['cell_id']: c for c in workload['operator_cells'] + workload['output_cells']}
    templates = {t['template_id']: t for t in workload['operator_templates']}
    saved_catalog = json.loads(catalog_path.read_text())['cells']
    if len(definitions) != 124 or set(saved_catalog) != set(definitions):
        raise ValueError('EXACT_124_AUXILIARY_CELLS_REQUIRED')
    manifest = json.loads(data_path.read_text())
    data_sha, workload_sha = digest(data_path), digest(workload_path)
    rows, references = [], {}
    for cell_id, definition in sorted(definitions.items()):
        entry = saved_catalog[cell_id]
        result = {'cell_id': cell_id, 'errors': [], 'status': 'INCOMPATIBLE'}
        try:
            snapshot_path = contained(root, entry['snapshot']['path'])
            if digest(snapshot_path) != entry['snapshot']['sha256']:
                raise ValueError('SNAPSHOT_SHA_MISMATCH')
            snap = json.loads(snapshot_path.read_text())
            if snap.get('query_executed') is not False or snap.get('catalog_preinvoke') is not True:
                raise ValueError('METADATA_ONLY_PROVENANCE_REQUIRED')
            if snap.get('nodes') != entry['nodes']:
                raise ValueError('SNAPSHOT_NODES_MISMATCH')
            roots = [n for n in snap['nodes'] if not n['parent_ids']]
            if len(roots) != 1 or roots[0]['node_id'] != 0:
                raise ValueError('ONE_ROOT_NODE_REQUIRED')
            fields = schema_fields(roots[0]['schema'])
            result['fields'] = fields
            if len({f['name'] for f in fields}) != len(fields):
                result['errors'].append('DUPLICATE_ROOT_FIELD_NAMES')
            if any(f['family'] in ('float', 'unsupported') for f in fields):
                result['errors'].append('EXACT_CHECKER_UNSUPPORTED_TYPE')
            template = templates.get(definition.get('template_id'))
            sql = template['sql'] if template else definition['fixture_sql']
            sql_sha = hashlib.sha256(sql.encode()).hexdigest()
            ordered = template['result_policy'] == 'ordered' if template else True
            ref_name = (template['template_id'] + '-SF' + str(definition['scale_factor'])) if template else 'W' + str(definition['row_count'])
            ref_path = root / 'evidence/references/auxiliary' / (ref_name + '.json')
            ref = json.loads(ref_path.read_text())
            identities = entry['identities']
            if (identities.get('sql') != sql_sha or snap.get('sql_sha256') != sql_sha
                    or ref.get('sql_sha256') != sql_sha):
                result['errors'].append('SQL_IDENTITY_MISMATCH')
            if (identities.get('data') != data_sha or snap.get('manifest_sha256') != data_sha
                    or ref.get('input_manifest_sha256') != data_sha):
                result['errors'].append('DATA_MANIFEST_IDENTITY_MISMATCH')
            if identities.get('workloads') != workload_sha or snap.get('workload_catalog_sha256') != workload_sha:
                result['errors'].append('WORKLOAD_IDENTITY_MISMATCH')
            if (not re.fullmatch('[0-9a-f]{64}', identities.get('catalog_binary', ''))
                    or snap.get('catalog_binary_sha256') != identities.get('catalog_binary')):
                result['errors'].append('PLANNER_BINARY_IDENTITY_MISMATCH')
            if ref.get('identity') != ref_name or ref.get('scale_factor') != definition['scale_factor'] or ref.get('ordered') != ordered:
                result['errors'].append('REFERENCE_SCOPE_MISMATCH')
            if template is None:
                try:
                    from output_fixture_contract import descriptor_for
                    campaign = json.loads((root / 'config/campaign.json').read_bytes())
                    descriptor = descriptor_for(root, campaign['aws']['bucket'], definition,
                        sql_sha, data_sha, workload_sha, digest(ref_path))
                    result['output_fixture_archive'] = {
                        'fixture_id': descriptor['fixture_id'],
                        'manifest_sha256': descriptor['manifest_sha256'],
                        'catalog_sha256': descriptor['catalog_sha256'],
                        'bytes': descriptor['bytes'], 'sha256': descriptor['sha256'],
                        'version_id': descriptor['version_id'],
                        'archive_receipt_sha256': descriptor['archive_receipt_sha256'],
                    }
                except (ValueError, KeyError, TypeError, OSError) as error:
                    result['errors'].append('OUTPUT_FIXTURE_ARCHIVE_NOT_ADMISSIBLE:' + str(error))
            tables = template['tables'] if template else ['lineitem']
            expected_inputs = sorted((f['table'], f['sha256'], f['size_bytes']) for f in manifest['files']
                                     if f['scale_factor'] == definition['scale_factor'] and f['table'] in tables)
            ref_inputs = sorted((f['table'], f['sha256'], f['bytes']) for f in ref.get('inputs', []))
            if len(expected_inputs) != len(tables) or expected_inputs != ref_inputs:
                result['errors'].append('REFERENCE_INPUT_OBJECT_MISMATCH')
            oracle = ref.get('oracle', {})
            if oracle.get('engine') != 'DuckDB' or oracle.get('source') != 'actual_streamed_local_execution' or not oracle.get('version'):
                result['errors'].append('INDEPENDENT_EXECUTED_REFERENCE_REQUIRED')
            actual_schema = [{'name': f['name'], 'family': f['family']} for f in fields]
            expected = ref['digest']
            result['reference_schema'] = expected.get('schema')
            result['reference_native_types'] = ref.get('native_types')
            if expected.get('schema') != actual_schema:
                result['errors'].append('REFERENCE_SCHEMA_MISMATCH')
            if (expected.get('algorithm') != 'v3-typed-row-v1'
                    or type(expected.get('rows')) is not int or expected['rows'] < 0
                    or any(not re.fullmatch('[0-9a-f]{64}', expected.get(k, '')) for k in _DIGEST_FIELDS)):
                result['errors'].append('INCOMPLETE_REFERENCE_DIGEST')
            if definition.get('template_id') == 'T07' and re.search(r'\bFloat(?:16|32|64)\b', snap.get('logical_plan', '') + snap.get('physical_plan', '')):
                result['errors'].append('T07_INTERMEDIATE_FLOAT_ARITHMETIC')
            result['snapshot'] = entry['snapshot']
            result['reference'] = {'path': str(ref_path.relative_to(root)), 'sha256': digest(ref_path)}
            references[ref_name] = result['reference']
            result['status'] = 'STATIC_SCHEMA_COMPATIBLE' if not result['errors'] else 'INCOMPATIBLE'
        except (ValueError, KeyError, TypeError, OSError) as error:
            result['errors'].append(str(error))
        rows.append(result)
    failures = [r['cell_id'] for r in rows if r['status'] != 'STATIC_SCHEMA_COMPATIBLE']
    return {'contract': CONTRACT, 'status': 'STATIC_SCHEMA_COMPATIBLE' if not failures and len(references) == 31 else 'INCOMPATIBLE',
            'scope': 'static pre-execution type and identity checks; not result correctness or performance evidence',
            'query_execution_performed': False, 'cells_checked': len(rows), 'references_checked': len(references),
            'incompatible_cells': failures, 'catalog_sha256': digest(catalog_path), 'workloads_sha256': workload_sha,
            'input_manifest_sha256': data_sha, 'references': references, 'cells': rows}


def require_compatible(root, report_path=None):
    report = audit(root)
    if report_path:
        atomic_create_json(report_path, report)
    if report['status'] != 'STATIC_SCHEMA_COMPATIBLE':
        raise ValueError('AUXILIARY_SCHEMA_INCOMPATIBLE:' + ','.join(report['incompatible_cells']))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = require_compatible(args.root, args.output)
    print(json.dumps({k: result[k] for k in ('status', 'cells_checked', 'references_checked')}))


if __name__ == '__main__':
    main()
