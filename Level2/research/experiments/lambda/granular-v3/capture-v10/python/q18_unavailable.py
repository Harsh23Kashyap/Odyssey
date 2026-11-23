"""Exact owner-approved missing-control disposition; never creates samples."""

import hashlib
import json
from pathlib import Path

from q18_crash_recovery import checked_path, checked_ledger_prefix, require

CELL = 'Q18-sf10-m1769-n2-off'
STATUS = 'REVIEWED_CAPTURE_UNAVAILABLE'
BASE = 'Q/settled-recorder-loss-fe924b59-v1/'
APPROVAL_SHA = 'd67f4ecad0bc478310c540ba7f67589a4028d9cb1d0f1882029a548be295dc45'
PROPOSAL_SHA = 'e04d5c7f7511eb2da198ab85202cbfa96d65f143bb4977a31396a45d6ae2097b'


def approved_off_unavailable(root, config, block, records):
    """Return one evidence-bound exception, or none for other campaigns/blocks.

    Every raw row remains charged and excluded. A future attempt in this cell
    invalidates this exact review instead of inheriting its recovery permission.
    """
    if block != 'overhead' or config.get('campaign_id') != 'lambda-granular-v3-capture-r10':
        return {}
    root = Path(root).resolve()
    approval_path = root / (BASE + 'owner-unavailable-approval-20261113.json')
    if not approval_path.exists() and not approval_path.is_symlink():
        return {}
    approval = json.loads(checked_path(root, {
        'path': BASE + 'owner-unavailable-approval-20261113.json',
        'sha256': APPROVAL_SHA}).read_bytes())
    proposal = json.loads(checked_path(root, {
        'path': BASE + 'proposed-unavailable-disposition.json',
        'sha256': PROPOSAL_SHA}).read_bytes())
    require(approval['cell_id'] == CELL and approval['disposition'] == STATUS
            and approval['proposal_sha256'] == PROPOSAL_SHA
            and approval['automatic_future_exceptions'] is False,
            'Q18 unavailable approval scope changed')
    require(config.get('attempt_ceiling') == 15584
            and approval['overhead_ceiling'] == 2291
            and approval['global_ceiling'] == 15584
            and approval['cell_cap'] == 9,
            'Q18 unavailable approved ceilings changed')
    preservation = json.loads(checked_path(root, proposal['evidence']['preservation']).read_bytes())
    ledger = checked_ledger_prefix(root, preservation['ledger_archive']['source'])
    expected = proposal['settled_rows']
    actual = []
    selected = []
    with ledger.open('rb') as stream:
        for raw in stream:
            if CELL.encode() not in raw:
                continue
            row = json.loads(raw)
            if row.get('cell_id') == CELL:
                actual.append((row.get('record_type'), row.get('attempt_id'),
                               hashlib.sha256(raw).hexdigest()))
                selected.append(row)
    require(actual == [(r['record_type'], r['attempt_id'], r['raw_row_sha256'])
                       for r in expected], 'Q18 unavailable settled rows changed')
    require([r for r in records if r.get('cell_id') == CELL] == selected,
            'Q18 unavailable caller ledger mismatch')
    outcomes = [r for r in selected if r['record_type'] == 'OUTCOME']
    require(len(selected) == 12 and len(outcomes) == 6
            and all(r.get('cohort') == 'excluded'
                    and r.get('qualification', {}).get('benchmark_eligible') is False
                    for r in outcomes), 'Q18 unavailable cannot promote outcomes')
    return {CELL: {'status': STATUS, 'approval_sha256': APPROVAL_SHA,
                   'proposal_sha256': PROPOSAL_SHA, 'charged_attempts': 6,
                   'cell_cap': 9, 'missing_control_comparison': True,
                   'physical_infeasibility_claim': False,
                   'attempt_ids': [r['attempt_id'] for r in outcomes]}}


def approved_unavailable(root, config, block, records):
    from q18_on_unavailable import approved_on_unavailable
    result = approved_off_unavailable(root, config, block, records)
    result.update(approved_on_unavailable(root, config, block, records))
    from q18_n1_unavailable import approved_n1_off_unavailable, BASE as N1_BASE
    decision = Path(root) / (N1_BASE + 'owner-unavailable-approval.json')
    if block == 'overhead' and (decision.exists() or decision.is_symlink()):
        from fresh_qualification_budget_policy import recovery_effective_allocations
        effective = recovery_effective_allocations(root, config)
        result.update(approved_n1_off_unavailable(root, config, block, records, effective_allocations=effective))
    return result
