"""Validate exact late OOM REPORT attribution without changing completeness."""
from datetime import datetime


def validate_late_oom_report(request_id, environments, observations, cloudwatch):
    """Prove a two-process split using exact, deduplicated platform events."""
    def require(condition, label):
        if not condition:
            raise ValueError('PLATFORM_PROCESS_SPLIT_' + label)

    require(isinstance(request_id, str) and bool(request_id), 'REQUEST')
    require(isinstance(environments, (set, frozenset)) and len(environments) == 2,
            'ENVIRONMENTS')
    grouped = {}
    for row in observations:
        event = row['event']
        require(row['environment_id'] in environments, 'FOREIGN_ENVIRONMENT')
        require(event.get('record', {}).get('requestId') == request_id, 'FOREIGN_REQUEST')
        kind = event.get('type')
        require(kind in ('platform.start', 'platform.runtimeDone', 'platform.report'), 'EVENT_TYPE')
        import json
        identity = (row['environment_id'], json.dumps(event, sort_keys=True))
        grouped.setdefault(kind, {})[identity] = row
    require(set(grouped) == {'platform.start', 'platform.runtimeDone', 'platform.report'}, 'COVERAGE')
    require(all(len(rows) == 1 for rows in grouped.values()), 'AMBIGUOUS_EVENT')
    start, done, report = [next(iter(grouped[k].values())) for k in
                           ('platform.start', 'platform.runtimeDone', 'platform.report')]
    require(start['environment_id'] == done['environment_id'] != report['environment_id'],
            'RUNTIME_CONFLICT')
    require({done['environment_id'], report['environment_id']} == environments, 'ENVIRONMENT_COVERAGE')
    records = [done['event']['record'], report['event']['record'], cloudwatch]
    require(all(r.get('status') == 'error' and r.get('errorType', r.get('error_type')) ==
                'Runtime.OutOfMemory' for r in records), 'OOM_BOUNDARY')
    times = [datetime.fromisoformat(row['event']['time'].replace('Z', '+00:00'))
             for row in (start, done, report)]
    require(all(t.tzinfo is not None for t in times) and times[0] < times[1] <= times[2],
            'EVENT_ORDER')
    return {'request_id': request_id, 'runtime_process_id': done['environment_id'],
            'late_report_process_id': report['environment_id'],
            'required_integrity_process_ids': sorted(environments),
            'basis': 'EXACT_REQUEST_START_RUNTIME_DONE_AND_LATE_OOM_REPORT'}
