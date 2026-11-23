"""Exact delegated engineering review of one settled failure; no sample creation."""
import hashlib
import json
from datetime import datetime
from pathlib import Path

from q18_crash_recovery import require

ATTEMPT = 'ae34f567-4887-49f7-acce-64c2c620dce4'
CELL = 'Q18-sf10-m1769-n1-off'
CAMPAIGN = 'lambda-granular-v3-capture-r10'
BASE = 'Q/settled-extension-failure-ae34f567-v1/'
BINDING_SHA = '453251b0026840522d130a162809b581c4896751e89b93c54a5b5a96f0816ece'
REVIEW_PATH = 'evidence/reviews/q18-n1-settled-extension-recovery.json'


def checked_path(root, ref):
    """Read only this incident, its archive receipts, and active source identities."""
    root = Path(root).resolve()
    relative = Path(ref['path'])
    active = {'config/campaign.json', 'evidence/source/freeze.json',
              'python/controller.py', 'python/q18_n1_crash_recovery.py',
              'evidence/build/manifest.json', 'evidence/gates/deploy.json'}
    prefixes = (BASE, 'Q/artifact-body-read-transport-v1/',
                'evidence/attempts/overhead/' + CELL + '/' + ATTEMPT + '/')
    require(not relative.is_absolute() and '..' not in relative.parts
            and (relative.as_posix() in active or relative.as_posix().startswith(prefixes))
            and not any(part.casefold().startswith(('reserve', 'sealed'))
                        for part in relative.parts), 'Q18 N1 evidence path outside scope')
    path = root / relative
    require(path.resolve() == path and path.is_file()
            and path.stat().st_size <= 32 * 1024 * 1024, 'Q18 N1 evidence path or size')
    raw = path.read_bytes()
    require(len(raw) <= 32 * 1024 * 1024
            and hashlib.sha256(raw).hexdigest() == ref['sha256'],
            'Q18 N1 evidence hash changed')
    return path


def subsequent_failure(records, block, campaign_id):
    """Require fresh review after any later failure of this same cell."""
    if block != 'overhead' or campaign_id != CAMPAIGN:
        return None
    outcomes = [r for r in records if r.get('record_type') == 'OUTCOME'
                and r.get('block') == block and r.get('cell_id') == CELL]
    require(sum(r.get('attempt_id') == ATTEMPT for r in outcomes) == 1,
            'Q18 N1 recovery requires one settled anchor')
    seen = False
    for row in outcomes:
        if row.get('attempt_id') == ATTEMPT:
            seen = True
            continue
        if not seen:
            continue
        obs = row.get('observation') or {}
        q = row.get('qualification') or {}
        if (obs.get('failure') is not None or obs.get('query_success') is not True
                or q.get('query_correct') is not True
                or q.get('benchmark_eligible') is not True
                or q.get('qualification_errors') != []):
            return {'attempt_id': row.get('attempt_id'), 'cell_id': CELL,
                    'failure_category': (obs.get('failure') or {}).get('category'),
                    'reason': 'EXACT_RECOVERY_SUBSEQUENT_FAILURE_REQUIRES_FRESH_REVIEW'}
    return None


