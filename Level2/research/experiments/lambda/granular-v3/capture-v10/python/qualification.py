"""Independent qualification flags: query correctness is not trace completeness."""
from __future__ import annotations
import base64
import hashlib
import json
import re
from pathlib import Path
from actions import digest


def platform_report(log_tail, request_id):
    """Tail absence is missing evidence, not zero duration or proof of no invocation."""
    lines = [line for line in log_tail.splitlines() if line.startswith('REPORT RequestId: ' + str(request_id))]
    if len(lines) != 1:
        return {'request_id': request_id, 'join_complete': False, 'status': 'MISSING_OR_AMBIGUOUS_REPORT'}
    values = {'request_id': request_id, 'raw_report': lines[0]}
    for label, key in [('Duration', 'duration_ms'), ('Billed Duration', 'billed_duration_ms'),
                       ('Init Duration', 'init_duration_ms'), ('Memory Size', 'memory_mb'),
                       ('Max Memory Used', 'max_memory_used_mb')]:
        match = re.search(r'(?:\t|^)' + label + r':\s*([0-9.]+)', lines[0])
        values[key] = float(match.group(1)) if match else None
    values['join_complete'] = all(values.get(k) is not None for k in ('duration_ms', 'billed_duration_ms', 'memory_mb', 'max_memory_used_mb'))
    return values


OUTPUT_PUBLICATION_CONTRACT = 'aux-output-publication-v1'
OUTPUT_PUBLICATION_TIMERS = ('output_path_validate_ns', 'output_local_read_ns',
    'output_source_verify_ns', 'output_upload_ns', 'output_receipt_validate_ns')


def output_publication_errors(request, observation):
    """New output cells require an explicit independently verified publication.

    The frozen W* cell identity determines applicability even if an observation
    omits or mislabels its cell kind. Missing legacy fields never imply success.
    """
    output = (request.get('mode') == 'auxiliary' and
              str(request.get('auxiliary_cell_id', request.get('cell_id', ''))).startswith('W'))
    declared = request.get('output_capture_contract')
    if not output:
        return ['UNEXPECTED_OUTPUT_PUBLICATION_CONTRACT'] if declared is not None else []
    errors = []
    if declared != OUTPUT_PUBLICATION_CONTRACT or observation.get('output_capture_contract') != declared:
        errors.append('OUTPUT_PUBLICATION_CONTRACT_MISMATCH')
    publication = observation.get('output_publication') or {}
    if observation.get('output_success') is not True or publication.get('status') != 'VERIFIED':
        errors.append('OUTPUT_PUBLICATION_NOT_SUCCESSFUL')
    artifact = observation.get('artifact') or {}
    receipt = observation.get('output_artifact') or {}
    sha = artifact.get('sha256'); size = artifact.get('bytes')
    name = {'ipc':'fixture.arrow','parquet':'fixture.parquet'}.get(artifact.get('format'))
    identity_valid = (isinstance(sha,str) and len(sha)==64 and all(c in '0123456789abcdef' for c in sha)
                      and isinstance(size,int) and not isinstance(size,bool) and 0 <= size <= 64*1024*1024 and name is not None)
    expected_key = request.get('artifact_prefix','') + '/output/' + (name or '')
    if (not identity_valid or receipt.get('outcome') != 'VERIFIED'
            or receipt.get('verification') != 'FULL_DOWNLOAD_SHA256_MATCH'
            or receipt.get('bucket') != request.get('artifact_bucket')
            or receipt.get('key') != expected_key
            or any(receipt.get(k) != sha for k in ('sha256','verification_sha256'))
            or any(type(receipt.get(k)) is not int or receipt[k] != size for k in ('bytes','verification_bytes'))):
        errors.append('OUTPUT_PUBLICATION_RECEIPT_INVALID')
    availability = publication.get('stage_availability') or {}
    stages = observation.get('stages_ns') or {}
    if observation.get('output_success') is True and any(
            availability.get(k) != 'MEASURED' or type(stages.get(k)) is not int or stages[k] < 0
            for k in OUTPUT_PUBLICATION_TIMERS):
        errors.append('OUTPUT_PUBLICATION_TIMERS_MISSING')
    return errors


ARCHIVED_OUTPUT_QUALIFICATION_CONTRACT = 'qualified-archived-output-role-v1'
ARCHIVED_OUTPUT_ROLE_IDENTITIES = {
    'build': '3a752e0890675c609568b258d1b99e7b52bfd7aacfec9fde7c5d28b4c9f57f3b',
    'telemetry': 'eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a',
    'workloads': '74fb35a643f77f79411c88e1f2e81087713c872d80f426bc922e1d1da96a64fa',
    'output_role_manifest': 'c98da22fb49ff54e8514aa646c838b079e8e161f64a07ac1566bbf5b92df0c35',
    'output_worker_source': '13285c62e000909415cdc6b2c71ef1ff10d011a6cb0b2e73da9cdf1716b704b9',
}


ARCHIVED_OUTPUT_STAGE_AVAILABILITY = {
    'fetch_ns': 'NOT_APPLICABLE_SOURCE_PARQUET_NOT_FETCHED',
    'input_verify_ns': 'NOT_APPLICABLE_NO_SOURCE_PARQUET_INPUTS',
    'registration_ns': 'NOT_APPLICABLE_NO_TABLE_REGISTRATION',
    'planning_ns': 'NOT_APPLICABLE_NO_SQL_OR_PHYSICAL_PLAN',
}
ARCHIVED_OUTPUT_STAGES = ('handler_ns', 'cleanup_ns', 'pre_execution_persist_ns',
    'output_fixture_fetch_ns', 'output_fixture_load_ns', 'fixture_digest_ns',
    'encode_in_memory_ns', 'local_create_write_ns', 'local_fsync_close_ns',
    'output_hash_ns', 'roundtrip_decode_validate_ns', *OUTPUT_PUBLICATION_TIMERS)


