"""Resume bounded readiness after exact deployment and charged-history review."""
from pathlib import Path
import datetime
import json
import sys

ROOT = Path.cwd().resolve()
sys.path.insert(0, str(ROOT / 'python'))
from actions import digest, run_action, supersede_json
from campaign import campaign_lock, configuration, launch_preconditions, require_gate
from controller import ledger_path, read_records, stop_requested
from budget_policy import approved_cell_caps


def execute(directory):
    config = configuration(ROOT)
    launch_preconditions(ROOT)
    require_gate(ROOT, 'deploy')
    stop = ROOT / 'evidence/control/stop-request.json'
    prior = ROOT / 'evidence/control/stop-resumed.json'
    history = ROOT / 'evidence/reviews/deployment-generation-restarts/readiness.json'
    qualified = ROOT / 'evidence/qualification/telemetry-allocation-x86.json'
    index = ROOT / 'evidence/deployment/generations/8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f/223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8/index.json'
    assert digest(stop) == '05952a787ddab1725009b7151061d1daa1e18d3c41f631e8cf1cd362d333cb33'
    assert digest(prior) == '54a1cccf4a7111340e5842490bb95cbd0c6bf4c2a8e08ff6609f830bf9b4acaa'
    assert digest(history) == '48558d64ef5d9a4e209786f6ce0a8eaba0e21a8b229c3e6895fc486cae628d42'
    assert digest(qualified) == '85b57466c14e80beb116f90c424342a8d3ea2b43c0af403fe4ca6c594c697d52'
    assert digest(index) == '115868ff5590cc9ac94bcd90aa439bf17c075095fbf3423726ee14a9612b039d'
    rows = read_records(ledger_path(ROOT, 'readiness'))
    dispatches = {r['attempt_id'] for r in rows if r['record_type'] == 'DISPATCH'}
    outcomes = {r['attempt_id'] for r in rows if r['record_type'] in ('OUTCOME', 'RESOLUTION')}
    assert len(rows) == 18 and len(dispatches) == 9 and dispatches == outcomes
    caps = approved_cell_caps(ROOT, config)
    assert caps == {'Q3-sf2-m10240-n1': 6, 'Q6-sf2-m10240-n1': 4, 'Q1-sf5-m10240-n1': 4}
    assert config['attempt_ceiling'] == 15584
    record = {
        'operation': 'RESUME_AFTER_REVIEW', 'campaign_id': config['campaign_id'],
        'stop_request_sha256': digest(stop),
        'source_freeze_sha256': '8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f',
        'build_manifest_sha256': '223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8',
        'deployment_index_sha256': digest(index), 'history_review_sha256': digest(history),
        'local_readiness_receipt_sha256': digest(qualified),
        'approved_cell_cap_overrides': caps,
        'cap_approval_sha256': digest(ROOT / 'python/readiness_cell_cap_amendment.json'),
        'cell_caps_changed': False, 'main_campaign_admitted': False,
        'created_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'reason': 'Resume bounded readiness after all four exact immutable function versions and layer were revalidated, all nine historical dispatches were paired and retained, and the same worker binary passed current local qualification. This resume action itself changes no caps; the separately approved 6/4/4 overrides are already applied. Every prior charge remains; shared readiness 181 and overall 15584 remain unchanged. No main-campaign admission or new runtime test is claimed.'
    }
    supersede_json(prior, record, ROOT / 'evidence/control/history')
    assert stop_requested(ROOT, config) is None
    return {'status': 'BOUNDED_8E9_READINESS_RESUMED_AFTER_REVIEW',
            'invoked': False, 'artifact_paths': [prior]}


if __name__ == '__main__':
    with campaign_lock(ROOT):
        action = run_action(ROOT, 'resume-reviewed-8e9-readiness', sys.argv, execute,
                            inputs=[Path(__file__).resolve()],
                            why='Preserve the original stop and prior f3 acknowledgement; bind resumed readiness to the exact current deployment, qualification, historical charges, and approved cap amendment.')
    print(json.dumps({'action_id': action['action_id'], 'status': action['status']}))
