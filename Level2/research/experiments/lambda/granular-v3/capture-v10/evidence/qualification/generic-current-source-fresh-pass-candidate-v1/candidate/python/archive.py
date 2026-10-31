"""Content closure, offline verification and procedural reserve barrier."""
from __future__ import annotations
import json
import gzip
import hashlib
import os
import uuid
from pathlib import Path
from actions import atomic_create, atomic_create_json, digest, json_bytes, supersede_json

RESERVE_COMPONENTS = frozenset(('sealed-reserve', 'reserve'))


def relative_input(root, path):
    """Keep descendant symlinks visible while accepting macOS /var root aliases."""
    root, path = Path(root).absolute(), Path(path).absolute()
    try:
        return path.relative_to(root)
    except ValueError:
        return path.relative_to(root.resolve())


def contained(root, relative):
    root = Path(root).resolve()
    candidate = root / relative
    if candidate.is_symlink():
        raise ValueError('ARCHIVE_SYMLINK')
    resolved = candidate.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError('ARCHIVE_PATH_ESCAPE')
    # Reject symlink ancestors too, even if they point within the archive.
    current = candidate
    while current != root:
        if current.is_symlink():
            raise ValueError('ARCHIVE_SYMLINK')
        current = current.parent
    return resolved


def reserve_access_state(root):
    """The first outcome read permanently consumes independence for the frozen candidate."""
    path = Path(root) / 'evidence/access-audit/reserve-consumed.json'
    return json.loads(path.read_text()) if path.exists() else {'state': 'SEALED_UNCONSUMED'}


def _reserve_access(root, path, mode, status, source_root=None, **details):
    from actions import append_jsonl
    import time
    append_jsonl(Path(root) / 'evidence/access-audit/reserve-access.jsonl', {
        'schema_version': 3, 'access_id': uuid.uuid4().hex, 'utc_ns': time.time_ns(),
        'path': str(Path(path).relative_to(Path(source_root or root).resolve())),
        'source_root': str(Path(source_root or root).resolve()), 'mode': mode,
        'status': status, 'consumes_independence': mode == 'OUTCOME_READ', **details})


def assert_readable(path, root, unseal=None, integrity_only=False, audit_root=None):
    relative = relative_input(root, path)
    root = Path(root).resolve()
    path = contained(root, relative)
    if not RESERVE_COMPONENTS.intersection(path.relative_to(root).parts):
        return path
    if integrity_only:
        _reserve_access(audit_root or root, path, 'INTEGRITY_ONLY', 'ALLOWED', source_root=root, consumes_independence=False)
        return path
    if unseal is None:
        _reserve_access(root, path, 'OUTCOME_READ', 'DENIED_SEALED', consumes_independence=False)
        raise PermissionError('RESERVE_IS_SEALED')
    try:
        record = json.loads(Path(unseal).read_text())
        frozen = contained(root, record.get('frozen_candidate_path', ''))
        if (record.get('operation') != 'UNSEAL_RESERVE' or record.get('authorization') != 'EXPLICIT_USER'
                or not record.get('purpose') or not record.get('created_utc_ns')
                or not frozen.is_file() or digest(frozen) != record.get('frozen_candidate_sha256')):
            raise PermissionError('INVALID_RESERVE_UNSEAL_RECEIPT')
    except (ValueError, KeyError, FileNotFoundError, PermissionError):
        _reserve_access(root, path, 'OUTCOME_READ', 'DENIED_INVALID_UNSEAL', consumes_independence=False)
        raise PermissionError('INVALID_RESERVE_UNSEAL_RECEIPT')
    # Serialize the first consumption marker. A second candidate cannot reuse independence.
    import fcntl
    import time
    audit = root / 'evidence/access-audit'; audit.mkdir(parents=True, exist_ok=True)
    with (audit / 'reserve-consumption.lock').open('a+b') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        state = reserve_access_state(root)
        candidate_sha = record['frozen_candidate_sha256']
        if state['state'] == 'SEALED_UNCONSUMED':
            state = {'schema_version': 3, 'state': 'PERMANENTLY_CONSUMED',
                'first_consumed_utc_ns': time.time_ns(), 'frozen_candidate_sha256': candidate_sha,
                'frozen_candidate_path': record['frozen_candidate_path'],
                'unseal_receipt_sha256': digest(unseal), 'purpose': record['purpose'],
                'semantics': 'This reserve can never again be described as an untouched test block. Subsequent exploratory reuse must be declared.'}
            atomic_create_json(audit / 'reserve-consumed.json', state)
        elif (state['frozen_candidate_sha256'] != candidate_sha
                and record.get('use') != 'EXPLORATORY_AFTER_CONSUMPTION'):
            _reserve_access(root, path, 'OUTCOME_READ', 'DENIED_DIFFERENT_CANDIDATE', consumes_independence=False,
                initial_candidate_sha256=state['frozen_candidate_sha256'], requested_candidate_sha256=candidate_sha)
            raise PermissionError('RESERVE_ALREADY_CONSUMED_BY_DIFFERENT_CANDIDATE')
        _reserve_access(root, path, 'OUTCOME_READ', 'ALLOWED_CONSUMED',
            unseal_receipt_sha256=digest(unseal), frozen_candidate_sha256=candidate_sha,
            initial_candidate_sha256=state['frozen_candidate_sha256'],
            reuse='SAME_FROZEN_CANDIDATE' if state['frozen_candidate_sha256']==candidate_sha else 'EXPLORATORY_AFTER_CONSUMPTION')
    return path