def archived_output_errors(request, observation):
    """Validate the archived-fixture role instead of inventing SQL-plan evidence."""
    from application_timing import CONTRACT as APPLICATION_TIMING_CONTRACT
    fixture = request['output_fixture']
    post = observation.get('feature_snapshots', {}).get('postplan', {})
    source = observation.get('output_fixture_source', {})
    snapshot = post.get('fixture_identity', {})
    logical = fixture.get('logical_digest', {})
    measured = observation.get('fixture_digest', {})
    if not all(isinstance(value, dict) for value in (source, snapshot, logical, measured)):
        return ['ARCHIVED_OUTPUT_ROLE_CONTRACT_INVALID']
    digest_fields = ('algorithm', 'rows', 'schema', 'sum_sha256_mod_2_256',
        'second_sum_sha256_mod_2_256', 'sorted_row_hashes_sha256', 'ordered_sha256')
    required = {'fixture_id', 'sha256', 'bytes', 'manifest_sha256', 'catalog_sha256',
                'reference_sha256', 'schema', 'logical_digest', 'logical_digest_sha256'}
    expected = request.get('expected_identities', {})
    cell_match = re.fullmatch(r'W(ipc|parquet)-(1000|10000|100000)-m(1769|10240)', str(request.get('auxiliary_cell_id', '')))
    cell = observation.get('cell', {})
    correctness = observation.get('correctness', {})
    canonical_logical = (json.dumps(logical, sort_keys=True, separators=(',', ':'), ensure_ascii=False) + '\n').encode()
    identity_fields = ('sha256', 'manifest_sha256', 'catalog_sha256',
        'archive_receipt_sha256', 'reference_sha256', 'sql_sha256', 'logical_digest_sha256')
    valid = (request.get('schema_version') == 3
        and request.get('application_timing_contract') == APPLICATION_TIMING_CONTRACT
        and correctness.get('status') == 'ENCODING_ROUNDTRIP_VALIDATED'
        and correctness.get('fixture_reference_validation', {}).get('success') is True
        and logical.get('algorithm') == 'v3-typed-row-v1'
        and type(logical.get('rows')) is int and logical['rows'] == fixture.get('row_count')
        and logical.get('schema') == fixture.get('schema') and isinstance(logical.get('schema'), list)
        and all(isinstance(logical.get(name), str)
                and re.fullmatch(r'[0-9a-f]{64}', logical[name]) is not None
                for name in ('sum_sha256_mod_2_256', 'second_sum_sha256_mod_2_256',
                             'sorted_row_hashes_sha256', 'ordered_sha256'))
        and all(isinstance(fixture.get(name), str)
                and re.fullmatch(r'[0-9a-f]{64}', fixture[name]) is not None
                for name in identity_fields)
        and type(fixture.get('bytes')) is int and 0 < fixture['bytes'] <= 64 * 1024 * 1024
        and set(ARCHIVED_OUTPUT_STAGES) - {'handler_ns'} <= set(observation.get('outer_stage_names', []))
        and request.get('mode') == 'auxiliary' and request.get('block') == 'auxiliary'
        and isinstance(request.get('auxiliary_cell_id'), str)
        and re.fullmatch(r'W(?:ipc|parquet)-(?:1000|10000|100000)-m(?:1769|10240)', request['auxiliary_cell_id']) is not None
        and request['auxiliary_cell_id'] == request.get('cell_id')
        and cell_match is not None and cell.get('cell_id') == request['cell_id']
        and cell.get('format') == cell_match[1]
        and observation.get('artifact', {}).get('format') == cell_match[1]
        and cell.get('row_count') == fixture.get('row_count') == int(cell_match[2])
        and cell.get('memory_mb') == request.get('spec', {}).get('memory_mb') == int(cell_match[3])
        and all(expected.get(key) == value for key, value in ARCHIVED_OUTPUT_ROLE_IDENTITIES.items())
        and fixture.get('manifest_sha256') == expected.get('output_fixture_manifest')
        and fixture.get('catalog_sha256') == expected.get('output_fixture_catalog')
        and fixture.get('archive_receipt_sha256') == expected.get('output_fixture_archive_receipt')
        and hashlib.sha256(canonical_logical).hexdigest() == fixture.get('logical_digest_sha256')
        and post.get('sql_sha256') == fixture.get('sql_sha256') == request.get('expected_identities', {}).get('sql')
        and fixture.get('reference_sha256') == request.get('expected_identities', {}).get('reference')
        and all(key in logical and key in measured and measured[key] == logical[key]
                for key in digest_fields)
        and required <= fixture.keys() and required <= snapshot.keys()
        and all(fixture.get(key) == value for key, value in snapshot.items())
        and observation.get('scope') == 'auxiliary_output_only_not_main_confirmation'
        and observation.get('cell', {}).get('kind') == 'output'
        and post.get('sql_execution') is False
        and post.get('plan_status') == 'NOT_APPLICABLE_PREBUILT_OUTPUT_FIXTURE'
        and post.get('availability') == 'OUTPUT_FIXTURE_DECODED_NO_QUERY_PLAN'
        and post.get('fixture_digest_validation') == 'MATCH'
        and post.get('decoded_fixture_schema') == fixture.get('schema')
        and post.get('stage_availability') == ARCHIVED_OUTPUT_STAGE_AVAILABILITY
        and post.get('nodes') == [] and observation.get('nodes') == []
        and post.get('physical_plan') is None and post.get('plan_sha256') is None
        and observation.get('physical_plan') is None and observation.get('plan_sha256') is None
        and source.get('mode') == 'PREBUILT_ARCHIVED_ARROW_IPC'
        and source.get('validation') == 'FULL_OBJECT_GET_STORAGE_IDENTITY_LENGTH_SHA256_AND_LOGICAL_DIGEST_VERIFIED')
    mapping = {'fixture_id': 'fixture_id', 'manifest_sha256': 'manifest_sha256',
        'catalog_sha256': 'catalog_sha256', 'source_sha256': 'sha256',
        'source_bytes': 'bytes', 'source_version_id': 'version_id',
        'storage_identity_mode': 'storage_identity_mode', 'version_state': 'version_state',
        'etag': 'etag', 'archive_receipt_sha256': 'archive_receipt_sha256'}
    valid = valid and all(key in source and name in fixture and source[key] == fixture[name]
                          for key, name in mapping.items())
    stages = observation.get('stages_ns', {})
    forbidden = (*ARCHIVED_OUTPUT_STAGE_AVAILABILITY, 'fixture_prepare_collect_ns',
                 'input_fetch_ns', 'query_plan_ns', 'query_collect_ns', 'table_register_ns',
                 'query_stream_with_sink_ns', 'sink_sort_finalize_ns')
    valid = valid and all(stages.get(name) is None for name in forbidden)
    return [] if valid else ['ARCHIVED_OUTPUT_ROLE_CONTRACT_INVALID']


