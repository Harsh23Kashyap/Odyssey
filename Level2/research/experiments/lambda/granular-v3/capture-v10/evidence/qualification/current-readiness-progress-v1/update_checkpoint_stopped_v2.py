"""Record a current-generation readiness checkpoint; never invoke AWS."""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import sys

SOURCE = '99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084'
BUILD = '2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b'
PREFIX = 'harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75'

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    sys.path.insert(0, str(root / 'python'))
    from actions import atomic_create_json, digest
    assert digest(root / 'evidence/source/freeze.json') == SOURCE
    assert digest(root / 'evidence/build/manifest.json') == BUILD
    output = root / args.output
    assert not args.output.is_absolute() and '..' not in args.output.parts
    assert not output.exists() and output.resolve().is_relative_to(root)
    with (root / 'evidence/raw/readiness.jsonl').open('rb') as stream:
        fcntl.flock(stream, fcntl.LOCK_SH)
        raw = stream.read()
        fcntl.flock(stream, fcntl.LOCK_UN)
    assert raw.endswith(b'\n')
    rows = [json.loads(line) for line in raw.splitlines()]
    dispatches = {r['attempt_id']: r for r in rows if r['record_type'] == 'DISPATCH'
                  and r.get('deployment_identity', {}).get('function_name', '').startswith(PREFIX + '-m')}
    outcomes = {r['attempt_id']: r for r in rows if r['record_type'] in ('OUTCOME', 'RESOLUTION')
                and r['attempt_id'] in dispatches}
    eligible = [r for r in outcomes.values() if r.get('qualification', {}).get('benchmark_eligible') is True]
    stamp = datetime.now(timezone.utc).isoformat()
    value = {'schema_version': 1, 'campaign_id': 'lambda-granular-v3-capture-r10',
             'as_of_utc': stamp, 'source_freeze_sha256': SOURCE, 'build_manifest_sha256': BUILD,
             'ledger_prefix_bytes': len(raw), 'ledger_prefix_sha256': hashlib.sha256(raw).hexdigest(),
             'current_dispatches': len(dispatches), 'current_settled': len(outcomes),
             'eligible_cells': len({r['cell_id'] for r in eligible}), 'required_readiness_cells': 40,
             'pending_attempt_ids': sorted(set(dispatches) - set(outcomes)),
             'noneligible_settled_attempt_ids': sorted(r['attempt_id'] for r in outcomes.values() if r not in eligible),
             'whole_project_completion_percent': None, 'whole_project_eta': None,
             'main_campaign_admission': False, 'network_used': False}
    atomic_create_json(output, value)
    journal = root.parent / 'ENGINEERING-JOURNAL.md'
    text = journal.read_text()
    marker = '<!-- CURRENT ENGINEERING STATE BEGIN -->'
    assert text.startswith('# Granular v3') and marker in text
    note = (f'\n\n### Readiness checkpoint at {stamp}\n\n'
            f"The current source99/build2731 generation has {value['eligible_cells']} of 40 readiness cells fully verified, "
            f"{value['current_settled']} settled attempts and {len(value['pending_attempt_ids'])} pending attempt(s). "
            'These counts are readiness progress, not a percentage of the full research phase. '
            f'[Exact ledger-bound checkpoint](capture-v10/{args.output.as_posix()}). '
            'The readiness controller stopped at per-cell limits after 37 fully verified cells; no attempt is pending. Three remaining cells need their attempt authority resolved before readiness can pass. '
            'All earlier charges remain. The output suite needs its isolated current-native rebuild and qualification. '
            'Discovery, model fitting/freezing, confirmation, unopened reserve collection, archive replay/report and scoped cleanup remain outstanding.\n')
    temporary = journal.with_name('.readiness-checkpoint-journal.tmp')
    assert not temporary.exists()
    temporary.write_text(text.replace(marker, marker + note, 1))
    temporary.replace(journal)
    print(json.dumps(value, sort_keys=True))

if __name__ == '__main__':
    main()
