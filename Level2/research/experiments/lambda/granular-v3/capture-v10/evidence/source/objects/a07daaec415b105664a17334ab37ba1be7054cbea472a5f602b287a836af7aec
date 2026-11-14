"""Offline, source-bound launch scenarios; these are not measured v3 costs."""
from collections import defaultdict
from datetime import datetime, timezone
import json
import hashlib
import math
from pathlib import Path
import shutil
import statistics
from urllib.request import Request, urlopen
from actions import atomic_create_json, digest, supersede_json
from controller import cells, shared_budget_summary
from workloads import catalog



def storage_arrangement(config):
    policy = config.get('local_archive_cache')
    if policy is None:
        return {'contract': 'full-local-v1', 'raw_authority': 'COMPLETE_LOCAL_AND_S3',
                'local_payload_cache_max_bytes': None,
                'local_copy_scope': 'Complete raw payload mirror required.'}
    if (policy.get('mode') != 's3_durable_bounded'
            or type(policy.get('max_bytes')) is not int or policy['max_bytes'] <= 0
            or type(policy.get('min_free_bytes')) is not int or policy['min_free_bytes'] <= 0):
        raise ValueError('FORECAST_STORAGE_POLICY_UNSUPPORTED')
    return {'contract': 'complete-s3-raw-bounded-local-v1',
            'raw_authority': 'COMPLETE_S3_SHA256_SIZE_VERSION_VERIFIED',
            'local_payload_cache_max_bytes': policy['max_bytes'],
            'local_pre_dispatch_free_guard_bytes': policy['min_free_bytes'],
            'local_copy_scope': 'Bound applies to eligible evictable raw payloads, not source, inputs, retained modeling evidence, pending attempts or total process/disk use.',
            'offline_scope': 'Retained analysis closure; full raw inspection can require explicit networked rehydration and more disk.',
            'durability_and_restore_costs': 'Initial full mirror transfer still occurs. Additional remote integrity reads, audits and rehydration incur S3 GET and internet egress costs; no saving on already transferred bytes is assumed.'}


LOCAL_TRACE_RELATIVE = Path('evidence/qualification/local-Q6-SF1-N1-r2/trace/trace-index.json')
R9_CAMPAIGN_ID = 'lambda-granular-v3-capture-r9'
MAX_LIVE_PRICE_SOURCE_BYTES = 16 * 1024 * 1024


