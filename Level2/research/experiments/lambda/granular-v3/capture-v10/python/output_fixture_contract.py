"""Strict request binding for archived immutable Arrow output fixtures."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path

CATALOG_RELATIVE = 'config/output-fixture-catalog.json'
MANIFEST_RELATIVE = 'evidence/qualification/output-fixture-preparation-v1/actual-fixtures-r3/manifest.json'
ARCHIVE_STATUS = 'ARCHIVED_FULL_OBJECT_GET_VERIFIED'
FIXTURE_STATUS = 'FULL_OBJECT_GET_SHA256_MATCH'
PUBLISHER_RELATIVE = 'evidence/qualification/fixture-archive-publisher-v2/publish_fixtures.py'
PUBLISHER_SHA256 = 'd1eb7f7d717d34be33d84b010004e9fea4d99035bb61922aedbc444cfe4f9069'


def _put_error_valid(receipt):
    outcome = receipt.get('conditional_put_outcome')
    error = receipt.get('put_error')
    if outcome == 'ACKNOWLEDGED':
        return error is None
    if outcome not in ('PREEXISTING_CONDITIONAL_CONFLICT', 'PUT_ACK_UNKNOWN_RECONCILED_BY_FULL_GET'):
        return False
    return (isinstance(error, dict) and set(error) == {'error_class', 'error_code', 'http_status'}
            and isinstance(error.get('error_class'), str) and bool(error['error_class'])
            and (error.get('error_code') is None or isinstance(error.get('error_code'), str))
            and (error.get('http_status') is None or
                 (type(error.get('http_status')) is int and 100 <= error['http_status'] <= 599)))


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


ARCHIVED_CATALOG_RELATIVE = 'evidence/qualification/output-only-deployment-v2/source-candidates/output-digest-windowed-r1/config/output-fixture-catalog.json'
ARCHIVED_CATALOG_SHA256 = 'a80844a2f4a4978a8c16933e04c3d31cedc23f7b85e1cbb29f52539b5dcf6c62'
ROLE_MANIFEST_RELATIVE = 'evidence/qualification/output-only-deployment-v2/output-role.json'

def archived_catalog_path(root, path, expected_sha):
    if path != ARCHIVED_CATALOG_RELATIVE or expected_sha != ARCHIVED_CATALOG_SHA256:
        raise ValueError('OUTPUT_FIXTURE_ARCHIVED_CATALOG_NOT_PINNED')
    result = _plain_file(Path(root), path)
    if sha256(result) != expected_sha:
        raise ValueError('OUTPUT_FIXTURE_ARCHIVED_CATALOG_CHANGED')
    return result

def catalog_for_role(root, role_manifest_sha256):
    manifest_path = _plain_file(Path(root), ROLE_MANIFEST_RELATIVE)
    if sha256(manifest_path) != role_manifest_sha256:
        raise ValueError('OUTPUT_FIXTURE_ROLE_MANIFEST_CHANGED')
    role = json.loads(manifest_path.read_bytes())
    if role.get('status') != 'QUALIFIED_OUTPUT_ONLY' or role.get('role') != 'output':
        raise ValueError('OUTPUT_FIXTURE_ROLE_NOT_QUALIFIED')
    return archived_catalog_path(root, role.get('fixture_catalog_path'), role.get('fixture_catalog_sha256'))

def archived_catalog_source_paths(root):
    root = Path(root)
    declared = False
    contract_path = root / 'python/calibration_epoch_auditor_contract.json'
    if contract_path.is_file() and not contract_path.is_symlink():
        try:
            contract = json.loads(contract_path.read_bytes())
        except json.JSONDecodeError:
            if (root / 'python/calibration_epoch_binding.json').exists():
                raise
        else:
            managed = contract.get('managed_source_hashes') if isinstance(contract, dict) else None
            if isinstance(managed, dict) and ARCHIVED_CATALOG_RELATIVE in managed:
                if (contract.get('kind') != 'CALIBRATION_EPOCH_FINITE_AUDITOR_SOURCE_CONTRACT'
                        or contract.get('schema_version') != 1
                        or managed[ARCHIVED_CATALOG_RELATIVE] != ARCHIVED_CATALOG_SHA256):
                    raise ValueError('OUTPUT_FIXTURE_DECLARED_CATALOG_IDENTITY')
                declared = True
    catalog = root / ARCHIVED_CATALOG_RELATIVE
    if declared or catalog.exists() or catalog.is_symlink():
        return [archived_catalog_path(root, ARCHIVED_CATALOG_RELATIVE, ARCHIVED_CATALOG_SHA256)]
    return []


def descriptor_for(root, bucket, cell, sql_sha, data_sha, workload_sha, reference_sha, *, role_manifest_sha256=None):
    root = Path(root).resolve()
    catalog_path = (catalog_for_role(root, role_manifest_sha256) if role_manifest_sha256 is not None
                    else _plain_file(root, CATALOG_RELATIVE))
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
                        'version_id', 'storage_identity_mode', 'version_state', 'etag', 'archive_receipt_path', 'archive_receipt_sha256'}:
        raise ValueError('OUTPUT_FIXTURE_ARCHIVE_ENTRY_FIELDS')
    mode, state, version, etag = (archive['storage_identity_mode'], archive['version_state'],
                                  archive['version_id'], archive['etag'])
    valid_versioned = (mode == 'VERSION_PINNED' and state == 'VERSIONED'
                       and isinstance(version, str) and bool(version) and version != 'null')
    valid_unversioned = (mode == 'UNVERSIONED_CONTENT_ADDRESSED'
                         and ((state == 'UNVERSIONED' and version is None)
                              or (state == 'NULL_VERSION' and version == 'null')))
    if (archive['bucket'] != bucket or not isinstance(archive['key'], str) or not archive['key']
            or '\x00' in archive['key'] or not (valid_versioned or valid_unversioned)
            or not isinstance(etag, str) or not etag):
        raise ValueError('OUTPUT_FIXTURE_ARCHIVE_OBJECT_IDENTITY')
    campaign = json.loads((root / 'config/campaign.json').read_bytes())
    expected_content_key = campaign['aws']['artifact_prefix'].rstrip('/') + '/output-fixtures/sha256/' + fixture['artifact_sha256']
    if archive['key'] != expected_content_key:
        raise ValueError('OUTPUT_FIXTURE_CONTENT_ADDRESS_KEY_MISMATCH')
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
    publisher_path = _plain_file(root, PUBLISHER_RELATIVE)
    if sha256(publisher_path) != PUBLISHER_SHA256:
        raise ValueError('OUTPUT_FIXTURE_PUBLISHER_IDENTITY_MISMATCH')
    expected_mutation_limit = (None if mode == 'VERSION_PINNED' else
        'Replacement remains technically possible; every fetch requires IfMatch and complete byte SHA256/length validation.')
    if (receipt.get('status') != FIXTURE_STATUS or receipt.get('bucket') != archive['bucket']
            or receipt.get('key') != archive['key'] or receipt.get('version_id') != archive['version_id']
            or receipt.get('storage_identity_mode') != mode or receipt.get('version_state') != state
            or receipt.get('etag') != etag or receipt.get('http_status') != 200
            or receipt.get('complete_get') is not True or receipt.get('publication_precondition') != 'IfNoneMatch:*'
            or receipt.get('conditional_put_outcome') not in ('ACKNOWLEDGED','PREEXISTING_CONDITIONAL_CONFLICT','PUT_ACK_UNKNOWN_RECONCILED_BY_FULL_GET')
            or not _put_error_valid(receipt)
            or receipt.get('manifest_sha256') != catalog['manifest_sha256']
            or receipt.get('publisher_sha256') != sha256(publisher_path)
            or receipt.get('configuration_sha256') != sha256(_plain_file(root, 'config/campaign.json'))
            or receipt.get('mutation_limit') != expected_mutation_limit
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
        'storage_identity_mode': mode, 'version_state': state, 'etag': etag,
        'bytes': archive['artifact_bytes'], 'sha256': archive['artifact_sha256'], 'row_count': row_count,
        'schema': fixture['schema'], 'logical_digest': logical,
        'dataset_manifest_sha256': data_sha, 'workload_catalog_sha256': workload_sha,
        'reference_sha256': reference_sha, 'sql_sha256': sql_sha,
        'logical_digest_sha256': fixture['logical_digest_sha256'],
        'archive_receipt_sha256': archive['archive_receipt_sha256'],
    }
