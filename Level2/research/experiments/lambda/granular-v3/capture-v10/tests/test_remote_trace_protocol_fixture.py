import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from remote_trace_protocol_fixture import expected_receipt_outcomes, round_identity


class RemoteTraceProtocolFixtureTests(unittest.TestCase):
    def test_fault_identity_uses_safe_request_id_but_keeps_fault_prefix(self):
        attempt, request, prefix = round_identity(1, 'collector_sink_failure')
        self.assertNotIn('_', attempt)
        self.assertNotIn('_', request)
        self.assertIn('/faults/collector_sink_failure/', prefix)

    def test_receipt_outcomes_compare_values_and_require_boolean_fields(self):
        complete = {'status': 'COMPLETE', 'trace_complete': True,
                    'resources_complete': True, 'archive_complete': True,
                    'final_workspace_cleanup': True}
        self.assertTrue(expected_receipt_outcomes(complete))
        complete['status'] = ''.join(('COM', 'PLETE'))
        self.assertTrue(expected_receipt_outcomes(complete))
        complete['archive_complete'] = 1
        self.assertFalse(expected_receipt_outcomes(complete))

        fault = {'status': 'INCOMPLETE', 'trace_complete': False,
                 'resources_complete': True, 'archive_complete': True,
                 'final_workspace_cleanup': False}
        self.assertTrue(expected_receipt_outcomes(fault, 'trace_cap'))


if __name__ == '__main__':
    unittest.main()
