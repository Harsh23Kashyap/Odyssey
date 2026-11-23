"""Renew only nine independently re-audited source bindings; no new exception."""
import datetime
import json
import os
from pathlib import Path
import sys
import tempfile
ROOT = Path(__file__).resolve().parents[2]
CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'python'))
import actions
import campaign
import controller
from q18_crash_recovery import require
from archive import verify_sources
from q18_unavailable import approved_unavailable, CELL
IDS = {'2f495869-014d-4cc3-a224-35f142190820', '371dc6b5-19c4-4c92-8faa-67af30e9380f', '4bef18e4-c007-484a-85ad-da8efa6cdf27', '56763f9a-7f06-4fa0-9e16-c5f38a8214cc', '82ed40f0-973b-492b-9bd8-3c779b803a6a', '8bb88a27-e892-4867-bedc-722d0058fcfa', 'b7d90a34-dc12-4f59-b6ac-3fce136453ad', 'fcad928b-9cfb-41ca-ad0b-42a646d647f5', '64997002-9107-4576-b0a8-19e7821f6c17'}

def body(directory):
    report = json.loads((CASE / 'existing-review-continuity-root-audit-v1.json').read_bytes())
    require(report['status'] == 'ROOT_FACTUAL_CONTINUITY_REVIEW_PASS', 'Existing binding guard line 28')
    require(report['reviewer'] == 'root', 'Existing binding guard line 29')
    require(report['controller_sha256'] == actions.digest(ROOT / 'python/controller.py'), 'Existing binding guard line 30')
    require(report['source_freeze_sha256'] == actions.digest(ROOT / 'evidence/source/freeze.json'), 'Existing binding guard line 31')
    ids = set(report['attempt_ids'])
    require(ids == IDS, 'Existing binding guard line 33')
    for gate in ('freeze-source', 'build', 'deploy', 'readiness'):
        campaign.require_gate(ROOT, gate)
    verify_sources(ROOT)
    config = campaign.configuration(ROOT)
    ledger = ROOT / 'evidence/raw/overhead.jsonl'
    before = actions.digest(ledger)
    require(before == report['ledger_sha256'], 'Existing binding guard line 40')
    require(ledger.stat().st_size == report['ledger_bytes'], 'Existing binding guard line 41')
    records = controller.read_records(ledger)
    unavailable = approved_unavailable(ROOT, config, 'overhead', records)
    require(set(unavailable) == {CELL, 'Q18-sf10-m1769-n2-on', 'Q18-sf10-m1769-n1-off'} and unavailable[CELL]['charged_attempts'] == 6 and (unavailable['Q18-sf10-m1769-n2-on']['charged_attempts'] == 3) and (unavailable['Q18-sf10-m1769-n1-off']['charged_attempts'] == 3), 'Existing binding guard line 44')
    identities = {'config_sha256': actions.digest(ROOT / 'config/campaign.json'), 'source_freeze_sha256': actions.digest(ROOT / 'evidence/source/freeze.json'), 'controller_sha256': actions.digest(ROOT / 'python/controller.py')}
    allowed = set(identities) | {'reviewed_utc', 'reviewed_by'}
    candidates, preimages, outcomes = ({}, {}, {})
    stamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
    for aid in sorted(ids):
        path = ROOT / f'evidence/reviews/recorder-capacity-loss/{aid}.json'
        preimages[aid] = path.read_bytes()
        require(actions.digest(path) == report['review_sha256s'][aid], 'Existing binding guard line 54')
        old = json.loads(preimages[aid])
        candidates[aid] = {**old, **identities, 'reviewed_utc': stamp, 'reviewed_by': old['reviewed_by']}
        require(all((candidates[aid][key] == value for key, value in old.items() if key not in allowed)), 'Existing binding guard line 58')
        pairs = [row for row in records if row.get('attempt_id') == aid]
        require([row['record_type'] for row in pairs] == ['DISPATCH', 'OUTCOME'], 'Existing binding guard line 60')
        outcomes[aid] = pairs[1]
        actions.atomic_create(directory / ('prior-' + aid + '.json'), preimages[aid])
    with tempfile.TemporaryDirectory(prefix='existing-review-rebind-') as temporary:
        mirror = Path(temporary).resolve()

        def link(relative):
            relative = Path(relative)
            require(not relative.is_absolute() and '..' not in relative.parts, 'Existing binding guard line 67')
            require(not any(('reserve' in part.lower() or 'sealed' in part.lower() for part in relative.parts)), 'Existing binding guard line 68')
            source, target = (ROOT / relative, mirror / relative)
            require(source.resolve() == source and source.is_file(), 'Existing binding guard line 70')
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                os.link(source, target)
        for relative in ('config/campaign.json', 'evidence/source/freeze.json', 'evidence/raw/overhead.jsonl'):
            link(relative)
        for aid, review in candidates.items():
            for ref in review['evidence_refs'].values():
                link(ref['path'])
            actions.atomic_create_json(mirror / f'evidence/reviews/recorder-capacity-loss/{aid}.json', review)
            require(controller.reviewed_recorder_capacity_loss(mirror, config, 'overhead', outcomes[aid], records), 'Existing binding guard line 80')
    require(actions.digest(ledger) == before, 'Existing binding guard line 81')
    outputs = []
    for aid, review in candidates.items():
        path = ROOT / f'evidence/reviews/recorder-capacity-loss/{aid}.json'
        require(path.read_bytes() == preimages[aid], 'Existing binding guard line 85')
        actions.supersede_json(path, review, CASE / 'prior-review-binding-history-v1')
        require(controller.reviewed_recorder_capacity_loss(ROOT, config, 'overhead', outcomes[aid], records), 'Existing binding guard line 87')
        outputs.append(path)
    require(actions.digest(ledger) == before, 'Existing binding guard line 89')
    return {'status': 'NINE_EXISTING_SOURCE_BINDINGS_RENEWED_NO_NEW_RECOVERY', 'artifact_paths': outputs, 'ledger_sha256_unchanged': before, 'query_invoked': False, 'new_exceptions': False, 'charges_refunded': False, 'campaign_admission': False}
if __name__ == '__main__':
    with actions.campaign_lock(ROOT):
        receipt = actions.run_action(ROOT, 'rebind-existing-reviewed-losses', sys.argv, body, inputs=[Path(__file__), CASE / 'existing-review-continuity-root-audit-v1.json', ROOT / 'python/controller.py', ROOT / 'evidence/source/freeze.json', ROOT / 'evidence/build/manifest.json', ROOT / 'evidence/gates/deploy.json'], why='Renew only independently re-audited source bindings; preserve all evidence, outcomes, charges and protected flags.')
        print(json.dumps({'action_id': receipt['action_id'], 'status': receipt['status'], 'result': receipt['result']}, default=str))