def verify_live_price_sources(root, regional, transfer):
    """Verify archived price bytes against the complete current public index body."""
    root = Path(root).resolve()
    checked_at = datetime.now(timezone.utc).isoformat()
    sources = list(regional['prices'].values()) + [transfer]
    rows = []
    for source in sources:
        local = root / source['path']
        if local.is_symlink() or not local.is_file() or digest(local) != source['sha256']:
            raise ValueError('PRICE_SOURCE_BYTES_CHANGED:' + source['path'])
        expected_bytes = local.stat().st_size
        if expected_bytes > MAX_LIVE_PRICE_SOURCE_BYTES:
            raise ValueError('PRICE_SOURCE_EXCEEDS_STREAMING_GET_CAP:' + source['path'])
        request = Request(source['url'], method='HEAD', headers={
            'User-Agent': 'lambda-granular-v3-price-check/1', 'Accept-Encoding': 'identity'})
        with urlopen(request, timeout=30) as response:
            headers = response.headers
            length = headers.get('Content-Length')
            if response.status != 200 or length is None or int(length) != expected_bytes:
                raise ValueError('LIVE_PRICE_INDEX_IDENTITY_MISMATCH:' + source['path'])
            version_id = headers.get('x-amz-version-id')
            etag = headers.get('ETag')
            last_modified = headers.get('Last-Modified')
            if not (version_id and etag and last_modified):
                raise ValueError('LIVE_PRICE_INDEX_VERSION_HEADERS_MISSING:' + source['path'])
        get_request = Request(source['url'], method='GET', headers={
            'User-Agent': 'lambda-granular-v3-price-check/1', 'Accept-Encoding': 'identity',
            'If-Match': etag, 'If-Unmodified-Since': last_modified})
        get_hash = hashlib.sha256()
        get_bytes = 0
        with urlopen(get_request, timeout=30) as response:
            get_headers = response.headers
            get_length = get_headers.get('Content-Length')
            get_version = get_headers.get('x-amz-version-id')
            get_etag = get_headers.get('ETag')
            get_last_modified = get_headers.get('Last-Modified')
            if response.status != 200:
                raise ValueError('LIVE_PRICE_GET_STATUS_MISMATCH:' + source['path'])
            if get_length is not None and int(get_length) != expected_bytes:
                raise ValueError('LIVE_PRICE_GET_LENGTH_MISMATCH:' + source['path'])
            if (get_version != version_id or get_etag != etag
                    or get_last_modified != last_modified):
                raise ValueError('LIVE_PRICE_GET_HEAD_IDENTITY_MISMATCH:' + source['path'])
            while True:
                block = response.read(64 * 1024)
                if not block:
                    break
                get_bytes += len(block)
                if get_bytes > expected_bytes:
                    raise ValueError('LIVE_PRICE_GET_LENGTH_MISMATCH:' + source['path'])
                get_hash.update(block)
        downloaded_sha = get_hash.hexdigest()
        if get_bytes != expected_bytes:
            raise ValueError('LIVE_PRICE_GET_LENGTH_MISMATCH:' + source['path'])
        if downloaded_sha != source['sha256']:
            raise ValueError('LIVE_PRICE_BODY_SHA256_MISMATCH:' + source['path'])
        rows.append({'url': source['url'], 'path': source['path'], 'sha256': source['sha256'],
            'bytes': expected_bytes, 'publication_date': source.get('publication_date'),
            'http_status': 200, 'content_length': int(length), 'etag': etag,
            'version_id': version_id, 'last_modified': last_modified,
            'verification_mode': 'HEAD_AND_STREAMING_GET_SHA256_V1',
            'get_http_status': 200, 'get_content_length': int(get_length) if get_length is not None else None,
            'get_bytes_read': get_bytes, 'get_sha256': downloaded_sha,
            'get_etag': get_etag, 'get_version_id': get_version,
            'get_last_modified': get_last_modified,
            'saved_bytes_match_current_index_length': True,
            'saved_bytes_match_current_index_body': True,
            'limitation': 'The current public endpoint body was fully streamed and SHA-256 matched the archived payload; HEAD and conditional GET headers bind the observed current version metadata.'})
    output = {'schema_version': 2, 'checked_at_utc': checked_at,
        'scope': 'PUBLIC_AWS_PRICING_INDEX_HEAD_AND_STREAMING_GET_CHECK; NO_AWS_ACCOUNT_API_CALL', 'sources': rows}
    path = root / 'evidence/sources/pricing/current-head-check.json'
    supersede_json(path, output, root / 'evidence/sources/pricing/history')
    return path


