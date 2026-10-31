"""Read-only calibration completion audit. No gate or admission is issued."""
from collections import Counter
import hashlib
import importlib.util
import itertools
import json
from pathlib import Path

ADAPTER_PATH = 'evidence/qualification/calibration-epoch-controller-candidate-v4/epoch_candidate.py'
ADAPTER_SHA = 'e60ea10eec2ae14857a672ef918b2d42b53de09c3efa6309315234d28e1960b1'


def need(value, code):
    if not value:
        raise ValueError(code)


def validate_order(order):
    wanted = {(q, s, m, 1) for q, s, m in itertools.product(
        ('Q3', 'Q6', 'Q9'), (1, 2, 5, 10), (1769, 3072, 6144, 10240))}
    actual = set(); ids = set()
    for cell in order:
        key = (cell['query'], cell['scale_factor'], cell['memory_mb'], cell['target_partitions'])
        expected_id = f'{key[0]}-sf{key[1]}-m{key[2]}-n{key[3]}'
        need(key not in actual and cell['cell_id'] == expected_id and expected_id not in ids,
             'CALIBRATION_ORDER_DUPLICATE_OR_IDENTITY')
        actual.add(key); ids.add(expected_id)
    need(len(order) == 48 and actual == wanted, 'CALIBRATION_48_CELL_MATRIX_REQUIRED')


def ledger_rows(records, order):
    allowed = {c['cell_id'] for c in order}; dispatches = {}; terminals = {}; pending = None
    for row in records:
        aid = row['attempt_id']
        need(row.get('block') == 'calibration' and row['cell_id'] in allowed, 'FOREIGN_BLOCK_OR_CELL')
        if row['record_type'] == 'DISPATCH':
            need(pending is None and aid not in dispatches, 'PENDING_OR_DUPLICATE_DISPATCH')
            dispatches[aid] = row; pending = aid
        else:
            need(row['record_type'] in ('OUTCOME', 'RESOLUTION') and pending == aid,
                 'ORPHAN_OR_DUPLICATE_TERMINAL')
            need(row['cell_id'] == dispatches[aid]['cell_id'], 'TERMINAL_CELL_MISMATCH')
            terminals[aid] = row; pending = None
    return dispatches, terminals, pending


