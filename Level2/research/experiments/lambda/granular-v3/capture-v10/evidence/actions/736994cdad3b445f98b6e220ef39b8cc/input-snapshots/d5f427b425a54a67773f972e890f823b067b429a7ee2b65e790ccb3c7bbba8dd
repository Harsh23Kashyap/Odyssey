"""Staged historical platform scope. This module cannot issue an admission gate."""
import hashlib
import json
from pathlib import Path

BINDING_PATH = 'evidence/qualification/calibration-prefix-native-review-v1/actual-cell-prefix-bindings-v1.json'
BINDING_SHA = '3cc01e658fe89ed540c16a430384e318ff8e9a87b31ecb5acac6b1ba82b13e5c'
OWNER_PATH = 'evidence/qualification/calibration-r4-recovery-v1/owner-decision.approved.json'
OWNER_SHA = '830baab832aa70abf0b31aeef5ec09666b59f23b8e52d5b2d8782ffa271c4ab6'
UNKNOWN = '9a538fe3-9ff1-4a94-9c04-08c21a48120c'
RESOLUTION_SHA = 'f4b4db9f27cd031fde86a1184867350c82ad9743d461d4b6d4939cca6be523c4'
REQUEST_SHA = 'a5635abbd3721da346b1db4018b5fd83fac6a0e8fe79b1acab48fbd1f637c508'

def need(condition, code):
    if not condition:
        raise ValueError(code)

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def read(root, path, expected, size=None):
    parts = Path(path)
    need(not parts.is_absolute() and '..' not in parts.parts, 'RELATIVE_PATH_REQUIRED')
    need(not any('reserve' in p.lower() or 'confirmation' in p.lower() for p in parts.parts), 'PROTECTED_PATH')
    target = Path(root)
    for part in parts.parts:
        target = target / part
        need(not target.is_symlink(), 'SYMLINK_NOT_ALLOWED')
    raw = target.read_bytes()
    need(digest(raw) == expected and (size is None or len(raw) == size), 'EVIDENCE_CHANGED')
    return raw

def canonical(row):
    return (json.dumps(row, sort_keys=True, separators=(',', ':')) + '\n').encode()

def original_scope(root, records):
    """Verify historical references; full native replay remains the epoch loader's duty."""
    binding = json.loads(read(root, BINDING_PATH, BINDING_SHA))
    need(binding['activation_allowed'] is False and binding['scientific_carryforward_allowed'] is False,
         'UNEXPECTED_BINDING_SCOPE')
    owner = json.loads(read(root, OWNER_PATH, OWNER_SHA))
    need(owner['status'] == 'OWNER_APPROVED_TRANSPORT_AMBIGUITY_CONTINUATION'
         and owner['attempt_id'] == UNKNOWN and owner['request_sha256'] == REQUEST_SHA
         and owner['selected_option'] == 'continue', 'OWNER_SCOPE_CHANGED')
    prefix = binding['prefix_ref']
    snapshot_path = 'evidence/qualification/calibration-prefix-native-review-v1/immutable-prefix-v1/calibration.jsonl'
    raw = read(root, snapshot_path, prefix['sha256'], prefix['bytes'])
    original = [json.loads(line) for line in raw.splitlines()]
    # Compare record values here; the epoch loader separately verifies exact live prefix bytes.
    need(records[:len(original)] == original, 'ORIGINAL_RECORD_PREFIX_CHANGED')
    historical = set(binding['charged_attempt_ids'])
    scientific = {aid for c in binding['complete_cells'] for aid in c['eligible_attempt_ids']}
    seen = set()
    for ref in binding['proof_refs']:
        proof = json.loads(read(root, ref['path'], ref['sha256'], ref['bytes']))
        aid = proof['attempt_id']
        need(aid in scientific and aid not in seen, 'PROOF_IDENTITY_OR_DUPLICATE')
        need(proof['status'] == 'ORIGINAL_PROOFS_REPLAYED_NOT_EPOCH_ADMISSION'
             and proof['original_qualification_recomputed'] is True
             and proof['activation_allowed'] is False, 'PROOF_SCOPE_INVALID')
        seen.add(aid)
    need(seen == scientific, 'HISTORICAL_PROOF_COVERAGE')
    dispatch = [r for r in original if r['record_type'] == 'DISPATCH' and r['attempt_id'] == UNKNOWN]
    terminal = [r for r in original if r['record_type'] in ('OUTCOME', 'RESOLUTION') and r['attempt_id'] == UNKNOWN]
    need(len(dispatch) == len(terminal) == 1 and dispatch[0]['request_sha256'] == REQUEST_SHA,
         'UNKNOWN_IDENTITY_CHANGED')
    resolution = terminal[0]
    need(digest(canonical(resolution)) == RESOLUTION_SHA, 'ORIGINAL_RESOLUTION_CHANGED')
    need(UNKNOWN not in scientific and UNKNOWN in historical, 'UNKNOWN_MUST_STAY_EXCLUDED_CHARGED')
    return binding, historical, scientific

