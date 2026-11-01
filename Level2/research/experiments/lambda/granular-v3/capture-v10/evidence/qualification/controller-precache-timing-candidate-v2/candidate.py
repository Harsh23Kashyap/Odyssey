"""Full execute_attempt candidate extracted from python/controller.py source.
Source-only: AST extraction plus the localized predispatch timing edit; not installed.
"""
def execute_attempt(root, config, block, cell, state, client, s3, deployment, auditor=None,
                    worker_selection=None):
    if block == 'auxiliary':
        if not isinstance(worker_selection, dict) or worker_selection.get('role') not in ('output', 'auxiliary_t'):
            raise ValueError('AUXILIARY_ROLE_NOT_QUALIFIED')
    elif worker_selection is not None:
        raise ValueError('AUXILIARY_ROLE_OUTSIDE_AUXILIARY_BLOCK')
    root = Path(root); attempt_id = str(uuid.uuid4())
    from remote_archive import enforce_cache
    base = root / ('evidence/sealed-reserve/attempts' if block == 'reserve' else 'evidence/attempts') / block / cell['cell_id'] / attempt_id
    timer = ControllerTimings(base, attempt_id, operation='invoke_including_cache_predispatch_v1')
    with timer.activate():
        timed_call('remote_cache_predispatch', enforce_cache, root, config)
        # 16 GiB raw trace + bounded SQLite audit/index/temp work; stop before a billable dispatch.
        if shutil.disk_usage(root).free < 48 * 1024 ** 3:
            raise RuntimeError('LOCAL_ARCHIVE_DISK_GUARD: need 48 GiB free before invocation; remote evidence remains intact')
        request = timed_call('request_prepare', build_request, root, config, block, cell, attempt_id,
                             worker_selection)
        timed_call('request_persist', atomic_create_json, base / 'request.json', request)
        if auditor is not None and request.get('trace_enabled') is True:
            # The response-specific manifest is unavailable until query
            # settlement. Hold one auditor invocation slot before worker DISPATCH.
            capacity = timed_call('combined_budget_capacity_preflight',
                shared_budget_summary, root, config)
            timed_call('auditor_capacity_preflight', auditor.preflight_query_capacity,
                global_remaining=capacity['remaining_global'], trace_expected=True)
        prediction = None
        if block == 'confirmation':
            from model_production_adapter.controller_bridge import prepare_prediction
            with timer.measure('frozen_prediction_prepare_and_persist'):
                model = json.loads((root / 'evidence/models/frozen.json').read_text())
                prediction = prepare_prediction(root, base, model, request)
                append_jsonl(root / 'evidence/predictions/confirmation.jsonl', prediction)
        dispatch_identity = {key: deployment[key] for key in ('function_name', 'version', 'package_sha256')}
        if worker_selection and worker_selection.get('role') in ('output', 'auxiliary_t'):
            dispatch_identity.update(role=worker_selection['role'], role_manifest_sha256=worker_selection['role_manifest_sha256'])
        dispatch = {'record_type': 'DISPATCH', 'schema_version': 3, 'block': block, 'cell_id': cell['cell_id'],
                    'attempt_id': attempt_id, 'request_sha256': digest(base / 'request.json'),
                    'request_path': str((base / 'request.json').relative_to(root)), 'dispatch_started_utc_ns': time.time_ns(),
                    'deployment_identity': dispatch_identity,
                    'prediction_receipt_sha256': prediction.get('receipt_sha256') if prediction else None,
                    'controller_timing_directory': str(timer.directory.relative_to(root))}
        path = ledger_path(root, block)
        with shared_budget_lock(root, config):
            if calibration_epoch_requested(root, block):
                from calibration_epoch_admission import admit_dispatch
                timed_call('calibration_epoch_dispatch_admission', admit_dispatch, root, config, cell, deployment)
            timed_call('shared_budget_validation', assert_dispatch_budget, root, config, block)
            timed_call('dispatch_ledger_fsync', append_jsonl, path, dispatch); state.consume(dispatch)
            if state.eligible_attempt_ids is not None:
                state.eligible_attempt_ids.add(attempt_id)
        # Exceptions deliberately leave DISPATCH pending. Absence is not proof of no execution.
        try:
            encoded = timed_call('request_json_encode', lambda: json.dumps(request).encode())
            with timer.measure('invocation_and_payload_drain'):
                start = time.monotonic_ns()
                response = timed_call('sdk_invoke', client.invoke, FunctionName=deployment['function_name'], Qualifier=deployment['version'],
                                     InvocationType='RequestResponse', LogType='Tail', Payload=encoded)
                payload = timed_call('response_payload_drain', response['Payload'].read)
                round_trip = time.monotonic_ns() - start
            with timer.measure('invoke_response_persist'):
                atomic_create(base / 'invoke-response.bin', payload)
                metadata = {k: v for k, v in response.items() if k != 'Payload'}
                atomic_create_json(base / 'invoke-metadata.json', metadata)
                atomic_create_json(base / 'invoke-controller-timing.json', {
                    'controller_round_trip_ns': round_trip, 'boundary_version': 'controller-invoke-payload-v2',
                    'clock': 'time.monotonic_ns', 'unit': 'ns',
                    'boundary': 'Immediately before SDK invoke through response body drain; includes nested controller timing receipt overhead, excludes request JSON encode and post-response archive work.'})
            return settle_response(root, config, block, cell, state, s3, base, request, dispatch, metadata, payload, round_trip,
                                  auditor=auditor)
        except BaseException as error:
            if isinstance(getattr(error, 'response', None), dict):
                atomic_create_json(base / 'aws-error-response.json', error.response)
            atomic_create_json(base / 'controller-error.json', {'type': type(error).__name__, 'message': str(error),
                'attempt_id': attempt_id, 'pending': attempt_id in state.pending,
                'recovery': 'Positive final evidence or definite pre-execution rejection required; no blind retry.'})
            raise
