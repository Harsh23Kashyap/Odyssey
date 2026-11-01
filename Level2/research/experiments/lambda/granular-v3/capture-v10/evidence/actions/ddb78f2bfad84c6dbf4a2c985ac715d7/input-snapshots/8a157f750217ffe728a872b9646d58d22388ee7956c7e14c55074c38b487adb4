"""Regenerate ordinary campaign results from archived data without network calls."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
from unittest.mock import patch
from actions import atomic_create_json, digest
from archive import verify_manifest
from controller import export_block, ledger_path, read_records


@contextmanager
def deny_external_io():
    def denied(*args, **kwargs):
        raise RuntimeError('OFFLINE_REPLAY_NETWORK_OR_SUBPROCESS_DENIED')
    with patch.object(socket, 'socket', denied), patch.object(socket, 'create_connection', denied), \
         patch.object(socket, 'getaddrinfo', denied), patch.object(subprocess, 'Popen', denied), \
         patch.object(os, 'system', denied):
        yield


def replay(root, manifest, directory, archive_scope='full-local'):
    # Import numerical dependencies before the scoped guard; the transformation itself
    # is denied Python network and child process access. This is not an OS sandbox claim.
    import models
    root, directory = Path(root).resolve(), Path(directory)
    if archive_scope not in ('full-local', 'local-analysis'):
        raise ValueError('OFFLINE_REPLAY_REQUIRES_LOCAL_SCOPE; remote audit/rehydration is a separate explicit online command')
    with deny_external_io():
        integrity = verify_manifest(root, manifest, integrity_only=True, allow_remote=archive_scope == 'local-analysis')
        manifest_files = {item['path'] for item in json.loads(Path(manifest).read_text())['files']}
        def require_retained(path):
            relative = str(Path(path).resolve().relative_to(root))
            if relative not in manifest_files or not Path(path).is_file():
                raise ValueError('REPLAY_INPUT_NOT_IN_RETAINED_CLOSURE:' + relative)
        for required in ('config/campaign.json', 'evidence/models/frozen.json',
                         'evidence/reports/confirmation.json', 'evidence/predictions/confirmation.jsonl'):
            require_retained(root / required)
        for name in ('controller.py', 'application_timing.py', 'plan_diff.py', 'rust_debug.py', 'operations.py', 'actions.py'):
            require_retained(root / 'python' / name)
        if (root / 'evidence/source/freeze.json').exists():
            require_retained(root / 'evidence/source/freeze.json')
        bundle_path = root / 'evidence/models/frozen.json'
        report_path = root / 'evidence/reports/confirmation.json'
        if not bundle_path.exists() or not report_path.exists():
            raise ValueError('REPLAY_REQUIRES_ACTUAL_FROZEN_MODEL_AND_CONFIRMATION_REPORT; hash audit alone is not reproduction')
        bundle = json.loads(bundle_path.read_text()); models.validate_bundle(bundle)
        config = json.loads((root / 'config/campaign.json').read_text())
        comparisons = []; paths = []
        for block in config['blocks']:
            if block == 'reserve' or not ledger_path(root, block).exists():
                continue
            require_retained(ledger_path(root, block))
            require_retained(root / 'evidence/orders' / (block + '.json'))
            output = directory / 'derived' / (block + '.jsonl')
            exported = export_block(root, block, output)
            paths.extend(exported['artifact_paths'])
            archived = root / 'evidence/derived' / output.name
            comparison = {'block': block, 'regenerated_sha256': digest(output), 'archived_derived_present': archived.exists()}
            if archived.exists():
                comparison['archived_sha256'] = digest(archived)
                comparison['match'] = digest(output) == digest(archived)
                if not comparison['match']:
                    raise ValueError('DERIVED_REPLAY_MISMATCH:' + block)
            archived_provenance = archived.with_suffix('.provenance.json')
            regenerated_provenance = output.with_suffix('.provenance.json')
            if archived.exists() and not archived_provenance.exists():
                raise ValueError('ARCHIVED_DERIVATION_PROVENANCE_MISSING:' + block)
            if archived_provenance.exists():
                old = json.loads(archived_provenance.read_text())
                new = json.loads(regenerated_provenance.read_text())
                for key in ('schema_version', 'operation', 'inputs', 'transform_sources', 'configuration', 'source_freeze', 'source_freeze_status'):
                    if old.get(key) != new.get(key):
                        raise ValueError('DERIVATION_PROVENANCE_REPLAY_MISMATCH:' + block + ':' + key)
                def output_identities(value):
                    return sorted((Path(item['path']).name, item['sha256'], item['bytes']) for item in value['outputs'])
                if output_identities(old) != output_identities(new):
                    raise ValueError('DERIVATION_OUTPUT_PROVENANCE_REPLAY_MISMATCH:' + block)
                comparison['derivation_provenance_match'] = True
                comparison['archived_provenance_sha256'] = digest(archived_provenance)
            comparisons.append(comparison)
        receipts = read_records(root / 'evidence/predictions/confirmation.jsonl')
        originals = {row['attempt_id']: row for row in receipts}
        predictions = []
        deterministic = ('campaign_id', 'block', 'cell_id', 'attempt_id', 'model_sha256', 'feature_sha256',
                         'predictions_ns', 'secondary_predictions_ns', 'primary_objective', 'secondary_objective',
                         'identities', 'requires_plan_parity', 'historical_v2_prediction', 'target_boundary')
        for dispatch in read_records(ledger_path(root, 'confirmation')):
            if dispatch['record_type'] != 'DISPATCH':
                continue
            request_path = root / dispatch['request_path']
            require_retained(request_path)
            if digest(request_path) != dispatch['request_sha256']:
                raise ValueError('ORIGINAL_DISPATCH_SNAPSHOT_CHANGED')
            request = json.loads(request_path.read_text())
            recomputed = models.receipt(bundle, dict(request, feature_snapshots={'preinvoke': request['preinvoke_snapshot']}))
            original = originals.get(dispatch['attempt_id'])
            if original is None or any(recomputed.get(k) != original.get(k) for k in deterministic):
                raise ValueError('FROZEN_PREDICTION_REPLAY_MISMATCH:' + dispatch['attempt_id'])
            predictions.append({'attempt_id': dispatch['attempt_id'], 'match': True,
                'original_receipt_sha256': original['receipt_sha256'],
                'recomputed_values': {key: recomputed.get(key) for key in deterministic}})
        confirmation = directory / 'derived/confirmation.jsonl'
        records = read_records(confirmation)
        feasibility = json.loads(confirmation.with_suffix('.cells.json').read_text())
        regenerated = models.evaluate(bundle, records, receipts, config['blocks']['confirmation']['retained'], feasibility['cells'])
        if regenerated != json.loads(report_path.read_text()):
            raise ValueError('CONFIRMATION_REPORT_REPLAY_MISMATCH')
        regenerated_path = directory / 'confirmation-regenerated.json'; atomic_create_json(regenerated_path, regenerated)
        prediction_path = directory / 'predictions-regenerated.json'; atomic_create_json(prediction_path, predictions)
        result = {'schema_version': 3, 'status': 'OFFLINE_DERIVATIONS_PREDICTIONS_AND_REPORT_REPRODUCED',
            'archive_integrity': integrity, 'archive_scope': archive_scope,
            'raw_archive_scope': 'Complete raw bytes verified locally' if archive_scope == 'full-local' else 'Raw archive completeness depends on the separately full-audited S3 closure; this offline run validates retained analysis bytes and reference bindings only',
            'raw_payload_rehydration_performed': False, 'model_sha256': bundle['model_sha256'],
            'derived_comparisons': comparisons, 'prediction_count': len(predictions), 'report_match': True,
            'network_guard': 'Python socket/create_connection/getaddrinfo plus subprocess.Popen/os.system denied during replay; not OS-wide isolation.',
            'reserve_access': 'Integrity SHA/decompression checks only; no reserve derivations or outcome analysis.',
            'discovery_refit': 'NOT_REQUESTED; frozen coefficients reused, not refitted.'}
        summary = directory / 'offline-replay.json'; atomic_create_json(summary, result)
        return {**result, 'artifact_paths': [summary, regenerated_path, prediction_path, *paths]}
