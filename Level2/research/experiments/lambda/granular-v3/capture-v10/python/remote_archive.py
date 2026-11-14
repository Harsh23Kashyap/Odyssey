"""Verified S3 originals with a bounded, recoverable cache of local trace copies.

This is not a whole-archive size bound: compact analysis evidence and incomplete
traces stay pinned. No historical path or remote object is ever deleted here.
"""
from __future__ import annotations
import base64
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import time
import uuid
from actions import append_jsonl, atomic_create_json, digest, json_bytes
from archive import assert_readable, contained, verify_compressed

CONTRACT = 'complete-s3-raw-bounded-local-v1'
CHUNK = 1024 * 1024
# Capacity-only optimization. Publication/closure always performs fresh complete
# manifest validation. Entries represent already verified, fully absent payloads;
# creating any payload changes its parent directory's ctime/mtime and invalidates.
_ABSENT_CAPACITY_PROOFS = {}
# Hashes verified in this process remain valid only while the file's complete
# filesystem identity is unchanged. This avoids re-reading every immutable trace
# payload on every invocation while never trusting a digest across process runs.
_VERIFIED_LOCAL_DIGESTS = {}


def _stamp(path):
    st = path.stat()
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _remember_absent(root, pointer, record):
    if record.get('_derived_partial_not_run') or record['pinned_files'] or any(contained(root, row['path']).exists() for row in record['local_files']):
        return
    manifest = contained(root, pointer['path'])
    parents = {contained(root, row['path']).parent for row in record['local_files']}
    parents.add(manifest)
    _ABSENT_CAPACITY_PROOFS[(str(root), pointer['path'], pointer['sha256'])] = [(path, _stamp(path)) for path in parents]


def _known_absent(root, pointer):
    proof = _ABSENT_CAPACITY_PROOFS.get((str(root), pointer['path'], pointer['sha256']))
    return proof is not None and all(path.exists() and _stamp(path) == stamp for path, stamp in proof)


class CacheHoldError(RuntimeError):
    """A storage/archive hold, independent of an already settled query outcome."""


def enabled(config):
    value = config.get('local_archive_cache')
    if value is None:
        return False
    if not isinstance(value, dict) or value.get('mode') != 's3_durable_bounded':
        raise CacheHoldError('UNKNOWN_EXPLICIT_LOCAL_ARCHIVE_CACHE_MODE')
    return True


def policy(root, config):
    if not enabled(config):
        return None
    value = config['local_archive_cache']
    approval = contained(root, value['approval_path'])
    if digest(approval) != value['approval_sha256']:
        raise CacheHoldError('CACHE_APPROVAL_HASH_MISMATCH')
    evidence = json.loads(approval.read_text())
    if config.get('campaign_id') == 'lambda-granular-v3-capture-r9':
        from budget_policy import validate_phase_continuation
        try:
            validate_phase_continuation(root, config)
        except (ValueError, KeyError, OSError) as error:
            raise CacheHoldError('CACHE_PHASE_CONSENT_DERIVATION_INVALID:' + str(error)) from error
    elif config.get('campaign_id') == 'lambda-granular-v3-capture-r10':
        from budget_policy import validate_phase_continuation_r10
        try:
            validate_phase_continuation_r10(root, config)
        except (ValueError, KeyError, OSError) as error:
            raise CacheHoldError('CACHE_PHASE_CONSENT_DERIVATION_INVALID:' + str(error)) from error
    elif evidence.get('owner_approved') is not True or evidence.get('campaign_id') != config['campaign_id']:
        raise CacheHoldError('CACHE_OWNER_APPROVAL_MISMATCH')
    for name in ('max_bytes', 'min_free_bytes'):
        if isinstance(value.get(name), bool) or not isinstance(value.get(name), int) or value[name] <= 0:
            raise CacheHoldError('CACHE_POLICY_INVALID')
    expected = {
        'amendment_type': 'COMPLETE_RAW_S3_BOUNDED_LOCAL_CACHE',
        'local_raw_payload_cache_max_bytes': value['max_bytes'],
        'local_pre_dispatch_minimum_free_bytes': value['min_free_bytes'],
        'historical_local_deletion_authorized': False, 'remote_deletion_authorized': False,
        'event_sampling_authorized': False,
        'raw_evidence_retention': 'COMPLETE_S3_BYTES_WITH_SHA256_SIZE_AND_VERSION_PROVENANCE'}
    if any(evidence.get(key) != item for key, item in expected.items()):
        raise CacheHoldError('CACHE_APPROVAL_POLICY_MISMATCH')
    if (value.get('raw_evidence_authority') != 'S3_FULL_SHA256_VERIFIED'
            or value.get('offline_contract') != 'RETAINED_ANALYSIS_CLOSURE_PLUS_EXPLICIT_RAW_REHYDRATION'
            or value.get('partial_trace_policy') != 'PIN_UNTIL_DIRECTLY_VERIFIED'):
        raise CacheHoldError('CACHE_RETENTION_CONTRACT_MISMATCH')
    return value


def _sync(directory):
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextlib.contextmanager
def _lock(root):
    directory = contained(root, 'evidence/remote-cache')
    directory.mkdir(parents=True, exist_ok=True)
    lock_path = contained(root, 'evidence/remote-cache/cache.lock')
    with lock_path.open('a+b') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        yield


def _identity(item):
    sha, size = item.get('sha256'), item.get('bytes')
    if (not isinstance(sha, str) or len(sha) != 64 or any(c not in '0123456789abcdef' for c in sha)
            or isinstance(size, bool) or not isinstance(size, int) or size < 0):
        raise ValueError('REMOTE_OBJECT_IDENTITY_INVALID')
    if not isinstance(item.get('bucket'), str) or not item['bucket'] or not isinstance(item.get('key'), str) or not item['key']:
        raise ValueError('REMOTE_OBJECT_LOCATOR_INVALID')


# Recovery is limited to idempotent reads of the same hash-pinned object.
# This bounds full read cycles, in addition to the caller's existing SDK retry
# limit. The deadline bounds retry starts; it does not preempt an in-flight SDK call.
_OBJECT_READ_MAX_CYCLES = 3
_OBJECT_READ_RETRY_START_WINDOW_SECONDS = 180
_OBJECT_READ_BACKOFF_SECONDS = 0.2


def _object_read_transient_kind(error):
    try:
        from botocore.exceptions import (ConnectionClosedError, ConnectTimeoutError,
            EndpointConnectionError, ReadTimeoutError, ResponseStreamingError)
    except ImportError:
        return None
    for kind in (ConnectionClosedError, ConnectTimeoutError, EndpointConnectionError,
                 ReadTimeoutError, ResponseStreamingError):
        if isinstance(error, kind):
            return kind.__name__
    return None


