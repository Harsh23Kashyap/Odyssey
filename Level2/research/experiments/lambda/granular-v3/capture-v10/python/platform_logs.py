"""Archive complete CloudWatch pages and join platform boundaries by request ID.

CloudWatch and Lambda REPORT durations are never substituted for application timers.
The collector is bounded and records an incomplete pagination result explicitly.
"""
from __future__ import annotations
from collections import defaultdict
import json
import hashlib
from pathlib import Path
import re
import time
import uuid
from actions import atomic_create, atomic_create_json, digest
from controller import block_ledger_binding, ledger_path, read_records
from qualification import platform_report


def parse_event(event):
    message = event.get('message', '')
    result = {'event_id': event.get('eventId'), 'log_stream': event.get('logStreamName'),
              'timestamp_ms': event.get('timestamp'), 'ingestion_timestamp_ms': event.get('ingestionTime'),
              'kind': 'UNCLASSIFIED', 'request_id': None, 'message': message}
    match = re.search(r'\b(?:REPORT|START|END) RequestId:\s*([a-zA-Z0-9-]+)', message)
    if match:
        result['request_id'] = match.group(1)
        result['kind'] = 'REPORT' if 'REPORT RequestId:' in message else 'START' if 'START RequestId:' in message else 'END'
        if result['kind'] == 'REPORT':
            result['platform'] = platform_report(message.strip(), result['request_id'])
            status = re.search(r'(?:\t|\s)Status:\s*(\S+)', message)
            error_type = re.search(r'(?:\t|\s)Error Type:\s*(\S+)', message)
            result['platform']['status'] = status.group(1) if status else None
            result['platform']['error_type'] = error_type.group(1) if error_type else None
    elif message.startswith('INIT_REPORT'):
        result['kind'] = 'INIT_REPORT_UNJOINED'
    else:
        try:
            structured = json.loads(message)
        except (ValueError, TypeError):
            structured = None
        if isinstance(structured, dict):
            # Preserve arbitrary future platform event types. Request identity is mandatory to join.
            result['kind'] = structured.get('type', 'STRUCTURED_LOG')
            record = structured.get('record', {})
            result['request_id'] = record.get('requestId') if isinstance(record, dict) else None
            result['structured'] = structured
    return result


def epoch_current_environment_status(current_ids, attempt_environments, status_checks, telemetry_integrity, joins):
    """Require ENV only for executions; typed N/A rows were validated upstream."""
    telemetry = {r['attempt_id']: r for r in telemetry_integrity}
    reports = {r['attempt_id']: r for r in joins}
    if len(telemetry) != len(telemetry_integrity) or len(reports) != len(joins):
        raise ValueError('EPOCH_DUPLICATE_INTEGRITY_IDENTITY')
    exempt = set()
    for aid in current_ids:
        row = telemetry.get(aid, {})
        status = row.get('status')
        if status in ('NOT_APPLICABLE_PROVEN_PRESEND', 'NOT_APPLICABLE_DEFINITE_REJECTION'):
            report = reports.get(aid, {})
            if row.get('complete') is not True or report.get('status') != status or row.get('request_id') is not None or report.get('request_id') is not None:
                raise ValueError('EPOCH_NONEXECUTION_INTEGRITY_CONFLICT')
            if status == 'NOT_APPLICABLE_PROVEN_PRESEND' and (not row.get('nonexecution_proof') or row.get('nonexecution_proof') != report.get('nonexecution_proof')):
                raise ValueError('EPOCH_NONEXECUTION_PROOF_CONFLICT')
            exempt.add(aid)
    executed = set(current_ids) - exempt
    if any(not attempt_environments.get(aid) for aid in executed):
        raise ValueError('EPOCH_CURRENT_ENVIRONMENT_IDENTITY_MISSING')
    environments = set().union(*(attempt_environments.get(aid, set()) for aid in executed))
    current_status = [r for r in status_checks if r['environment_id'] in environments]
    if {r['environment_id'] for r in current_status} != environments:
        raise ValueError('EPOCH_CURRENT_ENVIRONMENT_STATUS_MISSING')
    return current_status


