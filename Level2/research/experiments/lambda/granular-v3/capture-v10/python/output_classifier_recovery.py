"""Review one settled classifier rejection without promoting its measurement."""
from pathlib import Path
import hashlib
import json

ATTEMPT = '1124a732-001c-4ba4-a5e6-e31281abfed6'
CELL = 'Wipc-100000-m10240'
CASE = 'Q/output-only-qualification-contract-v1'
REVIEW = 'evidence/reviews/output-classifier-recovery/' + ATTEMPT + '.json'
ERRORS = ['MISSING_PLAN_IDENTITY', 'MISSING_OUTER_STAGE']
PINS = {
    'original-dispatch.jsonl': '05fdeea346de6f79e9d221837853a79a4271a7ac97ac7c32c75f307c12595097',
    'original-outcome.jsonl': '8f8391d5648e9bd3a3823c3519eaeee24b255305a5561299aca92a034d766bc4',
    'preserved-attempt/request.json': '979877867be46a00e219857b78e8ab147f3ab83049da3d80304702b94dd8704b',
    'preserved-attempt/invoke-response.bin': '82eea299ff79f473e351093e997e4737b112ef9a0e8cf6d7e6ca97a592949e86',
    'preserved-attempt/artifact-index.json': '7ca495d773ec69ad0240c50392534bf5251391845f4c573656c3191d27bb322a',
    'preserved-attempt/trace-audit.json': '037b01ee730e6c7a7413199abed93b974f8c191e34c08226146bdf1d31cd60fa',
    'preserved-attempt/application-timing-join.json': 'fe3e94ae3821d938cc0e19c8c269c9f5171b15a06ce123683e8e974857d88848',
}
FLAGS = dict(query_correct=True, trace_complete=True, archive_complete=True,
    collector_s3_capture_complete=True, platform_join_complete=True,
    identity_complete=False, cleanup_success=True, benchmark_eligible=False)