def verify_remote_reference(s3, reference, destination=None):
    """Verify the exact object, with bounded retries only for transport failures.

    Each retry discards the failed temporary copy and repeats all HEAD/GET,
    version, ETag, byte-length and SHA-256 checks. Integrity and authorization
    errors fail immediately. This never retries an invocation or a remote write.
    """
    from operations import timed_call
    deadline = time.monotonic() + _OBJECT_READ_RETRY_START_WINDOW_SECONDS
    last_error = None
    for cycle in range(_OBJECT_READ_MAX_CYCLES):
        if last_error is not None and time.monotonic() >= deadline:
            raise last_error
        try:
            return _verify_remote_reference_once(s3, reference, destination)
        except Exception as error:
            kind = _object_read_transient_kind(error)
            if kind is None or cycle + 1 == _OBJECT_READ_MAX_CYCLES:
                raise
            last_error = error
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise
            # Static, whitelisted type names only; no locator, body, or arbitrary
            # exception/subclass text is added to retry diagnostics.
            timed_call('remote_object_read_retry_' + kind, time.sleep,
                       min(_OBJECT_READ_BACKOFF_SECONDS, remaining))


def _verify_remote_reference_once(s3, reference, destination=None):
    """Hash the complete exact S3 version; HEAD metadata alone never proves bytes.

    Unversioned/null-version buckets are explicit. Future key mutation is detected
    on every restoration/full audit, not claimed impossible by this receipt.
    """
    _identity(reference)
    args = {'Bucket': reference['bucket'], 'Key': reference['key']}
    if reference.get('version_id') is not None:
        args['VersionId'] = reference['version_id']
    head = s3.head_object(**args)
    version = head.get('VersionId')
    if reference.get('etag') is not None and reference['etag'] != head.get('ETag'):
        raise ValueError('REMOTE_PINNED_ETAG_MISMATCH')
    if (reference.get('version_id') is not None or 'version_state' in reference) and version != reference.get('version_id'):
        raise ValueError('REMOTE_HEAD_VERSION_MISMATCH')
    if head.get('ContentLength') != reference['bytes']:
        raise ValueError('REMOTE_HEAD_SIZE_MISMATCH')
    if version is not None:
        args['VersionId'] = version
    if head.get('ETag'):
        args['IfMatch'] = head['ETag']
    response = s3.get_object(**args)
    body = response['Body']; temporary = None; target = Path(destination) if destination is not None else None
    primary_error = None
    try:
        if response.get('VersionId') != version:
            raise ValueError('REMOTE_GET_VERSION_MISMATCH')
        if response.get('ContentLength') != reference['bytes']:
            raise ValueError('REMOTE_GET_SIZE_MISMATCH')
        if head.get('ETag') and response.get('ETag') != head['ETag']:
            raise ValueError('REMOTE_GET_ETAG_MISMATCH')
        if target is not None:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_symlink():
                raise ValueError('CACHE_SYMLINK')
            temporary = target.with_name('.rehydrate-' + uuid.uuid4().hex)
        sha = hashlib.sha256(); size = 0
        with temporary.open('xb') if temporary is not None else contextlib.nullcontext(None) as out:
            while data := body.read(CHUNK):
                size += len(data)
                if size > reference['bytes']:
                    raise ValueError('REMOTE_STREAM_SIZE_EXCEEDED')
                sha.update(data)
                if out is not None:
                    out.write(data)
            if out is not None:
                out.flush(); os.fsync(out.fileno())
        if size != reference['bytes'] or sha.hexdigest() != reference['sha256']:
            raise ValueError('REMOTE_FULL_BYTES_MISMATCH')
        if target is not None:
            try:
                os.link(temporary, target)
            except FileExistsError:
                if target.is_symlink() or target.stat().st_size != size or digest(target) != reference['sha256']:
                    raise ValueError('CACHE_RESTORE_LOCAL_CONFLICT')
            _sync(target.parent)
        return {k: reference[k] for k in ('bucket', 'key', 'sha256', 'bytes')} | {
            'version_id': version, 'etag': response.get('ETag'),
            'version_state': 'NULL_VERSION' if version == 'null' else 'VERSIONED' if version is not None else 'UNVERSIONED',
            'verification': 'DOWNLOADED_FULL_OBJECT_SHA256',
            'mutation_limit': 'Future unversioned/null-version replacement remains possible; restoration rechecks all bytes.'}
    except BaseException as error:
        primary_error = error
        raise
    finally:
        try:
            if hasattr(body, 'close'):
                try:
                    body.close()
                except BaseException:
                    if primary_error is None:
                        raise
                    primary_error.add_note('REMOTE_BODY_CLOSE_FAILED_WHILE_PRESERVING_PRIMARY_ERROR')
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def _upload_representation(s3, config, path, sha, size, sealed=False):
    area = '/sealed-reserve/local-cache/objects/' if sealed else '/local-cache/objects/'
    reference = {'bucket': config['aws']['bucket'], 'key': config['aws']['artifact_prefix'].rstrip('/') + area + sha,
                 'sha256': sha, 'bytes': size}
    try:
        s3.head_object(Bucket=reference['bucket'], Key=reference['key'])
    except Exception as error:
        if getattr(error, 'response', {}).get('Error', {}).get('Code') not in ('404', 'NoSuchKey', 'NotFound'):
            raise
        with path.open('rb') as stream:
            try:
                s3.put_object(Bucket=reference['bucket'], Key=reference['key'], Body=stream,
                    ContentLength=size, IfNoneMatch='*', Metadata={'sha256': sha},
                    ChecksumSHA256=base64.b64encode(bytes.fromhex(sha)).decode())
            except Exception:
                # Lost ACK is reconciled only by a positive complete read below.
                pass
    return verify_remote_reference(s3, reference)


def _entry(path, root):
    return {'path': str(path.relative_to(root)), 'sha256': digest(path), 'bytes': path.stat().st_size}


def _manifest_path(root, request):
    area = 'evidence/sealed-reserve/remote-cache' if request['block'] == 'reserve' else 'evidence/remote-cache/attempts'
    identifier = request['attempt_id']
    if not isinstance(identifier, str) or Path(identifier).name != identifier or identifier in ('', '.', '..'):
        raise ValueError('CACHE_ATTEMPT_ID_INVALID')
    return contained(root, area + '/' + identifier + '/manifest.json')


def _attempt_base(root, request):
    parts = [request.get(key) for key in ('block', 'cell_id', 'attempt_id')]
    if any(not isinstance(part, str) or Path(part).name != part or part in ('', '.', '..') for part in parts):
        raise ValueError('CACHE_ATTEMPT_PATH_INVALID')
    area = 'evidence/sealed-reserve/attempts' if request['block'] == 'reserve' else 'evidence/attempts'
    return contained(root, '/'.join([area, *parts]))


def _validate_local_row(root, base, row):
    path = contained(root, row['path'])
    relative = path.relative_to(base)
    # Only declared payloads and trace aliases. Compact evidence and metadata are pinned.
    if len(relative.parts) != 2 or relative.parts[0] not in ('objects', 'trace') or path.name.endswith('.json') or path.name.endswith('.jsonl'):
        raise ValueError('CACHE_EVICTION_PATH_NOT_A_PAYLOAD')
    if row.get('encoding') not in ('raw', 'gzip'):
        raise ValueError('CACHE_ENCODING_INVALID')
    if not isinstance(row.get('bytes'), int) or row['bytes'] < 0 or len(row.get('sha256', '')) != 64:
        raise ValueError('CACHE_LOCAL_IDENTITY_INVALID')
    return path


