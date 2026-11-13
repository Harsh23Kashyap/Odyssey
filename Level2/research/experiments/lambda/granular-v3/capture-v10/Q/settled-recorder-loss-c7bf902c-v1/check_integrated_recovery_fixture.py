"""Validate the integrated recovery branch without issuing a production review."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
import q18_crash_recovery as recovery
import controller


def run():
    checked = []
    with tempfile.TemporaryDirectory(prefix='q18-integrated-recovery-') as directory:
        root = Path(directory).resolve()
        def duplicate(relative):
            source, target = ROOT / relative, root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                if source.stat().st_size > 100_000_000:
                    subprocess.run(['cp', '-c', str(source), str(target)], check=True)
                else:
                    shutil.copyfile(source, target)
        for relative in [recovery.APPROVAL_PATH, recovery.PROPOSAL_PATH]:
            duplicate(relative)
        proposal = json.loads((ROOT / recovery.PROPOSAL_PATH).read_bytes())
        for ref in proposal['evidence'].values():
            duplicate(ref['path'])
        assessment = json.loads((root / proposal['evidence']['assessment']['path']).read_bytes())
        for name in ['ledger', 'terminal_receipt', 'artifact_index']:
            duplicate(assessment[name]['path'])
        ledger = root / assessment['ledger']['path']
        rows = []
        with ledger.open('rb') as stream:
            for raw in stream:
                if recovery.ATTEMPT.encode() in raw:
                    row = json.loads(raw)
                    if row.get('attempt_id') == recovery.ATTEMPT:
                        rows.append(row)
        dispatch, outcome = rows
        duplicate(dispatch['request_path'])
        paths = {'config': 'config/campaign.json', 'freeze': 'evidence/source/freeze.json',
                 'controller': 'python/controller.py', 'build': 'evidence/build/manifest.json',
                 'deployment': 'evidence/gates/deploy.json'}
        for path in paths.values():
            duplicate(path)
        review = {'status': 'REVIEWED_EXACT_SETTLED_EXTENSION_CRASH',
                  'attempt_id': recovery.ATTEMPT, 'cell_id': recovery.CELL,
                  'approval_sha256': recovery.APPROVAL_SHA256,
                  'automatic_future_recovery': False, 'budget_refunded': False,
                  'trace_promoted': False, 'cell_declared_infeasible': False,
                  'active_identities': {k: hashlib.sha256((root / v).read_bytes()).hexdigest()
                                        for k, v in paths.items()}}
        review_path = root / recovery.REVIEW_PATH
        review_path.parent.mkdir(parents=True, exist_ok=True)
        review_path.write_text(json.dumps(review))
        config = json.loads((root / paths['config']).read_bytes())
        def accepts():
            return controller.reviewed_recorder_capacity_loss(root, config, 'overhead', outcome, rows)
        assert accepts() is True
        checked.append('exact original crash accepted with fixture-only review')
        with ledger.open('ab') as stream:
            stream.write(b'{"record_type":"TEST_ONLY_APPEND","attempt_id":"unrelated"}\n')
        assert accepts() is True
        checked.append('later append preserves original prefix acceptance')
        changed = dict(outcome, cohort='retained')
        try:
            recovery.reviewed_crash(root, config, 'overhead', changed)
        except ValueError:
            checked.append('outcome promotion rejected')
        else:
            raise AssertionError('promoted outcome accepted')
        assert recovery.reviewed_crash(root, config, 'overhead', dict(outcome, attempt_id='other')) is False
        checked.append('unrelated crash not acknowledged')
        review['active_identities']['controller'] = '0' * 64
        review_path.write_text(json.dumps(review))
        try:
            accepts()
        except ValueError:
            checked.append('changed source identity rejected')
        else:
            raise AssertionError('changed identity accepted')
        review_path.unlink()
        assert accepts() is False
        checked.append('missing review blocks original crash')
    return {'status': 'INTEGRATED_CRASH_RECOVERY_FIXTURE_PASSED', 'checks': checked,
            'production_review_issued': False, 'dispatch_authorized': False}


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