def qualify(request, observation, platform, archive_complete):
    errors = output_publication_errors(request, observation)
    marker = request.get('expected_identities', {}).get('output_qualification_contract')
    archived_output = marker == ARCHIVED_OUTPUT_QUALIFICATION_CONTRACT
    if marker is not None and not archived_output:
        errors.append('UNSUPPORTED_OUTPUT_QUALIFICATION_CONTRACT')
    if archived_output:
        if not isinstance(request.get('output_fixture'), dict):
            errors.append('ARCHIVED_OUTPUT_FIXTURE_DESCRIPTOR_REQUIRED')
        else:
            errors.extend(archived_output_errors(request, observation))
    ids = observation.get('ids', observation)
    for key in ('campaign_id', 'block', 'cell_id', 'attempt_id'):
        actual = ids.get(key, ids.get('block_id') if key == 'block' else None)
        if actual != request[key]:
            errors.append('IDENTITY_' + key.upper())
    if observation.get('schema_version') != 3:
        errors.append('SCHEMA_VERSION')
    actual_spec = observation.get('spec', {})
    if actual_spec != request['spec']:
        errors.append('ACTUAL_RESOURCE_OR_QUERY_MISMATCH')
    identities = observation.get('identities', {})
    for key, expected in request['expected_identities'].items():
        if identities.get(key) != expected:
            errors.append('PROVENANCE_' + key.upper())
    postplan = observation.get('feature_snapshots', {}).get('postplan', {})
    query_mode = request.get('mode') != 'fetch_only'
    if query_mode and not archived_output and observation.get('query_success') is True and (not postplan.get('plan_sha256') or not postplan.get('physical_plan')):
        errors.append('MISSING_PLAN_IDENTITY')
    stages = observation.get('stages_ns', {})
    for name, value in stages.items():
        if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
            errors.append('INVALID_TIMER_' + name)
    required = ('handler_ns', 'fetch_ns', 'input_verify_ns', 'table_register_ns', 'planning_ns',
                'query_collect_ns', 'result_validate_ns', 'cleanup_ns')
    if not query_mode:
        required = ('handler_ns', 'fetch_ns', 'input_verify_ns', 'cleanup_ns')
    elif archived_output:
        required = ARCHIVED_OUTPUT_STAGES
    elif request.get('mode') == 'auxiliary':
        required = ('handler_ns', 'fetch_ns', 'input_verify_ns', 'registration_ns', 'planning_ns', 'cleanup_ns')
        if observation.get('cell', {}).get('kind') == 'output':
            required += ('fixture_prepare_collect_ns', 'encode_in_memory_ns', 'local_create_write_ns',
                         'local_fsync_close_ns', 'output_hash_ns', 'roundtrip_decode_validate_ns', 'output_upload_ns')
        else:
            required += ('query_stream_with_sink_ns', 'sink_sort_finalize_ns')
    if observation.get('query_success') is True and any(stages.get(name) is None for name in required):
        errors.append('MISSING_OUTER_STAGE')
    names = observation.get('outer_stage_names', [])
    if observation.get('query_success') is True:
        if not names or len(names) != len(set(names)) or 'handler_ns' in names:
            errors.append('OUTER_STAGE_PARTITION_UNDECLARED')
        elif any(not isinstance(stages.get(n), int) for n in names) or sum(stages[n] for n in names) != stages.get('handler_ns'):
            errors.append('OUTER_STAGE_CLOSURE_MISMATCH')
        prefix_boundary = 'application_handler_prefix_v4' if request.get('application_timing_contract') else 'application_handler_prefix_v3'
        if prefix_boundary not in observation.get('boundary', {}).get('handler', ''):
            errors.append('UNDECLARED_HANDLER_TARGET_BOUNDARY')
    if request.get('application_timing_contract') and observation.get('query_success') is True:
        from application_timing import CONTRACT, model_partition, validate_completion
        try:
            if request['application_timing_contract'] != CONTRACT:
                raise ValueError('UNSUPPORTED_APPLICATION_TIMING_CONTRACT')
            completion = validate_completion(observation.get('application_completion'), request, observation)
            if observation.get('model_stages_ns') != model_partition(observation, completion):
                raise ValueError('APPLICATION_MODEL_PARTITION_CHANGED')
            audit = observation.get('application_timing_audit', {})
            if (audit.get('measurement_complete') is not True or audit.get('remote_archive_complete') is not True
                    or audit.get('model_partition_complete') is not True or audit.get('errors')):
                raise ValueError('APPLICATION_TIMING_NOT_ARCHIVED_AND_COMPLETE')
            if observation.get('model_target_boundary') != CONTRACT:
                raise ValueError('APPLICATION_MODEL_TARGET_BOUNDARY')
        except (ValueError, TypeError, KeyError) as error:
            errors.append('APPLICATION_TIMING_INVALID:' + str(error))
    request_id = observation.get('request_id')
    platform_ok = bool(request_id and platform.get('request_id') == request_id and platform.get('join_complete'))
    if platform_ok and platform.get('memory_mb') != request['spec']['memory_mb']:
        errors.append('PLATFORM_MEMORY_MISMATCH')
    cleanup = observation.get('cleanup', {})
    cleanup_ok = cleanup.get('success') is True or observation.get('cleanup_success') is True
    trace_ok = observation.get('trace_complete') is True
    # The deliberate off treatment is kept separately; it is not a complete main trace.
    trace_required = request.get('trace_enabled', True)
    collector = observation.get('collector_s3_audit', {})
    collector_ok = collector.get('complete') is True if collector.get('required') else True
    archive_complete = bool(archive_complete and collector_ok)
    correct = observation.get('correctness_success') is True
    eligible = (not errors and observation.get('query_success') is True and correct and cleanup_ok
                and archive_complete and platform_ok and (trace_ok or not trace_required))
    return {'query_correct': correct, 'trace_complete': trace_ok, 'archive_complete': bool(archive_complete),
            'collector_s3_capture_complete': collector.get('complete'),
            'platform_join_complete': platform_ok, 'identity_complete': not errors,
            'cleanup_success': cleanup_ok, 'benchmark_eligible': eligible, 'qualification_errors': errors}



def collector_s3_capture_required(root, config, request):
    """Compatibility is decided by the exact frozen request configuration."""
    actual=digest(Path(root)/'config/campaign.json')
    if request.get('expected_identities',{}).get('config')!=actual:
        raise ValueError('COLLECTOR_AUDIT_CONFIGURATION_IDENTITY_MISMATCH')
    revision=config.get('instrumentation_revision',{})
    return (revision.get('collector_s3_journal_contract')=='sdk-attempt-journal-v1'
            or config.get('platform_capture',{}).get('mode')=='telemetry_api_internal'
            or config.get('campaign_id')=='lambda-granular-v3-capture-r3')