def _assert_bytes(path, row):
    path = Path(path)
    before = path.stat()
    if before.st_size != row['bytes']:
        raise ValueError('CACHE_LOCAL_BYTES_CHANGED:' + path.name)
    identity = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
    cache_key = str(path.resolve())
    cached = _VERIFIED_LOCAL_DIGESTS.get(cache_key)
    if cached == (identity, row['sha256']):
        return
    actual = digest(path)
    after = path.stat()
    after_identity = (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)
    if actual != row['sha256'] or after_identity != identity:
        _VERIFIED_LOCAL_DIGESTS.pop(cache_key, None)
        raise ValueError('CACHE_LOCAL_BYTES_CHANGED:' + path.name)
    _VERIFIED_LOCAL_DIGESTS[cache_key] = (identity, row['sha256'])


def register_attempt(root, config, s3, base, request, outcome):
    """Prepare an immutable manifest only after this attempt's OUTCOME is durable."""
    root = Path(root).resolve()
    if policy(root, config) is None:
        return {'status': 'DISABLED'}
    if request.get('campaign_id') != config['campaign_id'] or outcome.get('attempt_id') != request['attempt_id']:
        raise ValueError('CACHE_CAMPAIGN_OR_ATTEMPT_MISMATCH')
    expected_base = _attempt_base(root, request)
    if Path(base).resolve() != expected_base:
        raise ValueError('CACHE_ATTEMPT_SCOPE_MISMATCH')
    base = expected_base
    for value in (base/'request.json', base/'artifact-index.json'):
        assert_readable(value, root, integrity_only=True)
    if json.loads((base/'request.json').read_text()) != request:
        raise ValueError('CACHE_REQUEST_BYTES_MISMATCH')
    wanted = hashlib.sha256(json_bytes(outcome)).hexdigest()
    target = _manifest_path(root, request)
    if target.exists():
        with _lock(root):
            saved = json.loads(target.read_text())
            if saved['outcome_sha256'] != wanted or saved['campaign_id'] != config['campaign_id']:
                raise ValueError('CACHE_MANIFEST_REPLAY_CONFLICT')
            binding = saved['outcome_record']
            with contained(root, saved['ledger_path']).open('rb') as stream:
                stream.seek(binding['offset']); original = stream.read(binding['bytes'])
            if len(original) != binding['bytes'] or hashlib.sha256(original).hexdigest() != binding['sha256']:
                raise ValueError('CACHE_BOUND_OUTCOME_BYTES_CHANGED')
            _register_pointer(root, root/'evidence/remote-cache/registry.jsonl', target)
            return {'status': saved['status'], 'manifest': _entry(target, root)}
    # The controller's actual ledger locator is used rather than a guessed layout.
    from controller import ledger_path
    ledger = ledger_path(root, request['block'])
    assert_readable(ledger, root, integrity_only=True)
    wanted = hashlib.sha256(json_bytes(outcome)).hexdigest()
    found = False; outcome_record = None
    with ledger.open('rb') as rows:
        while True:
            offset = rows.tell(); line = rows.readline()
            if not line:
                break
            row = json.loads(line)
            if row.get('record_type') == 'OUTCOME' and row.get('attempt_id') == request['attempt_id']:
                if found or hashlib.sha256(json_bytes(row)).hexdigest() != wanted:
                    raise ValueError('CACHE_SETTLED_OUTCOME_CONFLICT')
                outcome_record = {'offset': offset, 'bytes': len(line), 'sha256': hashlib.sha256(line).hexdigest()}
                found = True
    if not found:
        raise ValueError('CACHE_REQUIRES_DURABLE_OUTCOME')
    with _lock(root):
        target = _manifest_path(root, request)
        registry = root/'evidence/remote-cache/registry.jsonl'
        if target.exists():
            saved = json.loads(target.read_text())
            if saved['outcome_sha256'] != wanted or saved['campaign_id'] != config['campaign_id']:
                raise ValueError('CACHE_MANIFEST_REPLAY_CONFLICT')
            _register_pointer(root, registry, target)
            return {'status': saved['status'], 'manifest': _entry(target, root)}
        artifact_index_path = base/'artifact-index.json'
        artifact_index_sha256 = digest(artifact_index_path)
        index = json.loads(artifact_index_path.read_text())
        audit_path = base/'trace-audit.json'
        audit = json.loads(audit_path.read_text()) if audit_path.exists() else None
        trace = outcome.get('observation', {}).get('trace_index', {})
        complete = audit is not None and audit.get('complete') is True and trace.get('complete') is True
        rows = []; raw_objects = []; remote_only_objects = []; pinned = []; seen_paths = set()
        artifacts = {item['sha256']: item for item in index.get('artifacts', [])}
        remote_by_key = {item.get('source', {}).get('key'): item
                         for item in index.get('remote_only_trace_objects', [])
                         if isinstance(item, dict) and isinstance(item.get('remote_verification'), dict)}
        for chunk in trace.get('chunks', []):
            name = chunk.get('filename')
            if not isinstance(name, str) or Path(name).name != name or not name.endswith('.gtrace'):
                raise ValueError('CACHE_CHUNK_FILENAME_INVALID')
            artifact = artifacts.get(chunk['sha256'])
            if artifact is None:
                expected_key = request.get('artifact_prefix', '').rstrip('/') + '/trace/' + chunk['filename']
                remote_artifact = remote_by_key.get(expected_key)
                if remote_artifact is not None:
                    source = remote_artifact.get('source', {})
                    raw = remote_artifact.get('remote_verification', {})
                    if (source.get('bucket') != config['aws']['bucket'] or source.get('key') != expected_key
                            or raw.get('bucket') != config['aws']['bucket'] or raw.get('key') != expected_key
                            or raw.get('sha256') != chunk['sha256'] or raw.get('bytes') != chunk['bytes']
                            or raw.get('verification') != 'DOWNLOADED_FULL_OBJECT_SHA256'
                            or remote_artifact.get('storage') != 'REMOTE_ONLY'
                            or remote_artifact.get('local_path') is not None
                            or remote_artifact.get('local_sha256') is not None
                            or remote_artifact.get('local_bytes') is not None):
                        raise ValueError('CACHE_REMOTE_ONLY_TRACE_PROOF_MISMATCH')
                    _identity(raw)
                    remote_only_objects.append(raw)
                    raw_objects.append(raw)
                    continue
                if complete:
                    raise ValueError('CACHE_COMPLETE_TRACE_ARTIFACT_MAPPING_MISSING')
                continue  # Incomplete traces remain incomplete; never infer their missing bytes.
            original = contained(root, artifact['path'])
            encoding = 'gzip' if artifact.get('compression') else 'raw'
            local_sha = artifact['compression']['compressed_sha256'] if encoding == 'gzip' else chunk['sha256']
            local_size = artifact['compression']['compressed_bytes'] if encoding == 'gzip' else chunk['bytes']
            paths = [original, base/'trace'/(name + ('.gz' if encoding == 'gzip' else ''))]
            if complete and any(not path.exists() for path in paths):
                raise ValueError('CACHE_COMPLETE_TRACE_LOCAL_REPRESENTATION_MISSING')
            # A surviving pre-compression alias is registered separately, never blindly removed.
            if encoding == 'gzip' and (base/'trace'/name).exists():
                paths.append(base/'trace'/name)
            local_rows = []
            for path in paths:
                if not path.exists() or str(path) in seen_paths:
                    continue
                seen_paths.add(str(path))
                raw_alias = encoding == 'gzip' and path.suffix != '.gz'
                row = {'path': str(path.relative_to(root)), 'bytes': chunk['bytes'] if raw_alias else local_size,
                       'sha256': chunk['sha256'] if raw_alias else local_sha, 'encoding': 'raw' if raw_alias else encoding}
                _validate_local_row(root, base, row); _assert_bytes(path, row)
                local_rows.append(row)
            if not complete:
                pinned.extend(dict(row, reason='INCOMPLETE_OR_UNAUDITED_TRACE') for row in local_rows)
                continue
            source = artifact.get('source', {})
            bucket = source.get('bucket', config['aws']['bucket']); key = source.get('key', source.get('s3_key'))
            prefix = request.get('artifact_prefix', '').rstrip('/') + '/trace/'
            if bucket != config['aws']['bucket'] or not key or not key.startswith(prefix) or not prefix.startswith(config['aws']['artifact_prefix'].rstrip('/') + '/'):
                raise ValueError('CACHE_RAW_SOURCE_OUTSIDE_CURRENT_ATTEMPT')
            # Settlement already performed a full GET and SHA-256 verification
            # before the OUTCOME was appended. Reuse that immutable, artifact-index-
            # bound receipt instead of downloading the same raw chunk a second time.
            raw = artifact.get('remote_verification')
            if not isinstance(raw, dict) or raw.get('verification') != 'DOWNLOADED_FULL_OBJECT_SHA256':
                raise ValueError('CACHE_SETTLEMENT_FULL_READ_RECEIPT_MISSING')
            _identity(raw)
            if (raw.get('bucket') != bucket or raw.get('key') != key
                    or raw.get('sha256') != chunk['sha256'] or raw.get('bytes') != chunk['bytes']
                    or raw.get('version_id') != source.get('version_id')
                    or raw.get('etag') != source.get('etag')
                    or raw.get('version_state') != source.get('version_state')):
                raise ValueError('CACHE_SETTLEMENT_FULL_READ_RECEIPT_MISMATCH')
            raw_objects.append(raw)
            for row in local_rows:
                if row['encoding'] == 'raw':
                    remote = raw
                else:
                    # Gzip is a derived local cache representation. Keep the
                    # original bytes as the sole remote authority; rehydrate by
                    # downloading and verifying those bytes, then deterministically
                    # rebuilding gzip. This avoids a duplicate S3 object per chunk.
                    metadata = artifact.get('compression')
                    if not isinstance(metadata, dict):
                        raise ValueError('CACHE_COMPRESSED_REPRESENTATION_METADATA_MISSING')
                    verify_compressed(original, metadata)
                    if (metadata.get('compressed_sha256') != row['sha256']
                            or metadata.get('compressed_bytes') != row['bytes']
                            or metadata.get('decoded_sha256') != raw['sha256']
                            or metadata.get('decoded_bytes') != raw['bytes']):
                        raise ValueError('CACHE_COMPRESSED_REPRESENTATION_IDENTITY_MISMATCH')
                    rows.append(dict(row, remote=raw, original_remote=raw,
                                     rebuild_method='GZIP_FROM_ORIGINAL_V1', compression=metadata))
                    continue
                rows.append(dict(row, remote=remote, original_remote=raw))
        # Retained helper uploads are distinct S3 objects. They are covered by
        # the helper journal and in-region supplemental full-GET proof, but are
        # not local cache representations and are never evicted here.
        chunk_identity = {(row.get('sha256'), row.get('bytes')) for row in trace.get('chunks', [])}
        seen_remote_keys = {(row.get('bucket'), row.get('key'), row.get('version_id')) for row in raw_objects}
        for remote_artifact in index.get('remote_only_trace_objects', []):
            if not isinstance(remote_artifact, dict):
                raise ValueError('CACHE_REMOTE_ONLY_ARTIFACT_SHAPE')
            source = remote_artifact.get('source', {}); raw = remote_artifact.get('remote_verification', {})
            key = source.get('key')
            if not isinstance(key, str) or '/trace/retained-chunks/' not in key:
                continue
            if (not key.startswith(request.get('artifact_prefix', '').rstrip('/') + '/trace/retained-chunks/')
                    or remote_artifact.get('storage') != 'REMOTE_ONLY'
                    or remote_artifact.get('local_path') is not None
                    or raw.get('verification') != 'DOWNLOADED_FULL_OBJECT_SHA256'
                    or raw.get('bucket') != config['aws']['bucket'] or raw.get('key') != key
                    or (raw.get('sha256'), raw.get('bytes')) not in chunk_identity):
                raise ValueError('CACHE_REMOTE_ONLY_SUPPLEMENTAL_PROOF_MISMATCH')
            _identity(raw)
            identity = (raw['bucket'], raw['key'], raw.get('version_id'))
            if identity not in seen_remote_keys:
                raw_objects.append(raw); remote_only_objects.append(raw); seen_remote_keys.add(identity)
        # Salvaged orphan chunks have no complete trace audit and are explicitly pinned.
        if not trace.get('chunks'):
            for artifact in index.get('artifacts', []):
                source = artifact.get('source', {})
                if str(source.get('key', source.get('s3_key', ''))).endswith('.gtrace'):
                    path = contained(root, artifact['path'])
                    if path.exists():
                        pinned.append(dict(_entry(path, root), encoding='raw', reason='INCOMPLETE_OR_UNAUDITED_TRACE'))
        if digest(artifact_index_path) != artifact_index_sha256:
            raise ValueError('CACHE_ARTIFACT_INDEX_CHANGED_DURING_REGISTRATION')
        remote_audit = index.get('trace_auditor_receipt')
        if remote_only_objects and (not isinstance(remote_audit, dict)
                or not remote_audit.get('path') or not remote_audit.get('sha256')):
            raise ValueError('CACHE_REMOTE_AUDITOR_RECEIPT_MISSING')
        cache_status = ('VERIFIED_MANAGED_AND_REMOTE_TRACE' if rows and remote_only_objects
                        else 'VERIFIED_MANAGED_TRACE' if rows
                        else 'REMOTE_ONLY_TRACE_BYTES_VERIFIED' if remote_only_objects
                        else 'PINNED_OR_NO_TRACE_PAYLOAD')
        value = {'schema_version': 2 if remote_only_objects else 1, 'contract': CONTRACT, 'campaign_id': config['campaign_id'],
            'attempt_id': request['attempt_id'], 'block': request['block'], 'attempt_path': str(base.relative_to(root)),
            'status': cache_status,
            'outcome_sha256': wanted, 'outcome_record': outcome_record, 'ledger_path': str(ledger.relative_to(root)),
            'request': _entry(base/'request.json', root), 'artifact_index': _entry(base/'artifact-index.json', root),
            'trace_audit': _entry(audit_path, root) if audit_path.exists() else None,
            'approval': {'path': config['local_archive_cache']['approval_path'], 'sha256': config['local_archive_cache']['approval_sha256']},
            'local_files': rows, 'raw_remote_objects': raw_objects,
            'remote_only_objects': remote_only_objects,
            'remote_auditor_receipt': remote_audit,
            'pinned_files': pinned,
            'scope': 'Trace payload cache only; all compact analysis records and incomplete traces remain local.'}
        atomic_create_json(target, value)
        _register_pointer(root, registry, target)
        return {'status': value['status'], 'manifest': _entry(target, root)}


