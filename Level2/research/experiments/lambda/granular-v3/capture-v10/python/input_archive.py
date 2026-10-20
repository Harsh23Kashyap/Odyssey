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


def verify_remote_inputs_full(root, config, s3=None):
    """Freshly stream every frozen input object and bind its full SHA-256 identity."""
    from remote_archive import verify_remote_reference
    from controller import session_clients
    from archive import contained
    root = Path(root).resolve()
    manifest_path = root / 'config/dataset-manifest.json'
    manifest = json.loads(manifest_path.read_text())
    output = contained(root, 'evidence/inputs/remote-full.json')
    if output.exists():
        return verify_archived_remote_inputs_full(root, config)
    if s3 is None:
        _, _, s3, _ = session_clients(config)
    rows = []
    manifest_sha = digest(manifest_path)
    for item in manifest['files']:
        key = config['aws']['input_prefix'] + '/' + item['s3_key']
        progress_key = hashlib.sha256(f"{item['scale_factor']}\0{item['table']}\0{item['sha256']}".encode()).hexdigest()
        receipt_path = contained(root, 'evidence/inputs/full-reads/' + progress_key + '/verified.json')
        if receipt_path.is_file() and not receipt_path.is_symlink():
            prior = json.loads(receipt_path.read_text())
            expected_identity = (item['scale_factor'], item['table'], config['aws']['bucket'], key,
                item['sha256'], item['size_bytes'], manifest_sha)
            actual_identity = (prior.get('scale_factor'), prior.get('table'), prior.get('bucket'), prior.get('key'),
                prior.get('expected_sha256'), prior.get('bytes'), prior.get('manifest_sha256'))
            expected_version_state = ('VERSIONED' if prior.get('version_id') not in (None, 'null') else
                ('NULL_VERSION' if prior.get('version_id') == 'null' else 'UNVERSIONED'))
            if (actual_identity != expected_identity or prior.get('verification') != 'DOWNLOADED_FULL_OBJECT_SHA256'
                    or prior.get('version_state') != expected_version_state
                    or prior.get('metadata_sha256') not in (None, item['sha256'])):
                raise ValueError('INPUT_FULL_READ_PROGRESS_IDENTITY_MISMATCH')
            rows.append(prior)
            continue
        # Read old SHA-only receipts from an interrupted earlier implementation.
        # Identical objects (for example TPC-H nation/region) can have several
        # distinct S3 keys, so a valid receipt for one alias is not proof for all.
        legacy_path = contained(root, 'evidence/inputs/full-reads/' + item['sha256'] + '/verified.json')
        if legacy_path.is_file() and not legacy_path.is_symlink():
            prior = json.loads(legacy_path.read_text())
            prior_identity = (prior.get('scale_factor'), prior.get('table'), prior.get('bucket'), prior.get('key'),
                prior.get('expected_sha256'), prior.get('bytes'), prior.get('manifest_sha256'))
            known_aliases = {(r['scale_factor'], r['table'], config['aws']['bucket'],
                config['aws']['input_prefix'] + '/' + r['s3_key'], r['sha256'], r['size_bytes'], manifest_sha)
                for r in manifest['files']}
            expected_version_state = ('VERSIONED' if prior.get('version_id') not in (None, 'null') else
                ('NULL_VERSION' if prior.get('version_id') == 'null' else 'UNVERSIONED'))
            if (prior_identity not in known_aliases or prior.get('verification') != 'DOWNLOADED_FULL_OBJECT_SHA256'
                    or prior.get('version_state') != expected_version_state
                    or prior.get('metadata_sha256') not in (None, item['sha256'])):
                raise ValueError('INPUT_FULL_READ_PROGRESS_IDENTITY_MISMATCH')
            current_identity = (item['scale_factor'], item['table'], config['aws']['bucket'], key,
                item['sha256'], item['size_bytes'], manifest_sha)
            if prior_identity == current_identity:
                rows.append(prior)
                continue
        head = s3.head_object(Bucket=config['aws']['bucket'], Key=key)
        if head.get('ContentLength') != item['size_bytes']:
            raise ValueError('REMOTE_INPUT_SIZE_MISMATCH')
        metadata_hash = head.get('Metadata', {}).get('sha256')
        if metadata_hash and metadata_hash != item['sha256']:
            raise ValueError('REMOTE_INPUT_SHA256_METADATA_MISMATCH')
        version_id = head.get('VersionId')
        reference = {'bucket': config['aws']['bucket'], 'key': key,
            'version_id': version_id, 'version_state': 'VERSIONED' if version_id not in (None, 'null') else ('NULL_VERSION' if version_id == 'null' else 'UNVERSIONED'),
            'etag': head.get('ETag'), 'sha256': item['sha256'], 'bytes': item['size_bytes']}
        verified = verify_remote_reference(s3, reference)
        if verified.get('sha256') != item['sha256'] or verified.get('bytes') != item['size_bytes']:
            raise ValueError('REMOTE_INPUT_FULL_IDENTITY_MISMATCH')
        row = {'table': item['table'], 'scale_factor': item['scale_factor'],
            'bucket': config['aws']['bucket'], 'key': key, 'version_id': version_id,
            'version_state': reference['version_state'], 'etag': head.get('ETag'),
            'expected_sha256': item['sha256'], 'metadata_sha256': metadata_hash,
            'bytes': item['size_bytes'], 'verification': 'DOWNLOADED_FULL_OBJECT_SHA256',
            'manifest_sha256': manifest_sha}
        atomic_create_json(receipt_path, row)
        rows.append(row)
    record = {'schema_version': 1, 'status': 'ALL_FROZEN_INPUT_OBJECTS_FULL_GET_SHA256_VERIFIED',
        'manifest_sha256': manifest_sha, 'files': rows,
        'total_bytes': sum(row['bytes'] for row in rows),
        'scope': 'Fresh HEAD plus streamed full GET for every frozen input object; exact version/null/unversioned state and ETag are bound. No 7GB local duplicate was created.'}
    atomic_create_json(output, record)
    return {'status': record['status'], 'files': len(rows), 'bytes': record['total_bytes'], 'artifact_paths': [output]}