def audit_collector_s3_journal(root, config, request, observation, mirrored):
    """Stream the bounded SDK journal and independently check every attempt and count."""
    from archive import contained
    root=Path(root).resolve();required=collector_s3_capture_required(root,config,request)
    value=observation.get('collector_s3_journal')
    report={'schema_version':1,'required':required,'complete':False,'errors':[],
            'records':None,'put_attempts':None,'head_attempts':None,'bytes':None,
            'scope':'Independent mirrored-byte, logical chunk and SDK attempt audit. SDK attempts overlap collector work; no unavailable DNS/TLS/backoff time is invented.'}
    errors=report['errors']
    def fail(reason):
        if reason not in errors:errors.append(reason)
    if value is None:
        report.update(complete=not required,status='MISSING_REQUIRED_JOURNAL' if required else 'LEGACY_NOT_INSTRUMENTED')
        if required:fail('COLLECTOR_S3_JOURNAL_MISSING')
        return report
    if not isinstance(value,dict):
        fail('COLLECTOR_S3_JOURNAL_INVALID');return report
    status=value.get('status',{});trace=observation.get('trace_index',{})
    if not isinstance(status,dict) or not isinstance(trace,dict):
        fail('COLLECTOR_STATUS_OR_TRACE_INVALID');return report
    uploads=trace.get('sink_uploads')
    if not isinstance(uploads,list) or any(not isinstance(item,dict) for item in uploads):
        fail('COLLECTOR_UPLOAD_RECORDS_UNAVAILABLE');return report
    # bootstrap.rs writes the canonical field as `artifact_ref`; `artifact`
    # remains accepted for observations produced by the earlier Python shape.
    has_artifact='artifact' in value
    has_artifact_ref='artifact_ref' in value
    legacy_artifact=value.get('artifact')
    artifact_ref=value.get('artifact_ref')
    if has_artifact and has_artifact_ref and legacy_artifact!=artifact_ref:
        fail('COLLECTOR_JOURNAL_ARTIFACT_ALIAS_CONFLICT');return report
    artifact=artifact_ref if has_artifact_ref else legacy_artifact
    if not uploads and artifact is None:
        expected={'availability':'NOT_APPLICABLE','complete':True,'records':0,'put_attempts':0,'head_attempts':0,'bytes':0}
        if any(status.get(k)!=v for k,v in expected.items()):fail('COLLECTOR_NOT_APPLICABLE_STATUS_MISMATCH')
        report.update(complete=not errors,status='NOT_APPLICABLE_NO_LOGICAL_UPLOADS',records=0,put_attempts=0,head_attempts=0,bytes=0)
        return report
    if not isinstance(artifact,dict):fail('COLLECTOR_JOURNAL_ARTIFACT_MISSING');return report
    expected_key=request.get('artifact_prefix','').rstrip('/')+'/trace/collector-s3.jsonl'
    if artifact.get('bucket',request.get('artifact_bucket'))!=request.get('artifact_bucket') or artifact.get('key',artifact.get('s3_key'))!=expected_key:
        fail('COLLECTOR_JOURNAL_OUTSIDE_ATTEMPT');return report
    matches=[item for item in mirrored if item.get('sha256')==artifact.get('sha256')
             and item.get('source',{}).get('key',item.get('source',{}).get('s3_key'))==expected_key]
    if not matches:fail('COLLECTOR_JOURNAL_NOT_MIRRORED');return report
    local=contained(root,matches[0]['path']);size=local.stat().st_size
    if size>16*1024**2:fail('COLLECTOR_JOURNAL_EXCEEDS_CAP');return report
    if digest(local)!=artifact.get('sha256') or artifact.get('bytes')!=size or matches[0].get('bytes')!=size:
        fail('COLLECTOR_JOURNAL_IDENTITY_MISMATCH');return report
    report['artifact']={'path':str(local.relative_to(root)),'sha256':digest(local)}
    chunks={item.get('ordinal'):item for item in trace.get('chunks',[])}
    if len(chunks)!=len(trace.get('chunks',[])):fail('COLLECTOR_DUPLICATE_CHUNK_ORDINAL')
    def integer(v):return isinstance(v,int) and not isinstance(v,bool) and 0<=v<=2**64-1
    records=put_total=head_total=0;seen=set()
    with local.open('rb') as stream:
        while raw:=stream.readline(128*1024+1):
            if len(raw)>128*1024 or not raw.endswith(b'\n'):
                fail('COLLECTOR_INVALID_OR_TORN_LINE');break
            try:row=json.loads(raw)
            except (ValueError,UnicodeDecodeError):fail('COLLECTOR_INVALID_JSON');break
            index=records;records+=1
            if not isinstance(row,dict):fail('COLLECTOR_INVALID_RECORD');continue
            if index>=len(uploads):fail('COLLECTOR_EXCESS_LOGICAL_RECORDS');continue
            upload=uploads[index];chunk=chunks.get(upload.get('ordinal'))
            if not chunk or row.get('chunk')!=chunk.get('filename') or row.get('chunk_sha256')!=chunk.get('sha256'):
                fail('COLLECTOR_LOGICAL_CHUNK_ORDER_OR_IDENTITY_MISMATCH')
            if row.get('chunk') in seen:fail('COLLECTOR_DUPLICATE_LOGICAL_CHUNK')
            seen.add(row.get('chunk'))
            if row.get('schema_version')!=3 or row.get('capture_complete') is not True or row.get('events_not_retained')!=0 or row.get('metadata_overflow') is not False:
                fail('COLLECTOR_CAPTURE_LOSS_OR_OVERFLOW')
            if not isinstance(row.get('logical_success'),bool) or not integer(row.get('logical_elapsed_ns')):
                fail('COLLECTOR_LOGICAL_OUTCOME_OR_TIMER_INVALID')
            if upload.get('outcome','').startswith('ACKNOWLEDGED') and row.get('logical_success') is not True:
                fail('COLLECTOR_ACK_WITHOUT_LOGICAL_SUCCESS')
            counts={'PUT':row.get('put_attempts'),'HEAD':row.get('head_attempts')}
            if any(not integer(v) for v in counts.values()):fail('COLLECTOR_ATTEMPT_COUNT_MISSING');continue
            put_total+=counts['PUT'];head_total+=counts['HEAD']
            events=row.get('events')
            if not isinstance(events,list) or len(events)>64:fail('COLLECTOR_EVENT_BOUND_INVALID');continue
            active=None;last_offset=-1;begun={'PUT':0,'HEAD':0};head_started=False;last_success=None
            for event in events:
                if not isinstance(event,dict):fail('COLLECTOR_INVALID_EVENT');continue
                operation=event.get('operation');phase=event.get('phase');attempt=event.get('attempt');offset=event.get('offset_ns')
                if operation not in begun or not integer(attempt) or attempt==0 or not integer(offset):
                    fail('COLLECTOR_EVENT_IDENTITY_OR_TIMER_INVALID');continue
                if offset<last_offset or (integer(row.get('logical_elapsed_ns')) and offset>row['logical_elapsed_ns']):fail('COLLECTOR_NONMONOTONIC_EVENT_ORDER')
                last_offset=offset
                for key,cap in (('endpoint',256),('request_id',128),('extended_request_id',256)):
                    text=event.get(key)
                    if not isinstance(text,str) or len(text.encode())>cap:fail('COLLECTOR_METADATA_BOUND_INVALID')
                endpoint=event.get('endpoint','')
                if isinstance(endpoint,str) and any(x in endpoint for x in ('/','?','#','@')):fail('COLLECTOR_ENDPOINT_NOT_AUTHORITY_ONLY')
                if phase=='before_attempt':
                    if active is not None or attempt!=begun[operation]+1 or (operation=='PUT' and head_started):fail('COLLECTOR_ATTEMPT_ORDER_INVALID')
                    begun[operation]+=1;head_started |= operation=='HEAD'
                    active={'id':(operation,attempt),'start':offset,'transmit':False,'response':False}
                elif active is None or active['id']!=(operation,attempt):fail('COLLECTOR_EVENT_OUTSIDE_ATTEMPT')
                elif phase=='before_transmit':
                    if active['transmit'] or active['response']:fail('COLLECTOR_TRANSMIT_ORDER_INVALID')
                    active['transmit']=True
                elif phase=='response_headers':
                    if not active['transmit'] or active['response'] or not isinstance(event.get('status'),int):fail('COLLECTOR_RESPONSE_ORDER_INVALID')
                    active['response']=True
                elif phase=='after_attempt':
                    if event.get('attempt_elapsed_ns')!=offset-active['start'] or not isinstance(event.get('success'),bool):fail('COLLECTOR_ATTEMPT_END_INVALID')
                    if event.get('success') is True and (not active['response'] or not isinstance(event.get('status'),int) or not 200<=event['status']<300):fail('COLLECTOR_SUCCESS_WITHOUT_HTTP_RESPONSE')
                    last_success=event.get('success');active=None
                else:fail('COLLECTOR_UNKNOWN_EVENT_PHASE')
            if active is not None:fail('COLLECTOR_UNFINISHED_SDK_ATTEMPT')
            if begun!=counts:fail('COLLECTOR_ATTEMPT_COUNTS_DO_NOT_MATCH_EVENTS')
            if row.get('logical_success') is True and last_success is not True:fail('COLLECTOR_LOGICAL_SUCCESS_WITHOUT_SUCCESSFUL_SDK_ATTEMPT')
    if records!=len(uploads):fail('COLLECTOR_LOGICAL_RECORD_COUNT_MISMATCH')
    exact={'availability':'MEASURED','complete':True,'records':records,'put_attempts':put_total,'head_attempts':head_total,'bytes':size}
    if any(status.get(k)!=v for k,v in exact.items()):fail('COLLECTOR_DECLARED_STATUS_MISMATCH')
    report.update(complete=not errors,status='VERIFIED' if not errors else 'INCOMPLETE',records=records,put_attempts=put_total,head_attempts=head_total,bytes=size)
    return report

