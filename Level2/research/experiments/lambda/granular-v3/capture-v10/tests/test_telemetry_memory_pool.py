"""R10 shared telemetry reservation manifest and enforcement-hook coverage."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from campaign import configuration, launch_preconditions, require_telemetry_allocation_qualification, telemetry_resource_contract


class TelemetryMemoryPoolTests(unittest.TestCase):
    def test_total_and_class_arithmetic_are_exact(self):
        manifest=json.loads((ROOT/'config/telemetry-memory-pool-v1.json').read_text())
        self.assertEqual(manifest['total_budget_bytes'],64*1024**2)
        self.assertEqual(sum(row['limit_bytes'] for row in manifest['classes']),manifest['total_budget_bytes'])
        self.assertFalse(manifest['physical_rss_hard_cap'])
        self.assertEqual(manifest['producer_wait_ms'],100)

    def test_manifest_bound_to_r10_and_all_reservable_classes_have_code_hooks(self):
        config=configuration(ROOT)
        self.assertEqual(config['campaign_id'],'lambda-granular-v3-capture-r10')
        manifest=json.loads((ROOT/'config/telemetry-memory-pool-v1.json').read_text())
        required={'recorder','internal_collector_state','telemetry_parse','platform_upload','sampler','result_index','safety_reserve'}
        self.assertTrue(required.issubset(manifest['implementation_hooks']))
        sources={
            'recorder':'crates/granular-trace/src/lib.rs',
            'internal_collector_state':'src/bin/telemetry_extension.rs',
            'telemetry_parse':'src/bin/telemetry_extension.rs',
            'platform_upload':'src/bin/telemetry_extension.rs',
            'sampler':'src/resources.rs',
            'result_index':'src/bin/bootstrap.rs',
        }
        for category,path in sources.items():
            self.assertIn(path,manifest['implementation_hooks'][category])
            self.assertTrue((ROOT/path).is_file())
        self.assertIn('pool.reserve(PoolClass::Recorder', (ROOT/'crates/granular-trace/src/lib.rs').read_text())
        self.assertIn('reserve(PoolClass::Sampler', (ROOT/'src/resources.rs').read_text())
        self.assertIn('reserve(PoolClass::CollectorState', (ROOT/'src/bin/telemetry_extension.rs').read_text())

    def test_wait_and_intake_limits_match_runtime_implementation(self):
        contract=telemetry_resource_contract(configuration(ROOT))
        self.assertEqual(contract['recorder']['producer_wait_ms'],100)
        self.assertEqual(contract['extension']['raw_batch_cap_bytes'],256*1024)
        self.assertIn('maxBytes":262144', (ROOT/'src/bin/telemetry_extension.rs').read_text())

    def test_deployment_is_blocked_until_telemetry_scope_is_qualified(self):
        config=configuration(ROOT)
        gate=config['deployment_owner_clarification']
        self.assertEqual(gate['status'],'BLOCKED_PENDING_OWNER_CLARIFICATION')
        self.assertEqual(gate['campaign_id'],config['campaign_id'])
        contract=json.loads((ROOT/'config/telemetry-allocation-contract-v2.json').read_text())
        self.assertEqual(contract['status'],'LOCAL_POC_NOT_QUALIFIED')
        self.assertIsNone(contract['qualification_receipt'])
        self.assertIn('AWS SDK allocations used by telemetry export',contract['requested_scope'])
        self.assertIn('TLS allocations used by telemetry export',contract['requested_scope'])
        with self.assertRaisesRegex(RuntimeError,'DEPLOYMENT_BLOCKED_TELEMETRY_ALLOCATION_NOT_QUALIFIED'):
            launch_preconditions(ROOT)
        claimed=contract|{'status':'QUALIFIED'}
        with self.assertRaisesRegex(RuntimeError,'DEPLOYMENT_BLOCKED_TELEMETRY_ALLOCATION_NOT_QUALIFIED'):
            require_telemetry_allocation_qualification(ROOT,claimed)


if __name__=='__main__':
    unittest.main()
