"""Publish and fully audit closure objects; local analysis and remote raw bytes differ."""
import base64
import json
from pathlib import Path
from actions import append_jsonl, atomic_create_json, digest
from archive import contained, verify_manifest


def _client(config, s3):
    if s3 is not None:
        return s3
    from controller import session_clients
    return session_clients(config)[2]


def _locations(root, config, manifest_path, manifest):
    prefix = config['aws']['artifact_prefix'] + '/archive/objects/'
    rows = list(manifest['files']) + [{'path': str(manifest_path.relative_to(root)),
        'sha256': digest(manifest_path), 'bytes': manifest_path.stat().st_size}]
    locations = {}
    for item in rows:
        remote = item.get('remote_reference', {}).get('remote')
        item_prefix = (config['aws']['artifact_prefix'] + '/sealed-reserve/archive/objects/'
                       if {'sealed-reserve', 'reserve'}.intersection(Path(item['path']).parts) else prefix)
        location = dict(remote) if remote else {'bucket': config['aws']['bucket'],
            'key': item_prefix + item['sha256'], 'sha256': item['sha256'], 'bytes': item['bytes']}
        key = (location['bucket'], location['key'], location.get('version_id'))
        if key in locations and any(locations[key]['remote'][field] != location[field] for field in ('sha256', 'bytes')):
            raise ValueError('REMOTE_ARCHIVE_IDENTITY_CONFLICT')
        locations.setdefault(key, {'remote': location, 'local': None if remote else item['path']})
    for location in manifest.get('remote_objects', []):
        key = (location['bucket'], location['key'], location.get('version_id'))
        if key in locations and any(locations[key]['remote'][field] != location[field] for field in ('sha256', 'bytes')):
            raise ValueError('REMOTE_ARCHIVE_IDENTITY_CONFLICT')
        locations.setdefault(key, {'remote': dict(location), 'local': None})
    return [locations[key] for key in sorted(locations, key=lambda value: tuple('' if x is None else x for x in value))]


def _check_mode(root, config, manifest):
    from remote_archive import enabled, policy
    configured = enabled(config)
    if configured:
        policy(root, config)
    if (manifest.get('storage_contract') == 'complete-s3-raw-bounded-local-v1'
            and not configured):
        raise ValueError('REMOTE_CLOSURE_REQUIRES_APPROVED_STORAGE_CONTRACT')


def _put_if_absent(root, item, s3, operations):
    location = item['remote']; source = contained(root, item['local'])
    if source.stat().st_size != location['bytes'] or digest(source) != location['sha256']:
        raise ValueError('ARCHIVE_UPLOAD_SOURCE_CHANGED')
    append_jsonl(operations, {'status': 'STARTED', **location})
    try:
        head = s3.head_object(Bucket=location['bucket'], Key=location['key'], ChecksumMode='ENABLED')
    except Exception as error:
        code = getattr(error, 'response', {}).get('Error', {}).get('Code')
        if code not in ('404', 'NoSuchKey', 'NotFound'):
            raise
        with source.open('rb') as body:
            try:
                s3.put_object(Bucket=location['bucket'], Key=location['key'], Body=body,
                    ContentLength=location['bytes'], Metadata={'sha256': location['sha256']},
                    IfNoneMatch='*', ChecksumSHA256=base64.b64encode(bytes.fromhex(location['sha256'])).decode())
            except Exception:
                # Lost acknowledgements are settled by positive identity and full-read evidence.
                head = s3.head_object(Bucket=location['bucket'], Key=location['key'], ChecksumMode='ENABLED')
            else:
                head = s3.head_object(Bucket=location['bucket'], Key=location['key'], ChecksumMode='ENABLED')
    if head.get('ContentLength') != location['bytes'] or head.get('Metadata', {}).get('sha256') != location['sha256']:
        raise ValueError('REMOTE_ARCHIVE_OBJECT_IDENTITY_MISMATCH')
    if head.get('VersionId') is not None:
        location['version_id'] = head['VersionId']
    if head.get('ETag') is not None:
        location['etag'] = head['ETag']


