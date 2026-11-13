"""Inert candidate for exact post-recovery failure detection; never dispatches."""
ATTEMPT = 'a92bb782-a2c7-4229-89d2-12c6d855ad03'
CELL = 'Q18-sf10-m1769-n2-on'
CAMPAIGN = 'lambda-granular-v3-capture-r10'


def subsequent_failure(records, block, campaign_id):
    if block != 'overhead' or campaign_id != CAMPAIGN:
        return None
    anchor_seen = False
    for row in records:
        if (row.get('record_type') != 'OUTCOME' or row.get('block') != block
                or row.get('cell_id') != CELL):
            continue
        if row.get('attempt_id') == ATTEMPT:
            if anchor_seen:
                raise ValueError('DUPLICATE_EXACT_RECOVERY_ANCHOR')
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