def summarize(order, records, binding, *, epoch=None, native_terminal=None, admission_error=None):
    validate_order(order)
    dispatches, terminals, pending = ledger_rows(records, order)
    historical = {c['cell_id']: c for c in binding['complete_cells']}
    old_charges = set(binding['charged_attempt_ids'])
    need(old_charges <= set(dispatches), 'ORIGINAL_CHARGES_MISSING')
    need(all(c in {r['cell_id'] for r in order} for c in historical), 'HISTORICAL_FOREIGN_CELL')
    if epoch is not None:
        need(set(epoch.carried) == set(historical), 'ADMITTED_HISTORICAL_CELLS_CHANGED')
        need(set(epoch.charged) == set(dispatches), 'ADMITTED_CHARGES_CHANGED')
        need(set(epoch.current_ids) == set(dispatches) - old_charges, 'ADMITTED_CURRENT_SCOPE_CHANGED')
        need(native_terminal is not None, 'NATIVE_TERMINAL_CLASSIFICATION_REQUIRED')
    cells = []; attempts = []
    for aid, dispatch in dispatches.items():
        terminal = terminals.get(aid)
        obs = (terminal or {}).get('observation', {})
        failure = obs.get('failure') or {}
        attempts.append({'attempt_id': aid, 'cell_id': dispatch['cell_id'], 'charged': True,
            'settlement': terminal['record_type'] if terminal else 'PENDING',
            'outcome': (terminal or {}).get('outcome'), 'cohort': (terminal or {}).get('cohort'),
            'query_success': obs.get('query_success'), 'failure_category': failure.get('category'),
            'benchmark_eligible_recorded': (terminal or {}).get('qualification', {}).get('benchmark_eligible'),
            'current_runtime': aid in epoch.current_ids if epoch is not None else None,
            'original_prefix': aid in old_charges})
    for cell in order:
        cid = cell['cell_id']; related = [a for a in attempts if a['cell_id'] == cid]
        state = epoch.states[cid] if epoch is not None else None
        carried = cid in historical
        cap = state.definition['cap'] if state else (9 if cid == 'Q3-sf1-m3072-n1' else 8)
        retained = state.retained if state else None
        categories = Counter(a['failure_category'] for a in related if a['failure_category'])
        if len(related) > cap:
            status = 'INVALID_ATTEMPT_CAP_EXCEEDED'
        elif any(a['settlement'] == 'PENDING' for a in related):
            status = 'PENDING_TRANSPORT_OR_ARCHIVE'
        elif epoch is None:
            status = 'HISTORICAL_COMPLETE_NOT_CURRENT_EPOCH_ADMITTED' if carried else 'NOT_ADMITTED_CURRENT_COMPLETION_UNKNOWN'
        elif carried:
            need(historical[cid]['retained'] == 3, 'HISTORICAL_RETAINED_TARGET_CHANGED')
            status = 'COMPLETE_CARRIED_ORIGINAL_PROOF'
        elif retained == 3:
            status = 'COMPLETE_CURRENT_RUNTIME'
        elif retained > 3:
            status = 'INVALID_RETAINED_OVER_COLLECTION'
        elif len(related) >= cap:
            feasibility = native_terminal[cid]['feasibility_status']
            status = ('CAP_EXHAUSTED_CONFIRMED_RESOURCE_INFEASIBLE'
                if feasibility == 'CONFIRMED_INFEASIBLE_IN_CAPTURE' else 'CAP_EXHAUSTED_NOT_PROVEN_INFEASIBLE')
        elif not related:
            status = 'MISSING_NOT_ATTEMPTED'
        else:
            status = 'INCOMPLETE_REPEATS_OR_CONDITIONING'
        current_conditioning = (sum(a['current_runtime'] is True and a['cohort'] == 'conditioning'
            and a['benchmark_eligible_recorded'] is True for a in related) if epoch is not None else None)
        cells.append({'cell_id': cid, 'spec': cell, 'status': status,
            'charged_attempts': len(related), 'attempt_cap': cap,
            'historical_complete_proof': carried,
            'historical_retained': historical[cid]['retained'] if carried else 0,
            'current_runtime_retained': retained,
            'current_runtime_eligible_conditioning_observations': current_conditioning,
            'conditioning_successes_required_same_process': 2, 'retained_target': 3,
            'current_process_conditioned_successes': state.conditioned if state else None,
            'failure_counts': dict(categories),
            'resolution_attempt_ids': [a['attempt_id'] for a in related if a['settlement'] == 'RESOLUTION'],
            'pending_attempt_ids': [a['attempt_id'] for a in related if a['settlement'] == 'PENDING']})
    counts = Counter(c['status'] for c in cells)
    complete = sum(c['status'] in ('COMPLETE_CURRENT_RUNTIME', 'COMPLETE_CARRIED_ORIGINAL_PROOF') for c in cells)
    return {'schema_version': 1, 'block': 'calibration',
        'status': 'ADMITTED_EPOCH_COMPLETION_AUDIT' if epoch is not None else 'NOT_ADMITTED',
        'admission_error': admission_error, 'activation_allowed': False, 'gate_written': False,
        'required_cells': 48, 'historical_proof_complete_cells': len(historical),
        'scientifically_complete_cells': complete if epoch is not None else None,
        'all_48_cells_have_required_successes': epoch is not None and complete == 48 and pending is None,
        'capture_cli_terminal_status_is_not_success_proof': True,
        'charged_dispatches': len(dispatches), 'terminal_records': len(terminals),
        'pending_attempt_id': pending, 'status_counts': dict(counts), 'cells': cells, 'attempts': attempts,
        'limitation': 'Read-only calibration audit; full campaign qualification, platform closure and model gates remain separate.'}


def audit(root):
    import sys
    root = Path(root).resolve(strict=True)
    sys.path.insert(0, str(root / 'python'))
    from campaign import configuration
    from controller import read_records, cell_terminal_states
    from calibration_epoch_admission import load_admitted_epoch
    path = root / ADAPTER_PATH
    need(hashlib.sha256(path.read_bytes()).hexdigest() == ADAPTER_SHA, 'HISTORICAL_ADAPTER_CHANGED')
    spec = importlib.util.spec_from_file_location('completion_historical_adapter', path)
    adapter = importlib.util.module_from_spec(spec); spec.loader.exec_module(adapter)
    refpath = root / adapter.BINDING_PATH; raw = refpath.read_bytes()
    binding = adapter.load_binding(root, {'path': adapter.BINDING_PATH,
        'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()})
    order = json.loads((root / 'evidence/orders/calibration.json').read_bytes()); validate_order(order)
    ledger = root / 'evidence/raw/calibration.jsonl'
    ledger_before = ledger.read_bytes()
    records = read_records(ledger)
    need(ledger.read_bytes() == ledger_before, 'LEDGER_CHANGED_DURING_AUDIT')
    config = configuration(root); epoch = None; error = None; terminal = None
    try:
        epoch = load_admitted_epoch(root, config, order, records)
        terminal = cell_terminal_states(epoch.definition, order, records, epoch.current_ids, epoch_view=epoch)
    except (ValueError, RuntimeError, FileNotFoundError) as exc:
        error = {'type': type(exc).__name__, 'reason': str(exc)}
    result = summarize(order, records, binding, epoch=epoch, native_terminal=terminal, admission_error=error)
    need(ledger.read_bytes() == ledger_before, 'LEDGER_CHANGED_DURING_AUDIT')
    result['ledger_ref'] = {'path': str(ledger.relative_to(root)), 'bytes': len(ledger_before),
                            'sha256': hashlib.sha256(ledger_before).hexdigest()}
    return result


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('--root', type=Path, required=True)
    args = parser.parse_args(); print(json.dumps(audit(args.root), sort_keys=True, indent=2))
