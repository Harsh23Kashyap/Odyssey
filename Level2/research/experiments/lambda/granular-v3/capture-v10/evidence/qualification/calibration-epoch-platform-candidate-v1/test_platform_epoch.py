import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
spec = importlib.util.spec_from_file_location('platform_epoch', HERE / 'platform_epoch.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

def native():
    raw = (ROOT / 'python/platform_logs.py').read_bytes()
    tree = ast.parse(raw)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'platform_completeness_scope']
    namespace = {}; exec(compile(ast.Module(body=nodes, type_ignores=[]), '<native-platform-scope>', 'exec'), namespace)
    return namespace['platform_completeness_scope']

class PlatformScope(unittest.TestCase):
    def inputs(self):
        rows = []
        for aid in (m.UNKNOWN, 'old-good', 'old-failed', 'new-good'):
            rows += [{'record_type': 'DISPATCH', 'block': 'calibration', 'attempt_id': aid},
                     {'record_type': 'OUTCOME', 'block': 'calibration', 'attempt_id': aid}]
        joins = [{'attempt_id': aid, 'status': 'JOINED', 'platform': {'join_complete': True},
                  'request_id': aid, 'event_ids': [aid]} for aid in (m.UNKNOWN, 'old-good', 'old-failed', 'new-good')]
        joins[0].update(status='REQUEST_ID_UNKNOWN', platform=None, request_id=None, event_ids=[])
        telemetry = [{'attempt_id': j['attempt_id'], 'complete': j['attempt_id'] != m.UNKNOWN} for j in joins]
        return rows, joins, telemetry
    def run_scope(self, rows, joins, telemetry):
        b = {'proof_refs': [{'path': 'original'}]}
        with patch.object(m, 'original_scope', return_value=(b, {m.UNKNOWN, 'old-good', 'old-failed'}, {'old-good'})):
            return m.build_platform_scope(ROOT, rows, {'new-good'}, joins, telemetry,
                                          [{'integrity_complete': True}], native())
    def test_current_pass_does_not_fabricate_all_recorded_success(self):
        result = self.run_scope(*self.inputs())
        self.assertTrue(result['current_runtime_platform_complete'])
        self.assertFalse(result['all_recorded_platform_complete'])
        self.assertEqual(result['unknown_execution_status'], 'UNKNOWN')
        self.assertEqual(result['historical_excluded_attempt_ids'], sorted([m.UNKNOWN, 'old-failed']))
        self.assertFalse(result['activation_allowed'])
    def test_current_missing_report_fails(self):
        rows, joins, telemetry = self.inputs(); joins[-1]['status'] = 'MISSING_REPORT'
        self.assertFalse(self.run_scope(rows, joins, telemetry)['current_runtime_platform_complete'])
    def test_current_runtime_done_missing_fails(self):
        rows, joins, telemetry = self.inputs(); telemetry[-1]['complete'] = False
        self.assertFalse(self.run_scope(rows, joins, telemetry)['current_runtime_platform_complete'])
    def test_unknown_cannot_be_joined_or_definite_nonexecution(self):
        for status in ('JOINED', 'NOT_APPLICABLE_DEFINITE_REJECTION'):
            rows, joins, telemetry = self.inputs(); joins[0]['status'] = status
            with self.assertRaisesRegex(ValueError, 'UNKNOWN_MUST_NOT'):
                self.run_scope(rows, joins, telemetry)
    def test_unknown_complete_telemetry_refused(self):
        rows, joins, telemetry = self.inputs(); telemetry[0]['complete'] = True
        with self.assertRaisesRegex(ValueError, 'UNKNOWN_TELEMETRY'):
            self.run_scope(rows, joins, telemetry)
    def test_missing_or_duplicate_current_evidence_refused(self):
        rows, joins, telemetry = self.inputs()
        for changed in (joins[:-1], joins + [joins[-1]]):
            with self.assertRaisesRegex(ValueError, 'JOIN_COVERAGE'):
                self.run_scope(rows, changed, telemetry)
    def test_unclassified_suffix_refused(self):
        rows, joins, telemetry = self.inputs()
        rows += [{'record_type': 'DISPATCH', 'block': 'calibration', 'attempt_id': 'unclassified'},
                 {'record_type': 'OUTCOME', 'block': 'calibration', 'attempt_id': 'unclassified'}]
        with self.assertRaisesRegex(ValueError, 'EXACT_HISTORICAL'):
            self.run_scope(rows, joins, telemetry)
    def test_pending_refused(self):
        rows, joins, telemetry = self.inputs(); rows.pop()
        with self.assertRaisesRegex(ValueError, 'PENDING_INVOCATION'):
            self.run_scope(rows, joins, telemetry)
    def test_actual_original_prefix_and_proof_references(self):
        rows = [json.loads(line) for line in (ROOT / 'evidence/raw/calibration.jsonl').read_bytes().splitlines()]
        binding, historical, scientific = m.original_scope(ROOT, rows)
        self.assertEqual(len(historical), 205); self.assertEqual(len(scientific), 201)
        self.assertNotIn(m.UNKNOWN, scientific)
        changed = copy.deepcopy(rows); changed[0]['cell_id'] = 'wrong'
        with self.assertRaisesRegex(ValueError, 'ORIGINAL_RECORD_PREFIX_CHANGED'):
            m.original_scope(ROOT, changed)

if __name__ == '__main__': unittest.main()