def _register_pointer(root, registry, target):
    pointer = _entry(target, root)
    if registry.exists():
        for line in registry.read_text().splitlines():
            existing = json.loads(line)
            if existing['path'] == pointer['path']:
                if existing != pointer:
                    raise ValueError('CACHE_REGISTRY_MANIFEST_CONFLICT')
                return
    append_jsonl(registry, pointer)


def _typed_partial_not_run(root, record, artifact_index, audit, original):
    """Recognize only a query-correct, explicitly NOT_RUN partial byte audit.

    This does not make the attempt complete or eligible. It lets independently
    verified chunk references remain visible and pinned while the settled query
    remains failed for qualification.
    """
    try:
        outcome = json.loads(original)
        qualification = outcome.get('qualification') or {}
        observation = outcome.get('observation') or {}
        trace = observation.get('trace_index') or {}
        request = json.loads(contained(root, record['request']['path']).read_text())
        receipt_ref = artifact_index.get('trace_auditor_receipt')
        receipt_path = contained(root, receipt_ref['path'])
        receipt = json.loads(receipt_path.read_text())
    except (KeyError, TypeError, ValueError, OSError, json.JSONDecodeError):
        return False

    # Exact typed failure state. Other incomplete or corrupt audits keep the
    # existing fail-closed CACHE_REMOTE_ONLY_BYTE_PROOF_INCOMPLETE behavior.
    if not (audit.get('complete') is False
            and audit.get('full_get_proof_complete') is False
            and audit.get('trace_integrity_status') == 'NOT_RUN'
            and audit.get('errors') == ['TRACE_AUDIT_NOT_RUN']
            and audit.get('identity_coverage') == {
                'complete': False, 'errors': ['TRACE_AUDIT_NOT_RUN']}
            and qualification.get('query_correct') is True
            and qualification.get('benchmark_eligible') is False
            and observation.get('query_correct') is True
            and outcome.get('record_type') == 'OUTCOME'
            and outcome.get('attempt_id') == record.get('attempt_id')
            and request.get('attempt_id') == record.get('attempt_id')
            and receipt.get('byte_verification_complete') is False
            and receipt.get('trace_integrity_status') == 'NOT_RUN'
            and receipt.get('trace_audit') is None
            and isinstance(receipt.get('session_id'), str)
            and isinstance(receipt.get('job_number'), int)
            and isinstance(receipt.get('manifest_sha256'), str)):
        return False

    chunks = trace.get('chunks')
    if not isinstance(chunks, list) or not chunks:
        return False
    prefix = request.get('artifact_prefix', '').rstrip('/') + '/trace/'
    expected = {}
    for chunk in chunks:
        if not isinstance(chunk, dict):
            return False
        name, sha, size = chunk.get('filename'), chunk.get('sha256'), chunk.get('bytes')
        if (not isinstance(name, str) or '/' in name or name in ('', '.', '..')
                or not isinstance(sha, str) or len(sha) != 64
                or isinstance(size, bool) or not isinstance(size, int) or size < 0):
            return False
        key = prefix + name
        if key in expected:
            return False
        expected[key] = (sha, size)

    # A partial proof must be a strict subset of the settled index, each item
    # full-GET proven by the exact session job receipt. Never infer proof from
    # a HEAD response, a count, or an unrelated key with matching bytes.
    indexed = {row.get('source', {}).get('key'): row
               for row in artifact_index.get('remote_only_trace_objects', [])
               if isinstance(row, dict) and row.get('storage') == 'REMOTE_ONLY'}
    if len(indexed) != len(record.get('remote_only_objects', [])):
        return False
    receipt_objects = {row.get('key'): row for row in receipt.get('objects', [])
                       if isinstance(row, dict)}
    if len(receipt_objects) != len(receipt.get('objects', [])):
        return False
    seen = set()
    for proof in record.get('remote_only_objects', []):
        try:
            _identity(proof)
            key = proof['key']
            expected_sha, expected_bytes = expected[key]
            artifact = indexed[key]
            source = artifact['source']
            indexed_proof = artifact['remote_verification']
            receipt_proof = receipt_objects[key]
        except (KeyError, TypeError, ValueError):
            return False
        if key in seen:
            return False
        seen.add(key)
        if (proof.get('verification') != 'DOWNLOADED_FULL_OBJECT_SHA256'
                or proof.get('sha256') != expected_sha or proof.get('bytes') != expected_bytes
                or proof.get('bucket') != request.get('artifact_bucket')
                or source.get('bucket') != proof.get('bucket') or source.get('key') != key
                or source.get('version_id') != proof.get('version_id')
                or source.get('etag') != proof.get('etag')
                or source.get('version_state') != proof.get('version_state')
                or indexed_proof != proof
                or artifact.get('storage') != 'REMOTE_ONLY'
                or artifact.get('local_path') is not None
                or receipt_proof.get('verification') != 'DOWNLOADED_FULL_OBJECT_SHA256'
                or receipt_proof.get('sha256') != expected_sha
                or receipt_proof.get('bytes') != expected_bytes
                or receipt_proof.get('expected_sha256') != expected_sha
                or receipt_proof.get('expected_bytes') != expected_bytes
                or receipt_proof.get('bucket') != proof.get('bucket')
                or receipt_proof.get('version_id') != proof.get('version_id')
                or receipt_proof.get('etag') != proof.get('etag')
                or receipt_proof.get('version_state') != proof.get('version_state')
                or proof.get('verification_service') != receipt.get('auditor')):
            return False
        session = artifact.get('auditor_session') or {}
        if (session.get('session_id') != receipt.get('session_id')
                or session.get('job_number') != receipt.get('job_number')
                or session.get('manifest_sha256') != receipt.get('manifest_sha256')):
            return False
    return bool(seen) and len(seen) < len(expected)


