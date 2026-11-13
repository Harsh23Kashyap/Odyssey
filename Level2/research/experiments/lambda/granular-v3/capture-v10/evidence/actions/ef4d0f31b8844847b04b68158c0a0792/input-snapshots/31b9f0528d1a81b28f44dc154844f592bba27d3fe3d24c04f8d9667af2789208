"""Join helper evidence produced after the worker response, without reinvoking.

The raw receipt and sampler remain in their block's archive. This join reads
identity/integrity fields; it does not summarize reserve timing observations.
"""
import hashlib
import json
import re
import time

from actions import atomic_create_json, digest


RECEIPT_CAP = 512 * 1024
SAMPLE_ROW_CAP = 512 * 1024
RETENTION_ROW_CAP = 16 * 1024
RETENTION_FILE_CAP = 16 * 1024 * 1024
CHUNK_COUNT_CAP = 2048


def audit_retained_chunks(path, index, request):
    """Validate raw preservation independently of successful trace delivery.

    Reads one bounded journal row at a time. A retained raw chunk preserves
    failure evidence; it cannot repair a failed original sink or trace.
    """
    chunks = index.get('chunks')
    if not isinstance(chunks, list) or len(chunks) > CHUNK_COUNT_CAP:
        raise ValueError('HELPER_RETENTION_INDEX_COUNT')
    expected = {}
    for chunk in chunks:
        ordinal = chunk.get('ordinal')
        if (type(ordinal) is not int or not 0 <= ordinal < CHUNK_COUNT_CAP
                or ordinal in expected or chunk.get('filename') != f'chunk-{ordinal:08}.gtrace'
                or type(chunk.get('bytes')) is not int or not 0 < chunk['bytes'] <= 8 * 1024 * 1024
                or not _sha256(chunk.get('sha256'))):
            raise ValueError('HELPER_RETENTION_INDEX_IDENTITY')
        expected[ordinal] = chunk
    acks = index.get('sink_acknowledgements', [])
    uploads = index.get('sink_uploads', [])
    if not isinstance(acks, list) or not isinstance(uploads, list) or max(len(acks), len(uploads)) > CHUNK_COUNT_CAP:
        raise ValueError('HELPER_RETENTION_ACK_COUNT')
    acknowledged = {}
    for encoded in acks:
        ack = json.loads(encoded) if isinstance(encoded, str) else encoded
        if not isinstance(ack, dict) or ack.get('key') in acknowledged:
            raise ValueError('HELPER_RETENTION_ACK_IDENTITY')
        acknowledged[ack.get('key')] = ack
    successful_uploads = set()
    upload_counts = {}
    for upload in uploads:
        if not isinstance(upload, dict) or type(upload.get('ordinal')) is not int:
            raise ValueError('HELPER_RETENTION_UPLOAD_IDENTITY')
        upload_counts[upload['ordinal']] = upload_counts.get(upload['ordinal'], 0) + 1
        if upload.get('outcome') == 'ACKNOWLEDGED_AND_DELETED' and upload.get('error') is None:
            if upload['ordinal'] in successful_uploads:
                raise ValueError('HELPER_RETENTION_DUPLICATE_UPLOAD')
            successful_uploads.add(upload['ordinal'])
    seen, references, errors = set(), [], set()
    total = 0
    with path.open('rb') as stream:
        while True:
            line = stream.readline(RETENTION_ROW_CAP + 1)
            if not line:
                break
            total += len(line)
            if len(line) > RETENTION_ROW_CAP or total > RETENTION_FILE_CAP or len(seen) >= CHUNK_COUNT_CAP:
                raise ValueError('HELPER_RETENTION_JOURNAL_LIMIT')
            row = json.loads(line)
            ordinal = row.get('ordinal')
            chunk = expected.get(ordinal) if type(ordinal) is int else None
            if chunk is None or ordinal in seen:
                raise ValueError('HELPER_RETENTION_ROW_IDENTITY')
            seen.add(ordinal)
            if (row.get('original_filename') != chunk['filename']
                    or type(row.get('expected_bytes')) is not int or row['expected_bytes'] != chunk['bytes']
                    or row.get('expected_sha256') != chunk['sha256'] or row.get('matches_index') is not True):
                errors.add('RETENTION_INDEX_MISMATCH')
                continue
            outcome = row.get('outcome')
            if outcome not in ('RETAINED_UPLOAD', 'ORIGINAL_ACKNOWLEDGED'):
                errors.add('RAW_CHUNK_NOT_DURABLE')
                continue
            key = (request['artifact_prefix'] + '/trace/retained-chunks/'
                   + f'{ordinal:08}-{chunk["sha256"]}.gtrace' if outcome == 'RETAINED_UPLOAD'
                   else request['artifact_prefix'] + '/trace/' + chunk['filename'])
            ref = row.get('artifact_reference')
            if isinstance(ref, str):
                ref = json.loads(ref)
            if (row.get('key') != key or row.get('bucket') != request['artifact_bucket']
                    or type(row.get('bytes')) is not int or row['bytes'] != chunk['bytes']
                    or row.get('sha256') != chunk['sha256'] or not isinstance(ref, dict)
                    or ref.get('key', ref.get('s3_key')) != key
                    or ref.get('bucket', request['artifact_bucket']) != request['artifact_bucket']
                    or type(ref.get('bytes')) is not int or ref['bytes'] != chunk['bytes']
                    or ref.get('sha256') != chunk['sha256']):
                raise ValueError('HELPER_RETENTION_ARTIFACT_IDENTITY')
            if outcome == 'ORIGINAL_ACKNOWLEDGED':
                ack = acknowledged.get(key)
                if (ack is None or ordinal not in successful_uploads or upload_counts.get(ordinal) != 1
                        or ref != ack
                        or ack.get('bucket') != request['artifact_bucket']
                        or type(ack.get('bytes')) is not int or ack['bytes'] != chunk['bytes']
                        or ack.get('sha256') != chunk['sha256']):
                    raise ValueError('HELPER_RETENTION_ORIGINAL_ACK_MISSING')
            references.append(ref)
    if seen != set(expected):
        errors.add('RETENTION_CHUNK_COVERAGE')
    return {'complete': not errors, 'chunk_count': len(seen), 'errors': sorted(errors),
            'scope': 'Raw chunk identity and durability only; does not establish trace completeness.'}, references


