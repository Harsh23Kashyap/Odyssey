"""Capture explicit create-response versions; native deploy owns index and gate issuance."""
import argparse
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PLAN_SHA = '671e3b680cd05ed2f9794cef62556f36f1aa50cd204c9572afc5d017d527739e'
REVIEW_STATUS = 'BOUNDED_GO_FOR_EXPLICIT_CREATE_VERSION_RECEIPT_FINALIZATION_NOT_QUERY_ADMISSION'


def need(ok, code):
    if not ok: raise ValueError(code)


def sha(raw): return hashlib.sha256(raw).hexdigest()
def encoded(v): return (json.dumps(v, sort_keys=True, indent=2) + '\n').encode()


def no_links(path):
    p = Path(path); need(p.is_absolute() and '..' not in p.parts, 'ABSOLUTE_PATH_REQUIRED')
    current = Path(p.anchor)
    for part in p.parts[1:]:
        current /= part; need(not current.is_symlink(), 'SYMLINK_REFUSED')
    return p


def read(root, ref):
    rel = Path(ref['path']); need(not rel.is_absolute() and '..' not in rel.parts, 'RELATIVE_REFERENCE_REQUIRED')
    need(not any('reserve' in p.lower() or 'confirmation' in p.lower() for p in rel.parts), 'PROTECTED_REFERENCE')
    path = no_links(Path(root) / rel); raw = path.read_bytes()
    need(len(raw) == ref['bytes'] and sha(raw) == ref['sha256'], 'REFERENCE_CHANGED')
    return raw


def ref(root, path):
    path = no_links(Path(path).absolute()); raw = path.read_bytes()
    return {'path': str(path.relative_to(root)), 'bytes': len(raw), 'sha256': sha(raw)}