def _manifests(root, integrity_only=True, active_only=False):
    root = Path(root).resolve(); path = contained(root, 'evidence/remote-cache/registry.jsonl')
    if not path.exists():
        return []
    result = []; seen = set()
    for line in path.read_text().splitlines():
        pointer = json.loads(line); target = contained(root, pointer['path'])
        if target in seen:
            raise ValueError('CACHE_DUPLICATE_REGISTRY_POINTER')
        seen.add(target)
        if active_only and _known_absent(root, pointer):
            continue
        assert_readable(target, root, integrity_only=integrity_only)
        _assert_bytes(target, pointer)
        record = json.loads(target.read_text())
        if record.get('contract') != CONTRACT:
            raise ValueError('CACHE_MANIFEST_CONTRACT_MISMATCH')
        ledger = contained(root, record['ledger_path'])
        assert_readable(ledger, root, integrity_only=True)
        bound_record = record['outcome_record']
        with ledger.open('rb') as stream:
            stream.seek(bound_record['offset']); original = stream.read(bound_record['bytes'])
        if len(original) != bound_record['bytes'] or hashlib.sha256(original).hexdigest() != bound_record['sha256']:
            raise ValueError('CACHE_BOUND_OUTCOME_BYTES_CHANGED')
        base = contained(root, record['attempt_path'])
        if base != _attempt_base(root, {'block': record['block'], 'cell_id': base.parent.name, 'attempt_id': record['attempt_id']}):
            raise ValueError('CACHE_MANIFEST_ATTEMPT_PATH_MISMATCH')
        for field in ('request', 'artifact_index', 'trace_audit', 'approval'):
            binding = record.get(field)
            if binding:
                bound = contained(root, binding['path'])
                assert_readable(bound, root, integrity_only=integrity_only)
                if digest(bound) != binding['sha256']:
                    raise ValueError('CACHE_MANIFEST_EVIDENCE_CHANGED')
        remote_audit = record.get('remote_auditor_receipt')
        if remote_audit:
            bound = contained(root, remote_audit['path'])
            assert_readable(bound, root, integrity_only=integrity_only)
            if digest(bound) != remote_audit['sha256']:
                raise ValueError('CACHE_REMOTE_AUDITOR_EVIDENCE_CHANGED')
        artifact_index = json.loads(contained(root, record['artifact_index']['path']).read_text())
        indexed_remote = artifact_index.get('remote_only_trace_objects', [])
        partial_not_run = False
        audit_value = (json.loads(contained(root, record['trace_audit']['path']).read_text())
                       if record.get('trace_audit') else None)
        if record.get('remote_only_objects'):
            indexed_proofs = [row.get('remote_verification') for row in indexed_remote
                              if isinstance(row, dict) and row.get('storage') == 'REMOTE_ONLY']
            if indexed_proofs != record['remote_only_objects']:
                raise ValueError('CACHE_REMOTE_ONLY_PROOF_INDEX_MISMATCH')
            if not audit_value or audit_value.get('full_get_proof_complete') is not True:
                partial_not_run = bool(audit_value and _typed_partial_not_run(
                    root, record, artifact_index, audit_value, original))
                if not partial_not_run:
                    raise ValueError('CACHE_REMOTE_ONLY_BYTE_PROOF_INCOMPLETE')
        if partial_not_run:
            # Private derived state only; the immutable historical manifest and
            # outcome are not rewritten. Cache accounting treats any associated
            # local bytes as pinned, never as evictable complete-trace copies.
            record['_derived_partial_not_run'] = True
        for raw in record.get('remote_only_objects', []):
            _identity(raw)
            if raw.get('verification') != 'DOWNLOADED_FULL_OBJECT_SHA256':
                raise ValueError('CACHE_REMOTE_ONLY_FULL_GET_NOT_VERIFIED')
            request = json.loads(contained(root, record['request']['path']).read_text())
            expected_prefix = request.get('artifact_prefix', '').rstrip('/') + '/trace/'
            if raw.get('key') is None or not raw['key'].startswith(expected_prefix):
                raise ValueError('CACHE_REMOTE_ONLY_OBJECT_SCOPE_INVALID')
        if record['local_files'] and not partial_not_run and (not record['trace_audit'] or audit_value.get('complete') is not True):
            raise ValueError('CACHE_TRACE_AUDIT_NOT_COMPLETE')
        for row in record['local_files']:
            _validate_local_row(root, base, row)
            for remote in (row['remote'], row['original_remote']):
                _identity(remote)
                if remote.get('verification') != 'DOWNLOADED_FULL_OBJECT_SHA256':
                    raise ValueError('CACHE_REMOTE_FULL_READ_NOT_VERIFIED')
            if row.get('rebuild_method') == 'GZIP_FROM_ORIGINAL_V1':
                metadata = row.get('compression') or {}
                if (row['encoding'] != 'gzip' or row['remote'] != row['original_remote']
                        or metadata.get('format') != 'gzip'
                        or metadata.get('compressed_sha256') != row['sha256']
                        or metadata.get('compressed_bytes') != row['bytes']
                        or metadata.get('decoded_sha256') != row['original_remote']['sha256']
                        or metadata.get('decoded_bytes') != row['original_remote']['bytes']):
                    raise ValueError('CACHE_LOCAL_REMOTE_IDENTITY_MISMATCH')
            elif row.get('rebuild_method') is None:
                if row['remote']['sha256'] != row['sha256'] or row['remote']['bytes'] != row['bytes']:
                    raise ValueError('CACHE_LOCAL_REMOTE_IDENTITY_MISMATCH')
            else:
                raise ValueError('CACHE_REBUILD_METHOD_UNSUPPORTED')
        # A missing file is lawful only if its exact removal had a durable intent.
        authorized = set()
        for intent_path in (target.parent/'transactions').glob('*/intent.json'):
            intent = json.loads(intent_path.read_text())
            if intent.get('operation') != 'EVICT_VERIFIED_TRACE_COPIES' or intent.get('manifest_sha256') != pointer['sha256'] or intent.get('files') != record['local_files']:
                raise ValueError('CACHE_EVICTION_INTENT_CONFLICT')
            authorized.update(row['path'] for row in intent['files'])
        for row in record['local_files']:
            if not contained(root, row['path']).exists() and row['path'] not in authorized:
                raise ValueError('CACHE_UNRECORDED_LOCAL_DATA_LOSS')
        result.append((pointer, record))
    return result