def create_manifest(root, includes, output, integrity_only=False, remote_references=None, remote_objects=None):
    original_root = Path(root)
    root, output = Path(root).resolve(), Path(output).resolve()
    files = {}
    for entry in includes:
        entry = contained(root, relative_input(original_root, entry))
        if not entry.exists():
            raise FileNotFoundError(entry)
        candidates = [entry] if entry.is_file() else sorted(entry.rglob('*'))
        for path in candidates:
            if path.is_symlink():
                raise ValueError('ARCHIVE_SYMLINK')
            if not path.is_file() or path.resolve() == output:
                continue
            assert_readable(path, root, integrity_only=integrity_only)
            key = str(path.relative_to(root))
            if key in files:
                raise ValueError('DUPLICATE_ARCHIVE_INPUT')
            files[key] = {'path': key, 'bytes': path.stat().st_size, 'sha256': digest(path)}
            metadata = path.with_name(path.name + '.gzip-meta.json')
            if path.suffix == '.gz' and metadata.exists():
                files[key]['decoded'] = json.loads(metadata.read_text())
    if remote_references is not None:
        from remote_archive import external_references
        validated_rows = external_references(root, integrity_only=integrity_only)
        validated = {row['path']: row for row in validated_rows}
        if len(validated) != len(validated_rows):
            raise ValueError('DUPLICATE_EXTERNAL_REFERENCE')
        if {row['path'] for row in remote_references} != set(validated):
            raise ValueError('INCOMPLETE_EXTERNAL_REFERENCE_CLOSURE')
        seen = set()
        for external in remote_references:
            key = external['path']
            if key in seen:
                raise ValueError('DUPLICATE_EXTERNAL_REFERENCE')
            seen.add(key)
            path = contained(root, key)
            if Path(key).is_absolute() or str(path.relative_to(root)) != key:
                raise ValueError('NONCANONICAL_EXTERNAL_REFERENCE_PATH')
            assert_readable(path, root, integrity_only=integrity_only)
            if validated.get(key) != external:
                raise ValueError('CACHE_EXTERNAL_REFERENCE_NOT_BOUND')
            identity = {'path': key, 'bytes': external['bytes'], 'sha256': external['sha256']}
            if path.exists() and (not path.is_file() or path.stat().st_size != identity['bytes'] or digest(path) != identity['sha256']):
                raise ValueError('EXTERNAL_LOCAL_CONTENT_MISMATCH: ' + key)
            if key in files and any(files[key][field] != identity[field] for field in identity):
                raise ValueError('EXTERNAL_MANIFEST_IDENTITY_MISMATCH')
            files.setdefault(key, identity)['remote_reference'] = external
            metadata = path.with_name(path.name + '.gzip-meta.json')
            if path.suffix == '.gz' and metadata.exists():
                files[key]['decoded'] = json.loads(metadata.read_text())
    items = [files[key] for key in sorted(files)]
    import hashlib
    record = {'schema_version': 3, 'files': items, 'file_count': len(items),
              'total_bytes': sum(item['bytes'] for item in items),
              'aggregate_sha256': hashlib.sha256(json_bytes(items)).hexdigest()}
    if remote_references is not None:
        record.update(storage_contract='complete-s3-raw-bounded-local-v1',
            local_scope='Retained analysis inputs plus a bounded raw payload cache; remote references are not locally available bytes.',
            remote_objects=remote_objects or [])
        record['remote_objects_sha256'] = hashlib.sha256(json_bytes(record['remote_objects'])).hexdigest()
    atomic_create_json(output, record)
    return record


