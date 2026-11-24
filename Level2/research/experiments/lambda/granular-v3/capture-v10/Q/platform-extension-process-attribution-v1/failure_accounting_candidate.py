"""Inactive exact failure accounting. Never changes platform completeness or gates."""
import hashlib
import json


def canonical_sha(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def account(records, proposal, incomplete_attempt_ids):
    def require(condition, code):
        if not condition:
            raise ValueError('EXACT_FAILURE_ACCOUNTING_' + code)

    pins = proposal['failure_attempts']
    expected = {p['attempt_id']: p for p in pins}
    require(len(expected) == len(pins) == 10, 'PIN_SET')
    require(set(incomplete_attempt_ids) == set(expected), 'MISSING_SET_CHANGED')
    dispatches, outcomes = {}, {}
    for row in records:
        aid = row.get('attempt_id')
        if aid not in expected:
            continue
        target = dispatches if row.get('record_type') == 'DISPATCH' else outcomes
        require(row.get('record_type') in ('DISPATCH', 'OUTCOME'), 'ROW_TYPE')
        require(aid not in target, 'DUPLICATE_ROW')
        target[aid] = row
    require(set(dispatches) == set(outcomes) == set(expected), 'ROW_COVERAGE')
    for aid, pin in expected.items():
        dispatch, outcome = dispatches[aid], outcomes[aid]
        require(canonical_sha(dispatch) == pin['dispatch_canonical_sha256'], 'DISPATCH_CHANGED')
        require(canonical_sha(outcome) == pin['outcome_canonical_sha256'], 'OUTCOME_CHANGED')
        require(outcome.get('block') == 'overhead' and outcome.get('cell_id') == pin['cell_id'], 'SCOPE')
        require(outcome.get('cohort') == 'excluded' and
                outcome.get('qualification', {}).get('benchmark_eligible') is False, 'EXCLUSION')
        obs = outcome['observation']
        require(obs.get('request_id') == pin['request_id'] and
                obs.get('failure', {}).get('category') == pin['failure_category'], 'FAILURE_IDENTITY')
        require(outcome['qualification'].get('failure_identity_complete') is True and
                outcome['qualification'].get('platform_join_complete') is True, 'TERMINAL_EVIDENCE')
    return {'status': 'EXACT_FAILURES_ACCOUNTED_PLATFORM_STILL_INCOMPLETE',
            'accounted_attempt_ids': sorted(expected), 'platform_complete': False,
            'platform_gate_eligible': False, 'gate_written': False,
            'future_exceptions': False, 'measurement_rows_promoted': False}
