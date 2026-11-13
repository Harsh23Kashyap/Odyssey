"""One owner-approved settled crash acknowledgement; never creates samples."""

import hashlib
import json
from datetime import datetime
from pathlib import Path

from q18_crash_recovery import checked_path, checked_ledger_prefix, require

ATTEMPT = 'a92bb782-a2c7-4229-89d2-12c6d855ad03'
CELL = 'Q18-sf10-m1769-n2-on'
BASE = 'Q/settled-recorder-loss-a92bb782-v1/'
APPROVAL_SHA = 'd5da5a23ffaccbb87b0c5cc3626084f2e3115981ce2df3fd403100e593c84567'
PROPOSAL_SHA = 'fb5330ad40ea07c23d6c839c36f431e87202add84adb8cc9178b5ccea7764b7e'
REVIEW_PATH = 'evidence/reviews/q18-on-settled-extension-recovery.json'


def subsequent_failure(records, block, campaign_id):
    """Stop after any later failed capture in the exact approved cell.

    The caller must first validate the source-bound original recovery review.
    Missing/duplicate anchors fail closed when this policy is active.
    """
    if block != 'overhead' or campaign_id != 'lambda-granular-v3-capture-r10':
        return None
    outcomes = [r for r in records if r.get('record_type') == 'OUTCOME'
                and r.get('block') == block and r.get('cell_id') == CELL]
    require(sum(r.get('attempt_id') == ATTEMPT for r in outcomes) == 1,
            'Q18 on subsequent-failure policy requires one validated anchor')
    anchor_seen = False
    for row in outcomes:
        if row.get('attempt_id') == ATTEMPT:
            anchor_seen = True
            continue
        if not anchor_seen:
            continue
        observation = row.get('observation') or {}
        qualification = row.get('qualification') or {}
        if (observation.get('failure') is not None
                or observation.get('query_success') is not True
                or qualification.get('query_correct') is not True
                or qualification.get('benchmark_eligible') is not True
                or qualification.get('qualification_errors')):
            return {'attempt_id': row.get('attempt_id'), 'cell_id': CELL,
                    'failure_category': (observation.get('failure') or {}).get('category'),
                    'reason': 'EXACT_RECOVERY_SUBSEQUENT_FAILURE_REQUIRES_FRESH_REVIEW'}
    return None


