import json
import sys
import tempfile
import uuid
from pathlib import Path
import unittest

STAGE = Path(__file__).resolve().parent
ROOT = STAGE.parents[3]
sys.path[:0] = [str(STAGE), str(ROOT / 'python')]
import controller


def append_row(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('ab') as stream:
        stream.write(json.dumps(row, sort_keys=True, separators=(',', ':')).encode() + b'\n')
        stream.flush()


def campaign_config():
    return {
        'campaign_id': 'offline-auditor-gate-test',
        'attempt_ceiling': 15584,
        'related_campaign_roots': [],
        'blocks': {'readiness': {'cells': 15584, 'cap': 1}},
    }


class SharedDispatchGateTests(unittest.TestCase):
    def _fill_query_dispatches(self, root, count):
        path = controller.ledger_path(root, 'readiness')
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('wb') as stream:
            for i in range(count):
                stream.write(json.dumps({'record_type': 'DISPATCH', 'attempt_id': str(uuid.uuid4())},
                    separators=(',', ':')).encode() + b'\n')

    def _analysis_ledger(self, root):
        return root / controller.ARCHIVE_AUDITOR_SESSION_LEDGER

    def test_existing_analysis_admission_ledger_is_combined_with_query_dispatches(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); config = campaign_config()
            self._fill_query_dispatches(root, 15582)
            append_row(self._analysis_ledger(root), {
                'record_type': 'DISPATCH', 'schema_version': 1, 'block': 'analysis',
                'attempt_id': str(uuid.uuid4()), 'package_sha256': '1' * 64,
                'function_arn': 'arn:aws:lambda:us-west-1:123456789012:function:auditor:1'})
            summary = controller.shared_budget_summary(root, config)
            self.assertEqual(summary['query_dispatches'], 15582)
            self.assertEqual(summary['auditor_session_dispatches'], 1)
            self.assertEqual(summary['total_dispatches'], 15583)
            self.assertEqual(controller.assert_dispatch_budget(root, config, 'readiness')['remaining_global'], 1)

    def test_auditor_session_admission_serializes_against_combined_global_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); config = campaign_config()
            self._fill_query_dispatches(root, 15583)
            path = self._analysis_ledger(root)
            session_id = str(uuid.uuid4())
            row = {'record_type': 'DISPATCH', 'schema_version': 1, 'block': 'analysis',
                'attempt_id': session_id, 'package_sha256': '2' * 64,
                'function_arn': 'arn:aws:lambda:us-west-1:123456789012:function:auditor:2'}
            controller.admit_archive_auditor_session_dispatch(root, config, row,
                lambda: append_row(path, row))
            self.assertEqual(row['pre_dispatch_combined_count'], 15583)
            self.assertEqual(controller.shared_budget_summary(root, config)['total_dispatches'], 15584)
            with self.assertRaisesRegex(RuntimeError, 'GLOBAL_ATTEMPT_CAP_REACHED'):
                controller.assert_dispatch_budget(root, config, 'readiness')
            second = {'record_type': 'DISPATCH', 'schema_version': 1, 'block': 'analysis',
                'attempt_id': str(uuid.uuid4()), 'package_sha256': '3' * 64,
                'function_arn': 'arn:aws:lambda:us-west-1:123456789012:function:auditor:2'}
            with self.assertRaisesRegex(RuntimeError, 'GLOBAL_ATTEMPT_CAP_REACHED'):
                controller.admit_archive_auditor_session_dispatch(root, config, second,
                    lambda: append_row(path, second))
            self.assertEqual(controller.shared_budget_summary(root, config)['total_dispatches'], 15584)

    def test_analysis_ledger_torn_or_duplicate_dispatch_is_a_hard_gate_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); path = self._analysis_ledger(root)
            row = {'record_type': 'DISPATCH', 'schema_version': 1, 'block': 'analysis',
                'attempt_id': str(uuid.uuid4()), 'package_sha256': '4' * 64,
                'function_arn': 'arn:aws:lambda:us-west-1:123456789012:function:auditor:2'}
            append_row(path, row); append_row(path, row)
            with self.assertRaisesRegex(ValueError, 'DUPLICATE_DISPATCH_ID'):
                controller.shared_budget_summary(root, campaign_config())
            path.write_bytes(b'{')
            with self.assertRaisesRegex(ValueError, 'TORN'):
                controller.shared_budget_summary(root, campaign_config())


if __name__ == '__main__':
    unittest.main()
