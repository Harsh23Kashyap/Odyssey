"""Renew only the original a92 receipt binding; later failures remain blocking."""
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

AUDIT_SHA = 'fa29fc2d91d4d88153510d17047310c4f593b11f9a9398556120d8a27311295d'


def body(directory):
    audit_path = CASE / 'independent-original-recovery-rebind-audit.json'
    assert actions.digest(audit_path) == AUDIT_SHA
    audit = json.loads(audit_path.read_bytes())
    assert audit['status'] == 'INDEPENDENT_ORIGINAL_RECOVERY_CONTINUITY_PASS'
    assert audit['reviewer'] == 'q18_review_luna'
    assert audit['controller_sha256'] == actions.digest(ROOT / 'python/controller.py')
    assert audit['recovery_module_sha256'] == actions.digest(ROOT / 'python/q18_on_crash_recovery.py')
    assert audit['original_validation_functions_ast_unchanged'] is True
    assert audit['new_failures_acknowledged'] is False
    for gate in ('verify-local', 'freeze-source', 'build', 'deploy', 'readiness'):
        campaign.require_gate(ROOT, gate)
    verify_sources(ROOT)
    campaign.require_verified_sources(ROOT)
    config = campaign.configuration(ROOT)
    controller.require_no_unresolved_query_dispatches(ROOT, config)
    stop = controller.stop_requested(ROOT, config)
    assert stop is not None
    ledger = ROOT / 'evidence/raw/overhead.jsonl'
    before = actions.digest(ledger)
    records = controller.read_records(ledger)
    originals = [row for row in records if row.get('record_type') == 'OUTCOME'
                 and row.get('attempt_id') == recovery.ATTEMPT]
    assert len(originals) == 1
    assert recovery.preserved_failure(ROOT, config, 'overhead', originals[0], records)
    blocker = recovery.subsequent_failure(records, 'overhead', config['campaign_id'])
    assert blocker['attempt_id'] == 'ee118de1-7c3c-441d-b046-e859423f9dcb'
    path = ROOT / recovery.REVIEW_PATH
    assert actions.digest(path) == audit['original_receipt_sha256']
    old_raw = path.read_bytes()
    old = json.loads(old_raw)
    assert old['attempt_id'] == recovery.ATTEMPT and old['cell_id'] == recovery.CELL
    assert old['approval_sha256'] == recovery.APPROVAL_SHA
    assert old['proposal_sha256'] == recovery.PROPOSAL_SHA
    for field in ('automatic_future_recovery', 'budget_refunded', 'trace_promoted', 'cell_declared_infeasible'):
        assert old[field] is False
    paths = {'config': 'config/campaign.json', 'freeze': 'evidence/source/freeze.json',
             'controller': 'python/controller.py', 'module': 'python/q18_on_crash_recovery.py',
             'build': 'evidence/build/manifest.json', 'deployment': 'evidence/gates/deploy.json'}
    review = {**old, 'active_identities': {k: actions.digest(ROOT / p) for k, p in paths.items()},
        'reviewed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'rationale': 'Renew only original owner-approved a92 acknowledgement after the verified guard correction. Later ee118 and 9ec failures remain unreviewed and blocking; durable stop stays in force.'}
    assert all(review[k] == v for k, v in old.items()
               if k not in {'active_identities', 'reviewed_utc', 'rationale'})
    actions.atomic_create(directory / 'prior-original-review.json', old_raw)
    actions.supersede_json(path, review, CASE / 'prior-original-review-history')
    assert recovery.reviewed_crash(ROOT, config, 'overhead', originals[0], records)
    assert recovery.subsequent_failure(records, 'overhead', config['campaign_id']) == blocker
    assert actions.digest(ledger) == before
    assert controller.stop_requested(ROOT, config) == stop
    return {'status': 'ORIGINAL_A92_BINDING_RENEWED_LATER_FAILURES_STILL_BLOCKING',
            'artifact_paths': [path, directory / 'prior-original-review.json'],
            'ledger_sha256_unchanged': before, 'blocking_failure': blocker,
            'new_recovery_authorized': False, 'query_invoked': False, 'caps_changed': False}


if __name__ == '__main__':
    with actions.campaign_lock(ROOT):
        receipt = actions.run_action(ROOT, 'renew-original-a92-binding-only', sys.argv, body,
            inputs=[Path(__file__), CASE / 'independent-original-recovery-rebind-audit.json',
                    ROOT / recovery.REVIEW_PATH],
            why='Renew original exact recovery source bindings only; later failures and durable stop continue blocking all capture.')
        print(json.dumps({'action_id': receipt['action_id'], 'status': receipt['status'], 'result': receipt['result']}, default=str))