def reviewed_classifier_failure(root, config, block, outcome, records):
    if block != 'auxiliary' or outcome.get('attempt_id') != ATTEMPT:
        return False
    root = Path(root).resolve()
    def read(relative, expected=None):
        path = root / relative
        if path.is_symlink() or not path.resolve().is_relative_to(root) or not path.is_file():
            raise ValueError('OUTPUT_CLASSIFIER_REVIEW_PATH')
        if path.stat().st_size > 32 * 1024 * 1024:
            raise ValueError('OUTPUT_CLASSIFIER_REVIEW_SIZE')
        raw = path.read_bytes()
        if len(raw) > 32 * 1024 * 1024 or (expected and hashlib.sha256(raw).hexdigest() != expected):
            raise ValueError('OUTPUT_CLASSIFIER_REVIEW_HASH')
        return raw
    # REVIEW is the post-build activation; the frozen authorization alone never resumes.
    review_path = root / REVIEW
    if not review_path.exists() and not review_path.is_symlink():
        return False
    from controller import _recorder_review_strict_json
    review = _recorder_review_strict_json(read(REVIEW))
    required = {'schema_version': 1, 'status': 'REVIEWED_SETTLED_OUTPUT_CLASSIFIER_FAILURE',
        'decision': 'ALLOW_ONLY_ORDINARY_BUDGETED_NEW_ATTEMPTS', 'attempt_id': ATTEMPT,
        'cell_id': CELL, 'block': block, 'campaign_id': config['campaign_id'],
        'trace_promoted': False, 'budget_refunded': False, 'caps_changed': False,
        'cell_declared_unavailable': False, 'automatic_future_recovery': False}
    if any(type(review.get(k)) is not type(v) or review.get(k) != v for k,v in required.items()):
        raise ValueError('OUTPUT_CLASSIFIER_REVIEW_SCOPE')
    bindings = {'config_sha256': 'config/campaign.json',
        'source_freeze_sha256': 'evidence/source/freeze.json',
        'build_manifest_sha256': 'evidence/build/manifest.json',
        'controller_sha256': 'python/controller.py',
        'qualification_sha256': 'python/qualification.py',
        'recovery_sha256': 'python/output_classifier_recovery.py'}
    for field,relative in bindings.items():
        if review.get(field) != hashlib.sha256(read(relative)).hexdigest():
            raise ValueError('OUTPUT_CLASSIFIER_REVIEW_ACTIVE_BINDING')
    authorization_rel = 'python/output_classifier_recovery_review.json'
    authorization_raw = read(authorization_rel)
    freeze = _recorder_review_strict_json(read('evidence/source/freeze.json'))
    anchors = [row for row in freeze.get('artifacts', []) if row.get('path') == authorization_rel]
    if len(anchors) != 1 or anchors[0].get('sha256') != hashlib.sha256(authorization_raw).hexdigest():
        raise ValueError('OUTPUT_CLASSIFIER_REVIEW_FROZEN_AUTHORIZATION')
    read(anchors[0]['archived_path'], anchors[0]['sha256'])
    authorization = _recorder_review_strict_json(authorization_raw)
    if (authorization.get('schema_version') != 1
            or authorization.get('attempt_id') != ATTEMPT
            or authorization.get('decision') != 'REVIEWED_EXACT_CLASSIFIER_RECOVERY'
            or authorization.get('source_bindings') != {key:review[key] for key in
                ('config_sha256','controller_sha256','qualification_sha256','recovery_sha256')}
            or authorization.get('independent_reviews') != review.get('independent_reviews')):
        raise ValueError('OUTPUT_CLASSIFIER_REVIEW_AUTHORIZATION_SCOPE')
    reviews = review.get('independent_reviews')
    if not isinstance(reviews, list) or len(reviews) != 2 or {r.get('model') for r in reviews} != {'gpt-5.6-sol','gpt-5.6-terra'} or len({r.get('sha256') for r in reviews}) != 2:
        raise ValueError('OUTPUT_CLASSIFIER_REVIEW_INDEPENDENCE')
    for entry in reviews:
        if entry.get('disposition') != 'FINDINGS_RECONCILED' or not isinstance(entry.get('sha256'), str) or len(entry['sha256']) != 64:
            raise ValueError('OUTPUT_CLASSIFIER_REVIEW_DISPOSITION')
        read(entry['path'], entry['sha256'])
    frozen = _recorder_review_strict_json(read('config/campaign.json'))
    if frozen.get('campaign_id') != config.get('campaign_id'):
        raise ValueError('OUTPUT_CLASSIFIER_REVIEW_CAMPAIGN')
    preserved = {name:read(CASE + '/' + name,sha) for name,sha in PINS.items()}
    expected_pair = [_recorder_review_strict_json(preserved[name]) for name in ('original-dispatch.jsonl','original-outcome.jsonl')]
    pair = [r for r in records if r.get('attempt_id') == ATTEMPT]
    if pair != expected_pair or outcome != expected_pair[1]:
        raise ValueError('OUTPUT_CLASSIFIER_REVIEW_SETTLED_PAIR')
    raw_pair = []
    ledger = root/'evidence/raw/auxiliary.jsonl'
    if ledger.is_symlink() or not ledger.resolve().is_relative_to(root) or not ledger.is_file():
        raise ValueError('OUTPUT_CLASSIFIER_REVIEW_LEDGER_PATH')
    with ledger.open('rb') as stream:
        for raw in stream:
            if len(raw) > 32 * 1024 * 1024 or not raw.endswith(b'\n'):
                raise ValueError('OUTPUT_CLASSIFIER_REVIEW_LEDGER_RECORD')
            row = _recorder_review_strict_json(raw)
            if row.get('attempt_id') == ATTEMPT:
                raw_pair.append(raw)
    if raw_pair != [preserved['original-dispatch.jsonl'],preserved['original-outcome.jsonl']]:
        raise ValueError('OUTPUT_CLASSIFIER_REVIEW_LEDGER_HASH')
    if outcome.get('cell_id') != CELL or outcome.get('record_type') != 'OUTCOME':
        raise ValueError('OUTPUT_CLASSIFIER_REVIEW_OUTCOME')
    qualification = outcome.get('qualification', {})
    if qualification.get('qualification_errors') != ERRORS or any(qualification.get(k) is not v for k,v in FLAGS.items()):
        raise ValueError('OUTPUT_CLASSIFIER_REVIEW_HISTORICAL_FLAGS')
    base = 'evidence/attempts/auxiliary/' + CELL + '/' + ATTEMPT
    for name in ('request.json','invoke-response.bin','artifact-index.json','trace-audit.json','application-timing-join.json'):
        read(base + '/' + name, PINS['preserved-attempt/' + name])
    request = _recorder_review_strict_json(preserved['preserved-attempt/request.json'])
    if hashlib.sha256(read('config/campaign.json')).hexdigest() != request.get('expected_identities', {}).get('config'):
        raise ValueError('OUTPUT_CLASSIFIER_REVIEW_FROZEN_CONFIG')
    if 'output_qualification_contract' in request.get('expected_identities', {}):
        raise ValueError('OUTPUT_CLASSIFIER_REVIEW_HISTORICAL_PROFILE')
    from qualification import qualify
    classified = qualify(request, outcome['observation'], outcome['platform'], True)
    if classified.get('qualification_errors') != ERRORS or classified.get('benchmark_eligible') is not False:
        raise ValueError('OUTPUT_CLASSIFIER_REVIEW_LEGACY_CONTRACT')
    return True
