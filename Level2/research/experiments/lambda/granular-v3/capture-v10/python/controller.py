"""Sequential, bounded Lambda controller with append-before-dispatch recovery."""
from __future__ import annotations
import base64
import contextvars
from concurrent.futures import Future, ThreadPoolExecutor
from collections import Counter
import hashlib
import itertools
import json
import os
import shutil
import stat
import random
import re
from pathlib import Path, PurePosixPath
import time
import threading
import uuid
from actions import append_jsonl, atomic_create, atomic_create_json, digest, json_bytes
from archive import assert_readable, contained, verify_sources, compress_lossless
from qualification import platform_report, qualify
from operations import ControllerTimings, controller_step, timed_call, salvage_attempt_artifacts, derivation_provenance
from budget_policy import shared_allocations

FAULT_CASES = ('checksum_mismatch', 'input_corruption', 'storage_guard', 'trace_cap', 'collector_sink_failure',
               'incorrect_reference', 'missing_object', 'reference_hash_mismatch')
MAX_REFERENCE_JSON_BYTES = 128 * 1024


def calibration_epoch_requested(root, block='calibration', config=None):
    if config is not None and config.get('campaign_id') == 'lambda-granular-v3-capture-r10':
        return False
    return block == 'calibration' and (Path(root) / 'python/calibration_epoch_binding.json').exists()


def calibration_epoch_view(root, config, block, order, records, generation=None):
    if not calibration_epoch_requested(root, block, config):
        return None
    # Admission is separate from both the reviewed historical proof and deployment creation.
    from calibration_epoch_admission import load_admitted_epoch
    return load_admitted_epoch(root, config, order, records, generation=generation)


def scientific_attempt_ids(cohort):
    return cohort.get('scientific_attempt_ids', cohort['current_attempt_ids']) if cohort else None


def build_artifact_path(root, manifest_key, legacy_name):
    """Resolve the active immutable build artifact from the build manifest."""
    root = Path(root).resolve()
    manifest = root / 'evidence/build/manifest.json'
    relative = None
    if manifest.is_file():
        record = json.loads(manifest.read_text())
        relative = record.get(manifest_key)
    if relative is None:
        relative = 'evidence/build/' + legacy_name
    rel = Path(relative)
    if rel.is_absolute() or '..' in rel.parts:
        raise ValueError('BUILD_ARTIFACT_PATH_INVALID:' + manifest_key)
    path = root / rel
    if path.is_symlink() or not path.resolve().is_relative_to(root) or not path.is_file():
        raise ValueError('BUILD_ARTIFACT_MISSING_OR_ESCAPES_ROOT:' + manifest_key)
    return path


def read_reference_json(path, byte_cap=MAX_REFERENCE_JSON_BYTES):
    """Read one correctness reference once, with a frozen request-size bound."""
    path = Path(path)
    if type(byte_cap) is not int or byte_cap <= 0:
        raise ValueError('REFERENCE_BYTE_CAP_INVALID')
    if path.stat().st_size > byte_cap:
        raise ValueError('REFERENCE_TOO_LARGE: reference file exceeds frozen byte cap')
    raw = path.read_bytes()
    if len(raw) > byte_cap:
        raise ValueError('REFERENCE_TOO_LARGE: reference file grew beyond frozen byte cap')
    text = raw.decode('utf-8')
    return json.loads(text), text, hashlib.sha256(raw).hexdigest()


def load_original_plan_snapshot(root, preinvoke):
    """Read the original catalog and snapshot without substituting worker observations."""
    source = preinvoke.get('catalog_source')
    if not source:
        return preinvoke
    catalog_path = contained(root, source['path'])
    if digest(catalog_path) != source['sha256']:
        raise ValueError('ORIGINAL_CATALOG_BYTES_CHANGED_BEFORE_PLAN_DIAGNOSTIC')
    entry = json.loads(catalog_path.read_text())['cells'][source['cell_id']]
    snapshot = entry.get('snapshot')
    if not isinstance(snapshot, dict):
        raise ValueError('ORIGINAL_PLAN_SNAPSHOT_MISSING')
    if 'path' in snapshot:
        snapshot_path = contained(root, snapshot['path'])
        if not snapshot.get('sha256') or digest(snapshot_path) != snapshot['sha256']:
            raise ValueError('ORIGINAL_PLAN_SNAPSHOT_BYTES_CHANGED_BEFORE_DIAGNOSTIC')
        snapshot = json.loads(snapshot_path.read_text())
    if not isinstance(snapshot, dict):
        raise ValueError('ORIGINAL_PLAN_SNAPSHOT_INVALID')
    return snapshot


def annotate_plan_parity(observation, preinvoke, comparison, path, sha256):
    """Keep hash-only evidence separate from the verified model-input contract."""
    from plan_diff import parity_evidence, qualified_plan_parity
    predicted=preinvoke.get('plan_fingerprint')
    postplan=observation.get('feature_snapshots',{}).get('postplan',{})
    actual=postplan.get('plan_fingerprint')
    if not actual and postplan.get('canonicalization_version') and postplan.get('plan_sha256'):
        actual={'version':postplan['canonicalization_version'],'sha256':postplan['plan_sha256']}
    observation['plan_fingerprint_parity_status']='MATCH' if predicted and predicted==actual else 'MISMATCH' if predicted and actual else 'NOT_CHECKED'
    observation['plan_comparison']={'path':path,'sha256':sha256,'status':comparison['status'],
        'parity_evidence':parity_evidence(comparison),'prediction_inputs_replaced':False}
    observation['plan_parity_status']=comparison['status']
    if observation['plan_parity_status']=='MATCH' and not qualified_plan_parity(observation):
        observation['plan_parity_status']='UNAVAILABLE'


def cells(config, block, workloads=None):
    matrix = config['matrix']
    main = [dict(query=q, scale_factor=s, memory_mb=m, target_partitions=n)
            for q, s, m, n in itertools.product(matrix['queries'], matrix['scale_factors'], matrix['memory_mb'], matrix['target_partitions'])]
    if block == 'readiness':
        result = [x for x in main if x['memory_mb'] == 10240]
    elif block == 'stress':
        result = [x for x in main if x['memory_mb'] == 1769 and x['scale_factor'] in (1, 10) and x['query'] in ('Q1', 'Q6', 'Q9', 'Q18')]
    elif block == 'calibration':
        result = [x for x in main if x['query'] in ('Q6', 'Q3', 'Q9') and x['target_partitions'] == 1]
    elif block == 'overhead':
        # Treatment order is randomized independently for each matched cell.
        result = [dict(x, treatment=t) for x in main for t in ('off', 'on')]
    elif block == 'auxiliary':
        if workloads is None:
            raise ValueError('AUXILIARY_CATALOG_REQUIRED')
        result = [dict(x, query=x['template_id'], auxiliary_kind='operator') for x in workloads['operator_cells']]
        result += [dict(x, query=x['cell_id'], auxiliary_kind='output') for x in workloads['output_cells']]
    elif block == 'faults':
        result = [dict(query='Q6', scale_factor=1, memory_mb=10240, target_partitions=n,
                       fault_case=case, cell_id=f'FAULT-{case}-n{n}') for case in FAULT_CASES for n in (1, 2)]
    elif block in ('discovery', 'confirmation', 'reserve'):
        result = main
    else:
        raise ValueError('UNKNOWN_BLOCK')
    for row in result:
        row.setdefault('cell_id', f"{row['query']}-sf{row['scale_factor']}-m{row['memory_mb']}-n{row['target_partitions']}")
        if 'treatment' in row:
            row['base_cell_id'] = row['cell_id']
            row['cell_id'] += '-' + row['treatment']
    random.Random(config['blocks'][block]['seed']).shuffle(result)
    if len(result) != config['blocks'][block]['cells'] or len({r['cell_id'] for r in result}) != len(result):
        raise ValueError('MATRIX_COUNT_OR_ID_MISMATCH')
    return result


def ledger_path(root, block):
    return Path(root) / ('evidence/sealed-reserve' if block == 'reserve' else 'evidence/raw') / (block + '.jsonl')


def read_records(path):
    if not Path(path).exists():
        return []
    rows = []
    with Path(path).open() as stream:
        for line_number, line in enumerate(stream, 1):
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise ValueError(f'LEDGER_TORN_RECORD:{path}:{line_number}; preserve and reconcile, never silently truncate') from error
    return rows


class CellState:
    """Pending dispatches block progress. Every dispatch, including failure, consumes cap."""
    def __init__(self, definition, records=(), eligible_attempt_ids=None, cell_id=None):
        records = list(records)
        self.definition = dict(definition)
        overrides = self.definition.pop('approved_cell_caps', {})
        if cell_id is None:
            identities = {row.get('cell_id') for row in records}
            if len(identities) == 1:
                cell_id = next(iter(identities))
        if cell_id in overrides:
            self.definition['cap'] = overrides[cell_id]
        self.dispatches = {}; self.outcomes = {}; self.process_id = None
        self.conditioned = 0; self.retained = 0
        self.eligible_attempt_ids = eligible_attempt_ids
        for row in records:
            self.consume(row)

    def consume(self, row):
        kind, identity = row['record_type'], row['attempt_id']
        if kind == 'DISPATCH':
            if identity in self.dispatches:
                raise ValueError('DUPLICATE_DISPATCH')
            self.dispatches[identity] = row
        elif kind in ('OUTCOME', 'RESOLUTION'):
            if identity not in self.dispatches or identity in self.outcomes:
                raise ValueError('ORPHAN_OR_DUPLICATE_OUTCOME')
            self.outcomes[identity] = row
            observation = row.get('observation', {})
            process = observation.get('process_uuid', observation.get('lifecycle', {}).get('process_uuid') if isinstance(observation.get('lifecycle'), dict) else None)
            ok = (row.get('qualification', {}).get('benchmark_eligible') is True
                  and (self.eligible_attempt_ids is None or identity in self.eligible_attempt_ids))
            lifecycle = observation.get('lifecycle')
            classification = lifecycle.get('classification') if isinstance(lifecycle, dict) else lifecycle
            if process != self.process_id or not ok or classification in ('cold', 'reset', 'unknown'):
                self.conditioned = 0
            self.process_id = process
            if ok:
                if row.get('cohort') == 'retained':
                    if self.conditioned < self.definition['conditioning'] or not process:
                        raise ValueError('INVALID_RETAINED_COHORT')
                    self.retained += 1
                elif row.get('cohort') == 'conditioning':
                    self.conditioned += 1
                elif row.get('cohort') == 'readiness' and self.definition['conditioning'] == 0:
                    self.retained += 1

    @property
    def pending(self):
        return sorted(set(self.dispatches) - set(self.outcomes))

    @property
    def complete(self):
        return self.retained >= self.definition['retained']

    def can_dispatch(self):
        if self.pending:
            raise RuntimeError('UNRESOLVED_INVOCATION:' + ','.join(self.pending))
        return not self.complete and len(self.dispatches) < self.definition['cap']

    def cohort(self, observation, eligible):
        if not eligible:
            return 'excluded'
        if self.definition['conditioning'] == 0:
            return 'readiness'
        process = observation.get('process_uuid', observation.get('lifecycle', {}).get('process_uuid') if isinstance(observation.get('lifecycle'), dict) else None)
        # Unknown process identity cannot establish the conditioned-warm cohort.
        if not process:
            return 'lifecycle_unknown'
        lifecycle = observation.get('lifecycle')
        lifecycle_class = lifecycle.get('classification') if isinstance(lifecycle, dict) else lifecycle
        if lifecycle_class in ('cold', 'reset', 'unknown') or process != self.process_id:
            return 'conditioning'
        return 'conditioning' if self.conditioned < self.definition['conditioning'] else 'retained'


def _output_role_bindings_for_cohort(root, config, order, generation, main_index):
    """Load separate output bindings for ledger/report callers after qualification."""
    path = Path(root) / 'evidence/qualification/output-only-deployment-v2/output-role.json'
    if path.is_symlink():
        raise ValueError('OUTPUT_ROLE_MANIFEST_SYMLINK')
    workloads_path = Path(root) / 'config/workloads.json'
    if not workloads_path.is_file():
        return None
    workloads = json.loads(workloads_path.read_text())
    from worker_roles import load_output_role, select_worker_role
    from auxiliary_roles import load_auxiliary_roles, role_bindings_for_order
    main_identity = {'source_freeze_sha256': generation.source_freeze_sha256,
                     'build_manifest_sha256': generation.build_manifest_sha256,
                     'worker_package_sha256': generation.worker_package_sha256,
                     'telemetry_layer_sha256': generation.telemetry_layer_sha256,
                     'telemetry_layer_arn': (main_index.get('telemetry_layer') or {}).get('arn')}
    main_by_memory = {row['memory_mb']: row for row in main_index['functions']}
    output, t_role = load_auxiliary_roles(root, config, workloads, main_identity, main_by_memory, load_output_role, select_worker_role)
    return role_bindings_for_order(order, workloads, main_by_memory, output, t_role, select_worker_role)


def _cohort_from_validated_calibration_epoch(epoch):
    """Pure projection of the operation-local validated view; no I/O or admission."""
    return {'identity': epoch.runtime_identity,
            'current_attempt_ids': epoch.current_ids,
            'scientific_attempt_ids': epoch.scientific_attempt_ids(),
            'historical_attempt_ids': sorted(set(epoch.charged) - epoch.current_ids),
            'restart_review_sha256': epoch.manifest_sha256,
            'calibration_epoch_manifest_sha256': epoch.manifest_sha256,
            'controller_generation_bridge': None}


def deployment_generation_cohort(root, config, block, order, records, require_restart_review=False,
                                generation_override=None, generation_bridge=None,
                                role_bindings=None, readiness_context=None):
    """Return current-generation outcomes only after an explicit immutable-prefix review.

    Dispatches remain in the state object and continue to count against every cap.
    This only prevents a prior deployment's successful outcomes from satisfying a
    current deployment cohort, and prevents its failures from being misattributed
    to the current binary. Reserve is deliberately opaque and never inspected.
    """
    if block == 'reserve':
        return None
    epoch = calibration_epoch_view(root, config, block, order, records, generation_override)
    if epoch is not None:
        return _cohort_from_validated_calibration_epoch(epoch)
    root = Path(root)
    manifest_path = root / 'evidence/build/manifest.json'
    if not manifest_path.is_file():
        # Small isolated unit fixtures without a build retain legacy behavior.
        return None
    from deployment_generation import load_generation_index
    worker = build_artifact_path(root, 'worker_package_path', 'worker.zip')
    layer = None if platform_capture_mode(config) in ('cloudwatch_only', 'telemetry_api_internal') else build_artifact_path(
        root, 'telemetry_layer_path', 'telemetry-layer.zip')
    if generation_override is None:
        generation, generation_bridge = resolve_operation_generation(root, config, worker, layer, purpose=block)
    else:
        generation = generation_override
    if (block == 'readiness' and require_restart_review and generation_override is None
            and generation_bridge and generation_bridge.get('combined_allocation_successor') is True):
        from allocation_runtime_continuity import replay_completed_readiness
        return replay_completed_readiness(root, config, order, records, generation_bridge)
    index = load_generation_index(generation, config)
    if role_bindings is None and block == 'auxiliary':
        role_bindings = _output_role_bindings_for_cohort(root, config, order, generation, index)
    by_memory = {row['memory_mb']: row for row in index['functions']}
    cell_memory = {row['cell_id']: row['memory_mb'] for row in order}
    dispatches = {row['attempt_id']: row for row in records if row['record_type'] == 'DISPATCH'}
    outcomes = {row['attempt_id']: row for row in records if row['record_type'] in ('OUTCOME', 'RESOLUTION')}

    def expected_identity_for_cell(cell_id, memory):
        role_binding = (role_bindings or {}).get(cell_id)
        if role_binding is not None:
            if isinstance(role_binding, dict) and role_binding.get('role') == 'pending':
                return None
            if not isinstance(role_binding, dict) or role_binding.get('role') not in ('output', 'auxiliary_t'):
                raise ValueError('DEPLOYMENT_GENERATION_ROLE_BINDING_INVALID')
            row = role_binding.get('deployment')
            if not isinstance(row, dict) or row.get('memory_mb') != memory:
                raise ValueError('DEPLOYMENT_GENERATION_ROLE_BINDING_INVALID')
            return {'function_name': row.get('function_name'), 'version': row.get('version'),
                    'package_sha256': row.get('package_sha256'), 'role': role_binding['role'],
                    'role_manifest_sha256': role_binding.get('role_manifest_sha256')}
        current = by_memory.get(memory)
        if not isinstance(current, dict):
            return None
        return {'function_name': current.get('function_name'), 'version': current.get('version'),
                'package_sha256': current.get('package_sha256')}

    def is_current(attempt_id):
        dispatch = dispatches.get(attempt_id)
        if not dispatch:
            return False
        cell_id = dispatch.get('cell_id')
        memory = cell_memory.get(cell_id)
        observed = dispatch.get('deployment_identity')
        expected_dispatch = expected_identity_for_cell(cell_id, memory)
        if expected_dispatch is None or not isinstance(observed, dict):
            return False
        return observed == expected_dispatch

    current_ids = {attempt_id for attempt_id in outcomes if is_current(attempt_id)}
    historical_ids = sorted(set(outcomes) - current_ids)
    identity = {
        'source_freeze_sha256': generation.source_freeze_sha256,
        'build_manifest_sha256': generation.build_manifest_sha256,
        'worker_package_sha256': generation.worker_package_sha256,
        'telemetry_layer_sha256': generation.telemetry_layer_sha256,
        'function_prefix': generation.function_prefix,
    }
    if role_bindings:
        identity['role_generations'] = {}
        for role in sorted({row['role'] for row in role_bindings.values()}):
            members = {key: row for key, row in role_bindings.items() if row['role'] == role}
            manifests = {row.get('role_manifest_sha256') for row in members.values()}
            if role not in ('output', 'auxiliary_t') or len(manifests) != 1 or not next(iter(manifests)):
                raise ValueError('DEPLOYMENT_GENERATION_ROLE_BINDING_SET_INVALID')
            identity['role_generations'][role] = {'status': 'QUALIFIED',
                'role_manifest_sha256': next(iter(manifests)), ('output_cells' if role == 'output' else 'operator_cells'): sorted(members),
                'package_sha256s': sorted({row['deployment']['package_sha256'] for row in members.values()})}
    bridge_provenance = generation_bridge
    receipt_path = root / 'evidence/reviews/deployment-generation-restarts' / (block + '.json')
    native_restart_sha = None
    if block == 'readiness' and config.get('campaign_id') == 'lambda-granular-v3-capture-r10':
        from readiness_budget_epoch_admission import (NATIVE_EPOCH_ACTIVATION_REL,
            NATIVE_EPOCH_RESTART_REVIEW_REL, prepare_readiness_context, _check_locked_context)
        selector = root / NATIVE_EPOCH_ACTIVATION_REL
        if readiness_context is not None or selector.exists() or selector.is_symlink():
            selected = [row for row in index['functions'] if row.get('memory_mb') == 10240]
            if len(selected) != 1:
                raise ValueError('READINESS_NATIVE_EPOCH_FIRST_DEPLOYMENT_REQUIRED')
            if readiness_context is None:
                readiness_context = prepare_readiness_context(root, config, generation, index, selected[0])
            _check_locked_context(root, readiness_context, generation, index, selected[0])
            if readiness_context.native_epoch_binding is not None:
                if readiness_context.restart_review_path != NATIVE_EPOCH_RESTART_REVIEW_REL:
                    raise ValueError('READINESS_NATIVE_EPOCH_RESTART_PATH_MISMATCH')
                receipt_path = root / readiness_context.restart_review_path
                native_restart_sha = readiness_context.restart_review_sha256
            elif selector.exists() or selector.is_symlink():
                raise ValueError('READINESS_NATIVE_EPOCH_VALIDATED_BINDING_REQUIRED')
    receipt_sha = None
    if historical_ids or receipt_path.exists():
        if receipt_path.is_symlink() or not receipt_path.is_file():
            if historical_ids and require_restart_review:
                raise RuntimeError('DEPLOYMENT_GENERATION_RESTART_REVIEW_REQUIRED:' + block)
            return {'identity': identity, 'current_attempt_ids': current_ids,
                    'controller_generation_bridge': bridge_provenance,
                    'restart_review_sha256': None, 'historical_attempt_ids': historical_ids}
        receipt_sha = digest(receipt_path)
        if native_restart_sha is not None and receipt_sha != native_restart_sha:
            raise ValueError('READINESS_NATIVE_EPOCH_RESTART_BYTES_CHANGED')
        review = json.loads(receipt_path.read_text())
        ledger = ledger_path(root, block)
        raw = ledger.read_bytes() if ledger.is_file() else b''
        prefix_bytes = review.get('baseline_ledger_prefix_bytes')
        if (review.get('schema_version') != 1
                or review.get('status') != 'ENGINEERING_REVIEWED_RESTART_APPROVED'
                or review.get('decision') != 'CONTINUE_WITH_CURRENT_DEPLOYMENT_GENERATION'
                or review.get('block') != block
                or review.get('current_generation') != identity
                or not isinstance(review.get('reviewed_by'), str) or not review['reviewed_by'].strip()
                or not isinstance(review.get('reviewed_utc'), str) or not review['reviewed_utc'].strip()
                or not isinstance(review.get('rationale'), str) or not review['rationale'].strip()
                or isinstance(prefix_bytes, bool) or not isinstance(prefix_bytes, int)
                or prefix_bytes <= 0 or prefix_bytes > len(raw)
                or raw[prefix_bytes - 1:prefix_bytes] != b'\n'
                or hashlib.sha256(raw[:prefix_bytes]).hexdigest() != review.get('baseline_ledger_prefix_sha256')):
            raise RuntimeError('DEPLOYMENT_GENERATION_RESTART_REVIEW_INVALID:' + block)

        prefix_rows = []
        prefix_hashes = {}
        for line in raw[:prefix_bytes].splitlines(keepends=True):
            if not line.endswith(b'\n'):
                raise RuntimeError('DEPLOYMENT_GENERATION_RESTART_PREFIX_TORN:' + block)
            row = json.loads(line)
            prefix_rows.append(row)
            if row.get('record_type') in ('DISPATCH', 'OUTCOME', 'RESOLUTION'):
                prefix_hashes[(row['record_type'], row.get('attempt_id'))] = hashlib.sha256(line).hexdigest()
        prefix_dispatches = {row['attempt_id']: row for row in prefix_rows if row.get('record_type') == 'DISPATCH'}
        prefix_outcomes = {row['attempt_id']: row for row in prefix_rows if row.get('record_type') in ('OUTCOME', 'RESOLUTION')}
        reviewed = []
        for attempt_id, outcome in prefix_outcomes.items():
            dispatch = prefix_dispatches.get(attempt_id)
            if dispatch is None:
                raise RuntimeError('DEPLOYMENT_GENERATION_RESTART_PREFIX_ORPHAN:' + block)
            memory = cell_memory.get(dispatch.get('cell_id'))
            expected_dispatch = expected_identity_for_cell(dispatch.get('cell_id'), memory)
            if dispatch.get('deployment_identity') != expected_dispatch:
                reviewed.append({
                    'attempt_id': attempt_id,
                    'dispatch_line_sha256': prefix_hashes[('DISPATCH', attempt_id)],
                    'outcome_line_sha256': prefix_hashes[(outcome['record_type'], attempt_id)],
                    'record_type': outcome['record_type'],
                    'prior_deployment_identity': dispatch.get('deployment_identity'),
                })
        if reviewed != review.get('reviewed_historical_attempts'):
            raise RuntimeError('DEPLOYMENT_GENERATION_RESTART_REVIEWED_ATTEMPTS_MISMATCH:' + block)

        # The baseline is immutable; any later append must belong to this exact
        # generation. Current failures are still hard stops below.
        suffix_records = read_records_from_bytes(raw[prefix_bytes:])
        suffix_dispatches = {row['attempt_id']: row for row in suffix_records if row.get('record_type') == 'DISPATCH'}
        suffix_outcomes = {row['attempt_id']: row for row in suffix_records if row.get('record_type') in ('OUTCOME', 'RESOLUTION')}
        for attempt_id in suffix_outcomes:
            if not is_current(attempt_id):
                raise RuntimeError('DEPLOYMENT_GENERATION_RESTART_UNREVIEWED_SUFFIX:' + block)
        for attempt_id, dispatch in suffix_dispatches.items():
            if attempt_id not in suffix_outcomes:
                continue  # Pending records are retained and block dispatch below.
            if not is_current(attempt_id):
                raise RuntimeError('DEPLOYMENT_GENERATION_RESTART_UNREVIEWED_SUFFIX:' + block)
        if set(historical_ids) != {row['attempt_id'] for row in reviewed}:
            raise RuntimeError('DEPLOYMENT_GENERATION_RESTART_HISTORY_CHANGED:' + block)
    elif historical_ids and require_restart_review:
        raise RuntimeError('DEPLOYMENT_GENERATION_RESTART_REVIEW_REQUIRED:' + block)
    return {'identity': identity, 'current_attempt_ids': current_ids,
            'controller_generation_bridge': bridge_provenance,
            'restart_review_sha256': receipt_sha, 'historical_attempt_ids': historical_ids}


def read_records_from_bytes(data):
    """Parse a complete append-only JSONL suffix without discarding torn bytes."""
    if data and not data.endswith(b'\n'):
        raise ValueError('LEDGER_TORN_RECORD:append after reviewed generation prefix')
    result = []
    for number, line in enumerate(data.splitlines(), 1):
        try:
            result.append(json.loads(line))
        except json.JSONDecodeError as error:
            raise ValueError(f'LEDGER_TORN_RECORD:append suffix:{number}') from error
    return result


