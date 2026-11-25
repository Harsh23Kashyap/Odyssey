#!/usr/bin/env python3
"""One receipt-producing entry point. Each gate validates evidence, not prose claims."""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sys
import stat
import types
import zipfile
from actions import (atomic_create, atomic_create_json, campaign_lock, digest, json_bytes,
                     render_journal, run_action, subprocess_checked, supersede_json)
from archive import create_manifest, freeze_sources, source_paths, verify_manifest, verify_sources
from controller import (block_ledger_binding, build_artifact_path, cells, deploy, export_block,
                        ledger_path, platform_capture_mode, read_records, resolve_attempt, run_block)

ROOT = Path(__file__).resolve().parents[1]
NATIVE_MAPPING_SOURCES = (
    'vendor/datafusion-physical-plan-50.3.0/src/metrics/value.rs',
    'vendor/datafusion-datasource-parquet-50.3.0/src/metrics.rs',
)
EXTENSION_BUILD_PROFILE = {
    'package': 'edinburgh-granular-v3', 'profile': 'release', 'opt_level': 'z',
    'lto': 'thin', 'codegen_units': 1,
}
BOOTSTRAP_BUILD_PROFILE = {
    'package': 'edinburgh-granular-v3', 'profile': 'release', 'opt_level': 3,
    'lto': 'thin', 'codegen_units': 1,
}
EXTENSION_PROFILE_OVERRIDE = 'profile.release.package."edinburgh-granular-v3".opt-level="z"'
CLOSURE_EVIDENCE_DIRECTORIES = (
    'raw', 'attempts', 'sealed-reserve', 'source', 'build', 'references', 'models',
    'predictions', 'reports', 'derived', 'inputs', 'metadata', 'plans', 'plans-r2',
    'historical', 'historical-import', 'platform', 'orders', 'qualification',
    'validation', 'model-inputs', 'sources', 'dependencies', 'deployment', 'budget', 'receipts',
    'reviews', 'operations', 'state', 'calibration', 'discovery', 'confirmation', 'remote-cache',
)
SUPPLEMENTAL_PUBLIC_Q_INDEX = 'evidence/qualification/supplemental-archive-index-v1.json'
SUPPLEMENTAL_PUBLIC_Q_INDEX_KIND = 'SUPPLEMENTAL_PUBLIC_Q_ARTIFACT_INDEX_V1'
SUPPLEMENTAL_PUBLIC_Q_MAX_INDEX_BYTES = 64 * 1024 * 1024
SUPPLEMENTAL_PUBLIC_Q_MAX_ENTRIES = 100000
SUPPLEMENTAL_PUBLIC_Q_MAX_BYTES = 64 * 1024 * 1024 * 1024


def normalize_command_output(argv):
    normalized = list(argv or [])
    try:
        index = normalized.index('-o')
        normalized[index + 1] = '<output>'
    except (ValueError, IndexError):
        pass
    return normalized


def telemetry_resource_contract(config, root=ROOT):
    contract = config.get('telemetry_resource_contract', {})
    recorder, extension, combined = (contract.get(key, {}) for key in ('recorder', 'extension', 'combined_telemetry_rss'))
    manifest_ref = config.get('telemetry_memory_pool_manifest', {})
    relative_manifest = Path(manifest_ref.get('path', ''))
    if relative_manifest.is_absolute() or '..' in relative_manifest.parts:
        raise ValueError('TELEMETRY_MEMORY_POOL_MANIFEST_PATH_INVALID')
    root = Path(root).resolve()
    manifest_path = root / relative_manifest
    if (manifest_path.is_symlink() or not manifest_path.resolve().is_relative_to(root)
            or not manifest_ref.get('path') or not manifest_path.is_file()
            or digest(manifest_path) != manifest_ref.get('sha256')):
        raise ValueError('TELEMETRY_MEMORY_POOL_MANIFEST_MISSING_OR_CHANGED')
    manifest = json.loads(manifest_path.read_text())
    allocation_ref = config.get('telemetry_allocation_contract', {})
    allocation_relative = Path(allocation_ref.get('path', ''))
    if allocation_relative.is_absolute() or '..' in allocation_relative.parts:
        raise ValueError('TELEMETRY_ALLOCATION_CONTRACT_PATH_INVALID')
    allocation_path = root / allocation_relative
    if (allocation_path.is_symlink() or not allocation_path.resolve().is_relative_to(root)
            or not allocation_ref.get('path') or not allocation_path.is_file()
            or digest(allocation_path) != allocation_ref.get('sha256')):
        raise ValueError('TELEMETRY_ALLOCATION_CONTRACT_MISSING_OR_CHANGED')
    allocation = json.loads(allocation_path.read_text())
    strict_gate_state = 'NOT_MET'
    class_rows = manifest.get('classes', [])
    caps = {row.get('id'): row.get('limit_bytes') for row in class_rows
            if isinstance(row, dict)}
    expected_caps = {'worker_fixed_heap':16*1024**2,'helper_rlimit_as':40*1024**2,
                     'unassigned_headroom':8*1024**2}
    accounting = manifest.get('accounting_model', {})
    nested = manifest.get('nested_limits', {})
    if (manifest.get('schema_version') != 2
            or manifest.get('policy_id') != 'lambda-granular-v3-remote-helper-pool-v2'
            or manifest.get('total_budget_bytes') != 64*1024**2
            or manifest.get('physical_rss_hard_cap') is not False or caps != expected_caps
            or sum(caps.values()) != manifest.get('total_budget_bytes')
            or manifest.get('strict_64_mib_allocation_gate') != strict_gate_state
            or manifest.get('producer_wait_ms') != 100):
        raise ValueError('TELEMETRY_MEMORY_POOL_MANIFEST_INVALID')
    expected_nested = {'worker_producer_arena_bytes':4*1024**2,
                       'helper_rust_global_alloc_bytes':31*1024**2,
                       'shared_ring_mapping_bytes':1_052_672,
                       'shared_ring_slots':4096,'shared_ring_record_bytes':176,
                       'trace_protocol_version':1}
    if (accounting.get('worker_fixed_heap_bytes') != 16*1024**2
            or accounting.get('helper_rlimit_as_bytes') != 40*1024**2
            or accounting.get('helper_rust_global_alloc_cap_bytes') != 31*1024**2
            or accounting.get('producer_arena_bytes') != 4*1024**2
            or accounting.get('producer_arena_is_nested_in_worker_heap') is not True
            or accounting.get('shared_ring_mapping_bytes') != 1_052_672
            or accounting.get('shared_ring_is_counted_once') is not True
            or accounting.get('shared_ring_is_inside_helper_rlimit_as') is not True
            or accounting.get('total_envelope_bytes') != 56*1024**2
            or accounting.get('unassigned_headroom_bytes') != 8*1024**2
            or nested != expected_nested):
        raise ValueError('TELEMETRY_MEMORY_POOL_NESTED_LIMITS_INVALID')
    if (allocation.get('schema_version') != 2
            or allocation.get('contract_id') != 'lambda-granular-v3-remote-helper-telemetry-allocation-v1'
            or allocation.get('combined_allocation_cap_bytes') != 64*1024**2
            or allocation.get('accounting_envelope_bytes') != 56*1024**2
            or allocation.get('unassigned_headroom_bytes') != 8*1024**2
            or allocation.get('worker_arena_cap_bytes') != 16*1024**2
            or allocation.get('worker_producer_arena_bytes') != 4*1024**2
            or allocation.get('helper_process_rlimit_as_bytes') != 40*1024**2
            or allocation.get('external_extension_rust_heap_cap_bytes') != 31*1024**2
            or allocation.get('shared_ring_mapping_bytes') != 1_052_672
            or allocation.get('safety_reserve_bytes') != 8*1024**2
            or allocation.get('trace_protocol_version') != 1
            or allocation.get('ring_slots') != 4096
            or allocation.get('ring_record_bytes') != 176
            or allocation.get('producer_wait_ms') != 100
            or allocation.get('physical_rss_hard_cap') is not False
            or allocation.get('qualification_policy') != 'REQUIRED_BEFORE_READINESS_DEPLOYMENT'
            or allocation.get('qualification_receipt_path') != 'evidence/qualification/telemetry-allocation-x86.json'
            or allocation.get('qualification_receipt_binding') != [
                'contract_id','source_freeze_sha256','build_manifest_sha256','worker_package_sha256','telemetry_layer_sha256',
                'architecture','trace_protocol_version','worker_fixed_heap_bytes','worker_producer_arena_bytes',
                'helper_rlimit_as_bytes','helper_rust_global_alloc_cap_bytes','shared_ring_mapping_bytes','producer_wait_ms']):
        raise ValueError('TELEMETRY_ALLOCATION_CONTRACT_LIMITS_INVALID')
    mode = platform_capture_mode(config)
    platform_profile = config.get('platform_capture', {})
    if mode == 'telemetry_api' and (
            platform_profile.get('external_extension') != 'REQUIRED_EXTERNAL_PROCESS'
            or platform_profile.get('external_extension_semantics') != 'REQUIREMENT_ONLY_ACTUAL_DEPLOYMENT_PROVEN_BY_DEPLOYMENT_AND_READINESS_RECEIPTS'):
        raise ValueError('PLATFORM_CAPTURE_EXTERNAL_REQUIREMENT_INVALID')
    expected_kind = {'telemetry_api': 'EXTERNAL_EXTENSION_PROCESS',
                     'telemetry_api_internal': 'INTERNAL_RUNTIME_THREADS'}.get(mode)
    if expected_kind and extension.get('deployment_kind') != expected_kind:
        raise ValueError('TELEMETRY_EXTENSION_PROCESS_SCOPE_MISMATCH')
    if (mode == 'cloudwatch_only' and extension.get('deployed') is not False
            or mode in ('telemetry_api', 'telemetry_api_internal') and extension.get('deployed', True) is not True):
        raise ValueError('TELEMETRY_EXTENSION_DEPLOYMENT_SCOPE_MISMATCH')
    if (contract.get('version') != 'remote-shared-ring-v1'
            or contract.get('request_reference_cap_bytes') != 128 * 1024
            or recorder.get('controlled_buffer_budget_bytes') != 16 * 1024 ** 2
            or recorder.get('worker_fixed_heap_bytes') != 16 * 1024 ** 2
            or recorder.get('remote_producer_arena_bytes') != 4 * 1024 ** 2
            or recorder.get('producer_arena_nested_in_worker_heap') is not True
            or recorder.get('shared_ring_mapping_bytes') != 1_052_672
            or recorder.get('total_process_rss_hard_cap') is not False
            or recorder.get('producer_wait_ms') != 100
            or extension.get('helper_rlimit_as_bytes') != 40 * 1024 ** 2
            or extension.get('rust_global_alloc_cap_bytes') != 31 * 1024 ** 2
            or extension.get('rust_cap_nested_in_helper_rlimit_as') is not True
            or extension.get('shared_ring_mapping_bytes') != 1_052_672
            or extension.get('shared_ring_slots') != 4096
            or extension.get('shared_ring_record_bytes') != 176
            or extension.get('trace_protocol_version') != 1
            or extension.get('raw_batch_cap_bytes') != 256 * 1024
            or extension.get('pending_disk_spool_cap_bytes') != 64 * 1024 ** 2
            or extension.get('pending_file_cap') != 2048
            or extension.get('parser_workspace_reservation_bytes') != 12 * 1024 ** 2
            or extension.get('platform_upload_workspace_reservation_bytes') != 8 * 1024 ** 2
            or extension.get('max_events_per_batch') != 1000
            or extension.get('max_platform_record_bytes') != 1024 * 1024
            or extension.get('receiver_threads') != 1 or extension.get('uploader_threads') != 1
            or combined.get('hard_cap_bytes', 'missing') is not None
            or combined.get('policy') != '64_MIB_ACCOUNTING_ENVELOPE_NOT_PHYSICAL_RSS_CAP'
            or combined.get('worker_resource_sampler_scope') != ('WORKER_PROCESS_INCLUDES_INTERNAL_EXTENSION' if mode == 'telemetry_api_internal' else 'WORKER_PROCESS_ONLY_EXCLUDES_EXTERNAL_HELPER')
            or contract.get('accounting_envelope_bytes') != 56 * 1024 ** 2
            or contract.get('unassigned_headroom_bytes') != 8 * 1024 ** 2
            or contract.get('strict_64_mib_allocation_gate') != strict_gate_state):
        raise ValueError('TELEMETRY_RESOURCE_SCOPE_CONTRACT_MISMATCH')
    return contract


def configuration(root):
    path = Path(root) / 'config/campaign.json'
    value = json.loads(path.read_text())
    total = sum(b['cells'] * b['cap'] for b in value['blocks'].values())
    if total != value['attempt_ceiling'] or total != 15584:
        raise ValueError('ATTEMPT_BUDGET_DOES_NOT_RECONCILE')
    for block in value['blocks'].values():
        if block['conditioning'] + block['retained'] > block['cap']:
            raise ValueError('IMPOSSIBLE_BLOCK_CONTROLS')
    telemetry_resource_contract(value, root)
    from budget_policy import approved_cell_caps
    overrides = approved_cell_caps(root, value)
    if value.get('campaign_id') == 'lambda-granular-v3-capture-r10':
        from allocation_runtime_continuity import READINESS_CLOSURE_REF, replay_readiness_caps
        from readiness_budget_epoch_admission import approved_absolute_cell_caps
        from readiness_cell_cap_extension import TRI_ACTIVATION_REL

        readiness_proofs = (READINESS_CLOSURE_REF['path'], TRI_ACTIVATION_REL)
        if any((Path(root) / path).exists() or (Path(root) / path).is_symlink()
               for path in readiness_proofs):
            overrides, _ = replay_readiness_caps(root, value, overrides)
        else:
            overrides = approved_absolute_cell_caps(root, value, overrides)
    if overrides:
        value['blocks']['readiness']['approved_cell_caps'] = overrides
    if value.get('campaign_id') == 'lambda-granular-v3-capture-r10':
        from fresh_qualification_budget_policy import approved_cell_caps as approved_fresh_cell_caps
        for block, caps in approved_fresh_cell_caps(root, value).items():
            value['blocks'][block]['approved_cell_caps'] = caps
    value['_config_sha256'] = digest(path)
    value['_data_sha256'] = digest(Path(root) / 'config/dataset-manifest.json')
    return value


def gate_path(root, name):
    return Path(root) / 'evidence/gates' / (name + '.json')


def require_gate(root, name):
    path = gate_path(root, name)
    if not path.exists():
        raise RuntimeError('REQUIRED_GATE_MISSING:' + name)
    gate = json.loads(path.read_text())
    terminal = Path(root) / gate['receipt_path']
    if digest(terminal) != gate['receipt_sha256']:
        raise ValueError('GATE_RECEIPT_CHANGED')
    receipt = json.loads(terminal.read_text())
    if receipt['status'] != 'SUCCEEDED':
        raise ValueError('GATE_NOT_SUCCESSFUL')
    if receipt.get('sealed_receipt'):
        sealed = receipt['sealed_receipt']
        if digest(Path(root) / sealed['path']) != sealed['sha256']:
            raise ValueError('SEALED_GATE_RECEIPT_CHANGED')
        # Integrity-only use: inspect hashes, never expose reserve outcomes or timings.
        receipt = json.loads((Path(root) / sealed['path']).read_text())
    if gate['config_sha256'] != digest(Path(root) / 'config/campaign.json'):
        raise ValueError('GATE_CONFIGURATION_CHANGED')
    for item in receipt.get('inputs', []):
        source = Path(item['path'])
        if not source.is_file() or digest(source) != item.get('sha256'):
            raise ValueError('GATE_INPUT_CHANGED:' + str(source))
    for artifact in receipt.get('outputs', []):
        path = Path(root) / artifact['path']
        if not path.is_file() or digest(path) != artifact['sha256']:
            raise ValueError('GATE_OUTPUT_CHANGED:' + artifact['path'])
    if name.startswith('platform-'):
        recorded = gate.get('ledger_binding')
        if not recorded or recorded != receipt.get('result', {}).get('ledger_binding'):
            raise ValueError('PLATFORM_GATE_LEDGER_BINDING_REQUIRED')
        current = block_ledger_binding(root, configuration(root), name.removeprefix('platform-'))
        if recorded != current or current['terminal_full_block'] is not True:
            raise ValueError('PLATFORM_GATE_LEDGER_CHANGED_OR_NOT_TERMINAL')
    return gate


def mark_gate(root, name, receipt):
    path = Path(root) / 'evidence/actions' / receipt['action_id'] / 'terminal.json'
    record = {'name': name, 'receipt_path': str(path.relative_to(root)), 'receipt_sha256': digest(path),
              'config_sha256': digest(Path(root) / 'config/campaign.json')}
    if name.startswith('platform-'):
        original = receipt
        if receipt.get('sealed_receipt'):
            sealed = receipt['sealed_receipt']
            if digest(Path(root) / sealed['path']) != sealed['sha256']:
                raise ValueError('SEALED_GATE_RECEIPT_CHANGED')
            original = json.loads((Path(root) / sealed['path']).read_text())
        result = original.get('result', {})
        current = block_ledger_binding(root, configuration(root), name.removeprefix('platform-'))
        if (result.get('platform_gate_eligible') is not True or not current['terminal_full_block']
                or result.get('ledger_binding') != current):
            raise ValueError('PLATFORM_GATE_REQUIRES_MATCHING_TERMINAL_FULL_LEDGER')
        record['ledger_binding'] = current
    supersede_json(gate_path(root, name), record, Path(root) / 'evidence/gates/history')


def gate_is_current(root, name):
    """An older successful gate remains evidence, but cannot mask changed inputs."""
    path = gate_path(root, name)
    if not path.exists():
        return False
    try:
        gate = require_gate(root, name)
        receipt = json.loads((Path(root) / gate['receipt_path']).read_text())
        outputs = {Path(item['path']).name: Path(root) / item['path'] for item in receipt.get('outputs', [])}
        if name == 'verify-local':
            candidate = next((p for key, p in outputs.items() if key == 'verified-source-identity.json'), None)
            return candidate is not None and json.loads(candidate.read_text()) == source_identity(root, allow_pending_approvals=True)
        if name == 'freeze-source':
            return verify_sources(root) == digest(Path(root) / 'evidence/source/freeze.json')
        if name == 'build':
            manifest = outputs.get('manifest.json')
            return bool(manifest and json.loads(manifest.read_text()).get('source_freeze_sha256') == digest(Path(root) / 'evidence/source/freeze.json'))
        return True
    except (RuntimeError, ValueError, KeyError, FileNotFoundError):
        return False


