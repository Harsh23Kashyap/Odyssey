"""Revalidate the completed overhead sweep without invoking a worker or auditor."""
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
import actions
import campaign
import controller
import recovery_activation
from archive import verify_sources
from q18_crash_recovery import require
from q18_unavailable import approved_unavailable

HISTORICAL = {'path': 'evidence/actions/1f15d9c9bce04f3d80c7ab293ffdc465/terminal.json',
              'sha256': '123e8c25d2436808ff7e9ad1f19f56810eaaac15f4f8886907dad913add3befe'}
LEDGER_SHA = 'bf3564756fb57fed5020d766cc56ccbacb731744a0665bd6112cab2e5366c6d7'


def verify():
    for name in recovery_activation.GATES:
        campaign.require_gate(ROOT, name)
    campaign.require_verified_sources(ROOT)
    verify_sources(ROOT)
    config = campaign.configuration(ROOT)
    recovery_activation.require_activation(ROOT, config, 'overhead')
    require(actions.digest(ROOT / 'python/controller.py') ==
            'd507ebda2f418adbd60b4a9ea00d1f6bbc623f28dde6efc9ce908c0f7937b636',
            'historical measurement controller changed')
    require(actions.digest(ROOT / HISTORICAL['path']) == HISTORICAL['sha256'],
            'historical successful receipt changed')
    old = json.loads((ROOT / HISTORICAL['path']).read_bytes())
    require(old['status'] == 'SUCCEEDED' and not old.get('sealed_receipt') and
            old['result']['state'] == 'CAPTURE_COMPLETE' and
            old['result']['new_attempts'] >= 0, 'historical capture was not successful')
    gate = json.loads(campaign.gate_path(ROOT, 'overhead').read_bytes())
    if gate['receipt_path'] != HISTORICAL['path']:
        prior_path = ROOT / gate['receipt_path']
        require(actions.digest(prior_path) == gate['receipt_sha256'] and
                json.loads(prior_path.read_bytes())['result']['historical_receipt_ref'] == HISTORICAL,
                'overhead gate no longer preserves the original successful receipt')
    else:
        require(gate['receipt_sha256'] == HISTORICAL['sha256'], 'historical gate changed')
    require(gate['config_sha256'] == actions.digest(ROOT / 'config/campaign.json'),
            'historical configuration changed')
    binding = controller.block_ledger_binding(ROOT, config, 'overhead')
    ledger = ROOT / binding['ledger_path']
    require(binding['ledger_sha256'] == LEDGER_SHA and binding['terminal_full_block'] is True,
            'completed ledger changed or no longer terminal')
    require(old['outputs'] == [{'path': binding['ledger_path'], 'bytes': ledger.stat().st_size,
                               'sha256': LEDGER_SHA}], 'historical ledger output changed')
    records = controller.read_records(ledger)
    controller.require_no_unresolved_query_dispatches(ROOT, config)
    order = json.loads((ROOT / binding['order_path']).read_bytes())
    cohort = controller.deployment_generation_cohort(ROOT, config, 'overhead', order, records,
                                                    require_restart_review=True)
    unavailable = approved_unavailable(ROOT, config, 'overhead', records)
    states = controller.cell_terminal_states(config['blocks']['overhead'], order, records,
        cohort['current_attempt_ids'], unavailable_controls=unavailable)
    counts = dict(Counter(row['terminal_status'] for row in states.values()))
    require(len(states) == 320 and counts == {'COMPLETE': 316,
        'REVIEWED_CAPTURE_UNAVAILABLE': 3, 'CAP_EXHAUSTED': 1}, 'terminal state coverage changed')
    exhausted = {cid: row['feasibility_status'] for cid, row in states.items()
                 if row['terminal_status'] == 'CAP_EXHAUSTED'}
    require(exhausted == {'Q18-sf10-m1769-n1-on': 'CONFIRMED_INFEASIBLE_IN_CAPTURE'},
            'exhausted-cell evidence changed')
    require(old['result']['completed_cells'] == 316 and old['result']['exhausted_cells'] == 1 and
            old['result']['reviewed_unavailable_controls'] == unavailable and
            old['result']['original_full_matched_comparison_satisfied'] is False,
            'historical result or approved limitations changed')
    require(actions.digest(ledger) == LEDGER_SHA, 'ledger changed during revalidation')
    return {**old['result'], 'new_attempts': 0, 'query_invoked': False,
            'new_permission': False, 'historical_receipt_ref': HISTORICAL,
            'ledger_binding': binding, 'revalidated_terminal_counts': counts,
            'exhausted_cell_feasibility': exhausted, 'artifact_paths': [ledger]}


if __name__ == '__main__':
    if sys.argv[1:] == ['--apply']:
        with actions.campaign_lock(ROOT):
            proof = verify()
            receipt = actions.run_action(ROOT, 'overhead', sys.argv, lambda directory: proof,
                inputs=[Path(__file__), ROOT / HISTORICAL['path'], ROOT / 'config/campaign.json',
                        ROOT / 'python/controller.py', ROOT / 'evidence/source/freeze.json',
                        ROOT / 'evidence/build/manifest.json', ROOT / proof['ledger_binding']['ledger_path'],
                        ROOT / proof['ledger_binding']['order_path']],
                why='Revalidate the exact completed overhead ledger under the qualified controller successor; no query, auditor invocation, cap change or new exception.')
            campaign.mark_gate(ROOT, 'overhead', receipt)
            campaign.require_gate(ROOT, 'overhead')
            print(json.dumps({'status': 'REFRESHED', 'action_id': receipt['action_id']}))
    elif not sys.argv[1:]:
        proof = verify()
        print(json.dumps({'status': 'VERIFIED_WITHOUT_GATE_WRITES',
                          'counts': proof['revalidated_terminal_counts'],
                          'ledger_sha256': proof['ledger_binding']['ledger_sha256']}))
    else:
        raise SystemExit('Use no arguments for verification or --apply after verification.')
