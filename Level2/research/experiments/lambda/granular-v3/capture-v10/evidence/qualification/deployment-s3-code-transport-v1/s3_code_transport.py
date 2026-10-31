"""Transport-only CreateFunction recovery. Native deployment performs final adoption."""
import base64
import hashlib
import json
from pathlib import Path


def need(value, code):
    if not value:
        raise ValueError(code)


def sha_file(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def error_code(exc):
    return getattr(exc, 'response', {}).get('Error', {}).get('Code', type(exc).__name__)


def verify_object(s3, bucket, key, package_sha, size, version=None):
    args = {'Bucket': bucket, 'Key': key}
    if version is not None:
        args['VersionId'] = version
    response = s3.get_object(**args)
    body = response['Body']; h = hashlib.sha256(); count = 0
    try:
        while True:
            chunk = body.read(1024 * 1024)
            if not chunk:
                break
            count += len(chunk)
            need(count <= size, 'S3_CODE_EXCESS_BYTES')
            h.update(chunk)
    finally:
        body.close()
    need(count == size and h.hexdigest() == package_sha, 'S3_CODE_BYTES_MISMATCH')
    need(response.get('Metadata', {}).get('sha256') == package_sha, 'S3_CODE_METADATA_MISMATCH')
    returned_version = response.get('VersionId')
    if version is not None:
        need(returned_version == version, 'S3_CODE_VERSION_MISMATCH')
    return {'bucket': bucket, 'key': key, 'version_id': returned_version,
            'bytes': count, 'sha256': h.hexdigest(), 'verification': 'FULL_GET_SHA256'}


def upload_exact(s3, bucket, key, package, package_sha):
    size = Path(package).stat().st_size
    need(sha_file(package) == package_sha, 'LOCAL_PACKAGE_CHANGED')
    try:
        with Path(package).open('rb') as body:
            response = s3.put_object(Bucket=bucket, Key=key, Body=body,
                IfNoneMatch='*', Metadata={'sha256': package_sha},
                ChecksumSHA256=base64.b64encode(bytes.fromhex(package_sha)).decode())
        version = response.get('VersionId')
    except Exception as exc:
        if error_code(exc) not in ('PreconditionFailed', '412'):
            raise
        version = None
    return verify_object(s3, bucket, key, package_sha, size, version)


def reconcile(client, expected, package_sha, tags, validate_function):
    """Read-only outcome lookup. Absence does not authorize another create."""
    try:
        actual = client.get_function_configuration(FunctionName=expected['FunctionName'])
    except Exception as exc:
        if error_code(exc) in ('ResourceNotFoundException', 'ResourceNotFound'):
            return {'status': 'NOT_OBSERVED_NOT_PROOF_OF_NONEXECUTION', 'create_retry_allowed': False}
        raise
    actual_tags = client.list_tags(Resource=actual['FunctionArn']).get('Tags', {})
    need(all(actual_tags.get(k) == v for k, v in tags.items()), 'EXISTING_FOREIGN_FUNCTION')
    validate_function(actual, expected, package_sha)
    # Match native adoption exactly; a paginated or ambiguous set is not adopted here.
    response = client.list_versions_by_function(FunctionName=expected['FunctionName'])
    need(not response.get('NextMarker'), 'VERSION_PAGINATION_REQUIRES_NATIVE_REVIEW')
    versions = [r for r in response.get('Versions', [])
                if r.get('Version') != '$LATEST' and r.get('CodeSha256') == actual['CodeSha256']]
    need(len(versions) == 1, 'AMBIGUOUS_PUBLISHED_VERSION')
    version = versions[0]['Version']
    need(isinstance(version, str) and version.isdecimal() and str(int(version)) == version and int(version) > 0,
         'IMMUTABLE_VERSION_REQUIRED')
    qualified = client.get_function_configuration(FunctionName=expected['FunctionName'], Qualifier=version)
    validate_function(qualified, expected, package_sha)
    return {'status': 'EXACT_FUNCTION_READY_FOR_NATIVE_ADOPTION', 'function_name': expected['FunctionName'],
            'version': version, 'package_sha256': package_sha, 'create_retry_allowed': False}


def create_once(client, s3, *, expected, package, package_sha, bucket, key, tags,
                intent_path, atomic_create_json, validate_function, preconditions):
    """One CreateFunction call per durable intent; never automatically retry it."""
    preconditions()
    need(client.meta.config.retries.get('total_max_attempts') == 1, 'CREATE_SDK_RETRIES_MUST_BE_ONE')
    intent_path = Path(intent_path)
    need(not intent_path.exists(), 'CREATE_INTENT_EXISTS_RECONCILE_ONLY')
    observed = reconcile(client, expected, package_sha, tags, validate_function)
    if observed['status'] == 'EXACT_FUNCTION_READY_FOR_NATIVE_ADOPTION':
        return observed
    uploaded = upload_exact(s3, bucket, key, package, package_sha)
    code = {'S3Bucket': bucket, 'S3Key': key}
    if uploaded['version_id'] is not None:
        code['S3ObjectVersion'] = uploaded['version_id']
    # Revalidate native gates and local bytes immediately before durable intent/create.
    preconditions()
    need(sha_file(package) == package_sha, 'LOCAL_PACKAGE_CHANGED')
    atomic_create_json(intent_path, {'status': 'CREATE_STARTED', 'operation': 'CreateFunction',
        'expected': expected, 'code': code, 'tags': tags, 'publish': True,
        'package_sha256': package_sha, 's3_full_get': uploaded,
        'sdk_total_max_attempts': 1, 'invoke_allowed': False})
    try:
        response = client.create_function(**expected, Code=code, Publish=True, Tags=tags)
    except Exception as exc:
        result = {'status': 'CREATE_OUTCOME_UNRESOLVED_RECONCILE_ONLY',
                  'error_code': error_code(exc), 'create_retry_allowed': False, 'invoke_allowed': False}
        atomic_create_json(intent_path.with_name(intent_path.stem + '-result.json'), result)
        raise RuntimeError('CREATE_OUTCOME_UNRESOLVED_RECONCILE_ONLY') from exc
    result = {'status': 'CREATE_RESPONSE_RECEIVED_NATIVE_ADOPTION_REQUIRED',
              'function_name': response.get('FunctionName'), 'version': response.get('Version'),
              'code_sha256_base64': response.get('CodeSha256'),
              'request_id': response.get('ResponseMetadata', {}).get('RequestId'),
              'create_retry_allowed': False, 'invoke_allowed': False}
    atomic_create_json(intent_path.with_name(intent_path.stem + '-result.json'), result)
    return result


def prepare_native(root, memory, campaign, controller):
    """Run native preconditions; derive every config field from the frozen generation."""
    root = Path(root).resolve(strict=True)
    campaign.launch_preconditions(root)
    config = campaign.configuration(root)
    source_sha = controller.verify_sources(root)
    package = controller.build_artifact_path(root, 'worker_package_path', 'worker.zip')
    layer_package = controller.build_artifact_path(root, 'telemetry_layer_path', 'telemetry-layer.zip')
    generation, bridge = controller.resolve_controller_generation(root, config, package, layer_package, purpose='calibration')
    need(bridge is None, 'EXISTING_READONLY_BRIDGE_CANNOT_CREATE')
    need(memory in config['matrix']['memory_mb'], 'MEMORY_NOT_IN_APPROVED_MATRIX')
    package_sha = sha_file(package)
    need(generation.source_freeze_sha256 == source_sha and generation.worker_package_sha256 == package_sha,
         'NATIVE_GENERATION_IDENTITY_MISMATCH')
    layer_path = generation.directory / 'telemetry-layer.json'
    need(layer_path.is_file() and not layer_path.is_symlink(), 'EXISTING_LAYER_RECEIPT_REQUIRED')
    layer = json.loads(layer_path.read_text())
    need(layer['package_sha256'] == generation.telemetry_layer_sha256
         and layer['source_freeze_sha256'] == source_sha
         and layer['build_manifest_sha256'] == generation.build_manifest_sha256,
         'NATIVE_LAYER_RECEIPT_MISMATCH')
    expected = controller.function_config(config, memory, package_sha, layer['arn'],
                                           layer['package_sha256'], generation.function_prefix)
    tags = {'campaign': config['campaign_id'], 'source_freeze': source_sha}
    return config, generation, layer, expected, tags, package, package_sha


def main():
    import argparse
    import sys
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('inspect', 'create', 'reconcile'))
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--memory', type=int, required=True)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    sys.path.insert(0, str(root / 'python'))
    import campaign
    import controller
    from actions import atomic_create_json, campaign_lock
    with campaign_lock(root):
        prepared = prepare_native(root, args.memory, campaign, controller)
        config, generation, layer, expected, tags, package, package_sha = prepared
        if args.operation == 'inspect':
            print(json.dumps({'status': 'LOCAL_NATIVE_PRECONDITIONS_PASSED_NO_CLOUD_CALL',
                'function_name': expected['FunctionName'], 'package_sha256': package_sha,
                'source_freeze_sha256': generation.source_freeze_sha256,
                'build_manifest_sha256': generation.build_manifest_sha256, 'invoke_allowed': False}))
            return
        _, client, s3, identity = controller.session_clients(config)
        def preconditions():
            again = prepare_native(root, args.memory, campaign, controller)
            need(again[3:] == prepared[3:], 'PRECREATE_NATIVE_IDENTITIES_CHANGED')
            need(again[1].source_freeze_sha256 == generation.source_freeze_sha256
                 and again[1].build_manifest_sha256 == generation.build_manifest_sha256,
                 'PRECREATE_GENERATION_CHANGED')
            actual = client.get_layer_version(LayerName=layer['layer_name'], VersionNumber=layer['version'])
            need(actual.get('LayerVersionArn') == layer['arn'] and actual.get('Version') == layer['version']
                 and actual.get('Description') == layer['description']
                 and actual.get('CompatibleArchitectures') == ['x86_64']
                 and actual.get('CompatibleRuntimes') == ['provided.al2023']
                 and actual.get('Content', {}).get('CodeSha256') == base64.b64encode(bytes.fromhex(layer['package_sha256'])).decode(),
                 'LIVE_NATIVE_LAYER_MISMATCH')
        preconditions()
        if args.operation == 'reconcile':
            result = reconcile(client, expected, package_sha, tags, controller.validate_function)
        else:
            location = s3.get_bucket_location(Bucket=config['aws']['bucket']).get('LocationConstraint') or 'us-east-1'
            need(location == config['aws']['region'], 'S3_CODE_BUCKET_REGION_MISMATCH')
            intent_dir = root / 'evidence/qualification/deployment-s3-code-transport-v1/receipts' / generation.source_freeze_sha256 / generation.build_manifest_sha256
            intent_dir.mkdir(parents=True, exist_ok=True)
            key = f"campaigns/{config['campaign_id']}/deployment-code/sha256/{package_sha}.zip"
            result = create_once(client, s3, expected=expected, package=package, package_sha=package_sha,
                bucket=config['aws']['bucket'], key=key, tags=tags,
                intent_path=intent_dir / (str(args.memory) + '-create-intent.json'),
                atomic_create_json=atomic_create_json, validate_function=controller.validate_function,
                preconditions=preconditions)
        print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