def _sha256(value):
    return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def audit_target_samples(path, receipt):
    """Check saved sample identities and clocks without aggregating timings."""
    errors = set()
    count = 0
    previous = None
    summary = receipt.get('sampler_summary') or {}
    sampler_pid = summary.get('sampler_pid')
    if not isinstance(sampler_pid, int) or isinstance(sampler_pid, bool) or sampler_pid <= 0:
        errors.add('RESOURCE_SUMMARY_HELPER_IDENTITY')
    domain, anchor = summary.get('clock_domain'), summary.get('utc_anchor_ns')
    if (not isinstance(domain, str) or not 1 <= len(domain) <= 256
            or not isinstance(anchor, str) or not 1 <= len(anchor) <= 32
            or not anchor.isascii() or not anchor.isdigit()):
        errors.add('RESOURCE_SUMMARY_CLOCK_IDENTITY')
    with path.open('rb') as stream:
        while True:
            encoded = stream.readline(SAMPLE_ROW_CAP + 1)
            if not encoded:
                break
            if len(encoded) > SAMPLE_ROW_CAP:
                errors.add('RESOURCE_SAMPLE_ROW_TOO_LARGE')
                break
            count += 1
            try:
                row = json.loads(encoded)
                target = row.get('target', {})
                if (type(row.get('schema_version')) is not int or row.get('schema_version') != 4
                        or type(target.get('pid')) is not int
                        or type(target.get('expected_start_ticks')) is not int
                        or target.get('pid') != receipt['worker_pid']
                        or target.get('expected_start_ticks') != receipt['worker_start_ticks']):
                    errors.add('RESOURCE_SAMPLE_WORKER_IDENTITY')
                available = target.get('availability') in ('MEASURED', 'PARTIAL')
                if available and (type(target.get('observed_start_ticks')) is not int
                        or target.get('observed_start_ticks') != receipt['worker_start_ticks']):
                    errors.add('RESOURCE_SAMPLE_WORKER_INCARNATION')
                if receipt['resources_complete'] and not available:
                    errors.add('RESOURCE_SAMPLE_UNAVAILABLE_IN_COMPLETE_CAPTURE')
                if (type(row.get('sampler_pid')) is not int
                        or row.get('sampler_pid') != summary.get('sampler_pid')
                        or row.get('sampler_pid') == receipt['worker_pid']):
                    errors.add('RESOURCE_SAMPLE_HELPER_IDENTITY')
                if (row.get('clock_domain') != summary.get('clock_domain')
                        or row.get('utc_anchor_ns') != summary.get('utc_anchor_ns')):
                    errors.add('RESOURCE_SAMPLE_CLOCK_IDENTITY')
                offset = row.get('offset_ns')
                if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
                    errors.add('RESOURCE_SAMPLE_OFFSET_INVALID')
                elif previous is not None and offset < previous:
                    errors.add('RESOURCE_SAMPLE_OFFSET_REVERSED')
                else:
                    previous = offset
            except (ValueError, TypeError, AttributeError, RecursionError):
                errors.add('RESOURCE_SAMPLE_MALFORMED')
    if (not isinstance(summary.get('samples'), int) or isinstance(summary.get('samples'), bool)
            or summary.get('samples') != count):
        errors.add('RESOURCE_SAMPLE_COUNT_MISMATCH')
    if receipt['resources_complete'] and count == 0:
        errors.add('RESOURCE_SAMPLE_EMPTY_COMPLETE_CAPTURE')
    return {'complete': not errors, 'sample_count': count, 'errors': sorted(errors),
            'scope': 'Identity and ordering only; timing values not summarized.'}


