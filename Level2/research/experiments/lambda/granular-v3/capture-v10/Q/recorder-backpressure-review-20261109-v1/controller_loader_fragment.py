def reviewed_recorder_capacity_loss(root, config, block, outcome, records):
    """Acknowledge one preserved, settled loss; never changes cohort or budgets."""
    root = Path(root).resolve()
    if block == 'reserve':
        return False
    aid = outcome.get('attempt_id')
    if not isinstance(aid, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,127}', aid):
        raise ValueError('RECORDER_REVIEW_ATTEMPT_ID')
    rel = f'evidence/reviews/recorder-capacity-loss/{aid}.json'
    path = root / rel
    if not path.exists() and not path.is_symlink():
        return False
    def read_raw(relative, cap=32 * 1024 * 1024):
        if not isinstance(relative, str) or Path(relative).is_absolute() or '..' in Path(relative).parts:
            raise ValueError('RECORDER_REVIEW_PATH')
        candidate = contained(root, relative)
        if not candidate.is_file() or candidate.stat().st_size > cap:
            raise ValueError('RECORDER_REVIEW_FILE_CAP')
        raw = candidate.read_bytes()
        if len(raw) > cap:
            raise ValueError('RECORDER_REVIEW_FILE_CHANGED')
        return raw
    review = _recorder_review_strict_json(read_raw(rel, 256 * 1024))
    if (type(review.get('schema_version')) is not int or review.get('schema_version') != 1
            or review.get('status') != 'ENGINEERING_REVIEWED_SETTLED_CAPTURE_LOSS'
            or review.get('decision') != 'ALLOW_ONLY_ORDINARY_BUDGETED_NEW_ATTEMPTS'
            or review.get('attempt_id') != aid or review.get('block') != block
            or review.get('cell_id') != outcome.get('cell_id')
            or review.get('campaign_id') != config.get('campaign_id')):
        raise ValueError('RECORDER_REVIEW_IDENTITY')
    for name in ('reviewed_utc', 'rationale'):
        if not isinstance(review.get(name), str) or not review[name].strip() or len(review[name]) > 4096:
            raise ValueError('RECORDER_REVIEW_HUMAN_FIELDS')
    from datetime import datetime
    try:
        reviewed_at = datetime.fromisoformat(review['reviewed_utc'].replace('Z', '+00:00'))
        if reviewed_at.utcoffset() is None:
            raise ValueError('timezone required')
    except (TypeError, ValueError) as error:
        raise ValueError('RECORDER_REVIEW_TIMESTAMP') from error
    reviewers = review.get('reviewed_by')
    if (not isinstance(reviewers, list) or len(reviewers) < 2
            or any(not isinstance(x, str) or not x.strip() or len(x) > 256 for x in reviewers)
            or len(set(reviewers)) != len(reviewers)):
        raise ValueError('RECORDER_REVIEW_REVIEWERS')
    for name in ('trace_promoted', 'budget_refunded', 'caps_changed', 'cell_declared_infeasible', 'automatic_future_recovery'):
        if review.get(name) is not False:
            raise ValueError('RECORDER_REVIEW_PROTECTED_CHANGE')
    expected = {'config_sha256': digest(root / 'config/campaign.json'),
                'source_freeze_sha256': digest(root / 'evidence/source/freeze.json'),
                'controller_sha256': digest(Path(__file__))}
    if any(review.get(key) != value for key, value in expected.items()):
        raise ValueError('RECORDER_REVIEW_ACTIVE_SOURCE_OR_CONFIG')
    frozen_config = _recorder_review_strict_json(read_raw('config/campaign.json'))
    wait = frozen_config.get('telemetry_resource_contract', {}).get('recorder', {}).get('producer_wait_ms')
    if type(wait) is not int or wait != 100 or frozen_config.get('campaign_id') != config.get('campaign_id'):
        raise ValueError('RECORDER_REVIEW_FROZEN_WAIT')
    raw_evidence = {}
    pairs = {'DISPATCH': [], 'OUTCOME': []}
    pair_order = []
    with ledger_path(root, block).open('rb') as stream:
        while raw := stream.readline(32 * 1024 * 1024 + 1):
            if len(raw) > 32 * 1024 * 1024 or not raw.endswith(b'\n'):
                raise ValueError('RECORDER_REVIEW_LEDGER_RECORD')
            row = _recorder_review_strict_json(raw)
            if row.get('attempt_id') == aid and row.get('record_type') in pairs:
                pairs[row['record_type']].append((row, raw[:-1]))
                pair_order.append(row['record_type'])
    if any(len(value) != 1 for value in pairs.values()):
        raise ValueError('RECORDER_REVIEW_UNIQUE_SETTLED_PAIR')
    if pair_order != ['DISPATCH', 'OUTCOME']:
        raise ValueError('RECORDER_REVIEW_SETTLEMENT_ORDER')
    dispatch, raw_evidence['dispatch'] = pairs['DISPATCH'][0]
    recorded, raw_evidence['outcome'] = pairs['OUTCOME'][0]
    if _recorder_review_digest(recorded) != _recorder_review_digest(outcome):
        raise ValueError('RECORDER_REVIEW_OUTCOME_CHANGED')
    refs = review.get('evidence_refs')
    if not isinstance(refs, dict) or set(refs) != {'request', 'artifact_index', 'helper', 'auditor', 'preservation'}:
        raise ValueError('RECORDER_REVIEW_REFERENCE_SET')
    base = str(Path(outcome['artifact_index_path']).parent)
    fixed = {'request': base + '/request.json', 'artifact_index': outcome['artifact_index_path'],
             'helper': base + '/helper-capture-join.json', 'auditor': base + '/trace-auditor-receipt.json'}
    docs = {}
    for name, ref in refs.items():
        if not isinstance(ref, dict) or set(ref) != {'path', 'bytes', 'sha256'}:
            raise ValueError('RECORDER_REVIEW_REFERENCE_SHAPE')
        if name in fixed and ref['path'] != fixed[name]:
            raise ValueError('RECORDER_REVIEW_REFERENCE_PATH')
        raw = read_raw(ref['path'])
        if type(ref['bytes']) is not int or ref['bytes'] != len(raw) or hashlib.sha256(raw).hexdigest() != ref['sha256']:
            raise ValueError('RECORDER_REVIEW_REFERENCE_HASH')
        raw_evidence[name] = raw
        docs[name] = _recorder_review_strict_json(raw)
    if (dispatch.get('request_path') != fixed['request']
            or dispatch.get('request_sha256') != hashlib.sha256(raw_evidence['request']).hexdigest()):
        raise ValueError('RECORDER_REVIEW_DISPATCH_REQUEST_BINDING')
    if docs['request']['expected_identities']['config'] != expected['config_sha256']:
        raise ValueError('RECORDER_REVIEW_REQUEST_CONFIG')
    assessment = _recorder_review_assess(dispatch, recorded, docs['request'], docs['artifact_index'],
        docs['helper'], docs['auditor'], docs['preservation'], raw_evidence)
    if review.get('raw_evidence_sha256') != assessment['raw_evidence_sha256']:
        raise ValueError('RECORDER_REVIEW_RAW_EVIDENCE_HASHES')
    if (docs['preservation'].get('query_invoked') is not False
            or docs['preservation'].get('test_fixture_only') is not None):
        raise ValueError('RECORDER_REVIEW_PRESERVATION_PROVENANCE')
    return True