def preserved_failure(root, config, block, outcome, records):
    """Verify the exact original pair and preservation, without admitting capture."""
    if block != 'overhead' or outcome.get('attempt_id') != ATTEMPT:
        return False
    root = Path(root).resolve()
    approval = json.loads(checked_path(root, {
        'path': BASE + 'owner-approval-20261113.json', 'sha256': APPROVAL_SHA}).read_bytes())
    proposal = json.loads(checked_path(root, {
        'path': BASE + 'proposed-recovery.json', 'sha256': PROPOSAL_SHA}).read_bytes())
    expected = {'status': 'EXPLICIT_OWNER_APPROVAL',
                'decision': 'Approve this exact recovery only',
                'campaign_id': 'lambda-granular-v3-capture-r10',
                'block': block, 'cell_id': CELL, 'attempt_id': ATTEMPT,
                'proposal_sha256': PROPOSAL_SHA, 'cell_cap': 8,
                'overhead_ceiling': 2291, 'global_ceiling': 15584,
                'charges_refunded': False, 'trace_promoted': False,
                'automatic_future_recovery': False,
                'missing_control_comparison_remains_disclosed': True}
    require(all(type(approval.get(k)) is type(v) and approval[k] == v
                for k, v in expected.items()), 'Q18 on approval scope changed')
    require(config.get('campaign_id') == expected['campaign_id']
            and config.get('attempt_ceiling') == 15584
            and config['blocks']['overhead']['cap'] == 8,
            'Q18 on campaign or base cap changed')
    docs = {k: json.loads(checked_path(root, ref).read_bytes())
            for k, ref in proposal['evidence'].items()}
    assessment = docs['assessment.json']
    archive = docs['ledger-archive.json']
    require(archive['status'] == 'FULL_REMOTE_GET_GZIP_SOURCE_SHA256_VERIFIED'
            and archive['source_path'] == 'evidence/raw/overhead.jsonl'
            and assessment['remote_archive_closure_proven'] is True,
            'Q18 on preservation incomplete')
    ledger = checked_ledger_prefix(root, {'path': archive['source_path'],
        'bytes': archive['source_bytes'], 'sha256': archive['source_sha256']})
    selected = []
    hashes = []
    with ledger.open('rb') as stream:
        for raw in stream:
            if ATTEMPT.encode() not in raw:
                continue
            row = json.loads(raw)
            if row.get('attempt_id') == ATTEMPT:
                selected.append(row)
                hashes.append({'record_type': row['record_type'],
                               'sha256': hashlib.sha256(raw).hexdigest()})
    require(hashes == proposal['raw_settled_pair'] == assessment['raw_pair']
            and len(selected) == 2
            and [r['record_type'] for r in selected] == ['DISPATCH', 'OUTCOME']
            and all(r['block'] == block and r['cell_id'] == CELL for r in selected)
            and [r for r in records if r.get('attempt_id') == ATTEMPT] == selected
            and selected[1] == outcome, 'Q18 on settled pair changed')
    dispatch = selected[0]
    request = json.loads(checked_path(root, {'path': dispatch['request_path'],
        'sha256': dispatch['request_sha256']}).read_bytes())
    require(request['attempt_id'] == ATTEMPT and request['trace_enabled'] is True
            and outcome['cohort'] == 'excluded'
            and outcome['qualification']['benchmark_eligible'] is False
            and outcome['observation']['controller_terminal_failure'] is True
            and outcome['observation']['failure']['category'] == 'TELEMETRY_EXTENSION_FAILURE'
            and outcome['observation']['failure']['raw_lambda_payload']['errorType'] == 'Extension.Crash',
            'Q18 on failure changed')
    terminal = docs['terminal']['result']
    require(terminal['state'] == 'PAUSED_RECORDER_FAILURE'
            and terminal['retry_allowed'] is False
            and terminal['recorder_failure']['attempt_id'] == ATTEMPT,
            'Q18 on terminal mismatch')
    require(docs['remote-preservation.json']['objects'] == 114
            and docs['remote-preservation.json']['trace_complete'] is False
            and docs['cloudwatch-verification.json']['request_id'] == outcome['platform']['request_id']
            and docs['cloudwatch-verification.json']['resource_exhaustion_proven'] is False,
            'Q18 on preservation scope mismatch')
    return True


def reviewed_crash(root, config, block, outcome, records):
    if block != 'overhead' or outcome.get('attempt_id') != ATTEMPT:
        return False
    root = Path(root).resolve()
    path = root / REVIEW_PATH
    if not path.exists() and not path.is_symlink():
        return False
    require(path.resolve() == path and path.is_file() and path.stat().st_size <= 256 * 1024,
            'Q18 on review path or size')
    review = json.loads(path.read_bytes())
    expected = {'status': 'REVIEWED_EXACT_SETTLED_EXTENSION_CRASH',
                'attempt_id': ATTEMPT, 'cell_id': CELL, 'approval_sha256': APPROVAL_SHA,
                'proposal_sha256': PROPOSAL_SHA, 'automatic_future_recovery': False,
                'budget_refunded': False, 'trace_promoted': False,
                'cell_declared_infeasible': False}
    require(all(type(review.get(k)) is type(v) and review[k] == v
                for k, v in expected.items()), 'Q18 on review scope mismatch')
    require(review.get('reviewers') == ['root', 'q18_review_luna']
            and review.get('independent_source_review_passed') is True
            and isinstance(review.get('rationale'), str) and bool(review['rationale'].strip())
            and isinstance(review.get('reviewed_utc'), str), 'Q18 on review attribution')
    require(datetime.fromisoformat(review['reviewed_utc']).utcoffset() is not None,
            'Q18 on review time missing timezone')
    paths = {'config': 'config/campaign.json', 'freeze': 'evidence/source/freeze.json',
             'controller': 'python/controller.py', 'module': 'python/q18_on_crash_recovery.py',
             'build': 'evidence/build/manifest.json', 'deployment': 'evidence/gates/deploy.json'}
    require(set(review.get('active_identities', {})) == set(paths), 'Q18 on identity set')
    for key, relative in paths.items():
        checked_path(root, {'path': relative, 'sha256': review['active_identities'][key]})
    return preserved_failure(root, config, block, outcome, records)
