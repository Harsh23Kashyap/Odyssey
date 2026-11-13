"""Renew existing exact loss reviews and issue only the owner-approved Q18 review."""
from pathlib import Path
import datetime
import json
import os
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
import actions
import campaign
import controller
import q18_crash_recovery as q18
from archive import verify_sources

CASE = Path(__file__).resolve().parent
IDS = {'2f495869-014d-4cc3-a224-35f142190820', '371dc6b5-19c4-4c92-8faa-67af30e9380f',
       '4bef18e4-c007-484a-85ad-da8efa6cdf27', '56763f9a-7f06-4fa0-9e16-c5f38a8214cc',
       '82ed40f0-973b-492b-9bd8-3c779b803a6a', '8bb88a27-e892-4867-bedc-722d0058fcfa',
       'b7d90a34-dc12-4f59-b6ac-3fce136453ad', 'fcad928b-9cfb-41ca-ad0b-42a646d647f5'}
FLAGS = ('trace_promoted', 'budget_refunded', 'caps_changed', 'cell_declared_infeasible',
         'automatic_future_recovery')


def body(directory):
    report = json.loads((CASE / 'independent-rebind-review.json').read_bytes())
    assert report['status'] == 'INDEPENDENT_FACTUAL_REVIEW_PASS'
    assert set(report['attempt_ids']) == IDS and report['reviewer'] == 'q18_review_luna'
    assert report['controller_sha256'] == actions.digest(ROOT / 'python/controller.py')
    for name in ('freeze-source', 'build', 'deploy', 'readiness'):
        campaign.require_gate(ROOT, name)
    verify_sources(ROOT)
    config = campaign.configuration(ROOT)
    assert q18.approved_caps(ROOT) == {q18.CELL: 9}
    assert config['blocks']['overhead']['approved_cell_caps'][q18.CELL] == 9
    assert config['attempt_ceiling'] == 15584
    ledger = ROOT / 'evidence/raw/overhead.jsonl'
    ledger_sha = actions.digest(ledger)
    rows = {aid: [] for aid in IDS | {q18.ATTEMPT}}
    target_rows = []
    with ledger.open('rb') as stream:
        for raw in stream:
            row = json.loads(raw)
            if row.get('attempt_id') in rows:
                rows[row['attempt_id']].append(row)
            if row.get('cell_id') == q18.CELL:
                target_rows.append(row)
    for pair in rows.values():
        assert len(pair) == 2 and [r['record_type'] for r in pair] == ['DISPATCH', 'OUTCOME']
    state = controller.CellState(config['blocks']['overhead'], target_rows, cell_id=q18.CELL)
    assert len(state.dispatches) == 4 and not state.pending and state.conditioned == state.retained == 0
    paths = {'config': 'config/campaign.json', 'freeze': 'evidence/source/freeze.json',
             'controller': 'python/controller.py', 'build': 'evidence/build/manifest.json',
             'deployment': 'evidence/gates/deploy.json'}
    identities = {k: actions.digest(ROOT / p) for k, p in paths.items()}
    stamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
    candidates = {}
    preimages = {}
    for aid in sorted(IDS):
        path = ROOT / f'evidence/reviews/recorder-capacity-loss/{aid}.json'
        old = json.loads(path.read_bytes())
        assert old['attempt_id'] == aid and all(old.get(k) is False for k in FLAGS)
        new = {**old, 'config_sha256': identities['config'], 'source_freeze_sha256': identities['freeze'],
               'controller_sha256': identities['controller'], 'reviewed_utc': stamp,
               'reviewed_by': ['root', 'q18_review_luna']}
        allowed = {'config_sha256', 'source_freeze_sha256', 'controller_sha256', 'reviewed_utc', 'reviewed_by'}
        assert all(new[k] == v for k, v in old.items() if k not in allowed)
        candidates[aid] = new
        preimages[aid] = path.read_bytes()
        actions.atomic_create(directory / ('prior-' + aid + '.json'), preimages[aid])
    crash_review = {'schema_version': 1, 'status': 'REVIEWED_EXACT_SETTLED_EXTENSION_CRASH',
                    'attempt_id': q18.ATTEMPT, 'cell_id': q18.CELL,
                    'approval_sha256': q18.APPROVAL_SHA256, 'active_identities': identities,
                    'automatic_future_recovery': False, 'budget_refunded': False,
                    'trace_promoted': False, 'cell_declared_infeasible': False,
                    'reviewed_utc': stamp, 'reviewed_by': ['root', 'q18_review_luna'],
                    'rationale': 'Exact owner-approved settled-crash recovery; original outcome remains excluded and charged. Ordinary dispatch still requires all campaign gates and remaining budgets.'}
    assert not (ROOT / q18.REVIEW_PATH).exists()
    with tempfile.TemporaryDirectory(prefix='q18-reviewed-activation-') as temporary:
        mirror = Path(temporary).resolve()
        def link(relative):
            relative = Path(relative)
            assert not relative.is_absolute() and '..' not in relative.parts
            assert not any(part in {'reserve', 'sealed-reserve'} for part in relative.parts)
            source, target = ROOT / relative, mirror / relative
            assert source.resolve() == source and source.is_file()
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                os.link(source, target)
        for relative in [*paths.values(), 'evidence/raw/overhead.jsonl', q18.APPROVAL_PATH, q18.PROPOSAL_PATH]:
            link(relative)
        for aid, review in candidates.items():
            for ref in review['evidence_refs'].values():
                link(ref['path'])
            target = mirror / f'evidence/reviews/recorder-capacity-loss/{aid}.json'
            actions.atomic_create_json(target, review)
            assert controller.reviewed_recorder_capacity_loss(mirror, config, 'overhead', rows[aid][1], []) is True
        proposal = json.loads((ROOT / q18.PROPOSAL_PATH).read_bytes())
        for ref in proposal['evidence'].values():
            link(ref['path'])
        assessment = json.loads((ROOT / proposal['evidence']['assessment']['path']).read_bytes())
        for key in ('ledger', 'terminal_receipt', 'artifact_index'):
            link(assessment[key]['path'])
        link(rows[q18.ATTEMPT][0]['request_path'])
        actions.atomic_create_json(mirror / q18.REVIEW_PATH, crash_review)
        assert controller.reviewed_recorder_capacity_loss(mirror, config, 'overhead', rows[q18.ATTEMPT][1], []) is True
    assert actions.digest(ledger) == ledger_sha
    output_paths = []
    for aid, review in candidates.items():
        target = ROOT / f'evidence/reviews/recorder-capacity-loss/{aid}.json'
        assert target.read_bytes() == preimages[aid]
        actions.supersede_json(target, review, CASE / 'prior-review-history')
        assert controller.reviewed_recorder_capacity_loss(ROOT, config, 'overhead', rows[aid][1], []) is True
        output_paths.append(target)
    actions.atomic_create_json(ROOT / q18.REVIEW_PATH, crash_review)
    assert controller.reviewed_recorder_capacity_loss(ROOT, config, 'overhead', rows[q18.ATTEMPT][1], []) is True
    assert actions.digest(ledger) == ledger_sha
    output_paths.append(ROOT / q18.REVIEW_PATH)
    result = {'status': 'EXACT_APPROVED_Q18_RECOVERY_AND_EIGHT_SOURCE_REBINDS_VERIFIED',
              'existing_review_count': 8, 'q18_cell_cap': 9, 'prior_q18_dispatches_charged': 4,
              'new_q18_slots': 5, 'shared_overhead_ceiling': 2291, 'global_ceiling': 15584,
              'ledger_sha256_unchanged': ledger_sha, 'query_invoked': False,
              'campaign_admission': False, 'automatic_future_recovery': False,
              'artifact_paths': output_paths}
    return result


if __name__ == '__main__':
    with actions.campaign_lock(ROOT):
        receipt = actions.run_action(ROOT, 'activate-approved-q18-recovery', sys.argv, body,
            inputs=[Path(__file__), CASE / 'independent-rebind-review.json', ROOT / q18.APPROVAL_PATH,
                    ROOT / q18.PROPOSAL_PATH, ROOT / 'evidence/source/freeze.json',
                    ROOT / 'evidence/build/manifest.json', ROOT / 'evidence/gates/deploy.json',
                    ROOT / 'python/controller.py', ROOT / 'python/q18_crash_recovery.py'],
            why='Apply exact owner-approved Q18 recovery only after strict staged and live evidence checks; preserve every original failure and attempt charge.')
        print(json.dumps({'action_id': receipt['action_id'], 'status': receipt['status'],
                          'result': receipt['result']}, default=str))