def prepare(root, config):
    from workloads import catalog
    root = Path(root); workloads = catalog()
    workloads_path = root / 'config/workloads.json'
    if workloads_path.exists():
        existing = json.loads(workloads_path.read_text())
        existing.pop('catalog_sha256', None)
        if existing != workloads:
            raise ValueError('WORKLOAD_CATALOG_DIFFERS_FROM_SOURCE')
    else:
        atomic_create_json(workloads_path, workloads)
    outputs = [root / 'config/workloads.json']
    for block in config['blocks']:
        path = root / 'evidence/orders' / (block + '.json')
        atomic_create_json(path, cells(config, block, workloads)); outputs.append(path)
    budget = {'schema_version': 3, 'maximum_attempts': config['attempt_ceiling'],
              'blocks': {b: {'cells': v['cells'], 'cap': v['cap'], 'maximum_attempts': v['cells'] * v['cap']} for b, v in config['blocks'].items()},
              'hard_dollar_ceiling': None, 'status': 'FINITE_REQUEST_PLAN_NOT_COST_FORECAST',
              'required_before_launch': 'Timestamped price/rate/storage/request forecast with source links; no actual cost claimed.'}
    path = root / 'evidence/budget/attempt-plan.json'; atomic_create_json(path, budget); outputs.append(path)
    return {'status': 'PREPARED_NOT_EXECUTED', 'artifact_paths': outputs}


CURRENT_AUDITOR_ADMISSION_SOURCE = 'evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/admission.py'
CURRENT_AUDITOR_ADMISSION_SHA256 = '225d5578a6702f71eda5d2a532db1f81bd20fcdfd3e57a108741d1362b7d5e1f'
CURRENT_AUDITOR_POLICY_SOURCE = 'python/current_generation_archive_auditor_policy.json'
CURRENT_AUDITOR_POLICY_SHA256 = '16604ad42ef9dd472b0d4fe2a60d491b9f1dee67650317e8d67b83a811603adb'