def verify_archived_remote_inputs_full(root, config):
    """Offline-check prior full-read evidence against the current frozen manifest."""
    root = Path(root).resolve()
    manifest_path = root / 'config/dataset-manifest.json'
    manifest = json.loads(manifest_path.read_text())
    from archive import contained
    output = contained(root, 'evidence/inputs/remote-full.json')
    record = json.loads(output.read_text())
    expected = {(row['scale_factor'], row['table']): row for row in manifest['files']}
    rows = record.get('files', [])
    if (record.get('status') != 'ALL_FROZEN_INPUT_OBJECTS_FULL_GET_SHA256_VERIFIED'
            or record.get('manifest_sha256') != digest(manifest_path)
            or len(rows) != len(expected) or record.get('total_bytes') != sum(r['size_bytes'] for r in manifest['files'])):
        raise ValueError('ARCHIVED_FULL_INPUT_COVERAGE_MISMATCH')
    seen = set()
    for row in rows:
        identity = (row.get('scale_factor'), row.get('table'))
        source = expected.get(identity)
        if (not source or identity in seen or row.get('bucket') != config['aws']['bucket']
                or row.get('key') != config['aws']['input_prefix'] + '/' + source['s3_key']
                or row.get('expected_sha256') != source['sha256'] or row.get('bytes') != source['size_bytes']
                or row.get('verification') != 'DOWNLOADED_FULL_OBJECT_SHA256'
                or row.get('version_state') not in ('VERSIONED', 'NULL_VERSION', 'UNVERSIONED')
                or (row.get('version_state') == 'VERSIONED' and row.get('version_id') in (None, 'null'))
                or (row.get('version_state') == 'NULL_VERSION' and row.get('version_id') != 'null')
                or (row.get('version_state') == 'UNVERSIONED' and row.get('version_id') is not None)):
            raise ValueError('ARCHIVED_FULL_INPUT_IDENTITY_MISMATCH')
        seen.add(identity)
    if seen != set(expected):
        raise ValueError('ARCHIVED_FULL_INPUT_COVERAGE_MISMATCH')
    return {'status': 'ARCHIVED_FULL_INPUT_IDENTITIES_REVALIDATED_OFFLINE', 'files': len(rows),
        'bytes': record['total_bytes'], 'full_read_archive_sha256': digest(output), 'artifact_paths': [output]}


def external_references(root):
    """Return dataset payload locators bound to a validated full-read index."""
    root = Path(root).resolve()
    from archive import contained
    full_path = contained(root, 'evidence/inputs/remote-full.json')
    if not full_path.exists():
        return []
    verify_archived_remote_inputs_full(root, _campaign_config(root))
    manifest_path = root / 'config/dataset-manifest.json'
    manifest = json.loads(manifest_path.read_text())
    full = json.loads(full_path.read_text())
    by_identity = {(r['scale_factor'], r['table']): r for r in full['files']}
    aliases_by_sha = {}
    for item in manifest['files']:
        row = by_identity[(item['scale_factor'], item['table'])]
        remote = {'bucket': row['bucket'], 'key': row['key'], 'version_id': row.get('version_id'),
            'version_state': row['version_state'], 'etag': row.get('etag'),
            'sha256': row['expected_sha256'], 'bytes': row['bytes']}
        path = 'evidence/inputs/objects/' + item['sha256']
        contained(root, path)
        existing = aliases_by_sha.get(item['sha256'])
        if existing and existing['bytes'] != item['size_bytes']:
            raise ValueError('DATASET_SHA256_SIZE_CONFLICT')
        if existing:
            existing['dataset_aliases'].append({'table': item['table'], 'scale_factor': item['scale_factor'], 'remote': remote})
        else:
            aliases_by_sha[item['sha256']] = {'path': path, 'bytes': item['size_bytes'], 'sha256': item['sha256'],
                'encoding': 'raw', 'remote': remote, 'original_remote': dict(remote),
                'dataset_aliases': [{'table': item['table'], 'scale_factor': item['scale_factor'], 'remote': remote}],
                'dataset_index': {'path': 'config/dataset-manifest.json', 'sha256': digest(manifest_path)},
                'full_read_index': {'path': 'evidence/inputs/remote-full.json', 'sha256': digest(full_path)}}
    return list(aliases_by_sha.values())