def block_ledger_binding(root, config, block):
    """Bind a terminal full-grid decision to exact ledger and order bytes."""
    root = Path(root)
    if block not in config['blocks']:
        raise ValueError('UNKNOWN_BLOCK')
    order_path = root / 'evidence/orders' / (block + '.json')
    order = json.loads(order_path.read_text())
    control = config['blocks'][block]
    expected = {cell['cell_id'] for cell in order}
    if len(order) != control['cells'] or len(expected) != len(order):
        raise ValueError('PLATFORM_BLOCK_ORDER_COVERAGE_MISMATCH')
    path = ledger_path(root, block)
    before = digest(path) if path.exists() else None
    records = read_records(path)
    after = digest(path) if path.exists() else None
    if before != after:
        raise ValueError('PLATFORM_LEDGER_CHANGED_DURING_SNAPSHOT')
    if any(row.get('cell_id') not in expected for row in records):
        raise ValueError('PLATFORM_LEDGER_UNKNOWN_CELL')
    cohort = deployment_generation_cohort(root, config, block, order, records, require_restart_review=True)
    current_ids = cohort['current_attempt_ids'] if cohort else None
    states = {cell: CellState(control, [r for r in records if r['cell_id'] == cell], current_ids, cell_id=cell)
              for cell in expected}
    if any(len(state.dispatches) > state.definition['cap'] for state in states.values()):
        raise ValueError('PLATFORM_LEDGER_ATTEMPT_CAP_EXCEEDED')
    epoch = calibration_epoch_view(root, config, block, order, records)
    from q18_unavailable import approved_unavailable
    unavailable_controls = approved_unavailable(root, config, block, records)
    terminal = all(not state.pending and (cid in unavailable_controls or (epoch.complete(cid) if epoch is not None else state.complete) or len(state.dispatches) >= state.definition['cap'])
                   for cid, state in states.items())
    binding = {'block': block, 'ledger_path': str(path.relative_to(root)), 'ledger_sha256': before,
            'order_path': str(order_path.relative_to(root)), 'order_sha256': digest(order_path),
            'terminal_full_block': terminal}
    if unavailable_controls:
        binding['reviewed_unavailable_controls'] = unavailable_controls
    if epoch is not None:
        binding['calibration_epoch'] = {'manifest_sha256': epoch.manifest_sha256, 'carried_cell_ids': sorted(epoch.carried)}
    if cohort:
        binding['deployment_cohort'] = cohort['identity']
        binding['restart_review_sha256'] = cohort['restart_review_sha256']
    return binding


def session_clients(config):
    import boto3
    from botocore.config import Config
    aws = config['aws']; controls = config['controls']
    session = boto3.Session(profile_name=aws['profile'], region_name=aws['region'])
    identity = session.client('sts').get_caller_identity()
    if identity['Account'] != aws['account']:
        raise ValueError('AWS_ACCOUNT_MISMATCH')
    invoke = session.client('lambda', config=Config(connect_timeout=controls['controller_connect_timeout_seconds'],
        read_timeout=controls['controller_read_timeout_seconds'], retries={'total_max_attempts': 1}))
    # This host cannot resolve the bucket-specific virtual-host DNS name. The
    # regional path-style endpoint is verified reachable, so use it consistently
    # for archive registration, rehydration, and input checks from this controller.
    s3 = session.client('s3', config=Config(
        retries={'total_max_attempts': controls['s3_max_attempts'], 'mode': 'standard'},
        s3={'addressing_style': 'path'}))
    return session, invoke, s3, identity


ARCHIVE_AUDITOR_POLICY_PATH = 'python/archive_auditor_binding.json'
ARCHIVE_AUDITOR_SESSION_LEDGER = 'evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/analysis-ledger.jsonl'
ARCHIVE_AUDITOR_JOB_LEDGER = 'evidence/qualification/in-region-archive-auditor/job-budget.jsonl'
ARCHIVE_AUDITOR_JOB_REGISTRY = 'evidence/qualification/in-region-archive-auditor/job-registry.jsonl'
ARCHIVE_AUDITOR_JOB_STATUS = 'evidence/qualification/in-region-archive-auditor/job-status.jsonl'
GLOBAL_DISPATCH_CEILING = 15584
ARCHIVE_AUDITOR_SESSION_CEILING = 1536
ARCHIVE_AUDITOR_JOB_CEILING = 46752


def load_archive_auditor_policy(root):
    """Load the frozen Python sidecar; raw campaign/Rust configuration is not extended."""
    root = Path(root).resolve()
    path = root / ARCHIVE_AUDITOR_POLICY_PATH
    if not path.exists():
        return None
    if path.is_symlink() or not path.is_file():
        raise ValueError('ARCHIVE_AUDITOR_POLICY_MISSING_OR_SYMLINK')
    from archive import verify_sources
    verify_sources(root)
    policy = json.loads(path.read_text())
    if not isinstance(policy, dict) or policy.get('schema_version') != 1:
        raise ValueError('ARCHIVE_AUDITOR_POLICY_SCHEMA_INVALID')
    if policy.get('status') == 'STAGE_ONLY':
        return None
    if policy.get('status') != 'REVIEWED_ENABLED':
        raise ValueError('ARCHIVE_AUDITOR_POLICY_STATUS_INVALID')
    if policy.get('limits') != {
            'combined_dispatch_ceiling': GLOBAL_DISPATCH_CEILING,
            'session_invocation_ceiling': ARCHIVE_AUDITOR_SESSION_CEILING,
            'job_assignment_ceiling': ARCHIVE_AUDITOR_JOB_CEILING,
            'jobs_per_session': 64}:
        raise ValueError('ARCHIVE_AUDITOR_POLICY_LIMITS_MISMATCH')
    if (policy.get('session_ledger_path') != ARCHIVE_AUDITOR_SESSION_LEDGER
            or policy.get('job_ledger_path') != ARCHIVE_AUDITOR_JOB_LEDGER
            or policy.get('job_registry_path') != ARCHIVE_AUDITOR_JOB_REGISTRY
            or policy.get('job_status_path') != ARCHIVE_AUDITOR_JOB_STATUS):
        raise ValueError('ARCHIVE_AUDITOR_POLICY_LEDGER_PATH_MISMATCH')
    if not isinstance(policy.get('binding'), dict) or not isinstance(policy.get('compatibility'), dict):
        raise ValueError('ARCHIVE_AUDITOR_POLICY_BINDING_OR_COMPATIBILITY_MISSING')
    if type(policy.get('reserve_integrity_only_enabled')) is not bool:
        raise ValueError('ARCHIVE_AUDITOR_RESERVE_POLICY_FLAG_MISSING')
    return policy


def _verify_source_map_refs(root, source_map, refs, label):
    root = Path(root).resolve()
    if not isinstance(source_map, dict) or not isinstance(refs, dict) or set(refs) != set(source_map):
        raise ValueError('ARCHIVE_AUDITOR_' + label + '_SOURCE_REFS_INVALID')
    for source_name, expected_sha in source_map.items():
        ref = refs.get(source_name)
        if not isinstance(ref, dict) or ref.get('sha256') != expected_sha:
            raise ValueError('ARCHIVE_AUDITOR_' + label + '_SOURCE_REF_PIN_MISMATCH')
        path = Path(ref.get('path', ''))
        if not path.is_absolute():
            path = root / path
        try:
            relative = path.relative_to(root)
        except ValueError:
            raise ValueError('ARCHIVE_AUDITOR_' + label + '_SOURCE_REF_ESCAPES_ROOT') from None
        if '..' in relative.parts:
            raise ValueError('ARCHIVE_AUDITOR_' + label + '_SOURCE_REF_ESCAPES_ROOT')
        current = root
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                raise ValueError('ARCHIVE_AUDITOR_' + label + '_SOURCE_REF_SYMLINK')
        if not path.is_file() or digest(path) != expected_sha:
            raise ValueError('ARCHIVE_AUDITOR_' + label + '_SOURCE_REF_BYTES_MISMATCH')


