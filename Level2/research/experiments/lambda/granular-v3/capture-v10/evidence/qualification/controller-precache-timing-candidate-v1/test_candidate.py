import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
PYTHON = HERE.parents[2] / 'python'
sys.path.insert(0, str(PYTHON))
sys.path.insert(0, str(HERE))

from candidate import execute_attempt_candidate


class CandidateTimingTests(unittest.TestCase):
    def run_case(self, cache, disk_free=64 * 1024**3):
        td = tempfile.TemporaryDirectory()
        root = Path(td.name)
        events = []
        def continue_attempt(*args, **kwargs):
            events.append('continue')
            return 'continued'
        def disk(_):
            return SimpleNamespace(free=disk_free)
        try:
            result = execute_attempt_candidate(root, {}, 'readiness', {'cell_id': 'c'}, None,
                None, None, {}, cache_guard=cache, continue_attempt=continue_attempt,
                disk_usage=disk)
        except BaseException as exc:
            result = exc
        timing_dirs = list((root / 'evidence/attempts/readiness/c').glob('*/controller-timings/*'))
        self.assertEqual(len(timing_dirs), 1)
        path = timing_dirs[0] / 'events.jsonl'
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        return td, root, events, result, rows, timing_dirs[0]

    def test_cache_failure_seals_failed_child_and_parent_without_continuation(self):
        def fail(*_):
            raise RuntimeError('cache refused')
        td, root, events, result, rows, timing = self.run_case(fail)
        try:
            self.assertIsInstance(result, RuntimeError)
            self.assertEqual(events, [])
            terminal = {r['name']: r['status'] for r in rows if r['event'] == 'TERMINAL'}
            self.assertEqual(terminal['remote_cache_predispatch'], 'FAILED')
            self.assertEqual(terminal['controller_operation_total'], 'FAILED')
            self.assertTrue((timing / 'sealed.json').is_file())
        finally:
            td.cleanup()

    def test_success_orders_cache_before_continuation(self):
        events = []
        def cache(*_): events.append('cache')
        td, root, calls, result, rows, timing = self.run_case(cache)
        try:
            self.assertEqual(result, 'continued')
            self.assertEqual(calls, ['continue'])
            self.assertTrue(any(r.get('name') == 'remote_cache_predispatch' and r.get('event') == 'TERMINAL' for r in rows))
        finally:
            td.cleanup()

    def test_low_free_space_refuses_before_continuation(self):
        td = tempfile.TemporaryDirectory()
        root = Path(td.name)
        calls = []
        try:
            with self.assertRaisesRegex(RuntimeError, 'LOCAL_ARCHIVE_DISK_GUARD'):
                execute_attempt_candidate(root, {}, 'readiness', {'cell_id': 'c'}, None,
                    None, None, {}, cache_guard=lambda *_: calls.append('cache'),
                    continue_attempt=lambda *a, **k: calls.append('continue'),
                    disk_usage=lambda _: SimpleNamespace(free=0))
            self.assertEqual(calls, ['cache'])
            timing_dirs = list((root / 'evidence/attempts/readiness/c').glob('*/controller-timings/*'))
            rows = [json.loads(line) for line in (timing_dirs[0] / 'events.jsonl').read_text().splitlines()]
            terminal = {r['name']: r['status'] for r in rows if r['event'] == 'TERMINAL'}
            self.assertEqual(terminal['controller_operation_total'], 'FAILED')
            self.assertTrue((timing_dirs[0] / 'sealed.json').is_file())
        finally:
            td.cleanup()


if __name__ == '__main__':
    unittest.main()