def join_reports(attempts, events, root=None):
    by_request = defaultdict(list)
    unique_events = {}; duplicate_ids = []
    for event in events:
        identity = event.get('eventId')
        if identity in unique_events and identity is not None:
            if unique_events[identity] != event:
                raise ValueError('CLOUDWATCH_EVENT_ID_CONTENT_CONFLICT')
            duplicate_ids.append(identity); continue
        if identity is not None:
            unique_events[identity] = event
        parsed = parse_event(event)
        if parsed['request_id']:
            by_request[parsed['request_id']].append(parsed)
    joined = []
    for attempt in attempts:
        if attempt.get('record_type') == 'RESOLUTION' and attempt.get('outcome') == 'PROVEN_NONEXECUTION_BEFORE_SEND':
            if root is None:
                raise ValueError('PRESEND_ROOT_PROOF_REQUIRED')
            from presend_resolution import validate
            proof = validate(root, attempt)
            joined.append({'attempt_id':attempt['attempt_id'], 'cell_id':attempt.get('cell_id'), 'request_id':None, 'event_ids':[], 'platform':None, 'status':'NOT_APPLICABLE_PROVEN_PRESEND', 'nonexecution_proof':proof})
            continue
        if attempt.get('record_type') == 'RESOLUTION' and attempt.get('outcome') == 'DEFINITE_REJECTION_NO_EXECUTION':
            joined.append({'attempt_id': attempt['attempt_id'], 'cell_id': attempt.get('cell_id'),
                           'request_id': None, 'event_ids': [], 'platform': None,
                           'status': 'NOT_APPLICABLE_DEFINITE_REJECTION'})
            continue
        request = attempt.get('observation', {}).get('request_id', attempt.get('request_id'))
        matching = by_request.get(request, []) if request else []
        reports = [e for e in matching if e['kind'] == 'REPORT']
        row = {'attempt_id': attempt['attempt_id'], 'cell_id': attempt.get('cell_id'), 'request_id': request,
               'event_ids': [e['event_id'] for e in matching], 'platform': None,
               'status': 'REQUEST_ID_UNKNOWN' if not request else 'MISSING_REPORT' if not reports else 'AMBIGUOUS_REPORT' if len(reports) != 1 else 'JOINED'}
        if len(reports) == 1:
            row['platform'] = reports[0]['platform']
            if not row['platform'].get('join_complete'):
                row['status'] = 'INCOMPLETE_REPORT'
        joined.append(row)
    return {'joins': joined, 'duplicate_event_ids': duplicate_ids,
            'unjoined_request_ids': sorted(set(by_request) - {r['request_id'] for r in joined if r['request_id']})}


def reviewed_cohort_environment_status(current_ids, attempt_environments, status_checks,
                                       telemetry_integrity, joins, process_observations=None,
                                       attribution_proofs=None):
    """Select environment status only through exact current attempt attribution."""
    current = set(current_ids)
    telemetry_rows = {row['attempt_id']: row for row in telemetry_integrity}
    join_rows = {row['attempt_id']: row for row in joins}
    if len(telemetry_rows) != len(telemetry_integrity) or len(join_rows) != len(joins):
        raise ValueError('PLATFORM_COHORT_DUPLICATE_EVIDENCE_ID')
    if not current <= set(telemetry_rows) or not current <= set(join_rows):
        raise ValueError('PLATFORM_COHORT_EVIDENCE_COVERAGE')
    status_rows = {row['environment_id']: row for row in status_checks}
    if len(status_rows) != len(status_checks):
        raise ValueError('PLATFORM_COHORT_DUPLICATE_ENVIRONMENT_STATUS')

    n_a = {'NOT_APPLICABLE_PROVEN_PRESEND', 'NOT_APPLICABLE_DEFINITE_REJECTION'}
    executed_environments = set()
    for attempt_id in current:
        integrity = telemetry_rows[attempt_id]
        report = join_rows[attempt_id]
        integrity_status = integrity.get('status')
        report_status = report.get('status')
        if integrity_status in n_a or report_status in n_a:
            if (integrity_status not in n_a or report_status != integrity_status
                    or integrity.get('complete') is not True
                    or integrity.get('request_id') is not None
                    or report.get('request_id') is not None):
                raise ValueError('PLATFORM_COHORT_UNEXPECTED_NOT_APPLICABLE')
            if integrity_status == 'NOT_APPLICABLE_PROVEN_PRESEND':
                proof = integrity.get('nonexecution_proof')
                if not proof or proof != report.get('nonexecution_proof'):
                    raise ValueError('PLATFORM_COHORT_PRESEND_PROOF_CONFLICT')
            continue
        if integrity_status is not None and integrity_status.startswith('NOT_APPLICABLE_'):
            raise ValueError('PLATFORM_COHORT_UNEXPECTED_NOT_APPLICABLE')
        request_id = report.get('request_id')
        if not request_id or integrity.get('request_id') != request_id:
            raise ValueError('PLATFORM_COHORT_REQUEST_ID_MISSING_OR_CONFLICT')
        environments = attempt_environments.get(attempt_id, set())
        if not isinstance(environments, (set, frozenset)) or len(environments) != 1:
            if process_observations is None:
                raise ValueError('PLATFORM_COHORT_ENVIRONMENT_ATTRIBUTION_MISSING_OR_CONFLICT')
            from platform_process_attribution import validate_late_oom_report
            proof = validate_late_oom_report(request_id, environments,
                process_observations.get(attempt_id, []), report.get('platform', {}))
            if attribution_proofs is not None:
                attribution_proofs[attempt_id] = proof
        executed_environments.update(environments)

    selected = []
    for environment_id in sorted(executed_environments):
        row = status_rows.get(environment_id)
        if row is None:
            selected.append({'environment_id': environment_id, 'status_found': False,
                             'integrity_complete': False, 'violations': {'status_missing': True},
                             'pending_files': None, 'pending_bytes': None,
                             'export_errors': None, 'shutdown_flush_complete': False})
        else:
            selected.append(row)
    return selected