def _source_map_from_freeze(root, freeze_path, *, previous):
    """Derive and rehash the complete frozen source map, not a caller-selected subset."""
    from archive import contained
    root = Path(root).resolve()
    freeze_path = contained(root, freeze_path)
    try:
        document = json.loads(freeze_path.read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError('ARCHIVE_AUDITOR_SOURCE_FREEZE_INVALID') from None
    artifacts = document.get('artifacts') if isinstance(document, dict) else None
    if not isinstance(artifacts, list):
        raise ValueError('ARCHIVE_AUDITOR_SOURCE_FREEZE_ARTIFACTS_INVALID')
    source_map = {}; refs = {}; policy_seen = False
    for item in artifacts:
        if not isinstance(item, dict) or not isinstance(item.get('path'), str):
            raise ValueError('ARCHIVE_AUDITOR_SOURCE_FREEZE_ARTIFACT_INVALID')
        name = item['path']; expected = item.get('sha256')
        if not isinstance(expected, str) or len(expected) != 64:
            raise ValueError('ARCHIVE_AUDITOR_SOURCE_FREEZE_HASH_INVALID')
        if name == ARCHIVE_AUDITOR_POLICY_PATH:
            if previous:
                policy_seen = True
            else:
                policy_seen = item
            continue
        if name in source_map:
            raise ValueError('ARCHIVE_AUDITOR_SOURCE_FREEZE_DUPLICATE_PATH')
        if previous:
            archived = item.get('archived_path')
            if not isinstance(archived, str):
                raise ValueError('ARCHIVE_AUDITOR_PREVIOUS_SOURCE_ARCHIVE_REFERENCE_MISSING')
            source_path = contained(root, archived)
        else:
            source_path = contained(root, name)
        if digest(source_path) != expected:
            raise ValueError('ARCHIVE_AUDITOR_FROZEN_PYTHON_SOURCE_BYTES_MISMATCH')
        source_map[name] = expected
        refs[name] = {'path': str(source_path.relative_to(root)), 'sha256': expected}
    if previous and policy_seen:
        raise ValueError('ARCHIVE_AUDITOR_POLICY_SIDECAR_NOT_NEW')
    if not previous:
        policy_path = root / ARCHIVE_AUDITOR_POLICY_PATH
        if not isinstance(policy_seen, dict) or policy_seen.get('sha256') != digest(policy_path):
            raise ValueError('ARCHIVE_AUDITOR_POLICY_SIDECAR_NOT_FROZEN')
    if not source_map:
        raise ValueError('ARCHIVE_AUDITOR_PYTHON_SOURCE_MAP_EMPTY')
    return source_map, refs


def _worker_input_map_from_source_map(root, source_map):
    """Derive build inputs from the complete frozen source map, never the sidecar."""
    from campaign import requires_worker_rebuild
    root = Path(root).resolve()
    return {path: sha for path, sha in source_map.items()
            if requires_worker_rebuild(root, root / path)}


def _assert_generation_identity_matches(label, supplied, generation, build, source_map):
    """Bind sidecar identity claims to actual generation artifacts and frozen config."""
    required_build = ('bootstrap_sha256', 'extension_sha256', 'launcher_sha256',
                      'package_sha256', 'telemetry_layer_sha256')
    if any(not isinstance(build.get(key), str) or len(build[key]) != 64 for key in required_build):
        raise ValueError('ARCHIVE_AUDITOR_' + label + '_BUILD_IDENTITY_FIELDS_MISSING')
    if (build.get('package_sha256') != generation.worker_package_sha256
            or build.get('telemetry_layer_sha256') != generation.telemetry_layer_sha256):
        raise ValueError('ARCHIVE_AUDITOR_' + label + '_BUILD_GENERATION_IDENTITY_MISMATCH')
    if (build.get('source_freeze_sha256') != generation.source_freeze_sha256
            or build.get('architecture') != 'x86_64'):
        raise ValueError('ARCHIVE_AUDITOR_' + label + '_BUILD_SOURCE_OR_ARCH_IDENTITY_MISMATCH')
    if not all(name in source_map for name in ('config/campaign.json', 'config/dataset-manifest.json')):
        raise ValueError('ARCHIVE_AUDITOR_' + label + '_FROZEN_CONFIG_OR_DATA_IDENTITY_MISSING')
    actual = {
        'worker_zip_sha256': generation.worker_package_sha256,
        'bootstrap_sha256': build['bootstrap_sha256'],
        'helper_sha256': build['extension_sha256'],
        'telemetry_layer_sha256': generation.telemetry_layer_sha256,
        'launcher_sha256': build['launcher_sha256'],
        'config_sha256': source_map['config/campaign.json'],
        'data_sha256': source_map['config/dataset-manifest.json'],
    }
    for key, value in actual.items():
        if supplied.get(key) != value:
            raise ValueError('ARCHIVE_AUDITOR_' + label + '_ACTUAL_IDENTITY_MISMATCH:' + key)


def resolve_operation_generation(root, config, worker_package, layer_package=None, *, purpose=None):
    """Current-generation auditor campaigns never reuse an older deployed cohort."""
    if config.get('campaign_id') == 'lambda-granular-v3-capture-r10':
        from runtime99_controller_bridge import runtime99_bridge_authority_selected, resolve_runtime99
        if runtime99_bridge_authority_selected(root):
            return resolve_runtime99(root, config, worker_package, layer_package, purpose=purpose)
        from deployment_generation import resolve_generation
        return resolve_generation(root, config, worker_package, layer_package), None
    return resolve_controller_generation(root, config, worker_package, layer_package, purpose=purpose)


def select_current_generation_auditor_mode(root, config, block):
    """Use the reviewed static selector for this campaign; never fall back to legacy compatibility."""
    if config.get('campaign_id') != 'lambda-granular-v3-capture-r10':
        return None
    from current_generation_archive_auditor import select_audit_mode
    selected = select_audit_mode(Path(root), block)
    if not isinstance(selected, dict) or selected.get('campaign_admission') is not False:
        raise RuntimeError('CURRENT_GENERATION_AUDITOR_SELECTION_INVALID')
    if selected.get('mode') not in ('LOCAL_FULL_GET_BOOTSTRAP', 'REMOTE_SESSION'):
        raise RuntimeError('CURRENT_GENERATION_AUDITOR_MODE_INVALID')
    return selected


def assert_current_generation_auditor_selection(root, config, block, cell, generation,
                                                 deployment_index_sha256, expected):
    """Re-read the selector under the shared dispatch lock before every query dispatch."""
    selected = select_current_generation_auditor_mode(root, config, block)
    if selected is None:
        raise RuntimeError('CURRENT_GENERATION_AUDITOR_SELECTION_MISSING')
    generation_identity = {
        'source_freeze_sha256': generation.source_freeze_sha256,
        'build_manifest_sha256': generation.build_manifest_sha256,
        'worker_package_sha256': generation.worker_package_sha256,
        'telemetry_layer_sha256': generation.telemetry_layer_sha256,
        'function_prefix': generation.function_prefix,
    }
    if (selected.get('current_generation') != generation_identity
            or selected.get('deployment_index_sha256') != deployment_index_sha256
            or selected.get('mode') != expected.get('mode')):
        raise RuntimeError('CURRENT_GENERATION_AUDITOR_SELECTION_CHANGED')
    if selected['mode'] == 'LOCAL_FULL_GET_BOOTSTRAP':
        if (block != 'readiness' or selected.get('cell_id') != cell.get('cell_id')
                or cell.get('treatment') == 'off'
                or type(selected.get('remaining_dispatches_for_cell')) is not int
                or selected['remaining_dispatches_for_cell'] <= 0):
            raise RuntimeError('CURRENT_GENERATION_AUDITOR_BOOTSTRAP_SCOPE_OR_CAP')
    else:
        for key in ('activation_path', 'activation_sha256', 'auditor_binding_sha256'):
            if selected.get(key) != expected.get(key):
                raise RuntimeError('CURRENT_GENERATION_AUDITOR_ACTIVATION_CHANGED')
    return selected


def current_generation_auditor_bootstrap_stop(error):
    code = str(error)
    if code == 'BOOTSTRAP_SEED_COMPLETE_WAIT_FOR_ROOT_ACTIVATION':
        return 'WAITING_FOR_ROOT_AUDITOR_ACTIVATION'
    if code == 'BOOTSTRAP_ATTEMPTS_EXHAUSTED_NO_SEED':
        return 'BOOTSTRAP_ATTEMPTS_EXHAUSTED_NO_SEED'
    return None


def resolve_controller_generation(root, config, worker_package, layer_package=None, *, purpose=None):
    """Use an old deployed generation only through a byte-checked Python-only bridge.

    The returned DeploymentGeneration is the generation that the Lambda functions
    actually run. The bridge record separately retains the current controller
    freeze/build identity; it never relabels the old deployed code as current.
    """
    from deployment_generation import (resolve_generation, DeploymentGeneration,
        generation_index_path, load_generation_index)
    root = Path(root).resolve()
    current = resolve_generation(root, config, worker_package, layer_package)
    if config.get('campaign_id') == 'lambda-granular-v3-capture-r10':
        return current, None
    if calibration_epoch_requested(root, purpose, config):
        from calibration_epoch_runtime import load_context
        runtime_context = load_context(root)
        if runtime_context is not None:
            bridge = runtime_context.verify_current(config)
            return runtime_context.generation(), bridge
        # Pre-create source/intent validation cannot require an already-created function.
        from calibration_epoch_admission import validate_creation_source
        validate_creation_source(root, config, current)
        return current, None
    policy = load_archive_auditor_policy(root)
    if policy is None:
        return current, None
    from archive import contained
    compat = policy['compatibility']
    receipt_path = contained(root, compat.get('receipt_path', ''))
    if digest(receipt_path) != compat.get('receipt_sha256'):
        raise ValueError('ARCHIVE_AUDITOR_COMPATIBILITY_RECEIPT_HASH_MISMATCH')
    receipt = json.loads(receipt_path.read_text())
    previous = compat.get('previous_worker_identity')
    current_identity = dict(compat.get('current_worker_identity') or {})
    current_identity.update({'source_freeze_sha256': current.source_freeze_sha256,
                             'build_manifest_sha256': current.build_manifest_sha256})
    prior = receipt.get('previous_deployment_generation')
    if not isinstance(prior, dict):
        raise ValueError('ARCHIVE_AUDITOR_PREVIOUS_GENERATION_MISSING')
    required = ('source_freeze_sha256', 'build_manifest_sha256', 'worker_package_sha256',
                'telemetry_layer_sha256', 'source_freeze_path', 'build_manifest_path',
                'index_sha256')
    if any(not isinstance(prior.get(key), str) for key in required):
        raise ValueError('ARCHIVE_AUDITOR_PREVIOUS_GENERATION_PINS_MISSING')
    if (prior['source_freeze_sha256'] != receipt.get('previous_source_freeze_sha256')
            or prior['build_manifest_sha256'] != receipt.get('previous_build_manifest_sha256')
            or prior['worker_package_sha256'] != previous.get('worker_zip_sha256')
            or prior['telemetry_layer_sha256'] != previous.get('telemetry_layer_sha256')):
        raise ValueError('ARCHIVE_AUDITOR_PREVIOUS_GENERATION_IDENTITY_MISMATCH')
    old_freeze = contained(root, prior['source_freeze_path'])
    old_build = contained(root, prior['build_manifest_path'])
    if digest(old_freeze) != prior['source_freeze_sha256'] or digest(old_build) != prior['build_manifest_sha256']:
        raise ValueError('ARCHIVE_AUDITOR_PREVIOUS_FREEZE_OR_BUILD_BYTES_MISMATCH')
    current_freeze = root / 'evidence/source/freeze.json'
    if digest(current_freeze) != current.source_freeze_sha256:
        raise ValueError('ARCHIVE_AUDITOR_CURRENT_FREEZE_BYTES_MISMATCH')
    previous_source_paths, previous_source_refs = _source_map_from_freeze(root, old_freeze, previous=True)
    current_source_paths, current_source_refs = _source_map_from_freeze(root, current_freeze, previous=False)
    try:
        prior_build_document = json.loads(old_build.read_text())
        current_build_document = json.loads((root / 'evidence/build/manifest.json').read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError('ARCHIVE_AUDITOR_GENERATION_BUILD_MANIFEST_INVALID') from None
    if (current_build_document.get('source_freeze_sha256') != current.source_freeze_sha256
            or current_build_document.get('package_sha256') != current.worker_package_sha256
            or current_build_document.get('telemetry_layer_sha256') != current.telemetry_layer_sha256):
        raise ValueError('ARCHIVE_AUDITOR_CURRENT_BUILD_CONTENT_IDENTITY_MISMATCH')
    from types import SimpleNamespace
    previous_generation_identity = SimpleNamespace(
        source_freeze_sha256=prior['source_freeze_sha256'],
        build_manifest_sha256=prior['build_manifest_sha256'],
        worker_package_sha256=prior['worker_package_sha256'],
        telemetry_layer_sha256=prior['telemetry_layer_sha256'])
    _assert_generation_identity_matches('PREVIOUS', previous, previous_generation_identity,
                                        prior_build_document, previous_source_paths)
    _assert_generation_identity_matches('CURRENT', current_identity, current,
                                        current_build_document, current_source_paths)
    actual_previous_inputs = _worker_input_map_from_source_map(root, previous_source_paths)
    actual_current_inputs = _worker_input_map_from_source_map(root, current_source_paths)
    if (compat.get('previous_worker_inputs') != actual_previous_inputs
            or compat.get('current_worker_inputs') != actual_current_inputs):
        raise ValueError('ARCHIVE_AUDITOR_WORKER_INPUT_MAP_NOT_DERIVED_FROM_FREEZES')
    from archive_auditor_session import validate_worker_compatibility
    validated = validate_worker_compatibility(receipt, previous=previous,
        current=current_identity,
        worker_inputs_previous=actual_previous_inputs,
        worker_inputs_current=actual_current_inputs,
        source_paths_previous=previous_source_paths,
        source_paths_current=current_source_paths,
        policy_sidecar_path=ARCHIVE_AUDITOR_POLICY_PATH,
        epoch_root=root if (root / 'python/calibration_epoch_binding.json').exists() else None)
    _verify_source_map_refs(root, previous_source_paths, previous_source_refs, 'PREVIOUS')
    _verify_source_map_refs(root, current_source_paths, current_source_refs, 'CURRENT')
    base = config['aws']['function_prefix']
    old_prefix = f"{base}-g{prior['source_freeze_sha256'][:12]}-{prior['build_manifest_sha256'][:8]}"
    if prior.get('function_prefix') != old_prefix:
        raise ValueError('ARCHIVE_AUDITOR_PREVIOUS_FUNCTION_PREFIX_MISMATCH')
    previous_generation_sha = hashlib.sha256(json_bytes({key: prior[key] for key in (
        'source_freeze_sha256', 'build_manifest_sha256', 'worker_package_sha256',
        'telemetry_layer_sha256', 'function_prefix', 'index_sha256')})).hexdigest()
    if receipt.get('previous_generation_sha256') != previous_generation_sha:
        raise ValueError('ARCHIVE_AUDITOR_PREVIOUS_GENERATION_DIGEST_MISMATCH')
    old = DeploymentGeneration(prior['source_freeze_sha256'], prior['build_manifest_sha256'],
        prior['worker_package_sha256'], prior['telemetry_layer_sha256'], old_prefix,
        root / 'evidence/deployment/generations' / prior['source_freeze_sha256'] / prior['build_manifest_sha256'])
    index_path = generation_index_path(old)
    if index_path.is_symlink() or not index_path.is_file() or digest(index_path) != prior['index_sha256']:
        raise ValueError('ARCHIVE_AUDITOR_PREVIOUS_GENERATION_INDEX_MISMATCH')
    load_generation_index(old, config)
    return old, {'status': 'IDENTICAL_NATIVE_RUNTIME_CONTROLLER_ONLY_BRIDGE',
        'controller_source_freeze_sha256': current.source_freeze_sha256,
        'controller_build_manifest_sha256': current.build_manifest_sha256,
        'deployed_source_freeze_sha256': old.source_freeze_sha256,
        'deployed_build_manifest_sha256': old.build_manifest_sha256,
        'deployed_worker_package_sha256': old.worker_package_sha256,
        'deployed_telemetry_layer_sha256': old.telemetry_layer_sha256,
        'compatibility_receipt_path': str(receipt_path.relative_to(root)),
        'compatibility_receipt_sha256': digest(receipt_path),
        'compatibility_validation': validated}


def archive_auditor_block_enabled(policy, block):
    """Treat the reserve flag as capability; each client still gets one block mode."""
    if block == 'reserve':
        return policy.get('reserve_integrity_only_enabled') is True
    return True


def create_activated_current_generation_archive_auditor_client(root, config, session, block, selection):
    """Build SessionClient from a selector-validated activation, without a legacy bridge."""
    from current_generation_archive_auditor import POLICY_REL, POLICY_SHA256
    from archive_auditor_session import (SessionClient, validate_auditor_binding,
        verify_published_lambda_config, existing_admission_terminal_callback)
    from botocore.config import Config
    root = Path(root).resolve()
    policy_path = contained(root, POLICY_REL)
    if digest(policy_path) != POLICY_SHA256:
        raise ValueError('CURRENT_GENERATION_AUDITOR_STATIC_POLICY_CHANGED')
    policy = json.loads(policy_path.read_text())
    if policy.get('status') != 'ROOT_REVIEWED_STATIC_POLICY':
        raise ValueError('CURRENT_GENERATION_AUDITOR_STATIC_POLICY_NOT_REVIEWED')
    if selection.get('mode') != 'REMOTE_SESSION' or selection.get('campaign_admission') is not False:
        raise ValueError('CURRENT_GENERATION_AUDITOR_REMOTE_ACTIVATION_REQUIRED')
    expected_binding = policy.get('auditor_binding') or {}
    binding_path = contained(root, expected_binding.get('path', ''))
    if digest(binding_path) != expected_binding.get('sha256'):
        raise ValueError('CURRENT_GENERATION_AUDITOR_BINDING_BYTES_CHANGED')
    binding_wrapper = json.loads(binding_path.read_text())
    if not isinstance(binding_wrapper, dict) or not isinstance(binding_wrapper.get('binding'), dict):
        raise ValueError('CURRENT_GENERATION_AUDITOR_BINDING_WRAPPER_INVALID')
    binding = validate_auditor_binding(binding_wrapper['binding'])
    if (binding != selection.get('auditor_binding')
            or digest(binding_path) != selection.get('auditor_binding_sha256')):
        raise ValueError('CURRENT_GENERATION_AUDITOR_BINDING_SELECTION_MISMATCH')
    aws = config['aws']
    if (binding['region'] != aws['region'] or binding['bucket'] != aws['bucket']
            or aws['account'] not in binding['function_arn']):
        raise ValueError('AUDITOR_AWS_SCOPE_MISMATCH')
    from auditor_transport import configure_auditor_keepalive
    lambda_client = configure_auditor_keepalive(session.client(
        'lambda', region_name=binding['region'], config=Config(
            connect_timeout=5, read_timeout=900, tcp_keepalive=True,
            retries={'total_max_attempts': 1, 'mode': 'standard'})))
    actual = lambda_client.get_function_configuration(FunctionName=binding['function_arn'])
    live = verify_published_lambda_config(actual, binding)
    if live != selection.get('live_configuration_verified'):
        raise ValueError('CURRENT_GENERATION_AUDITOR_LIVE_CONFIG_CHANGED')
    auditor_session = session.client('s3', region_name=binding['region'], config=Config(
        connect_timeout=5, read_timeout=30, retries={'total_max_attempts': 1, 'mode': 'standard'},
        s3={'addressing_style': 'path'}))
    admission_ref = policy.get('auditor_admission')
    if (not isinstance(admission_ref, dict)
            or admission_ref.get('path') != 'evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/admission.py'
            or set(admission_ref) != {'path', 'sha256'}):
        raise ValueError('CURRENT_GENERATION_AUDITOR_ADMISSION_REFERENCE_INVALID')
    admission_path = contained(root, admission_ref['path'])
    if not admission_path.is_file() or digest(admission_path) != admission_ref['sha256']:
        raise ValueError('CURRENT_GENERATION_AUDITOR_ADMISSION_BYTES_CHANGED')
    ledgers = policy.get('auditor_ledgers')
    if not isinstance(ledgers, dict) or set(ledgers) != {'session', 'jobs', 'registry', 'status'}:
        raise ValueError('CURRENT_GENERATION_AUDITOR_LEDGER_BINDINGS_INVALID')
    for value in ledgers.values():
        contained(root, value)
    shared_root = shared_governance_root(root, config)
    budget_path = shared_root / ledgers['session']
    job_budget_path = shared_root / ledgers['jobs']
    job_registry_path = shared_root / ledgers['registry']
    job_status_path = shared_root / ledgers['status']
    def dispatch_admission(row, append_record):
        return admit_archive_auditor_session_dispatch(root, config, row, append_record)
    if admission_path.is_symlink() or not admission_path.is_file():
        raise ValueError('AUDITOR_TERMINAL_ADMISSION_MODULE_MISSING')
    import importlib.util
    admission_spec = importlib.util.spec_from_file_location(
        'campaign_current_generation_archive_auditor_admission', admission_path)
    if admission_spec is None or admission_spec.loader is None:
        raise ValueError('AUDITOR_TERMINAL_ADMISSION_MODULE_INVALID')
    admission_module = importlib.util.module_from_spec(admission_spec)
    admission_spec.loader.exec_module(admission_module)
    terminal_admission = existing_admission_terminal_callback(
        root, admission_module, expected_ledger_path=budget_path)
    return SessionClient(root, auditor_session, lambda_client, binding,
                         session_budget_path=budget_path,
                         analysis_budget_path=job_budget_path,
                         job_registry_path=job_registry_path,
                         job_status_path=job_status_path,
                         dispatch_admission=dispatch_admission,
                         terminal_admission=terminal_admission,
                         sealed_mode=(block == 'reserve'))


def create_archive_auditor_client(root, config, session, block, *, current_generation_selection=None):
    """Create the frozen-sidecar, version-pinned auditor client, never `$LATEST`."""
    if config.get('campaign_id') == 'lambda-granular-v3-capture-r10':
        selected = current_generation_selection or select_current_generation_auditor_mode(root, config, block)
        if selected is None:
            raise RuntimeError('CURRENT_GENERATION_AUDITOR_SELECTION_REQUIRED')
        if selected.get('mode') == 'LOCAL_FULL_GET_BOOTSTRAP':
            return None
        return create_activated_current_generation_archive_auditor_client(
            root, config, session, block, selected)
    policy = load_archive_auditor_policy(root)
    if policy is None or not archive_auditor_block_enabled(policy, block):
        return None
    from archive_auditor_session import (SessionClient, validate_auditor_binding,
        verify_published_lambda_config, existing_admission_terminal_callback)
    from botocore.config import Config
    root = Path(root).resolve()
    binding = validate_auditor_binding(policy.get('binding'))
    aws = config['aws']
    if (binding['region'] != aws['region'] or binding['bucket'] != aws['bucket']
            or aws['account'] not in binding['function_arn']):
        raise ValueError('AUDITOR_AWS_SCOPE_MISMATCH')
    from auditor_transport import configure_auditor_keepalive
    lambda_client = configure_auditor_keepalive(session.client(
        'lambda', region_name=binding['region'], config=Config(
            connect_timeout=5, read_timeout=900, tcp_keepalive=True,
            retries={'total_max_attempts': 1, 'mode': 'standard'})))
    actual = lambda_client.get_function_configuration(FunctionName=binding['function_arn'])
    live = verify_published_lambda_config(actual, binding)
    compat = policy['compatibility']
    receipt_path = contained(root, compat['receipt_path'])
    if digest(receipt_path) != compat['receipt_sha256']:
        raise ValueError('AUDITOR_COMPATIBILITY_RECEIPT_HASH_MISMATCH')
    worker_package = build_artifact_path(root, 'worker_package_path', 'worker.zip')
    layer_package = None if platform_capture_mode(config) in ('cloudwatch_only', 'telemetry_api_internal') else build_artifact_path(
        root, 'telemetry_layer_path', 'telemetry-layer.zip')
    _, generation_bridge = resolve_controller_generation(root, config, worker_package, layer_package)
    if generation_bridge is None:
        raise ValueError('ARCHIVE_AUDITOR_COMPATIBILITY_BRIDGE_MISSING')
    compatibility = generation_bridge['compatibility_validation']
    receipt = json.loads(receipt_path.read_text())
    readiness_order = json.loads((root / 'evidence/orders/readiness.json').read_text())
    readiness_rows = read_records(ledger_path(root, 'readiness'))
    readiness_cohort = deployment_generation_cohort(root, config, 'readiness',
        readiness_order, readiness_rows, require_restart_review=True)
    if readiness_cohort is None:
        raise ValueError('AUDITOR_READINESS_COHORT_NOT_REPRODUCIBLE')
    current_ids = set(readiness_cohort['current_attempt_ids'] or [])
    current_accepted = sorted(row['attempt_id'] for row in readiness_rows
        if row.get('record_type') == 'OUTCOME'
        and row.get('attempt_id') in current_ids
        and row.get('qualification', {}).get('benchmark_eligible') is True)
    seed_ids = receipt.get('accepted_readiness_attempt_ids')
    if (not isinstance(seed_ids, list) or not seed_ids
            or seed_ids != sorted(set(seed_ids))
            or not set(seed_ids) <= set(current_accepted)):
        raise ValueError('AUDITOR_READINESS_SEED_ATTEMPT_INVALID')
    readiness_ledger = ledger_path(root, 'readiness')
    readiness_ledger_sha = digest(readiness_ledger)
    configured_proof_path = compat.get('compatibility_proof_path')
    if configured_proof_path is not None:
        if not isinstance(configured_proof_path, str) or '{readiness_ledger_sha256}' not in configured_proof_path:
            raise ValueError('AUDITOR_COMPATIBILITY_PROOF_PATH_MUST_BIND_LEDGER')
        configured_proof_path = configured_proof_path.replace(
            '{readiness_ledger_sha256}', readiness_ledger_sha)
    else:
        configured_proof_path = (
            'evidence/qualification/in-region-archive-auditor/'
            + compatibility['current_generation_sha256'] + '-'
            + readiness_ledger_sha + '-compatibility-proof.json')
    proof_path = contained(root, configured_proof_path)
    from archive_auditor_session import persist_exact_json
    persist_exact_json(proof_path, {'schema_version': 1, 'compatibility': compatibility,
        'live_auditor': live, 'compatibility_receipt': {
            'path': str(receipt_path.relative_to(root)), 'sha256': digest(receipt_path)},
        'readiness_ledger': {'path': str(ledger_path(root, 'readiness').relative_to(root)),
            'sha256': digest(ledger_path(root, 'readiness')),
            'accepted_attempt_ids': current_accepted,
            'deployment_generation_identity': readiness_cohort['identity']},
        'scope': 'Post-response archival auditor source/configuration change only; no worker query, data, plan, SQL, feature-generation, runtime, or native behavior change.'})
    auditor_session = session.client('s3', region_name=binding['region'], config=Config(
        connect_timeout=5, read_timeout=30, retries={'total_max_attempts': 1, 'mode': 'standard'},
        s3={'addressing_style': 'path'}))
    shared_root = shared_governance_root(root, config)
    budget_path = shared_root / policy['session_ledger_path']
    job_budget_path = shared_root / policy['job_ledger_path']
    job_registry_path = shared_root / policy['job_registry_path']
    job_status_path = shared_root / policy['job_status_path']
    def dispatch_admission(row, append_record):
        return admit_archive_auditor_session_dispatch(root, config, row, append_record)
    admission_path = (shared_root / policy['session_ledger_path']).parent / 'admission.py'
    if admission_path.is_symlink() or not admission_path.is_file():
        raise ValueError('AUDITOR_TERMINAL_ADMISSION_MODULE_MISSING')
    import importlib.util
    admission_spec = importlib.util.spec_from_file_location(
        'campaign_archive_auditor_admission', admission_path)
    if admission_spec is None or admission_spec.loader is None:
        raise ValueError('AUDITOR_TERMINAL_ADMISSION_MODULE_INVALID')
    admission_module = importlib.util.module_from_spec(admission_spec)
    admission_spec.loader.exec_module(admission_module)
    terminal_admission = existing_admission_terminal_callback(
        root, admission_module, expected_ledger_path=budget_path)
    return SessionClient(root, auditor_session, lambda_client, binding,
                         session_budget_path=budget_path,
                         analysis_budget_path=job_budget_path,
                         job_registry_path=job_registry_path,
                         job_status_path=job_status_path,
                         dispatch_admission=dispatch_admission,
                         terminal_admission=terminal_admission,
                         sealed_mode=(block == 'reserve'))


def platform_capture_mode(config):
    mode = config.get('platform_capture', {}).get('mode', 'telemetry_api')
    if mode not in ('telemetry_api', 'telemetry_api_internal', 'cloudwatch_only'):
        raise ValueError('UNKNOWN_PLATFORM_CAPTURE_MODE')
    return mode




_DISPATCH_COUNT_CACHE = {}


def campaign_roots(root, config):
    root = Path(root).resolve()
    return {root, *((root / item).resolve() for item in config.get('related_campaign_roots', []))}


def shared_governance_root(root, config):
    # Canonical analysis ledger is the same project-root file consumed by
    # deploy-stage/admission.py and pilot-runner-v1; query campaign roots remain
    # aggregated separately by shared_budget_summary.
    return Path(root).resolve()


def _dispatch_count(path):
    """Incrementally scan appended records, retaining only counts and a byte offset."""
    path=Path(path)
    if not path.exists():return 0
    stat=path.stat();key=str(path.resolve());old=_DISPATCH_COUNT_CACHE.get(key)
    identity=(stat.st_dev,stat.st_ino)
    if old and old['identity']==identity and stat.st_size>=old['offset']:
        offset,count=old['offset'],old['count']
    else:offset,count=0,0
    # Same-length edits are corruption; do not use a cached count after an mtime change.
    if old and stat.st_size==old['offset'] and stat.st_mtime_ns!=old['mtime_ns']:
        offset,count=0,0
    with path.open('rb') as stream:
        stream.seek(offset)
        while line:=stream.readline():
            if not line.endswith(b'\n'):raise ValueError('TORN_LEDGER_RECORD_REQUIRES_RECONCILIATION')
            row=json.loads(line)
            if row['record_type']=='DISPATCH':count+=1
        offset=stream.tell()
    _DISPATCH_COUNT_CACHE[key]={'identity':identity,'offset':offset,'count':count,'mtime_ns':stat.st_mtime_ns}
    return count


def _auditor_session_dispatch_count(path):
    """Count the shared admission.py analysis ledger; jobs are not Lambda dispatches."""
    path = Path(path)
    if path.is_symlink():
        raise ValueError('AUDITOR_SESSION_LEDGER_SYMLINK')
    if not path.exists():
        return 0
    seen = set(); count = 0
    with path.open('rb') as stream:
        for ordinal, line in enumerate(stream, 1):
            if not line.endswith(b'\n'):
                raise ValueError('AUDITOR_SESSION_LEDGER_TORN')
            try:
                row = json.loads(line)
            except (ValueError, UnicodeDecodeError):
                raise ValueError('AUDITOR_SESSION_LEDGER_INVALID_JSON') from None
            if (not isinstance(row, dict) or row.get('schema_version') != 1
                    or row.get('record_type') not in ('DISPATCH', 'OUTCOME', 'RESOLUTION')):
                raise ValueError('ANALYSIS_LEDGER_ROW_INVALID')
            if row.get('record_type') == 'DISPATCH':
                package_sha = row.get('package_sha256')
                if (row.get('block') != 'analysis' or not isinstance(row.get('attempt_id'), str)
                        or not isinstance(row.get('function_arn'), str) or not row['function_arn']
                        or not isinstance(package_sha, str) or len(package_sha) != 64
                        or any(ch not in '0123456789abcdef' for ch in package_sha)):
                    raise ValueError('ANALYSIS_LEDGER_DISPATCH_INVALID')
                try:
                    if str(uuid.UUID(row['attempt_id'])) != row['attempt_id']:
                        raise ValueError
                except (ValueError, TypeError, AttributeError):
                    raise ValueError('ANALYSIS_LEDGER_SESSION_ID_INVALID') from None
                if row['attempt_id'] in seen:
                    raise ValueError('ANALYSIS_LEDGER_DUPLICATE_DISPATCH_ID')
                seen.add(row['attempt_id']); count += 1
    if count > ARCHIVE_AUDITOR_SESSION_CEILING:
        raise ValueError('AUDITOR_SESSION_LEDGER_CAP_EXCEEDED')
    return count


def _auditor_job_assignment_rows(budget_path, registry_path):
    rows_by_path = []
    for path, label in ((Path(budget_path), 'BUDGET'), (Path(registry_path), 'REGISTRY')):
        if path.is_symlink():
            raise ValueError('AUDITOR_JOB_' + label + '_LEDGER_SYMLINK')
        rows = []
        if path.exists():
            with path.open('rb') as stream:
                for ordinal, line in enumerate(stream, 1):
                    if not line.endswith(b'\n'):
                        raise ValueError('AUDITOR_JOB_' + label + '_LEDGER_TORN')
                    try:
                        row = json.loads(line)
                    except (ValueError, UnicodeDecodeError):
                        raise ValueError('AUDITOR_JOB_' + label + '_LEDGER_JSON_INVALID') from None
                    if (not isinstance(row, dict) or row.get('schema_version') != 1
                            or row.get('record_type') != 'AUDIT_JOB_ASSIGNMENT'
                            or row.get('ordinal') != ordinal - 1
                            or row.get('charge') != 'CONSUMED_NO_REFUND'
                            or not isinstance(row.get('attempt_id'), str)
                            or not isinstance(row.get('session_id'), str)
                            or type(row.get('job_number')) is not int
                            or not 0 <= row['job_number'] < 64
                            or not isinstance(row.get('manifest_sha256'), str)
                            or len(row['manifest_sha256']) != 64):
                        raise ValueError('AUDITOR_JOB_' + label + '_LEDGER_ROW_INVALID')
                    try:
                        if (str(uuid.UUID(row['attempt_id'])) != row['attempt_id']
                                or str(uuid.UUID(row['session_id'])) != row['session_id']):
                            raise ValueError
                    except (ValueError, TypeError, AttributeError):
                        raise ValueError('AUDITOR_JOB_' + label + '_LEDGER_ID_INVALID') from None
                    rows.append(row)
        rows_by_path.append(rows)
    if rows_by_path[0] != rows_by_path[1]:
        raise ValueError('AUDITOR_JOB_BUDGET_REGISTRY_DISAGREEMENT')
    rows = rows_by_path[0]
    grouped = {}
    for row in rows:
        grouped.setdefault(row['session_id'], []).append(row['job_number'])
    if any(sorted(numbers) != list(range(len(numbers))) for numbers in grouped.values()):
        raise ValueError('AUDITOR_JOB_SESSION_SEQUENCE_INVALID')
    if len(rows) > ARCHIVE_AUDITOR_JOB_CEILING:
        raise ValueError('AUDITOR_JOB_ASSIGNMENT_CAP_EXCEEDED')
    return rows


def shared_budget_summary(root, config):
    """Count query and auditor-session Lambda dispatches under the shared hard ceiling."""
    root = Path(root).resolve()
    roots = campaign_roots(root, config)
    counts = {block: 0 for block in config['blocks']}; campaigns=[]; session_dispatches = 0
    for directory in sorted(roots):
        related = config if directory == root else json.loads((directory / 'config/campaign.json').read_text())
        if related.get('attempt_ceiling') != config['attempt_ceiling'] or set(related['blocks']) != set(config['blocks']):
            raise ValueError('RELATED_CAMPAIGN_ATTEMPT_CEILING_MISMATCH')
        by_block={}
        for block in related['blocks']:
            expected=config['blocks'][block]; actual=related['blocks'][block]
            if all(k in expected and k in actual for k in ('cells','cap')) and expected['cells']*expected['cap'] != actual['cells']*actual['cap']:
                raise ValueError('RELATED_CAMPAIGN_BLOCK_ALLOCATION_MISMATCH')
            path=ledger_path(directory,block)
            if block=='reserve' and path.exists():
                if directory==root:assert_readable(path,root,integrity_only=True)
                else:append_jsonl(root/'evidence/access-audit/related-reserve-count-access.jsonl', {
                    'mode':'INTEGRITY_COUNTS_ONLY','source_root':str(directory),'source_path':str(path.relative_to(directory)),
                    'consumes_independence':False,'status':'ALLOWED_NO_OUTCOME_EXPORT'})
            count=_dispatch_count(path)
            by_block[block]=count;counts[block]+=count
        campaigns.append({'root':str(directory),'campaign_id':related.get('campaign_id'),
                          'dispatches_by_block':by_block})
    governance_root = shared_governance_root(root, config)
    session_dispatches = _auditor_session_dispatch_count(governance_root / ARCHIVE_AUDITOR_SESSION_LEDGER)
    job_rows = _auditor_job_assignment_rows(governance_root / ARCHIVE_AUDITOR_JOB_LEDGER,
                                             governance_root / ARCHIVE_AUDITOR_JOB_REGISTRY)
    allocations={block:(values['cells']*values['cap'] if 'cells' in values and 'cap' in values else None)
                 for block,values in config['blocks'].items()}
    allocations, allocation_policy = shared_allocations(root, config, allocations, campaigns)
    query_dispatches = sum(counts.values())
    total_dispatches = query_dispatches + session_dispatches
    ceiling = config['attempt_ceiling']
    if ceiling != GLOBAL_DISPATCH_CEILING:
        raise ValueError('GLOBAL_DISPATCH_CEILING_MISMATCH')
    return {'schema_version':4,'allocation_policy':allocation_policy,
        'query_dispatches':query_dispatches,'auditor_session_dispatches':session_dispatches,
        'auditor_job_assignments':len(job_rows),
        'auditor_budget_root':str(governance_root),
        'total_dispatches':total_dispatches,'attempt_ceiling':ceiling,
        'remaining_global':max(0,ceiling-total_dispatches),
        'blocks':{block:{'dispatches':count,'allocation':allocations[block],
            'remaining':max(0,allocations[block]-count) if allocations[block] is not None else None}
                  for block,count in counts.items()},'campaigns':campaigns,
        'semantics':'Combined dispatches count query DISPATCH rows plus auditor SESSION_DISPATCH rows across configured campaign roots. Job assignments are separately bounded and do not count as Lambda invocations. No dispatch charge is refunded. Reserve is count-only integrity access.'}


def shared_dispatch_count(root, config):
    return shared_budget_summary(root, config)['total_dispatches']


def shared_block_dispatch_count(root, config, block):
    return shared_budget_summary(root, config)['blocks'][block]['dispatches']


def assert_dispatch_budget(root, config, block):
    result=shared_budget_summary(root,config)
    if result['total_dispatches']>=config['attempt_ceiling']:
        raise RuntimeError('GLOBAL_ATTEMPT_CAP_REACHED')
    allocation=result['blocks'][block]['allocation']
    if allocation is None:raise ValueError('MISSING_BLOCK_ALLOCATION')
    if result['blocks'][block]['dispatches']>=allocation:
        raise RuntimeError('SHARED_BLOCK_ATTEMPT_CAP_REACHED:'+block)
    return result


def assert_combined_dispatch_budget(root, config):
    """Admission gate for an auditor session invoke; it has no query block allocation."""
    result = shared_budget_summary(root, config)
    if result['total_dispatches'] >= result['attempt_ceiling']:
        raise RuntimeError('GLOBAL_ATTEMPT_CAP_REACHED')
    if result['auditor_session_dispatches'] >= ARCHIVE_AUDITOR_SESSION_CEILING:
        raise RuntimeError('AUDITOR_SESSION_CAP_EXHAUSTED')
    return result


def admit_archive_auditor_session_dispatch(root, config, row, append_record):
    """Serialize a session invocation charge with the existing shared query gate."""
    with shared_budget_lock(root, config):
        budget = assert_combined_dispatch_budget(root, config)
        row['pre_dispatch_combined_count'] = budget['total_dispatches']
        row['pre_dispatch_query_count'] = budget['query_dispatches']
        row['pre_dispatch_analysis_count'] = budget['auditor_session_dispatches']
        append_record()
        return budget




from contextlib import contextmanager


@contextmanager
def shared_budget_lock(root, config):
    """Serialize admission and durable DISPATCH across cooperating source revisions."""
    import fcntl
    root=Path(root).resolve()
    roots={root,*((root/item).resolve() for item in config.get('related_campaign_roots',[]))}
    common=Path(os.path.commonpath([str(p) for p in roots]))
    # Only synchronization metadata is shared; no historical evidence file is edited.
    path=common/'evidence/locks/shared-dispatch-budget.lock';path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a+b') as handle:
        try:fcntl.flock(handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('ANOTHER_SHARED_DISPATCH_ADMISSION_IS_ACTIVE')
        try:yield
        finally:fcntl.flock(handle.fileno(),fcntl.LOCK_UN)


def stop_requested(root, config):
    """Observe a durable stop only between attempts; never interrupts an in-flight worker."""
    path=Path(root)/'evidence/control/stop-request.json'
    if not path.exists():return None
    record=json.loads(path.read_text())
    if (record.get('campaign_id')!=config['campaign_id'] or record.get('operation')!='STOP_AFTER_CURRENT_ATTEMPT'
            or not record.get('reason')):
        raise ValueError('INVALID_STOP_REQUEST_FAIL_CLOSED')
    acknowledgement=Path(root)/'evidence/control/stop-resumed.json'
    if acknowledgement.exists():
        resume=json.loads(acknowledgement.read_text())
        if resume.get('stop_request_sha256')!=digest(path) or resume.get('operation')!='RESUME_AFTER_REVIEW':
            raise ValueError('INVALID_STOP_RESUME_RECEIPT')
        return None
    return {'path':str(path.relative_to(Path(root))),'sha256':digest(path),'state':'STOP_REQUESTED'}


def function_config(config, memory, code_sha=None, layer_arn=None, layer_sha=None, function_prefix=None):
    aws, controls = config['aws'], config['controls']
    if platform_capture_mode(config) in ('cloudwatch_only', 'telemetry_api_internal') and (layer_arn is not None or layer_sha is not None):
        raise ValueError('CLOUDWATCH_ONLY_LAYER_MUST_BE_ABSENT')
    return {'FunctionName': (function_prefix or aws['function_prefix']) + '-m' + str(memory), 'Runtime': 'provided.al2023',
            'Role': f"arn:aws:iam::{aws['account']}:role/{aws['role_name']}", 'Handler': 'bootstrap',
            'Timeout': controls['timeout_seconds'], 'MemorySize': memory, 'Architectures': ['x86_64'],
            'EphemeralStorage': {'Size': controls['tmp_mb']},
            'Layers': [layer_arn] if layer_arn else [],
            'Environment': {'Variables': {'CAMPAIGN_ID': config['campaign_id'], 'CAMPAIGN_BUCKET': aws['bucket'], 'TOKIO_WORKER_THREADS': str(controls['tokio_threads']),
                'BUILD_ID': code_sha or '', 'TELEMETRY_BUILD_ID': (code_sha or '') if platform_capture_mode(config) == 'telemetry_api_internal' else (layer_sha or ''), 'CONFIG_ID': config['_config_sha256'], 'DATA_ID': config['_data_sha256']}}}


def validate_function(actual, expected, code_sha):
    for key in ('FunctionName', 'Runtime', 'Role', 'Handler', 'Timeout', 'MemorySize', 'Architectures', 'EphemeralStorage', 'Environment'):
        if actual.get(key) != expected.get(key):
            raise ValueError('DEPLOYED_CONFIG_MISMATCH:' + key)
    if [layer['Arn'] for layer in actual.get('Layers', [])] != expected.get('Layers', []):
        raise ValueError('DEPLOYED_CONFIG_MISMATCH:Layers')
    if actual.get('CodeSha256') != base64.b64encode(bytes.fromhex(code_sha)).decode():
        raise ValueError('DEPLOYED_CODE_MISMATCH')
    if actual.get('State') not in (None, 'Active') or actual.get('LastUpdateStatus') not in (None, 'Successful'):
        raise ValueError('DEPLOYMENT_NOT_READY')


def deploy_layer(root, config, client, source_sha, generation=None):
    if platform_capture_mode(config) in ('cloudwatch_only', 'telemetry_api_internal'):
        return None
    package = build_artifact_path(root, 'telemetry_layer_path', 'telemetry-layer.zip'); package_sha = digest(package)
    name = (generation.function_prefix if generation else config['aws']['function_prefix']) + '-telemetry'
    description = f"campaign={config['campaign_id']};source={source_sha};sha256={package_sha}"
    def verify(actual):
        if (actual.get('Description') != description or actual.get('CompatibleArchitectures') != ['x86_64']
                or actual.get('CompatibleRuntimes') != ['provided.al2023']
                or actual.get('Content', {}).get('CodeSha256') != base64.b64encode(bytes.fromhex(package_sha)).decode()):
            raise ValueError('TELEMETRY_LAYER_IDENTITY_MISMATCH')
    path = (generation.directory / 'telemetry-layer.json') if generation else Path(root) / 'evidence/deployment/telemetry-layer.json'
    if path.exists():
        record = json.loads(path.read_text())
        if (generation and (record.get('source_freeze_sha256') != generation.source_freeze_sha256
                or record.get('build_manifest_sha256') != generation.build_manifest_sha256
                or record.get('package_sha256') != generation.telemetry_layer_sha256
                or record.get('layer_name') != name)):
            raise ValueError('DEPLOYMENT_GENERATION_LAYER_RECEIPT_MISMATCH')
        actual = client.get_layer_version(LayerName=name, VersionNumber=record['version'])
        if (record.get('arn') != actual.get('LayerVersionArn') or record.get('version') != actual.get('Version')):
            raise ValueError('DEPLOYMENT_GENERATION_LAYER_RECEIPT_REFERENCE_MISMATCH')
        verify(actual)
        return record
    matches = []; marker = None
    for _ in range(100):
        args = {'LayerName': name}
        if marker:
            args['Marker'] = marker
        page = client.list_layer_versions(**args)
        matches += [row for row in page.get('LayerVersions', []) if row.get('Description') == description]
        marker = page.get('NextMarker')
        if not marker:
            break
    else:
        raise ValueError('LAYER_VERSION_PAGINATION_CAP')
    if len(matches) > 1:
        raise ValueError('AMBIGUOUS_OWNED_LAYER_VERSIONS; preserve and reconcile')
    if matches:
        actual = client.get_layer_version(LayerName=name, VersionNumber=matches[0]['Version'])
    else:
        atomic_create_json(path.with_name('telemetry-layer-publish-started.json'),
            {'layer_name': name, 'description': description, 'package_sha256': package_sha,
             **({'build_manifest_sha256': generation.build_manifest_sha256} if generation else {}), 'status': 'PUBLISH_STARTED'})
        actual = client.publish_layer_version(LayerName=name, Description=description,
            Content={'ZipFile': package.read_bytes()}, CompatibleRuntimes=['provided.al2023'], CompatibleArchitectures=['x86_64'])
    verify(actual)
    # Never persist the temporary presigned Content.Location download URL.
    record = {'layer_name': name, 'version': actual['Version'], 'arn': actual['LayerVersionArn'],
        'package_sha256': package_sha, 'source_freeze_sha256': source_sha,
        **({'build_manifest_sha256': generation.build_manifest_sha256} if generation else {}), 'description': description,
        'content': {k: v for k, v in actual['Content'].items() if k != 'Location'}}
    atomic_create_json(path, record)
    return record


def deploy(root, config, *, purpose=None):
    root = Path(root); source_sha = verify_sources(root)
    package = build_artifact_path(root, 'worker_package_path', 'worker.zip'); package_sha = digest(package)
    layer_package = None if platform_capture_mode(config) in ('cloudwatch_only', 'telemetry_api_internal') else build_artifact_path(root, 'telemetry_layer_path', 'telemetry-layer.zip')
    from deployment_generation import (generation_index_path, validate_generation_index, load_generation_index)
    generation, generation_bridge = resolve_operation_generation(root, config, package, layer_package, purpose=purpose)
    if generation_bridge is None:
        if generation.source_freeze_sha256 != source_sha or generation.worker_package_sha256 != package_sha:
            raise ValueError('DEPLOYMENT_GENERATION_ACTIVE_IDENTITY_MISMATCH')
        generation.directory.mkdir(parents=True, exist_ok=True)
    else:
        # A controller-only bridge reuses the already-qualified native generation.
        # Never create a new function/layer or write a new generation index here.
        deployment = load_generation_index(generation, config)
        _, client, _, _ = session_clients(config)
        layer = deployment.get('telemetry_layer')
        if layer is not None:
            actual_layer = client.get_layer_version(LayerName=layer['layer_name'], VersionNumber=layer['version'])
            if (actual_layer.get('LayerVersionArn') != layer['arn']
                    or actual_layer.get('Version') != layer['version']
                    or actual_layer.get('Description') != layer.get('description')
                    or actual_layer.get('Content', {}).get('CodeSha256') != base64.b64encode(bytes.fromhex(layer['package_sha256'])).decode()
                    or actual_layer.get('CompatibleArchitectures') != ['x86_64']
                    or actual_layer.get('CompatibleRuntimes') != ['provided.al2023']):
                raise ValueError('DEPLOYMENT_GENERATION_LIVE_LAYER_MISMATCH')
        for row in deployment['functions']:
            expected = function_config(config, row['memory_mb'], row['package_sha256'],
                row.get('telemetry_layer_arn'), row.get('telemetry_layer_sha256'), generation.function_prefix)
            actual = client.get_function_configuration(FunctionName=row['function_name'], Qualifier=row['version'])
            validate_function(actual, expected, row['package_sha256'])
            unqualified_function_arn = (f"arn:aws:lambda:{config['aws']['region']}:{config['aws']['account']}"
                                        f":function:{row['function_name']}")
            tags = client.list_tags(Resource=unqualified_function_arn).get('Tags', {})
            if (tags.get('campaign') != config['campaign_id']
                    or tags.get('source_freeze') != generation.source_freeze_sha256):
                raise ValueError('DEPLOYMENT_GENERATION_LIVE_OWNERSHIP_MISMATCH')
        return {'functions': len(deployment['functions']),
                'telemetry_extension_status': deployment['telemetry_extension_status'],
                'artifact_paths': [generation_index_path(generation)],
                'controller_generation_bridge': generation_bridge}
    _, client, s3, identity = session_clients(config)
    layer = deploy_layer(root, config, client, source_sha, generation)
    layer_arn = layer['arn'] if layer else None
    layer_sha = layer['package_sha256'] if layer else None
    rows = []
    for memory in config['matrix']['memory_mb']:
        expected = function_config(config, memory, package_sha, layer_arn, layer_sha, generation.function_prefix)
        destination = generation.directory / (str(memory) + '.json')
        if destination.exists():
            row = json.loads(destination.read_text())
            if (row.get('source_freeze_sha256') != source_sha or row.get('build_manifest_sha256') != generation.build_manifest_sha256
                    or row.get('package_sha256') != package_sha or row.get('function_name') != expected['FunctionName']):
                raise ValueError('DEPLOYMENT_GENERATION_FUNCTION_RECEIPT_MISMATCH')
            actual = client.get_function_configuration(FunctionName=row['function_name'], Qualifier=row['version'])
            validate_function(actual, expected, package_sha); rows.append(row); continue
        try:
            existing = client.get_function_configuration(FunctionName=expected['FunctionName'])
        except client.exceptions.ResourceNotFoundException:
            existing = None
        if existing:
            # Recover a crashed creation only when exact tags, package and configuration agree.
            tags = client.list_tags(Resource=existing['FunctionArn']).get('Tags', {})
            if tags.get('campaign') != config['campaign_id'] or tags.get('source_freeze') != source_sha:
                raise ValueError('EXISTING_FUNCTION_NOT_OWNED_BY_FROZEN_CAMPAIGN')
            validate_function(existing, expected, package_sha)
            versions = client.list_versions_by_function(FunctionName=expected['FunctionName'])['Versions']
            published = [v for v in versions if v['Version'] != '$LATEST' and v.get('CodeSha256') == existing['CodeSha256']]
            if len(published) != 1:
                raise ValueError('AMBIGUOUS_DEPLOYMENT_VERSION')
            version = published[0]['Version']
        else:
            response = client.create_function(**expected, Code={'ZipFile': package.read_bytes()}, Publish=True,
                Tags={'campaign': config['campaign_id'], 'source_freeze': source_sha})
            version = response['Version']
            client.get_waiter('function_active_v2').wait(FunctionName=expected['FunctionName'])
        actual = client.get_function_configuration(FunctionName=expected['FunctionName'], Qualifier=version)
        validate_function(actual, expected, package_sha)
        row = {'function_name': expected['FunctionName'], 'version': version, 'memory_mb': memory,
               'telemetry_layer_arn': layer_arn, 'telemetry_layer_sha256': layer_sha,
               'platform_capture_mode': platform_capture_mode(config),
               'telemetry_extension_status': 'INTERNAL_RUNTIME_THREADS' if platform_capture_mode(config) == 'telemetry_api_internal' else ('DEPLOYED' if layer else 'NOT_DEPLOYED'),
               'package_sha256': package_sha, 'configuration': actual, 'source_freeze_sha256': source_sha,
               'build_manifest_sha256': generation.build_manifest_sha256}
        atomic_create_json(destination, row); rows.append(row)
    destination = generation_index_path(generation)
    index = {'schema_version': 1, 'account': identity['Account'], 'generation': {
        'source_freeze_sha256': generation.source_freeze_sha256,
        'build_manifest_sha256': generation.build_manifest_sha256,
        'worker_package_sha256': generation.worker_package_sha256,
        'telemetry_layer_sha256': generation.telemetry_layer_sha256,
        'function_prefix': generation.function_prefix}, 'functions': rows, 'telemetry_layer': layer,
        'platform_capture_mode': platform_capture_mode(config), 'telemetry_extension_status': 'INTERNAL_RUNTIME_THREADS' if platform_capture_mode(config) == 'telemetry_api_internal' else ('DEPLOYED' if layer else 'NOT_DEPLOYED')}
    validate_generation_index(index, generation, config)
    if destination.exists():
        validate_generation_index(json.loads(destination.read_text()), generation, config)
    else:
        atomic_create_json(destination, index)
    return {'functions': len(rows), 'telemetry_extension_status': 'INTERNAL_RUNTIME_THREADS' if platform_capture_mode(config) == 'telemetry_api_internal' else ('DEPLOYED' if layer else 'NOT_DEPLOYED'),
            'artifact_paths': [destination, *([generation.directory / 'telemetry-layer.json'] if layer else [])]}


def cleanup(root, config):
    """Delete only exactly matching dedicated v3 functions; retain every S3 artifact."""
    root = Path(root)
    from deployment_generation import load_generation_index
    package = build_artifact_path(root, 'worker_package_path', 'worker.zip')
    layer_package = None if platform_capture_mode(config) in ('cloudwatch_only', 'telemetry_api_internal') else build_artifact_path(root, 'telemetry_layer_path', 'telemetry-layer.zip')
    generation, generation_bridge = resolve_operation_generation(root, config, package, layer_package, purpose='cleanup')
    deployment = load_generation_index(generation, config)
    _, client, _, _ = session_clients(config)
    outputs = []
    cleanup_root = root / 'evidence/cleanup/generations' / generation.source_freeze_sha256 / generation.build_manifest_sha256
    for row in deployment['functions']:
        name = row['function_name']
        if name != generation.function_prefix + '-m' + str(row['memory_mb']):
            raise ValueError('CLEANUP_NAME_NOT_OWNED')
        before = cleanup_root / (name + '-before.json')
        after = cleanup_root / (name + '-after.json')
        try:
            actual = client.get_function_configuration(FunctionName=name)
        except client.exceptions.ResourceNotFoundException:
            if not before.exists():
                raise ValueError('FUNCTION_ALREADY_ABSENT_WITHOUT_OWNERSHIP_CLEANUP_RECEIPT')
            atomic_create_json(after, {'function_name': name, 'status': 'ABSENT_VERIFIED', 's3_data_deleted': False})
            outputs.append(after); continue
        validate_function(actual, function_config(config, row['memory_mb'], row['package_sha256'], row['telemetry_layer_arn'], row['telemetry_layer_sha256'], generation.function_prefix), row['package_sha256'])
        tags = client.list_tags(Resource=actual['FunctionArn']).get('Tags', {})
        if tags.get('campaign') != config['campaign_id'] or tags.get('source_freeze') != row['source_freeze_sha256']:
            raise ValueError('CLEANUP_OWNERSHIP_TAG_MISMATCH')
        atomic_create_json(before, {'function_name': name, 'configuration': actual, 'tags': tags, 'action': 'DELETE_DEDICATED_V3_FUNCTION'})
        client.delete_function(FunctionName=name)
        try:
            client.get_function_configuration(FunctionName=name)
        except client.exceptions.ResourceNotFoundException:
            atomic_create_json(after, {'function_name': name, 'status': 'ABSENT_VERIFIED', 's3_data_deleted': False})
            outputs += [before, after]
        else:
            raise RuntimeError('FUNCTION_DELETION_NOT_YET_OBSERVED; resume cleanup to verify')
    layer = deployment['telemetry_layer']
    if layer is None:
        if platform_capture_mode(config) not in ('cloudwatch_only', 'telemetry_api_internal'):
            raise ValueError('EXPECTED_TELEMETRY_LAYER_RECORD_MISSING')
        return {'status': 'DEDICATED_FUNCTIONS_REMOVED_ARCHIVE_RETAINED',
                'telemetry_extension_status': 'NOT_DEPLOYED_NO_LAYER_API_CALLED', 'artifact_paths': outputs,
                'controller_generation_bridge': generation_bridge}
    if layer['layer_name'] != generation.function_prefix + '-telemetry':
        raise ValueError('CLEANUP_LAYER_NAME_NOT_OWNED')
    before = cleanup_root / 'telemetry-layer-before.json'; after = cleanup_root / 'telemetry-layer-after.json'
    try:
        actual = client.get_layer_version(LayerName=layer['layer_name'], VersionNumber=layer['version'])
    except client.exceptions.ResourceNotFoundException:
        if not before.exists():
            raise ValueError('LAYER_ALREADY_ABSENT_WITHOUT_CLEANUP_RECEIPT')
    else:
        if actual.get('Description') != layer['description'] or actual['Content']['CodeSha256'] != base64.b64encode(bytes.fromhex(layer['package_sha256'])).decode():
            raise ValueError('CLEANUP_LAYER_IDENTITY_MISMATCH')
        atomic_create_json(before, dict(layer, action='DELETE_OWNED_TELEMETRY_LAYER_VERSION'))
        client.delete_layer_version(LayerName=layer['layer_name'], VersionNumber=layer['version'])
        try:
            client.get_layer_version(LayerName=layer['layer_name'], VersionNumber=layer['version'])
        except client.exceptions.ResourceNotFoundException:
            pass
        else:
            raise RuntimeError('LAYER_DELETION_NOT_YET_OBSERVED')
    atomic_create_json(after, {'layer_arn': layer['arn'], 'status': 'ABSENT_VERIFIED', 's3_data_deleted': False})
    return {'status': 'DEDICATED_FUNCTIONS_AND_LAYER_REMOVED_ARCHIVE_RETAINED',
            'artifact_paths': [*outputs, before, after], 'controller_generation_bridge': generation_bridge}


def output_capture_contract(config, cell):
    if cell.get('auxiliary_kind') != 'output':
        return None
    from qualification import OUTPUT_PUBLICATION_CONTRACT
    contract = config.get('instrumentation_revision', {}).get('output_failure_retention_contract')
    if contract != OUTPUT_PUBLICATION_CONTRACT:
        raise ValueError('OUTPUT_PUBLICATION_CONTRACT_REQUIRED_FOR_NEW_OUTPUT_CAPTURE')
    return contract


def build_request(root, config, block, cell, attempt_id, worker_selection=None):
    if block == 'auxiliary':
        if not isinstance(worker_selection, dict) or worker_selection.get('role') not in ('output', 'auxiliary_t'):
            raise ValueError('AUXILIARY_ROLE_NOT_QUALIFIED')
    elif worker_selection is not None:
        raise ValueError('AUXILIARY_ROLE_OUTSIDE_AUXILIARY_BLOCK')
    root = Path(root)
    manifest_path = root / 'config/dataset-manifest.json'; manifest = json.loads(manifest_path.read_text())
    workload = None
    if cell.get('auxiliary_kind'):
        catalog = json.loads((root / 'config/workloads.json').read_text())
        if cell['auxiliary_kind'] == 'operator':
            workload = next(r for r in catalog['operator_templates'] if r['template_id'] == cell['query'])
            tables = workload['tables']
            sql_sha = workload['sql_sha256']
        else:
            workload = next(r for r in catalog['output_cells'] if r['cell_id'] == cell['cell_id'])
            # Archived output fixtures replace source SQL collection completely.
            tables = []
            sql_sha = hashlib.sha256(workload['fixture_sql'].encode()).hexdigest()
    else:
        tables = manifest['query_tables'][cell['query']]
    inputs = []
    heads_path = root / 'evidence/inputs/remote-heads.json'
    heads = {(row['scale_factor'], row['table']): row for row in json.loads(heads_path.read_text())['files']} if heads_path.exists() else {}
    full_path = root / 'evidence/inputs/remote-full.json'
    full = {(row['scale_factor'], row['table']): row for row in json.loads(full_path.read_text())['files']} if full_path.exists() else {}
    for row in manifest['files']:
        if row['scale_factor'] == cell['scale_factor'] and row['table'] in tables:
            inputs.append({key: row[key] for key in ('table', 'size_bytes', 'sha256', 'rows', 'columns')})
            inputs[-1].update(key=config['aws']['input_prefix'] + '/' + row['s3_key'], version_id=row.get('version_id'))
            if heads:
                head = heads.get((row['scale_factor'], row['table']))
                if not head or head['expected_sha256'] != row['sha256'] or head['key'] != inputs[-1]['key']:
                    raise ValueError('FROZEN_REMOTE_INPUT_HEAD_MISMATCH')
                inputs[-1]['version_id'] = head.get('version_id')
            if full:
                observed = full.get((row['scale_factor'], row['table']))
                if (not observed or observed['expected_sha256'] != row['sha256']
                        or observed['key'] != inputs[-1]['key'] or observed['bytes'] != row['size_bytes']
                        or observed['verification'] != 'DOWNLOADED_FULL_OBJECT_SHA256'):
                    raise ValueError('FROZEN_REMOTE_INPUT_FULL_READ_MISMATCH')
                inputs[-1]['version_id'] = observed.get('version_id')
    if len(inputs) != len(tables):
        raise ValueError('INPUT_TABLE_COVERAGE')
    spec = {k: cell[k] for k in ('query', 'scale_factor', 'memory_mb', 'target_partitions')}
    if workload is None:
        sql_sha = digest(root / 'config/sql' / (cell['query'] + '.sql'))
        if sql_sha != manifest['query_sql_sha256'][cell['query']]:
            raise ValueError('SQL_MANIFEST_MISMATCH')
    if workload:
        reference_name = f"W{cell['row_count']}.json" if cell['auxiliary_kind'] == 'output' else f"{cell['query']}-SF{cell['scale_factor']}.json"
        reference_path = root / 'evidence/references/auxiliary' / reference_name
    else:
        reference_path = root / 'evidence/references' / f"{cell['query']}-SF{cell['scale_factor']}.json"
    reference, reference_json, reference_sha256 = read_reference_json(
        reference_path,
        config.get('telemetry_resource_contract', {}).get('request_reference_cap_bytes', MAX_REFERENCE_JSON_BYTES))
    if reference.get('sql_sha256') != sql_sha:
        raise ValueError('REFERENCE_SQL_MISMATCH')
    output_fixture = None
    output_fixture_catalog_sha256 = None
    if workload is not None and cell.get('auxiliary_kind') == 'output':
        from output_fixture_contract import descriptor_for
        output_fixture = descriptor_for(
            root, config['aws']['bucket'], workload, sql_sha,
            digest(manifest_path), digest(root / 'config/workloads.json'), reference_sha256,
            role_manifest_sha256=worker_selection['role_manifest_sha256'])
        output_fixture_catalog_sha256 = output_fixture['catalog_sha256']
    if workload is not None and cell.get('auxiliary_kind') == 'output':
        features = {'input_bytes': 0, 'input_rows': 0, 'object_count': 0,
                    'fixture_arrow_bytes': output_fixture['bytes'],
                    'fixture_rows': output_fixture['row_count'],
                    'memory_mb': cell['memory_mb'], 'target_partitions': cell['target_partitions']}
    else:
        features = {'input_bytes': sum(x['size_bytes'] for x in inputs), 'input_rows': sum(x['rows'] for x in inputs),
                    'object_count': len(inputs), 'memory_mb': cell['memory_mb'], 'target_partitions': cell['target_partitions']}
    catalog_path = root / ('config/auxiliary-preinvoke-catalog.json' if workload else 'config/preinvoke-catalog.json')
    snapshot_extra = {}
    if catalog_path.exists():
        catalog = json.loads(catalog_path.read_text())
        catalog_cell = catalog.get('cells', {}).get(cell.get('base_cell_id', cell['cell_id']))
        if catalog_cell:
            expected = catalog_cell.get('identities', {})
            if expected.get('sql') != sql_sha or expected.get('data') != digest(manifest_path):
                raise ValueError('PREINVOKE_CATALOG_IDENTITY_MISMATCH')
            if workload and expected.get('workloads') != digest(root / 'config/workloads.json'):
                raise ValueError('AUXILIARY_CATALOG_WORKLOAD_IDENTITY_MISMATCH')
            output_fixture_only = workload is not None and cell.get('auxiliary_kind') == 'output'
            if not output_fixture_only and any(catalog_cell['features'].get(k) != value for k,value in features.items()):
                raise ValueError('PREINVOKE_CATALOG_FEATURE_MISMATCH')
            if output_fixture_only:
                snapshot_extra = {'plan_status':'NOT_APPLICABLE_PREBUILT_OUTPUT_FIXTURE',
                                  'plan_fingerprint':None,
                                  'feature_availability':'FIXTURE_AND_RESOURCE_FIELDS_ONLY'}
            else:
                features.update(catalog_cell['features'])
                snapshot_extra = {k: catalog_cell[k] for k in ('nodes', 'plan_sha256', 'plan_fingerprint') if k in catalog_cell}
                snapshot_extra['catalog_source'] = {'path': str(catalog_path.relative_to(root)),
                    'sha256': digest(catalog_path), 'cell_id': cell.get('base_cell_id', cell['cell_id'])}
        elif workload:
            raise ValueError('AUXILIARY_PREINVOKE_CATALOG_CELL_MISSING')
    elif workload:
        raise ValueError('AUXILIARY_PREINVOKE_CATALOG_REQUIRED')
    if (output_fixture is not None) != (isinstance(worker_selection, dict) and worker_selection.get('role') == 'output'):
        raise ValueError('ARCHIVED_OUTPUT_ROLE_REQUIRED')
    selected_build = (worker_selection['package_sha256'] if worker_selection
                      and worker_selection.get('role') in ('output', 'auxiliary_t')
                      else digest(build_artifact_path(root, 'worker_package_path', 'worker.zip')))
    return {'schema_version': 3, 'campaign_id': config['campaign_id'], 'block': block,
        'cell_id': cell['cell_id'], 'attempt_id': attempt_id, 'mode': 'auxiliary' if workload else 'fetch_only' if block == 'calibration' else 'capture_only',
        'auxiliary_cell_id': cell['cell_id'] if workload else None, 'fault_case': cell.get('fault_case'),
        'output_capture_contract': output_capture_contract(config, cell),
        **({'application_timing_contract': config['application_timing_contract']} if config.get('application_timing_contract') else {}),
        'spill_allowance_bytes': cell.get('spill_allowance_bytes', 64 * 1024 ** 2),
        'trace_enabled': cell.get('treatment') != 'off', 'spec': spec, 'input_bucket': config['aws']['bucket'],
        'inputs': inputs, 'artifact_bucket': config['aws']['bucket'],
        **({'output_fixture': output_fixture} if output_fixture is not None else {}),
        'artifact_prefix': config['aws']['artifact_prefix'] + '/' + ('sealed-reserve' if block == 'reserve' else block) + '/' + cell['cell_id'] + '/' + attempt_id,
        'reference_json': reference_json,
        'expected_identities': {'build': selected_build, 'config': config['_config_sha256'],
                                'telemetry': None if platform_capture_mode(config) == 'cloudwatch_only' else digest(build_artifact_path(root, 'worker_package_path', 'worker.zip') if platform_capture_mode(config) == 'telemetry_api_internal' else build_artifact_path(root, 'telemetry_layer_path', 'telemetry-layer.zip')),
                                'sql': sql_sha, 'data': digest(manifest_path), 'reference': reference_sha256,
                                **({'workloads': output_fixture['workload_catalog_sha256'],
                                    'output_fixture_manifest': output_fixture['manifest_sha256'],
                                    'output_fixture_catalog': output_fixture_catalog_sha256,
                                    'output_fixture_archive_receipt': output_fixture['archive_receipt_sha256'],
                                    'output_qualification_contract': 'qualified-archived-output-role-v1',
                                    'output_role_manifest': worker_selection['role_manifest_sha256'],
                                    'output_worker_source': worker_selection['source_freeze_sha256']}
                                   if output_fixture is not None else {})},
        'preinvoke_snapshot': {'available_at': 'PREINVOKE', 'availability': ('OUTPUT_FIXTURE_ONLY_PREINVOKE' if output_fixture is not None else 'CONTROLLER_PREINVOKE'), 'values': features, **snapshot_extra,
            'resource_guard': cell.get('resource_guard', {'spill_allowance_bytes': 64 * 1024 ** 2, 'source': 'DEFAULT_NO_PRIOR_SPILL_MEASUREMENT'}),
            'snapshot_sha256': hashlib.sha256(json_bytes(features)).hexdigest(), 'prediction': None,
            'prediction_status': 'CAPTURE_ONLY'}}


@controller_step('artifact_get_hash_persist')
def mirror_artifact(root, directory, s3, default_bucket, item, session=None):
    """Stream original S3 bytes into the archive, retaining actual version identity."""
    from remote_archive import verify_remote_reference
    key = item.get('key', item.get('s3_key')); expected = item.get('sha256')
    if not key or not expected or len(expected) != 64:
        raise ValueError('ARTIFACT_WITHOUT_IDENTITY')
    reference = {'bucket': item.get('bucket', default_bucket), 'key': key,
                 'sha256': expected, 'bytes': item.get('bytes'), 'version_id': item.get('version_id')}
    if item.get('etag') is not None:
        reference['etag'] = item['etag']
    if 'version_state' in item:
        reference['version_state'] = item['version_state']
    elif 'version_id' in item:
        version = item['version_id']
        reference['version_state'] = 'NULL_VERSION' if version == 'null' else 'VERSIONED' if version is not None else 'UNVERSIONED'
    if reference['bytes'] is None:
        args = {'Bucket': reference['bucket'], 'Key': key}
        if reference['version_id'] is not None:
            args['VersionId'] = reference['version_id']
        head = timed_call('artifact_head_identity', s3.head_object, **args)
        reference['bytes'] = head['ContentLength']; reference['version_id'] = head.get('VersionId')
    target = directory / 'objects' / expected
    if session is not None:
        return session.mirror(root, directory, s3, default_bucket, item, reference, target)
    verified = timed_call('artifact_stream_hash_verify_persist', verify_remote_reference, s3, reference, target)
    source = dict(item, bucket=verified['bucket'], key=key, version_id=verified['version_id'], etag=verified['etag'], version_state=verified['version_state'])
    return {'path': str(target.relative_to(root)), 'sha256': expected, 'bytes': verified['bytes'],
            'source': source, 'remote_verification': verified}


class ArtifactMirrorSession:
    """Attempt-local exact-object deduplication, retaining the first full GET proof."""
    def __init__(self):
        self._lock = threading.Lock()
        self._futures = {}

    @staticmethod
    def _identity(reference):
        return tuple(reference.get(name) for name in
                     ('bucket', 'key', 'version_id', 'etag', 'sha256', 'bytes', 'version_state'))

    @staticmethod
    def _verify_reuse(s3, reference, target, result, verified_at_ns):
        import base64
        from actions import digest
        proof = result.get('remote_verification')
        bound_fields = ('bucket', 'key', 'sha256', 'bytes')
        bound_fields += tuple(k for k in ('version_id', 'etag') if reference.get(k) is not None)
        if reference.get('version_state') is not None:
            bound_fields += ('version_state',)
        if (not isinstance(proof, dict) or proof.get('verification') != 'DOWNLOADED_FULL_OBJECT_SHA256'
                or any(proof.get(k) != reference.get(k) for k in bound_fields)):
            raise ValueError('ARTIFACT_REUSE_PROOF_IDENTITY')
        if (target.is_symlink() or not target.is_file() or target.stat().st_size != reference['bytes']
                or digest(target) != reference['sha256']):
            raise ValueError('ARTIFACT_REUSE_LOCAL_BYTES_MISMATCH')
        # Pin to the identity resolved by the original complete GET even when
        # the producer omitted VersionId or ETag from its receipt.
        args = {'Bucket': reference['bucket'], 'Key': reference['key']}
        if proof.get('version_id') is not None:
            args['VersionId'] = proof['version_id']
        if proof.get('etag') is not None:
            args['IfMatch'] = proof['etag']
        head = timed_call('artifact_reuse_head_revalidate', s3.head_object, **args)
        if (head.get('ETag') != proof.get('etag')
                or head.get('VersionId') != proof.get('version_id')
                or head.get('ContentLength') != reference.get('bytes')):
            raise ValueError('ARTIFACT_REUSE_HEAD_IDENTITY_MISMATCH')
        checksum = head.get('ChecksumSHA256')
        if (checksum is not None and head.get('ChecksumType') == 'FULL_OBJECT'
                and checksum != base64.b64encode(bytes.fromhex(reference['sha256'])).decode()):
            raise ValueError('ARTIFACT_REUSE_HEAD_CHECKSUM_MISMATCH')
        return dict(result, reuse={'status': 'REUSED_PRIOR_FULL_GET',
                                   'revalidated_at_ns': time.time_ns(),
                                   'original_full_get_verified_at_ns': verified_at_ns,
                                   'head_checksum_sha256': checksum,
                                   'head_checksum_type': head.get('ChecksumType')})

    def mirror(self, root, directory, s3, default_bucket, item, reference, target):
        from remote_archive import verify_remote_reference
        identity = self._identity(reference)
        with self._lock:
            future = self._futures.get(identity)
            owner = future is None
            if owner:
                future = Future()
                self._futures[identity] = future
        if owner:
            try:
                verified = timed_call('artifact_stream_hash_verify_persist', verify_remote_reference,
                                      s3, reference, target)
                source = dict(item, bucket=verified['bucket'], key=reference['key'],
                              version_id=verified['version_id'], etag=verified['etag'],
                              version_state=verified['version_state'])
                result = {'path': str(target.relative_to(root)), 'sha256': reference['sha256'],
                          'bytes': verified['bytes'], 'source': source, 'remote_verification': verified}
                # Keep the verifier receipt byte/schema-identical to the
                # pre-optimization result. Acquisition time is session-private.
                future.set_result((result, time.time_ns()))
            except BaseException as error:
                future.set_exception(error)
                with self._lock:
                    self._futures.pop(identity, None)
                raise
        result, verified_at_ns = future.result()
        if not owner:
            result = self._verify_reuse(s3, reference, target, result, verified_at_ns)
        return result


def _mirror_artifacts_parallel(root, base, s3, default_bucket, items, session, workers=4):
    """Mirror independent references concurrently while preserving input order."""
    items = list(items)
    results = [None] * len(items)
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix='artifact-mirror') as pool:
        futures = [pool.submit(contextvars.copy_context().run, mirror_artifact,
                               root, base, s3, default_bucket, item, session)
                   for item in items]
        for index, future in enumerate(futures):
            results[index] = future.result()
    return results


def maintain_settled_cache(root, config, s3, base, request, outcome, enforce=True):
    """Archive failure cannot undo or reclassify a durably settled query."""
    from remote_archive import CacheHoldError, enabled, register_attempt, enforce_cache
    if not enabled(config):
        return
    try:
        timed_call('remote_cache_register_settled', register_attempt, root, config, s3, base, request, outcome)
        if enforce:
            timed_call('remote_cache_enforcement', enforce_cache, root, config)
    except Exception as error:
        raise CacheHoldError('LOCAL_ARCHIVE_CACHE_MAINTENANCE_HOLD; query remains settled; ' + type(error).__name__) from error


def cache_pause_result(root, block, attempted):
    result = {'block': block, 'state': 'PAUSED_LOCAL_ARCHIVE_CACHE',
              'reason': 'VERIFIED_ARCHIVE_OR_LOCAL_HEADROOM_REQUIRES_RECOVERY',
              'retry_allowed': False, 'artifact_paths': [ledger_path(root, block)] if ledger_path(root, block).exists() else []}
    if block == 'reserve':
        result['integrity_only'] = True
    else:
        result['new_attempts'] = attempted
    return result


@controller_step('platform_report_reconciliation')
def reconcile_platform_report(root, config, base, dispatch, memory, request_id, log, logs_client=None):
    """Wait for positive REPORT evidence without dispatching a replacement query."""
    initial = platform_report(log, request_id)
    if initial.get('join_complete'):
        return initial
    if not request_id:
        raise RuntimeError('PLATFORM_REQUEST_ID_UNKNOWN; dispatch remains pending, no automatic reinvocation')
    if logs_client is None:
        from botocore.config import Config
        session, _, _, _ = session_clients(config)
        logs_client = session.client('logs', config=Config(connect_timeout=5, read_timeout=10, retries={'total_max_attempts': 1}))
    from platform_logs import join_reports
    started = time.monotonic_ns(); events = []; capture = base / 'platform-reconciliation' / uuid.uuid4().hex
    for poll in range(12):
        token = None
        for page in range(20):
            deployment_identity = dispatch.get('deployment_identity')
            function_name = deployment_identity.get('function_name') if isinstance(deployment_identity, dict) else None
            if not isinstance(function_name, str) or not function_name:
                raise ValueError('PLATFORM_DISPATCH_DEPLOYMENT_IDENTITY_MISSING')
            args = {'logGroupName': '/aws/lambda/' + function_name,
                'startTime': dispatch['dispatch_started_utc_ns'] // 1_000_000 - 300000,
                'filterPattern': '"' + request_id + '"', 'limit': 10000}
            if token:
                args['nextToken'] = token
            response = logs_client.filter_log_events(**args)
            atomic_create_json(capture / f'poll-{poll:02d}-page-{page:02d}.json', {'request': args, 'response': response})
            events.extend(response.get('events', []))
            new = response.get('nextToken')
            if not new or new == token:
                break
            token = new
        joined = join_reports([{'attempt_id': dispatch['attempt_id'], 'request_id': request_id}], events)['joins'][0]
        if joined['status'] == 'JOINED':
            atomic_create_json(capture / 'reconciliation.json', {'status': 'EXACT_REPORT_JOINED', 'request_id': request_id,
                'elapsed_ns': time.monotonic_ns() - started, 'platform': joined['platform'], 'source': 'CLOUDWATCH_RAW_PAGES'})
            return joined['platform']
        if joined['status'] == 'AMBIGUOUS_REPORT':
            break
        if poll != 11:
            time.sleep(2)
    atomic_create_json(capture / 'reconciliation.json', {'status': 'PENDING_REPORT', 'request_id': request_id,
        'elapsed_ns': time.monotonic_ns() - started, 'last_join_status': joined['status']})
    raise RuntimeError('PLATFORM_REPORT_PENDING; archived response preserved, reconcile without another invocation')


def _verified_reference_quarantine_for_local_trace(block, request, observation):
    """Select local full-GET trace audit only for the exact archived expected fault."""
    if block != 'faults':
        return False
    from application_timing import _is_controlled_reference_identity_fault
    if not _is_controlled_reference_identity_fault(request, observation):
        return False
    record = observation.get('application_timing_quarantine')
    audit = observation.get('application_timing_audit')
    if not isinstance(record, dict) or not isinstance(audit, dict):
        return False
    expected = request.get('expected_identities')
    if (record.get('classification') != 'EXPECTED_CONTROLLED_REFERENCE_IDENTITY_MISMATCH'
            or record.get('benchmark_eligible') is not False
            or record.get('request_expected_identities') != expected
            or record.get('observation_actual_identities') != observation.get('identities')
            or record.get('observation_original_identities') != expected
            or record.get('completion_identities') != expected):
        return False
    if (audit.get('measurement_complete') is not False
            or audit.get('remote_archive_complete') is not True
            or audit.get('model_partition_complete') is not False
            or audit.get('errors') != ['EXPECTED_CONTROLLED_REFERENCE_IDENTITY_MISMATCH']):
        return False
    provenance = record.get('completion_provenance')
    if not isinstance(provenance, dict) or provenance.get('raw_worker_prefix_unchanged') is not True:
        return False
    reference = record.get('completion_reference')
    mirrored = provenance.get('verified_remote')
    remote = mirrored.get('remote_verification') if isinstance(mirrored, dict) else None
    if not isinstance(reference, dict) or not isinstance(remote, dict):
        return False
    return (remote.get('verification') == 'DOWNLOADED_FULL_OBJECT_SHA256'
            and remote.get('bucket') == reference.get('bucket')
            and remote.get('key') == reference.get('key')
            and remote.get('sha256') == reference.get('sha256')
            and remote.get('bytes') == reference.get('bytes')
            and mirrored.get('sha256') == reference.get('sha256')
            and mirrored.get('bytes') == reference.get('bytes'))


@controller_step('response_settlement')
def settle_response(root, config, block, cell, state, s3, base, request, dispatch, response, payload, round_trip,
                    auditor=None):
    """The same verifier handles live completion and crash recovery; no second invocation."""
    root = Path(root); path = ledger_path(root, block); attempt_id = dispatch['attempt_id']
    log = base64.b64decode(response.get('LogResult', '')).decode(errors='replace')
    atomic_create(base / 'platform-tail.log', log.encode())
    observation = timed_call('response_json_decode', json.loads, payload)
    if response.get('FunctionError') and not any(key in observation for key in ('artifact', 'observation_artifact', 'observation', 'schema_version')):
        return settle_function_failure(root, block, cell, state, base, request, dispatch, response, observation, log, round_trip, config=config, s3=s3)
    mirrored = []
    mirror_session = ArtifactMirrorSession()
    mirror = lambda r, d, client, bucket, item: mirror_artifact(r, d, client, bucket, item, mirror_session)
    receipt_observation = observation
    if 'observation_artifact' in observation or 'artifact' in observation:
        reference = mirror(root, base, s3, config['aws']['bucket'], observation.get('observation_artifact', observation.get('artifact')))
        mirrored.append(reference); observation = timed_call('observation_json_decode', lambda: json.loads((root / reference['path']).read_text()))
    elif 'observation' in observation:
        observation = observation['observation']
    from application_timing import ingest as ingest_application_completion
    completion_artifact = timed_call('application_completion_join_and_archive', ingest_application_completion,
        root, config, request, receipt_observation, observation, base, s3, mirror)
    if completion_artifact is not None:
        mirrored.append(completion_artifact)
    quarantine_local_trace = _verified_reference_quarantine_for_local_trace(block, request, observation)
    artifacts = list(observation.get('artifacts', []))
    if observation.get('pre_collection_artifact'):
        artifacts.append(observation['pre_collection_artifact'])
    if observation.get('output_artifact'):
        artifacts.append(observation['output_artifact'])
    for item in observation.get('trace_index', {}).get('sink_acknowledgements', []):
        artifacts.append(json.loads(item) if isinstance(item, str) else item)
    trace = observation.get('trace_index')
    remote_audit_mode = 'INTEGRITY_ONLY' if block == 'reserve' else 'ANALYSIS'
    remote_trace_mode = (not quarantine_local_trace and auditor is not None
                         and request.get('trace_enabled') is True
                         and isinstance(trace, dict) and type(trace.get('complete')) is bool
                         and isinstance(trace.get('chunks'), list))
    trace_chunk_keys = ({request['artifact_prefix'].rstrip('/') + '/trace/' + row['filename']
                         for row in trace.get('chunks', []) if isinstance(row, dict)
                         and isinstance(row.get('filename'), str)} if remote_trace_mode else set())
    if remote_trace_mode:
        # Schema-2 auditing full-GETs these exact S3 chunks in-region. They are
        # intentionally not downloaded into this controller's local archive.
        artifacts = [item for item in artifacts
                     if item.get('key', item.get('s3_key')) not in trace_chunk_keys]
    mirrored.extend(_mirror_artifacts_parallel(root, base, s3, config['aws']['bucket'],
                                              artifacts, mirror_session, workers=4))
    # Runtime completion can publish raw fallback chunks absent from the
    # original sink ACKs. Join those before constructing the replay directory,
    # preserving the original incomplete trace status throughout.
    platform = reconcile_platform_report(root, config, base, dispatch, request['spec']['memory_mb'], observation.get('request_id'), log)
    from helper_capture import ingest as ingest_helper_capture
    pending_supplemental = {}
    def capture_remote_retained_chunk(item):
        key = item.get('key', item.get('s3_key'))
        if not isinstance(key, str) or '/trace/retained-chunks/' not in key:
            raise ValueError('REMOTE_SUPPLEMENTAL_NOT_RETAINED_CHUNK')
        pending_supplemental[key] = item
        return {'storage': 'PENDING_REMOTE_AUDIT', 'source': item}
    helper_capture = timed_call('post_runtime_helper_join_and_archive', ingest_helper_capture,
        root, request, observation, base, s3, mirror,
        remote_raw_handler=capture_remote_retained_chunk if remote_trace_mode else None)
    if helper_capture is not None:
        mirrored.extend(helper_capture['artifacts'])
    auditor_proof = None
    remote_only_trace_objects = []
    if remote_trace_mode:
        from archive_auditor_session import remote_only_trace_entries
        retention = helper_capture.get('helper_retention') if helper_capture is not None else None
        if retention is not None:
            if {row.get('key', row.get('s3_key')) for row in retention.get('supplemental_objects', [])} != set(pending_supplemental):
                raise ValueError('REMOTE_HELPER_RETENTION_SUPPLEMENTAL_SET_CHANGED')
        auditor_proof = timed_call('in_region_full_trace_audit_session', auditor.audit_trace,
            request, observation, receipt_observation, mode=remote_audit_mode,
            helper_retention=retention)
        proof_path = base / 'trace-auditor-receipt.json'
        from archive_auditor_session import persist_exact_json
        persist_exact_json(proof_path, auditor_proof)
        remote_only_trace_objects = [row for row in
            remote_only_trace_entries(auditor_proof, request['artifact_prefix'])
            if str(row.get('source', {}).get('key', '')).endswith('.gtrace')]
    from qualification import audit_collector_s3_journal
    collector_audit = timed_call('collector_s3_journal_audit', audit_collector_s3_journal,
                                root, config, request, observation, mirrored)
    audit_path = base / 'collector-s3-audit.json'
    atomic_create_json(audit_path, collector_audit)
    observation['collector_s3_audit'] = dict(collector_audit,
        evidence={'path':str(audit_path.relative_to(root)),'sha256':digest(audit_path)})
    independent_trace_complete = False
    partial_audit_not_run = False
    if isinstance(trace, dict):
        if auditor_proof is not None:
            if block == 'reserve':
                audited = {'schema_version': 1, 'complete': auditor_proof['trace_complete'],
                    'errors': [], 'events': None, 'unfinished_spans': None,
                    'identity_coverage': {'complete': auditor_proof['identity_coverage_complete'],
                        'errors': []}, 'integrity_only': True,
                    'full_get_proof_complete': auditor_proof['byte_verification_complete'],
                    'object_count': auditor_proof['object_count'],
                    'full_get_bytes': auditor_proof['full_get_bytes'],
                    'object_sha256s': auditor_proof['object_sha256s']}
            else:
                audited = auditor_proof['trace_audit'] or {'schema_version': 1, 'complete': False,
                    'errors': ['TRACE_AUDIT_NOT_RUN'], 'events': None,
                    'unfinished_spans': None,
                    'identity_coverage': {'complete': False, 'errors': ['TRACE_AUDIT_NOT_RUN']}}
                audited = dict(audited,
                    full_get_proof_complete=auditor_proof['byte_verification_complete'],
                    trace_integrity_status=auditor_proof['trace_integrity_status'])
        else:
            trace_dir = base / 'trace'
            atomic_create_json(trace_dir / 'trace-index.json', trace)
            by_sha = {item['sha256']: root / item['path'] for item in mirrored
                      if item.get('path') and item.get('sha256')}
            missing_chunks = []
            for chunk in trace.get('chunks', []):
                name = chunk['filename']
                if Path(name).name != name:
                    raise ValueError('TRACE_CHUNK_UNSAFE_PATH')
                if chunk['sha256'] not in by_sha:
                    missing_chunks.append(chunk['sha256']); continue
                target = trace_dir / name
                if not target.exists():
                    os.link(by_sha[chunk['sha256']], target)
            from trace_reader import inspect
            audited = {'complete': False, 'errors': ['UNMIRRORED_CHUNKS'], 'missing_chunks': missing_chunks} if missing_chunks else timed_call('trace_integrity_audit', inspect, trace_dir, integrity_only=(block == 'reserve'))
        trace_audit_execution_mode = (
            'LOCAL_FULL_GET_EXPECTED_REFERENCE_IDENTITY_QUARANTINE' if quarantine_local_trace else
            'REMOTE_SESSION_FULL_GET' if auditor_proof is not None else 'LOCAL_FULL_GET')
        audited['execution_mode'] = trace_audit_execution_mode
        atomic_create_json(base / 'trace-audit.json', audited)
        observation['trace_audit_execution_mode'] = trace_audit_execution_mode
        observation['trace_identity_coverage'] = audited.get('identity_coverage', {
            'complete': False, 'errors': ['TRACE_NOT_INDEPENDENTLY_AUDITED']})
        independent_trace_complete = (audited['complete'] is True
            and (auditor_proof is None or auditor_proof['byte_verification_complete'] is True))
        partial_audit_not_run = trace_audit_is_not_run(audited, auditor_proof)
        if independent_trace_complete and auditor_proof is None:
            for chunk in trace.get('chunks', []):
                original = by_sha[chunk['sha256']]
                compressed, metadata = timed_call('trace_lossless_compression', compress_lossless, original, chunk['sha256'], chunk['bytes'])
                alias = trace_dir / (chunk['filename'] + '.gz')
                if not alias.exists():
                    os.link(compressed, alias)
                atomic_create_json(alias.with_name(alias.name + '.gzip-meta.json'), metadata)
                (trace_dir / chunk['filename']).unlink(missing_ok=True)
                for item in mirrored:
                    if item['sha256'] == chunk['sha256']:
                        item.update(path=str(compressed.relative_to(root)), compression=metadata,
                                    decoded_sha256=item['sha256'], decoded_bytes=item['bytes'])
    local_mirrored = [item for item in mirrored if item.get('storage') != 'PENDING_REMOTE_AUDIT']
    atomic_create_json(base / 'artifact-index.json', {'artifacts': local_mirrored,
        'remote_only_trace_objects': remote_only_trace_objects,
        'trace_auditor_receipt': ({'path': str((base / 'trace-auditor-receipt.json').relative_to(root)),
            'sha256': digest(base / 'trace-auditor-receipt.json')} if auditor_proof is not None else None)})
    archive_complete = (observation.get('archive_complete') is True
        and bool(local_mirrored or remote_only_trace_objects)
        and (auditor_proof is None or auditor_proof.get('byte_verification_complete') is True))
    if helper_capture is not None:
        archive_complete = archive_complete and helper_capture['archive_complete'] and helper_capture['resources_complete']
    valid = timed_call('observation_qualification', qualify, request, observation, platform, archive_complete=archive_complete)
    valid['trace_complete'] = valid['trace_complete'] and independent_trace_complete
    helper_resource_audit = observation.get('helper_capture', {}).get('resource_identity_audit')
    if helper_resource_audit is not None and helper_resource_audit.get('complete') is not True:
        valid['qualification_errors'].append('HELPER_RESOURCE_IDENTITY_INVALID')
        valid['benchmark_eligible'] = False
    helper_retention_audit = observation.get('helper_capture', {}).get('retention_integrity_audit')
    if helper_retention_audit is not None and helper_retention_audit.get('complete') is not True:
        valid['qualification_errors'].append('HELPER_RAW_RETENTION_INVALID')
        valid['benchmark_eligible'] = False
    if request['trace_enabled'] and observation.get('query_success') and observation.get('trace_identity_coverage', {}).get('complete') is not True:
        if partial_audit_not_run:
            valid['qualification_errors'].append('TRACE_ARCHIVE_AUDIT_INCOMPLETE')
            valid['benchmark_eligible'] = False
        else:
            valid['qualification_errors'].append('TRACE_IDENTITY_COVERAGE_INVALID')
            valid['benchmark_eligible'] = False
    if request['trace_enabled'] and not valid['trace_complete']:
        valid['benchmark_eligible'] = False
    cleanup_complete = (helper_capture['final_workspace_cleanup'] if helper_capture is not None
                        else receipt_observation.get('final_workspace_cleanup') is True)
    if not cleanup_complete:
        valid['cleanup_success'] = False
        valid['benchmark_eligible'] = False
    if round_trip is None:
        valid['benchmark_eligible'] = False
    observation.update(valid)
    observation['correctness_success'] = valid['query_correct']
    observation['prediction_receipt_sha256'] = dispatch['prediction_receipt_sha256']
    observation['dispatch_started_utc_ns'] = dispatch['dispatch_started_utc_ns']
    postplan = observation.get('feature_snapshots', {}).get('postplan', {})
    from plan_diff import compare_plan_snapshots
    original_snapshot = load_original_plan_snapshot(root, request['preinvoke_snapshot'])
    comparison = timed_call('original_to_worker_plan_diagnostic', compare_plan_snapshots, original_snapshot, postplan)
    comparison_path = base / 'plan-comparison.json'
    atomic_create_json(comparison_path, comparison)
    annotate_plan_parity(observation, request['preinvoke_snapshot'], comparison,
                         str(comparison_path.relative_to(root)), digest(comparison_path))
    fault_result = validate_fault_outcome(cell.get('fault_case'), observation) if block == 'faults' else None
    outcome = {'record_type': 'OUTCOME', 'schema_version': 3, 'block': block, 'cell_id': cell['cell_id'],
               'attempt_id': attempt_id, 'observation': observation, 'qualification': valid, 'platform': platform,
               'controller_round_trip_ns': round_trip, 'invoke_function_error': response.get('FunctionError'),
               'cohort': state.cohort(observation, valid['benchmark_eligible']),
               'artifact_index_path': str((base / 'artifact-index.json').relative_to(root)), 'fault_validation': fault_result}
    if partial_audit_not_run and 'TRACE_ARCHIVE_AUDIT_INCOMPLETE' in valid['qualification_errors']:
        outcome['observation']['trace_archive_incomplete'] = {
            'code': 'TRACE_ARCHIVE_AUDIT_INCOMPLETE',
            'trace_audit': {'path': str((base / 'trace-audit.json').relative_to(root)),
                            'sha256': digest(base / 'trace-audit.json')},
            'artifact_index': {'path': str((base / 'artifact-index.json').relative_to(root)),
                               'sha256': digest(base / 'artifact-index.json')},
            'trace_auditor_receipt': ({'path': str((base / 'trace-auditor-receipt.json').relative_to(root)),
                                       'sha256': digest(base / 'trace-auditor-receipt.json')}
                                      if auditor_proof is not None else None),
            'trace_integrity_status': 'NOT_RUN', 'full_get_proof_complete': False,
            'scope': 'Query/correctness evidence is settled; archival byte/identity audit did not run or remained partial. This outcome is ineligible and does not classify trace contents as invalid.'}
    timed_call('outcome_ledger_fsync', append_jsonl, path, outcome); state.consume(outcome)
    maintain_settled_cache(root, config, s3, base, request, outcome)
    archive_only_partial = (valid['qualification_errors'] == ['TRACE_ARCHIVE_AUDIT_INCOMPLETE']
                            and partial_audit_not_run and observation.get('query_success') is True
                            and valid.get('query_correct') is True)
    if block != 'faults' and ((valid['qualification_errors'] and not archive_only_partial)
                              or (observation.get('query_success') and not valid['query_correct'])):
        raise ValueError('STOP_CAMPAIGN_IDENTITY_OR_CORRECTNESS_FAILURE')
    return outcome


def trace_audit_is_not_run(audited, auditor_proof=None):
    """Recognize only a trace audit that did not run; parser findings stay fatal."""
    if not isinstance(audited, dict) or audited.get('complete') is not False:
        return False
    if audited.get('trace_integrity_status') != 'NOT_RUN':
        return False
    if audited.get('errors') != ['TRACE_AUDIT_NOT_RUN']:
        return False
    coverage = audited.get('identity_coverage')
    if not isinstance(coverage, dict) or coverage.get('complete') is not False:
        return False
    if coverage.get('errors') != ['TRACE_AUDIT_NOT_RUN']:
        return False
    if audited.get('full_get_proof_complete') is not False:
        return False
    if auditor_proof is None:
        return True
    return (auditor_proof.get('trace_integrity_status') == 'NOT_RUN'
            and auditor_proof.get('byte_verification_complete') is False
            and auditor_proof.get('trace_audit') in (None, audited))


def _partial_audit_outcome_shape(outcome):
    observation = outcome.get('observation', {})
    qualification = outcome.get('qualification', {})
    return (outcome.get('record_type') == 'OUTCOME'
        and observation.get('query_success') is True
        and qualification.get('query_correct') is True
        and observation.get('correctness_success') is True
        and observation.get('trace_complete') is False
        and qualification.get('trace_complete') is False
        and observation.get('archive_complete') is False
        and qualification.get('archive_complete') is False
        and qualification.get('identity_complete') is True
        and qualification.get('platform_join_complete') is True
        and qualification.get('cleanup_success') is True
        and qualification.get('collector_s3_capture_complete') is True
        and qualification.get('benchmark_eligible') is False
        and observation.get('trace_index', {}).get('complete') is True
        and observation.get('trace_index', {}).get('enabled') is True)


def is_partial_audit_incomplete_outcome(root, outcome, dispatch=None):
    """Validate the narrowly typed, attempt-bound archive-only failure alias.

    This lets later bounded attempts continue after an audit service failed to
    run, while the original outcome remains ineligible and any real trace
    parser or worker identity error remains a hard stop.
    """
    root = Path(root).resolve()
    try:
        if not _partial_audit_outcome_shape(outcome):
            return False
        errors = outcome['qualification'].get('qualification_errors')
        if not isinstance(errors, list):
            return False
        attempt_id = outcome['attempt_id']
        request = None
        base = None
        if dispatch is not None:
            request_path = contained(root, dispatch['request_path'])
            if digest(request_path) != dispatch.get('request_sha256'):
                return False
            request = json.loads(request_path.read_text())
            base = request_path.parent
            if (dispatch.get('attempt_id') != attempt_id or request.get('attempt_id') != attempt_id
                    or request.get('block') != outcome.get('block')
                    or request.get('cell_id') != outcome.get('cell_id')):
                return False
        artifact_index_path = contained(root, outcome['artifact_index_path'])
        if base is None:
            base = artifact_index_path.parent
            request_path = base / 'request.json'
            if not request_path.is_file():
                return False
            request = json.loads(request_path.read_text())
        if artifact_index_path != base / 'artifact-index.json':
            return False
        if request.get('attempt_id') != attempt_id or request.get('artifact_prefix') is None:
            return False
        index = json.loads(artifact_index_path.read_text())
        trace_audit_path = base / 'trace-audit.json'
        if not trace_audit_path.is_file():
            return False
        trace_audit = json.loads(trace_audit_path.read_text())
        if not trace_audit_is_not_run(trace_audit):
            return False
        if errors == ['TRACE_ARCHIVE_AUDIT_INCOMPLETE']:
            diagnostic = outcome['observation'].get('trace_archive_incomplete')
            if not isinstance(diagnostic, dict) or diagnostic.get('code') != 'TRACE_ARCHIVE_AUDIT_INCOMPLETE':
                return False
            if diagnostic.get('trace_audit') != {
                    'path': str(trace_audit_path.relative_to(Path(root))), 'sha256': digest(trace_audit_path)}:
                return False
            if diagnostic.get('artifact_index') != {
                    'path': str(artifact_index_path.relative_to(Path(root))), 'sha256': digest(artifact_index_path)}:
                return False
            if diagnostic.get('trace_integrity_status') != 'NOT_RUN' or diagnostic.get('full_get_proof_complete') is not False:
                return False
        elif errors == ['TRACE_IDENTITY_COVERAGE_INVALID']:
            # Historical outcomes predate the typed archive-only diagnosis.
            coverage = outcome['observation'].get('trace_identity_coverage', {})
            if coverage.get('complete') is not False or coverage.get('errors') != ['TRACE_AUDIT_NOT_RUN']:
                return False
        else:
            return False
        receipt_ref = index.get('trace_auditor_receipt')
        if not isinstance(receipt_ref, dict):
            return False
        receipt_path = contained(root, receipt_ref.get('path', ''))
        if receipt_path != base / 'trace-auditor-receipt.json' or digest(receipt_path) != receipt_ref.get('sha256'):
            return False
        receipt = json.loads(receipt_path.read_text())
        if (receipt.get('byte_verification_complete') is not False
                or receipt.get('trace_integrity_status') != 'NOT_RUN'
                or receipt.get('trace_audit') not in (None, trace_audit)):
            return False
        if errors == ['TRACE_ARCHIVE_AUDIT_INCOMPLETE']:
            if outcome['observation']['trace_archive_incomplete'].get('trace_auditor_receipt') != {
                    'path': str(receipt_path.relative_to(Path(root))), 'sha256': digest(receipt_path)}:
                return False
        session = receipt.get('session_id')
        job_number = receipt.get('job_number')
        manifest_sha = receipt.get('manifest_sha256')
        if (not isinstance(session, str) or not session or type(job_number) is not int
                or not isinstance(manifest_sha, str) or len(manifest_sha) != 64
                or any(char not in '0123456789abcdef' for char in manifest_sha)):
            return False
        rows = index.get('remote_only_trace_objects')
        proof_objects = receipt.get('objects')
        if not isinstance(rows, list) or not isinstance(proof_objects, list):
            return False
        prefix = request['artifact_prefix'].rstrip('/') + '/trace/'
        chunks = outcome['observation'].get('trace_index', {}).get('chunks')
        if not isinstance(chunks, list) or not chunks:
            return False
        expected_chunks = {}
        for chunk in chunks:
            if (not isinstance(chunk, dict) or not isinstance(chunk.get('filename'), str)
                    or Path(chunk['filename']).name != chunk['filename']
                    or not isinstance(chunk.get('sha256'), str) or type(chunk.get('bytes')) is not int):
                return False
            key = prefix + chunk['filename']
            if key in expected_chunks:
                return False
            expected_chunks[key] = chunk
        proof_trace_keys = set()
        for proof_object in proof_objects:
            if not isinstance(proof_object, dict):
                return False
            key = proof_object.get('key')
            if (not isinstance(key, str) or not key.startswith(request['artifact_prefix'].rstrip('/') + '/')
                    or proof_object.get('bucket') != request.get('artifact_bucket')
                    or proof_object.get('verification') != 'DOWNLOADED_FULL_OBJECT_SHA256'
                    or not isinstance(proof_object.get('sha256'), str)
                    or type(proof_object.get('bytes')) is not int):
                return False
            if key.endswith('.gtrace'):
                expected_chunk = expected_chunks.get(key)
                if (expected_chunk is None or key in proof_trace_keys
                        or proof_object.get('sha256') != expected_chunk.get('sha256')
                        or proof_object.get('bytes') != expected_chunk.get('bytes')):
                    return False
                proof_trace_keys.add(key)
        if len(proof_trace_keys) >= len(expected_chunks):
            return False
        observed_keys = set()
        for row in rows:
            source = row.get('source', {})
            verification = row.get('remote_verification', {})
            session_ref = row.get('auditor_session', {})
            key = source.get('key')
            expected_chunk = expected_chunks.get(key)
            if (row.get('storage') != 'REMOTE_ONLY' or row.get('local_path') is not None
                    or row.get('local_sha256') is not None or row.get('local_bytes') is not None
                    or source.get('key') != verification.get('key')
                    or not isinstance(source.get('key'), str) or not source['key'].startswith(prefix)
                    or verification.get('verification') != 'DOWNLOADED_FULL_OBJECT_SHA256'
                    or verification.get('bucket') != request.get('artifact_bucket')
                    or not isinstance(verification.get('sha256'), str)
                    or type(verification.get('bytes')) is not int
                    or expected_chunk is None or key in observed_keys
                    or verification.get('sha256') != expected_chunk.get('sha256')
                    or verification.get('bytes') != expected_chunk.get('bytes')
                    or session_ref.get('session_id') != session
                    or session_ref.get('job_number') != job_number
                    or session_ref.get('manifest_sha256') != manifest_sha
                    or session_ref.get('audit_request_id') != receipt.get('audit_request_id')):
                return False
            observed_keys.add(key)
        if observed_keys != proof_trace_keys:
            return False
        return True
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        return False


def close_auditor_after_partial_outcome(auditor, outcome):
    """Do not let session teardown hide a durable, explicitly partial outcome."""
    if auditor is None:
        return None
    try:
        end = auditor.close()
        if outcome is None:
            return {'state': 'CLOSED'}
        return {'state': 'CLOSED_AFTER_INCOMPLETE_AUDIT_OUTCOME',
                'session_end_state': end.get('status') if isinstance(end, dict) else None}
    except Exception as error:
        if outcome is None:
            raise
        return {'state': 'CLOSE_FAILED_AFTER_DURABLE_INCOMPLETE_AUDIT_OUTCOME',
                'error_type': type(error).__name__}


def partial_audit_close_pause(root, block, attempted, close_status):
    return {'block': block, 'state': 'PAUSED_PARTIAL_ARCHIVE_AUDITOR_CLOSE',
            'reason': 'DURABLE_OUTCOME_RECORDED_BUT_AUDITOR_SESSION_CLOSE_NOT_CONFIRMED',
            'retry_allowed': False, 'new_attempts': attempted,
            'archive_audit_closure': close_status,
            'artifact_paths': [ledger_path(root, block)] if ledger_path(root, block).exists() else []}


@controller_step('terminal_failure_settlement')
def settle_function_failure(root, block, cell, state, base, request, dispatch, response, payload, log, round_trip, config=None, s3=None):
    """A final Lambda error is evidence of failure, never a fabricated worker row."""
    ids = set(re.findall(r'(?:REPORT|START|END) RequestId:\s*([a-zA-Z0-9-]+)', log))
    payload_request = payload.get('requestId', payload.get('request_id'))
    request_id = next(iter(ids)) if len(ids) == 1 else payload_request if not ids else None
    if payload_request and request_id != payload_request:
        raise ValueError('FUNCTION_FAILURE_REQUEST_ID_CONFLICT')
    platform = platform_report(log, request_id)
    if config is not None:
        platform = reconcile_platform_report(root, config, base, dispatch, request['spec']['memory_mb'], request_id, log)
    text = (json.dumps(payload) + '\n' + log).lower()
    error_type = payload.get('errorType') if isinstance(payload, dict) else None
    if isinstance(error_type, str) and error_type.casefold().startswith('extension.'):
        category = 'TELEMETRY_EXTENSION_FAILURE'
    elif 'task timed out after' in text or 'sandbox.timedout' in text or re.search(r'\bstatus:\s*timeout\b', text):
        category = 'TIMEOUT'
    elif 'runtime.outofmemory' in text:
        category = 'OOM'
    else:
        category = 'RUNTIME_FAILURE_UNCLASSIFIED'
    deployment = dispatch.get('deployment_identity', {})
    correlated = (platform.get('join_complete') is True and platform.get('memory_mb') == request['spec']['memory_mb']
        and response.get('ExecutedVersion') == deployment.get('version') and bool(deployment.get('package_sha256')))
    observation = {'schema_version': 3, 'controller_terminal_failure': True, 'request_id': request_id,
        'ids': {key: request[key] for key in ('campaign_id', 'block', 'cell_id', 'attempt_id')},
        'spec': request['spec'], 'spec_provenance': 'DISPATCH_CONFIGURATION_PLATFORM_MEMORY_JOIN',
        'worker_identities': None, 'expected_identities': request['expected_identities'],
        'feature_snapshots': {'preinvoke': request['preinvoke_snapshot']},
        'query_success': False, 'correctness_success': False, 'trace_complete': False, 'archive_complete': False,
        'stages_ns': {}, 'failure': {'category': category, 'stage': 'PLATFORM_TERMINAL_NO_WORKER_RECORD',
            'raw_lambda_payload': payload, 'classification_basis': 'Explicit final Lambda payload/REPORT only; generic exit is not proof of OOM.'}}
    valid = {'benchmark_eligible': False, 'query_correct': False, 'trace_complete': False, 'archive_complete': False,
        'identity_complete': False, 'failure_identity_complete': correlated, 'platform_join_complete': platform.get('join_complete') is True,
        'qualification_errors': [], 'missing_worker_observation': True}
    observation.update(valid)
    salvage = timed_call('failed_attempt_orphan_salvage', salvage_attempt_artifacts, root, config, s3, base, request) if config is not None and s3 is not None else {'artifacts': [], 'status': 'SALVAGE_NOT_AVAILABLE', 'archive_complete': False}
    if config is not None and s3 is not None and request.get('application_timing_contract'):
        from application_timing import CONTRACT, ingest as ingest_application_completion
        try:
            completed = timed_call('failed_application_completion_recovery', ingest_application_completion,
                root, config, request, {}, observation, base, s3, mirror_artifact)
            if completed is not None:
                salvage['artifacts'].append(completed)
        except Exception as error:
            observation['application_timing_audit'] = {
                'contract': CONTRACT, 'measurement_complete': False, 'remote_archive_complete': False,
                'model_partition_complete': False,
                'availability': 'INVALID' if isinstance(error, ValueError) else 'LOST_ON_TERMINATION',
                'errors': [{'type': type(error).__name__, 'message': str(error)}],
                'scope': 'Terminal failures may lack a completed application future. No zero duration or replacement invocation.'}
            atomic_create_json(base / 'application-timing-unavailable.json', observation['application_timing_audit'])
    observation['orphan_salvage'] = {key: value for key, value in salvage.items() if key != 'artifacts'}
    index = base / 'artifact-index.json'; atomic_create_json(index, {'artifacts': salvage['artifacts'],
        'status': 'WORKER_DID_NOT_RETURN_ARCHIVE_RECEIPT', 'salvage_record_path': salvage.get('salvage_record_path'),
        'archive_complete': False, 'trace_complete': False})
    outcome = {'record_type': 'OUTCOME', 'schema_version': 3, 'block': block, 'cell_id': cell['cell_id'],
        'attempt_id': dispatch['attempt_id'], 'observation': observation, 'qualification': valid,
        'platform': platform, 'controller_round_trip_ns': round_trip, 'invoke_function_error': response['FunctionError'],
        'cohort': 'excluded', 'artifact_index_path': str(index.relative_to(Path(root)))}
    timed_call('outcome_ledger_fsync', append_jsonl, ledger_path(root, block), outcome); state.consume(outcome)
    if config is not None and s3 is not None:
        maintain_settled_cache(root, config, s3, base, request, outcome)
    return outcome


def execute_attempt(root, config, block, cell, state, client, s3, deployment, auditor=None,
                    worker_selection=None, readiness_epoch_generation=None,
                    readiness_generation_index=None, readiness_epoch_context=None,
                    current_generation_auditor_selection=None, current_generation_index_sha256=None,
                    generation_bridge=None, main_generation_deployment=None):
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
            if config.get('campaign_id') == 'lambda-granular-v3-capture-r10':
                from runtime99_controller_bridge import assert_runtime99_bridge_locked
                timed_call('runtime99_controller_bridge_dispatch_lock', assert_runtime99_bridge_locked,
                           root, config, readiness_epoch_generation, readiness_generation_index,
                           deployment, generation_bridge, block,
                           main_deployment=main_generation_deployment,
                           worker_selection=worker_selection, cell=cell, block=block)
            if current_generation_auditor_selection is not None:
                timed_call('current_generation_auditor_dispatch_selector', assert_current_generation_auditor_selection,
                           root, config, block, cell, readiness_epoch_generation,
                           current_generation_index_sha256, current_generation_auditor_selection)
            if calibration_epoch_requested(root, block, config):
                from calibration_epoch_admission import admit_dispatch
                timed_call('calibration_epoch_dispatch_admission', admit_dispatch, root, config, cell, deployment)
            if (block == 'readiness'
                    and config.get('campaign_id') == 'lambda-granular-v3-capture-r10'):
                from readiness_budget_epoch_admission import admit_readiness_dispatch
                timed_call('readiness_budget_epoch_dispatch_admission', admit_readiness_dispatch,
                           root, config, cell, deployment, readiness_epoch_generation,
                           readiness_generation_index, readiness_epoch_context)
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


def storage_guard_catalog(root, block):
    """Freeze a block's headroom policy from earlier readiness/stress observations."""
    root = Path(root); path = root / 'evidence/orders' / (block + '-storage-guard.json')
    if path.exists():
        return json.loads(path.read_text())
    maxima = {}; sources = []
    for source_block in ('readiness', 'stress'):
        source = ledger_path(root, source_block)
        if not source.exists():
            continue
        sources.append({'path': str(source.relative_to(root)), 'sha256': digest(source)})
        for row in read_records(source):
            if row['record_type'] != 'OUTCOME' or not row.get('qualification', {}).get('identity_complete'):
                continue
            obs = row.get('observation', {}); spec = obs.get('spec', {}); total = 0; seen = set()
            for node in obs.get('nodes', []):
                for metric in node.get('metrics', []):
                    if metric.get('variant') != 'SpilledBytes' or metric.get('unit') != 'bytes' or metric.get('availability') != 'MEASURED':
                        continue
                    value = metric.get('value'); identity = (node.get('node_id'), metric.get('partition_id'), json.dumps(metric.get('labels', []), sort_keys=True))
                    if identity in seen or isinstance(value, bool) or not str(value).isdigit():
                        raise ValueError('SPILL_METRIC_IDENTITY_OR_VALUE_INVALID')
                    seen.add(identity); total += int(value)
            if all(key in spec for key in ('query', 'scale_factor', 'target_partitions')):
                key = f"{spec['query']}-sf{spec['scale_factor']}-n{spec['target_partitions']}"
                maxima[key] = max(maxima.get(key, 0), total)
    result = {'schema_version': 3, 'block': block, 'default_bytes': 64 * 1024 ** 2,
        'source_ledgers': sources, 'max_observed_cumulative_spilled_bytes': maxima,
        'allowance_bytes': {key: max(64 * 1024 ** 2, (value * 3 + 1) // 2) for key, value in maxima.items()},
        'semantics': '1.5 times maximum observed sum of native cumulative SpilledBytes, at least64MiB; conservative capacity reservation, not measured peak spill or model feature. Frozen per block; engine memory pool unchanged.'}
    atomic_create_json(path, result)
    return result


def unexpected_recorder_failure(block, outcome):
    """Use explicit recorder loss or a terminal failure requiring review."""
    if block == 'faults' or outcome.get('record_type') not in ('OUTCOME', 'RESOLUTION'):
        return None
    observation = outcome.get('observation', {})
    if terminal_failure_requires_review(observation):
        return {'attempt_id': outcome['attempt_id'], 'cell_id': outcome['cell_id'],
                'signals': ['TERMINAL_FAILURE_REQUIRES_REVIEW'],
                'recorded_failure_reasons': [],
                'query_success': observation.get('query_success'),
                'qualification_errors': outcome.get('qualification', {}).get('qualification_errors', []),
                'attempted_events': None, 'written_events': None, 'rejected_events': None}
    trace = observation.get('trace_index')
    # Deliberate instrumentation-off attempts and absent summaries are distinct.
    if not isinstance(trace, dict) or trace.get('enabled') is not True:
        return None
    reasons = trace.get('failure_reasons', [])
    signals = []
    if reasons:
        signals.append('RECORDER_REPORTED_FAILURE')
    if trace.get('complete') is False:
        signals.append('RECORDER_REPORTED_INCOMPLETE')
    def count(name):
        value = trace.get(name)
        return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None
    rejected, attempted, written = (count(name) for name in ('rejected_events', 'attempted_events', 'written_events'))
    if rejected is not None and rejected > 0:
        signals.append('RECORDER_REJECTED_EVENTS')
    if attempted is not None and written is not None and attempted != written:
        signals.append('RECORDER_EVENT_COUNT_MISMATCH')
    if not signals:
        return None
    return {'attempt_id': outcome['attempt_id'], 'cell_id': outcome['cell_id'],
            'signals': signals, 'recorded_failure_reasons': reasons,
            'query_success': observation.get('query_success'),
            'qualification_errors': outcome.get('qualification', {}).get('qualification_errors', []),
            'attempted_events': attempted, 'written_events': written, 'rejected_events': rejected}


def has_extension_terminal_error(observation):
    failure = observation.get('failure') or {}
    payload = failure.get('raw_lambda_payload')
    error_type = payload.get('errorType') if isinstance(payload, dict) else None
    return isinstance(error_type, str) and error_type.casefold().startswith('extension.')


def terminal_failure_requires_review(observation):
    if observation.get('controller_terminal_failure') is not True:
        return False
    category = (observation.get('failure') or {}).get('category')
    return category not in {'OOM', 'TIMEOUT'} or has_extension_terminal_error(observation)


def exact_recovery_pause_result(root, block, failure, new_attempts, existing=False, close_status=None):
    """Preserve failed captures and charges; require a fresh scoped decision."""
    return {'block': block, 'state': 'PAUSED_EXACT_RECOVERY_REVIEW',
            'reason': 'EXACT_RECOVERY_SUBSEQUENT_FAILURE_REQUIRES_FRESH_REVIEW',
            'retry_allowed': False, 'source': 'EXISTING_LEDGER' if existing else 'JUST_SETTLED_ATTEMPT',
            'new_attempts': new_attempts, 'failure': failure,
            'archive_audit_closure': close_status, 'artifact_paths': [ledger_path(root, block)]}


def recorder_pause_result(root, block, failure, new_attempts, existing=False, settlement_error=None):
    """A settled failure consumes its cap and requires a reviewed new capture; no retry."""
    result = {'block': block, 'state': 'PAUSED_RECORDER_FAILURE',
              'reason': 'EXPLICIT_SETTLED_RECORDER_FAILURE_REQUIRES_REVIEW',
              'retry_allowed': False, 'source': 'EXISTING_LEDGER' if existing else 'JUST_SETTLED_ATTEMPT',
              'artifact_paths': [ledger_path(root, block)]}
    if block == 'reserve':
        # Integrity status can stop the capture without revealing sealed outcomes.
        result['integrity_only'] = True
    else:
        result.update(new_attempts=new_attempts, recorder_failure=failure)
        if settlement_error is not None:
            result['settlement_error'] = {'type': type(settlement_error).__name__, 'message': str(settlement_error)}
    return result


def require_no_unresolved_query_dispatches(root, config):
    """Prevent any new query until all current-root non-reserve dispatches settle."""
    root = Path(root)
    blocks = config.get('blocks')
    if not isinstance(blocks, dict):
        raise RuntimeError('QUERY_BLOCK_CONFIGURATION_INVALID')
    pending = {}
    scanned = []
    for name in sorted(blocks):
        if name == 'reserve':
            continue
        if not isinstance(name, str) or not re.fullmatch(r'[a-z][a-z0-9_-]*', name):
            raise RuntimeError('QUERY_BLOCK_NAME_INVALID')
        path = ledger_path(root, name)
        try:
            relative = path.relative_to(root)
        except ValueError:
            raise RuntimeError('QUERY_LEDGER_PATH_ESCAPE:' + name) from None
        current = root
        parts = relative.parts
        for index, part in enumerate(parts):
            current = current / part
            try:
                component = current.lstat()
            except FileNotFoundError:
                break
            if stat.S_ISLNK(component.st_mode):
                raise RuntimeError('QUERY_LEDGER_SYMLINK_COMPONENT:' + name)
            if index < len(parts) - 1 and not stat.S_ISDIR(component.st_mode):
                raise RuntimeError('QUERY_LEDGER_NON_DIRECTORY_COMPONENT:' + name)
        records = read_records(path)
        dispatches = {}
        outcomes = set()
        for row in records:
            if not isinstance(row, dict):
                raise RuntimeError('QUERY_LEDGER_RECORD_INVALID:' + name)
            kind = row.get('record_type')
            attempt = row.get('attempt_id')
            cell_id = row.get('cell_id')
            if (kind not in ('DISPATCH', 'OUTCOME', 'RESOLUTION')
                    or not isinstance(attempt, str) or not attempt
                    or row.get('block') != name
                    or not isinstance(cell_id, str) or not cell_id):
                raise RuntimeError('QUERY_LEDGER_RECORD_INVALID:' + name)
            if kind == 'DISPATCH':
                if attempt in dispatches:
                    raise RuntimeError('QUERY_LEDGER_DUPLICATE_DISPATCH:' + name)
                dispatches[attempt] = row
            else:
                if (attempt not in dispatches or attempt in outcomes
                        or row.get('cell_id') != dispatches[attempt].get('cell_id')):
                    raise RuntimeError('QUERY_LEDGER_ORPHAN_OR_DUPLICATE_SETTLEMENT:' + name)
                outcomes.add(attempt)
        unsettled = sorted(set(dispatches) - outcomes)
        if unsettled:
            pending[name] = unsettled
        scanned.append(name)
    if pending:
        raise RuntimeError('UNRESOLVED_INVOCATION_REQUIRES_RECONCILIATION:'
                           + json.dumps(pending, sort_keys=True, separators=(',', ':')))
    return {'scanned_blocks': scanned, 'unresolved': {}}


def run_block(root, config, block, limit=None):
    root = Path(root)
    from recovery_activation import require_activation
    require_activation(root, config, block)
    require_no_unresolved_query_dispatches(root, config)
    verify_sources(root)
    order = json.loads((root / 'evidence/orders' / (block + '.json')).read_text())
    records = read_records(ledger_path(root, block)); attempted = 0
    states = {c['cell_id']: CellState(config['blocks'][block], [r for r in records if r['cell_id'] == c['cell_id']], cell_id=c['cell_id']) for c in order}
    if any(s.pending for s in states.values()):
        raise RuntimeError('UNRESOLVED_INVOCATION_REQUIRES_RECONCILIATION')
    from deployment_generation import load_generation_index
    worker_package = build_artifact_path(root, 'worker_package_path', 'worker.zip')
    layer_package = None if platform_capture_mode(config) in ('cloudwatch_only', 'telemetry_api_internal') else build_artifact_path(root, 'telemetry_layer_path', 'telemetry-layer.zip')
    generation, generation_bridge = resolve_operation_generation(root, config, worker_package, layer_package, purpose=block)
    deployment = load_generation_index(generation, config)
    current_auditor_selection = select_current_generation_auditor_mode(root, config, block)
    current_auditor_index_sha256 = None
    if current_auditor_selection is not None:
        from deployment_generation import generation_index_path
        current_auditor_index_sha256 = digest(generation_index_path(generation))
        expected_generation = {
            'source_freeze_sha256': generation.source_freeze_sha256,
            'build_manifest_sha256': generation.build_manifest_sha256,
            'worker_package_sha256': generation.worker_package_sha256,
            'telemetry_layer_sha256': generation.telemetry_layer_sha256,
            'function_prefix': generation.function_prefix,
        }
        if (current_auditor_selection.get('current_generation') != expected_generation
                or current_auditor_selection.get('deployment_index_sha256') != current_auditor_index_sha256):
            raise RuntimeError('CURRENT_GENERATION_AUDITOR_SELECTION_GENERATION_MISMATCH')
    readiness_epoch_context = None
    if (block == 'readiness'
            and config.get('campaign_id') == 'lambda-granular-v3-capture-r10'):
        from readiness_budget_epoch_admission import prepare_readiness_context
        readiness_epoch_context = prepare_readiness_context(root, config, generation, deployment,
                                                             deployment['functions'][next(i for i,row in enumerate(deployment['functions']) if row.get('memory_mb') == 10240)])
    role_selections = {}
    role_bindings = None
    output_role = None
    if block == 'auxiliary':
        from worker_roles import load_output_role, select_worker_role
        workloads = json.loads((root / 'config/workloads.json').read_text())
        main_identity = {'source_freeze_sha256': generation.source_freeze_sha256,
                         'build_manifest_sha256': generation.build_manifest_sha256,
                         'worker_package_sha256': generation.worker_package_sha256,
                         'telemetry_layer_sha256': generation.telemetry_layer_sha256,
                         'telemetry_layer_arn': (deployment.get('telemetry_layer') or {}).get('arn')}
        from auxiliary_roles import load_auxiliary_roles, role_bindings_for_order
        main_by_memory = {row['memory_mb']: row for row in deployment['functions']}
        output_role, t_role = load_auxiliary_roles(root, config, workloads, main_identity,
            main_by_memory, load_output_role, select_worker_role)
        role_selections = role_bindings_for_order(order, workloads, main_by_memory,
            output_role, t_role, select_worker_role)
        role_bindings = role_selections

    # Keep one fully validated epoch local to this operation. Projection and
    # state selection below perform no I/O, mutation or external boundary.
    epoch = calibration_epoch_view(root, config, block, order, records, generation)
    if epoch is not None:
        cohort = _cohort_from_validated_calibration_epoch(epoch)
    else:
        cohort = deployment_generation_cohort(root, config, block, order, records,
            require_restart_review=True, generation_override=generation,
            generation_bridge=generation_bridge, role_bindings=role_bindings,
            readiness_context=readiness_epoch_context)
    current_attempt_ids = cohort['current_attempt_ids'] if cohort else None
    if current_attempt_ids is not None:
        states = {c['cell_id']: CellState(config['blocks'][block],
                    [r for r in records if r['cell_id'] == c['cell_id']], current_attempt_ids, cell_id=c['cell_id']) for c in order}
    if epoch is not None:
        states = epoch.states
    from q18_unavailable import approved_unavailable
    unavailable_controls = approved_unavailable(root, config, block, records)
    unavailable_attempts = {aid for item in unavailable_controls.values() for aid in item['attempt_ids']}
    reviewed_capacity_losses = set()
    from q18_n1_crash_recovery import (ATTEMPT as n1_anchor, CELL as n1_cell,
        REVIEW_PATH as n1_review, subsequent_failure as n1_subsequent_failure)
    n1_recovery_policy = False
    if (block == 'overhead' and config.get('campaign_id') == 'lambda-granular-v3-capture-r10'
            and (root / n1_review).exists() and n1_cell not in unavailable_controls):
        anchors = [r for r in records if r.get('record_type') == 'OUTCOME'
                   and r.get('block') == block and r.get('cell_id') == n1_cell
                   and r.get('attempt_id') == n1_anchor]
        if len(anchors) != 1 or not reviewed_recorder_capacity_loss(
                root, config, block, anchors[0], records):
            raise ValueError('EXACT_N1_RECOVERY_SOURCE_BOUND_ANCHOR_REQUIRED')
        n1_recovery_policy = True
        reviewed_capacity_losses.add(n1_anchor)
        failure = n1_subsequent_failure(records, block, config['campaign_id'])
        if failure is not None:
            return exact_recovery_pause_result(root, block, failure, 0, existing=True)
    from q18_on_crash_recovery import (ATTEMPT as on_anchor, CELL as on_cell,
        REVIEW_PATH as on_review, subsequent_failure)
    on_recovery_policy = False
    if (block == 'overhead' and config.get('campaign_id') == 'lambda-granular-v3-capture-r10'
            and (root / on_review).exists() and on_cell not in unavailable_controls):
        anchors = [r for r in records if r.get('record_type') == 'OUTCOME'
                   and r.get('block') == block and r.get('cell_id') == on_cell
                   and r.get('attempt_id') == on_anchor]
        if len(anchors) != 1 or not reviewed_recorder_capacity_loss(
                root, config, block, anchors[0], records):
            raise ValueError('EXACT_RECOVERY_SOURCE_BOUND_ANCHOR_REQUIRED')
        on_recovery_policy = True
        reviewed_capacity_losses.add(on_anchor)
        failure = subsequent_failure(records, block, config['campaign_id'])
        if failure is not None:
            return exact_recovery_pause_result(root, block, failure, 0, existing=True)
    for record in records:
        if (current_attempt_ids is not None and record.get('attempt_id') not in current_attempt_ids):
            continue
        failure = unexpected_recorder_failure(block, record)
        if failure is not None:
            if (record.get('attempt_id') in reviewed_capacity_losses
                    or record.get('attempt_id') in unavailable_attempts
                    or reviewed_recorder_capacity_loss(root, config, block, record, records)):
                reviewed_capacity_losses.add(record['attempt_id'])
            else:
                return recorder_pause_result(root, block, failure, 0, existing=True)
    from output_classifier_recovery import reviewed_classifier_failure
    dispatch_by_attempt = {r.get('attempt_id'): r for r in records if r.get('record_type') == 'DISPATCH'}
    if block != 'faults' and any(
            (current_attempt_ids is None or r.get('attempt_id') in current_attempt_ids)
            and (r.get('qualification', {}).get('qualification_errors') or
                 (r.get('observation', {}).get('query_success')
                  and r.get('qualification', {}).get('query_correct') is False) or
                 terminal_failure_requires_review(r.get('observation', {})))
            and r.get('attempt_id') not in reviewed_capacity_losses
            and not reviewed_classifier_failure(root, config, block, r, records)
            and not is_partial_audit_incomplete_outcome(
                root, r, dispatch_by_attempt.get(r.get('attempt_id')))
            for r in records if r['record_type'] == 'OUTCOME'):
        raise RuntimeError('BLOCK_CONTAINS_IDENTITY_OR_CORRECTNESS_FAILURE; source/campaign must be reviewed before continuing')
    session, client, s3, _ = session_clients(config)
    from remote_archive import CacheHoldError, enabled
    if enabled(config):
        try:
            # A crash after OUTCOME but before cache registration must be recovered
            # from that same attempt, never by another invocation.
            for record in records:
                if record.get('record_type') != 'OUTCOME':
                    continue
                index = contained(root, record['artifact_index_path'])
                base = index.parent
                request = json.loads((base / 'request.json').read_text())
                maintain_settled_cache(root, config, s3, base, request, record, enforce=False)
            from remote_archive import enforce_cache
            enforce_cache(root, config)
        except CacheHoldError:
            return cache_pause_result(root, block, 0)
    by_memory = {r['memory_mb']: r for r in deployment['functions']}
    for memory, row in by_memory.items():
        actual = client.get_function_configuration(FunctionName=row['function_name'], Qualifier=row['version'])
        validate_function(actual, function_config(config, memory, row['package_sha256'], row['telemetry_layer_arn'], row['telemetry_layer_sha256'], generation.function_prefix), row['package_sha256'])
    if output_role is not None:
        from worker_roles import verify_output_runtime_configuration
        for memory, row in output_role['functions'].items():
            actual = client.get_function_configuration(FunctionName=row['function_name'], Qualifier=row['version'])
            verify_output_runtime_configuration(actual, {
                'role': 'output', 'deployment': row,
                'package_sha256': output_role['manifest']['package_sha256']})
    guards = storage_guard_catalog(root, block)
    auditor = create_archive_auditor_client(root, config, session, block,
        current_generation_selection=current_auditor_selection)
    guard_path = root / 'evidence/orders' / (block + '-storage-guard.json')
    guard_sha = digest(guard_path)
    # Reserve counts can be used for integrity/cap checks without exposing its outcomes.
    total_dispatch = shared_dispatch_count(root, config)
    last_partial_audit_outcome = None
    for cell in order:
        if (current_auditor_selection is not None
                and current_auditor_selection.get('mode') == 'LOCAL_FULL_GET_BOOTSTRAP'
                and cell.get('cell_id') != current_auditor_selection.get('cell_id')):
            return {'block': block, 'state': 'LOCAL_FULL_GET_BOOTSTRAP_CELL_BOUNDARY',
                    'new_attempts': attempted, 'campaign_admission': False,
                    'artifact_paths': [ledger_path(root, block)]}
        key = f"{cell['query']}-sf{cell['scale_factor']}-n{cell['target_partitions']}"
        cell['spill_allowance_bytes'] = guards['allowance_bytes'].get(key, guards['default_bytes'])
        cell['resource_guard'] = {'spill_allowance_bytes': cell['spill_allowance_bytes'], 'catalog_sha256': guard_sha,
            'catalog_path': str(guard_path.relative_to(root)), 'lookup': key, 'semantics': guards['semantics']}
        state = states[cell['cell_id']]
        if cell['cell_id'] in unavailable_controls:
            continue
        if epoch is not None and epoch.complete(cell['cell_id']):
            continue
        while state.can_dispatch():
            if limit is not None and attempted >= limit:
                break
            stop = stop_requested(root, config)
            if stop:
                close_status = close_auditor_after_partial_outcome(auditor, last_partial_audit_outcome)
                if close_status and close_status['state'] == 'CLOSE_FAILED_AFTER_DURABLE_INCOMPLETE_AUDIT_OUTCOME':
                    return partial_audit_close_pause(root, block, attempted, close_status)
                return {'block': block, 'state': 'STOP_REQUESTED', 'stop_request': stop,
                    'new_attempts': attempted, 'archive_audit_closure': close_status,
                    'artifact_paths': [ledger_path(root, block)] if ledger_path(root, block).exists() else []}
            budget = assert_dispatch_budget(root, config, block)
            total_dispatch = budget['total_dispatches']
            worker_selection = role_selections.get(cell['cell_id'])
            if block == 'auxiliary' and worker_selection is None:
                raise ValueError('AUXILIARY_ROLE_NOT_QUALIFIED')
            previous_outcomes = set(state.outcomes)
            settlement_error = None
            try:
                attempt_kwargs = {'auditor': auditor, 'worker_selection': worker_selection}
                if config.get('campaign_id') == 'lambda-granular-v3-capture-r10':
                    attempt_kwargs.update(
                        readiness_epoch_generation=generation,
                        readiness_generation_index=deployment,
                        readiness_epoch_context=readiness_epoch_context,
                        current_generation_auditor_selection=current_auditor_selection,
                        current_generation_index_sha256=current_auditor_index_sha256,
                        generation_bridge=generation_bridge,
                        main_generation_deployment=by_memory[cell["memory_mb"]])
                outcome = execute_attempt(root, config, block, cell, state, client, s3,
                                          (worker_selection['deployment'] if worker_selection else by_memory[cell['memory_mb']]),
                                          **attempt_kwargs)
            except CacheHoldError:
                settled = [row for identity, row in state.outcomes.items() if identity not in previous_outcomes]
                if len(settled) > 1:
                    raise
                settled_dispatch = (state.dispatches.get(settled[0].get('attempt_id'))
                                    if len(settled) == 1 else None)
                partial = settled[0] if len(settled) == 1 and is_partial_audit_incomplete_outcome(
                    root, settled[0], settled_dispatch or dispatch_by_attempt.get(settled[0].get('attempt_id'))) else last_partial_audit_outcome
                close_status = close_auditor_after_partial_outcome(auditor, partial)
                if close_status and close_status['state'] == 'CLOSE_FAILED_AFTER_DURABLE_INCOMPLETE_AUDIT_OUTCOME':
                    return partial_audit_close_pause(root, block, attempted + len(settled), close_status)
                return cache_pause_result(root, block, attempted + len(settled))
            except ValueError as error:
                # Settlement can flag trace identity coverage after its OUTCOME is
                # durable. Preserve that error while returning the same stop state.
                if str(error) != 'STOP_CAMPAIGN_IDENTITY_OR_CORRECTNESS_FAILURE':
                    if auditor is not None:
                        auditor.close()
                    raise
                settled = [row for identity, row in state.outcomes.items() if identity not in previous_outcomes]
                if len(settled) != 1 or unexpected_recorder_failure(block, settled[0]) is None:
                    if auditor is not None:
                        auditor.close()
                    raise
                outcome = settled[0]; settlement_error = error
            except BaseException:
                if auditor is not None:
                    auditor.close()
                raise
            attempted += 1; total_dispatch += 1
            if is_partial_audit_incomplete_outcome(
                    root, outcome, state.dispatches.get(outcome.get('attempt_id'))
                    or dispatch_by_attempt.get(outcome.get('attempt_id'))):
                last_partial_audit_outcome = outcome
            if on_recovery_policy and outcome.get('cell_id') == on_cell:
                failure = subsequent_failure(records + [outcome], block, config['campaign_id'])
                if failure is not None:
                    close_status = close_auditor_after_partial_outcome(auditor, last_partial_audit_outcome)
                    if close_status and close_status['state'] == 'CLOSE_FAILED_AFTER_DURABLE_INCOMPLETE_AUDIT_OUTCOME':
                        return partial_audit_close_pause(root, block, attempted, close_status)
                    return exact_recovery_pause_result(root, block, failure, attempted,
                                                       close_status=close_status)
            if n1_recovery_policy and outcome.get('cell_id') == n1_cell:
                failure = n1_subsequent_failure(records + [outcome], block, config['campaign_id'])
                if failure is not None:
                    close_status = close_auditor_after_partial_outcome(auditor, last_partial_audit_outcome)
                    if close_status and close_status['state'] == 'CLOSE_FAILED_AFTER_DURABLE_INCOMPLETE_AUDIT_OUTCOME':
                        return partial_audit_close_pause(root, block, attempted, close_status)
                    return exact_recovery_pause_result(root, block, failure, attempted,
                                                       close_status=close_status)
            failure = unexpected_recorder_failure(block, outcome)
            if failure is not None:
                close_status = close_auditor_after_partial_outcome(auditor, last_partial_audit_outcome)
                if close_status and close_status['state'] == 'CLOSE_FAILED_AFTER_DURABLE_INCOMPLETE_AUDIT_OUTCOME':
                    return partial_audit_close_pause(root, block, attempted, close_status)
                return recorder_pause_result(root, block, failure, attempted, settlement_error=settlement_error)
            if (current_auditor_selection is not None
                    and current_auditor_selection.get('mode') == 'LOCAL_FULL_GET_BOOTSTRAP'):
                try:
                    refreshed = select_current_generation_auditor_mode(root, config, block)
                except Exception as error:
                    stop_state = current_generation_auditor_bootstrap_stop(error)
                    if stop_state is None:
                        raise
                    return {'block': block, 'state': stop_state, 'new_attempts': attempted,
                            'campaign_admission': False, 'selector_error': str(error),
                            'artifact_paths': [ledger_path(root, block)]}
                if (refreshed is None or refreshed.get('mode') != 'LOCAL_FULL_GET_BOOTSTRAP'
                        or refreshed.get('cell_id') != current_auditor_selection.get('cell_id')):
                    return {'block': block, 'state': 'BOOTSTRAP_SELECTOR_CHANGED_REQUIRES_RERUN',
                            'new_attempts': attempted, 'campaign_admission': False,
                            'artifact_paths': [ledger_path(root, block)]}
                current_auditor_selection = refreshed
        if (current_auditor_selection is not None
                and current_auditor_selection.get('mode') == 'LOCAL_FULL_GET_BOOTSTRAP'):
            return {'block': block, 'state': 'LOCAL_FULL_GET_BOOTSTRAP_PENDING',
                    'new_attempts': attempted, 'campaign_admission': False,
                    'remaining_dispatches_for_cell': current_auditor_selection.get('remaining_dispatches_for_cell'),
                    'artifact_paths': [ledger_path(root, block)]}
        if limit is not None and attempted >= limit:
            break
    close_status = close_auditor_after_partial_outcome(auditor, last_partial_audit_outcome)
    if close_status and close_status['state'] == 'CLOSE_FAILED_AFTER_DURABLE_INCOMPLETE_AUDIT_OUTCOME':
        return partial_audit_close_pause(root, block, attempted, close_status)
    complete = all(cid in unavailable_controls or (epoch.complete(cid) if epoch is not None else s.complete) or len(s.dispatches) >= s.definition['cap'] for cid, s in states.items())
    if block == 'reserve':
        return {'block': block, 'state': 'CAPTURE_COMPLETE' if complete else 'PARTIAL', 'integrity_only': True,
                'artifact_paths': [ledger_path(root, block)]}
    if block == 'faults':
        final = read_records(ledger_path(root, block))
        passed = sum(r.get('fault_validation', {}).get('passed') is True for r in final if r['record_type'] == 'OUTCOME')
        return {'block': block, 'state': 'CAPTURE_COMPLETE' if complete and passed == 16 else 'EXPECTED_FAILURE_VALIDATION_INCOMPLETE',
                'attempts': sum(r['record_type'] == 'DISPATCH' for r in final), 'expected_failures_validated': passed,
                'artifact_paths': [ledger_path(root, block)],
                'scope': 'Controlled faults only; does not prove actual OOM or AWS timeout behavior.'}
    return {'block': block, 'state': 'CAPTURE_COMPLETE' if complete else 'PARTIAL', 'new_attempts': attempted,
            'archive_audit_closure': close_status,
            'artifact_paths': [ledger_path(root, block)],
            'completed_cells': sum(epoch.complete(cid) if epoch is not None else s.complete for cid,s in states.items()),
            'reviewed_unavailable_controls': unavailable_controls,
            'capture_completion_status': ('COMPLETE_WITH_REVIEWED_UNAVAILABLE_CONTROL'
                if complete and unavailable_controls else 'COMPLETE' if complete else 'PARTIAL'),
            'original_full_matched_comparison_satisfied': not bool(unavailable_controls) if complete else False,
            'carried_complete_cells': len(epoch.carried) if epoch is not None else 0,
            'exhausted_cells': sum(not (epoch.complete(cid) if epoch is not None else s.complete) and len(s.dispatches) >= s.definition['cap'] for cid,s in states.items())}


def validate_fault_outcome(case, observation):
    if case not in FAULT_CASES:
        raise ValueError('UNKNOWN_FROZEN_FAULT_CASE')
    failure = observation.get('failure') or {}
    stage = failure.get('stage', '')
    message = str(failure.get('message', '')).lower()
    checks = {
        'checksum_mismatch': not observation.get('query_success') and stage == 'input_verify' and 'checksum' in message,
        'input_corruption': not observation.get('query_success') and stage == 'input_verify',
        'storage_guard': not observation.get('query_success') and 'storage' in message,
        'trace_cap': observation.get('trace_complete') is False and any('CAP' in x or 'BUDGET' in x for x in observation.get('trace_index', {}).get('failure_reasons', [])),
        'collector_sink_failure': observation.get('trace_complete') is False and any('SINK' in x for x in observation.get('trace_index', {}).get('failure_reasons', [])),
        'incorrect_reference': observation.get('query_success') is True and observation.get('correctness_success') is False,
        'missing_object': not observation.get('query_success') and stage == 's3_transfer',
        'reference_hash_mismatch': not observation.get('query_success') and stage == 'reference_load' and 'hash' in message,
    }
    return {'case': case, 'passed': bool(checks[case]), 'stage_observed': stage,
            'classification': 'INJECTED_CONTRACT_VALIDATION', 'benchmark_sample': False}


def resolve_attempt(root, block, attempt_id, proof_path, config=None):
    """Proof is immutable evidence, never an operator assertion that silence means failure."""
    root = Path(root); proof_path = Path(proof_path)
    proof = json.loads(proof_path.read_text())
    records = read_records(ledger_path(root, block))
    dispatch = next((r for r in records if r['record_type'] == 'DISPATCH' and r['attempt_id'] == attempt_id), None)
    if not dispatch or any(r['record_type'] in ('OUTCOME', 'RESOLUTION') and r['attempt_id'] == attempt_id for r in records):
        raise ValueError('NOT_AN_UNRESOLVED_ATTEMPT')
    request_path = contained(root, dispatch['request_path'])
    if digest(request_path) != dispatch['request_sha256'] or proof.get('attempt_id') != attempt_id:
        raise ValueError('ORIGINAL_DISPATCH_REQUEST_CHANGED')
    base = request_path.parent
    request = json.loads(request_path.read_text())
    if proof.get('kind') in ('FINAL_INVOKE_RESPONSE', 'FINAL_WORKER_ARTIFACT'):
        if config is None:
            raise ValueError('RECOVERY_CONFIG_REQUIRED')
        current_auditor_selection = select_current_generation_auditor_mode(root, config, block)
        session, _, s3, _ = session_clients(config)
        if config.get('campaign_id') == 'lambda-granular-v3-capture-r10':
            auditor = create_archive_auditor_client(root, config, session, block,
                current_generation_selection=current_auditor_selection)
        else:
            auditor = create_archive_auditor_client(root, config, session, block)
        if proof['kind'] == 'FINAL_INVOKE_RESPONSE':
            payload_path = base / 'invoke-response.bin'; metadata_path = base / 'invoke-metadata.json'
            if digest(payload_path) != proof.get('response_sha256') or digest(metadata_path) != proof.get('metadata_sha256'):
                raise ValueError('FINAL_RESPONSE_PROOF_HASH_MISMATCH')
            payload = payload_path.read_bytes(); metadata = json.loads(metadata_path.read_text())
        else:
            # Derive the only allowable final key from the frozen dispatch. No arbitrary proof URL.
            key = request['artifact_prefix'] + '/observation.json'
            response = s3.get_object(Bucket=request['artifact_bucket'], Key=key)
            data = response['Body'].read(); sha = hashlib.sha256(data).hexdigest()
            if response.get('Metadata', {}).get('sha256') != sha:
                raise ValueError('FINAL_WORKER_OBJECT_HASH_MISMATCH')
            obs = json.loads(data)
            for identity in ('attempt_id', 'cell_id', 'block', 'campaign_id'):
                if obs.get(identity) != request[identity]:
                    raise ValueError('FINAL_WORKER_IDENTITY_MISMATCH')
            payload = json.dumps({'artifact': {'bucket': request['artifact_bucket'], 'key': key, 'sha256': sha,
                                              'bytes': len(data), 'version_id': response.get('VersionId')},
                                  'final_workspace_cleanup': None, 'recovery_source': 'FINAL_WORKER_ARTIFACT'}).encode()
            prior_tail = (base / 'platform-tail.log').read_bytes() if (base / 'platform-tail.log').exists() else b''
            metadata = {'LogResult': base64.b64encode(prior_tail).decode()}
            atomic_create(base / 'recovered-response.bin', payload)
            atomic_create_json(base / 'recovery-evidence.json', {'kind': proof['kind'], 'proof_sha256': digest(proof_path),
                'worker_final_object_sha256': sha, 'request_sha256': dispatch['request_sha256'],
                'controller_round_trip_status': 'UNKNOWN_IF_NOT_PERSISTED', 'final_cleanup_status': 'UNKNOWN'})
        cell = next(c for c in json.loads((root / 'evidence/orders' / (block + '.json')).read_text()) if c['cell_id'] == dispatch['cell_id'])
        state = CellState(config['blocks'][block], [r for r in records if r['cell_id'] == cell['cell_id']], cell_id=cell['cell_id'])
        timing_path = base / 'invoke-controller-timing.json'
        timing = json.loads(timing_path.read_text())['controller_round_trip_ns'] if timing_path.exists() else None
        settlement_error = None
        try:
            with ControllerTimings(base, attempt_id, operation='reconcile_without_reinvoke').activate():
                outcome = settle_response(root, config, block, cell, state, s3, base, request, dispatch, metadata, payload, timing,
                                          auditor=auditor)
        except BaseException as error:
            settlement_error = error
            raise
        finally:
            if auditor is not None:
                try:
                    auditor.close()
                except BaseException as close_error:
                    # A close failure cannot replace a settlement/cache error or undo a durable OUTCOME.
                    close_receipt = base / ('recovery-auditor-close-error-' + uuid.uuid4().hex + '.json')
                    try:
                        atomic_create_json(close_receipt, {'attempt_id': attempt_id,
                            'operation': 'reconcile_without_reinvoke', 'error_type': type(close_error).__name__,
                            'settlement_error_type': type(settlement_error).__name__ if settlement_error is not None else None,
                            'worker_reinvoked': False, 'attempt_cap_refunded': False})
                    except BaseException as receipt_error:
                        close_error.add_note('AUDITOR_CLOSE_RECEIPT_FAILED:' + type(receipt_error).__name__)
                    if settlement_error is None:
                        raise
                    settlement_error.add_note('AUDITOR_CLOSE_FAILED:' + type(close_error).__name__)
        return {'resolved': attempt_id, 'recovery': proof['kind'], 'cohort': outcome['cohort'], 'attempt_cap_refunded': False}
    response_path = contained(root, proof['response_path'])
    if response_path != (base / 'aws-error-response.json').resolve():
        raise ValueError('REJECTION_PROOF_MUST_BELONG_TO_DISPATCH')
    response = json.loads(response_path.read_text())
    if digest(response_path) != proof.get('response_sha256') or proof.get('attempt_id') != attempt_id:
        raise ValueError('RESOLUTION_PROOF_IDENTITY')
    code = response.get('Error', {}).get('Code')
    status = response.get('ResponseMetadata', {}).get('HTTPStatusCode')
    if code not in ('AccessDeniedException', 'ResourceNotFoundException', 'InvalidParameterValueException', 'TooManyRequestsException') or status not in (400, 403, 404, 429):
        raise ValueError('NOT_DEFINITE_INVOCATION_REJECTION')
    row = {'record_type': 'RESOLUTION', 'block': block, 'cell_id': dispatch['cell_id'], 'attempt_id': attempt_id,
           'cohort': 'excluded', 'outcome': 'DEFINITE_REJECTION_NO_EXECUTION', 'qualification': {'benchmark_eligible': False},
           'proof_path': str(proof_path.resolve()), 'proof_sha256': digest(proof_path), 'attempt_cap_refunded': False}
    append_jsonl(ledger_path(root, block), row)
    return {'resolved': attempt_id, 'attempt_cap_refunded': False}


def export_block(root, block, output, unseal=None):
    root = Path(root); path = ledger_path(root, block)
    assert_readable(path, root, unseal=unseal)
    rows = []; source_sha = digest(path); records = read_records(path)
    config = json.loads((root / 'config/campaign.json').read_text())
    order = json.loads((root / 'evidence/orders' / (block + '.json')).read_text())
    cohort = deployment_generation_cohort(root, config, block, order, records, require_restart_review=True)
    current_attempt_ids = cohort['current_attempt_ids'] if cohort else None
    epoch = calibration_epoch_view(root, config, block, order, records)
    from q18_unavailable import approved_unavailable
    unavailable_controls = approved_unavailable(root, config, block, records)
    terminal = cell_terminal_states(config['blocks'][block], order, records, current_attempt_ids, epoch_view=epoch, unavailable_controls=unavailable_controls)
    for record in records:
        if record['record_type'] not in ('OUTCOME', 'RESOLUTION'):
            continue
        obs = record.get('observation', {}); flags = record.get('qualification', {})
        feature = obs.get('feature_snapshots', {}).get('preinvoke', {})
        is_current_generation = current_attempt_ids is None or record.get('attempt_id') in current_attempt_ids
        row = dict(schema_version=3, campaign_id=obs.get('campaign_id', config['campaign_id']), block=block, cell_id=record['cell_id'], attempt_id=record['attempt_id'],
                   cohort=record.get('cohort'), request_id=obs.get('request_id'),
                   features=feature, feature_snapshots=obs.get('feature_snapshots', {}), stages_ns=obs.get('stages_ns', {}), nodes=obs.get('nodes', []),
                   spec=obs.get('spec', {}), outer_stage_names=obs.get('outer_stage_names'), identities=obs.get('identities'),
                   application_timing_contract=config.get('application_timing_contract'),
                   application_completion=obs.get('application_completion'),
                   application_completion_provenance=obs.get('application_completion_provenance'),
                   application_timing_audit=obs.get('application_timing_audit'),
                   model_stages_ns=obs.get('model_stages_ns'), model_outer_stage_names=obs.get('model_outer_stage_names'),
                   model_target_boundary=obs.get('model_target_boundary'),
                   correctness_success=obs.get('correctness_success'), prediction_receipt_sha256=obs.get('prediction_receipt_sha256'),
                   dispatch_started_utc_ns=obs.get('dispatch_started_utc_ns'), plan_parity_status=obs.get('plan_parity_status'),
                   plan_fingerprint_parity_status=obs.get('plan_fingerprint_parity_status'),
                   postplan=obs.get('feature_snapshots', {}).get('postplan'), query_success=obs.get('query_success'),
                   failure=obs.get('failure'), platform=record.get('platform'),
                   controller_round_trip_ns=record.get('controller_round_trip_ns'),
                   legacy_v2_checkpoint_ns=obs.get('legacy_v2_checkpoint_ns'), plan_comparison=obs.get('plan_comparison'),
                   platform_capture=obs.get('platform_capture'),
                   source_ledger=str(path.relative_to(root)), source_sha256=source_sha,
                   cell_terminal_status=terminal[record['cell_id']]['terminal_status'],
                   cell_feasibility_status=terminal[record['cell_id']]['feasibility_status'],
                   deployment_generation_status='CURRENT' if is_current_generation else 'HISTORICAL_REVIEWED',
                   deployment_generation_identity=cohort['identity'] if cohort else None,
                   restart_review_sha256=cohort['restart_review_sha256'] if cohort else None,
                   **flags, **obs.get('spec', {}))
        if epoch is not None:
            row.update(epoch.export_flags(record))
            row['scientific_benchmark_eligible'] = bool(flags.get('benchmark_eligible') and record['attempt_id'] in epoch.scientific_attempt_ids())
        if not is_current_generation:
            row['historical_benchmark_eligible'] = row.get('benchmark_eligible')
            row['benchmark_eligible'] = False
        rows.append(row)
    atomic_create(output, b''.join(json.dumps(r, separators=(',', ':'), allow_nan=False).encode() + b'\n' for r in rows))
    terminal_path = Path(output).with_suffix('.cells.json')
    atomic_create_json(terminal_path, {'block': block, 'source_sha256': source_sha, 'cells': terminal})
    provenance_path = Path(output).with_suffix('.provenance.json')
    provenance_inputs = [path, root / 'evidence/orders' / (block + '.json')]
    if cohort:
        provenance_inputs.extend([root / 'evidence/source/freeze.json', root / 'evidence/build/manifest.json',
                                  build_artifact_path(root, 'worker_package_path', 'worker.zip')])
        if cohort['identity']['telemetry_layer_sha256'] is not None:
            provenance_inputs.append(build_artifact_path(root, 'telemetry_layer_path', 'telemetry-layer.zip'))
        if cohort['restart_review_sha256']:
            provenance_inputs.append(root / 'evidence/reviews/deployment-generation-restarts' / (block + '.json'))
    transform_modules = ['controller.py', 'plan_diff.py', 'rust_debug.py', 'operations.py', 'actions.py']
    from q18_n1_crash_recovery import ATTEMPT as n1_attempt, BASE as n1_base, REVIEW_PATH as n1_review
    if block == 'overhead' and any(r.get('attempt_id') == n1_attempt for r in records) and (root / n1_review).is_file():
        transform_modules.extend(['q18_n1_crash_recovery.py', 'q18_crash_recovery.py'])
        binding_path = root / (n1_base + 'recovery-preservation-binding-v1.json')
        provenance_inputs.extend([root / n1_review, binding_path])
        binding = json.loads(binding_path.read_bytes())
        provenance_inputs.extend(root / ref['path'] for ref in binding['evidence'].values())
    from q18_on_crash_recovery import ATTEMPT as on_attempt, BASE as on_base, REVIEW_PATH as on_review
    if block == 'overhead' and any(r.get('attempt_id') == on_attempt for r in records) and (root / on_review).is_file():
        transform_modules.extend(['q18_on_crash_recovery.py', 'q18_crash_recovery.py'])
        provenance_inputs.extend([root / on_review,
            root / (on_base + 'owner-approval-20261113.json'),
            root / (on_base + 'proposed-recovery.json')])
        on_proposal = json.loads((root / (on_base + 'proposed-recovery.json')).read_bytes())
        provenance_inputs.extend(root / ref['path'] for ref in on_proposal['evidence'].values())
    if unavailable_controls:
        from q18_unavailable import BASE
        transform_modules.extend(['q18_unavailable.py', 'q18_on_unavailable.py', 'q18_crash_recovery.py'])
        provenance_inputs.extend(root / (BASE + name) for name in (
            'owner-unavailable-approval-20261113.json', 'proposed-unavailable-disposition.json',
            'assessment-and-preservation.json'))
    if 'Q18-sf10-m1769-n2-on' in unavailable_controls:
        from q18_on_unavailable import BASE as unavailable_on_base
        provenance_inputs.extend(root / (unavailable_on_base + name) for name in (
            'owner-on-unavailable-approval-20261114.json', 'proposed-on-unavailable-disposition.json'))
    provenance = derivation_provenance(root, [output, terminal_path], provenance_inputs,
        transform_modules, 'export_block')
    if block == 'reserve':
        from archive import reserve_access_state
        provenance['reserve_consumption'] = reserve_access_state(root)
    atomic_create_json(provenance_path, provenance)
    return {'records': len(rows), 'artifact_paths': [output, terminal_path, provenance_path]}


def cell_terminal_states(control, order, records, eligible_attempt_ids=None, epoch_view=None, unavailable_controls=None):
    result = {}
    for cell in order:
        related = [r for r in records if r['cell_id'] == cell['cell_id']]
        state = CellState(control, related, eligible_attempt_ids, cell_id=cell['cell_id'])
        final = [r for r in related if r['record_type'] == 'OUTCOME']
        categories = Counter((r.get('observation', {}).get('failure') or {}).get('category', 'UNKNOWN') for r in final)
        current_final = [r for r in final if eligible_attempt_ids is None or r.get('attempt_id') in eligible_attempt_ids]
        current_dispatch_count = sum(eligible_attempt_ids is None or attempt_id in eligible_attempt_ids
                                     for attempt_id in state.dispatches)
        if state.pending:
            status, feasibility = 'PENDING_TRANSPORT_OR_ARCHIVE', 'UNKNOWN'
        elif state.complete:
            status, feasibility = 'COMPLETE', 'FEASIBLE_COMPLETE'
        elif len(state.dispatches) < state.definition['cap']:
            status, feasibility = 'INCOMPLETE', 'UNKNOWN'
        else:
            status, feasibility = 'CAP_EXHAUSTED', 'UNKNOWN'
            # Unknown, cold/conditioning, cleanup, correctness, trace and transport failures
            # must not be converted into evidence that the SQL is infeasible.
            resource_failures = {'OOM', 'TIMEOUT', 'STORAGE_EXHAUSTED', 'LOCAL_STORAGE_EXHAUSTED', 'ENGINE_MEMORY_EXHAUSTED'}
            current_categories = {(r.get('observation', {}).get('failure') or {}).get('category', 'UNKNOWN') for r in current_final}
            if (len(current_final) >= 2 and len(current_final) == current_dispatch_count
                    and set(current_categories) <= resource_failures
                    and all((r.get('qualification', {}).get('identity_complete') or r.get('qualification', {}).get('failure_identity_complete'))
                            and r.get('qualification', {}).get('platform_join_complete') for r in current_final)):
                feasibility = 'CONFIRMED_INFEASIBLE_IN_CAPTURE'
        disposition = (unavailable_controls or {}).get(cell['cell_id'])
        if disposition is not None:
            if (state.pending or state.complete
                    or len(state.dispatches) != {'Q18-sf10-m1769-n2-off': 6,
                                                  'Q18-sf10-m1769-n2-on': 3,
                                                  'Q18-sf10-m1769-n1-off': 3}.get(cell['cell_id'])
                    or len(state.dispatches) != disposition.get('charged_attempts')):
                raise ValueError('Q18_UNAVAILABLE_STATE_CONTRADICTION')
            status, feasibility = 'REVIEWED_CAPTURE_UNAVAILABLE', 'REVIEWED_CAPTURE_UNAVAILABLE'
        result[cell['cell_id']] = {'reviewed_unavailable': disposition, 'terminal_status': status, 'feasibility_status': feasibility,
                                   'attempts': len(state.dispatches), 'retained': state.retained,
                                   'failure_counts': dict(categories),
                                   'current_generation_attempts': len(current_final),
                                   'spec': cell,
                                   'limitation': 'Observed frozen settings only; missing data never implies infeasibility.'}
    if epoch_view is not None:
        for cid, row in result.items():
            row['current_runtime_retained'] = row['retained']
            row['scientific_carried_complete_cell'] = cid in epoch_view.carried
            if cid in epoch_view.carried:
                row['terminal_status'] = 'COMPLETE_CARRIED_ORIGINAL_PROOF'
                row['feasibility_status'] = 'FEASIBLE_COMPLETE_ORIGINAL_RUNTIME'
                row['historical_complete_cell_binding'] = epoch_view.carried[cid]
    return result


_RECORDER_REVIEW_REASONS={'REMOTE_PRODUCER_INCOMPLETE','PRODUCER_BACKPRESSURE_TIMEOUT','EVENT_COUNT_MISMATCH'}
def _recorder_review_need(ok,code):
 if not ok:raise ValueError('CAPACITY_REVIEW:'+code)
def _recorder_review_digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def _recorder_review_strict_json(raw):
 def pairs(items):
  obj={}
  for key,value in items:
   _recorder_review_need(key not in obj,'DUPLICATE_JSON_KEY');obj[key]=value
  return obj
 return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda value:_recorder_review_need(False,'NONFINITE_JSON'))
def _recorder_review_assess(dispatch,outcome,request,index,helper,auditor,preservation,raw_evidence):
 objects={'dispatch':dispatch,'outcome':outcome,'request':request,'artifact_index':index,'helper':helper,'auditor':auditor,'preservation':preservation}
 _recorder_review_need(isinstance(raw_evidence,dict) and set(raw_evidence)==set(objects),'RAW_EVIDENCE_SET')
 for key,obj in objects.items():
  _recorder_review_need(type(raw_evidence[key]) is bytes and _recorder_review_digest(_recorder_review_strict_json(raw_evidence[key]))==_recorder_review_digest(obj),'RAW_BINDING:'+key)
 _recorder_review_need(preservation.get('artifact_index_sha256')==hashlib.sha256(raw_evidence['artifact_index']).hexdigest(),'RAW_INDEX_HASH')
 _recorder_review_need(index.get('trace_auditor_receipt',{}).get('sha256')==hashlib.sha256(raw_evidence['auditor']).hexdigest(),'RAW_AUDITOR_HASH')
 _recorder_review_need(outcome.get('observation',{}).get('helper_capture',{}).get('evidence',{}).get('sha256')==hashlib.sha256(raw_evidence['helper']).hexdigest(),'RAW_HELPER_HASH')
 before=_recorder_review_digest(outcome);o=outcome['observation'];q=outcome['qualification'];t=o['trace_index'];aid=outcome['attempt_id']
 _recorder_review_need(dispatch.get('record_type')=='DISPATCH' and outcome.get('record_type')=='OUTCOME','ROW_TYPES')
 _recorder_review_need(all(x.get('attempt_id')==aid for x in [dispatch,request,helper,preservation]),'ATTEMPT_ID')
 _recorder_review_need(all(x.get('block')==outcome['block'] and x.get('cell_id')==outcome['cell_id'] for x in [dispatch,request]),'CELL_BLOCK')
 _recorder_review_need(outcome['block']!='reserve' and request.get('fault_case') is None,'SCOPE')
 prefix=request.get('artifact_prefix')
 _recorder_review_need(isinstance(prefix,str) and not prefix.startswith('/') and PurePosixPath(prefix).as_posix()==prefix and all(part not in ('','.','..') for part in prefix.split('/')) and prefix.endswith('/'+outcome['block']+'/'+outcome['cell_id']+'/'+aid),'ATTEMPT_PREFIX')
 _recorder_review_need(outcome.get('cohort')=='excluded','EXCLUDED_COHORT')
 _recorder_review_need(index['trace_auditor_receipt'].get('path','').endswith('/'+outcome['block']+'/'+outcome['cell_id']+'/'+aid+'/trace-auditor-receipt.json'),'AUDITOR_ATTEMPT_PATH')
 _recorder_review_need(request.get('trace_enabled') is True and t.get('enabled') is True,'TRACE_ENABLED')
 _recorder_review_need(request['expected_identities']['build']==dispatch['deployment_identity']['package_sha256'],'BUILD')
 _recorder_review_need(_recorder_review_digest(o.get('identities'))==_recorder_review_digest(request['expected_identities']) and _recorder_review_digest(o.get('original_identities'))==_recorder_review_digest(request['expected_identities']),'IDENTITY_FIELDS')
 for key in ['query_success','query_correct','correctness_success','identity_complete','platform_join_complete','collector_s3_capture_complete']:
  _recorder_review_need(o.get(key) is True,'OBSERVATION:'+key)
 for key in ['query_correct','identity_complete','platform_join_complete','collector_s3_capture_complete']:
  _recorder_review_need(q.get(key) is True,'QUALIFICATION:'+key)
 for key in ['benchmark_eligible','trace_complete','archive_complete','cleanup_success']:
  _recorder_review_need(o.get(key) is False and q.get(key) is False,'EXCLUSION:'+key)
 _recorder_review_need(o.get('qualification_errors')==q.get('qualification_errors')==['TRACE_ARCHIVE_AUDIT_INCOMPLETE'],'QUALIFICATION_ERRORS')
 _recorder_review_need(o.get('cleanup_errors')==[] and o.get('failure') is None and o.get('controller_terminal_failure') is not True,'OTHER_FAILURE')
 _recorder_review_need(outcome.get('platform',{}).get('join_complete') is True and outcome['platform'].get('request_id')==o.get('request_id')==helper.get('aws_request_id'),'PLATFORM_JOIN')
 _recorder_review_need(t.get('complete') is False and set(t.get('failure_reasons',[]))==_RECORDER_REVIEW_REASONS and len(t['failure_reasons'])==3,'_RECORDER_REVIEW_REASONS')
 for k in ['attempted_events','written_events','rejected_events','configured_producer_wait_ms']:
  _recorder_review_need(type(t.get(k)) is int and 0<=t[k]<2**64,'COUNTER:'+k)
 _recorder_review_need(t['configured_producer_wait_ms']==100,'WAIT')
 _recorder_review_need(t['rejected_events']>0 and t['written_events']>0 and t['attempted_events']==t['written_events']+t['rejected_events'],'COUNTER_BALANCE')
 _recorder_review_need(helper.get('status')=='INCOMPLETE' and helper.get('trace_complete') is False and helper.get('final_workspace_cleanup') is False,'RETAINED_WORKSPACE')
 _recorder_review_need(all(helper.get(k) is True for k in ['archive_complete','resources_complete','declared_resources_complete','worker_prefix_unchanged']),'HELPER_FLAGS')
 for key in ['retention_integrity_audit','resource_identity_audit']:
  _recorder_review_need(helper.get(key,{}).get('complete') is True and helper[key].get('errors')==[],'HELPER_AUDIT:'+key)
 _recorder_review_need(helper['retention_integrity_audit'].get('chunk_count')==len(t['chunks']),'CHUNK_COUNT')
 _recorder_review_need(auditor.get('trace_integrity_status')=='NOT_RUN' and auditor.get('trace_audit') is None,'AUDITOR_STATUS')
 _recorder_review_need(preservation.get('status')=='DECLARED_PARTIAL_EVIDENCE_BYTES_VERIFIED_TRACE_STILL_INCOMPLETE' and preservation.get('trace_complete') is False and preservation.get('benchmark_eligible') is False,'PRESERVATION_STATUS')
 expected={}
 def add(key,sha,size):
  _recorder_review_need(type(size) is int and size>0 and isinstance(key,str) and key.startswith(request['artifact_prefix']+'/'),'OBJECT_IDENTITY')
  _recorder_review_need(not key.startswith('/') and PurePosixPath(key).as_posix()==key and all(part not in ('','.','..') for part in key.split('/')),'OBJECT_PATH')
  _recorder_review_need(isinstance(sha,str) and re.fullmatch('[0-9a-f]{64}',sha) is not None,'OBJECT_HASH')
  _recorder_review_need(key not in expected,'DUPLICATE_DECLARATION');expected[key]=(sha,size)
 for a in index['artifacts']:
  s=a['source'];_recorder_review_need(s.get('bucket',request['artifact_bucket'])==request['artifact_bucket'],'BUCKET');add(s.get('key',s.get('s3_key')),a['sha256'],a['bytes'])
 for ch in t['chunks']:
  _recorder_review_need(type(ch.get('ordinal')) is int and 0<=ch['ordinal']<2048 and ch.get('filename')==f"chunk-{ch['ordinal']:08d}.gtrace",'CHUNK_FILENAME')
  add(request['artifact_prefix']+'/trace/'+ch['filename'],ch['sha256'],ch['bytes'])
 actual={}
 for obj in preservation['objects']:
  key=obj['key'];_recorder_review_need(key not in actual,'DUPLICATE_PROOF');_recorder_review_need(obj.get('verification')=='DOWNLOADED_FULL_OBJECT_SHA256' and obj.get('bucket')==request['artifact_bucket'],'GET_PROOF');actual[key]=(obj['sha256'],obj['bytes'])
 _recorder_review_need(expected==actual,'OBJECT_INVENTORY')
 _recorder_review_need(type(preservation.get('total_bytes')) is int and preservation['total_bytes']==sum(size for sha,size in actual.values()),'PROOF_TOTAL_BYTES')
 _recorder_review_need(type(preservation.get('trace_chunks')) is int and preservation['trace_chunks']==len(t['chunks']),'PROOF_TRACE_CHUNKS')
 _recorder_review_need(_recorder_review_digest(outcome)==before,'OUTCOME_MUTATED')
 return {'status':'ELIGIBLE_FOR_EXPLICIT_REVIEW_ONLY','attempt_id':aid,'raw_evidence_sha256':{key:hashlib.sha256(raw).hexdigest() for key,raw in raw_evidence.items()},'canonical_outcome_sha256':before,'hash_convention':'Dispatch/outcome raw JSON record bytes excluding line delimiter; other evidence complete raw file bytes. Canonical hashes explicitly labelled separately.','trace_complete':False,'benchmark_eligible':False,'dispatch_authorized':False,'caps_changed':False}


def reviewed_recorder_capacity_loss(root, config, block, outcome, records):
    """Acknowledge one preserved, settled loss; never changes cohort or budgets."""
    root = Path(root).resolve()
    if block == 'reserve':
        return False
    from q18_n1_crash_recovery import ATTEMPT as n1_attempt, reviewed_crash as reviewed_n1_crash
    if block == 'overhead' and outcome.get('attempt_id') == n1_attempt:
        return reviewed_n1_crash(root, config, block, outcome, records)
    from q18_on_crash_recovery import ATTEMPT as q18_on_attempt, reviewed_crash as reviewed_on_crash
    if block == 'overhead' and outcome.get('attempt_id') == q18_on_attempt:
        return reviewed_on_crash(root, config, block, outcome, records)
    from q18_crash_recovery import ATTEMPT as q18_attempt, reviewed_crash
    if block == 'overhead' and outcome.get('attempt_id') == q18_attempt:
        return reviewed_crash(root, config, block, outcome)
    aid = outcome.get('attempt_id')
    if not isinstance(aid, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,127}', aid):
        raise ValueError('RECORDER_REVIEW_ATTEMPT_ID')
    rel = f'evidence/reviews/recorder-capacity-loss/{aid}.json'
    path = root / rel
    if not path.exists() and not path.is_symlink():
        return False
    def read_raw(relative, cap=32 * 1024 * 1024):
        if not isinstance(relative, str) or Path(relative).is_absolute() or '..' in Path(relative).parts:
            raise ValueError('RECORDER_REVIEW_PATH')
        candidate = contained(root, relative)
        if not candidate.is_file() or candidate.stat().st_size > cap:
            raise ValueError('RECORDER_REVIEW_FILE_CAP')
        raw = candidate.read_bytes()
        if len(raw) > cap:
            raise ValueError('RECORDER_REVIEW_FILE_CHANGED')
        return raw
    review = _recorder_review_strict_json(read_raw(rel, 256 * 1024))
    if (type(review.get('schema_version')) is not int or review.get('schema_version') != 1
            or review.get('status') != 'ENGINEERING_REVIEWED_SETTLED_CAPTURE_LOSS'
            or review.get('decision') != 'ALLOW_ONLY_ORDINARY_BUDGETED_NEW_ATTEMPTS'
            or review.get('attempt_id') != aid or review.get('block') != block
            or review.get('cell_id') != outcome.get('cell_id')
            or review.get('campaign_id') != config.get('campaign_id')):
        raise ValueError('RECORDER_REVIEW_IDENTITY')
    for name in ('reviewed_utc', 'rationale'):
        if not isinstance(review.get(name), str) or not review[name].strip() or len(review[name]) > 4096:
            raise ValueError('RECORDER_REVIEW_HUMAN_FIELDS')
    from datetime import datetime
    try:
        reviewed_at = datetime.fromisoformat(review['reviewed_utc'].replace('Z', '+00:00'))
        if reviewed_at.utcoffset() is None:
            raise ValueError('timezone required')
    except (TypeError, ValueError) as error:
        raise ValueError('RECORDER_REVIEW_TIMESTAMP') from error
    reviewers = review.get('reviewed_by')
    if (not isinstance(reviewers, list) or len(reviewers) < 2
            or any(not isinstance(x, str) or not x.strip() or len(x) > 256 for x in reviewers)
            or len(set(reviewers)) != len(reviewers)):
        raise ValueError('RECORDER_REVIEW_REVIEWERS')
    for name in ('trace_promoted', 'budget_refunded', 'caps_changed', 'cell_declared_infeasible', 'automatic_future_recovery'):
        if review.get(name) is not False:
            raise ValueError('RECORDER_REVIEW_PROTECTED_CHANGE')
    expected = {'config_sha256': digest(root / 'config/campaign.json'),
                'source_freeze_sha256': digest(root / 'evidence/source/freeze.json'),
                'controller_sha256': digest(Path(__file__))}
    if any(review.get(key) != value for key, value in expected.items()):
        raise ValueError('RECORDER_REVIEW_ACTIVE_SOURCE_OR_CONFIG')
    frozen_config = _recorder_review_strict_json(read_raw('config/campaign.json'))
    wait = frozen_config.get('telemetry_resource_contract', {}).get('recorder', {}).get('producer_wait_ms')
    if type(wait) is not int or wait != 100 or frozen_config.get('campaign_id') != config.get('campaign_id'):
        raise ValueError('RECORDER_REVIEW_FROZEN_WAIT')
    raw_evidence = {}
    pairs = {'DISPATCH': [], 'OUTCOME': []}
    pair_order = []
    with ledger_path(root, block).open('rb') as stream:
        while raw := stream.readline(32 * 1024 * 1024 + 1):
            if len(raw) > 32 * 1024 * 1024 or not raw.endswith(b'\n'):
                raise ValueError('RECORDER_REVIEW_LEDGER_RECORD')
            row = _recorder_review_strict_json(raw)
            if row.get('attempt_id') == aid and row.get('record_type') in pairs:
                pairs[row['record_type']].append((row, raw[:-1]))
                pair_order.append(row['record_type'])
    if any(len(value) != 1 for value in pairs.values()):
        raise ValueError('RECORDER_REVIEW_UNIQUE_SETTLED_PAIR')
    if pair_order != ['DISPATCH', 'OUTCOME']:
        raise ValueError('RECORDER_REVIEW_SETTLEMENT_ORDER')
    dispatch, raw_evidence['dispatch'] = pairs['DISPATCH'][0]
    recorded, raw_evidence['outcome'] = pairs['OUTCOME'][0]
    if _recorder_review_digest(recorded) != _recorder_review_digest(outcome):
        raise ValueError('RECORDER_REVIEW_OUTCOME_CHANGED')
    refs = review.get('evidence_refs')
    if not isinstance(refs, dict) or set(refs) != {'request', 'artifact_index', 'helper', 'auditor', 'preservation'}:
        raise ValueError('RECORDER_REVIEW_REFERENCE_SET')
    base = str(Path(outcome['artifact_index_path']).parent)
    fixed = {'request': base + '/request.json', 'artifact_index': outcome['artifact_index_path'],
             'helper': base + '/helper-capture-join.json', 'auditor': base + '/trace-auditor-receipt.json'}
    docs = {}
    for name, ref in refs.items():
        if not isinstance(ref, dict) or set(ref) != {'path', 'bytes', 'sha256'}:
            raise ValueError('RECORDER_REVIEW_REFERENCE_SHAPE')
        if name in fixed and ref['path'] != fixed[name]:
            raise ValueError('RECORDER_REVIEW_REFERENCE_PATH')
        raw = read_raw(ref['path'])
        if type(ref['bytes']) is not int or ref['bytes'] != len(raw) or hashlib.sha256(raw).hexdigest() != ref['sha256']:
            raise ValueError('RECORDER_REVIEW_REFERENCE_HASH')
        raw_evidence[name] = raw
        docs[name] = _recorder_review_strict_json(raw)
    if (dispatch.get('request_path') != fixed['request']
            or dispatch.get('request_sha256') != hashlib.sha256(raw_evidence['request']).hexdigest()):
        raise ValueError('RECORDER_REVIEW_DISPATCH_REQUEST_BINDING')
    if docs['request']['expected_identities']['config'] != expected['config_sha256']:
        raise ValueError('RECORDER_REVIEW_REQUEST_CONFIG')
    assessment = _recorder_review_assess(dispatch, recorded, docs['request'], docs['artifact_index'],
        docs['helper'], docs['auditor'], docs['preservation'], raw_evidence)
    if review.get('raw_evidence_sha256') != assessment['raw_evidence_sha256']:
        raise ValueError('RECORDER_REVIEW_RAW_EVIDENCE_HASHES')
    if (docs['preservation'].get('query_invoked') is not False
            or docs['preservation'].get('test_fixture_only') is not None):
        raise ValueError('RECORDER_REVIEW_PRESERVATION_PROVENANCE')
    return True