def check_create_evidence(root, plan, item, expected, tags):
    intent = json.loads(read(root, item['create_intent_ref']))
    result = json.loads(read(root, item['create_result_ref']))
    stdout = json.loads(read(root, item['create_action_stdout_ref']))
    started = json.loads(read(root, item['create_action_started_ref']))
    terminal = json.loads(read(root, item['create_action_terminal_ref']))
    review = json.loads(read(root, item['transport_review_ref']))
    memory = item['memory_mb']; tool = plan['transport_tool_ref']; read(root, tool)
    expected_argv = ['python', '-B', tool['path'], 'create', '--root', '.', '--memory', str(memory)]
    need(started.get('status') == 'STARTED' and terminal.get('status') == 'SUCCEEDED'
         and terminal.get('exit_code') == 0 and started.get('argv') == terminal.get('argv') == expected_argv
         and started.get('cwd') == terminal.get('cwd') == str(root)
         and started.get('action_id') == terminal.get('action_id')
         and type(terminal.get('completed_utc_ns')) is int
         and terminal['completed_utc_ns'] >= started['started_utc_ns'], 'ACTUAL_CREATE_ACTION_REQUIRED')
    action_dir = Path(item['create_action_started_ref']['path']).parent
    need(action_dir == Path('evidence/actions') / started['action_id']
         and Path(item['create_action_terminal_ref']['path']) == action_dir / 'terminal.json'
         and Path(item['create_action_stdout_ref']['path']) == action_dir / 'command.stdout.log', 'CREATE_ACTION_REFERENCE_JOIN')
    need(stdout == result, 'CREATE_STDOUT_RESULT_MISMATCH')
    need(result.get('status') == 'CREATE_RESPONSE_RECEIVED_NATIVE_ADOPTION_REQUIRED'
         and result.get('function_name') == expected['FunctionName']
         and result.get('code_sha256_base64') == base64.b64encode(bytes.fromhex(plan['worker_package_sha256'])).decode()
         and isinstance(result.get('request_id'), str) and bool(result['request_id'])
         and result.get('invoke_allowed') is False and result.get('create_retry_allowed') is False,
         'ACTUAL_CREATE_RESPONSE_IDENTITY')
    version = result.get('version')
    need(isinstance(version, str) and version.isascii() and version.isdecimal()
         and str(int(version)) == version and int(version) > 0, 'EXPLICIT_IMMUTABLE_RESPONSE_VERSION_REQUIRED')
    need(intent.get('status') == 'CREATE_STARTED' and intent.get('operation') == 'CreateFunction'
         and intent.get('expected') == expected and intent.get('tags') == tags
         and intent.get('publish') is True and intent.get('sdk_total_max_attempts') == 1
         and intent.get('package_sha256') == plan['worker_package_sha256']
         and intent.get('invoke_allowed') is False, 'EXACT_DURABLE_CREATE_INTENT_REQUIRED')
    full = intent.get('s3_full_get', {}); code = intent.get('code', {})
    need(full.get('verification') == 'FULL_GET_SHA256' and full.get('sha256') == plan['worker_package_sha256']
         and type(full.get('bytes')) is int and full['bytes'] > 0
         and code == dict(S3Bucket=full['bucket'], S3Key=full['key'],
                         **({'S3ObjectVersion': full['version_id']} if full.get('version_id') is not None else {})),
         'EXACT_VERIFIED_S3_CODE_INTENT_REQUIRED')
    need(review.get('tool_ref') == tool, 'ORIGINAL_REVIEW_TOOL_IDENTITY')
    if memory == 1769:
        need(review.get('status') == 'BOUNDED_GO_FOR_S3_CODE_TRANSPORT_CONTROL_PLANE_RECOVERY_NOT_QUERY_ADMISSION'
             and review.get('root_recovery_decision_review', {}).get('function_name') == expected['FunctionName'],
             'ORIGINAL_TARGET_REVIEW_SCOPE')
    else:
        need(review.get('status') == 'BOUNDED_GO_FOR_S3_CODE_TRANSPORT_REMAINING_MATRIX_FUNCTION_CREATION_NOT_QUERY_ADMISSION'
             and {'memory_mb': memory, 'function_name': expected['FunctionName']} in review.get('approved_transport_targets', []),
             'ORIGINAL_REMAINING_REVIEW_SCOPE')
    return version, {'selection': 'EXPLICIT_ACTUAL_CREATE_RESPONSE_VERSION_NOT_VERSION_DISCOVERY',
        'version': version, 'create_request_id': result['request_id'],
        'create_intent_ref': item['create_intent_ref'], 'create_result_ref': item['create_result_ref'],
        'create_action_started_ref': item['create_action_started_ref'],
        'create_action_terminal_ref': item['create_action_terminal_ref'],
        'create_action_stdout_ref': item['create_action_stdout_ref'],
        'transport_review_ref': item['transport_review_ref'], 'transport_tool_ref': tool,
        'list_versions_performed': False, 'version_uniqueness_claimed': False,
        'original_create_response_arn_or_account_not_recorded': True}