def validate_receipt(request, observation, receipt):
    if not isinstance(receipt, dict) or type(receipt.get('schema_version')) is not int or receipt.get('schema_version') != 1:
        raise ValueError('HELPER_RECEIPT_SCHEMA')
    for name, expected in [('attempt_id', request['attempt_id']),
                           ('aws_request_id', observation['request_id']),
                           ('artifact_prefix', request['artifact_prefix'])]:
        if receipt.get(name) != expected:
            raise ValueError('HELPER_RECEIPT_IDENTITY:' + name)
    for name in ('worker_pid', 'worker_start_ticks'):
        value = receipt.get(name)
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise ValueError('HELPER_RECEIPT_PROCESS_IDENTITY:' + name)
    if receipt.get('status') not in ('COMPLETE', 'INCOMPLETE'):
        raise ValueError('HELPER_RECEIPT_STATUS')
    for name in ('trace_complete', 'resources_complete', 'archive_complete', 'final_workspace_cleanup'):
        if not isinstance(receipt.get(name), bool):
            raise ValueError('HELPER_RECEIPT_MISSING_OUTCOME:' + name)
    artifacts = receipt.get('artifacts')
    if not isinstance(artifacts, list) or len(artifacts) > 64:
        raise ValueError('HELPER_RECEIPT_ARTIFACT_COUNT')
    seen = set()
    for reference in artifacts:
        if not isinstance(reference, dict):
            raise ValueError('HELPER_RECEIPT_ARTIFACT_SHAPE')
        key = reference.get('key', reference.get('s3_key'))
        sha = reference.get('sha256')
        size = reference.get('bytes')
        if (not isinstance(key, str) or not key.startswith(request['artifact_prefix'] + '/')
                or any(part in ('', '.', '..') for part in key.split('/'))
                or reference.get('bucket', request['artifact_bucket']) != request['artifact_bucket']
                or not isinstance(sha, str) or len(sha) != 64
                or any(char not in '0123456789abcdef' for char in sha)
                or not isinstance(size, int) or isinstance(size, bool) or size < 0):
            raise ValueError('HELPER_RECEIPT_ARTIFACT_IDENTITY')
        if key in seen:
            raise ValueError('HELPER_RECEIPT_DUPLICATE_ARTIFACT')
        seen.add(key)
    if receipt['status'] == 'COMPLETE' and not all(receipt[name] for name in
            ('trace_complete', 'resources_complete', 'archive_complete', 'final_workspace_cleanup')):
        raise ValueError('HELPER_RECEIPT_CONTRADICTORY_COMPLETE')
    if receipt['final_workspace_cleanup'] and not receipt['archive_complete']:
        raise ValueError('HELPER_RECEIPT_CLEANUP_BEFORE_ARCHIVE')
    if receipt['final_workspace_cleanup'] and not (receipt['trace_complete'] and receipt['resources_complete']):
        raise ValueError('HELPER_RECEIPT_CLEANUP_BEFORE_CAPTURE_COMPLETE')
    required = set()
    if 'retained_chunks_complete' in receipt or 'retained_chunk_count' in receipt:
        if (type(receipt.get('retained_chunks_complete')) is not bool
                or type(receipt.get('retained_chunk_count')) is not int
                or not 0 <= receipt['retained_chunk_count'] <= CHUNK_COUNT_CAP):
            raise ValueError('HELPER_RECEIPT_RETENTION_SHAPE')
        retention_incomplete_exception = (
            receipt['retained_chunks_complete'] is False
            and receipt['retained_chunk_count'] == 0
            and receipt['archive_complete'] is False
            and receipt['trace_complete'] is False
            and receipt['status'] == 'INCOMPLETE')
        if receipt['archive_complete'] and not receipt['retained_chunks_complete']:
            raise ValueError('HELPER_RECEIPT_ARCHIVE_WITHOUT_RETENTION')
        if not retention_incomplete_exception:
            required.add(request['artifact_prefix'] + '/trace/retained-chunks.jsonl')
    if receipt['archive_complete']:
        required.update(request['artifact_prefix'] + '/trace/' + name for name in
                        ('trace-index.json', 'chunks.jsonl', 'uploads.jsonl',
                         'collector-s3.jsonl', 'helper-trace-artifacts.json', 'target-process.jsonl'))
    if receipt['trace_complete']:
        required.update(request['artifact_prefix'] + '/trace/' + name for name in
                        ('trace-index.json', 'finalization.json'))
    if receipt['resources_complete']:
        summary = receipt.get('sampler_summary')
        if not isinstance(summary, dict) or summary.get('complete') is not True:
            raise ValueError('HELPER_RECEIPT_SAMPLER_COMPLETENESS')
        required.add(request['artifact_prefix'] + '/trace/target-process.jsonl')
    if not required <= seen:
        raise ValueError('HELPER_RECEIPT_REQUIRED_ARTIFACT_MISSING')
    return artifacts


