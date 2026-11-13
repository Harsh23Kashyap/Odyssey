"""Exact approved on-cell disposition; no samples or future attempts."""
import hashlib
import json
from pathlib import Path
from q18_crash_recovery import checked_path, require

CELL = 'Q18-sf10-m1769-n2-on'
BASE = 'Q/settled-memory-failure-ee118de1-v1/'
APPROVAL_SHA = 'd25440319a0353334f35bd0615cd287e3beb0549b93f0f71fe1d36aec7b6f9da'
PROPOSAL_SHA = '8d7e0f9fc2733206a7995539565cb353a7c8de5890c438d359a00620d23647c0'


def approved_on_unavailable(root, config, block, records):
    if block != 'overhead' or config.get('campaign_id') != 'lambda-granular-v3-capture-r10':
        return {}
    root = Path(root).resolve()
    name = BASE + 'owner-on-unavailable-approval-20261114.json'
    if not (root / name).exists() and not (root / name).is_symlink():
        return {}
    approval = json.loads(checked_path(root, {'path': name, 'sha256': APPROVAL_SHA}).read_bytes())
    proposal = json.loads(checked_path(root, {'path': BASE + 'proposed-on-unavailable-disposition.json', 'sha256': PROPOSAL_SHA}).read_bytes())
    require(approval['cell_id'] == CELL and approval['proposal_sha256'] == PROPOSAL_SHA
            and approval['automatic_future_exceptions'] is False
            and approval['further_attempts_permitted'] is False
            and approval['charged_attempts'] == 3 and approval['cell_cap'] == 8
            and approval['unused_attempt_slots'] == 5
            and approval['overhead_ceiling'] == 2291 and approval['global_ceiling'] == 15584
            and config.get('attempt_ceiling') == 15584, 'Q18 on unavailable approval scope changed')
    for ref in proposal['evidence'].values():
        checked_path(root, ref)
    selected = []
    actual = []
    with (root / 'evidence/raw/overhead.jsonl').open('rb') as stream:
        for raw in stream:
            if CELL.encode() not in raw:
                continue
            row = json.loads(raw)
            if row.get('cell_id') == CELL:
                selected.append(row)
                actual.append((row.get('record_type'), row.get('attempt_id'), hashlib.sha256(raw).hexdigest()))
    require(actual == [(r['record_type'], r['attempt_id'], r['raw_row_sha256']) for r in proposal['settled_rows']], 'Q18 on unavailable settled rows changed')
    require([r for r in records if r.get('cell_id') == CELL] == selected, 'Q18 on unavailable caller ledger mismatch')
    outcomes = [r for r in selected if r['record_type'] == 'OUTCOME']
    require(len(selected) == 6 and len(outcomes) == 3
            and all(r.get('cohort') == 'excluded' and r.get('qualification', {}).get('benchmark_eligible') is False for r in outcomes), 'Q18 on unavailable cannot promote outcomes')
    return {CELL: {'status': 'REVIEWED_CAPTURE_UNAVAILABLE', 'approval_sha256': APPROVAL_SHA,
                   'proposal_sha256': PROPOSAL_SHA, 'charged_attempts': 3, 'cell_cap': 8,
                   'unused_attempt_slots': 5, 'further_attempts_permitted': False,
                   'missing_control_comparison': True, 'physical_infeasibility_claim': False,
                   'attempt_ids': [r['attempt_id'] for r in outcomes]}}