def platform_completeness_scope(joins, telemetry_integrity, status_checks, attempt_ids, binding,
                                cohort=None, current_environment_status=None):
    """Retain all-history diagnostics and require complete evidence for current attempts."""
    identities = set(attempt_ids)
    joined_ids = [row['attempt_id'] for row in joins]
    telemetry_ids = [row['attempt_id'] for row in telemetry_integrity]
    if (len(joined_ids) != len(set(joined_ids)) or len(telemetry_ids) != len(set(telemetry_ids))
            or set(joined_ids) != identities or set(telemetry_ids) != identities):
        raise ValueError('PLATFORM_SCOPE_ATTEMPT_COVERAGE_MISMATCH')
    if cohort is None:
        current, historical = identities, set()
        scope = 'ALL_RECORDED_TERMINAL_ATTEMPTS'
    else:
        current, historical = set(cohort['current_attempt_ids']), set(cohort['historical_attempt_ids'])
        if (not current or current & historical or current | historical != identities
                or cohort['identity'] != binding.get('deployment_cohort')
                or cohort.get('restart_review_sha256') != binding.get('restart_review_sha256')):
            raise ValueError('PLATFORM_SCOPE_COHORT_OR_FROZEN_IDENTITY_CHANGED')
        scope = 'CURRENT_DEPLOYMENT_COHORT_ALL_TERMINAL_ATTEMPTS'
    accepted_report_statuses = ('JOINED', 'NOT_APPLICABLE_DEFINITE_REJECTION', 'NOT_APPLICABLE_PROVEN_PRESEND')
    reports_complete = all(row['status'] in accepted_report_statuses for row in joins)
    environments_complete = (all(row['integrity_complete'] for row in status_checks)
        and (bool(status_checks) or all(row['status'] in ('NOT_APPLICABLE_DEFINITE_REJECTION','NOT_APPLICABLE_PROVEN_PRESEND') for row in joins)))
    telemetry = {row['attempt_id']: row for row in telemetry_integrity}
    current_runtime_complete = all(telemetry[identity]['complete'] for identity in current)
    current_joins = [row for row in joins if row['attempt_id'] in current]
    current_reports_complete = all(row['status'] in accepted_report_statuses for row in current_joins)
    current_status_rows = (list(current_environment_status) if current_environment_status is not None
                           else list(status_checks))
    current_environments_complete = (all(row['integrity_complete'] for row in current_status_rows)
        and (bool(current_status_rows) or all(row['status'] in ('NOT_APPLICABLE_DEFINITE_REJECTION',
                                                                'NOT_APPLICABLE_PROVEN_PRESEND')
                                               for row in current_joins)))
    all_runtime_complete = all(row['complete'] for row in telemetry_integrity)
    return {'platform_completeness_scope': scope,
        'current_cohort_attempt_ids': sorted(current), 'historical_reviewed_attempt_ids': sorted(historical),
        'current_cohort_runtime_done_complete': current_runtime_complete,
        'all_recorded_runtime_done_complete': all_runtime_complete,
        'all_recorded_platform_complete': reports_complete and all_runtime_complete and environments_complete,
        'current_cohort_reports_complete': current_reports_complete,
        'current_cohort_environment_integrity_complete': current_environments_complete,
        'all_recorded_reports_complete': reports_complete,
        'all_recorded_environment_integrity_complete': environments_complete,
        'current_cohort_environment_ids': sorted({row['environment_id'] for row in current_status_rows}),
        'current_cohort_platform_complete': current_reports_complete and current_runtime_complete and current_environments_complete,
        'historical_missing_runtime_done_attempts': sorted(identity for identity in historical if not telemetry[identity]['complete']),
        'current_missing_runtime_done_attempts': sorted(identity for identity in current if not telemetry[identity]['complete'])}