def trace_integrity(path, expected_attempt_id=None):
    """Validate all archived event bytes without publishing durations or event payloads."""
    counts = {}; events = 0; ids = set(); errors = []
    with Path(path).open() as stream:
        for line_number, line in enumerate(stream, 1):
            row = json.loads(line); events += 1
            key = row.get('event_id', row.get('id'))
            if key is not None:
                if key in ids:
                    errors.append('DUPLICATE_EVENT_ID')
                ids.add(key)
            if expected_attempt_id is not None and row.get('attempt_id', expected_attempt_id) != expected_attempt_id:
                errors.append('CROSS_ATTEMPT_TRACE_EVENT')
            label = str(row.get('name', row.get('boundary', row.get('event_type', 'UNKNOWN'))))
            counts[label] = counts.get(label, 0) + 1
    return {'status': 'VERIFIED' if not errors else 'INVALID', 'events': events,
            'errors': sorted(set(errors)), 'sha256': digest(path)}


def overhead_report(pairs, config, cell_statuses=None):
    """Pairs contain cell_id, treatment, handler_total_ns; use matched cell medians."""
    import statistics
    from reporting import percentile
    cloudwatch_only = config.get('platform_capture', {}).get('mode') == 'cloudwatch_only'
    internal = config.get('platform_capture', {}).get('mode') == 'telemetry_api_internal'
    groups = {}
    for row in pairs:
        groups.setdefault(row['cell_id'], {}).setdefault(row['treatment'], []).append(row['handler_total_ns'])
    ratios, missing = [], []
    for cell, group in groups.items():
        if cell_statuses is not None and any(cell_statuses.get(cell + '-' + t, {}).get('feasibility_status') != 'FEASIBLE_COMPLETE' for t in ('off', 'on')):
            continue
        if not group.get('on') or not group.get('off'):
            missing.append(cell); continue
        off, on = statistics.median(group['off']), statistics.median(group['on'])
        if off <= 0:
            raise ValueError('NONPOSITIVE_OVERHEAD_BASELINE')
        ratios.append(on / off - 1)
    median, p95 = (statistics.median(ratios), percentile(ratios, .95)) if ratios else (None, None)
    limits = config['qualification']
    coverage = None
    if cell_statuses is not None:
        coverage = {'expected_base_cells': 160, 'accounted_base_cells': 0,
                    'jointly_feasible': [], 'jointly_infeasible': [],
                    'feasibility_transitions': [], 'incomplete_or_capture_failure': [],
                    'reviewed_unavailable_controls': [], 'original_full_matched_comparison_satisfied': False}
        bases = {key.rsplit('-', 1)[0] for key in cell_statuses}
        for cell in sorted(bases):
            treatments = {t: cell_statuses.get(cell + '-' + t, {}).get('feasibility_status', 'UNKNOWN') for t in ('off', 'on')}
            known = {'FEASIBLE_COMPLETE', 'CONFIRMED_INFEASIBLE_IN_CAPTURE'}
            unavailable = [t for t, value in treatments.items() if value == 'REVIEWED_CAPTURE_UNAVAILABLE']
            if unavailable:
                from q18_unavailable import CELL, APPROVAL_SHA
                from q18_on_unavailable import CELL as ON_CELL, APPROVAL_SHA as ON_APPROVAL_SHA
                from q18_n1_unavailable import CELL as N1_CELL, APPROVAL_SHA as N1_APPROVAL_SHA
                approved_hashes = {CELL: APPROVAL_SHA, ON_CELL: ON_APPROVAL_SHA, N1_CELL: N1_APPROVAL_SHA}
                reviews = {t: cell_statuses.get(cell + '-' + t, {}).get('reviewed_unavailable')
                           for t in unavailable}
                valid = all(cell + '-' + t in approved_hashes and reviews[t]
                            and reviews[t].get('approval_sha256') == approved_hashes[cell + '-' + t]
                            for t in unavailable)
                valid = valid and all(value in known or t in unavailable for t, value in treatments.items())
                if not valid:
                    coverage['incomplete_or_capture_failure'].append({'cell_id': cell, 'treatments': treatments})
                    continue
                coverage['accounted_base_cells'] += 1
                coverage['reviewed_unavailable_controls'].append({'cell_id': cell,
                    'treatments': treatments, 'approval': reviews.get('off'), 'approvals': reviews,
                    'comparison_status': 'MISSING_CONTROL_COMPARISON',
                    'overhead_ratio': None, 'feasibility_change_inference': None})
                if cell not in missing:
                    missing.append(cell)
                continue
            if any(value not in known for value in treatments.values()):
                coverage['incomplete_or_capture_failure'].append({'cell_id': cell, 'treatments': treatments})
                continue
            coverage['accounted_base_cells'] += 1
            if len(set(treatments.values())) != 1:
                coverage['feasibility_transitions'].append({'cell_id': cell, 'treatments': treatments})
            elif treatments['on'] == 'FEASIBLE_COMPLETE':
                coverage['jointly_feasible'].append(cell)
            else:
                coverage['jointly_infeasible'].append(cell)
        coverage['complete'] = (len(bases) == 160 and coverage['accounted_base_cells'] == 160
                                and len(ratios) == len(coverage['jointly_feasible'])
                                and set(missing) == {r['cell_id'] for r in coverage['reviewed_unavailable_controls']})
        coverage['original_full_matched_comparison_satisfied'] = bool(coverage['complete'] and not coverage['reviewed_unavailable_controls'])
        coverage['admission_limitation'] = ('OWNER_APPROVED_MISSING_CONTROL_COMPARISON'
            if coverage['reviewed_unavailable_controls'] else None)
    return {'paired_cells': len(ratios), 'missing_cells': missing, 'feasibility_coverage': coverage, 'median_overhead_fraction': median,
            'p95_overhead_fraction': p95, 'preferred_targets_met': bool(ratios) and median <= limits['preferred_median_instrumentation_overhead_fraction'] and p95 <= limits['preferred_p95_instrumentation_overhead_fraction'],
            'acceptance': 'USER_ACCEPTS_HIGHER_OVERHEAD_REPORT_INSTRUMENTED_TIMINGS',
            'measurement_scope': {'estimand': 'INCREMENTAL_DETAILED_EVENT_TRACING_OVERHEAD',
                'differing_control': {'on': {'trace_enabled': True}, 'off': {'trace_enabled': False}},
                'common_controls': ['same instrumented worker binary', 'same query and resource configuration',
                    'outer stage timers', 'worker resource sampler',
                    'external Telemetry API extension absent in both treatments' if cloudwatch_only else 'same internal Telemetry API collector in the worker process' if internal else 'same external Telemetry API extension',
                    'same result validation and artifact persistence protocol'],
                'platform_capture_mode': 'cloudwatch_only' if cloudwatch_only else 'telemetry_api_internal' if internal else 'telemetry_api_and_cloudwatch',
                'external_extension': 'NOT_DEPLOYED' if cloudwatch_only or internal else 'SHARED_DEPLOYED_CONTROL',
                'internal_collector': 'SHARED_IN_PROCESS_CONTROL' if internal else 'NOT_DEPLOYED',
                'worker_resource_sampler_includes_collector_threads': internal,
                'raw_telemetry_api_events': 'NOT_INSTRUMENTED_BY_PROFILE' if cloudwatch_only else 'REQUIRED_FOR_PLATFORM_QUALIFICATION',
                'interpretation': 'The on/off ratio measures the incremental detailed-event capture cost under shared instrumentation.',
                'not_estimated': ['total instrumentation overhead versus unmodified DataFusion',
                                  'external extension cost versus an extension-free worker',
                                  'outer timers or resource sampler cost',
                                  'internal collector cost versus a collector-free worker']},
            'observation_label': 'WORKER_FULL_TRACE_CLOUDWATCH_ONLY_RUNTIME' if cloudwatch_only else 'FULLY_INSTRUMENTED_RUNTIME',
            'overhead_is_a_rejection_gate': False}