def external_references(root, integrity_only=True):
    rows = []; paths = set()
    for pointer, record in _manifests(root, integrity_only):
        for row in record['local_files']:
            if row['path'] in paths:
                raise ValueError('CACHE_DUPLICATE_LOCAL_PATH')
            paths.add(row['path']); rows.append(dict(row, manifest=pointer))
    # Dataset objects are a separate external-reference family: they are bound
    # by the frozen dataset manifest and full-read input index, not trace-cache
    # manifests. They are deliberately not counted as trace raw objects.
    from input_archive import external_references as dataset_external_references
    for row in dataset_external_references(root):
        if row['path'] in paths:
            raise ValueError('CACHE_DUPLICATE_LOCAL_PATH')
        paths.add(row['path']); rows.append(row)
    return rows


def raw_remote_objects(root, integrity_only=True):
    unique = {}
    for _, record in _manifests(root, integrity_only):
        for row in record['raw_remote_objects']:
            key = (row['bucket'], row['key'], row.get('version_id'))
            if key in unique and unique[key] != row:
                raise ValueError('CACHE_RAW_REMOTE_IDENTITY_CONFLICT')
            unique[key] = row
    return list(unique.values())


def validate_reference(root, item, integrity_only=True):
    matches = [row for row in external_references(root, integrity_only) if row['path'] == item['path']]
    if len(matches) != 1 or matches[0] != item:
        raise ValueError('CACHE_EXTERNAL_REFERENCE_NOT_BOUND')
    return item


def _local_usage(root, manifests):
    seen = set(); total = 0; pinned = 0
    for _, record in manifests:
        partial = record.get('_derived_partial_not_run', False)
        for is_pinned, rows in ((partial, record['local_files']), (True, record['pinned_files'])):
            for row in rows:
                path = contained(root, row['path'])
                if not path.exists():
                    if is_pinned:
                        raise CacheHoldError('CACHE_PINNED_PAYLOAD_MISSING')
                    continue
                stat = path.stat(); identity = (stat.st_dev, stat.st_ino)
                if identity not in seen:
                    seen.add(identity); total += stat.st_size
                    if is_pinned:
                        pinned += stat.st_size
    from input_archive import external_references as dataset_external_references
    for row in dataset_external_references(root):
        path = contained(root, row['path'])
        if path.is_symlink():
            raise ValueError('CACHE_SYMLINK')
        if path.exists():
            _assert_bytes(path, row)
            stat = path.stat(); identity = (stat.st_dev, stat.st_ino)
            if identity not in seen:
                seen.add(identity); total += stat.st_size
    return total, pinned