def verify_manifest(root, manifest_path, integrity_only=False, audit_root=None, allow_remote=False):
    """Verify local bytes strictly unless the caller explicitly accepts remote references.

    allow_remote validates immutable reference bindings, never live S3 availability.
    Complete remote verification is a separate full-read network operation.
    """
    root = Path(root).resolve()
    manifest = json.loads(Path(manifest_path).read_text())
    files = manifest['files']
    if len({item['path'] for item in files}) != len(files):
        raise ValueError('DUPLICATE_MANIFEST_PATH')
    if (len(files) != manifest['file_count'] or sum(item['bytes'] for item in files) != manifest['total_bytes']
            or hashlib.sha256(json_bytes(files)).hexdigest() != manifest['aggregate_sha256']):
        raise ValueError('MANIFEST_SELF_INCONSISTENT')
    remote_mode = manifest.get('storage_contract') == 'complete-s3-raw-bounded-local-v1'
    if any(item.get('remote_reference') for item in files) and not remote_mode:
        raise ValueError('REMOTE_REFERENCE_REQUIRES_DECLARED_STORAGE_CONTRACT')
    if remote_mode:
        from remote_archive import raw_remote_objects, external_references
        validated_rows = external_references(root, integrity_only=integrity_only)
        validated = {row['path']: row for row in validated_rows}
        if len(validated) != len(validated_rows):
            raise ValueError('DUPLICATE_EXTERNAL_REFERENCE')
        if {item['path'] for item in files if item.get('remote_reference')} != set(validated):
            raise ValueError('INCOMPLETE_EXTERNAL_REFERENCE_CLOSURE')
        objects = manifest.get('remote_objects')
        if (not isinstance(objects, list)
                or hashlib.sha256(json_bytes(objects)).hexdigest() != manifest.get('remote_objects_sha256')):
            raise ValueError('REMOTE_OBJECTS_MANIFEST_INCONSISTENT')
        declared = {json_bytes(item) for item in raw_remote_objects(root, integrity_only=True)}
        if len({json_bytes(item) for item in objects}) != len(objects) or set(map(json_bytes, objects)) != declared:
            raise ValueError('REMOTE_RAW_OBJECT_CLOSURE_MISMATCH')
    local_count = remote_count = 0
    for item in files:
        path = contained(root, item['path'])
        assert_readable(path, root, integrity_only=integrity_only, audit_root=audit_root)
        external = item.get('remote_reference')
        if external:
            if any(external.get(field) != item[field] for field in ('path', 'bytes', 'sha256')):
                raise ValueError('EXTERNAL_MANIFEST_IDENTITY_MISMATCH')
            if validated.get(item['path']) != external:
                raise ValueError('CACHE_EXTERNAL_REFERENCE_NOT_BOUND')
        if path.exists():
            if not path.is_file() or path.stat().st_size != item['bytes'] or digest(path) != item['sha256']:
                raise ValueError('ARCHIVE_CONTENT_MISMATCH: ' + item['path'])
            if item.get('decoded'):
                verify_compressed(path, item['decoded'])
            local_count += 1
        elif allow_remote and remote_mode and external:
            remote_count += 1
        else:
            raise ValueError('ARCHIVE_CONTENT_MISMATCH: ' + item['path'] + '; explicit raw rehydration required for an evicted payload')
    result = {'status': 'VERIFIED', 'file_count': len(files), 'manifest_sha256': digest(manifest_path)}
    if remote_mode:
        result.update(status='LOCAL_ANALYSIS_BYTES_AND_EXTERNAL_REFERENCES_VERIFIED' if allow_remote else 'ALL_MANIFEST_BYTES_VERIFIED_LOCALLY',
            storage_contract=manifest['storage_contract'], local_files_verified=local_count,
            external_only_files=remote_count, full_local_copy=remote_count == 0,
            remote_availability_audited=False,
            semantics='External reference bindings are verified offline; this does not establish present remote availability. Full remote audit reads and hashes every remote object separately.')
    return result