SCENARIO_REQUIREMENTS = (
    'compressed_pages', 'uncompressed_pages', 'dictionary_decode', 'plain_decode',
    'predicate_decode', 'projected_column_decode', 'nullable_data', 'nonnullable_data',
    'actual_input_types', 'early_limit_or_cancellation', 'multi_partition', 'join_build_probe',
    'aggregation_update_merge', 'sort_spill_write_read', 'native_metrics_on_stream_drop',
    'missing_vs_zero', 'consecutive_invocation_isolation', 'unknown_native_metrics',
    'corrupt_page', 'checksum_failure', 'storage_pressure', 'upload_failure', 'interrupted_execution')


def scenario_coverage(root, evidence_path, required=SCENARIO_REQUIREMENTS):
    """A coverage declaration needs executed, source-bound evidence, not hook-name presence."""
    from archive import contained
    root=Path(root).resolve();path=contained(root,Path(evidence_path).resolve().relative_to(root))
    if not path.exists():
        return {'complete':False,'status':'MISSING_SCENARIO_EVIDENCE','missing':list(required),'scenarios':{}}
    evidence=json.loads(path.read_text());errors=[];results={}
    identities=evidence.get('source_identities',[])
    if not identities:errors.append('MISSING_SOURCE_IDENTITIES')
    for source in identities:
        candidate=contained(root,source['path'])
        if not candidate.is_file() or digest(candidate)!=source['sha256']:
            errors.append('STALE_SOURCE:'+source['path'])
    for name in required:
        item=evidence.get('scenarios',{}).get(name,{})
        issues=[];refs=item.get('evidence',[]);checks=item.get('checks',{})
        if item.get('passed') is not True or not checks or any(value is not True for value in checks.values()):
            issues.append('REQUIRED_ASSERTIONS_NOT_PASSED')
        if not refs:issues.append('MISSING_EXECUTION_ARTIFACTS')
        for ref in refs:
            candidate=contained(root,ref['path'])
            if not candidate.is_file() or digest(candidate)!=ref['sha256']:issues.append('EVIDENCE_HASH_MISMATCH')
        receipt=item.get('action_receipt',{})
        if not receipt.get('path'):issues.append('MISSING_TERMINAL_ACTION_RECEIPT')
        else:
            terminal=contained(root,receipt['path'])
            if (not terminal.is_file() or digest(terminal)!=receipt.get('sha256')
                    or json.loads(terminal.read_text()).get('status')!='SUCCEEDED'):
                issues.append('ACTION_NOT_SUCCESSFUL_OR_CHANGED')
        results[name]={'passed':not issues,'errors':issues,'evidence':refs,'checks':checks}
    missing=[name for name,value in results.items() if not value['passed']]
    return {'complete':not errors and not missing,'source_errors':errors,'missing':missing,'scenarios':results,
        'source':{'path':str(path.relative_to(root)),'sha256':digest(path)},
        'semantics':'Execution artifacts plus explicit assertions bound to the current instrumented sources. Registered boundary names alone do not establish scenario coverage.'}


def _nonnegative_integer(value):
    return isinstance(value,int) and not isinstance(value,bool) and value>=0


def _sample_worker_rss(sample):
    """Return (lifetime high-water, current RSS) for the identified worker.

    Schema 4 separates helper and target. Never substitute helper resources for
    missing/invalid target data. Current RSS is not a lifetime high-water mark.
    """
    if sample.get('schema_version') == 4:
        target = sample.get('target', {})
        if (target.get('availability') not in ('MEASURED', 'PARTIAL')
                or not _nonnegative_integer(target.get('pid')) or target['pid'] == 0
                or not _nonnegative_integer(target.get('expected_start_ticks'))
                or not _nonnegative_integer(target.get('observed_start_ticks'))
                or target.get('observed_start_ticks') != target['expected_start_ticks']):
            return None, None
        memory = target.get('memory') or {}
        pages, page_size, resident = (memory.get(key) for key in
            ('resident_pages', 'page_size_bytes', 'resident_bytes'))
        current = resident if (all(_nonnegative_integer(value) for value in (pages, page_size, resident))
            and page_size > 0 and resident == pages * page_size) else None
        status = target.get('proc_status')
        matches = re.findall(r'^VmHWM:\s*([0-9]+)\s+kB\s*$', status, re.MULTILINE) if isinstance(status, str) else []
        high_water = int(matches[0]) * 1024 if len(matches) == 1 else None
        return high_water, current
    if sample.get('schema_version') == 3:
        usage = sample.get('sample', {}).get('rusage') or {}
        native, unit = usage.get('max_rss_native'), usage.get('max_rss_unit')
        return (native * (1024 if unit == 'KiB' else 1)
                if _nonnegative_integer(native) and unit in ('bytes', 'KiB') else None), None
    return None, None


