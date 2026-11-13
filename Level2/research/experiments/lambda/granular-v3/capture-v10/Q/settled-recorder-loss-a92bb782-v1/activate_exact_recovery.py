"""Issue only the approved settled-failure acknowledgement after source admission."""
import datetime
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'python'))
import actions
import campaign
import controller
import q18_on_crash_recovery as recovery
from archive import verify_sources


def body(directory):
    for gate in ('verify-local', 'freeze-source', 'build', 'deploy', 'readiness'):
        campaign.require_gate(ROOT, gate)
    verify_sources(ROOT)
    campaign.require_verified_sources(ROOT)
    config = campaign.configuration(ROOT)
    controller.require_no_unresolved_query_dispatches(ROOT, config)
    ledger = ROOT / 'evidence/raw/overhead.jsonl'
    before = actions.digest(ledger)
    records = controller.read_records(ledger)
    outcomes = [row for row in records if row.get('record_type') == 'OUTCOME'
                and row.get('attempt_id') == recovery.ATTEMPT]
    assert len(outcomes) == 1
    assert recovery.preserved_failure(ROOT, config, 'overhead', outcomes[0], records)
    independent_path = CASE / 'independent-implementation-review-v2.json'
    assert actions.digest(independent_path) == '253ddd5b775ef5744bd33a0e437c15a9ad6820b5586388a50b6956899876efc9'
    independent = json.loads(independent_path.read_bytes())
    assert independent['status'] == 'INDEPENDENT_SOURCE_REVIEW_PASSED_NOT_ADMISSION'
    assert independent['reviewer'] == 'q18_review_luna' and independent['root'] == 'root'
    expected_sources = {'python/q18_on_crash_recovery.py', 'tests/test_q18_on_crash_recovery.py',
        'python/controller.py', 'python/expected_failure_accounting.py',
        'python/expected_fault_accounting.py', 'python/campaign.py', 'config/campaign.json'}
    assert len(independent['source_refs']) == len(expected_sources)
    assert {ref['path'] for ref in independent['source_refs']} == expected_sources
    for ref in independent['source_refs']:
        assert actions.digest(ROOT / ref['path']) == ref['sha256']
    paths = {'config': 'config/campaign.json', 'freeze': 'evidence/source/freeze.json',
             'controller': 'python/controller.py', 'module': 'python/q18_on_crash_recovery.py',
             'build': 'evidence/build/manifest.json', 'deployment': 'evidence/gates/deploy.json'}
    review = {'status': 'REVIEWED_EXACT_SETTLED_EXTENSION_CRASH',
        'attempt_id': recovery.ATTEMPT, 'cell_id': recovery.CELL,
        'approval_sha256': recovery.APPROVAL_SHA, 'proposal_sha256': recovery.PROPOSAL_SHA,
        'automatic_future_recovery': False, 'budget_refunded': False,
        'trace_promoted': False, 'cell_declared_infeasible': False,
        'reviewers': ['root', 'q18_review_luna'], 'independent_source_review_passed': True,
        'reviewed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'rationale': 'Exact owner-approved settled extension crash preserved and independently source-reviewed; original attempt remains excluded and charged. Normal gated new capture only; later failures require fresh review.',
        'active_identities': {k: actions.digest(ROOT / p) for k, p in paths.items()}}
    path = ROOT / recovery.REVIEW_PATH
    assert not path.exists() and not path.is_symlink()
    actions.atomic_create_json(path, review)
    assert recovery.reviewed_crash(ROOT, config, 'overhead', outcomes[0], records)
    assert controller.reviewed_recorder_capacity_loss(ROOT, config, 'overhead', outcomes[0], records)
    assert actions.digest(ledger) == before
    return {'status': 'EXACT_APPROVED_SETTLED_FAILURE_REVIEW_ACTIVATED_NO_QUERY',
            'artifact_paths': [path], 'ledger_sha256_unchanged': before,
            'query_invoked': False, 'caps_changed': False, 'charges_refunded': False,
            'trace_promoted': False, 'automatic_future_recovery': False}


if __name__ == '__main__':
    with actions.campaign_lock(ROOT):
        receipt = actions.run_action(ROOT, 'activate-exact-q18-on-recovery', sys.argv, body,
            inputs=[Path(__file__), CASE / 'owner-approval-20261113.json',
                    CASE / 'proposed-recovery.json', CASE / 'independent-implementation-review-v2.json'],
            why='Activate only the preserved owner-approved settled crash after current source/build/deployment/readiness admission; no query invocation.')
        print(json.dumps({'action_id': receipt['action_id'], 'status': receipt['status'], 'result': receipt['result']}, default=str))