def ingest(root, request, observation, base, s3, mirror, *, polls=12, pause=time.sleep,
           remote_raw_handler=None):
    if observation.get('resources', {}).get('availability') != 'HELPER_PENDING_RUNTIME_DONE':
        return None
    if not isinstance(polls, int) or isinstance(polls, bool) or not 1 <= polls <= 24:
        raise ValueError('HELPER_RECEIPT_POLL_LIMIT')
    key = request['artifact_prefix'] + '/trace/helper-capture-receipt.json'
    response = None
    for index in range(polls):
        try:
            response = s3.get_object(Bucket=request['artifact_bucket'], Key=key)
            break
        except Exception as error:
            code = getattr(error, 'response', {}).get('Error', {}).get('Code')
            if code not in ('NoSuchKey', 'NotFound', '404'):
                raise
            if index + 1 < polls:
                pause(1)
    if response is None:
        raise RuntimeError('HELPER_CAPTURE_PENDING; reconcile this dispatch without another invocation')
    body = response['Body']
    try:
        encoded = body.read(RECEIPT_CAP + 1)
        if len(encoded) > RECEIPT_CAP or body.read(1):
            raise ValueError('HELPER_RECEIPT_SIZE_LIMIT')
    finally:
        body.close()
    sha = hashlib.sha256(encoded).hexdigest()
    if response.get('ContentLength') != len(encoded) or response.get('Metadata', {}).get('sha256') != sha:
        raise ValueError('HELPER_RECEIPT_REMOTE_CONTENT_IDENTITY')
    receipt = json.loads(encoded)
    artifacts = validate_receipt(request, observation, receipt)
    reference = {'bucket': request['artifact_bucket'], 'key': key, 'bytes': len(encoded),
                 'sha256': sha, 'version_id': response.get('VersionId'), 'etag': response.get('ETag')}
    mirrored = [mirror(root, base, s3, request['artifact_bucket'], reference)]
    resource_audit = None
    saved_by_key = {}
    for item in artifacts:
        saved = mirror(root, base, s3, request['artifact_bucket'], item)
        mirrored.append(saved)
        saved_by_key[item.get('key', item.get('s3_key'))] = root / saved['path']
        if item.get('key', item.get('s3_key')) == request['artifact_prefix'] + '/trace/target-process.jsonl':
            resource_audit = audit_target_samples(root / saved['path'], receipt)
    retention_audit = None
    archive_complete = receipt['archive_complete']
    if 'retained_chunks_complete' in receipt:
        index_path = saved_by_key.get(request['artifact_prefix'] + '/trace/trace-index.json')
        try:
            if index_path is None or index_path.stat().st_size > RETENTION_FILE_CAP:
                raise ValueError('HELPER_RETENTION_INDEX_MISSING_OR_OVERSIZED')
            index = json.loads(index_path.read_bytes())
            retention_audit, raw_refs = audit_retained_chunks(
                saved_by_key[request['artifact_prefix'] + '/trace/retained-chunks.jsonl'], index, request)
        except (ValueError, TypeError, AttributeError, KeyError, RecursionError):
            # Preserve controls and the durable worker outcome even if the new
            # retention proof is malformed. A subsequent reconcile can inspect
            # these original bytes; no reinvocation repairs them.
            retention_audit = {'complete': False, 'chunk_count': None,
                'errors': ['RETENTION_INTEGRITY_INVALID'],
                'scope': 'Retention proof rejected; original control artifacts preserved.'}
            raw_refs = []
        if retention_audit['chunk_count'] != receipt['retained_chunk_count']:
            retention_audit['errors'].append('RETENTION_DECLARED_COUNT_MISMATCH')
            retention_audit['complete'] = False
        retained_refs = []
        for item in raw_refs:
            key = item.get('key', item.get('s3_key', ''))
            if '/trace/retained-chunks/' in key:
                retained_refs.append(item)
                if remote_raw_handler is not None:
                    mirrored.append(remote_raw_handler(item))
                else:
                    mirrored.append(mirror(root, base, s3, request['artifact_bucket'], item))
            # ORIGINAL_ACKNOWLEDGED refs are already included in the worker's
            # schema-2 trace manifest and must not trigger a second local GET.
        journal_ref = next((item for item in artifacts
            if item.get('key', item.get('s3_key')) == request['artifact_prefix'] + '/trace/retained-chunks.jsonl'), None)
        if journal_ref is None:
            raise ValueError('HELPER_RETENTION_JOURNAL_REFERENCE_MISSING')
        supplemental = []
        for item in retained_refs:
            key = item.get('key', item.get('s3_key', ''))
            match = re.search(r'/retained-chunks/([0-9]{8})-([0-9a-f]{64})\.gtrace$', key)
            if not match or item.get('sha256') != match.group(2):
                raise ValueError('HELPER_RETENTION_SUPPLEMENTAL_KEY_INVALID')
            supplemental.append(dict(item, ordinal=int(match.group(1)),
                                     filename=f'chunk-{int(match.group(1)):08d}.gtrace'))
        helper_retention = {'receipt': reference, 'journal': journal_ref,
                            'retained_chunk_count': receipt['retained_chunk_count'],
                            'supplemental_objects': supplemental}
        archive_complete = archive_complete and retention_audit['complete']
    else:
        helper_retention = None
    resources_complete = receipt['resources_complete'] and resource_audit is not None and resource_audit['complete']
    audit = {'schema_version': 1, 'attempt_id': request['attempt_id'],
        'aws_request_id': observation['request_id'], 'status': receipt['status'],
        'trace_complete': receipt['trace_complete'], 'resources_complete': resources_complete,
        'declared_resources_complete': receipt['resources_complete'], 'resource_identity_audit': resource_audit,
        'archive_complete': archive_complete, 'retention_integrity_audit': retention_audit,
        'final_workspace_cleanup': receipt['final_workspace_cleanup'],
        'worker_prefix_unchanged': True, 'receipt': reference,
        'scope': 'Request-bound post-runtime helper evidence; no timing values summarized.'}
    path = base / 'helper-capture-join.json'
    atomic_create_json(path, audit)
    observation['helper_capture'] = dict(audit, evidence={'path': str(path.relative_to(root)), 'sha256': digest(path)})
    return {'artifacts': mirrored, 'final_workspace_cleanup': receipt['final_workspace_cleanup'],
            'archive_complete': archive_complete, 'resources_complete': resources_complete,
            'helper_retention': helper_retention}