def live_readback(client, expected, version, package_sha, tags, config, layer, validate_function):
    base = f"arn:aws:lambda:{config['aws']['region']}:{config['aws']['account']}:function:{expected['FunctionName']}"
    latest = client.get_function_configuration(FunctionName=expected['FunctionName'])
    validate_function(latest, expected, package_sha)
    need(latest.get('Version') == '$LATEST' and latest.get('FunctionArn') == base, 'LIVE_LATEST_ARN_VERSION_MISMATCH')
    actual_tags = client.list_tags(Resource=base).get('Tags', {})
    need(all(actual_tags.get(k) == v for k, v in tags.items()), 'LIVE_OWNER_TAGS_MISMATCH')
    qualified = client.get_function_configuration(FunctionName=expected['FunctionName'], Qualifier=version)
    validate_function(qualified, expected, package_sha)
    # Fresh qualified ARN proves account/region/function/version; the old create receipt did not record an ARN.
    need(qualified.get('Version') == version and qualified.get('FunctionArn') == base + ':' + version,
         'LIVE_EXPLICIT_VERSION_ARN_MISMATCH')
    actual_layer = client.get_layer_version(LayerName=layer['layer_name'], VersionNumber=layer['version'])
    need(actual_layer.get('LayerVersionArn') == layer['arn'] and actual_layer.get('Version') == layer['version']
         and actual_layer.get('Description') == layer['description']
         and actual_layer.get('CompatibleArchitectures') == ['x86_64']
         and actual_layer.get('CompatibleRuntimes') == ['provided.al2023']
         and actual_layer.get('Content', {}).get('CodeSha256') == base64.b64encode(bytes.fromhex(layer['package_sha256'])).decode(),
         'LIVE_LAYER_MISMATCH')
    # Do not persist the layer's temporary signed Content.Location URL.
    return qualified, {'latest_configuration': latest, 'owner_tags': actual_tags,
        'qualified_configuration': qualified,
        'layer_identity': {k: actual_layer[k] for k in ('LayerVersionArn', 'Version', 'Description', 'CompatibleArchitectures', 'CompatibleRuntimes')},
        'layer_code_sha256_base64': actual_layer['Content']['CodeSha256'],
        'list_versions_performed': False, 'invoke_performed': False}


def native_row(memory, generation, layer, actual, version, provenance):
    return {'function_name': actual['FunctionName'], 'version': version, 'memory_mb': memory,
        'telemetry_layer_arn': layer['arn'], 'telemetry_layer_sha256': layer['package_sha256'],
        'platform_capture_mode': 'telemetry_api', 'telemetry_extension_status': 'DEPLOYED',
        'package_sha256': generation.worker_package_sha256, 'configuration': actual,
        'source_freeze_sha256': generation.source_freeze_sha256,
        'build_manifest_sha256': generation.build_manifest_sha256,
        'explicit_create_version_receipt_provenance': provenance}


def publish_rows(rows, generation, audit_dir, *, review_ref, plan_ref, tool_ref, atomic_create_json):
    """Machine receipt writes only. Never emits index.json or a native gate."""
    payload = {'operation': 'CAPTURE_EXPLICIT_CREATE_VERSION_FUNCTION_RECEIPTS_ONLY',
        'rows': rows, 'review_ref': review_ref, 'plan_ref': plan_ref, 'tool_ref': tool_ref,
        'index_written': False, 'gate_written': False, 'invoke_allowed': False}
    audit_dir = no_links(Path(audit_dir)); audit_dir.mkdir(parents=True, exist_ok=True)
    intent = no_links(audit_dir / 'intent.json')
    if intent.exists():
        original = json.loads(intent.read_bytes())
        def stable(value):
            value = json.loads(json.dumps(value))
            for row in value['rows']:
                row.get('configuration', {}).pop('ResponseMetadata', None)
                row.get('explicit_create_version_receipt_provenance', {}).pop('live_readback', None)
            return value
        need(stable(original) == stable(payload), 'FINALIZER_INTENT_CHANGED')
        # Preserve the first genuine observation bytes; fresh live validation above is a separate readback.
        rows = original['rows']
    else: atomic_create_json(intent, payload)
    for row in rows:
        existing_path = no_links(generation.directory / (str(row['memory_mb']) + '.json'))
        if existing_path.exists(): need(json.loads(existing_path.read_bytes()) == row, 'NATIVE_ROW_ALREADY_EXISTS_DIFFERENT')
    paths = []
    for row in rows:
        path = no_links(generation.directory / (str(row['memory_mb']) + '.json'))
        if path.exists(): need(json.loads(path.read_bytes()) == row, 'NATIVE_ROW_ALREADY_EXISTS_DIFFERENT')
        else: atomic_create_json(path, row)
        paths.append(str(path))
    result = {'status': 'EXPLICIT_VERSION_RECEIPTS_CAPTURED_NATIVE_DEPLOY_REQUIRED',
        'function_receipt_paths': paths, 'index_written': False, 'gate_written': False,
        'list_versions_performed': False, 'version_uniqueness_claimed': False, 'invoke_allowed': False}
    terminal = no_links(audit_dir / 'terminal.json')
    if terminal.exists(): need(json.loads(terminal.read_bytes()) == result, 'FINALIZER_TERMINAL_CHANGED')
    else: atomic_create_json(terminal, result)
    return result