def build_platform_scope(root, records, current_attempt_ids, joins, telemetry_integrity,
                         current_environment_status, native_scope):
    """Require native current-runtime platform evidence; report old unknown independently.

    Caller must derive current_attempt_ids from the newly admitted native runtime identity.
    This pure adapter neither validates that admission nor allows an invocation.
    """
    records = list(records)
    binding, historical, scientific = original_scope(root, records)
    current = set(current_attempt_ids)
    dispatches = {}; terminals = {}; pending = None
    for row in records:
        aid = row['attempt_id']
        need(row.get('block') == 'calibration', 'WRONG_BLOCK')
        if row['record_type'] == 'DISPATCH':
            need(pending is None and aid not in dispatches, 'PENDING_OR_DUPLICATE_DISPATCH')
            dispatches[aid] = row; pending = aid
        else:
            need(row['record_type'] in ('OUTCOME', 'RESOLUTION') and pending == aid,
                 'ORPHAN_TERMINAL')
            terminals[aid] = row; pending = None
    need(pending is None, 'PENDING_INVOCATION')
    need(set(dispatches) == historical | current and not historical & current,
         'EXACT_HISTORICAL_CURRENT_PARTITION_REQUIRED')
    def rows_by_id(rows, code):
        ids = [row['attempt_id'] for row in rows]
        need(len(ids) == len(set(ids)) and set(ids) == set(dispatches), code)
        return {row['attempt_id']: row for row in rows}
    joined = rows_by_id(joins, 'JOIN_COVERAGE')
    telemetry = rows_by_id(telemetry_integrity, 'TELEMETRY_COVERAGE')
    unknown_row = joined[UNKNOWN]
    need(unknown_row['status'] == 'REQUEST_ID_UNKNOWN' and unknown_row.get('request_id') is None
         and unknown_row.get('platform') is None and not unknown_row.get('event_ids'),
         'UNKNOWN_MUST_NOT_BE_RECLASSIFIED')
    need(telemetry[UNKNOWN].get('complete') is not True, 'UNKNOWN_TELEMETRY_CANNOT_BE_COMPLETE')
    # Never inject historical rows into the current native completeness calculation.
    current_result = native_scope([joined[a] for a in sorted(current)],
        [telemetry[a] for a in sorted(current)], current_environment_status, sorted(current), {}, None)
    return {
        'status': 'STAGED_PLATFORM_SCOPE_NOT_EPOCH_ADMISSION', 'activation_allowed': False,
        'all_charged_attempt_ids': sorted(dispatches),
        'current_runtime_attempt_ids': sorted(current),
        'historical_proof_backed_scientific_attempt_ids': sorted(scientific),
        'historical_excluded_attempt_ids': sorted(historical - scientific),
        'historical_proof_refs': binding['proof_refs'],
        'owner_accepted_unknown_attempt_ids': [UNKNOWN],
        'unknown_execution_status': 'UNKNOWN', 'unknown_benchmark_eligible': False,
        'unknown_charge_preserved': True, 'unknown_platform_report_complete': False,
        'all_recorded_platform_complete': False,
        'current_runtime_platform_complete': bool(current) and current_result['all_recorded_platform_complete'],
        'current_native_scope': current_result,
        'scientific_platform_evidence_scope': 'ORIGINAL_PROOF_BACKED_CELLS_PLUS_NATIVE_CURRENT_RUNTIME',
        'historical_other_exclusions_are_not_waived': True,
    }