def verify_compressed(path, metadata):
    if digest(path) != metadata['compressed_sha256'] or Path(path).stat().st_size != metadata['compressed_bytes']:
        raise ValueError('COMPRESSED_BYTES_MISMATCH')
    h = hashlib.sha256(); size = 0
    with gzip.open(path, 'rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            h.update(block); size += len(block)
    if size != metadata['decoded_bytes'] or h.hexdigest() != metadata['decoded_sha256']:
        raise ValueError('DECODED_BYTES_MISMATCH')
    return metadata


def compress_lossless(path, expected_sha256, expected_bytes):
    """After trace audit, store deterministic gzip without losing original identity."""
    path = Path(path); output = path.with_name(path.name + '.gz')
    metadata_path = output.with_name(output.name + '.gzip-meta.json')
    if output.exists() and metadata_path.exists():
        metadata = json.loads(metadata_path.read_text()); verify_compressed(output, metadata)
        if metadata['decoded_sha256'] != expected_sha256 or metadata['decoded_bytes'] != expected_bytes:
            raise ValueError('COMPRESSED_REPLAY_IDENTITY_MISMATCH')
        path.unlink(missing_ok=True)
        return output, metadata
    if digest(path) != expected_sha256 or path.stat().st_size != expected_bytes:
        raise ValueError('PRECOMPRESSION_IDENTITY_MISMATCH')
    temporary = path.with_name('.gzip-' + uuid.uuid4().hex)
    try:
        with path.open('rb') as source, temporary.open('xb') as destination:
            with gzip.GzipFile(filename='', fileobj=destination, mode='wb', compresslevel=6, mtime=0) as compressed:
                for block in iter(lambda: source.read(1024 * 1024), b''):
                    compressed.write(block)
            destination.flush(); os.fsync(destination.fileno())
        metadata = {'format': 'gzip', 'decoded_sha256': expected_sha256, 'decoded_bytes': expected_bytes,
                    'compressed_sha256': digest(temporary), 'compressed_bytes': temporary.stat().st_size,
                    'timing_scope': 'Controller offline after independent trace audit; not worker runtime compression.'}
        verify_compressed(temporary, metadata)
        if output.exists():
            if digest(output) != metadata['compressed_sha256']:
                raise ValueError('COMPRESSED_OUTPUT_CONFLICT')
        else:
            os.link(temporary, output)
        atomic_create_json(metadata_path, metadata)
        path.unlink()
        return output, metadata
    finally:
        temporary.unlink(missing_ok=True)


def source_paths(root, allow_pending_approvals=False):
    root = Path(root).resolve()
    sources = []
    if (root / 'python/calibration_epoch_binding.json').exists():
        from calibration_epoch_admission import source_paths as epoch_source_paths
        sources.extend(epoch_source_paths(root))
    for relative in ('.cargo', 'python', 'src', 'crates', 'tests', 'config', 'schemas', 'vendor'):
        directory = root / relative
        if directory.exists():
            sources += [p for p in directory.rglob('*') if p.is_file()
                        and '__pycache__' not in p.parts and 'target' not in p.relative_to(root).parts
                        and not p.name.endswith('.pyc')]
    sources += [root / n for n in ('Cargo.toml', 'Cargo.lock', 'requirements.txt', 'requirements-control.txt') if (root / n).exists()]
    if (root / 'evidence/dependencies/index.json').exists():
        sources.append(root / 'evidence/dependencies/index.json')
    config_path = root / 'config/campaign.json'
    if config_path.exists():
        config = json.loads(config_path.read_text())
        toolchain_path = root / 'config/build-toolchain.json'
        if toolchain_path.is_file():
            toolchain = json.loads(toolchain_path.read_text())
            for item in toolchain.get('tools', {}).values():
                relative = item.get('path')
                if (not isinstance(relative, str) or Path(relative).is_absolute()
                        or '..' in Path(relative).parts):
                    raise ValueError('BUILD_TOOLCHAIN_SOURCE_PATH_INVALID')
                artifact = contained(root, relative)
                if not artifact.is_file() or digest(artifact) != item.get('sha256'):
                    raise ValueError('BUILD_TOOLCHAIN_SOURCE_CHANGED:' + relative)
                sources.append(artifact)
        for name in ('shared_budget_amendment', 'local_archive_cache'):
            reference = config.get(name)
            if reference is None or name == 'local_archive_cache' and reference.get('mode') != 's3_durable_bounded':
                continue
            relative = reference.get('approval_path')
            if (not isinstance(relative, str) or Path(relative).is_absolute()
                    or '..' in Path(relative).parts
                    or not Path(relative).is_relative_to('evidence/receipts/approvals')):
                raise ValueError('SOURCE_APPROVAL_REFERENCE_INVALID:' + name)
            approval = contained(root, relative)
            if not approval.is_file():
                if allow_pending_approvals:
                    continue
                raise ValueError('SOURCE_APPROVAL_BYTES_MISSING:' + name)
            if digest(approval) != reference.get('approval_sha256'):
                raise ValueError('SOURCE_APPROVAL_HASH_MISMATCH:' + name)
            sources.append(approval)
        if config.get('campaign_id') == 'lambda-granular-v3-capture-r9':
            from budget_policy import continuation_source_paths
            sources.extend(continuation_source_paths(root, config))
        if config.get('campaign_id') == 'lambda-granular-v3-capture-r10':
            reference = config.get('r10_readiness_amendment', {})
            relative = reference.get('approval_path')
            if (not isinstance(relative, str) or Path(relative).is_absolute()
                    or '..' in Path(relative).parts
                    or not Path(relative).is_relative_to('evidence/receipts/approvals')):
                raise ValueError('R10_READINESS_APPROVAL_REFERENCE_INVALID')
            approval = contained(root, relative)
            if not approval.is_file() or digest(approval) != reference.get('approval_sha256'):
                raise ValueError('R10_READINESS_APPROVAL_BYTES_MISSING_OR_CHANGED')
            sources.append(approval)
            from budget_policy import READINESS_CELL_AMENDMENT_PATH, READINESS_CELL_AMENDMENT_SHA256
            cell_amendment = contained(root, READINESS_CELL_AMENDMENT_PATH)
            if (not cell_amendment.is_file() or digest(cell_amendment) != READINESS_CELL_AMENDMENT_SHA256):
                raise ValueError('R10_READINESS_CELL_AMENDMENT_BYTES_MISSING_OR_CHANGED')
            sources.append(cell_amendment)
            decision_reference = config.get('shared_allocation_engineering_decision')
            if decision_reference is not None:
                from budget_policy import _safe_engineering_decision_path
                decision, _ = _safe_engineering_decision_path(root, decision_reference)
                sources.append(decision)
    from output_fixture_contract import archived_catalog_source_paths
    sources.extend(archived_catalog_source_paths(root))
    if (root / 'python/presend_resolution.py').is_file():
        from presend_resolution import source_paths as presend_source_paths
        sources.extend(presend_source_paths(root))
    return sorted(set(sources))


def freeze_sources(root, allow_pending_approvals=False):
    """Copy actual bytes, not just hashes of mutable source files."""
    from campaign import source_identity
    root = Path(root).resolve()
    rows = []
    identity = source_identity(root, allow_pending_approvals=allow_pending_approvals)
    for path in source_paths(root, allow_pending_approvals=allow_pending_approvals):
        if path.is_symlink():
            raise ValueError('SOURCE_SYMLINK_REQUIRES_EXPLICIT_CLOSURE')
        sha = digest(path)
        stored = root / 'evidence/source/objects' / sha
        atomic_create(stored, path.read_bytes())
        rows.append({'path': str(path.relative_to(root)), 'bytes': path.stat().st_size,
                     'sha256': sha, 'archived_path': str(stored.relative_to(root))})
    record = {'schema_version': 3, 'status': 'FROZEN', 'artifacts': rows,
              'pending_approval_references': identity.get('pending_approval_references', [])}
    output = root / 'evidence/source/freeze.json'
    supersede_json(output, record, root / 'evidence/source/history')
    return output


def _verify_sources_legacy(root):
    root = Path(root).resolve()
    from campaign import source_identity
    source = root / 'evidence/source/freeze.json'
    record = json.loads(source.read_text())
    allow_pending = bool(record.get('pending_approval_references'))
    identity = source_identity(root, allow_pending_approvals=allow_pending)
    if identity.get('pending_approval_references', []) != record.get('pending_approval_references', []):
        raise ValueError('FROZEN_APPROVAL_REFERENCE_STATE_CHANGED')
    if {str(p.relative_to(root)) for p in source_paths(root, allow_pending_approvals=allow_pending)} != {r['path'] for r in record['artifacts']}:
        raise ValueError('FROZEN_SOURCE_FILE_SET_CHANGED')
    for row in record['artifacts']:
        for key in ('path', 'archived_path'):
            path = contained(root, row[key])
            if path.stat().st_size != row['bytes'] or digest(path) != row['sha256']:
                raise ValueError('FROZEN_SOURCE_CHANGED: ' + row[key])
    return digest(source)


SOURCE_BYTE_PASS_SHA256='41919694a2bd9e7792c09d1ac71353475b042a1ce15915aae65b20460d676b74'
def _fresh_source_path(root, relative):
    from source_byte_pass import canonical
    canonical(relative)
    parts=tuple(x.casefold()for x in Path(relative).parts)
    for i,part in enumerate(parts):
        if part!='evidence':continue
        tail=parts[i+1:]
        if tail and tail[0]in ('sealed-reserve','sealed-confirmation'):
            raise ValueError('EXACT_PROTECTED_DATA_REFUSED')
        if len(tail)>=2 and ((tail[0]=='raw'and tail[1]in ('reserve.jsonl','confirmation.jsonl','confirmation_current.jsonl'))or(tail[0]=='attempts'and tail[1]in ('reserve','confirmation','confirmation_current','sealed-reserve','sealed-confirmation'))):
            raise ValueError('EXACT_PROTECTED_DATA_REFUSED')
    return contained(root,relative)


def _verify_sources_fresh_report(root, *, _test_hook=lambda stage,path:None):
    # Each call bootstraps the closed helper anew; no prior digest/stat authorizes bytes.
    root=Path(root).resolve()
    import source_byte_pass
    expected=Path(__file__).resolve().parent/'source_byte_pass.py'
    if (Path(source_byte_pass.__file__).resolve()!=expected
            or Path(source_byte_pass.verify_fresh.__code__.co_filename).resolve()!=expected
            or hashlib.sha256(expected.read_bytes()).hexdigest()!=SOURCE_BYTE_PASS_SHA256):
        raise ValueError('FRESH_SOURCE_HELPER_ORIGIN_OR_BYTES_CHANGED')
    source=_fresh_source_path(root,'evidence/source/freeze.json');raw=source.read_bytes();record=json.loads(raw)
    allow=bool(record.get('pending_approval_references'));requirements=[]
    for number,row in enumerate(record['artifacts']):
        for role in ('path','archived_path'):
            _fresh_source_path(root,row[role])
            requirements.append({'logical_id':f'frozen:{number}:{role}','path':row[role],'bytes':row['bytes'],'sha256':row['sha256']})
    # Pre-read membership rejects unmatched/protected/symlink paths before native identity reads.
    initial=source_paths(root,allow_pending_approvals=allow)
    for path in initial:_fresh_source_path(root,str(path.relative_to(root)))
    membership={str(path.relative_to(root))for path in initial}
    if membership!={row['path']for row in record['artifacts']}:
        raise ValueError('FROZEN_SOURCE_FILE_SET_CHANGED')
    from campaign import source_identity
    identity=source_identity(root,allow_pending_approvals=allow)
    if identity.get('pending_approval_references',[])!=record.get('pending_approval_references',[]):
        raise ValueError('FROZEN_APPROVAL_REFERENCE_STATE_CHANGED')
    if {row['path']for row in identity['artifacts']}!=membership:
        raise ValueError('FROZEN_SOURCE_FILE_SET_CHANGED')
    for number,row in enumerate(identity['artifacts']):
        _fresh_source_path(root,row['path'])
        requirements.append({'logical_id':f'identity:{number}','path':row['path'],'bytes':row['bytes'],'sha256':row['sha256']})
    frozen_sha=hashlib.sha256(raw).hexdigest()
    requirements.append({'logical_id':'freeze-document','path':'evidence/source/freeze.json','bytes':len(raw),'sha256':frozen_sha})
    def finalizer():
        current=source_paths(root,allow_pending_approvals=allow)
        for path in current:_fresh_source_path(root,str(path.relative_to(root)))
        if {str(path.relative_to(root))for path in current}!=membership:
            raise ValueError('FROZEN_SOURCE_FILE_SET_CHANGED_DURING_PASS')
        if source.read_bytes()!=raw:raise ValueError('FROZEN_DOCUMENT_CHANGED_DURING_PASS')
    result=source_byte_pass.verify_fresh(root,requirements,[],_test_hook=_test_hook,within_pass_finalizer=finalizer)
    return {'source_freeze_sha256':frozen_sha,'native_source_identity':identity,
            'native_source_membership':sorted(membership),'byte_pass':result,
            'scope':'FULL_CURRENT_SOURCE_ONLY_NO_HISTORICAL_VALIDATION_SHARING'}


def verify_sources_fresh(root):
    return _verify_sources_fresh_report(root)['source_freeze_sha256']


def verify_sources(root, *, use_fresh_byte_pass=False):
    if type(use_fresh_byte_pass)is not bool:raise ValueError('FRESH_SOURCE_OPT_IN_BOOL_REQUIRED')
    return verify_sources_fresh(root) if use_fresh_byte_pass else _verify_sources_legacy(root)