def trace_size_reference(root, config):
    """Return a trace-size illustration with its actual campaign provenance.

    R10 currently has no local trace at the standard qualification path. In
    that case the prior R9 local trace index is usable only as a predecessor
    size illustration, never as an R10 qualification or Lambda observation.
    The trace index is read in place; evidence is not copied or relabeled.
    """
    root=Path(root).resolve()
    current=root/LOCAL_TRACE_RELATIVE
    source_campaign=config.get('campaign_id')
    source_scope='CURRENT_CAMPAIGN_LOCAL_TRACE_SIZE_ILLUSTRATION'
    path=current
    predecessor_config_sha256=None
    if not path.is_file():
        if config.get('instrumentation_revision',{}).get('prior_campaign')!=R9_CAMPAIGN_ID:
            raise FileNotFoundError('CURRENT_LOCAL_TRACE_MISSING_AND_NO_VERIFIED_R9_PREDECESSOR')
        predecessor=root.parent/'capture-v9'
        if predecessor.is_symlink():
            raise ValueError('FORECAST_PREDECESSOR_ROOT_SYMLINK')
        predecessor=predecessor.resolve()
        if predecessor.parent!=root.parent or predecessor.name!='capture-v9':
            raise ValueError('FORECAST_PREDECESSOR_ROOT_OUTSIDE_PHASE')
        campaign_path=predecessor/'config/campaign.json'
        if (predecessor/'config').is_symlink() or campaign_path.is_symlink() or not campaign_path.is_file():
            raise ValueError('FORECAST_PREDECESSOR_CONFIG_MISSING_OR_SYMLINK')
        predecessor_config=json.loads(campaign_path.read_text())
        if predecessor_config.get('campaign_id')!=R9_CAMPAIGN_ID:
            raise ValueError('FORECAST_PREDECESSOR_CAMPAIGN_MISMATCH')
        predecessor_config_sha256=digest(campaign_path)
        path=predecessor/LOCAL_TRACE_RELATIVE
        source_campaign=R9_CAMPAIGN_ID
        source_scope='PREDECESSOR_R9_LOCAL_TRACE_INDEX_ILLUSTRATION_NOT_R10_QUALIFICATION'
    if path.is_symlink() or not path.is_file():
        raise FileNotFoundError('FORECAST_TRACE_INDEX_MISSING_OR_SYMLINK')
    index=json.loads(path.read_text())
    if index.get('complete') is not True:
        raise ValueError('TRACE_SIZE_ILLUSTRATION_INDEX_INCOMPLETE')
    chunks=index.get('chunks')
    if not isinstance(chunks,list) or not chunks:
        raise ValueError('TRACE_SIZE_ILLUSTRATION_CHUNKS_INVALID')
    if any(type(item.get('bytes')) is not int or item['bytes']<0 for item in chunks):
        raise ValueError('TRACE_SIZE_ILLUSTRATION_CHUNK_SIZE_INVALID')
    payloads_present=True;payloads_verified=True
    for item in chunks:
        chunk=path.parent/item.get('filename','')
        if chunk.is_symlink() or not chunk.is_file():
            payloads_present=False;payloads_verified=False;continue
        if chunk.stat().st_size!=item['bytes'] or digest(chunk)!=item.get('sha256'):
            raise ValueError('TRACE_SIZE_ILLUSTRATION_CHUNK_IDENTITY_MISMATCH')
    index_sha=digest(path)
    relative=(Path('..')/'capture-v9'/LOCAL_TRACE_RELATIVE) if source_campaign==R9_CAMPAIGN_ID else LOCAL_TRACE_RELATIVE
    return {'path':str(relative),'sha256':index_sha,'source_campaign_id':source_campaign,
        'source_scope':source_scope,'invocation_id':index.get('invocation_id'),
        'events':index.get('written_events'),'chunks':len(chunks),
        'bytes':sum(item['bytes'] for item in chunks),'bytes_semantics':'SUM_OF_TRACE_INDEX_CHUNK_BYTE_COUNTS',
        'chunk_payloads_present':payloads_present,'chunk_payloads_sha256_verified':payloads_verified,
        'predecessor_config_sha256':predecessor_config_sha256,
        'limitation':'Local trace-size illustration only; does not qualify R10 instrumentation or predict Lambda trace size.'}


"""Read-request sensitivity for declared object-verification scenarios."""

def object_read_retry_sensitivity(config, scenarios, maximum_attempts, rates):
    from remote_archive import _OBJECT_READ_MAX_CYCLES
    sdk = config['controls']['s3_max_attempts']
    cycles = _OBJECT_READ_MAX_CYCLES
    for value in (sdk, cycles, maximum_attempts):
        if type(value) is not int or value < 1:
            raise ValueError('FORECAST_READ_RETRY_LIMIT_INVALID')
    per_method = sdk * cycles
    rows = []
    for scenario in scenarios:
        objects = scenario['assumed_remote_objects_per_attempt']
        size = scenario['archive_bytes']
        if type(objects) is not int or objects < 0 or type(size) is not int or size < 0:
            raise ValueError('FORECAST_READ_SCENARIO_INVALID')
        calls = maximum_attempts * objects
        wrapper_heads = calls * per_method
        wrapper_gets = calls * per_method
        extra_get_allowance = maximum_attempts * 8 * sdk
        rows.append({
            'name': scenario['name'],
            'conditional_verifier_calls_if_one_per_assumed_object': calls,
            'wrapper_head_http_attempts_scenario': wrapper_heads,
            'wrapper_get_http_attempts_scenario': wrapper_gets,
            'separate_unmapped_get_allowance_http_attempts': extra_get_allowance,
            'wrapper_plus_unmapped_get_allowance_http_attempts': wrapper_gets + extra_get_allowance,
            'incremental_wrapper_head_attempts_vs_one_cycle': calls * sdk * (cycles - 1),
            'incremental_wrapper_get_attempts_vs_one_cycle': calls * sdk * (cycles - 1),
            'wrapper_head_and_get_request_usd_scenario': (wrapper_heads + wrapper_gets) * rates['s3_get'],
            'verification_full_object_equivalent_bytes_scenario': size * per_method,
            'verification_full_object_equivalent_egress_usd_scenario': size * per_method / 1024 ** 3 * rates['internet_egress_gb_first_tier'],
        })
    return {
        'kind': 'CONDITIONAL_RETRY_SENSITIVITY_NOT_AGGREGATE_BILL_CEILING',
        'sdk_total_max_attempts_including_initial_request': sdk,
        'application_full_verification_cycles': cycles,
        'head_http_attempts_per_wrapper_call_scenario': per_method,
        'get_http_attempts_per_wrapper_call_scenario': per_method,
        'initial_mirror_conditional_scenarios': rows,
        'additional_verification_work': {
            'fresh_input_verification': 'For N inputs missing valid progress receipts and expected byte sum S: N*sdk outer HEAD attempts, plus N*sdk*cycles wrapper HEAD and GET attempts separately, and S*sdk*cycles full-object-equivalent bytes.',
            'closure_audits_and_explicit_restorations': 'For N actual verifier calls with expected byte sum S in each declared operation: N*sdk*cycles HEAD and GET attempts separately, and S*sdk*cycles full-object-equivalent bytes. Repeat operation counts are not bounded here.',
            'aggregate_calls': None,
            'aggregate_cost_ceiling_usd': None,
        },
        'limitations': [
            'Object counts are inherited illustration assumptions, not proved runtime verifier-call bounds.',
            'Initial mirror streaming may be the same byte transfer as verification; these sensitivity transfer rows must not be added to the existing one-pass mirror field without resolving overlap.',
            'The separate eight-GET-per-attempt allowance retains only SDK retries; its paths are not proved to use the new wrapper.',
            'Preliminary, size-discovery and deduplication-reuse HEADs remain separate SDK-only operations.',
            'PUT, Lambda invocation counts, fixed budgets, archive size and storage rates are unchanged by this sensitivity section.',
            'Full-object-equivalent bytes are a conservative retry scenario, not measured traffic or a guaranteed transfer bound.',
            'The legacy top-level request-cost scenario excludes this separate sensitivity and additional audits/restorations; it is not the total bill.',
        ],
    }


