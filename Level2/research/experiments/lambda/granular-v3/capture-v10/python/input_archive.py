"""Preserve the actual frozen input bytes independently of mutable source paths."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import uuid
from actions import atomic_create_json, digest


def archive_inputs(root, config):
    root = Path(root); manifest_path = root / 'config/dataset-manifest.json'
    manifest = json.loads(manifest_path.read_text()); rows = []
    if shutil.disk_usage(root).free < manifest['total_bytes'] + 48 * 1024 ** 3:
        raise RuntimeError('LOCAL_INPUT_ARCHIVE_DISK_GUARD')
    for item in manifest['files']:
        source = Path(item['local_path']); destination = root / 'evidence/inputs/objects' / item['sha256']
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            if destination.stat().st_size != item['size_bytes'] or digest(destination) != item['sha256']:
                raise ValueError('EXISTING_INPUT_ARCHIVE_MISMATCH')
        else:
            temporary = destination.with_name('.copy-' + uuid.uuid4().hex)
            h = hashlib.sha256(); size = 0
            try:
                with source.open('rb') as src, temporary.open('xb') as dst:
                    for block in iter(lambda: src.read(1024 * 1024), b''):
                        dst.write(block); h.update(block); size += len(block)
                    dst.flush(); os.fsync(dst.fileno())
                if h.hexdigest() != item['sha256'] or size != item['size_bytes']:
                    raise ValueError('ACTUAL_INPUT_BYTES_DIFFER_FROM_FROZEN_MANIFEST')
                os.link(temporary, destination)
            finally:
                temporary.unlink(missing_ok=True)
        rows.append({'table': item['table'], 'scale_factor': item['scale_factor'],
            'path': str(destination.relative_to(root)), 'sha256': item['sha256'], 'bytes': item['size_bytes'],
            'source_local_path': str(source), 'bucket': config['aws']['bucket'],
            'key': config['aws']['input_prefix'] + '/' + item['s3_key'],
            'remote_verification': 'NOT_CLAIMED_BY_LOCAL_COPY; worker checks every downloaded object hash before query.'})
    index = root / 'evidence/inputs/index.json'
    atomic_create_json(index, {'schema_version': 3, 'status': 'ACTUAL_LOCAL_INPUT_BYTES_ARCHIVED',
        'manifest_sha256': digest(manifest_path), 'files': rows, 'total_bytes': sum(r['bytes'] for r in rows)})
    return {'status': 'ACTUAL_LOCAL_INPUT_BYTES_ARCHIVED', 'files': len(rows), 'bytes': sum(r['bytes'] for r in rows),
            'artifact_paths': [index, *[root / r['path'] for r in rows]]}


def verify_remote_inputs(root, config):
    """Record HEAD version identity; downloaded SHA validation remains the worker's gate."""
    root = Path(root)
    output = root / 'evidence/inputs/remote-heads.json'
    if output.exists():
        return verify_archived_remote_inputs(root, config)
    from controller import session_clients
    _, _, s3, _ = session_clients(config)
    manifest = json.loads((root / 'config/dataset-manifest.json').read_text()); rows = []
    for item in manifest['files']:
        key = config['aws']['input_prefix'] + '/' + item['s3_key']
        response = s3.head_object(Bucket=config['aws']['bucket'], Key=key)
        if response['ContentLength'] != item['size_bytes']:
            raise ValueError('REMOTE_INPUT_SIZE_MISMATCH')
        metadata_hash = response.get('Metadata', {}).get('sha256')
        if metadata_hash and metadata_hash != item['sha256']:
            raise ValueError('REMOTE_INPUT_SHA256_METADATA_MISMATCH')
        rows.append({'table': item['table'], 'scale_factor': item['scale_factor'],
            'bucket': config['aws']['bucket'], 'key': key, 'version_id': response.get('VersionId'),
            'expected_sha256': item['sha256'], 'metadata_sha256': metadata_hash,
            'raw_head': json.loads(json.dumps(response, default=lambda v: v.isoformat())),
            'limitation': 'HEAD verifies version/size/metadata; each worker download independently hashes actual bytes.'})
    output = root / 'evidence/inputs/remote-heads.json'; atomic_create_json(output, {'schema_version': 3, 'files': rows})
    return {'status': 'REMOTE_INPUT_HEAD_IDENTITIES_RECORDED', 'artifact_paths': [output]}


def verify_archived_remote_inputs(root, config):
    """Rebind unchanged, frozen locators; never present this as a fresh remote HEAD."""
    root = Path(root)
    manifest = json.loads((root / 'config/dataset-manifest.json').read_text())
    output = root / 'evidence/inputs/remote-heads.json'
    heads = json.loads(output.read_text())['files']
    expected = {(r['scale_factor'], r['table']): r for r in manifest['files']}
    if len(heads) != len(expected) or len({(r['scale_factor'], r['table']) for r in heads}) != len(heads):
        raise ValueError('ARCHIVED_HEAD_COVERAGE_MISMATCH')
    for row in heads:
        source = expected.get((row['scale_factor'], row['table']))
        raw = row.get('raw_head', {})
        if (not source or row.get('bucket') != config['aws']['bucket']
                or row.get('key') != config['aws']['input_prefix'] + '/' + source['s3_key']
                or row.get('expected_sha256') != source['sha256']
                or raw.get('ContentLength') != source['size_bytes']
                or row.get('version_id') != raw.get('VersionId')
                or source.get('version_id') is not None and row.get('version_id') != source['version_id']
                or row.get('metadata_sha256') not in (None, source['sha256'])
                or raw.get('Metadata', {}).get('sha256') != row.get('metadata_sha256')):
            raise ValueError('ARCHIVED_HEAD_IDENTITY_MISMATCH')
    return {'status': 'ARCHIVED_HEAD_LOCATORS_REVALIDATED_WITH_CURRENT_MANIFEST',
            'files': len(heads), 'head_archive_sha256': digest(output),
            'scope': 'Offline validation of prior raw HEAD identities; no fresh remote observation is claimed. Every worker download still verifies actual SHA-256.',
            'artifact_paths': [output]}