def collect(root, config, block, logs_client=None, max_pages_per_group=500, s3_client=None):
    root = Path(root)
    cloudwatch_only = config.get('platform_capture', {}).get('mode') == 'cloudwatch_only'
    binding = block_ledger_binding(root, config, block)
    records = read_records(ledger_path(root, block))
    if digest(ledger_path(root, block)) != binding['ledger_sha256']:
        raise ValueError('PLATFORM_LEDGER_CHANGED_DURING_SNAPSHOT')
    dispatches = [r for r in records if r['record_type'] == 'DISPATCH']
    if not dispatches:
        raise ValueError('NO_DISPATCHES_TO_COLLECT')
    outcomes = {r['attempt_id']: r for r in records if r['record_type'] in ('OUTCOME', 'RESOLUTION')}
    attempts = [outcomes.get(r['attempt_id'], r) for r in dispatches]
    started = min(r.get('dispatch_started_utc_ns', r.get('dispatch_utc_ns', 0)) for r in dispatches)
    if not started:
        raise ValueError('DISPATCH_TIME_REQUIRED_FOR_LOG_WINDOW')
    start_ms, end_ms = started // 1_000_000 - 300_000, time.time_ns() // 1_000_000
    if logs_client is None or (not cloudwatch_only and s3_client is None):
        from controller import session_clients
        session, _, s3, _ = session_clients(config)
        logs_client = logs_client or session.client('logs')
        s3_client = s3_client or s3
    capture_id = uuid.uuid4().hex
    directory = root / ('evidence/sealed-reserve/platform' if block == 'reserve' else 'evidence/platform') / block / capture_id
    # A shared function's later log pages may contain reserve activity. Keep such raw pages sealed,
    # while public block reports expose only joins for the requested block's known request IDs.
    reserve_started = ledger_path(root, 'reserve').exists() and ledger_path(root, 'reserve').stat().st_size > 0
    raw_directory = root / 'evidence/sealed-reserve/platform-shared-raw' / capture_id if reserve_started else directory
    atomic_create_json(directory / 'started.json', {'schema_version': 3, 'block': block, 'capture_id': capture_id,
        'start_time_ms': start_ms, 'end_time_ms': end_ms, 'max_pages_per_group': max_pages_per_group,
        'ledger_sha256': binding['ledger_sha256'], 'ledger_binding': binding, 'status': 'STARTED'})
    groups_by_memory = {}
    for dispatch in dispatches:
        memory = json.loads((root / dispatch['request_path']).read_text())['spec']['memory_mb']
        deployment_identity = dispatch.get('deployment_identity')
        function_name = deployment_identity.get('function_name') if isinstance(deployment_identity, dict) else None
        if not isinstance(function_name, str) or not function_name or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', function_name):
            raise ValueError('PLATFORM_DISPATCH_DEPLOYMENT_IDENTITY_MISSING_OR_INVALID')
        groups_by_memory.setdefault(memory, set()).add('/aws/lambda/' + function_name)
    all_events, pages, groups = [], [], []
    for memory in sorted(groups_by_memory):
        for group in sorted(groups_by_memory[memory]):
            token = None; seen_tokens = set(); complete = False
            for ordinal in range(max_pages_per_group):
                args = {'logGroupName': group, 'startTime': start_ms, 'endTime': end_ms, 'limit': 10000}
                if token:
                    args['nextToken'] = token
                response = logs_client.filter_log_events(**args)
                group_id = hashlib.sha256(group.encode()).hexdigest()[:12]
                path = raw_directory / f'm{memory}-{group_id}-page-{ordinal:05d}.json'
                atomic_create_json(path, {'request': args, 'response': response})
                pages.append({'path': str(path.relative_to(root)), 'sha256': digest(path)})
                all_events.extend(response.get('events', []))
                token = response.get('nextToken')
                if token is None:
                    complete = True; break
                if token in seen_tokens:
                    raise ValueError('CLOUDWATCH_PAGINATION_TOKEN_REPEATED; raw pages preserved')
                seen_tokens.add(token)
            groups.append({'log_group': group, 'pagination_complete': complete, 'next_token': token})
    result = join_reports(attempts, all_events, root=root)
    if cloudwatch_only:
        # This profile never subscribes to the Telemetry API or looks for its S3
        # objects. A REPORT is a separate platform boundary, not runtimeDone.
        ledger_stable = block_ledger_binding(root, config, block) == binding
        collection_complete = all(g['pagination_complete'] for g in groups)
        reports_complete = collection_complete and all(
            j['status'] in ('JOINED', 'NOT_APPLICABLE_DEFINITE_REJECTION', 'NOT_APPLICABLE_PROVEN_PRESEND') for j in result['joins'])
        platform_complete = reports_complete and ledger_stable and binding['terminal_full_block']
        result.update(schema_version=3, block=block, capture_id=capture_id, groups=groups,
            raw_pages=pages, ledger_binding=binding, ledger_stable=ledger_stable,
            collection_complete=collection_complete, reports_complete=reports_complete,
            platform_complete=platform_complete, platform_gate_eligible=platform_complete,
            platform_capture_mode='cloudwatch_only', external_extension='NOT_DEPLOYED',
            raw_telemetry_api_events='NOT_INSTRUMENTED_BY_PROFILE',
            runtime_done_status='NOT_INSTRUMENTED_BY_PROFILE',
            runtime_completion_source=None, block_duration_source='EXACT_REQUEST_ID_CLOUDWATCH_REPORT',
            telemetry_objects=[], raw_batches=[], global_objects=[], environment_integrity=[],
            telemetry_integrity=[{'attempt_id': a['attempt_id'],
                'request_id': a.get('observation', {}).get('request_id', a.get('request_id')),
                'complete': None, 'status': 'NOT_INSTRUMENTED_BY_PROFILE',
                'joined_event_types': [], 'logs_dropped_observed': None,
                'remote_status_covers_runtime_done': None} for a in attempts],
            telemetry_missing_attempts=[],
            distinction='REPORT duration/billed/init/max-memory are platform observations, not application stage timers. Telemetry API runtimeDone and extension integrity are not instrumented by this profile.')
        path = directory / 'index.json'; atomic_create_json(path, result)
        if not collection_complete:
            raise ValueError('CLOUDWATCH_PAGE_CAP_REACHED; index preserves continuation token, no complete claim')
        if block == 'reserve':
            return {'block': block, 'collection_complete': True, 'platform_complete': platform_complete,
                'platform_gate_eligible': platform_complete, 'ledger_binding': binding, 'integrity_only': True,
                'platform_capture_mode': 'cloudwatch_only', 'artifact_paths': [path]}
        return {'block': block, 'joins': len(result['joins']),
            'joined': sum(j['status'] == 'JOINED' for j in result['joins']),
            'missing': sum(j['status'] not in ('JOINED', 'NOT_APPLICABLE_DEFINITE_REJECTION', 'NOT_APPLICABLE_PROVEN_PRESEND') for j in result['joins']),
            'collection_complete': True, 'reports_complete': reports_complete,
            'platform_complete': platform_complete, 'platform_gate_eligible': platform_complete,
            'platform_capture_mode': 'cloudwatch_only', 'ledger_binding': binding,
            'qualification_scope': 'FINAL_FULL_BLOCK' if platform_complete else 'PARTIAL_OR_INCOMPLETE_COLLECTION_NO_BLOCK_GATE',
            'artifact_paths': [path]}
    telemetry = []; telemetry_by_attempt = defaultdict(list); raw_batches = {}; environments = set()
    from platform_downloads import download_page
    def mirror_platform_object(key, destination, expected=None, downloaded=None):
        if downloaded is None:
            response = s3_client.get_object(Bucket=config['aws']['bucket'], Key=key)
            body = response['Body']
            try:
                data = body.read()
            finally:
                body.close()
        else:
            response, data = downloaded
        sha = hashlib.sha256(data).hexdigest()
        if response.get('Metadata', {}).get('sha256') != sha or expected and expected != sha:
            raise ValueError('TELEMETRY_OBJECT_SHA256_METADATA_MISMATCH')
        path = destination / (sha + '.json'); atomic_create(path, data)
        try:
            parsed = json.loads(data)
        except (ValueError, UnicodeDecodeError):
            parsed = {'archive_parse_status': 'RAW_BYTES_PRESERVED_NOT_VALID_JSON'}
        return {'key': key, 'version_id': response.get('VersionId'), 'path': str(path.relative_to(root)),
                'bytes': len(data), 'sha256': sha}, parsed
    attempt_environments = {}
    process_observations = defaultdict(list)
    for dispatch in dispatches:
        request = json.loads((root / dispatch['request_path']).read_text())
        prefix = request['artifact_prefix'] + '/platform/'
        token = None
        for page in range(max_pages_per_group):
            args = {'Bucket': config['aws']['bucket'], 'Prefix': prefix, 'MaxKeys': 1000}
            if token:
                args['ContinuationToken'] = token
            listed = s3_client.list_objects_v2(**args)
            listing = directory / 'telemetry-listings' / f"{dispatch['attempt_id']}-{page:04d}.json"
            # boto3 datetime values in S3 listings are preserved as their ISO representation.
            normalized = json.loads(json.dumps(listed, default=lambda value: value.isoformat()))
            atomic_create_json(listing, {'request': args, 'response': normalized})
            for item, response, data in download_page(s3_client, config['aws']['bucket'], listed.get('Contents', [])):
                sha = hashlib.sha256(data).hexdigest()
                if response.get('Metadata', {}).get('sha256') != sha:
                    raise ValueError('TELEMETRY_OBJECT_SHA256_METADATA_MISMATCH')
                path = directory / 'telemetry-objects' / (sha + '.json')
                atomic_create(path, data)
                parsed = json.loads(data)
                if parsed.get('source') != 'AWS_TELEMETRY_API':
                    raise ValueError('UNEXPECTED_TELEMETRY_SOURCE')
                terminal = outcomes.get(dispatch['attempt_id'], {})
                exact_request = terminal.get('observation', {}).get('request_id', terminal.get('request_id'))
                for event in parsed.get('events', []):
                    if event.get('record', {}).get('requestId') == exact_request and exact_request:
                        if parsed.get('environment_id'):
                            environments.add(parsed['environment_id'])
                            attempt_environments.setdefault(dispatch['attempt_id'], set()).add(parsed['environment_id'])
                        process_observations[dispatch['attempt_id']].append(
                            {'environment_id': parsed.get('environment_id'), 'event': event})
                raw = parsed.get('raw_batch')
                if raw and raw['sha256'] not in raw_batches:
                    raw_meta, _ = mirror_platform_object(raw['key'], raw_directory / 'telemetry-raw-batches', raw['sha256'])
                    if raw_meta['bytes'] != raw['bytes']:
                        raise ValueError('TELEMETRY_RAW_BATCH_SIZE_MISMATCH')
                    raw_batches[raw['sha256']] = raw_meta
                telemetry.append({'attempt_id': dispatch['attempt_id'], 'key': item['Key'],
                                  'version_id': response.get('VersionId'), 'path': str(path.relative_to(root)),
                                  'bytes': len(data), 'sha256': sha,
                                  'event_types': sorted({e.get('type', 'UNKNOWN') for e in parsed.get('events', [])})})
                # Grouped copies can be replayed after request correlation appears.
                # Exact duplicate raw-batch/event pairs are one platform observation.
                existing = telemetry_by_attempt[dispatch['attempt_id']]
                existing_ids = {hashlib.sha256(json.dumps(e, sort_keys=True).encode()).hexdigest() for e in existing}
                for event in parsed.get('events', []):
                    identity = hashlib.sha256(json.dumps(event, sort_keys=True).encode()).hexdigest()
                    if identity not in existing_ids:
                        existing.append(event); existing_ids.add(identity)
            if not listed.get('IsTruncated'):
                break
            next_token = listed.get('NextContinuationToken')
            if not next_token or next_token == token:
                raise ValueError('S3_TELEMETRY_PAGINATION_INVALID')
            token = next_token
        else:
            raise ValueError('TELEMETRY_LISTING_PAGE_CAP_REACHED')
    # Global diagnostics contain lifecycle and possibly reserve observations: quarantine
    # all global raw bytes after reserve starts, exposing only integrity decisions.
    global_objects = []; latest_status = {}; covered_runtime_requests = set()
    request_to_attempt = {a.get('observation', {}).get('request_id', a.get('request_id')): a['attempt_id'] for a in attempts}
    request_to_attempt.pop(None, None)
    for kind in ('platform-raw', 'platform-status', 'platform-orphans', 'platform-errors', 'platform-unjoined'):
        prefix = f"campaigns/{config['campaign_id']}/{kind}/"
        token = None
        for page in range(max_pages_per_group):
            args = {'Bucket': config['aws']['bucket'], 'Prefix': prefix, 'MaxKeys': 1000}
            if token:
                args['ContinuationToken'] = token
            listed = s3_client.list_objects_v2(**args)
            atomic_create_json(raw_directory / 'global-listings' / f'{kind}-{page:04d}.json',
                               {'request': args, 'response': json.loads(json.dumps(listed, default=lambda v: v.isoformat()))})
            for item, response, data in download_page(s3_client, config['aws']['bucket'], listed.get('Contents', [])):
                meta, parsed = mirror_platform_object(item['Key'], raw_directory / 'global-platform-objects',
                                                     downloaded=(response, data))
                global_objects.append(meta)
                if kind == 'platform-unjoined' and isinstance(parsed, dict):
                    # A terminal runtime failure can prevent the worker correlation file.
                    # Join only the exact request ID already recovered from its synchronous REPORT.
                    for event in parsed.get('events', []):
                        attempt_id = request_to_attempt.get(event.get('record', {}).get('requestId'))
                        if attempt_id:
                            process_observations[attempt_id].append(
                                {'environment_id': parsed.get('environment_id'), 'event': event})
                            if event not in telemetry_by_attempt[attempt_id]:
                                telemetry_by_attempt[attempt_id].append(event)
                            if parsed.get('environment_id'):
                                environments.add(parsed['environment_id'])
                                attempt_environments.setdefault(attempt_id,set()).add(parsed['environment_id'])
                if kind == 'platform-status':
                    covered_runtime_requests.update(parsed.get('runtime_done_archived_requests', []))
                    environment = parsed.get('environment_id')
                    modified = (int(parsed.get('updated_unix_ms', 0)), str(item.get('LastModified', '')))
                    if environment and (environment not in latest_status or modified > latest_status[environment][0]):
                        latest_status[environment] = (modified, parsed)
                raw = parsed.get('raw_batch') if isinstance(parsed, dict) else None
                if raw and raw['sha256'] not in raw_batches:
                    raw_batches[raw['sha256']], _ = mirror_platform_object(raw['key'], raw_directory / 'telemetry-raw-batches', raw['sha256'])
            if not listed.get('IsTruncated'):
                break
            new = listed.get('NextContinuationToken')
            if not new or token == new:
                raise ValueError('GLOBAL_TELEMETRY_PAGINATION_INVALID')
            token = new
        else:
            raise ValueError('GLOBAL_TELEMETRY_PAGE_CAP_REACHED')
    status_checks = []
    for environment in sorted(environments):
        status = latest_status.get(environment, ('', {}))[1]
        bad = {key: status.get(key) for key in ('aws_drop_notifications', 'malformed_batches', 'orphan_files', 'archived_orphan_files', 'receive_errors', 'status_write_errors', 'invocation_drain_failures') if status.get(key, 0)}
        status_checks.append({'environment_id': environment, 'status_found': bool(status),
            'integrity_complete': bool(status) and not bad, 'violations': bad,
            'pending_files': status.get('pending_files'), 'pending_bytes': status.get('pending_bytes'),
            'export_errors': status.get('export_errors'), 'shutdown_flush_complete': status.get('shutdown_flush_complete')})
    telemetry_integrity = []
    for attempt in attempts:
        if attempt.get('record_type') == 'RESOLUTION' and attempt.get('outcome') == 'PROVEN_NONEXECUTION_BEFORE_SEND':
            from presend_resolution import validate
            proof = validate(root, attempt)
            telemetry_integrity.append({'attempt_id':attempt['attempt_id'], 'request_id':None, 'complete':True, 'status':'NOT_APPLICABLE_PROVEN_PRESEND', 'joined_event_types':[], 'logs_dropped_observed':False, 'nonexecution_proof':proof})
            continue
        if attempt.get('record_type') == 'RESOLUTION' and attempt.get('outcome') == 'DEFINITE_REJECTION_NO_EXECUTION':
            telemetry_integrity.append({'attempt_id': attempt['attempt_id'], 'request_id': None,
                'complete': True, 'status': 'NOT_APPLICABLE_DEFINITE_REJECTION', 'joined_event_types': [],
                'logs_dropped_observed': False})
            continue
        request_id = attempt.get('observation', {}).get('request_id', attempt.get('request_id'))
        events = telemetry_by_attempt[attempt['attempt_id']]
        joined_events = [e for e in events if e.get('record', {}).get('requestId') == request_id and request_id]
        types = {e.get('type') for e in joined_events}
        dropped = any(e.get('type') == 'platform.logsDropped' for e in events)
        complete = bool(request_id) and 'platform.runtimeDone' in types and request_id in covered_runtime_requests and not dropped
        telemetry_integrity.append({'attempt_id': attempt['attempt_id'], 'request_id': request_id,
                                    'environment_ids': sorted(attempt_environments.get(attempt['attempt_id'], set())),
                                    'complete': complete, 'joined_event_types': sorted(types), 'logs_dropped_observed': dropped,
                                    'remote_status_covers_runtime_done': request_id in covered_runtime_requests,
                                    'telemetry_report_status': 'ARCHIVED' if 'platform.report' in types else 'PENDING_LATE_DELIVERY',
                                    'block_duration_source': 'EXACT_REQUEST_ID_CLOUDWATCH_REPORT',
                                    'runtime_completion_source': 'RAW_TELEMETRY_API_RUNTIME_DONE'})
    ledger_stable = block_ledger_binding(root, config, block) == binding
    result.update(schema_version=3, block=block, capture_id=capture_id, groups=groups, raw_pages=pages, telemetry_objects=telemetry,
                  ledger_binding=binding, ledger_stable=ledger_stable,
                  raw_batches=list(raw_batches.values()), global_objects=global_objects,
                  environment_integrity=status_checks,
                  telemetry_integrity=telemetry_integrity,
                  telemetry_missing_attempts=sorted({r['attempt_id'] for r in dispatches} - {r['attempt_id'] for r in telemetry}),
                  collection_complete=all(g['pagination_complete'] for g in groups),
                  distinction='REPORT duration/billed/init/max-memory are platform observations, not application stage timers.')
    cohort = None
    process_attribution_proofs = {}
    if block != 'reserve':
        from controller import deployment_generation_cohort
        order = json.loads((root / 'evidence/orders' / (block + '.json')).read_text())
        cohort = deployment_generation_cohort(root, config, block, order, records, require_restart_review=True)
    if block == 'calibration' and binding.get('calibration_epoch'):
        from controller import calibration_epoch_view
        from calibration_epoch_platform import build_platform_scope
        epoch = calibration_epoch_view(root, config, block, order, records)
        current_status = epoch_current_environment_status(epoch.current_ids, attempt_environments, status_checks, telemetry_integrity, result['joins'])
        scope = build_platform_scope(root, records, epoch.current_ids, result['joins'], telemetry_integrity,
                                     current_status, platform_completeness_scope)
        scope['platform_completeness_scope'] = scope['scientific_platform_evidence_scope']
        scope['scientific_platform_complete'] = scope['current_runtime_platform_complete']
    else:
        current_status = None
        if cohort is not None:
            current_status = reviewed_cohort_environment_status(cohort['current_attempt_ids'], attempt_environments,
                status_checks, telemetry_integrity, result['joins'], process_observations,
                process_attribution_proofs)
        scope = platform_completeness_scope(result['joins'], telemetry_integrity, status_checks,
            [row['attempt_id'] for row in attempts], binding, cohort,
            current_environment_status=current_status)
    result.update(scope)
    result['validated_process_attributions'] = process_attribution_proofs
    path = directory / 'index.json'
    if not result['collection_complete']:
        atomic_create_json(path, result)
        raise ValueError('CLOUDWATCH_PAGE_CAP_REACHED; index preserves continuation token, no complete claim')
    platform_complete = (scope['scientific_platform_complete'] if binding.get('calibration_epoch') else scope['current_cohort_platform_complete'])
    approved_accounting = None
    if block == 'overhead' and not platform_complete:
        if binding.get('calibration_epoch'):
            raise ValueError('OVERHEAD_AMENDMENT_CANNOT_REPLACE_CALIBRATION_SCIENTIFIC_SCOPE')
        from platform_overhead_accounting import approved_overhead_scope
        approved_accounting = approved_overhead_scope(root, config, block, records, scope,
            telemetry_integrity, result['joins'], current_status or [])
    scoped_complete = bool(approved_accounting and approved_accounting.get('approved_scope_conditions_satisfied'))
    result['approved_failure_accounting'] = approved_accounting
    gate_eligible = (platform_complete or scoped_complete) and ledger_stable and binding['terminal_full_block']
    result.update(platform_complete=platform_complete, platform_gate_eligible=gate_eligible,
                  qualification_scope=(approved_accounting['admission_scope'] if scoped_complete
                                       else scope['platform_completeness_scope']) if gate_eligible
                                       else 'PARTIAL_OR_INCOMPLETE_COLLECTION_NO_BLOCK_GATE')
    atomic_create_json(path, result)
    if block == 'reserve':
        return {'block': block, 'collection_complete': True, 'platform_complete': platform_complete,
                'platform_gate_eligible': gate_eligible, 'ledger_binding': binding, 'integrity_only': True,
                'artifact_paths': [path]}
    return {'block': block, 'joins': len(result['joins']), 'joined': sum(j['status'] == 'JOINED' for j in result['joins']),
            'missing': sum(j['status'] != 'JOINED' for j in result['joins']), 'platform_complete': platform_complete,
            'platform_gate_eligible': gate_eligible, 'ledger_binding': binding,
            'approved_failure_accounting': approved_accounting,
            'qualification_scope': (approved_accounting['admission_scope'] if scoped_complete else scope['platform_completeness_scope']) if gate_eligible else 'PARTIAL_OR_INCOMPLETE_COLLECTION_NO_BLOCK_GATE',
            **scope, 'artifact_paths': [path]}
