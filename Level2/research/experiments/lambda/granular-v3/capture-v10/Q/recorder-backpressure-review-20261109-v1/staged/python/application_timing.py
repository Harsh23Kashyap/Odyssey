"""Join directly measured application completion with its unchanged prefix.

This module never executes a query. A lost completion upload can be repaired
from the exact original response bytes using a conditional S3 write and full GET.
The worker's prefix artifact is retained unchanged. Model targets are a separate
derived map whose outer stages tile the complete application-future boundary.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import json
import re
from pathlib import Path
from actions import artifact, atomic_create, atomic_create_json, digest

CONTRACT = 'application-future-wall-v1'
PREFIX_BOUNDARY = 'application_handler_prefix_v4'
MAX_COMPLETION_BYTES = 256 * 1024
SPLIT_NAMES = ('handler_ns', 'handler_prefix_ns', 'finalization_suffix_ns')
CLOCK = 'std::time::Instant; integer nanoseconds; invocation scoped'


def _integer(value, name):
    if type(value) is not int or not 0 <= value <= (1 << 64) - 1:
        raise ValueError('APPLICATION_COMPLETION_INVALID_INTEGER:' + name)
    return value


def validate_completion(value, request, observation=None):
    """Validate measured values, including failures; null never means zero."""
    if request.get('application_timing_contract') != CONTRACT:
        raise ValueError('APPLICATION_COMPLETION_REQUEST_CONTRACT')
    if not isinstance(value, dict) or value.get('contract') != CONTRACT or value.get('boundary') != CONTRACT:
        raise ValueError('APPLICATION_COMPLETION_BOUNDARY_CONTRACT')
    for name in ('campaign_id', 'block', 'cell_id', 'attempt_id'):
        if not isinstance(request.get(name), str) or value.get(name) != request[name]:
            raise ValueError('APPLICATION_COMPLETION_IDENTITY:' + name)
    if not isinstance(value.get('request_id'), str) or not re.fullmatch(r'[A-Za-z0-9-]{1,128}', value['request_id']):
        raise ValueError('APPLICATION_COMPLETION_REQUEST_ID')
    if type(value.get('application_result_ok')) is not bool:
        raise ValueError('APPLICATION_COMPLETION_RESULT_FLAG')
    for name, identity in (('build_id', 'build'), ('config_id', 'config')):
        expected = request.get('expected_identities', {}).get(identity)
        if not isinstance(expected, str) or not expected or value.get(name) != expected:
            raise ValueError('APPLICATION_COMPLETION_BUILD_CONFIG:' + name)
    if not isinstance(value.get('process_uuid'), str) or not value['process_uuid']:
        raise ValueError('APPLICATION_COMPLETION_PROCESS_ID')
    if value.get('identities') != request.get('expected_identities'):
        raise ValueError('APPLICATION_COMPLETION_ALL_IDENTITIES')
    if value.get('clock') != CLOCK or value.get('clock_domain') != value['process_uuid'] + ':' + value['request_id']:
        raise ValueError('APPLICATION_COMPLETION_CLOCK_DOMAIN')
    stages = value.get('application_stages_ns')
    available = value.get('availability')
    if not isinstance(stages, dict) or not isinstance(available, dict):
        raise ValueError('APPLICATION_COMPLETION_TIMERS_MISSING')
    full = _integer(stages.get('handler_ns'), 'handler_ns')
    start = _integer(value.get('application_start_offset_ns'), 'application_start_offset_ns')
    end = _integer(value.get('application_end_offset_ns'), 'application_end_offset_ns')
    point = value.get('application_prefix_offset_ns')
    if end < start or end - start != full:
        raise ValueError('APPLICATION_COMPLETION_CLOCK_INTERVAL')
    if available.get('handler_ns') != 'MEASURED':
        raise ValueError('APPLICATION_COMPLETION_FULL_NOT_MEASURED')
    prefix, suffix = stages.get('handler_prefix_ns'), stages.get('finalization_suffix_ns')
    if prefix is None or suffix is None:
        if point is not None:
            raise ValueError('APPLICATION_COMPLETION_PARTIAL_CHECKPOINT')
        if prefix is not None or suffix is not None or value['application_result_ok']:
            raise ValueError('APPLICATION_COMPLETION_INVALID_PARTIAL_SPLIT')
        if any(available.get(n) not in ('NOT_REACHED', 'NOT_APPLICABLE') for n in SPLIT_NAMES[1:]):
            raise ValueError('APPLICATION_COMPLETION_PARTIAL_AVAILABILITY')
    else:
        _integer(prefix, 'handler_prefix_ns'); _integer(suffix, 'finalization_suffix_ns')
        _integer(point, 'application_prefix_offset_ns')
        if not start <= point <= end or point - start != prefix or end - point != suffix:
            raise ValueError('APPLICATION_COMPLETION_CLOCK_CHECKPOINT')
        if any(available.get(n) != 'MEASURED' for n in SPLIT_NAMES):
            raise ValueError('APPLICATION_COMPLETION_SPLIT_NOT_MEASURED')
        if full != prefix + suffix:
            raise ValueError('APPLICATION_COMPLETION_SPLIT_MISMATCH')
    if observation is not None:
        if observation.get('identities') is not None and observation['identities'] != value['identities']:
            raise ValueError('APPLICATION_COMPLETION_OBSERVATION_ALL_IDENTITIES')
        for name in ('campaign_id', 'block', 'cell_id', 'attempt_id', 'request_id', 'process_uuid'):
            if observation.get(name) is not None and observation[name] != value[name]:
                raise ValueError('APPLICATION_COMPLETION_OBSERVATION_IDENTITY:' + name)
        if observation.get('query_success') is True:
            if PREFIX_BOUNDARY not in observation.get('boundary', {}).get('handler', ''):
                raise ValueError('APPLICATION_COMPLETION_PREFIX_BOUNDARY')
            if not value['application_result_ok'] or prefix is None:
                raise ValueError('APPLICATION_COMPLETION_SUCCESS_WITHOUT_SPLIT')
            if observation.get('stages_ns', {}).get('handler_ns') != prefix:
                raise ValueError('APPLICATION_COMPLETION_PREFIX_DISAGREES_WITH_ORIGINAL')
    return copy.deepcopy(value)


def model_partition(observation, completion):
    """Derive a distinct additive map; do not relabel raw stages_ns."""
    split = completion['application_stages_ns']
    if split['handler_prefix_ns'] is None:
        return None
    stages = observation.get('stages_ns', {})
    names = observation.get('outer_stage_names')
    if not isinstance(names, list) or not names or len(names) != len(set(names)):
        raise ValueError('APPLICATION_PREFIX_PARTITION_UNDECLARED')
    if any(n in names for n in ('handler_ns', 'handler_prefix_ns', 'finalization_suffix_ns')):
        raise ValueError('APPLICATION_PREFIX_PARTITION_RESERVED_NAME')
    original = _integer(stages.get('handler_ns'), 'original_handler_prefix_ns')
    if original != split['handler_prefix_ns']:
        raise ValueError('APPLICATION_COMPLETION_PREFIX_DISAGREES_WITH_ORIGINAL')
    result = {name: _integer(stages.get(name), name) for name in names}
    if sum(result.values()) != original:
        raise ValueError('APPLICATION_PREFIX_STAGES_DO_NOT_TILE_PREFIX')
    result['finalization_suffix_ns'] = split['finalization_suffix_ns']
    if sum(result.values()) != split['handler_ns']:
        raise ValueError('APPLICATION_STAGES_DO_NOT_TILE_FULL_FUTURE')
    result['handler_ns'] = split['handler_ns']
    return result


def completion_key(request, request_id):
    if not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9-]{1,128}', request_id):
        raise ValueError('APPLICATION_COMPLETION_UNSAFE_REQUEST_ID')
    return request['artifact_prefix'].rstrip('/') + '/application-completion/' + request_id + '.json'


def _check_reference(ref, request, request_id):
    if not isinstance(ref, dict) or ref.get('bucket') != request['artifact_bucket'] or ref.get('key') != completion_key(request, request_id):
        raise ValueError('APPLICATION_COMPLETION_REMOTE_SCOPE')
    if type(ref.get('bytes')) is not int or not 0 < ref['bytes'] <= MAX_COMPLETION_BYTES:
        raise ValueError('APPLICATION_COMPLETION_SIZE_LIMIT')
    if not isinstance(ref.get('sha256'), str) or not re.fullmatch('[0-9a-f]{64}', ref['sha256']):
        raise ValueError('APPLICATION_COMPLETION_SHA256')
    return ref


def merge_reference(left, right):
    """Preserve the strongest consistent saved ETag/version constraints."""
    def normalized(ref):
        if ref is None:
            return None
        ref = dict(ref)
        if 'version_id' in ref or 'version_state' in ref:
            version = ref.get('version_id')
            if version is not None and (not isinstance(version, str) or not version):
                raise ValueError('APPLICATION_COMPLETION_VERSION_ID')
            state = 'NULL_VERSION' if version == 'null' else 'VERSIONED' if version is not None else 'UNVERSIONED'
            if ref.get('version_state', state) != state:
                raise ValueError('APPLICATION_COMPLETION_VERSION_STATE')
            ref['version_state'] = state
        return ref
    left, right = normalized(left), normalized(right)
    if right is None:
        return dict(left) if left is not None else None
    if left is None:
        return dict(right)
    if any(left.get(n) != right.get(n) for n in ('bucket', 'key', 'sha256', 'bytes')):
        raise ValueError('APPLICATION_COMPLETION_ACK_IDENTITY_CONFLICT')
    if 'version_state' in left and 'version_state' in right and left.get('version_id') != right.get('version_id'):
        raise ValueError('APPLICATION_COMPLETION_PIN_CONFLICT:version_id')
    result = dict(left)
    for name in ('etag', 'version_id', 'version_state'):
        a, b = left.get(name), right.get(name)
        if a is not None and b is not None and a != b:
            raise ValueError('APPLICATION_COMPLETION_PIN_CONFLICT:' + name)
        if a is None and b is not None:
            result[name] = b
    return result


def _load_json(raw):
    def bad_constant(value):
        raise ValueError('APPLICATION_COMPLETION_NONFINITE_JSON:' + value)
    return json.loads(raw, parse_constant=bad_constant)


def _frozen_scope(config, request):
    for name in ('block', 'cell_id', 'attempt_id'):
        if not isinstance(request.get(name), str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,160}', request[name]):
            raise ValueError('APPLICATION_COMPLETION_REQUEST_SCOPE')
    if request['block'] not in config.get('blocks', {}) or request.get('campaign_id') != config.get('campaign_id'):
        raise ValueError('APPLICATION_COMPLETION_FROZEN_CAMPAIGN_SCOPE')
    prefix = config['aws']['artifact_prefix'].rstrip('/') + '/' + (
        'sealed-reserve' if request['block'] == 'reserve' else request['block']) + '/' + request['cell_id'] + '/' + request['attempt_id']
    if request.get('artifact_bucket') != config['aws']['bucket'] or request.get('artifact_prefix') != prefix:
        raise ValueError('APPLICATION_COMPLETION_FROZEN_STORAGE_SCOPE')


def _read_remote(s3, request, request_id, expected=None):
    """Bound unknown recovery payload before deriving its content identity."""
    key = completion_key(request, request_id)
    args = dict(Bucket=request['artifact_bucket'], Key=key)
    if expected is not None:
        _check_reference(expected, request, request_id)
        if expected.get('version_id') is not None:
            args['VersionId'] = expected['version_id']
        if expected.get('etag') is not None:
            args['IfMatch'] = expected['etag']
    response = s3.get_object(**args)
    body = response['Body']
    try:
        data = body.read(MAX_COMPLETION_BYTES + 1)
        if len(data) > MAX_COMPLETION_BYTES or body.read(1):
            raise ValueError('APPLICATION_COMPLETION_SIZE_LIMIT')
    finally:
        if hasattr(body, 'close'):
            body.close()
    sha = hashlib.sha256(data).hexdigest()
    if response.get('ContentLength') != len(data) or response.get('Metadata', {}).get('sha256') != sha:
        raise ValueError('APPLICATION_COMPLETION_REMOTE_CONTENT_IDENTITY')
    actual = dict(bucket=request['artifact_bucket'], key=key, sha256=sha, bytes=len(data),
                  version_id=response.get('VersionId'), etag=response.get('ETag'))
    if expected is not None:
        if ('version_state' in expected or expected.get('version_id') is not None) and actual['version_id'] != expected.get('version_id'):
            raise ValueError('APPLICATION_COMPLETION_PINNED_VERSION_CHANGED')
        if expected.get('etag') is not None and actual['etag'] != expected['etag']:
            raise ValueError('APPLICATION_COMPLETION_PINNED_ETAG_CHANGED')
    return data, merge_reference(expected, actual)



def _is_controlled_reference_identity_fault(request, observation):
    """Match only the frozen, injected reference-hash failure signature."""
    if request.get('block') != 'faults' or request.get('fault_case') != 'reference_hash_mismatch': return False
    if not isinstance(request.get('cell_id'), str) or not re.fullmatch(r'FAULT-reference_hash_mismatch-n[12]', request['cell_id']): return False
    expected=request.get('expected_identities')
    if not isinstance(expected,dict) or not isinstance(expected.get('reference'),str) or not re.fullmatch(r'[0-9a-f]{64}',expected['reference']) or expected['reference']=='0'*64: return False
    if not isinstance(observation,dict) or observation.get('fault_case')!='reference_hash_mismatch': return False
    if observation.get('query_success') is not False or observation.get('correctness_success') is not False: return False
    if observation.get('failure') != {'category':'REFERENCE_IDENTITY_MISMATCH','message':'reference hash mismatch','stage':'reference_load'}: return False
    if observation.get('original_identities') != expected: return False
    actual=observation.get('identities')
    if not isinstance(actual,dict) or set(actual)!=set(expected): return False
    wanted=copy.deepcopy(expected); wanted['reference']='0'*64
    return actual==wanted

def ingest(root, config, request, response, observation, base, s3, mirror):
    """Persist and validate original completion before an OUTCOME is committed.

    Returns the normal artifact-index entry for the fully verified remote object.
    Storage/identity failures leave the existing invocation pending for repair;
    they never dispatch another query or manufacture a duration.
    """
    if request.get('application_timing_contract') is None and config.get('application_timing_contract') is None:
        return None  # Historical fixtures/protocols remain explicit prefix captures.
    if config.get('application_timing_contract') != CONTRACT:
        raise ValueError('APPLICATION_COMPLETION_FROZEN_CONFIGURATION')
    if request.get('application_timing_contract') != CONTRACT:
        raise ValueError('APPLICATION_COMPLETION_REQUEST_CONTRACT')
    _frozen_scope(config, request)
    root, base = Path(root), Path(base)
    request_id = observation.get('request_id', response.get('request_id'))
    inline = response.get('application_completion')
    raw_text = response.get('application_completion_json')
    reference = merge_reference(response.get('application_completion_identity'), response.get('application_completion_artifact'))
    publication = response.get('application_completion_publication', {})
    reconciliation = 'WORKER_PUBLICATION_FULL_GET'
    if inline is None:
        raw, reference = _read_remote(s3, request, request_id, reference)
        inline = _load_json(raw)
        reconciliation = 'REQUEST_BOUND_REMOTE_RECOVERY'
    else:
        if not isinstance(raw_text, str):
            raise ValueError('APPLICATION_COMPLETION_ORIGINAL_SERIALIZATION_MISSING')
        raw = raw_text.encode('utf-8')
        if len(raw) > MAX_COMPLETION_BYTES:
            raise ValueError('APPLICATION_COMPLETION_SIZE_LIMIT')
        if _load_json(raw) != inline:
            raise ValueError('APPLICATION_COMPLETION_INLINE_SERIALIZATION_CONFLICT')
    reference = _check_reference(reference, request, request_id)
    if len(raw) != reference['bytes'] or hashlib.sha256(raw).hexdigest() != reference['sha256']:
        raise ValueError('APPLICATION_COMPLETION_ORIGINAL_BYTES_CONFLICT')
    controlled_fault_quarantine = False
    try:
        complete = validate_completion(inline, request, observation)
    except ValueError as error:
        if str(error) != 'APPLICATION_COMPLETION_OBSERVATION_ALL_IDENTITIES' or not _is_controlled_reference_identity_fault(request, observation):
            raise
        # Keep the public validator strict; validate all other bindings on a copy.
        other_bindings = copy.deepcopy(observation)
        other_bindings.pop('identities', None)
        complete = validate_completion(inline, request, other_bindings)
        controlled_fault_quarantine = True
    if complete['request_id'] != request_id:
        raise ValueError('APPLICATION_COMPLETION_REQUEST_ID_CONFLICT')
    original_path = atomic_create(base / 'application-completion.original.json', raw)
    if publication.get('status') == 'FAILED' and reference.get('etag') is None and reference.get('version_id') is None and 'version_state' not in reference:
        # Never rerun the query to repair observer persistence. A lost PUT ACK is
        # settled by full GET, including when conditional creation returns412.
        try:
            s3.put_object(Bucket=reference['bucket'], Key=reference['key'], Body=raw,
                ContentLength=len(raw), IfNoneMatch='*', Metadata={'sha256':reference['sha256']},
                ChecksumSHA256=base64.b64encode(bytes.fromhex(reference['sha256'])).decode())
        except Exception:
            pass  # The following independent full GET must prove exact bytes.
        reconciliation = 'CONTROLLER_RECONCILED_EXACT_ORIGINAL_WORKER_BYTES'
    mirrored = mirror(root, base, s3, config['aws']['bucket'], reference)
    remote_bytes = (root / mirrored['path']).read_bytes()
    if remote_bytes != raw:
        raise ValueError('APPLICATION_COMPLETION_REMOTE_INLINE_CONFLICT')
    if controlled_fault_quarantine:
        audit = {'contract': CONTRACT, 'measurement_complete': False,
            'remote_archive_complete': True, 'model_partition_complete': False,
            'errors': ['EXPECTED_CONTROLLED_REFERENCE_IDENTITY_MISMATCH'],
            'identity_mismatch': {
                'request_expected_identities': copy.deepcopy(request['expected_identities']),
                'observation_actual_identities': copy.deepcopy(observation.get('identities')),
                'observation_original_identities': copy.deepcopy(observation.get('original_identities')),
                'completion_identities': copy.deepcopy(complete.get('identities'))},
            'source': 'REQUEST_BOUND_COMPLETION_ARCHIVED_WITH_INVALID_FAULT_OBSERVATION'}
        record = {'classification':'EXPECTED_CONTROLLED_REFERENCE_IDENTITY_MISMATCH', 'benchmark_eligible':False,
            'request_expected_identities':copy.deepcopy(request['expected_identities']),
            'observation_actual_identities':copy.deepcopy(observation.get('identities')),
            'observation_original_identities':copy.deepcopy(observation.get('original_identities')),
            'completion_identities':copy.deepcopy(complete.get('identities')),
            'completion_reference':copy.deepcopy(reference),
            'completion_provenance':{'reconciliation':reconciliation,'original_worker_bytes':artifact(original_path,root),
                'verified_remote':copy.deepcopy(mirrored),'observer_publication':copy.deepcopy(publication),
                'raw_worker_prefix_unchanged':True}}
        observation['application_timing_audit']=audit
        observation['application_timing_quarantine']=record
        atomic_create_json(base/'application-timing-quarantine.json', {'audit':audit, **record})
        return mirrored
    # A terminal Lambda error can preserve the separately published completion
    # after the prefix checkpoint while losing the original prefix observation.
    # Keep that valid direct timer without inventing a sequential stage map.
    missing_terminal_prefix = (observation.get('controller_terminal_failure') is True
        and not observation.get('stages_ns') and not observation.get('outer_stage_names'))
    derived = None if missing_terminal_prefix else model_partition(observation, complete)
    observation['application_completion'] = complete
    observation['application_completion_provenance'] = {
        'reconciliation': reconciliation, 'original_worker_bytes': artifact(original_path, root),
        'verified_remote': copy.deepcopy(mirrored), 'observer_publication': copy.deepcopy(publication),
        'observer_costs': copy.deepcopy(response.get('application_completion_observer')),
        'raw_worker_prefix_unchanged': True,
    }
    observation['application_timing_audit'] = {
        'contract': CONTRACT, 'measurement_complete': True,
        'remote_archive_complete': True, 'model_partition_complete': derived is not None,
        'errors': [], 'source': 'DIRECT_MONOTONIC_WORKER_FUTURE_COMPLETION',
    }
    if derived is not None:
        observation['model_stages_ns'] = derived
        observation['model_outer_stage_names'] = [n for n in derived if n != 'handler_ns']
        observation['model_target_boundary'] = CONTRACT
    atomic_create_json(base / 'application-timing-join.json', {
        'audit': observation['application_timing_audit'],
        'completion': complete, 'provenance': observation['application_completion_provenance'],
        'model_stages_ns': derived,
    })
    return mirrored
