import copy
import unittest

from platform_process_attribution import validate_late_oom_report
from platform_logs import reviewed_cohort_environment_status


class ProcessAttributionTests(unittest.TestCase):
    def fixture(self):
        rows = []
        for kind, process, time in [('start', 'runtime', '01'),
                                    ('runtimeDone', 'runtime', '02'),
                                    ('report', 'reporter', '03')]:
            record = {'requestId': 'request'}
            if kind != 'start':
                record.update(status='error', errorType='Runtime.OutOfMemory')
            rows.append({'environment_id': process, 'event': {
                'type': 'platform.' + kind, 'time': '2026-11-11T00:00:' + time + 'Z',
                'record': record}})
        statuses = [{'environment_id': p, 'integrity_complete': True, 'status_found': True}
                    for p in ('runtime', 'reporter')]
        joins = [{'attempt_id': 'attempt', 'request_id': 'request', 'status': 'JOINED',
                  'platform': {'status': 'error', 'error_type': 'Runtime.OutOfMemory'}}]
        integrity = [{'attempt_id': 'attempt', 'request_id': 'request', 'complete': True}]
        return rows, statuses, joins, integrity

    def select(self, rows, statuses, joins, integrity):
        return reviewed_cohort_environment_status({'attempt'},
            {'attempt': {'runtime', 'reporter'}}, statuses, integrity, joins,
            {'attempt': rows})

    def test_selects_both_contributing_processes(self):
        args = self.fixture()
        selected = self.select(*args)
        self.assertEqual({s['environment_id'] for s in selected}, {'runtime', 'reporter'})
        rows, statuses, joins, integrity = args
        proofs = {}
        reviewed_cohort_environment_status({'attempt'}, {'attempt': {'runtime', 'reporter'}},
            statuses, integrity, joins, {'attempt': rows}, proofs)
        self.assertEqual(proofs['attempt']['request_id'], 'request')
        self.assertEqual(proofs['attempt']['runtime_process_id'], 'runtime')
        self.assertEqual(proofs['attempt']['late_report_process_id'], 'reporter')
        self.assertEqual(set(proofs['attempt']['required_integrity_process_ids']), {'runtime', 'reporter'})

    def test_missing_or_bad_process_integrity_remains_visible(self):
        for missing in (False, True):
            rows, statuses, joins, integrity = self.fixture()
            if missing:
                statuses.pop()
            else:
                statuses[1]['integrity_complete'] = False
            self.assertFalse(all(s['integrity_complete'] for s in
                                 self.select(rows, statuses, joins, integrity)))

    def test_ambiguous_start_and_runtime_events_refuse(self):
        for kind in ('platform.start', 'platform.runtimeDone', 'platform.report'):
            rows, statuses, joins, integrity = self.fixture()
            extra = copy.deepcopy(next(r for r in rows if r['event']['type'] == kind))
            extra['event']['time'] = '2026-11-11T00:00:04Z'
            rows.append(extra)
            with self.assertRaisesRegex(ValueError, 'AMBIGUOUS_EVENT'):
                self.select(rows, statuses, joins, integrity)

    def test_foreign_request_and_non_oom_refuse(self):
        for change in ('request', 'error', 'type', 'order', 'missing'):
            rows, statuses, joins, integrity = self.fixture()
            if change == 'request': rows[0]['event']['record']['requestId'] = 'other'
            elif change == 'error': joins[0]['platform']['error_type'] = 'other'
            elif change == 'type': rows[0]['event']['type'] = 'platform.logsDropped'
            elif change == 'order': rows[2]['event']['time'] = '2026-11-11T00:00:00Z'
            else: rows.pop()
            with self.assertRaises(ValueError):
                self.select(rows, statuses, joins, integrity)

    def test_duplicate_copies_are_one_observation(self):
        rows, statuses, joins, integrity = self.fixture()
        rows += copy.deepcopy(rows)
        self.assertEqual(len(self.select(rows, statuses, joins, integrity)), 2)


if __name__ == '__main__':
    unittest.main()