def forecast(root, config, output_path=None):
    root = Path(root).resolve()
    if output_path is None:
        path = root / 'evidence/budget/launch-forecast.json'
    else:
        path = Path(output_path)
        if not path.is_absolute():
            path = root / path
        path = path.resolve()
        if not path.is_relative_to(root):
            raise ValueError('FORECAST_OUTPUT_MUST_STAY_WITHIN_CAMPAIGN_ROOT')
    storage = storage_arrangement(config)
    shared_budget = shared_budget_summary(root, config)
    price_path = root / 'evidence/sources/pricing/regional-price-index.json'
    transfer_path = root / 'evidence/sources/pricing/data-transfer-index.json'
    price = json.loads(price_path.read_text()); transfer = json.loads(transfer_path.read_text())
    sources = list(price['prices'].values()) + [transfer]
    for source in sources:
        if digest(root / source['path']) != source['sha256']:
            raise ValueError('PRICE_SOURCE_BYTES_CHANGED')
    price_head_check = verify_live_price_sources(root, price, transfer)
    def rate(service, usage):
        values = [row for row in price['prices'][service]['dimensions']
                  if row['attributes'].get('usagetype') == usage and row['begin'] == '0']
        if len(values) != 1:
            raise ValueError('AMBIGUOUS_PRICE_DIMENSION:' + usage)
        return float(values[0]['usd'])
    rates = {'lambda_gb_second': rate('AWSLambda', 'USW1-Lambda-GB-Second'),
             'lambda_request': rate('AWSLambda', 'USW1-Request'),
             'lambda_tmp_gb_second': rate('AWSLambda', 'USW1-Lambda-Storage-GB-Second'),
             's3_put_list': rate('AmazonS3', 'USW1-Requests-Tier1'),
             's3_get': rate('AmazonS3', 'USW1-Requests-Tier2'),
             's3_gb_month': rate('AmazonS3', 'USW1-TimedStorage-ByteHrs'),
             'logs_ingest_gb': rate('AmazonCloudWatch', 'USW1-DataProcessing-Bytes'),
             'logs_storage_gb_month': rate('AmazonCloudWatch', 'USW1-TimedStorage-ByteHrs')}
    egress = [float(row['usd']) for row in transfer['dimensions']
              if row['attributes'].get('usagetype') == 'USW1-DataTransfer-Out-Bytes'
              and row['attributes'].get('transferType') == 'AWS Outbound'
              and row['attributes'].get('toLocation') == 'External' and row['begin'] == '0']
    if len(egress) != 1:
        raise ValueError('INTERNET_EGRESS_TARIFF_REQUIRED')
    rates['internet_egress_gb_first_tier'] = egress[0]
    history_path = root / 'evidence/historical/v2/raw/confirmation.jsonl'
    historical = defaultdict(list)
    for line in history_path.open():
        row = json.loads(line)
        value = row.get('platform', {}).get('billed_duration_ms')
        if row.get('record_type') == 'OBSERVATION' and isinstance(value, (int, float)) and value > 0:
            historical[row['cell_id']].append(value / 1000)
    medians = {cell: statistics.median(values) for cell, values in historical.items()}
    allocations = []; expected_seconds = 0; expected_gbs = 0; missing = []; minimum = 0; maximum = 0; capped_gbs = 0
    # 900 invoke + 900 retry-init + 2 extension shutdown is an explicit conservative
    # scenario, not an AWS contractual ceiling on every possible platform bill.
    duration_scenario_seconds = 1802
    for block, control in config['blocks'].items():
        matrix = cells(config, block, catalog()); base_attempts = control['conditioning'] + control['retained']
        minimum += len(matrix) * base_attempts; maximum += len(matrix) * control['cap']
        weighted = sum(cell['memory_mb'] / 1024 * control['cap'] for cell in matrix)
        capped_gbs += weighted * duration_scenario_seconds
        for cell in matrix:
            base = cell.get('base_cell_id', cell['cell_id'])
            estimate = medians.get(base)
            if estimate is None:
                estimate = config['controls']['timeout_seconds']
                missing.append({'block': block, 'cell_id': cell['cell_id'], 'fallback_seconds': estimate})
            expected_seconds += estimate * base_attempts
            expected_gbs += estimate * base_attempts * cell['memory_mb'] / 1024
        allocations.append({'block': block, 'cells': len(matrix), 'conditioning': control['conditioning'],
            'retained': control['retained'], 'cap': control['cap'], 'planned_attempts_if_no_failure': len(matrix) * base_attempts,
            'maximum_attempts': len(matrix) * control['cap'], 'memory_weighted_max_attempt_gb': weighted})
    if maximum != 15584:
        raise ValueError('FORECAST_ALLOCATION_MISMATCH')
    local = trace_size_reference(root, config); observed_bytes = local['bytes']
    scenarios = []
    ancillary_per_attempt = 16 * 1024 ** 2
    for name, trace_bytes in [('REPEATED_LOCAL_Q6_SIZE_ILLUSTRATION', observed_bytes), ('ONE_GIB_PER_ATTEMPT', 1024 ** 3), ('SIXTEEN_GIB_TRACE_CAP_PER_ATTEMPT', 16 * 1024 ** 3)]:
        total_bytes = maximum * (trace_bytes + ancillary_per_attempt)
        gb = total_bytes / 1024 ** 3
        # Volume flushes + one time flush each second, plus fixed artifact allowance.
        # Telemetry batching and ancillary artifact volume remain explicitly assumed.
        object_count = math.ceil(trace_bytes / (8 * 1024 ** 2)) + duration_scenario_seconds + 32
        put_requests = maximum * object_count * 3
        get_requests = maximum * (object_count + 8) * 3
        s3_usd = put_requests * rates['s3_put_list'] + get_requests * rates['s3_get']
        scenarios.append({'name': name, 'trace_bytes_per_attempt': trace_bytes,
            'ancillary_bytes_per_attempt_assumed': ancillary_per_attempt, 'archive_bytes': total_bytes,
            'assumed_remote_objects_per_attempt': object_count,
            'archive_gib': gb, 's3_storage_first_tier_usd_per_month': gb * rates['s3_gb_month'],
            's3_storage_first_tier_usd_12_months': gb * rates['s3_gb_month'] * 12,
            'internet_full_mirror_first_tier_usd': gb * rates['internet_egress_gb_first_tier'],
            'put_list_attempts_scenario': put_requests, 'get_attempts_scenario': get_requests,
            's3_requests_usd': s3_usd, 'uncompressed_local_mirror_bytes': total_bytes,
            'compression_policy': 'Lossless gzip after independent audit; achieved ratio unknown, no promised disk reduction.'})
    largest = scenarios[-1]
    compute = capped_gbs * rates['lambda_gb_second']
    tmp = maximum * duration_scenario_seconds * (config['controls']['tmp_mb'] - 512) / 1024 * rates['lambda_tmp_gb_second']
    output = {'schema_version': 3, 'created_utc': datetime.now(timezone.utc).isoformat(),
        'campaign_id': config['campaign_id'], 'config_sha256': digest(root / 'config/campaign.json'),
        'kind': 'ASSUMPTION_BOUND_SCENARIO_FORECAST_NOT_ACTUAL_COST_OR_GUARANTEED_BILL_CEILING',
        'object_read_retry_sensitivity': object_read_retry_sensitivity(config, scenarios, maximum, rates),
        'price_sources': [{k: value for k, value in source.items() if k != 'dimensions'} for source in sources],
        'price_currentness_check': {'path': str(price_head_check.relative_to(root)),
            'sha256': digest(price_head_check), 'checked_at_utc': json.loads(price_head_check.read_text())['checked_at_utc']},
        'rates_usd': rates, 'allocations': allocations, 'planned_attempts_if_no_failure': minimum,
        'storage_arrangement': storage, 'shared_attempt_accounting': shared_budget,
        'attempt_scenario_scope': 'Scenarios conservatively use the full unchanged global ceiling, including already charged history; remaining_global and amended per-block limits govern actual future dispatch.',
        'request_count_upper_bound': maximum, 'hard_dollar_limit': None,
        'lambda_duration_scenario_seconds_per_attempt': duration_scenario_seconds,
        'lambda_compute_usd_upper_bound': compute, 'lambda_requests_usd_upper_bound': maximum * rates['lambda_request'],
        'ephemeral_storage_usd_scenario': tmp, 's3_requests_usd_upper_bound': largest['s3_requests_usd'],
        'archive_storage_gb_upper_bound': largest['archive_gib'], 'trace_archive_scenarios': scenarios,
        'local_disk_free_bytes_at_forecast': shutil.disk_usage(root).free,
        'local_trace_evidence': local,
        'historical_duration_scenario': {'source_path': str(history_path.relative_to(root)), 'source_sha256': digest(history_path),
            'matched_old_cells': len(medians), 'old_billed_median_seconds': medians,
            'fallback_cells': missing, 'planned_serial_invoke_hours': expected_seconds / 3600,
            'lambda_compute_usd': expected_gbs * rates['lambda_gb_second'],
            'limitation': 'Old v2 timings are an estimate anchor only. New full tracing, auxiliary SQL, failures and setup can change duration; missing mappings use 900 seconds.'},
        'cloudwatch_scenarios': [{'bytes_per_attempt': size, 'total_gib': maximum * size / 1024 ** 3,
            'ingest_usd': maximum * size / 1024 ** 3 * rates['logs_ingest_gb'],
            'storage_usd_per_month': maximum * size / 1024 ** 3 * rates['logs_storage_gb_month']}
            for size in (64 * 1024, 1024 ** 2)],
        'assumptions_and_limits': ['No free tier, discounts, credits or tax assumptions; first-tier rates conservatively ignore volume discounts.',
            'Lambda 1802-second scenario includes 900 invoke + 900 retry-init + 2 shutdown; it is not a guaranteed platform bill bound.',
            'Largest archive scenario assumes 16 GiB trace plus 16 MiB ancillary per attempt. Ancillary/platform files have no validated global size bound yet.',
            'Baseline S3 request illustration uses three SDK attempts and assumed timed/size trace flushes; object_read_retry_sensitivity separately models bounded full-verification cycles and does not establish aggregate audit/restore cost.',
            'Initial full mirror downloads incur regional internet egress even when verified raw payloads are later evicted; local gzip does not reduce bytes already transferred.',
            'Additional remote full-object validation, complete-archive audit and explicit rehydration cost extra GETs and internet egress beyond these illustrative initial-mirror scenarios.',
            'Bounded cache authorization changes local retention, not remote full evidence, trace coverage or scientific gates; retained evidence and incomplete/pending captures can consume additional local space.',
            'Full raw traces may exceed local disk; controller must guard free space before each invoke and preserve remote originals.',
            'Storage charges continue until data are deleted; archive retention is open-ended and 1/12 month scenarios are illustrations.',
            'Main capture preinvoke model inference is controller-side, not extra Lambda invocation. Build/local preparation time is excluded.']}
    if output_path is None:
        supersede_json(path, output, root / 'evidence/budget/history')
    else:
        atomic_create_json(path, output)
    return {'status': 'FORECAST_ARCHIVED_NO_CLOUD_EXECUTION', 'maximum_attempts': maximum,
            'planned_attempts_if_no_failure': minimum, 'artifact_paths': [price_head_check, path]}
