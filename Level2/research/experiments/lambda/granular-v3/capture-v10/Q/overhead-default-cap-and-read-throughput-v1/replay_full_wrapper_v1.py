"""Read-only actual admission-wrapper diagnostic; requires qualified frozen built sources."""
import collections
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
from controller import read_records, ledger_path, deployment_generation_cohort
from platform_logs import join_reports, reviewed_cohort_environment_status, platform_completeness_scope
from platform_overhead_accounting import approved_overhead_scope
from campaign import configuration


def main():
    capture = ROOT / 'evidence/platform/overhead/8efd720f61cd43179563638a6146db8a'
    config = configuration(ROOT)
    records = read_records(ledger_path(ROOT, 'overhead'))
    outcomes = {r['attempt_id']: r for r in records if r['record_type'] in ('OUTCOME', 'RESOLUTION')}
    attempts = [outcomes.get(r['attempt_id'], r) for r in records if r['record_type'] == 'DISPATCH']
    cohort = deployment_generation_cohort(ROOT, config, 'overhead',
        json.loads((ROOT / 'evidence/orders/overhead.json').read_text()), records,
        require_restart_review=True)
    request_to_attempt = {a.get('observation', {}).get('request_id', a.get('request_id')):
                          a['attempt_id'] for a in attempts}
    request_to_attempt.pop(None, None)
    events = []
    for path in capture.glob('m*-page-*.json'):
        events.extend(json.loads(path.read_text())['response'].get('events', []))
    joins = join_reports(attempts, events, root=ROOT)['joins']
    observations = collections.defaultdict(list)
    environments = collections.defaultdict(set)
    statuses = collections.defaultdict(list)
    covered = set()
    verified_files = 0
    for folder in ('telemetry-objects', 'global-platform-objects'):
        for path in (capture / folder).glob('*.json'):
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != path.stem:
                raise ValueError('LOCAL_CAPTURE_HASH_MISMATCH:' + str(path))
            verified_files += 1
            parsed = json.loads(data)
            if not isinstance(parsed, dict):
                continue
            environment = parsed.get('environment_id')
            if 'runtime_done_archived_requests' in parsed:
                covered.update(parsed['runtime_done_archived_requests'])
                statuses[environment].append(parsed)
            # Grouped and unjoined records carry source; global raw arrays do not.
            if parsed.get('source') != 'AWS_TELEMETRY_API':
                continue
            for event in parsed.get('events', []):
                aid = request_to_attempt.get(event.get('record', {}).get('requestId'))
                if aid and environment:
                    observations[aid].append({'environment_id': environment, 'event': event})
                    environments[aid].add(environment)
    status_checks = []
    ties = []
    for environment, candidates in statuses.items():
        latest_time = max(int(s.get('updated_unix_ms', 0)) for s in candidates)
        latest = [s for s in candidates if int(s.get('updated_unix_ms', 0)) == latest_time]
        if len({json.dumps(s, sort_keys=True) for s in latest}) != 1:
            ties.append(environment)
            continue
        status = latest[0]
        bad = {k: status.get(k) for k in ('aws_drop_notifications', 'malformed_batches',
            'orphan_files', 'archived_orphan_files', 'receive_errors', 'status_write_errors',
            'invocation_drain_failures') if status.get(k, 0)}
        status_checks.append({'environment_id': environment, 'status_found': True,
                              'integrity_complete': not bad, 'violations': bad})
    integrity = []
    for a in attempts:
        aid = a['attempt_id']
        request = a.get('observation', {}).get('request_id', a.get('request_id'))
        types = {r['event']['type'] for r in observations[aid]}
        integrity.append({'attempt_id': aid, 'request_id': request,
            'complete': bool(request) and 'platform.runtimeDone' in types and request in covered,
            'joined_event_types': sorted(types), 'logs_dropped_observed': 'platform.logsDropped' in types, 'environment_ids': sorted(environments[aid])})
    selected = reviewed_cohort_environment_status(cohort['current_attempt_ids'], environments,
        status_checks, integrity, joins, observations)
    current = set(cohort['current_attempt_ids'])
    binding = json.loads((capture / 'started.json').read_text())['ledger_binding']
    scope = platform_completeness_scope(joins, integrity, status_checks, [a['attempt_id'] for a in attempts], binding, cohort, current_environment_status=selected)
    proposal = json.loads((ROOT / 'Q/platform-extension-process-attribution-v1/retained-cohort-and-exact-failure-accounting-v2.json').read_text())
    approval = json.loads((ROOT / 'Q/platform-extension-process-attribution-v1/owner-exact-amendment-approval-v1.json').read_text())
    admission = approved_overhead_scope(ROOT, config, 'overhead', records, scope, integrity, joins, selected)
    result = {'diagnostic_only': True, 'capture_id': capture.name, 'approved_scope_assessment': admission, 'raw_scope': scope,
        'hash_verified_object_files': verified_files, 'current_attempt_count': len(current),
        'multiple_process_attempts': sorted(i for i in current if len(environments[i]) > 1),
        'selected_process_count': len(selected), 'status_timestamp_ties': ties,
        'current_bad_process_integrity': [s for s in selected if not s['integrity_complete']],
        'current_missing_runtime_completion': [i for i in integrity if i['attempt_id'] in current and not i['complete']],
        'current_missing_reports': [j for j in joins if j['attempt_id'] in current and j['status'] != 'JOINED'],
        'gate_written': False,
        'limitations': 'Local diagnostic only; status tie ambiguity refuses selection. Does not replace normal collector or qualification gates.'}
    output = Path(__file__).with_name('full-wrapper-admission-replay-v1.json')
    with output.open('x') as handle:
        json.dump(result, handle, indent=2)
        handle.write('\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