def _evict(root, pointer, record):
    """Intent is durable before any unlink; interrupted transactions are replayable."""
    if record.get('_derived_partial_not_run'):
        raise CacheHoldError('CACHE_PARTIAL_TRACE_REPRESENTATIONS_PINNED')
    manifest = contained(root, pointer['path']); folder = manifest.parent/'transactions'
    folder.mkdir(parents=True, exist_ok=True)
    pending = [p for p in sorted(folder.glob('*/intent.json')) if not (p.parent/'terminal.json').exists()]
    if len(pending) > 1:
        raise ValueError('CACHE_MULTIPLE_PENDING_EVICTIONS')
    if pending:
        intent_path = pending[0]; intent = json.loads(intent_path.read_text())
        if intent['manifest_sha256'] != pointer['sha256'] or intent['files'] != record['local_files']:
            raise ValueError('CACHE_EVICTION_INTENT_CONFLICT')
    else:
        intent_path = folder/uuid.uuid4().hex/'intent.json'
        intent = {'operation': 'EVICT_VERIFIED_TRACE_COPIES', 'manifest_sha256': pointer['sha256'],
                  'files': record['local_files'], 'raw_originals_deleted': False}
        atomic_create_json(intent_path, intent)
    removed = 0; touched = set()
    # Verify every remaining path before removing the first one.
    for row in intent['files']:
        path = _validate_local_row(root, contained(root, record['attempt_path']), row)
        if path.exists():
            _assert_bytes(path, row)
    for row in intent['files']:
        path = contained(root, row['path'])
        if path.exists():
            path.unlink(); touched.add(path.parent); removed += 1
    for directory in touched:
        _sync(directory)
    terminal = intent_path.parent/'terminal.json'
    atomic_create_json(terminal, {'status': 'EVICTION_COMPLETE', 'manifest_sha256': pointer['sha256'],
        'paths_now_absent': len(intent['files']), 'raw_originals_deleted': False})
    return terminal, removed


ORIGINAL_PROOF_ALLOCATION_PATH='evidence/cache/original-proof-pool-allocation.json'
ORIGINAL_PROOF_POOL='evidence/cache/original-proof-get-v1'
ORIGINAL_PROOF_RESERVED_BYTES=536870912
ORIGINAL_APPROVED_TOTAL_BYTES=17179869184
ORIGINAL_MIN_FREE_BYTES=51539607552

def original_proof_pool_usage(root):
    """Count every owned body/partial/metadata byte; never evict proof objects."""
    root=Path(root).resolve();pool=contained(root,ORIGINAL_PROOF_POOL)
    allocation=contained(root,ORIGINAL_PROOF_ALLOCATION_PATH)
    if allocation.is_symlink():raise CacheHoldError('PROOF_ALLOCATION_SYMLINK')
    metadata_bytes=allocation.stat().st_size if allocation.exists() else 0
    if not pool.exists():return metadata_bytes
    if pool.is_symlink() or not pool.is_dir():raise CacheHoldError('PROOF_POOL_SYMLINK_OR_FORMAT')
    total=metadata_bytes;count=0
    for directory,names,files in os.walk(pool,followlinks=False):
        if names:raise CacheHoldError('PROOF_POOL_UNEXPECTED_SUBDIRECTORY')
        for name in names+files:
            path=Path(directory)/name
            if path.is_symlink():raise CacheHoldError('PROOF_POOL_SYMLINK')
        for name in files:
            path=Path(directory)/name;stat=path.stat();count+=1
            if not path.is_file() or stat.st_nlink!=1:raise CacheHoldError('PROOF_POOL_NONREGULAR_OR_LINKED')
            total+=stat.st_size
            if count>10000 or total>ORIGINAL_PROOF_RESERVED_BYTES:raise CacheHoldError('PROOF_POOL_BOUND_EXCEEDED')
    return total

def original_proof_allocation(root,value):
    root=Path(root).resolve();path=contained(root,ORIGINAL_PROOF_ALLOCATION_PATH);actual=original_proof_pool_usage(root)
    if not path.exists():
        if (root/ORIGINAL_PROOF_POOL).exists():raise CacheHoldError('PROOF_POOL_WITHOUT_RESERVATION')
        return {'approved_total_bytes':value['max_bytes'],'trace_allowance_bytes':value['max_bytes'],'proof_reserved_bytes':0,'proof_actual_bytes':0}
    if path.is_symlink():raise CacheHoldError('PROOF_ALLOCATION_SYMLINK')
    document=json.loads(path.read_bytes())
    expected={'schema_version':1,'status':'SAME_TOTAL_ORIGINAL_PROOF_POOL_RESERVED','approved_total_bytes':ORIGINAL_APPROVED_TOTAL_BYTES,'trace_allowance_bytes':ORIGINAL_APPROVED_TOTAL_BYTES-ORIGINAL_PROOF_RESERVED_BYTES,'proof_reserved_bytes':ORIGINAL_PROOF_RESERVED_BYTES,'min_free_bytes':ORIGINAL_MIN_FREE_BYTES,'proof_pool':ORIGINAL_PROOF_POOL,'unknown_eviction_authorized':False}
    if document!=expected or value['max_bytes']!=ORIGINAL_APPROVED_TOTAL_BYTES or value['min_free_bytes']!=ORIGINAL_MIN_FREE_BYTES:raise CacheHoldError('PROOF_ALLOCATION_POLICY_MISMATCH')
    return {'approved_total_bytes':value['max_bytes'],'trace_allowance_bytes':document['trace_allowance_bytes'],'proof_reserved_bytes':document['proof_reserved_bytes'],'proof_actual_bytes':actual}

def original_proof_reservation_document():
    return {'schema_version':1,'status':'SAME_TOTAL_ORIGINAL_PROOF_POOL_RESERVED','approved_total_bytes':ORIGINAL_APPROVED_TOTAL_BYTES,'trace_allowance_bytes':ORIGINAL_APPROVED_TOTAL_BYTES-ORIGINAL_PROOF_RESERVED_BYTES,'proof_reserved_bytes':ORIGINAL_PROOF_RESERVED_BYTES,'min_free_bytes':ORIGINAL_MIN_FREE_BYTES,'proof_pool':ORIGINAL_PROOF_POOL,'unknown_eviction_authorized':False}