def preserved_failure(root, config, block, outcome, records):
    if block != 'overhead' or outcome.get('attempt_id') != ATTEMPT:
        return False
    root = Path(root).resolve()
    require(config.get('campaign_id') == CAMPAIGN
            and type(config.get('attempt_ceiling')) is int
            and config['attempt_ceiling'] == 15584
            and type(config['blocks']['overhead']['cap']) is int
            and config['blocks']['overhead']['cap'] == 8,
            'Q18 N1 campaign or cap changed')
    binding = json.loads(checked_path(root, {
        'path': BASE + 'recovery-preservation-binding-v1.json',
        'sha256': BINDING_SHA}).read_bytes())
    require(binding['authority'] == 'DELEGATED_ROUTINE_ENGINEERING_NOT_EXACT_OWNER_APPROVAL'
            and binding['attempt_id'] == ATTEMPT and binding['cell_id'] == CELL
            and all(binding[k] is False for k in ('automatic_future_recovery',
                'scientific_coverage_changed', 'caps_changed')), 'Q18 N1 authority changed')
    docs = {key: json.loads(checked_path(root, ref).read_bytes())
            for key, ref in binding['evidence'].items()}
    preservation = docs['local-preservation-v1.json']
    selected = [r for r in records if r.get('attempt_id') == ATTEMPT]
    require(selected == [docs['dispatch-original.json'], docs['outcome-original.json']]
            and len(selected) == 2
            and [r['record_type'] for r in selected] == ['DISPATCH', 'OUTCOME']
            and all(r['block'] == block and r['cell_id'] == CELL for r in selected)
            and outcome == selected[1], 'Q18 N1 settled pair changed')
    ledger = root / 'evidence/raw/overhead.jsonl'
    for ref in preservation['evidence_refs']:
        preserved = checked_path(root, ref).read_bytes()
        if 'ledger_begin_offset' in ref:
            with ledger.open('rb') as stream:
                stream.seek(ref['ledger_begin_offset'])
                require(stream.read(ref['ledger_end_offset'] - ref['ledger_begin_offset'])
                        == preserved, 'Q18 N1 original ledger bytes changed')
        if 'source_path' in ref:
            require(checked_path(root, {'path': ref['source_path'],
                    'sha256': ref['sha256']}).read_bytes() == preserved,
                    'Q18 N1 original artifact changed')
    request = docs['preserved-request.json']
    require(request['attempt_id'] == ATTEMPT and request['cell_id'] == CELL
            and request['trace_enabled'] is False
            and hashlib.sha256(checked_path(root, {
                'path': selected[0]['request_path'],
                'sha256': selected[0]['request_sha256']}).read_bytes()).hexdigest()
                == selected[0]['request_sha256'], 'Q18 N1 request changed')
    require(outcome['cohort'] == 'excluded'
            and outcome['qualification']['benchmark_eligible'] is False
            and outcome['qualification']['failure_identity_complete'] is True
            and outcome['qualification']['platform_join_complete'] is True
            and outcome['observation']['controller_terminal_failure'] is True
            and outcome['observation']['failure']['category'] == 'TELEMETRY_EXTENSION_FAILURE'
            and docs['preserved-invoke-response.bin']['errorType'] == 'Extension.Crash'
            and docs['preserved-invoke-metadata.json']['FunctionError'] == 'Unhandled',
            'Q18 N1 final failure changed')
    require(docs['incident-remote-preservation-v1.json']['status']
                == 'INCIDENT_BUNDLE_FULL_GET_SHA256_VERIFIED'
            and docs['remote-artifact-verification-v1.json']['status']
                == 'DECLARED_ORPHAN_ARTIFACTS_REVERIFIED'
            and len(docs['remote-artifact-verification-v1.json']['artifacts']) == 2
            and docs['ledger-archive']['status']
                == 'IMMUTABLE_LEDGER_SUFFIX_ARCHIVED_AND_FULL_GET_SHA_VERIFIED'
            and docs['ledger-proof']['end_offset'] == preservation['ledger_bytes']
            and docs['ledger-proof']['closed_full_prefix_sha256']
                == preservation['ledger_sha256'], 'Q18 N1 remote preservation changed')
    return True


def reviewed_crash(root, config, block, outcome, records):
    if block != 'overhead' or outcome.get('attempt_id') != ATTEMPT:
        return False
    root = Path(root).resolve()
    path = root / REVIEW_PATH
    if not path.exists() and not path.is_symlink():
        return False
    require(path.resolve() == path and path.is_file()
            and path.stat().st_size <= 256 * 1024, 'Q18 N1 review path or size')
    review = json.loads(path.read_bytes())
    expected = {'status': 'REVIEWED_EXACT_DELEGATED_SETTLED_EXTENSION_CRASH',
                'authority': 'DELEGATED_ROUTINE_ENGINEERING_NOT_EXACT_OWNER_APPROVAL',
                'attempt_id': ATTEMPT, 'cell_id': CELL, 'binding_sha256': BINDING_SHA,
                'automatic_future_recovery': False, 'budget_refunded': False,
                'trace_promoted': False, 'caps_changed': False,
                'scientific_coverage_changed': False, 'cell_declared_infeasible': False}
    require(all(type(review.get(k)) is type(v) and review[k] == v
                for k, v in expected.items()), 'Q18 N1 review scope changed')
    require(review.get('independent_implementation_review_passed') is True
            and isinstance(review.get('reviewed_by'), list)
            and len(set(review['reviewed_by'])) >= 2
            and all(isinstance(x, str) and x.strip() for x in review['reviewed_by'])
            and isinstance(review.get('rationale'), str) and review['rationale'].strip(),
            'Q18 N1 implementation review missing')
    require(datetime.fromisoformat(review['reviewed_utc']).utcoffset() is not None,
            'Q18 N1 review timezone missing')
    paths = {'config': 'config/campaign.json', 'freeze': 'evidence/source/freeze.json',
             'controller': 'python/controller.py', 'module': 'python/q18_n1_crash_recovery.py',
             'build': 'evidence/build/manifest.json', 'deployment': 'evidence/gates/deploy.json'}
    require(set(review.get('active_identities', {})) == set(paths), 'Q18 N1 identity set')
    for key, relative in paths.items():
        checked_path(root, {'path': relative, 'sha256': review['active_identities'][key]})
    return preserved_failure(root, config, block, outcome, records)
