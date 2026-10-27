"""Strict request binding for archived immutable Arrow output fixtures."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path

CATALOG_RELATIVE = 'config/output-fixture-catalog.json'
MANIFEST_RELATIVE = 'evidence/qualification/output-fixture-preparation-v1/actual-fixtures-r3/manifest.json'
ARCHIVE_STATUS = 'ARCHIVED_FULL_OBJECT_GET_VERIFIED'
FIXTURE_STATUS = 'FULL_OBJECT_GET_SHA256_MATCH'


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def _plain_file(root: Path, relative: str) -> Path:
    p = Path(relative)
    if p.is_absolute() or '..' in p.parts:
        raise ValueError('OUTPUT_FIXTURE_PATH_SCOPE')
    result = root
    for part in p.parts:
        result = result / part
        if result.is_symlink():
            raise ValueError('OUTPUT_FIXTURE_SYMLINK')
    if not result.is_file():
        raise ValueError('OUTPUT_FIXTURE_FILE_MISSING')
    if not result.resolve().is_relative_to(root.resolve()):
        raise ValueError('OUTPUT_FIXTURE_PATH_ESCAPE')
    return result


def descriptor_for(root, bucket, cell, sql_sha, data_sha, workload_sha, reference_sha):
    root = Path(root).resolve()
    catalog_path = _plain_file(root, CATALOG_RELATIVE)
    catalog_sha = sha256(catalog_path)
    catalog = json.loads(catalog_path.read_bytes())
    if (set(catalog) != {'schema_version', 'status', 'manifest_path', 'manifest_sha256', 'source_pins', 'fixtures'}
            or catalog.get('schema_version') != 1 or catalog.get('status') != ARCHIVE_STATUS):
        raise ValueError('OUTPUT_FIXTURE_ARCHIVE_NOT_READY')
    if catalog['manifest_path'] != MANIFEST_RELATIVE:
        raise ValueError('OUTPUT_FIXTURE_MANIFEST_PATH_MISMATCH')
    manifest_path = _plain_file(root, catalog['manifest_path'])
    if sha256(manifest_path) != catalog.get('manifest_sha256'):
        raise ValueError('OUTPUT_FIXTURE_MANIFEST_HASH_MISMATCH')
    manifest = json.loads(manifest_path.read_bytes())
    if manifest.get('schema_version') != 1 or manifest.get('status') != 'OFFLINE_FIXTURES_CREATED_AND_VERIFIED':
        raise ValueError('OUTPUT_FIXTURE_SOURCE_MANIFEST_STATUS')
    pins = catalog.get('source_pins', {})
    expected_pins = manifest.get('source_pins', {})
    if set(pins) != {'dataset_manifest_sha256', 'workload_catalog_sha256'}:
        raise ValueError('OUTPUT_FIXTURE_SOURCE_PINS_INVALID')
    if (pins.get('dataset_manifest_sha256') != expected_pins.get('dataset_manifest_sha256')
            or pins.get('workload_catalog_sha256') != expected_pins.get('workload_catalog_sha256')
            or pins['dataset_manifest_sha256'] != data_sha or pins['workload_catalog_sha256'] != workload_sha):
        raise ValueError('OUTPUT_FIXTURE_SOURCE_IDENTITY_MISMATCH')
    row_count = cell.get('row_count')
    fixture_id = f'W{row_count}'
    local = [f for f in manifest.get('fixtures', []) if f.get('identity') == fixture_id]
    archived = [f for f in catalog.get('fixtures', []) if f.get('identity') == fixture_id]
    if len(local) != 1 or len(archived) != 1:
        raise ValueError('OUTPUT_FIXTURE_IDENTITY_COVERAGE')
    fixture, archive = local[0], archived[0]
    if set(archive) != {'identity', 'row_count', 'format', 'artifact_bytes', 'artifact_sha256',
                        'schema', 'native_types', 'logical_digest', 'logical_digest_sha256', 'sql_sha256', 'reference_sha256',
                        'dataset_manifest_sha256', 'workload_catalog_sha256', 'bucket', 'key',
                        'version_id', 'archive_receipt_path', 'archive_receipt_sha256'}:
        raise ValueError('OUTPUT_FIXTURE_ARCHIVE_ENTRY_FIELDS')
    if (archive['bucket'] != bucket or not isinstance(archive['key'], str) or not archive['key']
            or '\x00' in archive['key'] or not isinstance(archive['version_id'], str)
            or not archive['version_id'] or archive['version_id'] == 'null'):
        raise ValueError('OUTPUT_FIXTURE_ARCHIVE_OBJECT_IDENTITY')
    if (archive['artifact_bytes'] != fixture.get('artifact_bytes') or archive['artifact_sha256'] != fixture.get('artifact_sha256')
            or archive['artifact_bytes'] <= 0 or archive['artifact_bytes'] > 64 * 1024 * 1024):
        raise ValueError('OUTPUT_FIXTURE_ARCHIVE_BYTES_OR_HASH')
    for key in ('row_count', 'format', 'artifact_bytes', 'artifact_sha256', 'schema', 'native_types', 'logical_digest',
                'logical_digest_sha256', 'sql_sha256', 'reference_sha256'):
        if archive[key] != fixture.get(key):
            raise ValueError('OUTPUT_FIXTURE_MANIFEST_ENTRY_MISMATCH:' + key)
    if (archive['dataset_manifest_sha256'] != data_sha
            or archive['workload_catalog_sha256'] != workload_sha):
        raise ValueError('OUTPUT_FIXTURE_SOURCE_IDENTITY_MISMATCH')
    receipt_path = _plain_file(root, archive['archive_receipt_path'])
    if sha256(receipt_path) != archive['archive_receipt_sha256']:
        raise ValueError('OUTPUT_FIXTURE_ARCHIVE_RECEIPT_HASH')
    receipt = json.loads(receipt_path.read_bytes())
    if (receipt.get('status') != FIXTURE_STATUS or receipt.get('bucket') != archive['bucket']
            or receipt.get('key') != archive['key'] or receipt.get('version_id') != archive['version_id']
            or receipt.get('bytes') != archive['artifact_bytes'] or receipt.get('sha256') != archive['artifact_sha256']):
        raise ValueError('OUTPUT_FIXTURE_ARCHIVE_RECEIPT_MISMATCH')
    if (fixture.get('sql_sha256') != sql_sha or fixture.get('reference_sha256') != reference_sha
            or fixture.get('row_count') != row_count or fixture.get('format') != 'arrow_ipc_file'):
        raise ValueError('OUTPUT_FIXTURE_SQL_REFERENCE_OR_CELL_MISMATCH')
    logical = fixture.get('logical_digest')
    if not isinstance(logical, dict) or logical.get('rows') != row_count or fixture.get('schema') != logical.get('schema'):
        raise ValueError('OUTPUT_FIXTURE_LOGICAL_SCHEMA_MISMATCH')
    encoded_digest = (json.dumps(logical, sort_keys=True, separators=(',', ':'), ensure_ascii=False) + '\n').encode()
    if hashlib.sha256(encoded_digest).hexdigest() != fixture.get('logical_digest_sha256'):
        raise ValueError('OUTPUT_FIXTURE_LOGICAL_DIGEST_HASH_MISMATCH')
    expected_schema = [
        {'name': 'l_orderkey', 'family': 'integer'},
        {'name': 'l_linenumber', 'family': 'integer'},
        {'name': 'l_quantity', 'family': 'decimal'},
        {'name': 'l_extendedprice', 'family': 'decimal'},
        {'name': 'l_shipdate', 'family': 'date'},
    ]
    if (fixture.get('schema') != expected_schema
            or fixture.get('native_types') != ['BIGINT', 'INTEGER', 'DECIMAL(15,2)', 'DECIMAL(15,2)', 'DATE']):
        raise ValueError('OUTPUT_FIXTURE_SCHEMA_ARITY')
    return {
        'schema_version': 1, 'fixture_id': fixture_id,
        'manifest_sha256': catalog['manifest_sha256'], 'catalog_sha256': catalog_sha,
        'bucket': archive['bucket'], 'key': archive['key'], 'version_id': archive['version_id'],
        'bytes': archive['artifact_bytes'], 'sha256': archive['artifact_sha256'], 'row_count': row_count,
        'schema': fixture['schema'], 'logical_digest': logical,
        'dataset_manifest_sha256': data_sha, 'workload_catalog_sha256': workload_sha,
        'reference_sha256': reference_sha, 'sql_sha256': sql_sha,
        'archive_receipt_sha256': archive['archive_receipt_sha256'],
    }