def prepare_batch(root, plan, helper, campaign, controller):
    """One genuine global preflight; derive every approved memory config natively."""
    need([r['memory_mb'] for r in plan['functions']] == [1769, 3072, 6144, 10240], 'EXACT_FOUR_MATRIX_FUNCTIONS')
    values = helper.prepare_native(root, 1769, campaign, controller)
    config, generation, layer, first_expected, tags, package, package_sha = values
    need(config['matrix']['memory_mb'] == [1769, 3072, 6144, 10240], 'NATIVE_MEMORY_MATRIX_CHANGED')
    need(generation.source_freeze_sha256 == plan['source_freeze_sha256']
         and generation.build_manifest_sha256 == plan['build_manifest_sha256']
         and generation.worker_package_sha256 == package_sha == plan['worker_package_sha256']
         and generation.telemetry_layer_sha256 == layer['package_sha256'] == plan['telemetry_layer_sha256'],
         'PLAN_NATIVE_GENERATION_CHANGED')
    need(controller.platform_capture_mode(config) == 'telemetry_api', 'EXTERNAL_LAYER_CAPTURE_MODE_REQUIRED')
    prepared = []; expected_by_memory = []
    for item in plan['functions']:
        memory = item['memory_mb']
        expected = controller.function_config(config, memory, package_sha, layer['arn'],
                                              layer['package_sha256'], generation.function_prefix)
        if memory == 1769: need(expected == first_expected, 'NATIVE_INITIAL_EXPECTATION_CHANGED')
        intent = json.loads(read(root, item['create_intent_ref']))
        need(intent['s3_full_get']['bytes'] == package.stat().st_size
             and intent['s3_full_get']['bucket'] == config['aws']['bucket'], 'CREATE_PACKAGE_BUCKET_SIZE_JOIN')
        version, evidence = check_create_evidence(root, plan, item, expected, tags)
        prepared.append((item, (config, generation, layer, expected, tags, package, package_sha), version, evidence))
        expected_by_memory.append({'memory_mb': memory, 'expected': expected, 'tags': tags, 'version': version})
    # Serialize now: later mutation of a shared dict cannot alter the original snapshot.
    snapshot = json.loads(encoded({'config': config,
        'generation': {k: getattr(generation, k) for k in ('source_freeze_sha256', 'build_manifest_sha256',
            'worker_package_sha256', 'telemetry_layer_sha256', 'function_prefix')},
        'generation_directory': str(generation.directory), 'layer': layer,
        'package_path': str(package), 'package_sha256': package_sha,
        'per_memory_expected_and_tags': expected_by_memory}))
    return prepared, snapshot


