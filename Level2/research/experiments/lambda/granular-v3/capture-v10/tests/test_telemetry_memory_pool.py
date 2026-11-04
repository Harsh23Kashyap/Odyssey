from unittest.mock import patch
"""R10 remote-helper accounting envelope and qualification gates."""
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
        required={'worker_fixed_heap','helper_process_limit'}
        self.assertTrue(required.issubset(manifest['implementation_hooks']))
        self.assertIn('WORKER_TELEMETRY_HEAP_BYTES',manifest['implementation_hooks']['worker_fixed_heap'])
        self.assertIn('telemetry_limit_launcher.c',manifest['implementation_hooks']['helper_process_limit'])
        self.assertEqual(manifest['accounting_model']['worker_fixed_heap_bytes'],16*1024**2)
        self.assertTrue(manifest['accounting_model']['producer_arena_is_nested_in_worker_heap'])
        self.assertTrue(manifest['accounting_model']['shared_ring_is_counted_once'])
        self.assertTrue(manifest['accounting_model']['shared_ring_is_inside_helper_rlimit_as'])
        for path in ('src/telemetry_allocations.rs','src/bin/telemetry_limit_launcher.c',
                     'src/bin/telemetry_process_limit.rs','src/bin/telemetry_extension_allocator.rs',
                     'crates/telemetry-shared-ring/src/lib.rs'):
            self.assertTrue((ROOT/path).is_file())

    def test_wait_and_intake_limits_match_runtime_implementation(self):
        contract=telemetry_resource_contract(configuration(ROOT))
        self.assertEqual(contract['recorder']['producer_wait_ms'],100)
        self.assertEqual(contract['extension']['raw_batch_cap_bytes'],256*1024)
        self.assertIn('maxBytes":262144', (ROOT/'src/bin/telemetry_extension.rs').read_text())

    def test_deployment_is_blocked_until_telemetry_scope_is_qualified(self):
        import tempfile
        config=configuration(ROOT)
        gate=config['deployment_owner_clarification']
        self.assertEqual(gate['status'],'USER_SCOPE_AUTHORIZED_QUALIFICATION_PENDING')
        self.assertEqual(gate['campaign_id'],config['campaign_id'])
        self.assertIn('does not claim qualification',gate['authorization_basis'])
        contract=json.loads((ROOT/'config/telemetry-allocation-contract-v2.json').read_text())
        self.assertEqual(contract['qualification_policy'],'REQUIRED_BEFORE_READINESS_DEPLOYMENT')
        self.assertEqual(contract['qualification_receipt_path'],'evidence/qualification/telemetry-allocation-x86.json')
        self.assertIn('AWS SDK allocations used by telemetry export',contract['requested_scope'])
        self.assertIn('TLS allocations used by telemetry export',contract['requested_scope'])
        # Test the absent-receipt guard in an isolated root. The real checkout
        # may contain a historical qualification receipt, which correctly
        # becomes stale as soon as the frozen source changes.
        with tempfile.TemporaryDirectory() as tmp:
            fixture_root=Path(tmp)
            (fixture_root/'config').mkdir()
            for name in ('campaign.json','telemetry-allocation-contract-v2.json'):
                (fixture_root/'config'/name).write_bytes((ROOT/'config'/name).read_bytes())
            with self.assertRaisesRegex(RuntimeError,'DEPLOYMENT_BLOCKED_TELEMETRY_ALLOCATION_NOT_QUALIFIED'):
                launch_preconditions(fixture_root)

    def test_scope_authorization_is_not_a_qualification_or_deviation_approval(self):
        import tempfile
        from unittest.mock import patch
        from actions import digest, atomic_create_json
        from campaign import launch_preconditions
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'config').mkdir()
            campaign={
                'campaign_id':'fixture',
                'deployment_owner_clarification':{
                    'campaign_id':'fixture',
                    'status':'USER_SCOPE_AUTHORIZED_QUALIFICATION_PENDING',
                    'authorization_basis':('Direct user instruction authorizes including AWS SDK, TLS, runtime, and native paths in the requested strict memory scope; it does not claim qualification or approve a policy deviation.'),
                },
            }
            campaign_path=root/'config/campaign.json'; atomic_create_json(campaign_path,campaign)
            (root/'evidence/budget').mkdir(parents=True)
            (root/'evidence/qualification').mkdir(parents=True)
            price=root/'evidence/qualification/prices.json'; atomic_create_json(price,{'checked_at_utc':'now'})
            atomic_create_json(root/'evidence/budget/launch-forecast.json',{
                'config_sha256':digest(campaign_path),'created_utc':'now','price_sources':['fixture'],
                'request_count_upper_bound':15584,'price_currentness_check':{
                    'path':'evidence/qualification/prices.json','sha256':digest(price),'checked_at_utc':'now'},
                'lambda_compute_usd_upper_bound':0,'s3_requests_usd_upper_bound':0,
                'archive_storage_gb_upper_bound':0,
            })
            (root/'config/preinvoke-catalog.json').write_text(json.dumps({'cells':{str(i):{} for i in range(160)}}))
            patches=(
                patch('campaign.require_telemetry_allocation_qualification'),
                patch('campaign.require_gate'),
                patch('campaign.verify_sources'),
                patch('auxiliary_schema.require_compatible'),
            )
            with patches[0],patches[1],patches[2],patches[3]:
                launch_preconditions(root)
                campaign['deployment_owner_clarification']['status']='BLOCKED_PENDING_OWNER_CLARIFICATION'
                campaign_path.write_text(json.dumps(campaign))
                with self.assertRaisesRegex(RuntimeError,'DEPLOYMENT_BLOCKED_PENDING_OWNER_CLARIFICATION'):
                    launch_preconditions(root)

    def test_partial_process_cap_does_not_qualify_combined_worker_budget(self):
        contract=json.loads((ROOT/'config/telemetry-allocation-contract-v2.json').read_text())
        limit=contract['external_extension_process_limit']
        self.assertEqual(limit['limit_bytes'],40*1024**2)
        self.assertEqual(limit['rust_global_alloc_cap_bytes'],31*1024**2)
        self.assertEqual(contract['qualification_policy'],'REQUIRED_BEFORE_READINESS_DEPLOYMENT')
        self.assertEqual(contract['qualification_receipt_path'],'evidence/qualification/telemetry-allocation-x86.json')
        self.assertIn('Nested enforcement',limit['relationship_to_rust_cap'])
        self.assertEqual(contract['worker_arena_cap_bytes'],16*1024**2)
        self.assertEqual(contract['worker_producer_arena_bytes'],4*1024**2)
        self.assertEqual(contract['shared_ring_mapping_bytes'],1_052_672)
        self.assertEqual(contract['safety_reserve_bytes'],8*1024**2)
        self.assertEqual(contract['accounting_envelope_bytes']+contract['unassigned_headroom_bytes'],64*1024**2)
        self.assertEqual(contract['trace_protocol_version'],1)
        self.assertEqual(contract['ring_slots'],4096)
        self.assertEqual(contract['ring_record_bytes'],176)
        main=(ROOT/'src/bin/telemetry_extension_main.rs').read_text()
        self.assertLess(main.index('telemetry_process_limit::initialize()'),main.index('implementation::run_standalone('))

    def test_linux_probe_and_exporter_share_process_limit_implementation(self):
        for name in ('telemetry_extension_main.rs','telemetry_memory_probe.rs'):
            source=(ROOT/'src/bin'/name).read_text()
            self.assertIn('#[path = "telemetry_process_limit.rs"]',source)
        source=(ROOT/'src/bin/telemetry_memory_probe.rs').read_text()
        self.assertIn('telemetry_process_limit::set_limit(',source)
        module=(ROOT/'src/bin/telemetry_process_limit.rs').read_text()
        self.assertIn('libc::setrlimit(libc::RLIMIT_AS',module)
        self.assertIn('libc::getrlimit(libc::RLIMIT_AS',module)

    def test_qualification_requires_exact_local_x86_build_and_protocol_identity(self):
        import json
        import tempfile
        from actions import digest, atomic_create_json
        from campaign import require_telemetry_allocation_qualification
        contract=json.loads((ROOT/'config/telemetry-allocation-contract-v2.json').read_text())
        identity={
            'worker_fixed_heap_bytes':16*1024**2,
            'worker_producer_arena_bytes':4*1024**2,
            'helper_rlimit_as_bytes':40*1024**2,
            'helper_rust_global_alloc_cap_bytes':31*1024**2,
            'shared_ring_mapping_bytes':1_052_672,
            'ring_slots':4096,
            'ring_record_bytes':176,
            'trace_protocol_version':1,
            'producer_wait_ms':100,
        }
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'evidence/build').mkdir(parents=True)
            (root/'evidence/source').mkdir(parents=True)
            (root/'evidence/qualification').mkdir(parents=True)
            (root/'evidence/build/artifacts').mkdir(parents=True)
            freeze=root/'evidence/source/freeze.json'; freeze.write_text('{"freeze":"current"}')
            package=root/'evidence/build/artifacts/worker.zip'; package.write_bytes(b'worker')
            layer=root/'evidence/build/artifacts/layer.zip'; layer.write_bytes(b'layer')
            build={
                'architecture':'x86_64','source_freeze_sha256':digest(freeze),
                'package_sha256':digest(package),'telemetry_layer_sha256':digest(layer),
                'worker_package_path':'evidence/build/artifacts/worker.zip',
                'telemetry_layer_path':'evidence/build/artifacts/layer.zip',
                'remote_trace_memory_identity':identity,'launcher_rlimit_as_bytes':40*1024**2,
                'extension_payload_install_path':'/opt/granular-telemetry/telemetry-extension',
                'extension_build_profile':{'package':'edinburgh-granular-v3','profile':'release','opt_level':'z','lto':'thin','codegen_units':1},
                'bootstrap_build_profile':{'package':'edinburgh-granular-v3','profile':'release','opt_level':3,'lto':'thin','codegen_units':1},
                'extension_profile_override':'profile.release.package."edinburgh-granular-v3".opt-level="z"',
            }
            build_path=root/'evidence/build/manifest.json'; atomic_create_json(build_path,build)
            receipt={
                'contract_id':contract['contract_id'],'outcome':'PASS',
                'qualification_stage':'LOCAL_PINNED_X86_READINESS','architecture':'x86_64',
                'source_freeze_sha256':digest(freeze),'build_manifest_sha256':digest(build_path),
                'worker_package_sha256':digest(package),'telemetry_layer_sha256':digest(layer),
                'remote_trace_memory_identity':identity,'covered_scope':contract['requested_scope'],
            }
            proof=root/contract['qualification_receipt_path']; atomic_create_json(proof,receipt)
            frozen_contract=ROOT/'config/telemetry-allocation-contract-v2.json'
            frozen_campaign=ROOT/'config/campaign.json'
            frozen_hashes=(digest(frozen_contract),digest(frozen_campaign))
            trusted_receipt_sha = digest(proof)
            with patch('local_native_qualification_compatibility.PARENT_RECEIPT_SHA256', trusted_receipt_sha):
                require_telemetry_allocation_qualification(root,contract)
            receipt['unreviewed_claim'] = True
            proof.write_text(json.dumps(receipt))
            with patch('local_native_qualification_compatibility.PARENT_RECEIPT_SHA256', trusted_receipt_sha):
                with self.assertRaisesRegex(RuntimeError, 'SCOPE_NOT_PROVEN'):
                    require_telemetry_allocation_qualification(root,contract)
            receipt.pop('unreviewed_claim')
            proof.write_text(json.dumps(receipt))
            self.assertEqual((digest(frozen_contract),digest(frozen_campaign)),frozen_hashes)

            receipt['qualification_stage']='DEPLOYED_X86'
            proof.write_text(json.dumps(receipt))
            with patch('local_native_qualification_compatibility.PARENT_RECEIPT_SHA256', digest(proof)), self.assertRaisesRegex(RuntimeError,'SCOPE_NOT_PROVEN'):
                require_telemetry_allocation_qualification(root,contract)

            receipt['qualification_stage']='LOCAL_PINNED_X86_READINESS'
            receipt['worker_package_sha256']='0'*64
            proof.write_text(json.dumps(receipt))
            with patch('local_native_qualification_compatibility.PARENT_RECEIPT_SHA256', digest(proof)), self.assertRaisesRegex(RuntimeError,'SCOPE_NOT_PROVEN'):
                require_telemetry_allocation_qualification(root,contract)

            receipt['worker_package_sha256']=digest(package)
            for field in ('extension_build_profile','bootstrap_build_profile','extension_profile_override'):
                original=build[field]
                build[field]=None
                build_path.write_text(json.dumps(build))
                receipt['build_manifest_sha256']=digest(build_path)
                proof.write_text(json.dumps(receipt))
                with patch('local_native_qualification_compatibility.PARENT_RECEIPT_SHA256', digest(proof)), self.assertRaisesRegex(RuntimeError,'SCOPE_NOT_PROVEN'):
                    require_telemetry_allocation_qualification(root,contract)
                build[field]=original
            build_path.write_text(json.dumps(build))
            receipt['build_manifest_sha256']=digest(build_path)
            proof.write_text(json.dumps(receipt))


if __name__=='__main__':
    unittest.main()