def _is_verified_current_auditor_admission_dependency(root, relative):
    if relative != CURRENT_AUDITOR_ADMISSION_SOURCE:
        return False
    policy_path = root / CURRENT_AUDITOR_POLICY_SOURCE
    admission_path = root / CURRENT_AUDITOR_ADMISSION_SOURCE
    if (policy_path.is_symlink() or not policy_path.is_file()
            or digest(policy_path) != CURRENT_AUDITOR_POLICY_SHA256
            or admission_path.is_symlink() or not admission_path.is_file()
            or digest(admission_path) != CURRENT_AUDITOR_ADMISSION_SHA256):
        return False
    try:
        policy = json.loads(policy_path.read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    return (policy.get('status') == 'ROOT_REVIEWED_STATIC_POLICY'
            and policy.get('auditor_admission') == {
                'path': CURRENT_AUDITOR_ADMISSION_SOURCE,
                'sha256': CURRENT_AUDITOR_ADMISSION_SHA256})


def requires_worker_rebuild(root, source):
    """Only root controller code and tests can change without rebuilding Rust.

    Config and SQL are embedded with include_str!/include_bytes!, and vendored
    dependency patches, Cargo configuration and build tools affect compilation.
    Keep every other frozen input in the conservative reuse comparison.
    """
    root = Path(root).resolve()
    source_arg = Path(source)
    if source_arg.is_symlink():
        return True
    source = source_arg.resolve()
    relative = source.relative_to(root)
    from output_fixture_contract import ARCHIVED_CATALOG_RELATIVE
    if str(relative) == ARCHIVED_CATALOG_RELATIVE:
        from output_fixture_contract import archived_catalog_source_paths
        return source not in archived_catalog_source_paths(root)
    if str(relative) == CURRENT_AUDITOR_ADMISSION_SOURCE:
        return not _is_verified_current_auditor_admission_dependency(root, str(relative))
    if (root / 'python/calibration_epoch_binding.json').exists():
        from calibration_epoch_admission import controller_only_historical_paths
        if str(relative) in controller_only_historical_paths(root):
            return False
    return not any(source.is_relative_to(root / name) for name in ('python', 'tests'))


def source_identity(root, allow_pending_approvals=False):
    """Bound verification to the same code/config/dependency inventory as the build freeze."""
    root = Path(root).resolve()
    paths = source_paths(root, allow_pending_approvals=allow_pending_approvals)
    identity = {'schema_version': 3, 'artifacts': [
        {'path': str(path.relative_to(root)), 'bytes': path.stat().st_size, 'sha256': digest(path)}
        for path in paths]}
    if allow_pending_approvals:
        campaign_path = root / 'config/campaign.json'
        config = json.loads(campaign_path.read_text()) if campaign_path.is_file() else {}
        pending = []
        for name in ('shared_budget_amendment', 'local_archive_cache'):
            reference = config.get(name)
            if reference is None or name == 'local_archive_cache' and reference.get('mode') != 's3_durable_bounded':
                continue
            approval = root / reference['approval_path']
            if not approval.is_file():
                pending.append({'name': name, 'path': reference['approval_path'],
                                'expected_sha256': reference.get('approval_sha256'),
                                'status': 'APPROVAL_BYTES_MISSING_LOCAL_VERIFICATION_ONLY'})
        if pending:
            identity['pending_approval_references'] = pending
    return identity


def require_pinned_operator_mapping_sources(root, mapping=None):
    """Bind C mapping IDs and current bytes to the exact frozen native sources."""
    root = Path(root).resolve()
    require_gate(root, 'freeze-source')
    verify_sources(root)
    freeze_path = root / 'evidence/source/freeze.json'
    frozen = json.loads(freeze_path.read_text())
    frozen_rows = {row['path']: row for row in frozen.get('artifacts', [])}
    supplied = None
    if mapping is not None:
        identities = mapping.get('source_identities')
        if not isinstance(identities, list):
            raise ValueError('OPERATOR_MAPPING_SOURCE_IDENTITIES_REQUIRED')
        supplied = {}
        for item in identities:
            if not isinstance(item, dict) or not isinstance(item.get('path'), str):
                raise ValueError('OPERATOR_MAPPING_SOURCE_IDENTITY_INVALID')
            path = Path(item['path'])
            path = path if path.is_absolute() else root / path
            try:
                relative = path.resolve().relative_to(root).as_posix()
            except ValueError as error:
                raise ValueError('OPERATOR_MAPPING_SOURCE_OUTSIDE_ROOT') from error
            if relative in supplied:
                raise ValueError('OPERATOR_MAPPING_SOURCE_DUPLICATE')
            supplied[relative] = item.get('sha256')
        if set(supplied) != set(NATIVE_MAPPING_SOURCES):
            raise ValueError('OPERATOR_MAPPING_SOURCE_SET_MISMATCH')
    for relative in NATIVE_MAPPING_SOURCES:
        row = frozen_rows.get(relative)
        source = root / relative
        if (row is None or (supplied is not None and supplied[relative] != row.get('sha256'))
                or not source.is_file() or digest(source) != row.get('sha256')):
            raise ValueError('OPERATOR_MAPPING_SOURCE_NOT_FROZEN:' + relative)
    return True


def validate_operator_mapping_document(root, mapping):
    """Validate an exact map for the current build and frozen native sources."""
    root = Path(root).resolve()
    if not isinstance(mapping, dict) or mapping.get('status') != 'VALIDATED_NATIVE_EXTRACTION':
        raise ValueError('OPERATOR_MAPPING_STATUS_REQUIRED')
    supplied_sha = mapping.get('mapping_sha256')
    if not isinstance(supplied_sha, str) or len(supplied_sha) != 64:
        raise ValueError('OPERATOR_MAPPING_HASH_REQUIRED')
    from workloads import digest as semantic_digest
    unsigned = {key: value for key, value in mapping.items() if key != 'mapping_sha256'}
    if semantic_digest(unsigned) != supplied_sha:
        raise ValueError('OPERATOR_MAPPING_SELF_HASH_MISMATCH')
    require_gate(root, 'freeze-source')
    if not gate_is_current(root, 'build'):
        raise ValueError('OPERATOR_MAPPING_BUILD_GATE_STALE')
    build_path = root / 'evidence/build/manifest.json'
    if build_path.is_symlink() or not build_path.is_file():
        raise ValueError('OPERATOR_MAPPING_CURRENT_BUILD_MISSING')
    build = json.loads(build_path.read_bytes())
    if mapping.get('build_sha256') != build.get('package_sha256'):
        raise ValueError('OPERATOR_MAPPING_CURRENT_BUILD_MISMATCH')
    require_pinned_operator_mapping_sources(root, mapping)
    return True


def current_operator_mapping_path(root):
    """Select the sole mapping emitted by the successful current gate action."""
    root = Path(root).resolve()
    gate = require_gate(root, 'operator-mapping')
    receipt_rel = Path(gate.get('receipt_path', ''))
    if (receipt_rel.is_absolute() or '..' in receipt_rel.parts or len(receipt_rel.parts) != 4
            or receipt_rel.parts[:2] != ('evidence', 'actions') or receipt_rel.name != 'terminal.json'):
        raise ValueError('OPERATOR_MAPPING_GATE_RECEIPT_PATH')
    terminal_path = root / receipt_rel
    if terminal_path.is_symlink() or not terminal_path.is_file():
        raise ValueError('OPERATOR_MAPPING_GATE_RECEIPT_MISSING')
    receipt = json.loads(terminal_path.read_bytes())
    action_id = receipt.get('action_id')
    if (not isinstance(action_id, str) or len(action_id) != 32
            or any(char not in '0123456789abcdef' for char in action_id)
            or receipt_rel.parts[2] != action_id or receipt.get('operation') != 'operator-mapping'
            or receipt.get('status') != 'SUCCEEDED'):
        raise ValueError('OPERATOR_MAPPING_GATE_ACTION_BINDING')
    expected_rel = Path('evidence/actions') / action_id / 'operator-mapping.json'
    matches = [row for row in receipt.get('outputs', [])
               if isinstance(row, dict) and row.get('path') == expected_rel.as_posix()]
    if len(matches) != 1:
        raise ValueError('OPERATOR_MAPPING_OUTPUT_CARDINALITY')
    row = matches[0]
    mapping_path = root / expected_rel
    current = root
    for part in expected_rel.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('OPERATOR_MAPPING_OUTPUT_SYMLINK')
    raw = mapping_path.read_bytes()
    if (type(row.get('bytes')) is not int or isinstance(row.get('bytes'), bool)
            or len(raw) != row.get('bytes') or not isinstance(row.get('sha256'), str)
            or digest(mapping_path) != row.get('sha256')):
        raise ValueError('OPERATOR_MAPPING_OUTPUT_IDENTITY')
    mapping = json.loads(raw)
    validate_operator_mapping_document(root, mapping)
    return mapping_path


def require_verified_sources(root):
    gate = require_gate(root, 'verify-local')
    receipt = json.loads((Path(root) / gate['receipt_path']).read_text())
    expected_identity = Path(gate['receipt_path']).parent / 'verified-source-identity.json'
    matches = [item for item in receipt.get('outputs', []) if Path(item['path']) == expected_identity]
    if len(matches) != 1:
        raise ValueError('LOCAL_VERIFICATION_SOURCE_IDENTITY_REQUIRED; preserve prior receipt and re-run verify-local')
    verified = json.loads((Path(root) / matches[0]['path']).read_text())
    if verified != source_identity(root, allow_pending_approvals=True):
        raise ValueError('LOCAL_VERIFICATION_STALE_SOURCE; preserve prior receipt and re-run verify-local')
    return verified


def verify_local(root, directory, reuse_identical_native_tests=False):
    if reuse_identical_native_tests:
        from native_test_evidence_reuse import check_floor
        check_floor(root)
    before = source_identity(root, allow_pending_approvals=True)
    identity_path = Path(directory) / 'verified-source-identity.json'
    atomic_create_json(identity_path, before)
    subprocess_checked([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-v'], root, directory, 'python-tests')
    reuse_path = None
    if reuse_identical_native_tests:
        from native_test_evidence_reuse import verify as verify_parent_native_tests
        reuse_path = Path(directory) / 'native-test-reuse.json'
        reuse_proof = verify_parent_native_tests(root, before)
        atomic_create_json(reuse_path, reuse_proof)
    else:
        fixture_environment = os.environ.copy()
        fixture_environment['CAPTURE_FIXTURE_EVIDENCE_DIR'] = str(Path(directory) / 'fixtures')
        subprocess_checked(['cargo', 'test', '--offline', '--locked', '--workspace', '--features', 'lambda', '-j', '4'], root, directory, 'rust-tests', env=fixture_environment)
        # These isolated manifests are in the frozen source closure but are not
        # Cargo workspace members. Run their suites explicitly so the source gate
        # cannot qualify a changed foundation using only the worker's tests.
        for name in ('telemetry-fixed-heap', 'telemetry-shared-ring'):
            subprocess_checked(['cargo', 'test', '--offline', '--locked', '--manifest-path',
                                f'crates/{name}/Cargo.toml'], root, directory, name + '-tests')
        subprocess_checked(['cargo', 'test', '--offline', '--locked', '--manifest-path', 'crates/granular-trace/Cargo.toml'], root, directory, 'recorder-tests')
    from auxiliary_schema import require_compatible
    auxiliary_schema_path = Path(directory) / 'auxiliary-schema-compatibility.json'
    require_compatible(root, auxiliary_schema_path)
    coverage = json.loads((Path(root) / 'evidence/references/coverage.json').read_text())
    references = [Path(root) / 'evidence/references' / f'{q}-SF{s}.json'
                  for q in ('Q1', 'Q3', 'Q6', 'Q9', 'Q18') for s in (1, 2, 5, 10)]
    if len(references) != 20 or any(not p.is_file() for p in references):
        raise ValueError('TWENTY_INDEPENDENT_REFERENCES_REQUIRED')
    checked = []
    for reference in references:
        data = json.loads(reference.read_text())
        if 'rows' not in data or 'sql_sha256' not in data:
            raise ValueError('INVALID_INDEPENDENT_REFERENCE')
        checked.append({'path': str(reference.relative_to(root)), 'sha256': digest(reference)})
    if source_identity(root, allow_pending_approvals=True) != before:
        raise ValueError('SOURCE_CHANGED_DURING_LOCAL_VERIFICATION; no successful gate may be issued')
    output = Path(directory) / 'local-checks.json'
    atomic_create_json(output, {'status': 'LOCAL_TESTS_AND_REFERENCES_PRESENT',
                               'native_test_execution': ('PARENT_SUCCESSFUL_RUST_TESTS_REUSED_NOT_FRESH'
                                   if reuse_identical_native_tests else 'FRESH_RUST_TESTS_EXECUTED'),
                               'references': checked,
                               'cloud_readiness': 'REQUIRES_DEPLOYED_SMOKE_AND_TRACE_QUALIFICATION'})
    fixture_dir = Path(directory) / 'fixtures'
    fixture_assertions = sorted(fixture_dir.rglob('scenario-checks.json')) if fixture_dir.is_dir() else []
    fixture_markers = sorted(fixture_dir.rglob('fixture-passed.json')) if fixture_dir.is_dir() else []
    fixture_shapes = sorted(fixture_dir.rglob('shape-*.json')) if fixture_dir.is_dir() else []
    fixture_metrics = sorted(fixture_dir.rglob('metric-records.json')) if fixture_dir.is_dir() else []
    fixture_traces = sorted(fixture_dir.rglob('trace-index.json')) if fixture_dir.is_dir() else []
    status = ('VERIFIED_LOCAL_ONLY_WITH_PARENT_RUST_TEST_REUSE'
              if reuse_identical_native_tests else 'VERIFIED_LOCAL_ONLY')
    extra = [reuse_path] if reuse_path else []
    if reuse_identical_native_tests:
        extra.extend(root / rel for rel in reuse_proof['artifact_paths'])
    artifacts = list(dict.fromkeys([output, identity_path, auxiliary_schema_path, *references,
                                    *fixture_assertions, *fixture_markers, *fixture_shapes,
                                    *fixture_metrics, *fixture_traces, *extra]))
    return {'status': status, 'artifact_paths': artifacts}


def _runtime99_regular_path(root, relative, directory=False):
    """Resolve a campaign relative path without following links or escaping root."""
    if not isinstance(relative, str) or not relative or "\\" in relative:
        raise RuntimeError("QUALIFIED_RUNTIME99_PATH_INVALID")
    rel = PurePosixPath(relative)
    if rel.is_absolute() or rel.as_posix() != relative or any(part in ("", ".", "..") for part in rel.parts):
        raise RuntimeError("QUALIFIED_RUNTIME99_PATH_INVALID")
    root = Path(root).resolve(strict=True)
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise RuntimeError("QUALIFIED_RUNTIME99_PATH_SYMLINK:" + relative)
    if directory:
        if not current.is_dir():
            raise RuntimeError("QUALIFIED_RUNTIME99_DIRECTORY_REQUIRED:" + relative)
    elif not current.is_file() or not stat.S_ISREG(current.stat().st_mode):
        raise RuntimeError("QUALIFIED_RUNTIME99_REGULAR_FILE_REQUIRED:" + relative)
    if not current.resolve(strict=True).is_relative_to(root):
        raise RuntimeError("QUALIFIED_RUNTIME99_PATH_ESCAPE:" + relative)
    return current


def _load_campaign_root_module(root, relative, module_name):
    path = _runtime99_regular_path(root, relative)
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("QUALIFIED_RUNTIME99_MODULE_SPEC:" + relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if Path(module.__file__).resolve(strict=True) != path.resolve(strict=True):
        raise RuntimeError("QUALIFIED_RUNTIME99_MODULE_ORIGIN:" + relative)
    return module


def _load_qualified_runtime99_controller_preflight(root):
    """Replay the exact root-reviewed prefreeze proof through root-owned modules."""
    root = Path(root).resolve(strict=True)
    adoption = _load_campaign_root_module(
        root, "python/hosted_native_adoption/hosted_native_adoption_candidate.py",
        "qualified_runtime99_root_adoption_candidate")
    gate = _load_campaign_root_module(
        root, "python/current_native_qualification_transition.py",
        "qualified_runtime99_root_transition_gate")
    if not callable(getattr(adoption, "runtime99_controller_source_bridge", None)):
        raise RuntimeError("QUALIFIED_RUNTIME99_BRIDGE_HELPER_MISSING")
    bridge = adoption.runtime99_controller_source_bridge(root)
    if (bridge.get("status") != "ROOT_REVIEWED_RUNTIME99_PREFREEZE_SOURCE_PLAN_VERIFIED_NOT_ADMISSION"
            or bridge.get("campaign_admission") is not False
            or bridge.get("deployment_authorized") is not False):
        raise RuntimeError("QUALIFIED_RUNTIME99_PREFREEZE_BRIDGE_STATE")
    review_ref = bridge.get("review_ref")
    review = gate.read_json(root, review_ref, 2 * 1024 * 1024)
    if (review.get("schema") != "runtime99-controller-prefreeze-source-plan-root-review-v1"
            or review.get("status") != "ROOT_REVIEWED_RUNTIME99_CONTROLLER_PREFREEZE_SOURCE_PLAN"
            or review.get("campaign_admission") is not False
            or review.get("deployment_authorized") is not False
            or review.get("dispatch_authorized") is not False
            or review.get("query_invoked") is not False):
        raise RuntimeError("QUALIFIED_RUNTIME99_PREFREEZE_REVIEW_STATE")
    staged_ref = review.get("staged_manifest_ref")
    result_ref = review.get("preflight_result_ref")
    staged_manifest = gate.read_json(root, staged_ref, 4 * 1024 * 1024)
    preflight = gate.read_json(root, result_ref, 4 * 1024 * 1024)
    if (preflight.get("status") != "RUNTIME99_CONTROLLER_SUCCESSOR_PREFLIGHT_VALIDATED_PENDING_ROOT_REVIEW"
            or preflight.get("campaign_admission") is not False
            or preflight.get("deployment_authorized") is not False
            or preflight.get("scientific_qualification_reuse") is not False
            or preflight.get("root_review_pending") is not True):
        raise RuntimeError("QUALIFIED_RUNTIME99_PREFLIGHT_STATE")
    if (review.get("parent_runtime") != gate.RUNTIME99_SOURCE_PARENT
            or review.get("allowed_source_paths") != preflight.get("source_patch_paths")
            or review.get("source_patch_map") != preflight.get("source_patch_map")
            or review.get("native_parent_proof_refs") != preflight.get("prior_native_proof_refs")
            or bridge.get("source_patch_paths") != preflight.get("source_patch_paths")
            or bridge.get("source_patch_map") != preflight.get("source_patch_map")):
        raise RuntimeError("QUALIFIED_RUNTIME99_PREFLIGHT_BINDING")
    if (staged_manifest.get("status") != "RUNTIME99_V8_COMPOSITE_SOURCE_CANDIDATE_PENDING_REVIEW"
            or staged_manifest.get("parent_freeze_sha256") != gate.RUNTIME99_SOURCE_PARENT["source_freeze_sha256"]):
        raise RuntimeError("QUALIFIED_RUNTIME99_STAGED_MANIFEST_STATE")
    parent_refs = preflight.get("parent_refs")
    if not isinstance(parent_refs, dict) or set(parent_refs) != {"freeze", "build", "index"}:
        raise RuntimeError("QUALIFIED_RUNTIME99_PARENT_REF_SET")
    parent_identity = gate.RUNTIME99_SOURCE_PARENT
    expected_index_path = ("evidence/deployment/generations/" + parent_identity["source_freeze_sha256"]
                           + "/" + parent_identity["build_manifest_sha256"] + "/index.json")
    expected_build_path = ("evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/"
                           "candidate-v1/runtime99-parent-v1/build-manifest.json")
    if (parent_refs["freeze"].get("path") != "evidence/source/objects/" + parent_identity["source_freeze_sha256"]
            or parent_refs["freeze"].get("sha256") != parent_identity["source_freeze_sha256"]
            or parent_refs["build"].get("path") != expected_build_path
            or parent_refs["build"].get("sha256") != parent_identity["build_manifest_sha256"]
            or parent_refs["index"].get("path") != expected_index_path
            or parent_refs["index"].get("sha256") != parent_identity["deployment_index_sha256"]
            or preflight.get("runtime_parent") != parent_identity):
        raise RuntimeError("QUALIFIED_RUNTIME99_PARENT_IDENTITY")
    parent_freeze = gate.read_json(root, parent_refs["freeze"], 32 * 1024 * 1024)
    parent_build = gate.read_json(root, parent_refs["build"], 2 * 1024 * 1024)
    parent_index = gate.validate_deployment(root, parent_refs["index"], {
        "source_freeze_sha256": parent_identity["source_freeze_sha256"],
        "build_manifest_sha256": parent_identity["build_manifest_sha256"],
        "worker_package_sha256": parent_identity["worker_package_sha256"],
        "telemetry_layer_sha256": parent_identity["telemetry_layer_sha256"],
        "function_prefix": parent_identity["function_prefix"],
    })
    if (preflight.get("native_artifacts") != parent_build
            or parent_build.get("source_freeze_sha256") != parent_identity["source_freeze_sha256"]
            or parent_build.get("package_sha256") != parent_identity["worker_package_sha256"]
            or parent_build.get("telemetry_layer_sha256") != parent_identity["telemetry_layer_sha256"]
            or parent_index.get("generation") != {
                "source_freeze_sha256": parent_identity["source_freeze_sha256"],
                "build_manifest_sha256": parent_identity["build_manifest_sha256"],
                "worker_package_sha256": parent_identity["worker_package_sha256"],
                "telemetry_layer_sha256": parent_identity["telemetry_layer_sha256"],
                "function_prefix": parent_identity["function_prefix"],
            }):
        raise RuntimeError("QUALIFIED_RUNTIME99_NATIVE_PARENT_MISMATCH")
    hosted_ref = parent_build.get("hosted_toolchain_manifest_ref")
    hosted_toolchain = gate.read_json(root, hosted_ref, 2 * 1024 * 1024)
    proof_refs = preflight.get("prior_native_proof_refs")
    if (not isinstance(hosted_ref, dict) or set(hosted_ref) != {"path", "bytes", "sha256"}
            or hosted_toolchain.get("schema") != "hosted-native-build-linux-toolchain-v1"
            or hosted_toolchain.get("status") != "ROOT_REVIEWED_HOSTED_NATIVE_LINUX_TOOLCHAIN"
            or hosted_toolchain.get("host_target") != "x86_64-unknown-linux-gnu"
            or (parent_build.get("build_toolchain") or {}).get("host_target") != "x86_64-unknown-linux-gnu"):
        raise RuntimeError("QUALIFIED_RUNTIME99_HOSTED_TOOLCHAIN_PROOF")
    gate_raw = _runtime99_regular_path(root, "python/current_native_qualification_transition.py").read_bytes()
    authority = gate.normalized_runtime99_gate_sha256(gate_raw)
    if authority != gate.RUNTIME99_SOURCE_AUTHORITY_SHA256:
        raise RuntimeError("QUALIFIED_RUNTIME99_NORMALIZED_AUTHORITY_MISMATCH")
    return gate, {
        "bridge_status": bridge["status"], "bridge_review_ref": review_ref,
        "staged_manifest_ref": staged_ref, "preflight_result_ref": result_ref,
        "preflight": preflight, "parent_refs": parent_refs,
        "parent_freeze": parent_freeze, "parent_build": parent_build,
        "parent_index": parent_index, "hosted_toolchain_ref": hosted_ref,
        "authority_sha256": authority,
    }


def _verify_qualified_runtime99_compiler_closure(root, gate, preflight, parent_freeze, current_freeze):
    parent_rows = gate.source_rows(parent_freeze)
    current_rows = gate.source_rows(current_freeze)
    declared = preflight.get("source_patch_map")
    patch_paths = gate._controller_patch_rows(parent_rows, current_rows, declared)
    if patch_paths != preflight.get("source_patch_paths"):
        raise RuntimeError("QUALIFIED_RUNTIME99_PATCH_PLAN_CHANGED")
    for relative in patch_paths:
        gate.verify_changed_source_bytes(root, [relative], current_rows)
    root = Path(root).resolve(strict=True)
    parent_inputs = {relative for relative in parent_rows
                     if requires_worker_rebuild(root, root / relative)}
    source_paths_now = source_paths(root, allow_pending_approvals=True)
    current_inputs_list = [str(Path(path).resolve(strict=True).relative_to(root))
                           for path in source_paths_now if requires_worker_rebuild(root, path)]
    current_inputs = set(current_inputs_list)
    if len(current_inputs_list) != len(current_inputs) or current_inputs != parent_inputs:
        raise RuntimeError("QUALIFIED_RUNTIME99_COMPILER_INPUT_SET_CHANGED")
    for relative in sorted(parent_inputs):
        before = parent_rows[relative]
        after = current_rows.get(relative)
        path = _runtime99_regular_path(root, relative)
        if (after is None or after.get("bytes") != before.get("bytes")
                or after.get("sha256") != before.get("sha256")
                or path.stat().st_size != before.get("bytes") or digest(path) != before.get("sha256")):
            raise RuntimeError("QUALIFIED_RUNTIME99_COMPILER_INPUT_CHANGED:" + relative)
    return sorted(parent_inputs), patch_paths


def _stream_sha256(stream):
    hasher = hashlib.sha256()
    while True:
        chunk = stream.read(1024 * 1024)
        if not chunk:
            break
        hasher.update(chunk)
    return hasher.hexdigest()


def _zip_member_sha256(path, member, archive_label):
    try:
        with zipfile.ZipFile(path, "r") as bundle:
            names = bundle.namelist()
            if len(names) != len(set(names)) or names.count(member) != 1:
                raise RuntimeError("QUALIFIED_RUNTIME99_ZIP_MEMBER_SET:" + archive_label)
            info = bundle.getinfo(member)
            if info.is_dir():
                raise RuntimeError("QUALIFIED_RUNTIME99_ZIP_MEMBER_DIRECTORY:" + archive_label)
            with bundle.open(info, "r") as stream:
                return _stream_sha256(stream)
    except (OSError, zipfile.BadZipFile, KeyError) as exc:
        raise RuntimeError("QUALIFIED_RUNTIME99_ARCHIVE_INVALID:" + archive_label) from exc


def _verify_qualified_runtime99_native_artifacts(root, parent_build, parent_freeze):
    root = Path(root).resolve(strict=True)
    package = _runtime99_regular_path(root, parent_build.get("worker_package_path"))
    layer = _runtime99_regular_path(root, parent_build.get("telemetry_layer_path"))
    if digest(package) != parent_build.get("package_sha256"):
        raise RuntimeError("QUALIFIED_RUNTIME99_WORKER_PACKAGE_HASH")
    if digest(layer) != parent_build.get("telemetry_layer_sha256"):
        raise RuntimeError("QUALIFIED_RUNTIME99_TELEMETRY_LAYER_HASH")
    lambda_rel = parent_build.get("lambda_dir")
    lambda_dir = _runtime99_regular_path(root, lambda_rel, directory=True)
    bootstrap_rel = (PurePosixPath(lambda_rel) / "bootstrap/bootstrap").as_posix()
    extension_rel = (PurePosixPath(lambda_rel) / "telemetry-extension/bootstrap").as_posix()
    launcher_rel = (PurePosixPath(lambda_rel).parent / "telemetry-limit-launcher").as_posix()
    bootstrap = _runtime99_regular_path(root, bootstrap_rel)
    extension = _runtime99_regular_path(root, extension_rel)
    launcher = _runtime99_regular_path(root, launcher_rel)
    if digest(bootstrap) != parent_build.get("bootstrap_sha256"):
        raise RuntimeError("QUALIFIED_RUNTIME99_BOOTSTRAP_HASH")
    if digest(extension) != parent_build.get("extension_sha256"):
        raise RuntimeError("QUALIFIED_RUNTIME99_EXTENSION_HELPER_HASH")
    if digest(launcher) != parent_build.get("launcher_sha256"):
        raise RuntimeError("QUALIFIED_RUNTIME99_LAUNCHER_HASH")
    if _zip_member_sha256(package, "bootstrap", "worker") != parent_build.get("bootstrap_sha256"):
        raise RuntimeError("QUALIFIED_RUNTIME99_WORKER_BOOTSTRAP_MEMBER_HASH")
    if _zip_member_sha256(layer, "granular-telemetry/telemetry-extension", "layer") != parent_build.get("extension_sha256"):
        raise RuntimeError("QUALIFIED_RUNTIME99_LAYER_HELPER_MEMBER_HASH")
    if _zip_member_sha256(layer, "extensions/granular-telemetry", "layer") != parent_build.get("launcher_sha256"):
        raise RuntimeError("QUALIFIED_RUNTIME99_LAYER_LAUNCHER_MEMBER_HASH")
    if _zip_member_sha256(layer, "granular-telemetry/musl-COPYRIGHT.txt", "layer") != parent_build.get("launcher_license_sha256"):
        raise RuntimeError("QUALIFIED_RUNTIME99_LAYER_LICENSE_MEMBER_HASH")
    parent_rows = {row["path"]: row for row in parent_freeze.get("artifacts", [])}
    for relative, manifest_field in (("src/bin/telemetry_limit_launcher.c", "launcher_source_sha256"),
                                    ("src/bin/musl-COPYRIGHT.txt", "launcher_license_sha256")):
        row = parent_rows.get(relative)
        path = _runtime99_regular_path(root, relative)
        if (not isinstance(row, dict) or row.get("sha256") != parent_build.get(manifest_field)
                or row.get("bytes") != path.stat().st_size or digest(path) != row.get("sha256")):
            raise RuntimeError("QUALIFIED_RUNTIME99_LAUNCHER_INPUT_CHANGED:" + relative)
    return {
        "worker_package": {"path": str(package.relative_to(root)), "bytes": package.stat().st_size,
                           "sha256": digest(package)},
        "worker_bootstrap": {"path": str(bootstrap.relative_to(root)), "bytes": bootstrap.stat().st_size,
                             "sha256": digest(bootstrap)},
        "telemetry_layer": {"path": str(layer.relative_to(root)), "bytes": layer.stat().st_size,
                            "sha256": digest(layer)},
        "telemetry_helper": {"path": str(extension.relative_to(root)), "bytes": extension.stat().st_size,
                             "sha256": digest(extension)},
        "telemetry_launcher": {"path": str(launcher.relative_to(root)), "bytes": launcher.stat().st_size,
                               "sha256": digest(launcher)},
    }


def _qualified_runtime99_rekey_manifest(parent_build, parent_identity, successor_freeze_sha256, authority_sha256):
    if (not isinstance(parent_build, dict)
            or parent_identity.get("build_manifest_sha256") != "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
            or parent_identity.get("source_freeze_sha256") != "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
            or parent_build.get("source_freeze_sha256") != parent_identity.get("source_freeze_sha256")
            or parent_build.get("package_sha256") != parent_identity.get("worker_package_sha256")
            or parent_build.get("telemetry_layer_sha256") != parent_identity.get("telemetry_layer_sha256")
            or not isinstance(successor_freeze_sha256, str) or len(successor_freeze_sha256) != 64
            or any(c not in "0123456789abcdef" for c in successor_freeze_sha256)
            or not isinstance(authority_sha256, str) or len(authority_sha256) != 64
            or any(c not in "0123456789abcdef" for c in authority_sha256)):
        raise RuntimeError("QUALIFIED_RUNTIME99_REKEY_IDENTITY")
    result = dict(parent_build)
    result["source_freeze_sha256"] = successor_freeze_sha256
    result["previous_build_manifest_sha256"] = parent_identity["build_manifest_sha256"]
    result["controller_transition"] = {
        "authority_sha256": authority_sha256,
        "parent_build_sha256": parent_identity["build_manifest_sha256"],
    }
    return result


def _build_qualified_runtime99_controller_rekey(root, directory, verified, freeze, source_freeze_sha256):
    root_lexical = Path(os.path.abspath(Path(root)))
    root = Path(root).resolve(strict=True)
    freeze_arg = Path(freeze)
    freeze_lexical = (Path(os.path.abspath(freeze_arg)) if freeze_arg.is_absolute()
                      else root_lexical / freeze_arg)
    try:
        freeze_rel = freeze_lexical.relative_to(root_lexical).as_posix()
    except ValueError as exc:
        raise RuntimeError("QUALIFIED_RUNTIME99_FREEZE_PATH_SCOPE") from exc
    try:
        freeze_path = _runtime99_regular_path(root, freeze_rel)
    except RuntimeError as exc:
        raise RuntimeError("QUALIFIED_RUNTIME99_FREEZE_PATH_SCOPE") from exc
    if not freeze_path.is_relative_to(root):
        raise RuntimeError("QUALIFIED_RUNTIME99_FREEZE_PATH_SCOPE")
    if digest(freeze_path) != source_freeze_sha256:
        raise RuntimeError("QUALIFIED_RUNTIME99_FREEZE_DIGEST_MISMATCH")
    freeze = freeze_path
    gate, proof = _load_qualified_runtime99_controller_preflight(root)
    parent_identity = gate.RUNTIME99_SOURCE_PARENT
    parent_build = proof["parent_build"]
    preflight = proof["preflight"]
    current_freeze = gate.read_json(root, {"path": freeze_rel, "bytes": Path(freeze).stat().st_size,
                                            "sha256": digest(freeze)}, 32 * 1024 * 1024)
    compiler_inputs, patch_paths = _verify_qualified_runtime99_compiler_closure(
        root, gate, preflight, proof["parent_freeze"], current_freeze)
    native_artifacts = _verify_qualified_runtime99_native_artifacts(
        root, parent_build, proof["parent_freeze"])
    successor_build = _qualified_runtime99_rekey_manifest(
        parent_build, parent_identity, source_freeze_sha256, proof["authority_sha256"])
    if preflight.get("native_artifacts") != parent_build:
        raise RuntimeError("QUALIFIED_RUNTIME99_PREFLIGHT_NATIVE_BUILD_CHANGED")

    second_gate, second_proof = _load_qualified_runtime99_controller_preflight(root)
    if (second_proof != proof
            or second_gate.RUNTIME99_SOURCE_PARENT != parent_identity
            or second_gate.RUNTIME99_SOURCE_AUTHORITY_SHA256 != proof["authority_sha256"]):
        raise RuntimeError("QUALIFIED_RUNTIME99_PREFLIGHT_CHANGED_BEFORE_WRITE")
    if (source_identity(root, allow_pending_approvals=True) != verified
            or verify_sources(root) != source_freeze_sha256
            or digest(freeze) != source_freeze_sha256):
        raise RuntimeError("QUALIFIED_RUNTIME99_SOURCE_CHANGED_BEFORE_WRITE")
    _verify_qualified_runtime99_native_artifacts(root, parent_build, proof["parent_freeze"])
    manifest_path = root / "evidence/build/manifest.json"
    history = root / "evidence/build/history"
    action_dir_arg = Path(directory)
    if action_dir_arg.is_symlink():
        raise RuntimeError("QUALIFIED_RUNTIME99_ACTION_DIRECTORY_SCOPE")
    action_dir = action_dir_arg.resolve(strict=True)
    if not action_dir.is_relative_to(root):
        raise RuntimeError("QUALIFIED_RUNTIME99_ACTION_DIRECTORY_SCOPE")
    proof_path = action_dir / "qualified-runtime99-controller-rekey-proof.json"
    if proof_path.is_symlink() or proof_path.exists():
        raise RuntimeError("QUALIFIED_RUNTIME99_PROOF_OUTPUT_EXISTS")
    supersede_json(manifest_path, successor_build, history)
    manifest_ref = {"path": str(manifest_path.relative_to(root)), "bytes": manifest_path.stat().st_size,
                    "sha256": digest(manifest_path)}
    proof_doc = {
        "schema": "qualified-runtime99-controller-build-rekey-proof-v1",
        "status": "QUALIFIED_RUNTIME99_CONTROLLER_REKEY_BUILT_NOT_DEPLOYED",
        "campaign_id": "lambda-granular-v3-capture-r10",
        "source_freeze_ref": {"path": freeze_rel, "bytes": Path(freeze).stat().st_size,
                              "sha256": source_freeze_sha256},
        "successor_build_ref": manifest_ref,
        "native_parent_runtime": parent_identity,
        "native_parent_refs": proof["parent_refs"],
        "prefreeze_review_ref": proof["bridge_review_ref"],
        "staged_manifest_ref": proof["staged_manifest_ref"],
        "preflight_result_ref": proof["preflight_result_ref"],
        "native_parent_proof_refs": preflight["prior_native_proof_refs"],
        "normalized_source_authority_sha256": proof["authority_sha256"],
        "source_patch_paths": patch_paths,
        "compiler_input_paths": compiler_inputs,
        "native_artifacts": native_artifacts,
        "hosted_toolchain_manifest_ref": proof["hosted_toolchain_ref"],
        "campaign_admission": False,
        "deployment_authorized": False,
        "scientific_qualification_reuse": False,
    }
    atomic_create_json(proof_path, proof_doc)
    return {"status": "BUILT_NOT_DEPLOYED", "artifact_paths": [
        root / parent_build["worker_package_path"], root / parent_build["telemetry_layer_path"],
        root / parent_build["lambda_dir"] / "bootstrap/bootstrap",
        root / parent_build["lambda_dir"] / "telemetry-extension/bootstrap",
        root / PurePosixPath(parent_build["lambda_dir"]).parent / "telemetry-limit-launcher",
        Path(freeze), manifest_path, proof_path,
    ]}


def build(root, directory, reuse_identical_worker=False, reuse_qualified_runtime99_controller=False,
          combined_allocation_review=None):
    if combined_allocation_review is not None and (reuse_identical_worker or reuse_qualified_runtime99_controller):
        raise ValueError("BUILD_REUSE_MODES_MUTUALLY_EXCLUSIVE")
    if reuse_identical_worker and reuse_qualified_runtime99_controller:
        raise ValueError("BUILD_REUSE_MODES_MUTUALLY_EXCLUSIVE")
    verified = require_verified_sources(root)
    root = Path(root).resolve()
    # Artifact names are keyed by the immutable source closure. Keep previous
    # packages intact and let the mutable manifest point at the active build.
    freeze = freeze_sources(root, allow_pending_approvals=True)
    source_freeze_sha = digest(freeze)
    if reuse_qualified_runtime99_controller:
        return _build_qualified_runtime99_controller_rekey(root, directory, verified, freeze, source_freeze_sha)
    if combined_allocation_review is not None:
        from combined_allocation_qualification import file_ref, prepare_successor_manifest

        review = file_ref(root, combined_allocation_review)
        manifest = prepare_successor_manifest(root, review, hashlib.sha256(json_bytes(verified)).hexdigest())
        manifest_path = root / 'evidence/build/manifest.json'
        supersede_json(manifest_path, manifest, root / 'evidence/build/history')
        return {'status': 'BUILT_NOT_DEPLOYED', 'artifact_paths': [
            manifest_path, freeze, root / review['path'],
            root / manifest['worker_package_path'], root / manifest['telemetry_layer_path'],
        ]}
    artifact_dir = Path('evidence/build/artifacts') / source_freeze_sha
    artifact_dir_abs = root / artifact_dir
    lambda_dir = artifact_dir / 'lambda'
    config_path = root / 'config/campaign.json'
    capture_mode = platform_capture_mode(json.loads(config_path.read_text()) if config_path.exists() else {})
    toolchain_path = root / 'config/build-toolchain.json'
    toolchain = json.loads(toolchain_path.read_text()) if toolchain_path.is_file() else None
    build_env = os.environ.copy()
    overridden_profile_environment = sorted(
        key for key in build_env
        if (key.startswith('CARGO_PROFILE_')
            or key in ('RUSTFLAGS', 'CARGO_ENCODED_RUSTFLAGS', 'CARGO_BUILD_RUSTFLAGS')
            or (key.startswith('CARGO_TARGET_') and key.endswith('_RUSTFLAGS')))
    )
    for key in overridden_profile_environment:
        build_env.pop(key, None)
    if toolchain:
        for item in toolchain.get('tools', {}).values():
            candidate = root / item['path']
            if candidate.stat().st_size != item['bytes'] or digest(candidate) != item['sha256']:
                raise ValueError('PINNED_BUILD_TOOL_CHANGED:' + item['path'])
        cargo_lambda = root / toolchain['tools']['cargo_lambda_executable']['path']
        zig = root / toolchain['tools']['zig_executable']['path']
        build_env['PATH'] = os.pathsep.join((str(cargo_lambda.parent), str(zig.parent), build_env.get('PATH', '')))
    command = ['cargo', 'lambda', 'build', '--release', '--locked', '--offline', '--x86-64', '--features', 'lambda', '--bin', 'bootstrap',
               '--lambda-dir', str(lambda_dir), '--output-format', 'binary', '-j', '4']
    extension_command = None if capture_mode == 'telemetry_api_internal' else [
        'cargo', 'lambda', 'build', '--release', '--locked', '--offline', '--x86-64', '--features', 'lambda', '--bin', 'telemetry-extension',
        '--lambda-dir', str(lambda_dir), '--output-format', 'binary', '-j', '4']
    if extension_command:
        extension_command.extend(['--config', EXTENSION_PROFILE_OVERRIDE])
    launcher_source = root / 'src/bin/telemetry_limit_launcher.c'
    launcher_license = root / 'src/bin/musl-COPYRIGHT.txt'
    launcher = artifact_dir_abs / 'telemetry-limit-launcher'
    launcher_command = None
    if extension_command:
        if not launcher_source.is_file() or not launcher_license.is_file():
            raise RuntimeError('TELEMETRY_LIMIT_LAUNCHER_SOURCE_OR_LICENSE_MISSING')
        if not toolchain:
            raise RuntimeError('PINNED_ZIG_TOOLCHAIN_REQUIRED_FOR_STATIC_TELEMETRY_LAUNCHER')
        zig = root / toolchain['tools']['zig_executable']['path']
        launcher_command = [str(zig), 'cc', '-target', 'x86_64-linux-musl', '-static', '-Os',
                            '-fno-stack-protector', '-Wl,--build-id=none', str(launcher_source), '-o', str(launcher)]
    reused_manifest = None
    reuse_reason = None
    cargo_lambda_available = bool(shutil.which('cargo-lambda', path=build_env.get('PATH')))
    if not toolchain and not cargo_lambda_available:
        cargo_lambda_available = os.system('command -v cargo-lambda >/dev/null 2>&1') == 0
    if cargo_lambda_available and not reuse_identical_worker:
        subprocess_checked(command, root, directory, 'lambda-build', env=build_env)
        if extension_command:
            subprocess_checked(extension_command, root, directory, 'telemetry-extension-build', env=build_env)
    else:
        reuse_error_prefix = ('IDENTICAL_WORKER_REUSE' if reuse_identical_worker
                              else 'CARGO_LAMBDA_UNAVAILABLE')
        # Controller/archive-only edits do not change the already-built worker.
        # Reuse is admitted only when every worker/compiler input in the prior
        # frozen closure and all external launcher identities verify.
        prior_path = root / 'evidence/build/manifest.json'
        prior = json.loads(prior_path.read_text()) if prior_path.is_file() else None
        old_hash = prior.get('source_freeze_sha256') if prior else None
        old_freeze = root / 'evidence/source/history' / f'freeze.json.{old_hash}.json' if old_hash else None
        if not old_freeze or not old_freeze.is_file() or digest(old_freeze) != old_hash:
            raise RuntimeError(reuse_error_prefix + '_AND_PRIOR_FROZEN_BUILD_NOT_RECOVERABLE')
        old_rows = {item['path']: item for item in json.loads(old_freeze.read_text())['artifacts']}
        current_worker_inputs = {str(p.relative_to(root)) for p in source_paths(root)
                                 if requires_worker_rebuild(root, p)}
        prior_worker_inputs = set()
        for rel in old_rows:
            relative = Path(rel)
            if relative.is_absolute() or '..' in relative.parts:
                raise RuntimeError(reuse_error_prefix + '_AND_PRIOR_FROZEN_INPUT_PATH_INVALID:' + rel)
            candidate = root / relative
            if requires_worker_rebuild(root, candidate):
                prior_worker_inputs.add(rel)
        if prior_worker_inputs != current_worker_inputs:
            raise RuntimeError(reuse_error_prefix + '_AND_WORKER_INPUT_SET_CHANGED')
        for rel in sorted(current_worker_inputs):
            source = root / rel
            old = old_rows.get(rel)
            if old is None or old['sha256'] != digest(source) or old['bytes'] != source.stat().st_size:
                raise RuntimeError(reuse_error_prefix + '_AND_WORKER_INPUT_CHANGED:' + rel)
        old_lambda_dir = root / prior.get('lambda_dir', '')
        if (old_lambda_dir.is_symlink() or not old_lambda_dir.is_dir()
                or not old_lambda_dir.resolve().is_relative_to(root)):
            raise RuntimeError(reuse_error_prefix + '_AND_PRIOR_ARTIFACT_PATH_INVALID')
        old_artifact_dir = old_lambda_dir.parent
        old_binary = old_lambda_dir / 'bootstrap/bootstrap'
        old_extension = old_lambda_dir / 'telemetry-extension/bootstrap'
        if not old_extension.is_file():
            old_extension = old_lambda_dir / 'telemetry-extension/telemetry-extension'
        old_launcher = old_artifact_dir / 'telemetry-limit-launcher'
        if not old_binary.is_file() or (extension_command and not old_extension.is_file()):
            raise RuntimeError(reuse_error_prefix + '_AND_PRIOR_BINARY_MISSING')
        if digest(old_binary) != prior.get('bootstrap_sha256') or (extension_command and digest(old_extension) != prior.get('extension_sha256')):
            raise RuntimeError(reuse_error_prefix + '_AND_PRIOR_BINARY_CHANGED')

        def normalize_lambda_dir(argv):
            normalized = list(argv or [])
            try:
                index = normalized.index('--lambda-dir')
                normalized[index + 1] = '<lambda-dir>'
            except (ValueError, IndexError):
                pass
            return normalized

        if (normalize_lambda_dir(prior.get('command')) != normalize_lambda_dir(command)
                or prior.get('build_toolchain') != toolchain):
            raise RuntimeError(reuse_error_prefix + '_AND_PRIOR_BUILD_COMMAND_MISMATCH')
        if extension_command and (
                prior.get('extension_build_profile') != EXTENSION_BUILD_PROFILE
                or prior.get('bootstrap_build_profile') != BOOTSTRAP_BUILD_PROFILE
                or normalize_lambda_dir(prior.get('extension_command')) != normalize_lambda_dir(extension_command)
                or prior.get('extension_profile_override') != EXTENSION_PROFILE_OVERRIDE):
            raise RuntimeError(reuse_error_prefix + '_AND_PRIOR_EXTENSION_PROFILE_MISMATCH')
        if extension_command:
            if not old_launcher.is_file() or digest(old_launcher) != prior.get('launcher_sha256'):
                raise RuntimeError(reuse_error_prefix + '_AND_PRIOR_LAUNCHER_BINARY_CHANGED_OR_MISSING')
            if (prior.get('launcher_source_sha256') != digest(launcher_source)
                    or prior.get('launcher_license_sha256') != digest(launcher_license)):
                raise RuntimeError(reuse_error_prefix + '_AND_PRIOR_LAUNCHER_SOURCE_CHANGED')
            if normalize_command_output(prior.get('launcher_command')) != normalize_command_output(launcher_command):
                raise RuntimeError(reuse_error_prefix + '_AND_PRIOR_LAUNCHER_COMMAND_MISMATCH')
        binary = artifact_dir_abs / 'lambda/bootstrap/bootstrap'
        extension = artifact_dir_abs / 'lambda/telemetry-extension/bootstrap' if extension_command else None
        binary.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(old_binary, binary)
        if extension_command:
            extension.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(old_extension, extension)
            shutil.copyfile(old_launcher, launcher)
        reused_manifest = digest(prior_path)
        reuse_reason = ('EXPLICIT_IDENTICAL_WORKER_OPT_IN' if reuse_identical_worker
                        else 'CARGO_LAMBDA_UNAVAILABLE_STRICT_REUSE_FALLBACK')
    binary = artifact_dir_abs / 'lambda/bootstrap/bootstrap'
    extension = None
    if extension_command:
        extension = artifact_dir_abs / 'lambda/telemetry-extension/bootstrap'
        if not extension.exists():
            extension = artifact_dir_abs / 'lambda/telemetry-extension/telemetry-extension'
        if cargo_lambda_available and not reuse_identical_worker:
            subprocess_checked(launcher_command, root, directory, 'telemetry-limit-launcher-build', env=build_env)
    if source_identity(root, allow_pending_approvals=True) != verified:
        raise ValueError('SOURCE_CHANGED_DURING_BUILD; no deployable build gate may be issued')
    # e_machine 62 is x86-64. Never deploy the host macOS binary accidentally.
    for candidate in (binary, *([extension] if extension else [])):
        with candidate.open('rb') as stream:
            header = stream.read(64)
        if header[:4] != b'\x7fELF' or header[4] != 2 or int.from_bytes(header[18:20], 'little') != 62:
            raise ValueError('PACKAGE_BINARY_IS_NOT_X86_64_ELF:' + str(candidate))
    if extension:
        data = launcher.read_bytes()
        if (len(data) < 64 or data[:4] != b'\x7fELF' or data[4] != 2 or data[5] != 1
                or data[6] != 1 or int.from_bytes(data[16:18], 'little') not in (2, 3)
                or int.from_bytes(data[18:20], 'little') != 62
                or int.from_bytes(data[20:24], 'little') != 1
                or int.from_bytes(data[52:54], 'little') < 64):
            raise ValueError('PACKAGE_LAUNCHER_IS_NOT_X86_64_ELF:' + str(launcher))
        phoff = int.from_bytes(data[32:40], 'little')
        phentsize = int.from_bytes(data[54:56], 'little')
        phnum = int.from_bytes(data[56:58], 'little')
        if phnum == 0 or phoff < 64 or phentsize < 56 or phoff + phentsize * phnum > len(data):
            raise ValueError('PACKAGE_LAUNCHER_HAS_INVALID_PROGRAM_HEADERS:' + str(launcher))
        if any(int.from_bytes(data[phoff + i * phentsize:phoff + i * phentsize + 4], 'little') == 3 for i in range(phnum)):
            raise ValueError('PACKAGE_LAUNCHER_HAS_PT_INTERP:' + str(launcher))
    import io
    def package_binary(name, source, destination):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as package:
            item = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            item.external_attr = 0o100755 << 16
            item.compress_type = zipfile.ZIP_DEFLATED
            package.writestr(item, source.read_bytes())
        atomic_create(destination, buffer.getvalue())
    destination = artifact_dir_abs / 'worker.zip'
    layer = artifact_dir_abs / 'telemetry-layer.zip'
    package_binary('bootstrap', binary, destination)
    if extension:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as package:
            for name, source, mode in (
                    ('extensions/granular-telemetry', launcher, 0o100755),
                    ('granular-telemetry/telemetry-extension', extension, 0o100755),
                    ('granular-telemetry/musl-COPYRIGHT.txt', launcher_license, 0o100644)):
                item = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                item.external_attr = mode << 16
                item.compress_type = zipfile.ZIP_DEFLATED
                package.writestr(item, source.read_bytes())
        atomic_create(layer, buffer.getvalue())
    manifest = root / 'evidence/build/manifest.json'
    manifest_record = {'schema_version': 5, 'architecture': 'x86_64', 'package_sha256': digest(destination),
                                 'bootstrap_sha256': digest(binary), 'extension_sha256': digest(extension) if extension else None,
                                 'launcher_sha256': digest(launcher) if extension else None,
                                 'launcher_source_sha256': digest(launcher_source) if extension else None,
                                 'launcher_license_sha256': digest(launcher_license) if extension else None,
                                 'launcher_command': launcher_command,
                                 'extension_payload_install_path': '/opt/granular-telemetry/telemetry-extension' if extension else None,
                                 'remote_trace_memory_identity': ({
                                     'worker_fixed_heap_bytes': 16 * 1024 ** 2,
                                     'worker_producer_arena_bytes': 4 * 1024 ** 2,
                                     'helper_rlimit_as_bytes': 40 * 1024 ** 2,
                                     'helper_rust_global_alloc_cap_bytes': 31 * 1024 ** 2,
                                     'shared_ring_mapping_bytes': 1_052_672,
                                     'ring_slots': 4096,
                                     'ring_record_bytes': 176,
                                     'trace_protocol_version': 1,
                                     'producer_wait_ms': 100,
                                 } if extension else None),
                                 'launcher_rlimit_as_bytes': 40 * 1024 ** 2 if extension else None,
                                 'telemetry_layer_sha256': digest(layer) if extension else None,
                                 'extension_install_path': 'INTERNAL_RUNTIME_THREADS_IN_BOOTSTRAP' if capture_mode == 'telemetry_api_internal' else ('/opt/extensions/granular-telemetry' if extension else None),
                                 'platform_capture_mode': capture_mode,
                                 'extension_deployment_status': 'INTERNAL_RUNTIME_THREADS_NOT_A_LAYER' if capture_mode == 'telemetry_api_internal' else ('NOT_DEPLOYED' if capture_mode == 'cloudwatch_only' else 'PENDING_DEPLOYMENT'),
                                 'source_freeze_sha256': digest(freeze),
                                 'worker_package_path': str(destination.relative_to(root)),
                                 'telemetry_layer_path': str(layer.relative_to(root)) if extension else None,
                                 'lambda_dir': str(lambda_dir),
                                 'verified_source_identity_sha256': hashlib.sha256(json_bytes(verified)).hexdigest(),
                                 'command': command, 'extension_command': extension_command,
                                 'bootstrap_build_profile': BOOTSTRAP_BUILD_PROFILE if extension else None,
                                 'extension_build_profile': EXTENSION_BUILD_PROFILE if extension else None,
                                 'extension_profile_override': EXTENSION_PROFILE_OVERRIDE if extension else None,
                                 'profile_environment_policy': {
                                     'removed_ambient_override_names': overridden_profile_environment,
                                     'policy': 'CARGO_PROFILE_* and rustflags overrides are removed before pinned release builds',
                                 },
                                 'build_toolchain': toolchain,
                                 'reuse_identical_worker_requested': bool(reuse_identical_worker),
                                 'reuse_reason': reuse_reason,
                                 'pending_approval_references': json.loads(freeze.read_text()).get('pending_approval_references', [])}
    if reused_manifest:
        manifest_record.update(build_mode='REUSED_IDENTICAL_FROZEN_WORKER_BINARIES', previous_build_manifest_sha256=reused_manifest,
            reuse_check='All src/, crates/, Cargo manifests and locked dependency inputs matched the previously frozen source closure; controller Python changes are represented in the new source identity.')
    supersede_json(manifest, manifest_record, root / 'evidence/build/history')
    return {'status': 'BUILT_NOT_DEPLOYED',
            'artifact_paths': [destination, manifest, freeze, *([layer] if extension else [])]}


def launch_preconditions(root):
    campaign_path = Path(root) / 'config/campaign.json'
    campaign = json.loads(campaign_path.read_text())
    allocation_path = Path(root) / 'config/telemetry-allocation-contract-v2.json'
    allocation = json.loads(allocation_path.read_text()) if allocation_path.is_file() else {}
    require_telemetry_allocation_qualification(root, allocation)
    owner_gate = campaign.get('deployment_owner_clarification', {})
    owner_identity_matches = owner_gate.get('campaign_id') == campaign.get('campaign_id')
    recorded_approval = owner_gate.get('status') == 'APPROVED' and bool(owner_gate.get('approval_path'))
    user_scope_authorized = (
        owner_gate.get('status') == 'USER_SCOPE_AUTHORIZED_QUALIFICATION_PENDING'
        and owner_gate.get('authorization_basis') == (
            'Direct user instruction authorizes including AWS SDK, TLS, runtime, and native paths in the requested strict memory scope; it does not claim qualification or approve a policy deviation.'
        )
    )
    if not owner_identity_matches or not (recorded_approval or user_scope_authorized):
        raise RuntimeError('DEPLOYMENT_BLOCKED_PENDING_OWNER_CLARIFICATION')
    from auxiliary_schema import require_compatible
    require_compatible(root)
    require_gate(root, 'build')
    require_gate(root, 'forecast')
    require_gate(root, 'inputs')
    require_gate(root, 'input-heads')
    path = Path(root) / 'evidence/budget/launch-forecast.json'
    forecast = json.loads(path.read_text())
    if forecast.get('config_sha256') != digest(Path(root) / 'config/campaign.json'):
        raise ValueError('FORECAST_CONFIGURATION_CHANGED')
    if not forecast.get('created_utc') or not forecast.get('price_sources') or not forecast.get('request_count_upper_bound') == 15584:
        raise ValueError('CURRENT_PRICE_REQUEST_STORAGE_FORECAST_REQUIRED')
    price_check = forecast.get('price_currentness_check', {})
    check_path = Path(root) / price_check.get('path', '')
    if (not price_check.get('path') or check_path.is_symlink() or not check_path.is_file()
            or digest(check_path) != price_check.get('sha256')
            or json.loads(check_path.read_text()).get('checked_at_utc') != price_check.get('checked_at_utc')):
        raise ValueError('LIVE_PRICE_INDEX_CURRENTNESS_RECEIPT_MISSING_OR_CHANGED')
    for name in ('lambda_compute_usd_upper_bound', 's3_requests_usd_upper_bound', 'archive_storage_gb_upper_bound'):
        if not isinstance(forecast.get(name), (int, float)) or forecast[name] < 0:
            raise ValueError('INCOMPLETE_FORECAST:' + name)
    verify_sources(root)
    catalog = json.loads((Path(root) / 'config/preinvoke-catalog.json').read_text())
    if len(catalog.get('cells', {})) != 160:
        raise ValueError('COMPLETE_PREINVOKE_PLAN_CATALOG_REQUIRED')


def require_telemetry_allocation_qualification(root, allocation):
    build_path = Path(root) / 'evidence/build/manifest.json'
    if build_path.is_file():
        build = json.loads(build_path.read_text())
        transition_data = build.get('controller_transition') or {}
        if 'combined_allocation_review_ref' in transition_data:
            if allocation.get('contract_id') != 'lambda-granular-v3-remote-helper-telemetry-allocation-v1':
                raise ValueError('COMBINED_ALLOCATION_CONTRACT_MISMATCH')
            qualification_allocation_evidence(root)
            return
    import current_native_qualification_transition as transition
    if (Path(root) / transition.REVIEW_PATH).is_file():
        transition.verify(root, allocation)
        return
    root = Path(root).resolve()
    expected_receipt = allocation.get('qualification_receipt_path')
    if expected_receipt != 'evidence/qualification/telemetry-allocation-x86.json':
        raise RuntimeError('DEPLOYMENT_BLOCKED_TELEMETRY_ALLOCATION_CONTRACT_INVALID')
    relative = Path(expected_receipt)
    path = root / relative
    if (relative.is_absolute() or '..' in relative.parts or path.is_symlink()
            or not path.resolve().is_relative_to(root) or not path.is_file()):
        raise RuntimeError('DEPLOYMENT_BLOCKED_TELEMETRY_ALLOCATION_NOT_QUALIFIED')
    receipt = json.loads(path.read_text())
    required_scope = set(allocation.get('requested_scope', []))
    covered_scope = set(receipt.get('covered_scope', []))
    build_path = root / 'evidence/build/manifest.json'
    freeze_path = root / 'evidence/source/freeze.json'
    if (not build_path.is_file() or build_path.is_symlink()
            or not freeze_path.is_file() or freeze_path.is_symlink()):
        raise RuntimeError('DEPLOYMENT_BLOCKED_TELEMETRY_BUILD_IDENTITY_MISSING')
    build = json.loads(build_path.read_text())
    remote_identity = {
        'worker_fixed_heap_bytes': 16 * 1024 ** 2,
        'worker_producer_arena_bytes': 4 * 1024 ** 2,
        'helper_rlimit_as_bytes': 40 * 1024 ** 2,
        'helper_rust_global_alloc_cap_bytes': 31 * 1024 ** 2,
        'shared_ring_mapping_bytes': 1_052_672,
        'ring_slots': 4096,
        'ring_record_bytes': 176,
        'trace_protocol_version': 1,
        'producer_wait_ms': 100,
    }
    try:
        worker_package = build_artifact_path(root, 'worker_package_path', 'worker.zip')
        telemetry_layer = build_artifact_path(root, 'telemetry_layer_path', 'telemetry-layer.zip')
    except (OSError, ValueError) as error:
        raise RuntimeError('DEPLOYMENT_BLOCKED_TELEMETRY_BUILD_ARTIFACT_MISSING') from error
    import local_native_qualification_compatibility as compatibility
    identity_matches = (
        digest(path) == compatibility.PARENT_RECEIPT_SHA256
        and receipt.get('qualification_stage') == 'LOCAL_PINNED_X86_READINESS'
        and receipt.get('architecture') == 'x86_64'
        and receipt.get('source_freeze_sha256') == digest(freeze_path) == build.get('source_freeze_sha256')
        and receipt.get('build_manifest_sha256') == digest(build_path)
        and receipt.get('worker_package_sha256') == digest(worker_package) == build.get('package_sha256')
        and receipt.get('telemetry_layer_sha256') == digest(telemetry_layer) == build.get('telemetry_layer_sha256')
        and receipt.get('remote_trace_memory_identity') == remote_identity
        and build.get('architecture') == 'x86_64'
        and build.get('remote_trace_memory_identity') == remote_identity
        and build.get('launcher_rlimit_as_bytes') == 40 * 1024 ** 2
        and build.get('extension_payload_install_path') == '/opt/granular-telemetry/telemetry-extension'
        and build.get('extension_build_profile') == EXTENSION_BUILD_PROFILE
        and build.get('bootstrap_build_profile') == BOOTSTRAP_BUILD_PROFILE
        and build.get('extension_profile_override') == EXTENSION_PROFILE_OVERRIDE
    )
    if not identity_matches:
        import local_native_qualification_compatibility as compatibility
        try:
            derivation = compatibility.verify(root)
        except (compatibility.CompatibilityError, OSError, ValueError) as error:
            raise RuntimeError('DEPLOYMENT_BLOCKED_TELEMETRY_ALLOCATION_SCOPE_NOT_PROVEN') from error
        identity_matches = (
            derivation.get('status') == 'COMPATIBLE_LOCAL_NATIVE_PARENT_NOT_CAMPAIGN_ADMISSION'
            and derivation.get('parent_receipt_sha256') == digest(path)
            and derivation.get('successor_source_freeze_sha256') == digest(freeze_path)
            and derivation.get('successor_build_manifest_sha256') == digest(build_path)
            and derivation.get('local_native_evidence_reused') is True
            and derivation.get('fresh_native_measurement') is False
            and derivation.get('campaign_admission') is False
            and derivation.get('deployment_or_readiness_claim') is False
        )
    if (receipt.get('contract_id') != allocation.get('contract_id')
            or receipt.get('outcome') != 'PASS' or not required_scope.issubset(covered_scope)
            or not identity_matches):
        raise RuntimeError('DEPLOYMENT_BLOCKED_TELEMETRY_ALLOCATION_SCOPE_NOT_PROVEN')


def identity_coverage_rows(root, records, records_by_block, generation_cohorts,
                           archive_only_predicate=None):
    """Separate verified audit-not-run failures from trace-identity samples.

    The attempt remains in ``records`` and ineligible counts. It is excluded
    only from the identity-validation population when the controller verifies
    its original dispatch, request, partial auditor receipt, and chunk proofs.
    """
    if archive_only_predicate is None:
        from controller import is_partial_audit_incomplete_outcome as archive_only_predicate
    dispatch_by_attempt = {}
    for block, rows in records_by_block.items():
        cohort = generation_cohorts.get(block)
        current_ids = cohort.get('current_attempt_ids') if cohort else None
        for row in rows:
            if row.get('record_type') != 'DISPATCH':
                continue
            if current_ids is not None and row.get('attempt_id') not in current_ids:
                continue
            dispatch_by_attempt[row.get('attempt_id')] = row
    identity_rows = []
    archive_incomplete_attempt_ids = []
    for row in records:
        if (not row['observation'].get('query_success') or row['block'] == 'calibration'
                or row['cell_id'].endswith('-off')):
            continue
        dispatch = dispatch_by_attempt.get(row.get('attempt_id'))
        if dispatch is not None and archive_only_predicate(root, row, dispatch):
            archive_incomplete_attempt_ids.append(row['attempt_id'])
        else:
            identity_rows.append(row)
    return identity_rows, sorted(archive_incomplete_attempt_ids)


REVIEWED_IDENTITY_LOSS_ATTEMPT_IDS = frozenset((
    '2f495869-014d-4cc3-a224-35f142190820',
    '371dc6b5-19c4-4c92-8faa-67af30e9380f',
    '4bef18e4-c007-484a-85ad-da8efa6cdf27',
    '56763f9a-7f06-4fa0-9e16-c5f38a8214cc',
    '64997002-9107-4576-b0a8-19e7821f6c17',
    '82ed40f0-973b-492b-9bd8-3c779b803a6a',
    '8bb88a27-e892-4867-bedc-722d0058fcfa',
    'b7d90a34-dc12-4f59-b6ac-3fce136453ad',
    'fcad928b-9cfb-41ca-ad0b-42a646d647f5',
))


def separate_reviewed_recorder_loss_identity_rows(root, config, rows, records_by_block):
    """Disclose settled capture losses without treating their traces as samples."""
    from controller import reviewed_recorder_capacity_loss
    identity_rows, reviewed_losses = [], []
    for row in rows:
        coverage = row.get('observation', {}).get('trace_identity_coverage', {})
        qualification = row.get('qualification', {})
        if (row.get('attempt_id') in REVIEWED_IDENTITY_LOSS_ATTEMPT_IDS
                and row.get('block') == 'overhead'
                and qualification.get('benchmark_eligible') is False
                and qualification.get('trace_complete') is False
                and coverage == {'complete': False, 'errors': ['TRACE_AUDIT_NOT_RUN']}
                and reviewed_recorder_capacity_loss(
                    root, config, 'overhead', row, records_by_block['overhead'])):
            reviewed_losses.append(row['attempt_id'])
        else:
            identity_rows.append(row)
    if (len(reviewed_losses) != len(REVIEWED_IDENTITY_LOSS_ATTEMPT_IDS)
            or set(reviewed_losses) != REVIEWED_IDENTITY_LOSS_ATTEMPT_IDS):
        raise ValueError('REVIEWED_IDENTITY_LOSS_EXACT_POPULATION_REQUIRED')
    return identity_rows, sorted(reviewed_losses)


EXPECTED_STRESS_ACCOUNTING_SHA256 = '95e42f6980425d9413355860059ef89a3608cd215cad543b624a657203f5b651'
EXPECTED_FAULT_ACCOUNTING_SHA256 = 'af4e69fad43c56967d1147cc16eb1d6b66f8546defc0ffb816609e8e6b338831'
EXPECTED_FAULT_BINDING_PRODUCER_SHA256 = 'dae27a0553e7963324d1b70ab9da00cf848f166facd3f3403ddca611b873437f'
HISTORICAL_STRESS_GATE_SHA256 = 'f95c1ec9668cacdc6f1ffe588c6457fbf6668a270cbc148fd79d78a9e327426f'
HISTORICAL_STRESS_RECEIPT_PATH = 'evidence/actions/6ac9ed1cbc3b4c61bf022302b305e10e/terminal.json'
HISTORICAL_STRESS_RECEIPT_SHA256 = '9b2114cc2189b9b4f5571df07dee17e9242c005890f6a08fdde8b0dece75115b'
HISTORICAL_STRESS_BINDING = {
    'block': 'stress',
    'deployment_cohort': {
        'build_manifest_sha256': '223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8',
        'function_prefix': 'harsh-lambda-granular-v3-r10-g8e9c080bdedb-223b10ea',
        'source_freeze_sha256': '8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f',
        'telemetry_layer_sha256': '613d82e995075e5712363269d3f56a577908a34fa0ee6edb7a8dbbe7faa29db7',
        'worker_package_sha256': '8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea',
    },
    'ledger_path': 'evidence/raw/stress.jsonl',
    'ledger_sha256': 'e9c78b6374e2d5fd363a73d103bd326e8eb559ed7687e15f0dff54ba0960683b',
    'order_path': 'evidence/orders/stress.json',
    'order_sha256': '1a3a0379da7e5c36d919a2a1c7d3af64eaa8e30aa144d188e4bf449193923f1c',
    'restart_review_sha256': None,
    'terminal_full_block': True,
}


def _load_pinned_qualification_accounting_module(root, relative, expected_sha256):
    relative_path = Path(relative)
    if relative_path.is_absolute() or '..' in relative_path.parts:
        raise ValueError('ACCOUNTING_SOURCE_PATH_NOT_RELATIVE')
    root = Path(root).resolve()
    path = root
    for part in relative_path.parts:
        path = path / part
        if path.is_symlink():
            raise ValueError('ACCOUNTING_SOURCE_SYMLINK:' + relative)
    if not path.is_file():
        raise ValueError('ACCOUNTING_SOURCE_MISSING:' + relative)
    source = path.read_bytes()
    if len(source) > 8 * 1024 * 1024:
        raise ValueError('ACCOUNTING_SOURCE_SIZE_CAP:' + relative)
    actual_sha = hashlib.sha256(source).hexdigest()
    if actual_sha != expected_sha256:
        raise ValueError('ACCOUNTING_SOURCE_PIN_MISMATCH:' + relative)
    module_name = '_qualification_accounting_' + Path(relative).stem + '_' + actual_sha[:16]
    cached = sys.modules.get(module_name)
    expected_path = str(path.resolve())
    if cached is not None and getattr(cached, '__file__', None) != expected_path:
        raise ValueError('ACCOUNTING_SOURCE_CACHED_ORIGIN_MISMATCH:' + relative)
    module = types.ModuleType(module_name)
    module.__file__ = expected_path
    module.__package__ = ''
    module.__spec__ = __import__('importlib.util', fromlist=['spec_from_file_location']).spec_from_file_location(module_name, path)
    sys.modules[module_name] = module
    try:
        exec(compile(source, expected_path, 'exec'), module.__dict__)
    except Exception as error:
        raise ValueError('ACCOUNTING_SOURCE_LOAD_FAILED:' + relative + ':' + type(error).__name__) from None
    return module, {'path': relative, 'bytes': len(source), 'sha256': actual_sha}


def _validated_accounting_refs(root, refs):
    root = Path(root).resolve()
    unique = {}
    for ref in refs:
        if ref is None:
            continue
        if (not isinstance(ref, dict) or not isinstance(ref.get('path'), str)
                or not isinstance(ref.get('bytes'), int) or isinstance(ref.get('bytes'), bool)
                or not isinstance(ref.get('sha256'), str)):
            raise ValueError('ACCOUNTING_OUTPUT_REF_MALFORMED')
        relative = Path(ref['path'])
        if relative.is_absolute() or '..' in relative.parts:
            raise ValueError('ACCOUNTING_OUTPUT_REF_UNSAFE_PATH')
        path = root
        for part in relative.parts:
            path = path / part
            if path.is_symlink():
                raise ValueError('ACCOUNTING_OUTPUT_REF_SYMLINK:' + ref['path'])
        if not path.is_file():
            raise ValueError('ACCOUNTING_OUTPUT_REF_MISSING:' + ref['path'])
        raw = path.read_bytes()
        actual_sha = hashlib.sha256(raw).hexdigest()
        if len(raw) != ref['bytes'] or actual_sha != ref['sha256']:
            raise ValueError('ACCOUNTING_OUTPUT_REF_CHANGED:' + ref['path'])
        normalized = {'path': relative.as_posix(), 'bytes': len(raw), 'sha256': actual_sha}
        previous = unique.get(normalized['path'])
        if previous is not None and previous != normalized:
            raise ValueError('ACCOUNTING_OUTPUT_REF_CONFLICT:' + normalized['path'])
        unique[normalized['path']] = normalized
    return [unique[path] for path in sorted(unique)]


def _platform_stress_evidence(root):
    """Shared strict platform-stress proof used by qualification and its alias."""
    root = Path(root)
    require_gate(root, 'stress')
    gate_path_value = gate_path(root, 'platform-stress')
    if not gate_path_value.is_file() or gate_path_value.is_symlink():
        raise RuntimeError('REQUIRED_GATE_MISSING:platform-stress')
    gate_raw = gate_path_value.read_bytes()
    gate_digest = hashlib.sha256(gate_raw).hexdigest()
    if gate_digest != HISTORICAL_STRESS_GATE_SHA256:
        require_gate(root, 'platform-stress')
        stress_accounting = None
        stress_mode = 'CURRENT_FULL_PLATFORM_CAPTURE_GATE'
    else:
        gate = json.loads(gate_raw)
        if (gate.get('name') != 'platform-stress'
                or gate.get('receipt_path') != HISTORICAL_STRESS_RECEIPT_PATH
                or gate.get('receipt_sha256') != HISTORICAL_STRESS_RECEIPT_SHA256
                or gate.get('ledger_binding') != HISTORICAL_STRESS_BINDING):
            raise ValueError('HISTORICAL_STRESS_GATE_BINDING_MISMATCH')
        receipt_path = root / HISTORICAL_STRESS_RECEIPT_PATH
        if receipt_path.is_symlink() or not receipt_path.is_file():
            raise ValueError('HISTORICAL_STRESS_RECEIPT_MISSING')
        receipt_raw = receipt_path.read_bytes()
        if hashlib.sha256(receipt_raw).hexdigest() != HISTORICAL_STRESS_RECEIPT_SHA256:
            raise ValueError('HISTORICAL_STRESS_RECEIPT_CHANGED')
        receipt = json.loads(receipt_raw)
        if (receipt.get('action_id') != '6ac9ed1cbc3b4c61bf022302b305e10e'
                or receipt.get('status') != 'SUCCEEDED' or receipt.get('exit_code') != 0):
            raise ValueError('HISTORICAL_STRESS_RECEIPT_NOT_SUCCESSFUL')
        stress_module, stress_module_ref = _load_pinned_qualification_accounting_module(
            root, 'python/expected_failure_accounting.py', EXPECTED_STRESS_ACCOUNTING_SHA256)
        stress_accounting = stress_module.evaluate(root)
        if (stress_accounting.get('status') != 'ACCOUNTED_WITH_PLATFORM_INCOMPLETE_NOT_ADMITTED'
                or stress_accounting.get('accounting_complete') is not True
                or len(stress_accounting.get('scientific_accepted_attempt_ids', [])) != 14
                or len(stress_accounting.get('expected_failure_attempts', [])) != 4
                or len(stress_accounting.get('historical_excluded_attempt_ids', [])) != 18
                or stress_accounting.get('platform_gate_eligible') is not False
                or stress_accounting.get('gate_written') is not False
                or stress_accounting.get('scientific_failure_rows_included') is not False):
            raise ValueError('EXPECTED_STRESS_FAILURE_ACCOUNTING_NOT_EXACT')
        missing = stress_accounting.get('platform_completeness_preserved', {}).get(
            'current_missing_runtime_done_attempts')
        expected_missing = sorted(('293e760b-cb6c-488c-b47c-6ce668e4e133',
                                   '454ca257-7203-4b2c-8cc2-387d2dc832c9'))
        if missing != expected_missing:
            raise ValueError('EXPECTED_STRESS_MISSING_RUNTIME_SET_CHANGED')
        stress_mode = 'EXPECTED_FAILURES_ACCOUNTED_WITH_PLATFORM_INCOMPLETE_NOT_ADMITTED'

    return {
        'gate_path_value': gate_path_value,
        'gate_raw': gate_raw,
        'gate_digest': gate_digest,
        'receipt_path': receipt_path if stress_accounting is not None else None,
        'receipt_raw': receipt_raw if stress_accounting is not None else None,
        'receipt': receipt if stress_accounting is not None else None,
        'stress_module_ref': stress_module_ref if stress_accounting is not None else None,
        'stress_accounting': stress_accounting,
        'stress_mode': stress_mode,
    }


def qualification_platform_evidence(root):
    """Validate current platform evidence without promoting planned failures.

    A single exact old platform-stress gate is retained as historical evidence.
    Its replacement for qualification is a separate read-only accounting
    receipt; the gate remains stale and incomplete. Every other platform gate
    follows the ordinary current-gate validator.
    """
    root = Path(root)
    for name in ('readiness', 'stress', 'calibration', 'overhead', 'faults'):
        require_gate(root, name)
    for name in ('readiness', 'calibration', 'overhead', 'faults'):
        require_gate(root, 'platform-' + name)

    stress_evidence = _platform_stress_evidence(root)
    stress_mode = stress_evidence['stress_mode']
    stress_accounting = stress_evidence['stress_accounting']
    gate_raw = stress_evidence['gate_raw']
    gate_digest = stress_evidence['gate_digest']
    receipt_raw = stress_evidence.get('receipt_raw')
    receipt = stress_evidence.get('receipt')
    stress_module_ref = stress_evidence.get('stress_module_ref')
    fault_module, fault_module_ref = _load_pinned_qualification_accounting_module(
        root, 'python/expected_fault_accounting.py', EXPECTED_FAULT_ACCOUNTING_SHA256)
    binding_producer, binding_producer_ref = _load_pinned_qualification_accounting_module(
        root, 'python/fault_capture_binding_producer_v3.py',
        EXPECTED_FAULT_BINDING_PRODUCER_SHA256)
    fault_binding_materialization = binding_producer.materialize_fault_capture_binding(
        root, fault_module, sys.modules[__name__])
    if (not isinstance(fault_binding_materialization, dict)
            or fault_binding_materialization.get('status') not in (
                'CAPTURE_EVIDENCE_BOUND', 'EXISTING_IDENTICAL_BINDING_REVALIDATED')
            or not isinstance(fault_binding_materialization.get('binding_ref'), dict)
            or not isinstance(fault_binding_materialization.get('validation_status'), str)
            or type(fault_binding_materialization.get('written')) is not bool):
        raise ValueError('FAULT_CAPTURE_BINDING_PRODUCER_RESULT_INVALID')
    fault_accounting = fault_module.evaluate(root)
    if fault_binding_materialization['validation_status'] != fault_accounting.get('status'):
        raise ValueError('FAULT_CAPTURE_BINDING_VALIDATION_STATUS_MISMATCH')
    if (fault_accounting.get('file_backed_fault_capture_verified') is not True
            or fault_accounting.get('scientific_sample_ids') != []
            or fault_accounting.get('platform_gate_eligible') is not False
            or fault_accounting.get('platform_gate_written') is not False
            or fault_accounting.get('campaign_admission') is not False
            or fault_accounting.get('full_platform_capture_claim') is not False):
        raise ValueError('EXPECTED_FAULT_ACCOUNTING_NOT_FILE_BACKED_OR_NOT_INERT')
    source_refs = [stress_module_ref if stress_accounting is not None else None,
                   fault_module_ref, binding_producer_ref,
                   stress_accounting.get('module_ref') if stress_accounting else None,
                   fault_accounting.get('module_ref'),
                   fault_accounting.get('child_accounting_module_ref')]
    consumed_refs = list(source_refs)
    if stress_accounting is not None:
        consumed_refs.extend(stress_accounting.get('consumed_refs', []))
        consumed_refs.extend((
            {'path': 'evidence/gates/platform-stress.json', 'bytes': len(gate_raw), 'sha256': gate_digest},
            {'path': HISTORICAL_STRESS_RECEIPT_PATH, 'bytes': len(receipt_raw),
             'sha256': HISTORICAL_STRESS_RECEIPT_SHA256},
        ))
    consumed_refs.extend(fault_accounting.get('consumed_refs', []))
    consumed_refs.append(fault_binding_materialization['binding_ref'])
    consumed_refs = _validated_accounting_refs(root, consumed_refs)
    return {
        'stress_mode': stress_mode,
        'historical_stress_gate_ref': ({'path': 'evidence/gates/platform-stress.json',
            'bytes': len(gate_raw), 'sha256': gate_digest} if stress_accounting is not None else None),
        'historical_stress_receipt_ref': ({'path': HISTORICAL_STRESS_RECEIPT_PATH,
            'bytes': len(receipt_raw), 'sha256': HISTORICAL_STRESS_RECEIPT_SHA256} if stress_accounting is not None else None),
        'stress_accounting': stress_accounting,
        'fault_accounting': fault_accounting,
        'fault_binding_materialization': fault_binding_materialization,
        'source_refs': [ref for ref in source_refs if ref is not None],
        'consumed_refs': consumed_refs,
        'platform_completeness_claimed': False,
        'platform_gate_written': False,
    }


def qualification_allocation_evidence(root):
    """Require combined allocation proof at the scientific admission boundary."""
    from allocation_runtime_continuity import (
        BASELINE_REF, PARENT_CLOSURE_REF, replay_parent_runtime, validated_runtime_baseline,
    )
    from combined_allocation_qualification import qualify_controller_successor

    require_gate(root, 'freeze-source')
    require_gate(root, 'build')
    verify_sources(root)
    manifest = Path(root) / 'evidence/build/manifest.json'
    build = json.loads(manifest.read_text())
    transition = build.get('controller_transition', {})
    review = transition.get('combined_allocation_review_ref')
    if not isinstance(review, dict):
        raise ValueError('COMBINED_ALLOCATION_PREFREEZE_REVIEW_REQUIRED')
    evidence = qualify_controller_successor(root, review)
    predecessor = replay_parent_runtime(root)
    config = json.loads((Path(root) / 'config/campaign.json').read_text())
    worker = build_artifact_path(root, 'worker_package_path', 'worker.zip')
    layer = build_artifact_path(root, 'telemetry_layer_path', 'telemetry-layer.zip')
    generation = validated_runtime_baseline(root, config, worker, layer, evidence)
    if generation.function_prefix != predecessor['runtime_prefix']:
        raise ValueError('COMBINED_ALLOCATION_RUNTIME_CONTINUITY_MISMATCH')
    return {**evidence, 'runtime_function_prefix': generation.function_prefix,
            'runtime_deployment_index_sha256': predecessor['runtime_index_sha256'],
            'consumed_refs': [*evidence['consumed_refs'], BASELINE_REF, PARENT_CLOSURE_REF,
                              *predecessor['consumed_refs']]}


def qualify_capture(root, config, *, allocation_evidence=None):
    """Never turn a cap-exhausted readiness grid into instrumentation qualification."""
    platform_evidence = qualification_platform_evidence(root)
    require_gate(root, 'operator-mapping')
    from controller import deployment_generation_cohort, scientific_attempt_ids
    records_by_block = {}
    generation_cohorts = {}
    for block in ('readiness', 'stress', 'calibration', 'overhead', 'faults'):
        block_records = read_records(ledger_path(root, block))
        order_path = Path(root) / 'evidence/orders' / (block + '.json')
        if order_path.is_file():
            order = json.loads(order_path.read_text())
            generation_cohorts[block] = deployment_generation_cohort(
                root, config, block, order, block_records, require_restart_review=True)
        else:
            # Direct unit callers may construct qualification rows without campaign
            # preparation; production gates require the frozen order files.
            generation_cohorts[block] = None
        records_by_block[block] = block_records
    records = [r for block in ('readiness', 'stress', 'calibration', 'overhead')
               for r in records_by_block[block] if r['record_type'] == 'OUTCOME'
               and (generation_cohorts[block] is None
                    or r.get('attempt_id') in scientific_attempt_ids(generation_cohorts[block]))]
    eligible = [r for r in records if r['qualification'].get('benchmark_eligible')]
    resource_contract = telemetry_resource_contract(config)
    from trace_reader import IDENTITY_CONTRACT
    identity_rows, archive_incomplete_attempt_ids = identity_coverage_rows(
        root, records, records_by_block, generation_cohorts)
    identity_candidate_attempt_count = len(identity_rows)
    reviewed_recorder_loss_attempt_ids = []
    if allocation_evidence is not None:
        # Production dispatch always supplies validated allocation evidence.
        # Direct isolated fixtures do not represent this campaign's nine losses.
        identity_rows, reviewed_recorder_loss_attempt_ids = separate_reviewed_recorder_loss_identity_rows(
            root, config, identity_rows, records_by_block)
    if not identity_rows or any(r['observation'].get('trace_identity_coverage', {}).get('contract') != IDENTITY_CONTRACT
            or r['observation'].get('trace_identity_coverage', {}).get('complete') is not True for r in identity_rows):
        raise ValueError('PARQUET_IDENTITY_COVERAGE_NOT_QUALIFIED')
    observed_remote_limits = {
        (r['observation'].get('trace_index', {}).get('remote_producer_arena_bytes'),
         r['observation'].get('trace_index', {}).get('shared_ring_mapping_bytes'),
         r['observation'].get('trace_index', {}).get('configured_producer_wait_ms'))
        for r in identity_rows
    }
    expected_remote_limits = {(resource_contract['recorder']['remote_producer_arena_bytes'],
                               resource_contract['recorder']['shared_ring_mapping_bytes'],
                               resource_contract['recorder']['producer_wait_ms'])}
    if observed_remote_limits != expected_remote_limits:
        raise ValueError('REMOTE_TRACE_MEMORY_LIMITS_MISMATCH')
    expected_worker_heap_bytes = resource_contract['recorder']['worker_fixed_heap_bytes']
    for row in identity_rows:
        heap = row['observation'].get('worker_telemetry_heap')
        heap_counters = ('fixed_metadata_bytes', 'allocatable_bytes', 'requested_live_bytes',
                         'requested_peak_bytes', 'charged_live_bytes', 'charged_peak_bytes',
                         'denied_allocations')
        if (not isinstance(heap, dict)
                or heap.get('capacity_bytes') != expected_worker_heap_bytes
                or heap.get('measurement_scope') != 'WORKER_PROCESS_LIFETIME_CUMULATIVE'
                or heap.get('peak_scope') != 'PROCESS_LIFETIME_NOT_QUERY'
                or heap.get('snapshot_boundary') != 'AFTER_TRACE_FINALIZATION_BEFORE_OBSERVATION_SERIALIZATION_AND_UPLOAD'
                or heap.get('live_values_are_per_query') is not False
                or any(type(heap.get(name)) is not int or heap[name] < 0 for name in heap_counters)
                or heap.get('denied_allocations') != 0):
            raise ValueError('WORKER_FIXED_HEAP_SNAPSHOT_MISSING_OR_INVALID')
    if any(r['observation'].get('plan_parity_status') != 'MATCH' for r in eligible if r['block'] == 'readiness'):
        raise ValueError('PREINVOKE_PLAN_CATALOG_PARITY_NOT_QUALIFIED')
    required_boundaries = {'parquet.batch.decode_to_arrow', 'parquet.batch.reader_ordinal',
        'parquet.codec.decompress', 'parquet.codec.bytes', 'parquet.page.decode_setup',
        'parquet.page.reader_ordinal', 'parquet.page.native_type', 'parquet.page.offsets', 'parquet.page.sizes',
        'parquet.values.decode', 'parquet.column.read_records'}
    measured = set()
    for row in eligible:
        trace = row['observation'].get('trace_index', {})
        measured.update(trace.get('boundaries', {}).values())
    missing = sorted(required_boundaries - measured)
    if missing:
        raise ValueError('DIRECT_SOURCE_BOUNDARY_COVERAGE_MISSING:' + ','.join(missing))
    evidence = Path(root) / 'evidence/qualification/overhead.json'
    from qualification import overhead_report
    paired = []
    overhead_cohort = generation_cohorts['overhead']
    overhead_current_ids = overhead_cohort['current_attempt_ids'] if overhead_cohort else None
    for record in records:
        if record['block'] == 'overhead' and record['cohort'] == 'retained' and record['qualification'].get('benchmark_eligible'):
            observation = record['observation']; cell, treatment = record['cell_id'].rsplit('-', 1)
            paired.append({'cell_id': cell, 'treatment': treatment,
                           'handler_total_ns': observation['model_stages_ns']['handler_ns'] if config.get('application_timing_contract') else observation['stages_ns']['handler_ns']})
    from controller import cell_terminal_states
    order = json.loads((Path(root) / 'evidence/orders/overhead.json').read_text())
    from q18_unavailable import approved_unavailable
    unavailable_controls = approved_unavailable(root, config, 'overhead', records_by_block['overhead'])
    statuses = cell_terminal_states(config['blocks']['overhead'], order,
                                    records_by_block['overhead'], overhead_current_ids,
                                    unavailable_controls=unavailable_controls)
    report = overhead_report(paired, config, statuses)
    if not report['feasibility_coverage']['complete']:
        raise ValueError('OVERHEAD_160_CELL_ACCOUNTING_INCOMPLETE; unknown failures cannot be labelled infeasible')
    atomic_create_json(evidence, dict(report, source_boundaries=sorted(measured),
                                    expected_failure_accounting=platform_evidence,
                                    identity_contract=IDENTITY_CONTRACT, identity_verified_attempts=len(identity_rows),
                                    archive_incomplete_attempt_ids=archive_incomplete_attempt_ids,
                                    archive_incomplete_attempt_count=len(archive_incomplete_attempt_ids),
                                    identity_candidate_attempt_count=identity_candidate_attempt_count,
                                    reviewed_recorder_loss_attempt_ids=reviewed_recorder_loss_attempt_ids,
                                    reviewed_recorder_loss_attempt_count=len(reviewed_recorder_loss_attempt_ids),
                                    deployment_generation_cohorts={block: ({
                                        'identity': cohort['identity'],
                                        'restart_review_sha256': cohort['restart_review_sha256'],
                                        'historical_attempt_ids': cohort['historical_attempt_ids'],
                                        'current_attempt_count': len(cohort['current_attempt_ids']),
                                    } if cohort else None) for block, cohort in generation_cohorts.items()},
                                    telemetry_resource_admission={'contract': resource_contract,
                                        'combined_allocation_evidence': allocation_evidence,
                                        'observed_remote_trace_limits': [
                                            {'producer_arena_bytes': arena,
                                             'shared_ring_mapping_bytes': ring,
                                             'configured_producer_wait_ms': wait_ms}
                                            for arena, ring, wait_ms in sorted(observed_remote_limits)],
                                        'worker_heap_snapshot_scope': 'PROCESS_LIFETIME_CUMULATIVE_NOT_PER_QUERY',
                                        'worker_heap_observations': [
                                            {'attempt_id': row.get('attempt_id'),
                                             'capacity_bytes': row['observation']['worker_telemetry_heap']['capacity_bytes'],
                                             'requested_live_bytes': row['observation']['worker_telemetry_heap']['requested_live_bytes'],
                                             'requested_peak_bytes': row['observation']['worker_telemetry_heap']['requested_peak_bytes'],
                                             'charged_live_bytes': row['observation']['worker_telemetry_heap']['charged_live_bytes'],
                                             'charged_peak_bytes': row['observation']['worker_telemetry_heap']['charged_peak_bytes'],
                                             'denied_allocations': row['observation']['worker_telemetry_heap']['denied_allocations'],
                                             'measurement_scope': row['observation']['worker_telemetry_heap']['measurement_scope'],
                                             'peak_scope': row['observation']['worker_telemetry_heap']['peak_scope']}
                                            for row in identity_rows],
                                        'extension_bounds_basis': 'NOT_DEPLOYED_CONFIGURED_EXTENSION_LIMITS_INACTIVE' if platform_capture_mode(config) == 'cloudwatch_only' else ('INTERNAL_RUNTIME_THREAD_COLLECTOR_SAME_PROCESS_RESOURCES_SINGLE_RECEIVER_UPLOADER' if platform_capture_mode(config) == 'telemetry_api_internal' else 'PINNED_EXTENSION_SOURCE_CONSTANTS_AND_SINGLE_RECEIVER_UPLOADER_TOPOLOGY'),
                                        'total_telemetry_rss_cap_enforced': False}))
    from qualification import write_admission_supplement
    supplement = write_admission_supplement(root, config)
    accounting_artifacts = [Path(root) / ref['path'] for ref in platform_evidence.get('consumed_refs', [])]
    if allocation_evidence is not None:
        accounting_artifacts.extend(Path(root) / path for path in (
            'evidence/source/freeze.json', 'evidence/build/manifest.json',
            *(ref['path'] for ref in allocation_evidence['consumed_refs']),
        ))
    artifact_paths = []
    seen_paths = set()
    for artifact_path in [evidence, *supplement['artifact_paths'], *accounting_artifacts]:
        normalized = Path(artifact_path)
        resolved = normalized.resolve()
        if resolved not in seen_paths:
            seen_paths.add(resolved)
            artifact_paths.append(normalized)
    return {'status': 'QUALIFIED_INSTRUMENTED_TIMINGS_WITH_REVIEWED_UNAVAILABLE_CONTROL'
                if unavailable_controls else 'QUALIFIED_INSTRUMENTED_TIMINGS',
            'owner_approved_unavailable_controls': unavailable_controls,
            'original_full_matched_comparison_satisfied': bool(report['feasibility_coverage']['complete'] and not unavailable_controls),
            'artifact_paths': artifact_paths}


def gate_statuses(root):
    gate_files = sorted((Path(root) / 'evidence/gates').glob('*.json'))
    gate_status = {}
    for path in gate_files:
        name = path.stem
        # The reserve contract is deliberately integrity-only. Ordinary status
        # must neither open its sealed receipt nor expose whether it contains
        # outcomes or timings.
        if name == 'reserve' or name == 'platform-reserve':
            gate_status[name] = {'state': 'SEALED', 'details_omitted': True}
            continue
        try:
            require_gate(root, name)
            current = gate_is_current(root, name)
            gate_status[name] = {'state': 'CURRENT' if current else 'STALE_OR_INVALID'}
        except (OSError, ValueError, RuntimeError, KeyError, TypeError) as error:
            gate_status[name] = {
                'state': 'STALE_OR_INVALID',
                'reason': str(error)[:240],
            }
    return [path.stem for path in gate_files], gate_status


def current_status(root, config):
    from controller import shared_budget_summary
    try:
        shared_budget = shared_budget_summary(root, config)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        # Status is a read-only diagnostic. Show local ledgers even when an
        # approval or related-campaign record is missing; dispatch still calls
        # the strict budget validator and remains fail-closed.
        shared_budget = {'status': 'UNRESOLVED_FAIL_CLOSED',
                         'error_type': type(error).__name__, 'error': str(error)}
    gates, gate_status = gate_statuses(root)
    result = {'campaign_id': config['campaign_id'],
              'gates': gates,
              'gate_status': gate_status,
              'blocks': {}, 'shared_budget': shared_budget}
    for name in config['blocks']:
        if name == 'reserve':
            result['blocks'][name] = {'status': 'SEALED', 'ordinary_status_omits_outcomes_and_timings': True}
            continue
        rows = read_records(ledger_path(root, name))
        dispatches = {r['attempt_id'] for r in rows if r['record_type'] == 'DISPATCH'}
        outcomes = {r['attempt_id'] for r in rows if r['record_type'] in ('OUTCOME', 'RESOLUTION')}
        result['blocks'][name] = {'dispatches': len(dispatches), 'outcomes': len(outcomes),
                                 'pending': sorted(dispatches - outcomes)}
    return result


def dispatch(args, root, config, directory):
    command = args.command
    if getattr(args, 'hosted_native_evidence', None):
        if command not in ('verify-local', 'build'):
            raise ValueError('HOSTED_NATIVE_EVIDENCE_COMMAND_INVALID')
        if args.reuse_identical_native_tests or args.reuse_identical_worker:
            raise ValueError('HOSTED_ADOPTION_AND_HISTORICAL_REUSE_MUTUALLY_EXCLUSIVE')
        if not args.hosted_native_evidence_sha256 or not args.hosted_native_review or not args.hosted_native_review_sha256:
            raise ValueError('HOSTED_ADOPTION_EXPLICIT_PATH_AND_SHA_REQUIRED')
        candidate_dir = root / 'python/hosted_native_adoption'
        expected = {'hosted_adoption_execution_candidate.py': 'dfe7e0e51fae06349971442cecddcc39e467107cac0f87b987b09c3741402ed2', 'verify_local_hosted_candidate.py': '8392a252693a23d006bcf5c90dcd255e0beb74834152ad4fda79e796e2a84207', 'hosted_native_adoption_candidate.py': 'fc7fd844caa1831418e8826042551e574c85de5c493b90e24ddf93c3eca23a4b', 'hosted_packaging_candidate.py': '614988d08761ce958d95abd473f8eb41bd59806c079aafa4547d09bc4661e5b4', 'adoption-pins-v1.json': '17021a860eadb119d88fa3647bf6f4a390eba5ec1b5dd69b1caa13e1c9430e27'}
        for name, expected_sha in expected.items():
            path = candidate_dir / name
            if path.is_symlink() or not path.is_file() or digest(path) != expected_sha:
                raise ValueError('HOSTED_ADOPTION_IMPLEMENTATION_CHANGED:' + name)
        original_pins = root / 'evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/adoption-pins-v1.json'
        if original_pins.is_symlink() or not original_pins.is_file() or digest(original_pins) != expected['adoption-pins-v1.json']:
            raise ValueError('HOSTED_ADOPTION_ORIGINAL_PINS_CHANGED')
        def bound_ref(path, expected_sha):
            relative = Path(path)
            if relative.is_absolute() or '..' in relative.parts:
                raise ValueError('HOSTED_ADOPTION_REFERENCE_PATH')
            actual = root / relative
            if actual.is_symlink() or not actual.is_file() or digest(actual) != expected_sha:
                raise ValueError('HOSTED_ADOPTION_REFERENCE_SHA')
            return {'path': str(relative), 'sha256': expected_sha, 'bytes': actual.stat().st_size}
        contract_ref = bound_ref(args.hosted_native_evidence, args.hosted_native_evidence_sha256)
        review_ref = bound_ref(args.hosted_native_review, args.hosted_native_review_sha256)
        sys.path.insert(0, str(candidate_dir))
        if command == 'verify-local':
            from verify_local_hosted_candidate import verify_local_hosted
            return verify_local_hosted(root, directory, contract_ref, review_ref)
        from hosted_adoption_execution_candidate import publish_build_opt_in
        return publish_build_opt_in(root, directory, contract_ref, review_ref)
    if command in ('model-inputs4','model-freeze4','model-report4','model-replay4','model-refit4'):
        from model_production_adapter.operations_hook import execute
        return execute(args, root, config, directory, require_gate, verify_sources)
    if command == 'prepare':
        return prepare(root, config)
    if command == 'historical':
        from historical import import_historical
        source = args.source or root.parents[4] / '.implementation/lambda-full-v1/Level2/lambda-model-v2'
        return import_historical(root, source)
    if command == 'references':
        require_gate(root, 'prepare')
        coverage_path = root / 'evidence/references/coverage.json'
        if coverage_path.exists():
            coverage = json.loads(coverage_path.read_text())
            if coverage.get('generated') != 20 or len(coverage.get('records', [])) != 20:
                raise ValueError('PARTIAL_REFERENCE_GENERATION_REQUIRES_EXPLICIT_RECOVERY')
            expected_names = {f'{query}-SF{scale}.json' for query in config['matrix']['queries']
                              for scale in config['matrix']['scale_factors']}
            reused, seen = [], set()
            for item in coverage['records']:
                name = Path(item['path']).name
                if name not in expected_names or name in seen or name != f"{item['query']}-SF{item['scale_factor']}.json":
                    raise ValueError('REFERENCE_COVERAGE_IDENTITY_MISMATCH')
                seen.add(name)
                # Coverage retains the original oracle location as provenance. The
                # copied campaign qualifies only its own byte-identical artifact.
                reference = root / 'evidence/references' / name
                if item['status'] != 'DUCKDB_REFERENCE_GENERATED' or digest(reference) != item['sha256']:
                    raise ValueError('REFERENCE_COVERAGE_IDENTITY_MISMATCH')
                data = json.loads(reference.read_text())
                if data.get('oracle', {}).get('source') != 'actual_local_execution':
                    raise ValueError('REFERENCE_EXECUTION_PROVENANCE_MISSING')
                reused.append({'original_path': item['path'], 'local_path': str(reference.relative_to(root)),
                               'sha256': item['sha256']})
            if seen != expected_names:
                raise ValueError('REFERENCE_COVERAGE_IDENTITY_MISMATCH')
            return {'status': 'VERIFIED_EXISTING_INDEPENDENT_REFERENCE_ARTIFACTS',
                    'reference_reuse': reused,
                    'artifact_paths': [coverage_path, *[root / item['local_path'] for item in reused]]}
        subprocess_checked([sys.executable, 'python/references.py', 'generate', '--manifest', 'config/dataset-manifest.json',
            '--sql-directory', 'config/sql', '--output', 'evidence/references'], root, directory, 'references')
        return {'artifact_paths': list((root / 'evidence/references').glob('*.json'))}
    if command == 'verify-local':
        require_gate(root, 'references')
        return verify_local(root, directory, reuse_identical_native_tests=getattr(args, 'reuse_identical_native_tests', False))
    if command == 'freeze-source':
        require_verified_sources(root)
        output = freeze_sources(root, allow_pending_approvals=True)
        pending = json.loads(output.read_text()).get('pending_approval_references', [])
        return {'status': 'LOCAL_SOURCE_BYTES_FROZEN_APPROVALS_PENDING' if pending else 'ACTUAL_SOURCE_BYTES_FROZEN',
                'pending_approval_references': pending, 'artifact_paths': [output]}
    if command == 'verify-archive':
        manifest = args.manifest or root / 'evidence/closure/index.json'
        if not manifest.is_absolute():
            manifest = root / manifest
        scope = getattr(args, 'archive_scope', 'full-local')
        if scope == 'remote-complete':
            from archive_upload import audit_remote
            return audit_remote(root, config, manifest, directory)
        result = verify_manifest(root, manifest, integrity_only=True, allow_remote=scope == 'local-analysis')
        output = directory / 'archive-verification.json'
        atomic_create_json(output, result)
        return {'status': 'ARCHIVE_BYTES_VERIFIED_OFFLINE' if scope == 'full-local' else 'LOCAL_ANALYSIS_AND_REFERENCE_BINDINGS_VERIFIED_OFFLINE', 'artifact_paths': [output]}
    if command == 'build':
        return build(root, directory, reuse_identical_worker=getattr(args, 'reuse_identical_worker', False),
                     reuse_qualified_runtime99_controller=getattr(args, 'reuse_qualified_runtime99_controller', False),
                     combined_allocation_review=getattr(args, 'combined_allocation_review', None))
    if command == 'usage':
        from operations import write_usage_report
        return write_usage_report(root, config, directory / 'observed-usage.json')
    if command == 'forecast':
        from forecast import forecast
        return forecast(root, config, args.output)
    if command == 'inputs':
        from input_archive import verify_remote_inputs_full
        return verify_remote_inputs_full(root, config)
    if command == 'input-heads':
        from input_archive import verify_remote_inputs
        return verify_remote_inputs(root, config)
    if command == 'deploy':
        launch_preconditions(root); return deploy(root, config, purpose=getattr(args,'deployment_purpose',None))
    if command in ('smoke', 'readiness', 'stress', 'calibration', 'overhead', 'auxiliary', 'faults', 'discovery', 'confirmation', 'reserve'):
        launch_preconditions(root); require_gate(root, 'deploy')
        block = 'readiness' if command == 'smoke' else command
        prerequisites = {'stress': 'readiness', 'calibration': 'readiness', 'overhead': 'readiness', 'faults': 'readiness',
                         'auxiliary': 'qualification', 'discovery': 'qualification', 'confirmation': 'freeze', 'reserve': 'confirmation'}
        if block in prerequisites:
            require_gate(root, prerequisites[block])
        return run_block(root, config, block, limit=1 if command == 'smoke' else args.limit)
    if command == 'qualification':
        allocation_evidence = qualification_allocation_evidence(root)
        result = qualify_capture(root, config, allocation_evidence=allocation_evidence)
        if getattr(args, 'auxiliary_role_manifest', None):
            from auxiliary_roles import qualification_artifacts
            result['artifact_paths'] = [*result.get('artifact_paths', []),
                *qualification_artifacts(root, config, args.auxiliary_role_manifest)]
        return result
    if command == 'operator-mapping':
        require_gate(root, 'readiness')
        exported = Path(directory) / 'readiness.jsonl'
        export_result = export_block(root, 'readiness', exported)
        records = [row for row in read_records(exported) if row.get('query_success') and row.get('correctness_success')
                   and row.get('benchmark_eligible') and row.get('plan_parity_status') == 'MATCH']
        source = Path(directory) / 'operator-mapping-input.jsonl'
        atomic_create(source, b''.join(json.dumps(row, separators=(',', ':')).encode() + b'\n' for row in records))
        native_sources = [root / 'vendor/datafusion-physical-plan-50.3.0/src/metrics/value.rs',
                          root / 'vendor/datafusion-datasource-parquet-50.3.0/src/metrics.rs']
        require_pinned_operator_mapping_sources(root)
        mapping_path = Path(directory) / 'operator-mapping.json'
        mapping_rel = mapping_path.resolve().relative_to(Path(root).resolve()).as_posix()
        subprocess_checked([sys.executable, 'python/models.py', 'validate-operator-mapping', '--input', str(source),
            '--output', mapping_rel, '--source-file', *map(str, native_sources)], root, directory, 'validate-native-mapping')
        validate_operator_mapping_document(root, json.loads(mapping_path.read_text()))
        return {'artifact_paths': [*export_result['artifact_paths'], source, mapping_path]}
    if command == 'freeze':
        require_gate(root, 'discovery')
        require_gate(root, 'platform-discovery')
        require_gate(root, 'operator-mapping')
        require_gate(root, 'auxiliary')
        require_gate(root, 'platform-auxiliary')
        output = root / 'evidence/derived/discovery.jsonl'
        export_block(root, 'discovery', output)
        freeze_command = [sys.executable, 'python/models.py', 'freeze', '--input', str(output), '--output', 'evidence/models/frozen.json']
        mapping = current_operator_mapping_path(root)
        freeze_command += ['--mapping', str(mapping)]
        auxiliary = root / 'evidence/derived/auxiliary.jsonl'
        export_block(root, 'auxiliary', auxiliary)
        freeze_command += ['--aux-input', str(auxiliary)]
        subprocess_checked(freeze_command, root, directory, 'freeze-model')
        return {'artifact_paths': [root / 'evidence/models/frozen.json', output, output.with_suffix('.cells.json'),
                                   auxiliary, auxiliary.with_suffix('.cells.json')]}
    if command == 'export':
        if not args.block or not args.output:
            raise ValueError('EXPORT_REQUIRES_BLOCK_AND_OUTPUT')
        return export_block(root, args.block, args.output, unseal=args.unseal_receipt)
    if command == 'platform':
        if not args.block:
            raise ValueError('PLATFORM_REQUIRES_BLOCK')
        from platform_logs import collect
        return collect(root, config, args.block)
    if command == 'replay':
        if not args.manifest:
            raise ValueError('REPLAY_REQUIRES_MANIFEST')
        from offline_replay import replay
        manifest = args.manifest if args.manifest.is_absolute() else root / args.manifest
        return replay(root, manifest, directory, archive_scope=getattr(args, 'archive_scope', 'full-local'))
    if command == 'report':
        require_gate(root, 'confirmation'); require_gate(root, 'freeze')
        require_gate(root, 'platform-confirmation')
        output = root / 'evidence/derived/confirmation.jsonl'
        export_block(root, 'confirmation', output)
        subprocess_checked([sys.executable, 'python/models.py', 'evaluate', '--model', 'evidence/models/frozen.json',
            '--input', str(output), '--receipts', 'evidence/predictions/confirmation.jsonl', '--output', 'evidence/reports/confirmation.json'], root, directory, 'evaluate')
        return {'artifact_paths': [output, root / 'evidence/reports/confirmation.json']}
    if command == 'close':
        for gate in ('report', 'reserve', 'platform-reserve', 'platform-auxiliary'):
            require_gate(root, gate)
        index_path, index_ref, supplemental_rows = _load_supplemental_public_q_index(root)
        expected_index_sha = getattr(args, '_supplemental_q_index_sha256', None)
        if expected_index_sha != index_ref['sha256']:
            raise ValueError('SUPPLEMENTAL_Q_INDEX_CHANGED_AFTER_ACTION_START')
        # The current platform-reserve gate verifies exact reserve ledger identity
        # and terminal_full_block using its integrity-only binding. Do not parse
        # sealed reserve records a second time during closure.
        for block in config['blocks']:
            if block == 'reserve':
                continue
            rows = read_records(ledger_path(root, block))
            pending = {r['attempt_id'] for r in rows if r['record_type'] == 'DISPATCH'} - {r['attempt_id'] for r in rows if r['record_type'] in ('OUTCOME', 'RESOLUTION')}
            if pending:
                raise ValueError('CANNOT_CLOSE_UNRESOLVED_ATTEMPTS')
        output = root / 'evidence/closure/index.json'
        # Capture all completed action directories; this close action's terminal receipt
        # is written afterward and binds the resulting closure manifest by SHA.
        includes = [root / 'evidence' / name for name in CLOSURE_EVIDENCE_DIRECTORIES
                    if (root / 'evidence' / name).exists()]
        includes += [p for p in sorted((root / 'evidence/actions').iterdir()) if p.is_dir() and p != Path(directory) and (p / 'terminal.json').exists()]
        includes.append(root / 'evidence/gates')
        includes += [path for path in source_paths(root) if not path.is_relative_to(root / 'evidence')]
        includes += _supplemental_public_q_paths(root, supplemental_rows)
        journal_source = config.get('documentation', {}).get('canonical_journal', 'ENGINEERING-JOURNAL.md')
        journal = (root / journal_source).resolve()
        allowed_journal = (root.parent if config.get('documentation', {}).get('canonical_journal') else root).resolve() / 'ENGINEERING-JOURNAL.md'
        if journal != allowed_journal:
            raise ValueError('CANONICAL_JOURNAL_MUST_BE_PARENT_PHASE_JOURNAL')
        snapshot = root / 'evidence/closure/journal-at-close.json'
        atomic_create_json(snapshot, {'source_path': journal_source, 'resolved_source_path': str(journal), 'sha256': digest(journal),
            'text': journal.read_text(), 'scope': 'Narrative snapshot before close; later close/upload/cleanup receipt entries are outside this self-referential snapshot.'})
        includes.append(snapshot)
        bounded = config.get('local_archive_cache', {}).get('mode') == 's3_durable_bounded'
        if bounded:
            from remote_archive import external_references, raw_remote_objects
            create_manifest(root, includes, output, integrity_only=True,
                remote_references=external_references(root, integrity_only=True),
                remote_objects=raw_remote_objects(root, integrity_only=True))
        else:
            create_manifest(root, includes, output, integrity_only=True)
        verify_manifest(root, output, integrity_only=True, allow_remote=bounded)
        _verify_supplemental_public_q_manifest(output, index_ref, supplemental_rows)
        _, final_index_ref, final_rows = _load_supplemental_public_q_index(root)
        if final_index_ref != index_ref or final_rows != supplemental_rows:
            raise ValueError('SUPPLEMENTAL_Q_INDEX_OR_ARTIFACTS_CHANGED_DURING_CLOSE')
        return {'status': 'LOCAL_ANALYSIS_CLOSURE_CREATED_COMPLETE_REMOTE_AUDIT_PENDING' if bounded else 'ARCHIVE_CLOSED_CLOUD_RESOURCES_REQUIRE_EXPLICIT_CLEANUP',
                'complete_remote_raw_audit': False, 'artifact_paths': [output, index_path]}
    if command == 'archive-rehydrate':
        from archive_upload import rehydrate_archive
        manifest = args.manifest or root / 'evidence/closure/index.json'
        if not manifest.is_absolute():
            manifest = root / manifest
        return rehydrate_archive(root, config, manifest, directory, paths=getattr(args, 'archive_path', None))
    if command == 'cleanup':
        require_gate(root, 'close')
        require_gate(root, 'archive-upload')
        from controller import cleanup
        return cleanup(root, config)
    if command == 'archive-upload':
        require_gate(root, 'close')
        from archive_upload import upload
        return upload(root, config)
    if command == 'reconcile':
        if not args.block or not args.attempt_id or not args.proof:
            raise ValueError('RECONCILE_REQUIRES_BLOCK_ATTEMPT_AND_PROOF')
        return resolve_attempt(root, args.block, args.attempt_id, args.proof, config=config)
    if command == 'status':
        return current_status(root, config)
    if command == 'render-journal':
        return {'artifact_paths': [render_journal(root)]}
    raise ValueError('UNKNOWN_COMMAND')


def _run_alias_commands(commands, raw, command_runner, root=ROOT):
    """Execute a planned alias; validate the exact stale stress sentinel pre-child."""
    observations = []
    for command in commands:
        if command and command[0] == 'replay' and '--manifest' not in command:
            command = [*command, '--manifest', 'evidence/closure/index.json']
        selected_root = Path(command[command.index('--root') + 1]).resolve() if '--root' in command else Path(root).resolve()
        name = ('platform-' + command[command.index('--block') + 1]) if command[0] == 'platform' and '--block' in command else command[0]
        name = {'model-freeze4':'freeze','model-report4':'report','model-replay4':'model-replay4'}.get(name, name)
        if raw and raw[0] == 'run' and name == 'platform-stress':
            stress_gate = gate_path(selected_root, 'platform-stress')
            if (stress_gate.is_file() and not stress_gate.is_symlink()
                    and digest(stress_gate) == HISTORICAL_STRESS_GATE_SHA256):
                proof = _platform_stress_evidence(selected_root)
                observations.append({'step': 'platform:stress', 'status': 'EXACT_HISTORICAL_ACCOUNTING_ACCEPTED_NOT_GATE_PASSED',
                                     'stress_mode': proof['stress_mode']})
                continue
        command_runner(command)
        if raw and raw[0] == 'run':
            require_gate(selected_root, name)
        observations.append({'step': name, 'status': 'CHILD_SUCCEEDED_GATE_VERIFIED'})
    return observations


def _load_supplemental_public_q_index(root):
    """Load a small exact allowlist of public Q artifacts for archive closure."""
    root = Path(root).resolve()
    index_path = root
    for part in Path(SUPPLEMENTAL_PUBLIC_Q_INDEX).parts:
        index_path = index_path / part
        if index_path.is_symlink():
            raise ValueError('SUPPLEMENTAL_Q_INDEX_SYMLINK')
    if (not index_path.is_file()
            or index_path.stat().st_size > SUPPLEMENTAL_PUBLIC_Q_MAX_INDEX_BYTES):
        raise ValueError('SUPPLEMENTAL_Q_INDEX_MISSING_OR_OVERSIZED')
    index_raw = index_path.read_bytes()
    try:
        record = json.loads(index_raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError('SUPPLEMENTAL_Q_INDEX_INVALID_JSON') from None
    if (not isinstance(record, dict)
            or set(record) != {'schema_version', 'kind', 'artifacts'}
            or type(record.get('schema_version')) is not int or record.get('schema_version') != 1
            or record.get('kind') != SUPPLEMENTAL_PUBLIC_Q_INDEX_KIND
            or not isinstance(record.get('artifacts'), list)
            or len(record['artifacts']) > SUPPLEMENTAL_PUBLIC_Q_MAX_ENTRIES):
        raise ValueError('SUPPLEMENTAL_Q_INDEX_SCHEMA_INVALID')
    rows = []
    seen = set()
    total_bytes = 0
    for row in record['artifacts']:
        if not isinstance(row, dict) or set(row) != {'path', 'bytes', 'sha256'}:
            raise ValueError('SUPPLEMENTAL_Q_ROW_SCHEMA_INVALID')
        relative_text = row['path']
        if (not isinstance(relative_text, str) or '\\' in relative_text
                or any(char in relative_text for char in '*?[]{}') ):
            raise ValueError('SUPPLEMENTAL_Q_PATH_INVALID')
        relative = Path(relative_text)
        if (relative.is_absolute() or relative.as_posix() != relative_text
                or len(relative.parts) < 2 or relative.parts[0] != 'Q'
                or any(part in ('', '.', '..', 'sealed-reserve') for part in relative.parts)):
            raise ValueError('SUPPLEMENTAL_Q_PATH_INVALID')
        if relative_text in seen:
            raise ValueError('SUPPLEMENTAL_Q_DUPLICATE_PATH')
        seen.add(relative_text)
        if type(row['bytes']) is not int or row['bytes'] < 0:
            raise ValueError('SUPPLEMENTAL_Q_SIZE_INVALID')
        sha = row['sha256']
        if (not isinstance(sha, str) or len(sha) != 64
                or any(char not in '0123456789abcdef' for char in sha)):
            raise ValueError('SUPPLEMENTAL_Q_SHA_INVALID')
        path = root
        for part in relative.parts:
            path = path / part
            if path.is_symlink():
                raise ValueError('SUPPLEMENTAL_Q_PATH_SYMLINK:' + relative_text)
        try:
            mode = path.stat().st_mode
        except FileNotFoundError:
            raise ValueError('SUPPLEMENTAL_Q_FILE_MISSING:' + relative_text) from None
        if not stat.S_ISREG(mode):
            raise ValueError('SUPPLEMENTAL_Q_NOT_REGULAR_FILE:' + relative_text)
        actual_size = path.stat().st_size
        if total_bytes + actual_size > SUPPLEMENTAL_PUBLIC_Q_MAX_BYTES:
            raise ValueError('SUPPLEMENTAL_Q_TOTAL_BYTES_LIMIT')
        if actual_size != row['bytes'] or digest(path) != sha:
            raise ValueError('SUPPLEMENTAL_Q_IDENTITY_MISMATCH:' + relative_text)
        total_bytes += actual_size
        rows.append({'path': relative_text, 'bytes': actual_size, 'sha256': sha})
    if [row['path'] for row in rows] != sorted(seen):
        raise ValueError('SUPPLEMENTAL_Q_ROWS_NOT_SORTED')
    index_ref = {'path': SUPPLEMENTAL_PUBLIC_Q_INDEX,
                 'bytes': len(index_raw), 'sha256': hashlib.sha256(index_raw).hexdigest()}
    return index_path, index_ref, rows


def _verify_supplemental_public_q_manifest(manifest_path, index_ref, rows):
    """Confirm the emitted archive index binds the selector and every exact row."""
    manifest = json.loads(Path(manifest_path).read_text())
    files = {item.get('path'): item for item in manifest.get('files', [])}
    expected = [index_ref, *rows]
    for ref in expected:
        item = files.get(ref['path'])
        if (not isinstance(item, dict) or item.get('bytes') != ref['bytes']
                or item.get('sha256') != ref['sha256']):
            raise ValueError('SUPPLEMENTAL_Q_MANIFEST_BINDING_MISMATCH:' + ref['path'])


def _supplemental_public_q_paths(root, rows):
    return [Path(root) / row['path'] for row in rows]


def _verify_existing_close_index_binding(root, index_ref, rows):
    gate = require_gate(root, 'close')
    receipt_path = Path(root) / gate['receipt_path']
    receipt = json.loads(receipt_path.read_text())
    expected_path = str((Path(root) / index_ref['path']).resolve())
    if not any(item.get('path') == expected_path and item.get('sha256') == index_ref['sha256']
               for item in receipt.get('inputs', [])):
        raise ValueError('CLOSE_GATE_PREDATES_SUPPLEMENTAL_Q_INDEX')
    manifest_path = Path(root) / 'evidence/closure/index.json'
    _verify_supplemental_public_q_manifest(manifest_path, index_ref, rows)


def main(argv=None):
    raw = list(sys.argv[1:] if argv is None else argv)
    from operations import resolve_command_alias
    from model_production_adapter.cli import frontdoor_plan, frontdoor_document
    commands = frontdoor_plan(raw, ROOT, resolve_command_alias)
    if commands and (len(commands) != 1 or commands[0] != raw):
        def run_child(command):
            main(command)
        _run_alias_commands(commands, raw, run_child, ROOT)
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['prepare', 'historical', 'references', 'verify-local', 'freeze-source', 'verify-archive', 'build', 'forecast', 'usage', 'inputs', 'input-heads', 'deploy', 'smoke',
        'readiness', 'stress', 'calibration', 'overhead', 'qualification', 'operator-mapping', 'auxiliary', 'discovery', 'freeze', 'confirmation',
        'reserve', 'export', 'platform', 'replay', 'report', 'close', 'archive-upload', 'archive-rehydrate', 'cleanup', 'reconcile', 'faults', 'status', 'render-journal', 'model-inputs4', 'model-freeze4', 'model-report4', 'model-replay4', 'model-refit4'])
    parser.add_argument('--model-runbook'); parser.add_argument('--model-runbook-sha256')
    parser.add_argument('--legacy-model-schema3', action='store_true'); parser.add_argument('--sealed-reserve', action='store_true')
    parser.add_argument('--deployment-purpose', choices=['calibration'], help='Explicit fresh calibration epoch creation; ordinary deploy remains unchanged.')
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--auxiliary-role-manifest', type=Path)
    parser.add_argument('--aux-model-input-manifest', type=Path)
    parser.add_argument('--source', type=Path); parser.add_argument('--output', type=Path)
    parser.add_argument('--manifest', type=Path); parser.add_argument('--block')
    parser.add_argument('--archive-scope', choices=['full-local', 'local-analysis', 'remote-complete'], default='full-local')
    parser.add_argument('--archive-path', action='append', help='Exact relative manifest payload path to restore; repeat to select multiple. Omit to restore every referenced raw payload.')
    parser.add_argument('--limit', type=int); parser.add_argument('--attempt-id')
    parser.add_argument('--reuse-identical-native-tests', action='store_true',
                        help='Reuse the exact pinned successful parent Rust-test evidence; Python and reference checks still run locally.')
    parser.add_argument('--reuse-identical-worker', action='store_true',
                        help='Reuse prior frozen worker binaries only after the strict input, toolchain, profile, launcher, and hash checks pass.')
    parser.add_argument('--combined-allocation-review', type=Path)
    parser.add_argument('--reuse-qualified-runtime99-controller', action='store_true',
                        help='Emit only the exact reviewed runtime99 native-parent rekey after the strict controller-only preflight and archived-native checks pass; does not compile or claim new native qualification.')
    parser.add_argument('--hosted-native-evidence', type=Path)
    parser.add_argument('--hosted-native-evidence-sha256')
    parser.add_argument('--hosted-native-review', type=Path)
    parser.add_argument('--hosted-native-review-sha256')
    parser.add_argument('--proof', type=Path); parser.add_argument('--unseal-receipt', type=Path)
    args = parser.parse_args(raw); root = args.root.resolve(); config = configuration(root)
    if args.model_runbook and root != ROOT.resolve():raise ValueError('SCHEMA4_FRONTDOOR_CONTROLLER_ROOT_MISMATCH')
    if args.reuse_identical_native_tests and args.command != 'verify-local':
        parser.error('--reuse-identical-native-tests is valid only with verify-local')
    if args.reuse_identical_worker and args.command != 'build':
        parser.error('--reuse-identical-worker is valid only with the build command')
    if args.combined_allocation_review is not None:
        if args.command != 'build':
            parser.error('--combined-allocation-review is valid only with the build command')
        if (args.reuse_identical_worker or args.reuse_qualified_runtime99_controller
                or args.hosted_native_evidence is not None or args.hosted_native_review is not None):
            parser.error('--combined-allocation-review cannot be combined with other build modes')
    if args.reuse_qualified_runtime99_controller and args.command != 'build':
        parser.error('--reuse-qualified-runtime99-controller is valid only with the build command')
    if (args.reuse_qualified_runtime99_controller
            and (args.reuse_identical_worker or args.hosted_native_evidence is not None
                 or args.hosted_native_review is not None)):
        parser.error('--reuse-qualified-runtime99-controller cannot be combined with worker reuse or hosted-native adoption inputs')
    if args.limit is not None and args.limit <= 0:
        parser.error('limit must be positive')
    if args.output and not args.output.is_absolute():
        args.output = root / args.output
    if args.auxiliary_role_manifest is not None and args.command != 'qualification':
        parser.error('--auxiliary-role-manifest is valid only for qualification')
    with campaign_lock(root):
        frontdoor_inputs=[]; gate_binding_inputs=[]
        if args.model_runbook:
            document,runbook_ref=frontdoor_document(root,args.model_runbook,args.model_runbook_sha256)
            frontdoor_inputs=[root/runbook_ref['path'],*[root/ref['path']for ref in document['manifests'].values()]]
            role={'model-freeze4':'discovery','model-report4':'evaluation','model-replay4':'replay'}.get(args.command)
            if role:
                selected_roles=('discovery','qualified_T') if args.command=='model-freeze4' else (role,)
                gate_binding_inputs=[root/document['manifests'][key]['path'] for key in selected_roles if key in document['manifests']]
            if role and (role not in document['manifests'] or args.manifest is None or (args.manifest if args.manifest.is_absolute() else root/args.manifest).resolve()!=(root/document['manifests'][role]['path']).resolve()):raise ValueError('MODEL_RUNBOOK_DISPATCH_MANIFEST_MISMATCH')
            if args.command=='model-freeze4' and (args.aux_model_input_manifest is None or (args.aux_model_input_manifest if args.aux_model_input_manifest.is_absolute() else root/args.aux_model_input_manifest).resolve()!=(root/document['manifests']['qualified_T']['path']).resolve()):raise ValueError('MODEL_RUNBOOK_DISPATCH_T_MISMATCH')
        if args.command in ('status', 'render-journal'):
            result = dispatch(args, root, config, None)
            print(json.dumps(result, default=str)); return
        supplemental_index_path = None
        supplemental_index_ref = None
        supplemental_rows = None
        if args.command == 'close':
            supplemental_index_path, supplemental_index_ref, supplemental_rows = _load_supplemental_public_q_index(root)
            args._supplemental_q_index_sha256 = supplemental_index_ref['sha256']
        # A completed immutable gate is resumed only if all its artifacts still match.
        effective_gate = 'platform-' + args.block if args.command == 'platform' and args.block else {'model-freeze4':'freeze','model-report4':'report','model-replay4':'model-replay4','model-refit4':'model-refit4'}.get(args.command,args.command)
        if args.command.startswith('model-') and effective_gate in ('freeze','report','model-replay4') and gate_path(root,effective_gate).exists():
            model=json.loads((root/'evidence/models/frozen.json').read_bytes())
            gate=json.loads(gate_path(root,effective_gate).read_bytes());prior=json.loads((root/gate['receipt_path']).read_bytes())
            if model.get('schema_version')!=4 or args.command not in prior.get('argv',[]):raise ValueError('MODEL_GATE_SCHEMA_OR_COMMAND_MISMATCH')
            for path in gate_binding_inputs:
                if not any(item.get('path')==str(path.resolve()) and item.get('sha256')==digest(path)for item in prior.get('inputs',[])):raise ValueError('MODEL_GATE_DIFFERENT_FRONTDOOR_INPUTS')
        if gate_path(root, effective_gate).exists() and gate_is_current(root, effective_gate):
            if args.command == 'close':
                _verify_existing_close_index_binding(root, supplemental_index_ref, supplemental_rows)
            print(json.dumps({'status': 'ALREADY_COMPLETED_AND_VERIFIED', 'command': args.command})); return
        action_inputs = [root / 'config/campaign.json', *sorted((root / 'python').glob('*.py')), *frontdoor_inputs]
        if args.command == 'close':
            action_inputs.append(supplemental_index_path)
        receipt = run_action(root, args.command, [sys.executable, str(Path(__file__).resolve()), *raw],
            lambda directory: dispatch(args, root, config, directory), inputs=action_inputs,
            why='Execute the approved granular capture plan with durable, independently checkable evidence.', sealed_reserve=args.sealed_reserve)
        result = receipt['result']
        unconditionally_gated = ('model-freeze4','model-report4','model-replay4','model-refit4','prepare', 'references', 'verify-local', 'freeze-source', 'build', 'forecast', 'inputs', 'input-heads', 'deploy', 'qualification', 'operator-mapping', 'freeze', 'report', 'close', 'archive-upload')
        if args.command in unconditionally_gated or (result.get('state') == 'CAPTURE_COMPLETE' and args.command != 'smoke') or (args.command == 'platform' and result.get('platform_gate_eligible')):
            if args.command == 'readiness' and result.get('exhausted_cells'):
                raise ValueError('READINESS_CELLS_EXHAUSTED; raw failures retained, readiness gate not passed')
            if args.command == 'stress' and result.get('exhausted_cells'):
                from controller import cell_terminal_states
                statuses = cell_terminal_states(config['blocks']['stress'],
                    json.loads((root / 'evidence/orders/stress.json').read_text()), read_records(ledger_path(root, 'stress')))
                if any(row['feasibility_status'] == 'UNKNOWN' for row in statuses.values()):
                    raise ValueError('STRESS_CAPTURE_INCOMPLETE; known resource infeasibility is distinct from missing trace or unknown failure')
            mark_gate(root, effective_gate, receipt)
        print(json.dumps({'action_id': receipt['action_id'], 'status': receipt['status'], 'result': result}))


if __name__ == '__main__':
    main()
