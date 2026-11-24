"""Renew unchanged owner-decision source bindings after the completed overhead sweep."""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'python'))
import actions
import campaign
import controller
import recovery_activation
from archive import verify_sources
from q18_crash_recovery import require
from q18_unavailable import approved_unavailable

LEDGER_SHA = 'bf3564756fb57fed5020d766cc56ccbacb731744a0665bd6112cab2e5366c6d7'


def body(directory):
    for name in recovery_activation.GATES:
        campaign.require_gate(ROOT, name)
    campaign.require_verified_sources(ROOT)
    verify_sources(ROOT)
    config = campaign.configuration(ROOT)
    ledger = ROOT / 'evidence/raw/overhead.jsonl'
    require(actions.digest(ledger) == LEDGER_SHA, 'completed overhead ledger changed')
    records = controller.read_records(ledger)
    controller.require_no_unresolved_query_dispatches(ROOT, config)
    cell = 'Q6-sf10-m3072-n2-off'
    selected = [r for r in records if r.get('cell_id') == cell]
    state = controller.CellState(config['blocks']['overhead'], selected, cell_id=cell)
    require(state.complete and state.retained == 3 and not state.pending and
            state.definition['cap'] == 16 and len(state.dispatches) <= 16,
            'approved Q6 completion/cap evidence changed')
    unavailable = approved_unavailable(ROOT, config, 'overhead', records)
    require(unavailable['Q18-sf10-m1769-n1-off']['charged_attempts'] == 3,
            'exact N1 disposition changed')
    require(config['attempt_ceiling'] == 15584, 'global ceiling changed')
    identities = recovery_activation.identities(ROOT)
    outputs = []
    for kind in ('q6', 'n1'):
        path = ROOT / 'evidence/reviews' / ('recovery-' + kind + '-activation.json')
        old = json.loads(path.read_bytes())
        require(old.get('status') == 'EXACT_OWNER_DECISION_ACTIVATED_NO_QUERY' and
                old.get('kind') == kind and old.get('campaign_id') == config['campaign_id'] and
                old.get('owner_approval_sha256') == recovery_activation.owner_identity(ROOT, kind) and
                old.get('query_invoked') is False, 'prior exact activation changed')
        actions.atomic_create(directory / path.name, path.read_bytes())
        value = {**old, 'active_identities': identities,
                 'successor_binding_evidence': {'completed_overhead_ledger_sha256': LEDGER_SHA,
                     'q6_retained': 3, 'q6_charges': len(state.dispatches), 'q6_cap': 16,
                     'n1_unavailable_charges': 3, 'no_new_owner_permission': True}}
        require(all(value[key] == item for key, item in old.items() if key != 'active_identities'),
                'prior owner decision or stopped-prefix evidence changed')
        actions.supersede_json(path, value, CASE / 'prior-activation-binding-history-v1')
        outputs.append(path)
    require(actions.digest(ledger) == LEDGER_SHA, 'ledger changed during binding renewal')
    recovery_activation.require_activation(ROOT, config, 'overhead')
    return {'status': 'UNCHANGED_OWNER_ACTIVATION_BINDINGS_RENEWED_AFTER_COMPLETED_SWEEP',
            'artifact_paths': outputs, 'query_invoked': False, 'new_permission': False,
            'ledger_sha256': LEDGER_SHA}


if __name__ == '__main__':
    with actions.campaign_lock(ROOT):
        receipt = actions.run_action(ROOT, 'renew-completed-owner-activation-bindings', sys.argv, body,
            inputs=[Path(__file__), ROOT / 'evidence/source/freeze.json', ROOT / 'evidence/build/manifest.json'],
            why='Renew only source identities of already activated exact owner decisions after a fully qualified controller successor; preserve all original evidence and limits.')
        print(json.dumps({'action_id': receipt['action_id'], 'status': receipt['status'], 'result': receipt['result']}))