def validated_batch(root, plan, helper, campaign, controller, *, client_factory,
                    plan_ref, tool_ref, review_ref, publication=None):
    """Two global preflights bracket all four genuine per-function readbacks."""
    prepared, before = prepare_batch(root, plan, helper, campaign, controller)
    config = prepared[0][1][0]; client, identity = client_factory(config)
    need(identity.get('Account') == config['aws']['account'], 'ACTUAL_STS_ACCOUNT_MISMATCH')
    rows = []; started = time.time_ns()
    for item, values, version, evidence in prepared:
        cfg, generation, layer, expected, tags, package, package_sha = values
        actual, live = live_readback(client, expected, version, package_sha, tags, cfg, layer,
                                     controller.validate_function)
        evidence.update(finalizer_plan_ref=plan_ref, finalizer_tool_ref=tool_ref,
            account_verified_by_actual_sts=identity['Account'], live_readback=live,
            finalizer_review_ref=review_ref)
        rows.append(native_row(item['memory_mb'], generation, layer, actual, version, evidence))
    after_prepared, after = prepare_batch(root, plan, helper, campaign, controller)
    need(after == before, 'NATIVE_BATCH_CONTEXT_CHANGED_BEFORE_RECEIPT')
    generation = after_prepared[0][1][1]
    if publication is not None:
        result = publication(rows, generation)
        result['global_native_preflight_calls'] = 2
        result['all_four_per_function_proofs_preserved'] = True
        return result
    return {'status': 'READ_ONLY_EXPLICIT_VERSION_READBACK', 'rows': rows,
        'started_utc_ns': started, 'completed_utc_ns': time.time_ns(),
        'global_native_preflight_calls': 2, 'all_four_per_function_proofs_preserved': True,
        'native_rows_written': False, 'index_written': False, 'gate_written': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('inspect', 'readback', 'finalize'))
    parser.add_argument('--review', type=Path); parser.add_argument('--review-sha256')
    args = parser.parse_args(); root = ROOT
    sys.path.insert(0, str(root / 'python'))
    import campaign, controller
    from actions import atomic_create_json, campaign_lock
    plan_path = HERE / 'plan.json'; raw = plan_path.read_bytes(); need(sha(raw) == PLAN_SHA, 'PLAN_CHANGED'); plan = json.loads(raw)
    transport = root / plan['transport_tool_ref']['path']; read(root, plan['transport_tool_ref'])
    spec = importlib.util.spec_from_file_location('reviewed_create_transport', transport)
    helper = importlib.util.module_from_spec(spec); spec.loader.exec_module(helper)
    plan_ref = ref(root, plan_path); tool_ref = ref(root, Path(__file__).absolute())
    review_ref = None
    if args.operation == 'finalize':
        need(args.review is not None, 'INDEPENDENT_FINALIZER_REVIEW_REQUIRED')
        review_ref = ref(root, args.review.absolute()); need(review_ref['sha256'] == args.review_sha256, 'REVIEW_SHA_REQUIRED')
        review = json.loads(read(root, review_ref))
        need(review.get('status') == REVIEW_STATUS and review.get('plan_ref') == plan_ref
             and review.get('tool_ref') == tool_ref and review.get('function_receipt_finalization_authorized') is True
             and review.get('query_admission') is False and review.get('index_or_gate_issuance_authorized') is False,
             'EXACT_FINALIZER_BOUNDED_REVIEW_REQUIRED')
    with campaign_lock(root):
        if args.operation == 'inspect':
            prepared, context = prepare_batch(root, plan, helper, campaign, controller)
            print(json.dumps({'status': 'LOCAL_EXPLICIT_CREATE_EVIDENCE_VERIFIED_NO_CLOUD_CALL',
                'functions': len(prepared), 'versions': [p[2] for p in prepared],
                'global_native_preflight_calls': 1, 'invoke_allowed': False})); return
        def client_factory(config):
            _, client, _, identity = controller.session_clients(config)
            return client, identity
        def publication(rows, generation):
            read(root, plan_ref); read(root, tool_ref)
            if review_ref is not None: read(root, review_ref)
            return publish_rows(rows, generation,
                HERE / 'receipts' / generation.source_freeze_sha256 / generation.build_manifest_sha256,
                review_ref=review_ref, plan_ref=plan_ref, tool_ref=tool_ref,
                atomic_create_json=atomic_create_json)
        result = validated_batch(root, plan, helper, campaign, controller,
            client_factory=client_factory, plan_ref=plan_ref, tool_ref=tool_ref, review_ref=review_ref,
            publication=publication if args.operation == 'finalize' else None)
        print(json.dumps(result, sort_keys=True))


if __name__ == '__main__': main()
