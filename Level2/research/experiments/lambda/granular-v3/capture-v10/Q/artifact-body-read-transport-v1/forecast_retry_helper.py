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