def _resource_diagnostics(root,record):
    """Use saved process samples as scoped observations, never as isolated operator memory."""
    from archive import contained
    obs=record.get('observation',{});trace=obs.get('trace_index',{})
    metadata=trace.get('metadata',{});diagnostics={};availability={}
    if not isinstance(metadata,dict):metadata={}
    before=metadata.get('resource-boundary-planning_end',{}).get('rusage',{}) or {}
    after=metadata.get('resource-boundary-query_collection_end',{}).get('rusage',{}) or {}
    values=[before.get('user_cpu_ns'),before.get('system_cpu_ns'),after.get('user_cpu_ns'),after.get('system_cpu_ns')]
    if all(_nonnegative_integer(v) for v in values) and values[2]>=values[0] and values[3]>=values[1]:
        diagnostics['planning_end_to_collection_end_process_cpu_ns']=(values[2]-values[0])+(values[3]-values[1])
    else:diagnostics['planning_end_to_collection_end_process_cpu_ns']=None
    from application_timing import CONTRACT, PREFIX_BOUNDARY
    raw_stages=obs.get('stages_ns',{})
    full_boundary=(obs.get('model_target_boundary')==CONTRACT
        or obs.get('application_completion',{}).get('contract')==CONTRACT
        or PREFIX_BOUNDARY in obs.get('boundary',{}).get('handler',''))
    timing_boundary=CONTRACT if full_boundary else 'LEGACY_PREFIX_TIMING'
    if full_boundary:
        direct=obs.get('application_completion',{}).get('application_stages_ns',{})
        full_stages=obs.get('model_stages_ns',direct)
        candidates={'handler_ns':full_stages.get('handler_ns'),
            'handler_prefix_ns':raw_stages.get('handler_ns'),
            'finalization_suffix_ns':full_stages.get('finalization_suffix_ns'),
            'query_collect_ns':raw_stages.get('query_collect_ns')}
    else:
        candidates={name:raw_stages.get(name) for name in ('handler_ns','query_collect_ns')}
    for name,value in candidates.items():
        diagnostics[name]=value if _nonnegative_integer(value) else None
    chunks=trace.get('chunks')
    diagnostics['trace_chunk_bytes']=sum(c['bytes'] for c in chunks) if isinstance(chunks,list) and all(_nonnegative_integer(c.get('bytes')) for c in chunks) else None
    spill=[];seen=set()
    for node in obs.get('nodes',[]):
        for metric in node.get('metrics',[]):
            if metric.get('variant')!='SpilledBytes' or metric.get('unit')!='bytes' or metric.get('availability')!='MEASURED':continue
            value=metric.get('value');ident=(node.get('node_id'),metric.get('partition_id'),json.dumps(metric.get('labels',[]),sort_keys=True))
            if ident in seen:raise ValueError('DUPLICATE_SPILL_METRIC_IN_DIAGNOSTICS')
            seen.add(ident)
            if isinstance(value,str) and value.isdigit():value=int(value)
            if not _nonnegative_integer(value):raise ValueError('INVALID_SPILL_BYTES_IN_DIAGNOSTICS')
            spill.append(value)
    diagnostics['native_cumulative_spilled_bytes']=sum(spill) if spill else None
    availability['native_cumulative_spilled_bytes']='MEASURED' if spill else 'NOT_PRESENT_OR_NOT_RECORDED'
    samples=[];source=None
    index_path=record.get('artifact_index_path')
    if root is not None and index_path:
        index=contained(root,index_path)
        if index.is_file():
            candidates=[a for a in json.loads(index.read_text()).get('artifacts',[])
                if a.get('source',{}).get('key',a.get('source',{}).get('s3_key','')).endswith(('/resources.jsonl','/trace/target-process.jsonl'))]
            unique={a['sha256']:a for a in candidates}
            if len(unique)>1:raise ValueError('AMBIGUOUS_RESOURCE_SAMPLER_ARTIFACT')
            if unique:
                item=next(iter(unique.values()));path=contained(root,item['path'])
                if digest(path)!=item['sha256']:raise ValueError('RESOURCE_SAMPLER_HASH_MISMATCH')
                # Streaming aggregation keeps large sample logs bounded in memory.
                source={'path':item['path'],'sha256':item['sha256']};count=0;rss=None;current_rss=None;workspace=None;spill_workspace=None;partial=0
                sampler_versions=set(); missing_worker_rss=0
                with path.open() as stream:
                    for line in stream:
                        sample=json.loads(line);count+=1
                        version=sample.get('schema_version')
                        sampler_versions.add(version if version in (3,4) else 'UNSUPPORTED')
                        high_water,current=_sample_worker_rss(sample)
                        if high_water is not None:rss=high_water if rss is None else max(rss,high_water)
                        if current is not None:current_rss=current if current_rss is None else max(current_rss,current)
                        if high_water is None:missing_worker_rss+=1
                        work=sample.get('workspace',{});roles=work.get('bytes_by_role',{})
                        if work.get('availability')!='MEASURED':partial+=1
                        if isinstance(roles,dict) and work.get('availability')=='MEASURED' and all(_nonnegative_integer(v) for v in roles.values()):
                            total=sum(roles.values());workspace=total if workspace is None else max(workspace,total)
                        spill=roles.get('spill') if isinstance(roles,dict) else None
                        if _nonnegative_integer(spill):spill_workspace=spill if spill_workspace is None else max(spill_workspace,spill)
                diagnostics['process_lifetime_peak_rss_bytes']=rss
                diagnostics['sampled_worker_rss_peak_bytes']=current_rss
                diagnostics['sampled_attempt_workspace_peak_bytes']=workspace
                diagnostics['sampled_spill_workspace_peak_bytes']=spill_workspace
                availability['sampled_attempt_workspace_peak_bytes']=('NOT_RECORDED' if workspace is None
                    else 'PARTIAL' if partial else 'MEASURED_SAMPLES_NOT_CONTINUOUS_PEAK')
                availability['sampled_worker_rss_peak_bytes']='MEASURED_SAMPLES_NOT_CONTINUOUS_PEAK' if current_rss is not None else 'NOT_RECORDED'
                availability['sampled_spill_workspace_peak_bytes']=('NOT_RECORDED' if spill_workspace is None
                    else 'PARTIAL' if partial else 'MEASURED_SAMPLES_NOT_CONTINUOUS_PEAK')
                availability['resource_samples']={'count':count,'partial_workspace_samples':partial,
                    'missing_worker_lifetime_rss_samples':missing_worker_rss,'schema_versions':sorted(sampler_versions,key=str)}
    for name in ('process_lifetime_peak_rss_bytes','sampled_worker_rss_peak_bytes','sampled_attempt_workspace_peak_bytes','sampled_spill_workspace_peak_bytes'):
        diagnostics.setdefault(name,None)
    for name,value in diagnostics.items():availability.setdefault(name,'MEASURED' if value is not None else 'NOT_RECORDED')
    return {'values':diagnostics,'availability':availability,'resource_source':source,
        'scope':{'handler_timing_boundary':timing_boundary,'cpu':'Worker process boundary snapshots, planning-end to collection-end bracket; includes any in-process work active in that configuration and may include snapshot/archive work.',
                 'rss':'Worker process lifetime high-water RSS; may include previous warm invocations; not invocation allocation. Schema-4 helper memory is excluded; sampled current worker RSS is reported separately.',
                 'workspace':'Maximum observed 100ms samples, not a guaranteed continuous peak; absent spill counter is not zero.',
                 'spill':'Sum of native cumulative SpilledBytes counters; not peak spill storage.'}}