def audit_remote(root, config, manifest_path, directory, s3=None, publish=False):
    """Fresh full GET/SHA audit of every representation and original raw object.

    publish permits conditional creation only for locally retained closure objects.
    Existing external raw references must already exist and match their pinned identity.
    """
    from remote_archive import verify_remote_reference
    root, manifest_path, directory = Path(root).resolve(), Path(manifest_path).resolve(), Path(directory)
    local = verify_manifest(root, manifest_path, integrity_only=True, allow_remote=True)
    manifest = json.loads(manifest_path.read_text()); _check_mode(root, config, manifest)
    s3 = _client(config, s3)
    receipts = []
    for item in _locations(root, config, manifest_path, manifest):
        if publish and item['local'] is not None:
            _put_if_absent(root, item, s3, directory / 'operations.jsonl')
        verified = verify_remote_reference(s3, item['remote'])
        # The verifier returns identity-only evidence, never decoded reserve contents.
        row = {key: verified.get(key) for key in ('bucket', 'key', 'version_id', 'etag', 'sha256', 'bytes', 'verification', 'version_state')}
        if row['sha256'] != item['remote']['sha256'] or row['bytes'] != item['remote']['bytes']:
            raise ValueError('REMOTE_AUDITOR_RETURN_IDENTITY_MISMATCH')
        row['status'] = 'VERIFIED'
        append_jsonl(directory / 'operations.jsonl', row); receipts.append(row)
    result = {'schema_version': 3, 'status': 'CLOSED_ARCHIVE_REMOTE_OBJECTS_VERIFIED',
        'storage_contract': manifest.get('storage_contract', 'full-local-v1'),
        'manifest_sha256': digest(manifest_path),
        'manifest_key': config['aws']['artifact_prefix'] + '/archive/objects/' + digest(manifest_path),
        'bucket': config['aws']['bucket'], 'unique_objects': len(receipts),
        'unique_bytes': sum(item['bytes'] for item in receipts), 'objects': receipts,
        'local_integrity': local, 'complete_remote_raw_audit': True,
        'verification': 'EVERY_OBJECT_FULL_GET_SHA256_AND_PINNED_VERSION_CHECKED',
        'reserve_access': 'Integrity only; opaque bytes hashed and never interpreted as outcomes.',
        'scope': 'Complete remote closure including original raw objects and exact cached representations. Final audit/upload/cleanup receipts form the subsequent append-only receipt chain.'}
    output = directory / 'index.json'; atomic_create_json(output, result)
    return {'status': result['status'], 'unique_objects': result['unique_objects'],
        'unique_bytes': result['unique_bytes'], 'manifest_key': result['manifest_key'],
        'complete_remote_raw_audit': True, 'artifact_paths': [output]}


def upload(root, config, s3=None):
    root = Path(root).resolve(); manifest = root / 'evidence/closure/index.json'
    directory = root / 'evidence/archive-upload' / digest(manifest)
    return audit_remote(root, config, manifest, directory, s3=s3, publish=True)


def rehydrate_archive(root, config, manifest_path, directory, paths=None, s3=None):
    """Explicit online restoration; no automatic fetching occurs during replay."""
    from remote_archive import rehydrate
    root, manifest_path, directory = Path(root).resolve(), Path(manifest_path).resolve(), Path(directory)
    verify_manifest(root, manifest_path, integrity_only=True, allow_remote=True)
    manifest = json.loads(manifest_path.read_text()); _check_mode(root, config, manifest)
    external = {item['path'] for item in manifest['files'] if item.get('remote_reference')}
    selected = sorted(external) if paths is None else sorted(set(paths))
    if not selected or not set(selected) <= external:
        raise ValueError('REHYDRATION_REQUIRES_DECLARED_EXTERNAL_PAYLOAD_PATHS')
    from remote_archive import policy
    cache_policy = policy(root, config)
    dataset_paths = {path for path in selected if path.startswith('evidence/inputs/objects/')}
    trace_paths = set(selected) - dataset_paths
    selected_by_path = {item['path']: item for item in manifest['files'] if item['path'] in selected}
    # Each restorer hardlinks aliases inside its family. They do not currently
    # hardlink across dataset and trace families, so charge each family's unique
    # payloads independently to avoid undercounting cross-family same-SHA data.
    dataset_objects = {selected_by_path[path]['sha256']: selected_by_path[path]['bytes'] for path in dataset_paths}
    trace_objects = {selected_by_path[path]['sha256']: selected_by_path[path]['bytes'] for path in trace_paths}
    selected_bytes = sum(dataset_objects.values()) + sum(trace_objects.values())
    if cache_policy is None or selected_bytes > cache_policy['max_bytes']:
        raise ValueError('ARCHIVE_REHYDRATE_SELECTION_EXCEEDS_COMBINED_CACHE_CAP')
    client = _client(config, s3)
    result = {'artifact_paths': []}
    if dataset_paths:
        from input_archive import rehydrate_external_inputs
        dataset_result = rehydrate_external_inputs(root, config, client, dataset_paths)
        result['artifact_paths'].extend(dataset_result.get('artifact_paths', []))
    if trace_paths:
        trace_result = rehydrate(root, config, client, paths=sorted(trace_paths), integrity_only=True)
        result['artifact_paths'].extend(trace_result.get('artifact_paths', []))
    # Verify every restored representation locally and preserve sealed path placement.
    for item in manifest['files']:
        if item['path'] in selected:
            path = contained(root, item['path'])
            if not path.is_file() or path.stat().st_size != item['bytes'] or digest(path) != item['sha256']:
                raise ValueError('RESTORED_ARCHIVE_CONTENT_MISMATCH')
            if item.get('decoded'):
                from archive import verify_compressed
                verify_compressed(path, item['decoded'])
    integrity = verify_manifest(root, manifest_path, integrity_only=True, allow_remote=True)
    output = directory / 'rehydration.json'
    atomic_create_json(output, {'status': 'DECLARED_RAW_PAYLOADS_REHYDRATED',
        'manifest_sha256': digest(manifest_path), 'restored_file_count': len(selected),
        'integrity': integrity, 'reserve_access': 'INTEGRITY_ONLY; exact sealed locations preserved',
        'offline_replay_performed': False})
    return {'status': 'DECLARED_RAW_PAYLOADS_REHYDRATED', 'restored_file_count': len(selected),
        'artifact_paths': [*result.get('artifact_paths', []), output]}