def _campaign_config(root):
    return json.loads((Path(root) / 'config/campaign.json').read_text())


def rehydrate_external_inputs(root, config, s3, paths):
    """Explicitly restore selected dataset objects into the bounded local cache."""
    import shutil
    from remote_archive import policy, verify_remote_reference, _lock, _manifests, _local_usage
    root = Path(root).resolve(); value = policy(root, config)
    if value is None:
        raise ValueError('CACHE_REHYDRATION_PROFILE_DISABLED')
    refs = external_references(root); by_path = {row['path']: row for row in refs}
    paths = set(paths)
    if not paths or not paths <= set(by_path):
        raise ValueError('DATASET_REHYDRATE_PATH_NOT_REGISTERED')
    selected = [by_path[path] for path in sorted(paths)]
    if sum({row['sha256']: row['bytes'] for row in selected}.values()) > value['max_bytes']:
        raise ValueError('DATASET_REHYDRATE_SELECTION_EXCEEDS_CAP')
    with _lock(root):
        manifests = _manifests(root, True)
        used_bytes, _ = _local_usage(root, manifests)
        for row in refs:
            from archive import contained
            target = contained(root, row['path'])
            if target.is_symlink():
                raise ValueError('CACHE_SYMLINK')
            if target.exists():
                if target.stat().st_size != row['bytes'] or digest(target) != row['sha256']:
                    raise ValueError('DATASET_CACHE_LOCAL_CONFLICT')
        missing = {}
        for row in selected:
            from archive import contained
            target = contained(root, row['path'])
            if not target.exists(): missing[row['sha256']] = row['bytes']
        needed = sum(missing.values())
        if used_bytes + needed > value['max_bytes']:
            raise RuntimeError('DATASET_REHYDRATE_BOUNDED_CACHE_HOLD')
        if shutil.disk_usage(root).free < value['min_free_bytes'] + needed:
            raise RuntimeError('DATASET_REHYDRATE_DISK_GUARD')
        receipt_dir = root / 'evidence/inputs/rehydration' / uuid.uuid4().hex
        atomic_create_json(receipt_dir / 'intent.json', {'operation': 'REHYDRATE_SELECTED_DATASET_OBJECTS', 'paths': selected,
            'max_bytes': value['max_bytes'], 'min_free_bytes': value['min_free_bytes']})
        from archive import contained
        restored = {row['sha256']: contained(root, row['path']) for row in refs if contained(root, row['path']).is_file()}
        completed = []; restore_sources = {}
        for row in selected:
            target = contained(root, row['path'])
            if target.exists():
                completed.append(row['path']); continue
            target.parent.mkdir(parents=True, exist_ok=True)
            if row['sha256'] in restored:
                os.link(restored[row['sha256']], target)
                restore_sources[row['path']] = {'kind': 'LOCAL_CONTENT_ALIAS', 'sha256': row['sha256']}
            else:
                aliases = row.get('dataset_aliases') or [{'remote': row['remote']}]
                last_error = None; verified_source = None
                for alias in aliases:
                    try:
                        verified_source = verify_remote_reference(s3, alias['remote'], target)
                        break
                    except Exception as error:
                        last_error = error
                if verified_source is None:
                    raise RuntimeError('DATASET_RESTORE_ALL_PINNED_ALIASES_FAILED') from last_error
                restore_sources[row['path']] = verified_source
                restored[row['sha256']] = target
            completed.append(row['path'])
        terminal = receipt_dir / 'terminal.json'
        atomic_create_json(terminal, {'status': 'SELECTED_DATASET_OBJECTS_REHYDRATED', 'paths': completed,
            'bytes': sum(by_path[path]['bytes'] for path in completed), 'restore_sources': restore_sources,
            'offline_replay_performed': False})
        return {'status': 'SELECTED_DATASET_OBJECTS_REHYDRATED', 'files': len(completed),
            'artifact_paths': [receipt_dir / 'intent.json', terminal, *[root / path for path in completed]]}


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