def full_overhead_diagnostics(root,records):
    """Compare all named diagnostics, preserving failures and missing observations."""
    import statistics
    from collections import Counter
    root=Path(root).resolve() if root is not None else None
    attempts=[];groups={}
    for record in records:
        if record.get('record_type')!='OUTCOME' or record.get('block')!='overhead':continue
        cell,treatment=record['cell_id'].rsplit('-',1)
        if treatment not in ('on','off'):raise ValueError('UNKNOWN_OVERHEAD_TREATMENT')
        obs=record.get('observation',{});flags=record.get('qualification',{})
        post=obs.get('feature_snapshots',{}).get('postplan',{})
        fingerprint=post.get('plan_fingerprint') or ({'version':post.get('canonicalization_version'),'sha256':post.get('plan_sha256')} if post.get('plan_sha256') else None)
        row={'cell_id':cell,'treatment':treatment,'attempt_id':record['attempt_id'],'cohort':record.get('cohort'),
             'eligible':flags.get('benchmark_eligible') is True,'query_correct':flags.get('query_correct'),
             'plan_parity_status':obs.get('plan_parity_status'),'physical_plan_fingerprint':fingerprint,
             'trace_complete':flags.get('trace_complete'),'failure_category':(obs.get('failure') or {}).get('category'),
             'platform':record.get('platform'),**_resource_diagnostics(root,record)}
        attempts.append(row);groups.setdefault(cell,{}).setdefault(treatment,[]).append(row)
    cells=[]
    for cell,treatments in sorted(groups.items()):
        retained={t:[r for r in treatments.get(t,[]) if r['cohort']=='retained' and r['eligible']] for t in ('on','off')}
        metrics={}
        names=sorted({key for rs in treatments.values() for row in rs for key in row['values']})
        for name in names:
            values={t:[r['values'][name] for r in retained[t] if r['values'].get(name) is not None] for t in ('on','off')}
            med={t:statistics.median(v) if v else None for t,v in values.items()}
            paired=all(med[t] is not None for t in ('on','off'))
            metrics[name]={'on_median':med['on'],'off_median':med['off'],
                'on_minus_off':med['on']-med['off'] if paired else None,
                'on_over_off':med['on']/med['off'] if paired and med['off']>0 else None,
                'available_counts':{t:len(values[t]) for t in ('on','off')},
                'retained_counts':{t:len(retained[t]) for t in ('on','off')},
                'status':'PAIRED' if paired else 'MISSING_PAIRED_MEASUREMENTS'}
        plans={t:{json.dumps(r['physical_plan_fingerprint'],sort_keys=True) for r in retained[t] if r['physical_plan_fingerprint']} for t in ('on','off')}
        known=all(retained[t] and len(plans[t])==1 and all(r['physical_plan_fingerprint'] for r in retained[t]) for t in ('on','off'))
        parity='MATCH' if known and plans['on']==plans['off'] else 'MISMATCH' if known else 'NOT_CHECKED'
        cells.append({'cell_id':cell,'metrics':metrics,'on_off_plan_parity':parity,
            'correctness':{t:dict(Counter(str(r['query_correct']) for r in treatments.get(t,[]))) for t in ('on','off')},
            'failures':{t:dict(Counter(r['failure_category'] or 'NONE_REPORTED' for r in treatments.get(t,[]))) for t in ('on','off')},
            'trace_completeness':{t:dict(Counter(str(r['trace_complete']) for r in treatments.get(t,[]))) for t in ('on','off')}})
    return {'schema_version':3,'attempts':attempts,'cells':cells,
        'same_physical_plan_violations':[r['cell_id'] for r in cells if r['on_off_plan_parity']=='MISMATCH'],
        'interpretation':'Matched retained cell medians for timing/resource comparisons; all attempts remain visible for correctness, trace and feasibility outcomes. Missing measurements stay null.'}


def write_admission_supplement(root,config):
    from actions import atomic_create_json
    from controller import read_records,ledger_path
    from operations import derivation_provenance
    root=Path(root).resolve();ledger=ledger_path(root,'overhead')
    scenarios_path=root/'evidence/validation/scenario-evidence.json'
    coverage=scenario_coverage(root,scenarios_path)
    records=read_records(ledger)
    diagnostics=full_overhead_diagnostics(root,records)
    from q18_unavailable import approved_unavailable, BASE
    unavailable=approved_unavailable(root,config,'overhead',records)
    import uuid
    output=root/'evidence/qualification/admission'/uuid.uuid4().hex/'admission-supplement.json'
    atomic_create_json(output,{'schema_version':3,'scenario_coverage':coverage,'overhead_diagnostics':diagnostics,
        'owner_approved_unavailable_controls':unavailable,
        'original_full_matched_comparison_satisfied':not bool(unavailable),
        'missing_control_comparison_count':len({cell.rsplit('-',1)[0] for cell in unavailable})})
    inputs=[ledger]+([scenarios_path] if scenarios_path.exists() else [])
    if unavailable:
        inputs.extend(root/(BASE+name) for name in ('owner-unavailable-approval-20261113.json',
            'proposed-unavailable-disposition.json', 'assessment-and-preservation.json'))
    if 'Q18-sf10-m1769-n2-on' in unavailable:
        from q18_on_unavailable import BASE as ON_BASE
        inputs.extend(root/(ON_BASE+name) for name in ('owner-on-unavailable-approval-20261114.json',
            'proposed-on-unavailable-disposition.json'))
    if 'Q18-sf10-m1769-n1-off' in unavailable:
        from q18_n1_unavailable import BASE as N1_BASE
        inputs.extend(root/(N1_BASE+name) for name in ('owner-unavailable-approval.json',
            'proposed-unavailable-disposition-v1.json','assessment-and-preservation-v1.json'))
    provenance=output.with_suffix('.provenance.json')
    atomic_create_json(provenance,derivation_provenance(root,[output],inputs,
        ['qualification.py','controller.py','q18_unavailable.py','q18_on_unavailable.py','q18_n1_unavailable.py','q6_cap16_extension.py','fresh_qualification_budget_policy.py','budget_policy.py','recovery_activation.py','q6_activation_state.py','operations.py'],'instrumentation_admission_supplement'))
    if not coverage['complete']:raise ValueError('INSTRUMENTATION_SCENARIO_COVERAGE_INCOMPLETE:'+','.join(coverage.get('missing',[])))
    if diagnostics['same_physical_plan_violations']:raise ValueError('ON_OFF_PHYSICAL_PLAN_MISMATCH')
    return {'status':'ADMISSION_SUPPLEMENT_VERIFIED','artifact_paths':[output,provenance]}