def enforce_cache(root, config, s3=None):
    """Evict registered complete traces oldest first; leave queries/ledgers unchanged."""
    root = Path(root).resolve(); value = policy(root, config)
    if value is None:
        return {'status': 'DISABLED'}
    with _lock(root):
        allocation=original_proof_allocation(root,value);value=dict(value,max_bytes=allocation['trace_allowance_bytes'])
        manifests = _manifests(root, True, active_only=True); receipts = []
        # Recover incomplete transactions even when the current size is under cap.
        for pointer, record in manifests:
            folder = contained(root, pointer['path']).parent/'transactions'
            if any(not (p.parent/'terminal.json').exists() for p in folder.glob('*/intent.json')):
                terminal, _ = _evict(root, pointer, record); receipts.append(terminal)
        total, pinned = _local_usage(root, manifests)
        for pointer, record in manifests:
            free = shutil.disk_usage(root).free
            if total <= value['max_bytes'] and free >= value['min_free_bytes']:
                break
            if (record.get('_derived_partial_not_run') or not record['local_files']
                    or not any(contained(root, row['path']).exists() for row in record['local_files'])):
                continue
            terminal, _ = _evict(root, pointer, record); receipts.append(terminal)
            total, pinned = _local_usage(root, manifests)
        for pointer, record in manifests:
            _remember_absent(root, pointer, record)
        free = shutil.disk_usage(root).free
        if total > value['max_bytes'] or free < value['min_free_bytes']:
            raise CacheHoldError('LOCAL_ARCHIVE_CACHE_HOLD: pinned/noncache storage or headroom prevents dispatch; original attempts remain settled')
        return {'status': 'CACHE_WITHIN_POLICY', 'managed_local_bytes': total, 'pinned_trace_bytes': pinned,
                'free_bytes': free, 'max_bytes': value['max_bytes'], 'scope': 'MANAGED_TRACE_AND_DATASET_PAYLOADS',
                'approved_total_max_bytes':allocation['approved_total_bytes'],'proof_reserved_bytes':allocation['proof_reserved_bytes'],'proof_actual_bytes':allocation['proof_actual_bytes'],'combined_actual_bytes':total+allocation['proof_actual_bytes'],
                'artifact_paths': receipts}


def rehydrate(root, config, s3, paths=None, attempt_id=None, integrity_only=False, unseal=None):
    """Restore exact original local representations; never grant reserve outcome access."""
    root = Path(root).resolve(); value = policy(root, config)
    if value is None:
        raise ValueError('CACHE_REHYDRATION_PROFILE_DISABLED')
    with _lock(root):
        allocation=original_proof_allocation(root,value);value=dict(value,max_bytes=allocation['trace_allowance_bytes'])
        manifests = _manifests(root, True)
        selected = [(pointer, record) for pointer, record in manifests if attempt_id is None or record['attempt_id'] == attempt_id]
        rows = [dict(row, manifest=pointer) for pointer, record in selected for row in record['local_files']
                if paths is None or row['path'] in paths]
        if paths is not None and set(paths) != {row['path'] for row in rows}:
            raise ValueError('CACHE_REHYDRATE_PATH_NOT_REGISTERED')
        if attempt_id is not None and not selected:
            raise ValueError('CACHE_REHYDRATE_ATTEMPT_NOT_REGISTERED')
        for row in rows:
            assert_readable(contained(root, row['path']), root, integrity_only=integrity_only, unseal=unseal)
        # Restoring an entire archive at once would defeat the approved bound.
        # Callers should select one attempt or a bounded list of raw representations.
        selected_sizes = {row['sha256']: row['bytes'] for row in rows}
        if sum(selected_sizes.values()) > value['max_bytes']:
            raise CacheHoldError('CACHE_REHYDRATE_SELECTION_EXCEEDS_CAP')
        selected_paths = {row['path'] for row in rows}
        missing = {row['sha256']: row['bytes'] for row in rows if not contained(root, row['path']).exists()}
        existing_selected = {row['sha256'] for row in rows if contained(root, row['path']).exists()}
        needed = sum(size for sha, size in missing.items() if sha not in existing_selected)
        total, _ = _local_usage(root, manifests)
        for pointer, record in manifests:
            if total + needed <= value['max_bytes']:
                break
            if (record.get('_derived_partial_not_run') or not record['local_files']
                    or selected_paths.intersection(row['path'] for row in record['local_files'])):
                continue
            _evict(root, pointer, record)
            total, _ = _local_usage(root, manifests)
        if total + needed > value['max_bytes']:
            raise CacheHoldError('CACHE_REHYDRATE_PINNED_CAP_HOLD')
        # Reserve transaction details stay under the sealed prefix; no timings printed.
        sealed = any('sealed-reserve' in Path(row['path']).parts for row in rows)
        area = 'evidence/sealed-reserve/remote-cache/rehydration' if sealed else 'evidence/remote-cache/rehydration'
        receipt_dir = root/area/uuid.uuid4().hex
        atomic_create_json(receipt_dir/'intent.json', {'operation': 'REHYDRATE_EXACT_REPRESENTATIONS',
            'integrity_only': integrity_only, 'references': rows})
        # Prefill every existing alias before restoring the first missing one.
        # Otherwise an earlier absent alias could allocate a second inode even
        # though the capacity calculation correctly recognized its later alias.
        restored = {}; restored_count = 0
        for row in rows:
            path = contained(root, row['path'])
            if path.exists():
                _assert_bytes(path, row); restored.setdefault(row['sha256'], path)
        try:
            for row in rows:
                path = contained(root, row['path'])
                if path.exists():
                    _assert_bytes(path, row); restored.setdefault(row['sha256'], path); continue
                if row['sha256'] in restored:
                    path.parent.mkdir(parents=True, exist_ok=True); os.link(restored[row['sha256']], path); _sync(path.parent)
                else:
                    if shutil.disk_usage(root).free < value['min_free_bytes'] + row['bytes']:
                        raise CacheHoldError('CACHE_REHYDRATION_DISK_GUARD')
                    if row.get('rebuild_method') == 'GZIP_FROM_ORIGINAL_V1':
                        import tempfile
                        from archive import compress_lossless
                        with tempfile.TemporaryDirectory(prefix='.rehydrate-gzip-', dir=path.parent) as temporary_dir:
                            raw_path = Path(temporary_dir) / 'original'
                            verify_remote_reference(s3, row['original_remote'], raw_path)
                            rebuilt, metadata = compress_lossless(
                                raw_path, row['original_remote']['sha256'], row['original_remote']['bytes'])
                            verify_compressed(rebuilt, row['compression'])
                            if metadata != row['compression']:
                                raise ValueError('CACHE_GZIP_REBUILD_METADATA_MISMATCH')
                            try:
                                os.link(rebuilt, path)
                            except FileExistsError:
                                if path.is_symlink() or path.stat().st_size != row['bytes'] or digest(path) != row['sha256']:
                                    raise ValueError('CACHE_RESTORE_LOCAL_CONFLICT')
                            _sync(path.parent)
                    else:
                        verify_remote_reference(s3, row['remote'], path)
                    restored[row['sha256']] = path
                restored_count += 1
            terminal = receipt_dir/'terminal.json'
            atomic_create_json(terminal, {'status': 'REHYDRATED_VERIFIED', 'integrity_only': integrity_only,
                'restored_path_count': restored_count, 'requested_path_count': len(rows),
                'scope': 'Explicit temporary pin for caller audit; call enforce_cache after consumer finishes.'})
        except Exception as error:
            atomic_create_json(receipt_dir/'terminal.json', {'status': 'REHYDRATION_INCOMPLETE',
                'integrity_only': integrity_only, 'error_type': type(error).__name__,
                'recovery': 'Verified prior restored paths are retained; exact request may be retried.'})
            raise
        return {'status': 'REHYDRATED_VERIFIED', 'integrity_only': integrity_only,
                'artifact_paths': [terminal]}
