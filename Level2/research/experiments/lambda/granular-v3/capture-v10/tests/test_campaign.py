import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from actions import atomic_create_json, run_action
from campaign import configuration, gate_statuses, mark_gate, require_gate, telemetry_resource_contract
from controller import CellState, cells, read_records
from historical import metric_unit
from qualification import platform_report, qualify, overhead_report
from workloads import catalog
from workloads import digest as semantic_digest
import campaign as campaign_module
campaign = campaign_module
SOURCE = Path(campaign.__file__)

ROOT = next((parent for parent in Path(__file__).resolve().parents
             if (parent / 'config/campaign.json').is_file()
             and (parent / 'python/controller.py').is_file()), None)
if ROOT is None:
    raise RuntimeError('CAMPAIGN_TEST_ROOT_NOT_FOUND')
# Use the detected repository root for module defaults in both Q staging and installed tests.
campaign_module.ROOT = ROOT
campaign_module.telemetry_resource_contract.__defaults__ = (ROOT,)


class CampaignTests(unittest.TestCase):
    def setUp(self):
        # Unit tests use frozen campaign configuration bytes. Policy/ledger integration is
        # exercised explicitly by dedicated tests, not implicitly during every setUp.
        self.config = json.loads((ROOT / 'config/campaign.json').read_bytes())
        self.config['_config_sha256'] = hashlib.sha256((ROOT / 'config/campaign.json').read_bytes()).hexdigest()
        self.config['_data_sha256'] = hashlib.sha256((ROOT / 'config/dataset-manifest.json').read_bytes()).hexdigest()
        import copy
        self.cloudwatch = copy.deepcopy(self.config)
        self.cloudwatch['platform_capture'] = {'mode': 'cloudwatch_only'}
        self.cloudwatch['telemetry_resource_contract']['extension']['deployed'] = False
        self.cloudwatch['telemetry_resource_contract']['combined_telemetry_rss']['worker_resource_sampler_scope'] = 'WORKER_PROCESS_ONLY_EXCLUDES_EXTERNAL_HELPER'

    def test_status_marks_stale_gates_and_keeps_reserve_sealed(self):
        from actions import digest
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'config').mkdir()
            (root / 'config/campaign.json').write_text('{}')
            source_path = root / 'campaign-input.py'
            source_path.write_text('initial')
            receipt_path = root / 'evidence/actions/fake/terminal.json'
            receipt_path.parent.mkdir(parents=True)
            receipt_path.write_text(json.dumps({
                'status': 'SUCCEEDED', 'outputs': [],
                'inputs': [{'path': str(source_path), 'sha256': digest(source_path)}],
            }))
            gate_dir = root / 'evidence/gates'
            gate_dir.mkdir(parents=True)
            (gate_dir / 'prepare.json').write_text(json.dumps({
                'receipt_path': 'evidence/actions/fake/terminal.json',
                'receipt_sha256': digest(receipt_path),
                'config_sha256': digest(root / 'config/campaign.json'),
            }))
            # Ordinary status must not parse or expose reserve receipt contents.
            (gate_dir / 'reserve.json').write_text('{ deliberately sealed')
            names, statuses = gate_statuses(root)
            self.assertEqual(names, ['prepare', 'reserve'])
            self.assertEqual(statuses['prepare']['state'], 'CURRENT')
            source_path.write_text('changed after gate')
            _, statuses = gate_statuses(root)
            self.assertEqual(statuses['prepare']['state'], 'STALE_OR_INVALID')
            self.assertTrue(statuses['prepare']['reason'].startswith('GATE_INPUT_CHANGED:'))
            self.assertEqual(statuses['reserve'], {'state': 'SEALED', 'details_omitted': True})

    def test_original_plan_snapshot_locator_reads_content_with_portable_paths(self):
        from actions import digest
        from controller import load_original_plan_snapshot
        from plan_diff import compare_plan_snapshots
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();(root/'config').mkdir();(root/'evidence/plans').mkdir(parents=True)
            snapshot={'canonical_physical_plan':'Scan input', 'plan_sha256':__import__('hashlib').sha256(b'Scan input').hexdigest(),
                      'canonicalization_version':'canonical-input-files-v2', 'plan_fingerprint':{'version':'canonical-input-files-v2','sha256':__import__('hashlib').sha256(b'Scan input').hexdigest()}, 'nodes':[{'node_id':0,'name':'DataSourceExec','parent_ids':[],'properties':'PlanProperties { partitioning: UnknownPartitioning(1) }','schema':'Schema { fields: [], metadata: {} }'}], 'values':{'input_bytes':1000,'input_rows':100,'object_count':1,'memory_mb':1769,'target_partitions':1}}
            path=root/'evidence/plans/cell.json';atomic_create_json(path,snapshot)
            for absolute in (False,True):
                locator={'path':str(path if absolute else path.relative_to(root)),'sha256':digest(path),'cell_id':'cell'}
                catalog=root/'config'/('absolute.json' if absolute else 'relative.json')
                atomic_create_json(catalog,{'cells':{'cell':{'snapshot':locator}}})
                saved={'catalog_source':{'path':str(catalog.relative_to(root)),'sha256':digest(catalog),'cell_id':'cell'}}
                loaded=load_original_plan_snapshot(root,saved)
                self.assertEqual(loaded,snapshot)
                self.assertNotEqual(compare_plan_snapshots(loaded,snapshot)['status'],'UNAVAILABLE')
            path.write_text('{}')
            with self.assertRaisesRegex(ValueError,'ORIGINAL_PLAN_SNAPSHOT_BYTES_CHANGED'):
                load_original_plan_snapshot(root,saved)

    def test_controller_preserves_hash_match_but_abstains_on_feature_or_node_disagreement(self):
        import copy,hashlib
        from controller import annotate_plan_parity
        from plan_diff import compare_plan_snapshots,qualified_plan_parity
        for kind in ('main','auxiliary'):
            values={'input_bytes':1000,'input_rows':100,'object_count':1,'memory_mb':1769,'target_partitions':1}
            if kind=='main':values['scans']=1
            text='DataSourceExec fixture'
            original={'values':values,'nodes':[{'node_id':0,'name':'DataSourceExec','parent_ids':[],'properties':'PlanProperties { partitioning: UnknownPartitioning(1) }','schema':'Schema { fields: [], metadata: {} }'}],
                'canonical_physical_plan':text,'plan_fingerprint':{'version':'canonical-input-files-v2','sha256':hashlib.sha256(text.encode()).hexdigest()}}
            for case in ('match','changed_feature','missing_features','missing_text','changed_node'):
                worker=copy.deepcopy(original)
                if case=='changed_feature':worker['values']['memory_mb']=10240
                elif case=='missing_features':worker.pop('values')
                elif case=='missing_text':worker.pop('canonical_physical_plan')
                elif case=='changed_node':worker['nodes'][0]['name']='FilterExec'
                observation={'feature_snapshots':{'preinvoke':copy.deepcopy(original),'postplan':worker},
                             'prediction_receipt_sha256':'original-receipt'}
                before=copy.deepcopy(observation)
                report=compare_plan_snapshots(original,worker)
                annotate_plan_parity(observation,original,report,'plan-comparison.json','a'*64)
                with self.subTest(kind=kind,case=case):
                    self.assertEqual(observation['plan_fingerprint_parity_status'],'MATCH')
                    self.assertEqual(qualified_plan_parity(observation),case=='match')
                    self.assertEqual(observation['plan_parity_status'],'MATCH' if case=='match' else 'MISMATCH' if case in ('changed_feature','changed_node') else 'UNAVAILABLE')
                    self.assertEqual(observation['feature_snapshots'],before['feature_snapshots'])
                    self.assertEqual(observation['prediction_receipt_sha256'],'original-receipt')

    def test_original_plan_snapshot_rejects_locator_escape(self):
        from actions import digest
        from controller import load_original_plan_snapshot
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'root';root.mkdir();outside=Path(tmp)/'outside.json';outside.write_text('{}')
            catalog=root/'catalog.json';atomic_create_json(catalog,{'cells':{'cell':{'snapshot':{'path':'../outside.json','sha256':digest(outside)}}}})
            with self.assertRaisesRegex(ValueError,'ARCHIVE_PATH_ESCAPE'):
                load_original_plan_snapshot(root,{'catalog_source':{'path':'catalog.json','sha256':digest(catalog),'cell_id':'cell'}})

    def test_budget_and_all_matrices(self):
        self.assertEqual(sum(v['cells']*v['cap'] for v in self.config['blocks'].values()), 15584)
        for block, control in self.config['blocks'].items():
            matrix = cells(self.config, block, catalog())
            self.assertEqual(len(matrix), control['cells'])
            self.assertEqual(matrix, cells(self.config, block, catalog()))
            self.assertTrue(all(row['scale_factor'] <= 10 for row in matrix))

    def test_telemetry_resource_contract_does_not_claim_combined_rss_cap(self):
        from campaign import telemetry_resource_contract
        import copy
        contract=telemetry_resource_contract(self.config)
        self.assertEqual(contract['recorder']['controlled_buffer_budget_bytes'],16*1024**2)
        self.assertEqual(contract['recorder']['remote_producer_arena_bytes'],4*1024**2)
        self.assertEqual(contract['recorder']['shared_ring_mapping_bytes'],1_052_672)
        self.assertEqual(contract['recorder']['producer_wait_ms'],100)
        self.assertEqual(contract['extension']['helper_rlimit_as_bytes'],40*1024**2)
        self.assertEqual(contract['extension']['rust_global_alloc_cap_bytes'],31*1024**2)
        self.assertTrue(contract['extension']['rust_cap_nested_in_helper_rlimit_as'])
        self.assertEqual(contract['extension']['raw_batch_cap_bytes'],256*1024)
        self.assertEqual(contract['extension']['pending_disk_spool_cap_bytes'],64*1024**2)
        self.assertEqual(contract['accounting_envelope_bytes'],56*1024**2)
        self.assertEqual(contract['unassigned_headroom_bytes'],8*1024**2)
        self.assertIsNone(contract['combined_telemetry_rss']['hard_cap_bytes'])
        self.assertEqual(contract['combined_telemetry_rss']['worker_resource_sampler_scope'], 'WORKER_PROCESS_INCLUDES_INTERNAL_EXTENSION' if self.config.get('platform_capture',{}).get('mode')=='telemetry_api_internal' else 'WORKER_PROCESS_ONLY_EXCLUDES_EXTERNAL_HELPER')
        changed=copy.deepcopy(self.config)
        changed['telemetry_resource_contract']['combined_telemetry_rss']['hard_cap_bytes']=64*1024**2
        with self.assertRaisesRegex(ValueError,'TELEMETRY_RESOURCE_SCOPE_CONTRACT_MISMATCH'):
            telemetry_resource_contract(changed)

    def test_shared_telemetry_pool_manifest_is_hash_bound_and_sums_to_64_mib(self):
        manifest=json.loads((ROOT/'config/telemetry-memory-pool-v1.json').read_text())
        self.assertEqual(sum(row['limit_bytes'] for row in manifest['classes']),64*1024**2)
        self.assertFalse(manifest['physical_rss_hard_cap'])
        self.assertEqual(manifest['producer_wait_ms'],100)
        self.assertEqual(manifest['accounting_model']['worker_fixed_heap_bytes'],16*1024**2)
        self.assertEqual(manifest['accounting_model']['producer_arena_bytes'],4*1024**2)
        self.assertEqual(manifest['accounting_model']['helper_rlimit_as_bytes'],40*1024**2)
        self.assertEqual(manifest['accounting_model']['helper_rust_global_alloc_cap_bytes'],31*1024**2)
        self.assertEqual(manifest['accounting_model']['shared_ring_mapping_bytes'],1_052_672)
        self.assertEqual(manifest['accounting_model']['unassigned_headroom_bytes'],8*1024**2)
        changed=copy.deepcopy(self.config)
        changed['telemetry_memory_pool_manifest']['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'MANIFEST_MISSING_OR_CHANGED'):
            telemetry_resource_contract(changed)

    def test_archived_input_heads_revalidate_without_a_fresh_remote_claim(self):
        from input_archive import verify_remote_inputs
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'config').mkdir();(root/'evidence/inputs').mkdir(parents=True)
            source={'scale_factor':1,'table':'lineitem','s3_key':'sf1/lineitem.parquet','sha256':'abc','size_bytes':12}
            (root/'config/dataset-manifest.json').write_text(json.dumps({'files':[source]}))
            cfg={'aws':{'bucket':'b','input_prefix':'p'}}
            head={'scale_factor':1,'table':'lineitem','bucket':'b','key':'p/sf1/lineitem.parquet',
                  'expected_sha256':'abc','metadata_sha256':None,'version_id':'version',
                  'raw_head':{'ContentLength':12,'VersionId':'version','Metadata':{}}}
            path=root/'evidence/inputs/remote-heads.json';path.write_text(json.dumps({'files':[head]}))
            with patch('controller.session_clients',side_effect=AssertionError('No fresh network call')):
                result=verify_remote_inputs(root,cfg)
            self.assertEqual(result['status'],'ARCHIVED_HEAD_LOCATORS_REVALIDATED_WITH_CURRENT_MANIFEST')
            self.assertIn('no fresh remote observation',result['scope'])
            head['raw_head']['ContentLength']=13;path.write_text(json.dumps({'files':[head]}))
            with self.assertRaisesRegex(ValueError,'ARCHIVED_HEAD_IDENTITY_MISMATCH'):
                verify_remote_inputs(root,cfg)

    def test_main_independent_partition_axis(self):
        main = cells(self.config, 'discovery')
        self.assertEqual(len({(c['query'], c['scale_factor'], c['memory_mb'], c['target_partitions']) for c in main}), 160)
        self.assertEqual({c['memory_mb'] for c in main}, {1769, 3072, 6144, 10240})

    def test_pending_dispatch_blocks_resume(self):
        state = CellState({'cap': 24, 'conditioning': 2, 'retained': 10})
        state.consume({'record_type': 'DISPATCH', 'attempt_id': 'a'})
        with self.assertRaisesRegex(RuntimeError, 'UNRESOLVED'):
            state.can_dispatch()

    def test_failed_attempts_are_not_refunded_or_zero_samples(self):
        state = CellState({'cap': 2, 'conditioning': 0, 'retained': 1})
        for identity in ('a', 'b'):
            state.consume({'record_type': 'DISPATCH', 'attempt_id': identity})
            state.consume({'record_type': 'RESOLUTION', 'attempt_id': identity, 'qualification': {'benchmark_eligible': False}})
        self.assertFalse(state.can_dispatch())
        self.assertEqual(state.retained, 0)

    def test_conditioning_and_process_change(self):
        state = CellState({'cap': 24, 'conditioning': 2, 'retained': 10})
        for index, process in enumerate(('p', 'p', 'p', 'q', 'q', 'q')):
            observation = {'process_uuid': process, 'lifecycle': 'warm'}
            cohort = state.cohort(observation, True)
            state.consume({'record_type': 'DISPATCH', 'attempt_id': str(index)})
            state.consume({'record_type': 'OUTCOME', 'attempt_id': str(index), 'observation': observation,
                           'qualification': {'benchmark_eligible': True}, 'cohort': cohort})
        self.assertEqual(state.retained, 2)
        self.assertEqual(state.conditioned, 2)

    def test_unknown_process_not_retained(self):
        state = CellState({'cap': 24, 'conditioning': 2, 'retained': 10})
        self.assertEqual(state.cohort({'lifecycle': 'unknown'}, True), 'lifecycle_unknown')

    def test_reset_lifecycle_restarts_conditioning_even_if_process_identity_repeats(self):
        state = CellState({'cap': 24, 'conditioning': 2, 'retained': 10})
        cohorts = []
        for i, classification in enumerate(('warm', 'warm', 'reset', 'warm', 'warm')):
            observation = {'process_uuid': 'p', 'lifecycle': classification}
            cohort = state.cohort(observation, True); cohorts.append(cohort)
            state.consume({'record_type': 'DISPATCH', 'attempt_id': str(i)})
            state.consume({'record_type': 'OUTCOME', 'attempt_id': str(i), 'observation': observation,
                'qualification': {'benchmark_eligible': True}, 'cohort': cohort})
        self.assertEqual(cohorts, ['conditioning', 'conditioning', 'conditioning', 'conditioning', 'retained'])

    def test_duplicate_outcome_rejected(self):
        state = CellState({'cap': 2, 'conditioning': 0, 'retained': 1})
        state.consume({'record_type': 'DISPATCH', 'attempt_id': 'a'})
        row = {'record_type': 'OUTCOME', 'attempt_id': 'a', 'qualification': {'benchmark_eligible': False}}
        state.consume(row)
        with self.assertRaisesRegex(ValueError, 'DUPLICATE'):
            state.consume(row)

    def test_torn_ledger_never_silently_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'ledger.jsonl'; path.write_text('{"record_type":"DISPATCH"}\n{"broken"')
            with self.assertRaisesRegex(ValueError, 'TORN_RECORD'):
                read_records(path)

    def test_missing_platform_is_missing_not_zero(self):
        report = platform_report('', 'request')
        self.assertFalse(report['join_complete'])
        self.assertNotIn('duration_ms', report)

    def test_report_join_does_not_match_wrong_request(self):
        raw = 'REPORT RequestId: r\tDuration: 3 ms\tBilled Duration: 4 ms\tMemory Size: 1769 MB\tMax Memory Used: 100 MB\t'
        self.assertTrue(platform_report(raw, 'r')['join_complete'])
        self.assertFalse(platform_report(raw, 'wrong')['join_complete'])

    def test_qualification_requires_independent_flags_and_outer_closure(self):
        request = {'campaign_id': 'c', 'block': 'discovery', 'cell_id': 'cell', 'attempt_id': 'a',
                   'spec': {'memory_mb': 1769}, 'expected_identities': {'build': 'hash'}, 'trace_enabled': True}
        observation = dict(request, schema_version=3, identities={'build': 'hash'}, request_id='r',
            query_success=True, correctness_success=True, trace_complete=True, cleanup_success=True,
            feature_snapshots={'postplan': {'plan_sha256': 'plan', 'physical_plan': 'physical'}},
            boundary={'handler': 'application_handler_prefix_v3'})
        names = ['fetch_ns', 'input_verify_ns', 'table_register_ns', 'planning_ns', 'query_collect_ns', 'result_validate_ns', 'cleanup_ns']
        observation['stages_ns'] = {name: 1 for name in names}; observation['stages_ns']['handler_ns'] = 7
        observation['outer_stage_names'] = names
        platform = {'request_id': 'r', 'join_complete': True, 'memory_mb': 1769}
        self.assertTrue(qualify(request, observation, platform, True)['benchmark_eligible'])
        self.assertFalse(qualify(request, observation, platform, False)['benchmark_eligible'])
        observation['stages_ns']['handler_ns'] = 6
        self.assertIn('OUTER_STAGE_CLOSURE_MISMATCH', qualify(request, observation, platform, True)['qualification_errors'])

    def test_higher_overhead_reported_not_auto_rejected(self):
        report = overhead_report([{'cell_id': 'c', 'treatment': 'off', 'handler_total_ns': 100},
                                  {'cell_id': 'c', 'treatment': 'on', 'handler_total_ns': 200}], self.config)
        self.assertFalse(report['preferred_targets_met'])
        self.assertFalse(report['overhead_is_a_rejection_gate'])
        self.assertEqual(report['measurement_scope']['estimand'],'INCREMENTAL_DETAILED_EVENT_TRACING_OVERHEAD')
        self.assertFalse(report['measurement_scope']['differing_control']['off']['trace_enabled'])
        extension_scope = 'external Telemetry API extension absent in both treatments' if self.config.get('platform_capture', {}).get('mode') == 'cloudwatch_only' else 'same internal Telemetry API collector in the worker process' if self.config.get('platform_capture',{}).get('mode')=='telemetry_api_internal' else 'same external Telemetry API extension'
        self.assertIn(extension_scope,report['measurement_scope']['common_controls'])

    def test_capture_qualification_rejects_boundary_only_legacy_identity_evidence(self):
        from campaign import qualify_capture
        from unittest.mock import patch
        row={'record_type':'OUTCOME','block':'readiness','cell_id':'Q1-sf1-m10240-n1',
             'qualification':{'benchmark_eligible':True},
             'observation':{'query_success':True,'plan_parity_status':'MATCH',
                            'trace_index':{'boundaries':{'1':'parquet.codec.decompress','2':'parquet.batch.decode_to_arrow'}}}}
        with tempfile.TemporaryDirectory() as tmp, patch('campaign.require_gate'), patch('campaign.qualification_platform_evidence', return_value={}), patch('campaign.read_records',return_value=[row]):
            with self.assertRaisesRegex(ValueError,'PARQUET_IDENTITY_COVERAGE_NOT_QUALIFIED'):
                qualify_capture(Path(tmp),self.config)

    def test_capture_qualification_requires_page_metadata_and_values_boundary_coverage(self):
        from campaign import qualify_capture
        from trace_reader import IDENTITY_CONTRACT
        from unittest.mock import patch
        row={'record_type':'OUTCOME','block':'readiness','cell_id':'Q1-sf1-m10240-n1',
             'qualification':{'benchmark_eligible':True},
             'observation':{'query_success':True,'plan_parity_status':'MATCH',
                'trace_identity_coverage':{'contract':IDENTITY_CONTRACT,'complete':True},
                'trace_index':{'remote_producer_arena_bytes':4*1024**2,
                               'shared_ring_mapping_bytes':1_052_672,
                               'configured_producer_wait_ms':100,
                               'boundaries':{'1':'parquet.codec.decompress','2':'parquet.batch.decode_to_arrow'}},
                'worker_telemetry_heap':{'capacity_bytes':16*1024**2,'fixed_metadata_bytes':4096,
                    'allocatable_bytes':16*1024**2-4096,'requested_live_bytes':512,
                    'requested_peak_bytes':2048,'charged_live_bytes':1024,'charged_peak_bytes':4096,
                    'denied_allocations':0,'live_values_are_per_query':False,
                    'measurement_scope':'WORKER_PROCESS_LIFETIME_CUMULATIVE',
                    'peak_scope':'PROCESS_LIFETIME_NOT_QUERY',
                    'snapshot_boundary':'AFTER_TRACE_FINALIZATION_BEFORE_OBSERVATION_SERIALIZATION_AND_UPLOAD'}}}
        with tempfile.TemporaryDirectory() as tmp, patch('campaign.require_gate'), patch('campaign.qualification_platform_evidence', return_value={}), patch('campaign.read_records',return_value=[row]):
            with self.assertRaisesRegex(ValueError,'DIRECT_SOURCE_BOUNDARY_COVERAGE_MISSING'):
                qualify_capture(Path(tmp),self.config)

    def test_capture_qualification_writes_remote_limits_and_worker_heap_admission(self):
        from campaign import qualify_capture
        from trace_reader import IDENTITY_CONTRACT
        from unittest.mock import patch
        required = ['parquet.batch.decode_to_arrow', 'parquet.batch.reader_ordinal',
            'parquet.codec.decompress', 'parquet.codec.bytes', 'parquet.page.decode_setup',
            'parquet.page.reader_ordinal', 'parquet.page.native_type', 'parquet.page.offsets',
            'parquet.page.sizes', 'parquet.values.decode', 'parquet.column.read_records']
        row={'record_type':'OUTCOME','block':'readiness','cell_id':'Q1-sf1-m10240-n1','attempt_id':'attempt-1',
             'qualification':{'benchmark_eligible':True},
             'observation':{'query_success':True,'plan_parity_status':'MATCH',
                'trace_identity_coverage':{'contract':IDENTITY_CONTRACT,'complete':True},
                'trace_index':{'remote_producer_arena_bytes':4*1024**2,
                    'shared_ring_mapping_bytes':1_052_672,'configured_producer_wait_ms':100,
                    'boundaries':{str(i):name for i,name in enumerate(required)}},
                'worker_telemetry_heap':{'capacity_bytes':16*1024**2,'fixed_metadata_bytes':4096,
                    'allocatable_bytes':16*1024**2-4096,'requested_live_bytes':512,
                    'requested_peak_bytes':2048,'charged_live_bytes':1024,'charged_peak_bytes':4096,
                    'denied_allocations':0,'live_values_are_per_query':False,
                    'measurement_scope':'WORKER_PROCESS_LIFETIME_CUMULATIVE',
                    'peak_scope':'PROCESS_LIFETIME_NOT_QUERY',
                    'snapshot_boundary':'AFTER_TRACE_FINALIZATION_BEFORE_OBSERVATION_SERIALIZATION_AND_UPLOAD'}}}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'evidence/orders').mkdir(parents=True);(root/'evidence/qualification').mkdir(parents=True)
            (root/'evidence/orders/overhead.json').write_text('{}')
            with patch('campaign.require_gate'), patch('campaign.qualification_platform_evidence', return_value={}), patch('campaign.read_records',return_value=[row]), \
                 patch('qualification.overhead_report',return_value={'feasibility_coverage':{'complete':True}}), \
                 patch('controller.cell_terminal_states',return_value={}), \
                 patch('qualification.write_admission_supplement',return_value={'artifact_paths':[]}):
                result=qualify_capture(root,self.config)
            self.assertEqual(result['status'],'QUALIFIED_INSTRUMENTED_TIMINGS')
            report=json.loads((root/'evidence/qualification/overhead.json').read_text())
            admission=report['telemetry_resource_admission']
            self.assertEqual(admission['observed_remote_trace_limits'],[
                {'producer_arena_bytes':4*1024**2,'shared_ring_mapping_bytes':1_052_672,'configured_producer_wait_ms':100}])
            self.assertEqual(admission['worker_heap_snapshot_scope'],'PROCESS_LIFETIME_CUMULATIVE_NOT_PER_QUERY')
            self.assertEqual(admission['worker_heap_observations'][0]['attempt_id'],'attempt-1')
            self.assertEqual(admission['worker_heap_observations'][0]['denied_allocations'],0)

            row['observation']['worker_telemetry_heap']['denied_allocations']=1
            with patch('campaign.require_gate'), patch('campaign.qualification_platform_evidence', return_value={}), patch('campaign.read_records',return_value=[row]):
                with self.assertRaisesRegex(ValueError,'WORKER_FIXED_HEAP_SNAPSHOT_MISSING_OR_INVALID'):
                    qualify_capture(root,self.config)

    def test_faults_are_bounded_separate_from_real_oom_claims(self):
        from controller import validate_fault_outcome
        matrix = cells(self.config, 'faults')
        self.assertEqual(len(matrix), 16)
        self.assertEqual({row['memory_mb'] for row in matrix}, {10240})
        result = validate_fault_outcome('storage_guard', {'query_success': False, 'failure': {'stage': 'setup', 'message': 'STORAGE_EXHAUSTED injected guard'}})
        self.assertTrue(result['passed'])
        self.assertFalse(result['benchmark_sample'])
        self.assertFalse(validate_fault_outcome('incorrect_reference', {'query_success': False})['passed'])

    def test_unknown_native_metrics_not_relabelled(self):
        self.assertEqual(metric_unit({'name': 'future_metric_time'}), ('UNKNOWN', 'NOT_INFERRED'))
        self.assertEqual(metric_unit({'name': 'start_timestamp'})[0], 'unix_epoch_ns')
        self.assertEqual(metric_unit({'name': 'elapsed_compute'})[0], 'ns')

    def test_overhead_accounts_for_infeasibility_without_hiding_missing_capture(self):
        statuses = {f'c{i}-{t}': {'feasibility_status': 'FEASIBLE_COMPLETE'} for i in range(160) for t in ('on', 'off')}
        statuses['c159-on']['feasibility_status'] = 'CONFIRMED_INFEASIBLE_IN_CAPTURE'
        pairs = [{'cell_id': f'c{i}', 'treatment': t, 'handler_total_ns': 100} for i in range(159) for t in ('on', 'off')]
        pairs.append({'cell_id': 'c159', 'treatment': 'off', 'handler_total_ns': 100})
        report = overhead_report(pairs, self.config, statuses)
        self.assertTrue(report['feasibility_coverage']['complete'])
        self.assertEqual(report['paired_cells'], 159)
        self.assertEqual(len(report['feasibility_coverage']['feasibility_transitions']), 1)
        statuses['c159-on']['feasibility_status'] = 'UNKNOWN'
        self.assertFalse(overhead_report(pairs, self.config, statuses)['feasibility_coverage']['complete'])

    def test_action_snapshots_explicit_source_and_journal_retains_command(self):
        from actions import render_journal
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); source = root / 'script.py'; source.write_text('answer = 42\n')
            receipt = run_action(root, 'example', ['python', 'script.py', 'two words'], lambda _: {'status': 'DONE'}, inputs=[source], why='Keep the reason.')
            source.write_text('answer = 0\n')
            directory = root / 'evidence/actions' / receipt['action_id']
            snapshot = json.loads((directory / 'input-snapshots.json').read_text())[0]
            self.assertEqual((root / snapshot['archived_path']).read_text(), 'answer = 42\n')
            journal = render_journal(root).read_text()
            self.assertIn("python script.py 'two words'", journal)
            self.assertIn('Keep the reason.', journal)

    def test_platform_timeout_remains_failure_not_zero_time_or_fake_worker_identity(self):
        from controller import settle_function_failure
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); base = root / 'attempt'; base.mkdir()
            state = CellState({'cap': 2, 'conditioning': 0, 'retained': 1})
            dispatch = {'record_type': 'DISPATCH', 'attempt_id': 'a', 'deployment_identity': {
                'function_name': 'fixture-g123456789abc-ab12cd34-m1769', 'version': '1', 'package_sha256': 'build'}}
            state.consume(dispatch)
            request = {'campaign_id': 'c', 'block': 'stress', 'cell_id': 'cell', 'attempt_id': 'a',
                'spec': {'memory_mb': 1769}, 'expected_identities': {'build': 'build'}, 'preinvoke_snapshot': {}}
            log = 'REPORT RequestId: r\tDuration: 900000 ms\tBilled Duration: 900001 ms\tMemory Size: 1769 MB\tMax Memory Used: 100 MB\tStatus: timeout'
            result = settle_function_failure(root, 'stress', {'cell_id': 'cell'}, state, base, request,
                dispatch, {'FunctionError': 'Unhandled', 'ExecutedVersion': '1'}, {'errorType': 'Sandbox.Timedout'}, log, 1)
            self.assertEqual(result['observation']['failure']['category'], 'TIMEOUT')
            self.assertEqual(result['observation']['stages_ns'], {})
            self.assertIsNone(result['observation']['worker_identities'])
            self.assertTrue(result['qualification']['failure_identity_complete'])
            self.assertFalse(result['qualification']['benchmark_eligible'])
            self.assertEqual(state.retained, 0)

    def test_terminal_extension_allocation_failure_is_not_query_oom(self):
        from controller import settle_function_failure
        def settle(payload, log=''):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp); base = root / 'attempt'; base.mkdir()
                state = CellState({'cap': 2, 'conditioning': 0, 'retained': 1})
                dispatch = {'record_type': 'DISPATCH', 'attempt_id': 'a', 'deployment_identity': {
                    'function_name': 'fixture-g123456789abc-ab12cd34-m1769', 'version': '1', 'package_sha256': 'build'}}
                state.consume(dispatch)
                request = {'campaign_id': 'c', 'block': 'stress', 'cell_id': 'cell', 'attempt_id': 'a',
                    'spec': {'memory_mb': 1769}, 'expected_identities': {'build': 'build'}, 'preinvoke_snapshot': {}}
                return settle_function_failure(root, 'stress', {'cell_id': 'cell'}, state, base, request,
                    dispatch, {'FunctionError': 'Unhandled', 'ExecutedVersion': '1'}, payload, log, 1)

        extension = settle({'errorType': 'Extension.Crash'},
            'GRANULAR_TELEMETRY_INCOMPLETE bounded file buffer allocation failed\nmemory allocation of 65543 bytes failed')
        self.assertEqual(extension['observation']['failure']['category'], 'TELEMETRY_EXTENSION_FAILURE')
        generic = settle({'errorType': 'Runtime.ExitError'}, 'memory allocation of 65543 bytes failed')
        self.assertEqual(generic['observation']['failure']['category'], 'RUNTIME_FAILURE_UNCLASSIFIED')
        runtime_oom = settle({'errorType': 'Runtime.OutOfMemory'})
        self.assertEqual(runtime_oom['observation']['failure']['category'], 'OOM')

    def test_worker_and_external_extension_are_separate_archives(self):
        from campaign import build
        from unittest.mock import patch
        import zipfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); freeze=root/'evidence/source/freeze.json'; freeze.parent.mkdir(parents=True); freeze.write_text('{\"schema_version\":3,\"status\":\"FROZEN\",\"artifacts\":[],\"pending_approval_references\":[]}\n')
            from actions import digest
            artifact_dir=root/'evidence/build/artifacts'/digest(freeze); header = bytearray(64); header[:4] = b'\x7fELF'; header[4] = 2; header[18] = 62
            for relative in ('lambda/bootstrap/bootstrap', 'lambda/telemetry-extension/bootstrap'):
                path = artifact_dir / relative; path.parent.mkdir(parents=True); path.write_bytes(header)
            (root/'src/bin').mkdir(parents=True)
            (root/'src/bin/telemetry_limit_launcher.c').write_text('int main(void){return 0;}')
            (root/'src/bin/musl-COPYRIGHT.txt').write_text('musl license fixture')
            zig=root/'tools/zig'; zig.parent.mkdir(); zig.write_bytes(b'zig-fixture')
            (root/'config').mkdir()
            cargo=root/'tools/cargo-lambda'; cargo.write_bytes(b'x'); cargo.chmod(0o755)
            (root/'config/build-toolchain.json').write_text(json.dumps({'tools': {
                'cargo_lambda_executable': {'path':'tools/cargo-lambda','bytes':1,'sha256':digest(root/'tools/cargo-lambda')},
                'zig_executable': {'path':'tools/zig','bytes':zig.stat().st_size,'sha256':digest(zig)}}}))
            launcher_header=bytearray(120); launcher_header[:4]=b'\x7fELF'; launcher_header[4:7]=bytes((2,1,1)); launcher_header[16:18]=(2).to_bytes(2,'little'); launcher_header[18:20]=(62).to_bytes(2,'little'); launcher_header[20:24]=(1).to_bytes(4,'little'); launcher_header[32:40]=(64).to_bytes(8,'little'); launcher_header[52:54]=(64).to_bytes(2,'little'); launcher_header[54:56]=(56).to_bytes(2,'little'); launcher_header[56:58]=(1).to_bytes(2,'little'); launcher_header[64:68]=(1).to_bytes(4,'little')
            calls=[]
            def fake_command(argv, *args, **kwargs):
                calls.append((list(argv), kwargs.get('env', {})))
                if any(Path(arg).name == 'telemetry_limit_launcher.c' for arg in argv):
                    Path(argv[-1]).write_bytes(launcher_header)
            with patch.dict('os.environ', {'RUSTFLAGS':'-C opt-level=0', 'CARGO_PROFILE_RELEASE_OPT_LEVEL':'0',
                                           'CARGO_PROFILE_DEV_DEBUG':'0', 'CARGO_PROFILE_TEST_DEBUG':'0',
                                           'CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS':'-C opt-level=0'}, clear=True):
                with patch('campaign.require_verified_sources', return_value={'schema_version': 3, 'artifacts': []}), patch('campaign.source_identity', return_value={'schema_version': 3, 'artifacts': []}), patch('campaign.freeze_sources', return_value=freeze), patch('campaign.subprocess_checked', side_effect=fake_command):
                    build(root, root / 'action')
            manifest=json.loads((root/'evidence/build/manifest.json').read_text())
            with zipfile.ZipFile(root / manifest['worker_package_path']) as archive:
                self.assertEqual(archive.namelist(), ['bootstrap'])
            with zipfile.ZipFile(root / manifest['telemetry_layer_path']) as archive:
                self.assertEqual(archive.namelist(), ['extensions/granular-telemetry', 'granular-telemetry/telemetry-extension', 'granular-telemetry/musl-COPYRIGHT.txt'])
                self.assertTrue(archive.getinfo('extensions/granular-telemetry').external_attr >> 16 & 0o111)
                self.assertTrue(archive.getinfo('granular-telemetry/telemetry-extension').external_attr >> 16 & 0o111)
                self.assertEqual(archive.getinfo('granular-telemetry/musl-COPYRIGHT.txt').external_attr >> 16 & 0o777, 0o644)
            self.assertEqual(manifest['extension_payload_install_path'], '/opt/granular-telemetry/telemetry-extension')
            self.assertEqual(manifest['launcher_sha256'], digest(artifact_dir/'telemetry-limit-launcher'))
            self.assertEqual(manifest['schema_version'],5)
            self.assertEqual(manifest['extension_command'][-2:], ['--config', 'profile.release.package."edinburgh-granular-v3".opt-level="z"'])
            self.assertNotIn('--config', manifest['command'])
            self.assertEqual(manifest['extension_build_profile'], {'package':'edinburgh-granular-v3','profile':'release','opt_level':'z','lto':'thin','codegen_units':1})
            self.assertEqual(manifest['bootstrap_build_profile'], {'package':'edinburgh-granular-v3','profile':'release','opt_level':3,'lto':'thin','codegen_units':1})
            self.assertEqual(manifest['extension_profile_override'], manifest['extension_command'][-1])
            self.assertEqual(manifest['profile_environment_policy']['removed_ambient_override_names'], [
                'CARGO_PROFILE_DEV_DEBUG','CARGO_PROFILE_RELEASE_OPT_LEVEL','CARGO_PROFILE_TEST_DEBUG',
                'CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS','RUSTFLAGS'])
            cargo_calls=[argv for argv,_ in calls if 'telemetry-extension' in argv or 'bootstrap' in argv]
            self.assertEqual(len(cargo_calls),2)
            self.assertNotIn('--config', next(argv for argv in cargo_calls if 'bootstrap' in argv))
            self.assertIn('--config', next(argv for argv in cargo_calls if 'telemetry-extension' in argv))
            for _, command_env in calls:
                self.assertNotIn('RUSTFLAGS', command_env)
                self.assertNotIn('CARGO_PROFILE_RELEASE_OPT_LEVEL', command_env)
                self.assertNotIn('CARGO_PROFILE_DEV_DEBUG', command_env)
                self.assertNotIn('CARGO_PROFILE_TEST_DEBUG', command_env)
                self.assertNotIn('CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS', command_env)
            self.assertEqual(manifest['launcher_rlimit_as_bytes'],40*1024**2)
            self.assertEqual(manifest['remote_trace_memory_identity'],{
                'worker_fixed_heap_bytes':16*1024**2,
                'worker_producer_arena_bytes':4*1024**2,
                'helper_rlimit_as_bytes':40*1024**2,
                'helper_rust_global_alloc_cap_bytes':31*1024**2,
                'shared_ring_mapping_bytes':1_052_672,
                'ring_slots':4096,'ring_record_bytes':176,
                'trace_protocol_version':1,'producer_wait_ms':100,
            })

    def test_launcher_child_environment_unit_cases_with_pinned_zig(self):
        import json
        import platform
        import subprocess
        toolchain=json.loads((ROOT/'config/build-toolchain.json').read_text())
        zig=ROOT/toolchain['tools']['zig_executable']['path']
        commands=toolchain['commands']
        self.assertNotIn('--config',commands['bootstrap'])
        self.assertEqual(commands['extension'][-2:],['--config','profile.release.package."edinburgh-granular-v3".opt-level="z"'])
        source=ROOT/'src/bin/telemetry_limit_launcher.c'
        target = ('aarch64-macos' if platform.system() == 'Darwin' and platform.machine() == 'arm64'
                  else 'x86_64-macos' if platform.system() == 'Darwin'
                  else 'x86_64-linux-gnu' if platform.system() == 'Linux'
                  else None)
        if target is None:
            self.skipTest('host Zig C test target is not configured')
        with tempfile.TemporaryDirectory() as tmp:
            binary=Path(tmp)/'launcher-unit-test'
            subprocess.run([str(zig),'cc','-target',target,'-lc','-DLAUNCHER_UNIT_TEST',str(source),'-o',str(binary)],check=True,capture_output=True,text=True)
            result=subprocess.run([str(binary)],check=True,capture_output=True,text=True)
            self.assertIn('LAUNCHER_CHILD_ENV_TEST_PASS',result.stdout)

    def test_controller_only_reuse_normalizes_lambda_dir_and_rejects_old_profile(self):
        from campaign import build
        from actions import digest
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            (root/'config').mkdir();(root/'src/bin').mkdir(parents=True)
            (root/'config/campaign.json').write_text('{"platform_capture":{"mode":"telemetry_api"}}')
            (root/'src/bin/telemetry_limit_launcher.c').write_text('launcher source fixture')
            (root/'src/bin/musl-COPYRIGHT.txt').write_text('license fixture')
            (root/'tools').mkdir()
            cargo=root/'tools/cargo-lambda';cargo.write_bytes(b'cargo-lambda');cargo.chmod(0o755)
            zig=root/'tools/zig';zig.write_bytes(b'zig')
            toolchain={'tools':{
                'cargo_lambda_executable':{'path':'tools/cargo-lambda','bytes':cargo.stat().st_size,'sha256':digest(cargo)},
                'zig_executable':{'path':'tools/zig','bytes':zig.stat().st_size,'sha256':digest(zig)}}}
            (root/'config/build-toolchain.json').write_text(json.dumps(toolchain))
            freeze=root/'evidence/source/freeze.json';freeze.parent.mkdir(parents=True)
            freeze.write_text('{"schema_version":3,"status":"FROZEN","artifacts":[],"pending_approval_references":[]}\n')
            worker_source=root/'src/worker.rs';worker_source.write_text('fn main() {}\n')
            worker_inputs=[worker_source]
            history=root/'evidence/source/history';history.mkdir(parents=True)
            old_freeze_body=json.dumps({'artifacts':[{'path':'src/worker.rs','bytes':worker_source.stat().st_size,
                'sha256':digest(worker_source)}]},separators=(',',':'))
            old_hash=__import__('hashlib').sha256(old_freeze_body.encode()).hexdigest()
            old_freeze=history/f'freeze.json.{old_hash}.json';old_freeze.write_text(old_freeze_body)
            old_dir=root/'evidence/build/artifacts'/old_hash
            old_lambda=old_dir/'lambda'
            bootstrap=old_lambda/'bootstrap/bootstrap';extension=old_lambda/'telemetry-extension/bootstrap'
            bootstrap.parent.mkdir(parents=True);extension.parent.mkdir(parents=True)
            elf=bytearray(64);elf[:4]=b'\x7fELF';elf[4]=2;elf[18:20]=(62).to_bytes(2,'little')
            bootstrap.write_bytes(elf);extension.write_bytes(elf)
            launcher_header=bytearray(120);launcher_header[:4]=b'\x7fELF';launcher_header[4:7]=bytes((2,1,1));launcher_header[16:18]=(2).to_bytes(2,'little');launcher_header[18:20]=(62).to_bytes(2,'little');launcher_header[20:24]=(1).to_bytes(4,'little');launcher_header[32:40]=(64).to_bytes(8,'little');launcher_header[52:54]=(64).to_bytes(2,'little');launcher_header[54:56]=(56).to_bytes(2,'little');launcher_header[56:58]=(1).to_bytes(2,'little');launcher_header[64:68]=(1).to_bytes(4,'little')
            old_launcher=old_dir/'telemetry-limit-launcher';old_launcher.write_bytes(launcher_header)
            old_lambda_rel=str((Path('evidence/build/artifacts')/old_hash/'lambda'))
            def cargo_command(binary_name, lambda_dir):
                cmd=['cargo','lambda','build','--release','--locked','--offline','--x86-64','--features','lambda','--bin',binary_name,
                     '--lambda-dir',str(lambda_dir),'--output-format','binary','-j','4']
                if binary_name=='telemetry-extension':cmd.extend(['--config','profile.release.package."edinburgh-granular-v3".opt-level="z"'])
                return cmd
            old_launcher_command=[str(zig),'cc','-target','x86_64-linux-musl','-static','-Os','-fno-stack-protector','-Wl,--build-id=none',
                                  str(root/'src/bin/telemetry_limit_launcher.c'),'-o',str(old_launcher)]
            prior={'schema_version':5,'source_freeze_sha256':old_hash,'lambda_dir':old_lambda_rel,
                   'bootstrap_sha256':digest(bootstrap),'extension_sha256':digest(extension),'launcher_sha256':digest(old_launcher),
                   'launcher_source_sha256':digest(root/'src/bin/telemetry_limit_launcher.c'),
                   'launcher_license_sha256':digest(root/'src/bin/musl-COPYRIGHT.txt'),'launcher_command':old_launcher_command,
                   'command':cargo_command('bootstrap',old_lambda_rel),'extension_command':cargo_command('telemetry-extension',old_lambda_rel),
                   'extension_profile_override':'profile.release.package."edinburgh-granular-v3".opt-level="z"',
                   'extension_build_profile':{'package':'edinburgh-granular-v3','profile':'release','opt_level':'z','lto':'thin','codegen_units':1},
                   'bootstrap_build_profile':{'package':'edinburgh-granular-v3','profile':'release','opt_level':3,'lto':'thin','codegen_units':1},
                   'build_toolchain':toolchain}
            build_manifest=root/'evidence/build/manifest.json';build_manifest.parent.mkdir(parents=True,exist_ok=True);build_manifest.write_text(json.dumps(prior))
            verified={'schema_version':3,'artifacts':[]}
            with patch('campaign.require_verified_sources',return_value=verified),patch('campaign.source_identity',return_value=verified),\
                 patch('campaign.freeze_sources',return_value=freeze),patch('campaign.source_paths',return_value=worker_inputs),\
                 patch('campaign.shutil.which',return_value='/tools/cargo-lambda'),patch('campaign.subprocess_checked',side_effect=AssertionError('reuse must not compile')):
                worker_source.write_text('fn main() { /* changed */ }\n')
                with self.assertRaisesRegex(RuntimeError,'IDENTICAL_WORKER_REUSE_AND_WORKER_INPUT_CHANGED:src/worker.rs'):
                    build(root,root/'action',reuse_identical_worker=True)
                worker_source.write_text('fn main() {}\n')
                worker_inputs.clear()
                worker_source.unlink()
                with self.assertRaisesRegex(RuntimeError,'IDENTICAL_WORKER_REUSE_AND_WORKER_INPUT_SET_CHANGED'):
                    build(root,root/'action',reuse_identical_worker=True)
                worker_source.write_text('fn main() {}\n')
                worker_inputs.append(worker_source)
                prior['extension_build_profile']=None
                build_manifest.write_text(json.dumps(prior))
                with self.assertRaisesRegex(RuntimeError,'PRIOR_EXTENSION_PROFILE_MISMATCH'):
                    build(root,root/'action',reuse_identical_worker=True)
                prior['extension_build_profile']={'package':'edinburgh-granular-v3','profile':'release','opt_level':'z','lto':'thin','codegen_units':1}
                build_manifest.write_text(json.dumps(prior))
                result=build(root,root/'action',reuse_identical_worker=True)
            manifest=json.loads(build_manifest.read_text())
            new_dir=root/manifest['lambda_dir']
            self.assertEqual(result['status'],'BUILT_NOT_DEPLOYED')
            self.assertEqual(manifest['build_mode'],'REUSED_IDENTICAL_FROZEN_WORKER_BINARIES')
            self.assertTrue(manifest['reuse_identical_worker_requested'])
            self.assertEqual(manifest['reuse_reason'],'EXPLICIT_IDENTICAL_WORKER_OPT_IN')
            self.assertEqual(digest(new_dir/'bootstrap/bootstrap'),digest(bootstrap))
            self.assertEqual(digest(new_dir/'telemetry-extension/bootstrap'),digest(extension))
            self.assertEqual(digest((new_dir.parent/'telemetry-limit-launcher')),digest(old_launcher))

    def test_external_launcher_rejects_pt_interp(self):
        from campaign import build
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); freeze=root/'evidence/source/freeze.json'; freeze.parent.mkdir(parents=True); freeze.write_text('{"schema_version":3,"status":"FROZEN","artifacts":[],"pending_approval_references":[]}\n')
            from actions import digest
            artifact_dir=root/'evidence/build/artifacts'/digest(freeze); header=bytearray(120);header[:4]=b'\x7fELF';header[4:7]=bytes((2,1,1));header[16:18]=(2).to_bytes(2,'little');header[18:20]=(62).to_bytes(2,'little');header[20:24]=(1).to_bytes(4,'little');header[32:40]=(64).to_bytes(8,'little');header[52:54]=(64).to_bytes(2,'little');header[54:56]=(56).to_bytes(2,'little');header[56:58]=(1).to_bytes(2,'little');header[64:68]=(3).to_bytes(4,'little')
            for relative in ('lambda/bootstrap/bootstrap','lambda/telemetry-extension/bootstrap'):
                path=artifact_dir/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(header[:64])
            (root/'src/bin').mkdir(parents=True);(root/'src/bin/telemetry_limit_launcher.c').write_text('int main(void){return 0;}');(root/'src/bin/musl-COPYRIGHT.txt').write_text('license')
            zig=root/'tools/zig';zig.parent.mkdir();zig.write_bytes(b'zig');cargo=root/'tools/cargo-lambda';cargo.write_bytes(b'x');cargo.chmod(0o755);(root/'config').mkdir()
            (root/'config/build-toolchain.json').write_text(json.dumps({'tools':{'cargo_lambda_executable':{'path':'tools/cargo-lambda','bytes':1,'sha256':digest(cargo)},'zig_executable':{'path':'tools/zig','bytes':3,'sha256':digest(zig)}}}))
            with patch('campaign.require_verified_sources',return_value={'schema_version':3,'artifacts':[]}),patch('campaign.source_identity',return_value={'schema_version':3,'artifacts':[]}),patch('campaign.freeze_sources',return_value=freeze),patch('campaign.subprocess_checked',side_effect=lambda argv,*a,**k: Path(argv[-1]).write_bytes(header) if any(Path(arg).name == 'telemetry_limit_launcher.c' for arg in argv) else None):
                with self.assertRaisesRegex(ValueError,'PACKAGE_LAUNCHER_HAS_PT_INTERP'):
                    build(root,root/'action')

    def test_layer_publish_is_content_bound_and_resumable_without_presigned_url(self):
        import copy
        import base64
        from actions import digest
        from controller import deploy_layer, function_config, validate_function
        class Client:
            calls = 0
            def list_layer_versions(self, **kwargs): return {'LayerVersions': []}
            def publish_layer_version(self, **kwargs):
                self.calls += 1
                self.value = {'Version': 1, 'LayerVersionArn': 'arn:owned:1', 'Description': kwargs['Description'],
                    'CompatibleRuntimes': kwargs['CompatibleRuntimes'], 'CompatibleArchitectures': kwargs['CompatibleArchitectures'],
                    'Content': {'CodeSha256': base64.b64encode(bytes.fromhex(digest(package))).decode(), 'Location': 'presigned-secret'}}
                return self.value
            def get_layer_version(self, **kwargs): return self.value
        with tempfile.TemporaryDirectory() as tmp:
            full_config=copy.deepcopy(self.config);full_config.pop('platform_capture',None)
            full_config['telemetry_resource_contract']['extension']['deployed']=True
            root = Path(tmp); package = root / 'evidence/build/telemetry-layer.zip'; package.parent.mkdir(parents=True); package.write_bytes(b'layer-fixture')
            client = Client(); first = deploy_layer(root, full_config, client, 'source')
            self.assertNotIn('Location', first['content']); self.assertNotIn('presigned-secret', json.dumps(first))
            self.assertEqual(deploy_layer(root, full_config, client, 'source'), first); self.assertEqual(client.calls, 1)
            expected = function_config(full_config, 1769, 'a'*64, first['arn'], first['package_sha256'])
            actual = dict(expected, Layers=[{'Arn': first['arn']}], CodeSha256=base64.b64encode(bytes.fromhex('a'*64)).decode())
            validate_function(actual, expected, 'a'*64)
            actual['Layers'] = []
            with self.assertRaisesRegex(ValueError, 'Layers'):
                validate_function(actual, expected, 'a'*64)

    def test_cloudwatch_profile_deploys_functions_without_any_layer_api(self):
        import base64
        import hashlib
        from unittest.mock import patch
        from controller import deploy
        class Missing(Exception):pass
        class Client:
            class exceptions:ResourceNotFoundException=Missing
            def __init__(self):self.functions={};self.created=[]
            def __getattr__(self,name):raise AssertionError('Unexpected AWS API: '+name)
            def get_function_configuration(self,FunctionName,**kwargs):
                if FunctionName not in self.functions:raise Missing()
                return self.functions[FunctionName]
            def create_function(self,**kwargs):
                self.assert_no_layer(kwargs)
                actual={k:v for k,v in kwargs.items() if k not in ('Code','Publish','Tags')}
                actual.update(FunctionArn='arn:owned:'+kwargs['FunctionName'],Version='1',
                    CodeSha256=base64.b64encode(hashlib.sha256(kwargs['Code']['ZipFile']).digest()).decode())
                self.functions[kwargs['FunctionName']]=actual;self.created.append(kwargs)
                return {'Version':'1'}
            def assert_no_layer(self,kwargs):
                if kwargs['Layers'] or kwargs['Environment']['Variables']['TELEMETRY_BUILD_ID']:
                    raise AssertionError('Layer leaked into CloudWatch-only function')
            def get_waiter(self,name):return self
            def wait(self,**kwargs):pass
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);package=root/'evidence/build/worker.zip';package.parent.mkdir(parents=True);package.write_bytes(b'worker')
            freeze=root/'evidence/source/freeze.json';freeze.parent.mkdir(parents=True);freeze.write_text('{"status":"FROZEN"}\n')
            from actions import digest
            (root/'evidence/build/manifest.json').write_text(json.dumps({'source_freeze_sha256':digest(freeze),
                'package_sha256':digest(package),'telemetry_layer_sha256':None}))
            legacy_index=root/'evidence/deployment/index.json';legacy_index.parent.mkdir(parents=True);legacy_index.write_text('{"legacy_receipt":"preserve"}\n')
            client=Client()
            with patch('controller.verify_sources',return_value=digest(freeze)),patch('controller.session_clients',return_value=(None,client,None,{'Account':self.cloudwatch['aws']['account']})):
                result=deploy(root,self.cloudwatch)
            self.assertEqual(len(client.created),4)
            self.assertEqual(result['telemetry_extension_status'],'NOT_DEPLOYED')
            index=json.loads(result['artifact_paths'][0].read_text())
            self.assertEqual(json.loads(legacy_index.read_text()),{'legacy_receipt':'preserve'})
            self.assertIsNone(index['telemetry_layer'])
            self.assertTrue(all(r['telemetry_layer_arn'] is None and r['telemetry_layer_sha256'] is None for r in index['functions']))
            self.assertFalse((root/'evidence/deployment/telemetry-layer-publish-started.json').exists())

    def test_cloudwatch_request_has_null_telemetry_identity_and_keeps_worker_trace(self):
        from controller import build_request
        from actions import digest
        from unittest.mock import patch
        def existing_or_worker(path):
            if Path(path).name=='telemetry-layer.zip':raise AssertionError('Unused layer cannot become request identity')
            return 'a'*64 if Path(path).name=='worker.zip' else digest(path)
        with patch('controller.digest',side_effect=existing_or_worker):
            request=build_request(ROOT,self.cloudwatch,'readiness',cells(self.cloudwatch,'readiness')[0],'a')
        self.assertIsNone(request['expected_identities']['telemetry'])
        self.assertTrue(request['trace_enabled'])
        self.assertEqual(request['preinvoke_snapshot']['plan_fingerprint']['version'],'canonical-input-files-v2')

    def test_reference_json_reader_uses_one_bounded_verified_snapshot(self):
        import hashlib
        from controller import MAX_REFERENCE_JSON_BYTES, read_reference_json
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'reference.json'
            raw=b'{"rows":[{"x":1}],"tie_groups":[]}'
            path.write_bytes(raw)
            parsed,text,digest_value=read_reference_json(path)
            self.assertEqual(parsed,{'rows':[{'x':1}],'tie_groups':[]})
            self.assertEqual(text,raw.decode('utf-8'))
            self.assertEqual(digest_value,hashlib.sha256(raw).hexdigest())
            path.write_bytes(b' '*(MAX_REFERENCE_JSON_BYTES+1))
            with self.assertRaisesRegex(ValueError,'REFERENCE_TOO_LARGE'):
                read_reference_json(path)

    def test_cloudwatch_cleanup_never_calls_layer_api(self):
        from controller import cleanup,deploy_layer,function_config
        from unittest.mock import patch
        import copy
        class Client:
            def __getattr__(self,name):raise AssertionError('Layer API forbidden: '+name)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);freeze=root/'evidence/source/freeze.json';freeze.parent.mkdir(parents=True);freeze.write_text('{"status":"FROZEN"}\n')
            package=root/'evidence/build/worker.zip';package.parent.mkdir(parents=True);package.write_bytes(b'worker')
            from actions import digest
            manifest=root/'evidence/build/manifest.json';manifest.write_text(json.dumps({'source_freeze_sha256':digest(freeze),
                'package_sha256':digest(package),'telemetry_layer_sha256':None}))
            from deployment_generation import resolve_generation
            cleanup_config=copy.deepcopy(self.cloudwatch);cleanup_config['matrix']['memory_mb']=[]
            generation=resolve_generation(root,cleanup_config,package)
            atomic_create_json(generation.directory/'index.json',{'schema_version':1,'account':self.cloudwatch['aws']['account'],'generation':{
                'source_freeze_sha256':generation.source_freeze_sha256,'build_manifest_sha256':generation.build_manifest_sha256,
                'worker_package_sha256':generation.worker_package_sha256,'telemetry_layer_sha256':None,
                'function_prefix':generation.function_prefix},'functions':[],'telemetry_layer':None})
            client=Client()
            self.assertIsNone(deploy_layer(root,self.cloudwatch,client,'source'))
            with patch('controller.session_clients',return_value=(None,client,None,None)):
                result=cleanup(root,cleanup_config)
            self.assertEqual(result['telemetry_extension_status'],'NOT_DEPLOYED_NO_LAYER_API_CALLED')
            with self.assertRaisesRegex(ValueError,'CLOUDWATCH_ONLY_LAYER_MUST_BE_ABSENT'):
                function_config(self.cloudwatch,1769,'a'*64,'arn:unexpected','b'*64)

    def test_shared_budget_counts_original_and_variant_dispatches_once(self):
        from controller import shared_dispatch_count,ledger_path
        from actions import append_jsonl
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);variant=root/'variant';variant.mkdir()
            base={'attempt_ceiling':15584,'blocks':{'readiness':{},'reserve':{}}}
            atomic_create_json(root/'config/campaign.json',base)
            config=dict(base,related_campaign_roots=['..','..','.'])
            for folder,block,attempt in ((root,'readiness','base-a'),(root,'reserve','base-b'),(variant,'readiness','variant-a')):
                append_jsonl(ledger_path(folder,block),{'record_type':'DISPATCH','attempt_id':attempt})
                append_jsonl(ledger_path(folder,block),{'record_type':'OUTCOME','attempt_id':attempt})
            self.assertEqual(shared_dispatch_count(variant,config),3)
            self.assertEqual(shared_dispatch_count(root,base),2)

    def test_status_reports_local_ledgers_when_shared_budget_approval_is_unresolved(self):
        from campaign import current_status
        from actions import append_jsonl
        from controller import ledger_path
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); config={'campaign_id':'r10-test','blocks':{'readiness':{},'reserve':{}}}
            append_jsonl(ledger_path(root,'readiness'),{'record_type':'DISPATCH','attempt_id':'a1'})
            with patch('controller.shared_budget_summary',side_effect=ValueError('BUDGET_APPROVAL_MISSING')):
                result=current_status(root,config)
            self.assertEqual(result['shared_budget']['status'],'UNRESOLVED_FAIL_CLOSED')
            self.assertEqual(result['shared_budget']['error'],'BUDGET_APPROVAL_MISSING')
            self.assertEqual(result['blocks']['readiness']['dispatches'],1)
            self.assertEqual(result['blocks']['readiness']['pending'],['a1'])
            self.assertEqual(result['blocks']['reserve']['status'],'SEALED')

    def test_cloudwatch_resource_contract_requires_explicitly_undeployed_extension(self):
        from campaign import telemetry_resource_contract
        import copy
        config=copy.deepcopy(self.cloudwatch)
        self.assertFalse(telemetry_resource_contract(config)['extension']['deployed'])
        config['telemetry_resource_contract']['extension']['deployed']=True
        with self.assertRaisesRegex(ValueError,'TELEMETRY_EXTENSION_DEPLOYMENT_SCOPE_MISMATCH'):
            telemetry_resource_contract(config)

    def test_telemetry_contract_hash_binds_both_budget_manifests(self):
        import copy
        from campaign import telemetry_resource_contract
        changed=copy.deepcopy(self.config)
        changed['telemetry_allocation_contract']['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'TELEMETRY_ALLOCATION_CONTRACT_MISSING_OR_CHANGED'):
            telemetry_resource_contract(changed)

    def test_late_report_reconciles_without_reinvoking(self):
        from controller import reconcile_platform_report
        from unittest.mock import patch
        class Logs:
            calls = 0
            def filter_log_events(self, **kwargs):
                self.calls += 1
                message = 'REPORT RequestId: request\tDuration: 3 ms\tBilled Duration: 4 ms\tMemory Size: 1769 MB\tMax Memory Used: 100 MB'
                return {'events': [] if self.calls == 1 else [{'eventId': 'one', 'message': message}]}
        with tempfile.TemporaryDirectory() as tmp, patch('controller.time.sleep'):
            root = Path(tmp); client = Logs()
            value = reconcile_platform_report(root, self.config, root, {'attempt_id': 'a', 'dispatch_started_utc_ns': 10**12,
                                              'deployment_identity': {'function_name': 'fixture-g123456789abc-ab12cd34-m1769'}},
                                              1769, 'request', '', logs_client=client)
            self.assertTrue(value['join_complete']); self.assertEqual(client.calls, 2)
            self.assertEqual(len(list(root.rglob('poll-*.json'))), 2)

    def test_missing_report_remains_pending(self):
        from controller import reconcile_platform_report
        from unittest.mock import patch
        class Logs:
            def filter_log_events(self, **kwargs): return {'events': []}
        with tempfile.TemporaryDirectory() as tmp, patch('controller.time.sleep'):
            with self.assertRaisesRegex(RuntimeError, 'REPORT_PENDING'):
                reconcile_platform_report(Path(tmp), self.config, Path(tmp), {'attempt_id': 'a', 'dispatch_started_utc_ns': 10**12,
                                          'deployment_identity': {'function_name': 'fixture-g123456789abc-ab12cd34-m1769'}},
                                          1769, 'request', '', logs_client=Logs())

    def test_spill_headroom_is_prior_measured_and_frozen_per_block(self):
        from controller import storage_guard_catalog
        from actions import append_jsonl
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); ledger = root / 'evidence/raw/readiness.jsonl'
            row = {'record_type': 'OUTCOME', 'qualification': {'identity_complete': True},
                'observation': {'spec': {'query': 'Q9', 'scale_factor': 10, 'target_partitions': 2},
                    'nodes': [{'node_id': 1, 'metrics': [{'variant': 'SpilledBytes', 'unit': 'bytes',
                        'availability': 'MEASURED', 'value': str(100*1024**2), 'partition_id': 0, 'labels': []}]}]}}
            append_jsonl(ledger, row); first = storage_guard_catalog(root, 'discovery')
            self.assertEqual(first['allowance_bytes']['Q9-sf10-n2'], 150*1024**2)
            row['observation']['nodes'][0]['metrics'][0]['value'] = str(200*1024**2); append_jsonl(ledger, row)
            self.assertEqual(storage_guard_catalog(root, 'discovery'), first)

    def test_engine_pool_limit_is_typed_infeasibility_distinct_from_oom(self):
        from controller import cell_terminal_states
        records = []
        for identity in ('one', 'two'):
            records.extend([{'record_type': 'DISPATCH', 'cell_id': 'c', 'attempt_id': identity},
                {'record_type': 'OUTCOME', 'cell_id': 'c', 'attempt_id': identity, 'cohort': 'excluded',
                 'observation': {'failure': {'category': 'ENGINE_MEMORY_EXHAUSTED'}},
                 'qualification': {'identity_complete': True, 'platform_join_complete': True, 'benchmark_eligible': False}}])
        result = cell_terminal_states({'conditioning': 0, 'retained': 1, 'cap': 2}, [{'cell_id': 'c'}], records)['c']
        self.assertEqual(result['feasibility_status'], 'CONFIRMED_INFEASIBLE_IN_CAPTURE')
        self.assertEqual(result['failure_counts'], {'ENGINE_MEMORY_EXHAUSTED': 2})

    def test_local_storage_failure_is_preserved_and_qualifies_resource_infeasibility(self):
        from controller import cell_terminal_states
        records = []
        for identity in ('one', 'two'):
            records.extend([{'record_type': 'DISPATCH', 'cell_id': 'c', 'attempt_id': identity},
                {'record_type': 'OUTCOME', 'cell_id': 'c', 'attempt_id': identity, 'cohort': 'excluded',
                 'observation': {'failure': {'category': 'LOCAL_STORAGE_EXHAUSTED'}},
                 'qualification': {'identity_complete': True, 'platform_join_complete': True, 'benchmark_eligible': False}}])
        result = cell_terminal_states({'conditioning': 0, 'retained': 1, 'cap': 2}, [{'cell_id': 'c'}], records)['c']
        self.assertEqual(result['feasibility_status'], 'CONFIRMED_INFEASIBLE_IN_CAPTURE')
        self.assertEqual(result['failure_counts'], {'LOCAL_STORAGE_EXHAUSTED': 2})

    def test_verification_gate_binds_source_bytes_and_file_set(self):
        from campaign import source_identity, require_verified_sources
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); (root/'config').mkdir(); (root/'config/campaign.json').write_text('{}')
            (root/'src').mkdir(); source = root/'src/lib.rs'; source.write_text('original')
            def checked(directory):
                path = directory/'verified-source-identity.json'; atomic_create_json(path, source_identity(root))
                return {'artifact_paths': [path]}
            receipt = run_action(root, 'verify-local', ['python', 'verify'], checked)
            mark_gate(root, 'verify-local', receipt)
            self.assertEqual(require_verified_sources(root), source_identity(root))
            source.write_text('changed')
            with self.assertRaisesRegex(ValueError, 'LOCAL_VERIFICATION_STALE_SOURCE'):
                require_verified_sources(root)
            source.write_text('original'); added = root/'src/new.rs'; added.write_text('new')
            with self.assertRaisesRegex(ValueError, 'LOCAL_VERIFICATION_STALE_SOURCE'):
                require_verified_sources(root)
            added.unlink(); source.unlink()
            with self.assertRaisesRegex(ValueError, 'LOCAL_VERIFICATION_STALE_SOURCE'):
                require_verified_sources(root)

    def test_local_verification_records_pending_approvals_but_release_closure_stays_strict(self):
        from campaign import source_identity
        from archive import source_paths
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'config').mkdir()
            config={'shared_budget_amendment':{'approval_path':'evidence/receipts/approvals/readiness.json','approval_sha256':'a'*64},
                    'local_archive_cache':{'mode':'s3_durable_bounded','approval_path':'evidence/receipts/approvals/cache.json','approval_sha256':'b'*64}}
            atomic_create_json(root/'config/campaign.json',config)
            with self.assertRaisesRegex(ValueError,'SOURCE_APPROVAL_BYTES_MISSING:shared_budget_amendment'):
                source_paths(root)
            identity=source_identity(root,allow_pending_approvals=True)
            self.assertEqual([row['name'] for row in identity['pending_approval_references']],
                             ['shared_budget_amendment','local_archive_cache'])
            self.assertTrue(all(row['status']=='APPROVAL_BYTES_MISSING_LOCAL_VERIFICATION_ONLY'
                                for row in identity['pending_approval_references']))

    def test_verification_without_source_identity_is_not_build_eligible(self):
        from campaign import require_verified_sources
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); (root/'config').mkdir(); (root/'config/campaign.json').write_text('{}')
            receipt = run_action(root, 'verify-local', ['python', 'verify'], lambda _: {'status': 'OLD_GATE'})
            mark_gate(root, 'verify-local', receipt)
            with self.assertRaisesRegex(ValueError, 'LOCAL_VERIFICATION_SOURCE_IDENTITY_REQUIRED'):
                require_verified_sources(root)

    def test_model_freeze_requires_auxiliary_capture_and_platform_gate(self):
        from campaign import dispatch
        from unittest.mock import patch
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mapping = root / 'evidence/actions/test-action/operator-mapping.json'
            with patch('campaign.require_gate') as gate, patch('campaign.export_block') as export, patch('campaign.subprocess_checked') as command, patch('campaign.current_operator_mapping_path', return_value=mapping) as select_mapping:
                result = dispatch(SimpleNamespace(command='freeze'), root, {}, root / 'action')
            select_mapping.assert_called_once_with(root)
            names = [call.args[1] for call in gate.call_args_list]
            self.assertIn('auxiliary', names); self.assertIn('platform-auxiliary', names)
            self.assertIn('auxiliary', [call.args[1] for call in export.call_args_list])
            argv = command.call_args.args[0]; self.assertIn('--aux-input', argv)
            self.assertIn(root / 'evidence/derived/auxiliary.jsonl', result['artifact_paths'])

    def test_gate_checks_outputs_and_real_terminal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); (root/'config').mkdir(); (root/'config/campaign.json').write_text('{}')
            output = root/'result.json'; atomic_create_json(output, {'done': True})
            receipt = run_action(root, 'test', ['python', 'test'], lambda _: {'artifact_paths': [output]})
            mark_gate(root, 'test', receipt); require_gate(root, 'test')
            output.write_text('{}')
            with self.assertRaisesRegex(ValueError, 'GATE_OUTPUT_CHANGED'):
                require_gate(root, 'test')

    def test_copied_reference_coverage_qualifies_only_variant_local_bytes(self):
        from campaign import dispatch
        from actions import digest
        from types import SimpleNamespace
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'variant'
            refs = root / 'evidence/references'; refs.mkdir(parents=True)
            records = []
            for query in self.config['matrix']['queries']:
                for scale in self.config['matrix']['scale_factors']:
                    name = f'{query}-SF{scale}.json'
                    reference = refs / name
                    reference.write_text(json.dumps({'oracle': {'source': 'actual_local_execution'}}))
                    records.append({'query': query, 'scale_factor': scale,
                        'status': 'DUCKDB_REFERENCE_GENERATED', 'path': str(Path(tmp) / 'original' / name),
                        'sha256': digest(reference)})
            coverage = refs / 'coverage.json'
            coverage.write_text(json.dumps({'generated': 20, 'records': records}))
            original_coverage = coverage.read_bytes()
            with patch('campaign.require_gate'), patch('campaign.subprocess_checked', side_effect=AssertionError('Oracle must not rerun')):
                result = dispatch(SimpleNamespace(command='references'), root, self.config, root / 'action')
            self.assertEqual(coverage.read_bytes(), original_coverage)
            self.assertEqual(len(result['artifact_paths']), 21)
            self.assertTrue(all(path.is_relative_to(root) for path in result['artifact_paths']))
            self.assertEqual(result['reference_reuse'][0]['original_path'], records[0]['path'])
            (refs / Path(records[0]['path']).name).write_text('{}')
            with patch('campaign.require_gate'), self.assertRaisesRegex(ValueError, 'REFERENCE_COVERAGE_IDENTITY_MISMATCH'):
                dispatch(SimpleNamespace(command='references'), root, self.config, root / 'action')

    def test_close_snapshots_canonical_parent_journal_inside_variant_archive(self):
        from campaign import dispatch
        from types import SimpleNamespace
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); root = parent / 'variant'
            (root / 'evidence/actions').mkdir(parents=True)
            journal = parent / 'ENGINEERING-JOURNAL.md'; journal.write_text('# One canonical journal\n')
            cfg = {'blocks': {}, 'documentation': {'canonical_journal': '../ENGINEERING-JOURNAL.md'}}
            index = root / 'evidence/qualification/supplemental-archive-index-v1.json'
            index.parent.mkdir(parents=True, exist_ok=True)
            index_raw = json.dumps({'schema_version': 1,
                'kind': 'SUPPLEMENTAL_PUBLIC_Q_ARTIFACT_INDEX_V1', 'artifacts': []},
                sort_keys=True).encode() + b'\n'
            index.write_bytes(index_raw)
            args = SimpleNamespace(command='close',
                _supplemental_q_index_sha256=hashlib.sha256(index_raw).hexdigest())
            def fake_create_manifest(manifest_root, includes, output, **kwargs):
                files = []
                for included in includes:
                    included = Path(included)
                    paths = sorted(included.rglob('*')) if included.is_dir() else [included]
                    for path in paths:
                        if not path.is_file():
                            continue
                        raw = path.read_bytes()
                        files.append({'path': path.relative_to(manifest_root).as_posix(),
                                      'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()})
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps({'files': files}, sort_keys=True) + '\n')
            with patch('campaign.require_gate'), patch('campaign.create_manifest', side_effect=fake_create_manifest) as create, patch('campaign.verify_manifest'):
                dispatch(args, root, cfg, root / 'action')
            snapshot = root / 'evidence/closure/journal-at-close.json'
            saved = json.loads(snapshot.read_text())
            self.assertEqual(saved['text'], journal.read_text())
            self.assertEqual(saved['source_path'], '../ENGINEERING-JOURNAL.md')
            self.assertIn(snapshot, create.call_args.args[1])
            self.assertNotIn(journal, create.call_args.args[1])


if __name__ == '__main__':
    unittest.main()


class VersionedOperatorMappingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for rel in ("config", "evidence/actions", "evidence/gates", "evidence/build", "evidence/source", "evidence/validation"):
            (self.root / rel).mkdir(parents=True, exist_ok=True)
        (self.root / "config/campaign.json").write_text("{}\n")
        self.action_id = "a" * 32
        self.old = self.root / "evidence/validation/operator-mapping.json"
        self.old.write_bytes(b"immutable legacy mapping bytes\n")
        self.expected_old = self.old.read_bytes()
        freeze_raw = b'{"artifacts":[]}\n'
        freeze_path = self.root / "evidence/source/freeze.json"
        freeze_path.write_bytes(freeze_raw)
        build = {"package_sha256": "b" * 64,
                 "source_freeze_sha256": hashlib.sha256(freeze_raw).hexdigest()}
        build_path = self.root / "evidence/build/manifest.json"
        build_path.write_text(json.dumps(build, sort_keys=True) + "\n")
        self._install_simple_gate("freeze-source", "c" * 32,
                                  "evidence/source/freeze.json", freeze_path)
        self._install_simple_gate("build", "d" * 32,
                                  "evidence/build/manifest.json", build_path)

        self.action_dir = self.root / "evidence/actions" / self.action_id
        self.action_dir.mkdir(parents=True)
        self.mapping_path = self.action_dir / "operator-mapping.json"
        mapping = {
            "schema_version": 3,
            "status": "VALIDATED_NATIVE_EXTRACTION",
            "build_sha256": "b" * 64,
            "mapping_version": "datafusion50.3-native-work-v1",
            "source_identities": [
                {"path": str(self.root / "vendor/a.rs"), "sha256": "1" * 64},
                {"path": str(self.root / "vendor/b.rs"), "sha256": "2" * 64},
            ],
            "supported_operators": {"HashJoinExec": {"family": "join", "variant": "Time", "native_name": "join_time"}},
            "operators_without_supported_metric": [],
            "examples": [],
            "calibration_observations_sha256": "3" * 64,
            "semantics": "bounded test mapping",
            "unknown_nodes": "retained",
        }
        mapping["mapping_sha256"] = semantic_digest(mapping)
        self.mapping = mapping
        self.mapping_path.write_text(json.dumps(mapping, sort_keys=True) + "\n")
        self._install_mapping_gate([self._output_row(self.mapping_path)])

    def tearDown(self):
        self.tmp.cleanup()

    def _output_row(self, path):
        raw = path.read_bytes()
        return {"path": path.relative_to(self.root).as_posix(), "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest()}

    def _install_simple_gate(self, name, action_id, rel, output_path):
        action_dir = self.root / "evidence/actions" / action_id
        action_dir.mkdir(parents=True)
        receipt = {"action_id": action_id, "operation": name, "status": "SUCCEEDED",
                   "inputs": [], "outputs": [self._output_row(output_path)]}
        terminal = action_dir / "terminal.json"
        terminal.write_text(json.dumps(receipt, sort_keys=True) + "\n")
        self._write_gate(name, terminal, action_id)

    def _install_mapping_gate(self, outputs):
        receipt = {"action_id": self.action_id, "operation": "operator-mapping",
                   "status": "SUCCEEDED", "inputs": [], "outputs": outputs}
        terminal = self.action_dir / "terminal.json"
        terminal.write_text(json.dumps(receipt, sort_keys=True) + "\n")
        self._write_gate("operator-mapping", terminal, self.action_id)

    def _write_gate(self, name, terminal, action_id):
        gate = {"name": name,
                "receipt_path": f"evidence/actions/{action_id}/terminal.json",
                "receipt_sha256": hashlib.sha256(terminal.read_bytes()).hexdigest(),
                "config_sha256": campaign.digest(self.root / "config/campaign.json")}
        (self.root / "evidence/gates" / f"{name}.json").write_text(
            json.dumps(gate, sort_keys=True) + "\n")

    def _resolve_with_source_validator_stub(self):
        with patch.object(campaign, "require_pinned_operator_mapping_sources") as validate_sources:
            result = campaign.current_operator_mapping_path(self.root)
            validate_sources.assert_called_once_with(self.root.resolve(), self.mapping)
        return result

    def test_selects_current_action_output_and_preserves_old_fixed_file(self):
        selected = self._resolve_with_source_validator_stub()
        self.assertEqual(selected.resolve(), self.mapping_path.resolve())
        self.assertEqual(self.old.read_bytes(), self.expected_old)

    def test_stale_gate_output_refuses(self):
        self.mapping_path.write_bytes(b"changed after successful receipt\n")
        with self.assertRaisesRegex(ValueError, "GATE_OUTPUT_CHANGED"):
            campaign.current_operator_mapping_path(self.root)
        self.assertEqual(self.old.read_bytes(), self.expected_old)

    def test_multiple_action_local_mapping_outputs_refuse(self):
        self._install_mapping_gate([self._output_row(self.mapping_path), self._output_row(self.mapping_path)])
        with patch.object(campaign, "require_pinned_operator_mapping_sources"):
            with self.assertRaisesRegex(ValueError, "OPERATOR_MAPPING_OUTPUT_CARDINALITY"):
                campaign.current_operator_mapping_path(self.root)

    def test_output_from_a_different_action_refuses_without_legacy_fallback(self):
        other = self.root / "evidence/actions" / ("e" * 32) / "operator-mapping.json"
        other.parent.mkdir(parents=True)
        other.write_bytes(self.mapping_path.read_bytes())
        self._install_mapping_gate([self._output_row(other)])
        with patch.object(campaign, "require_pinned_operator_mapping_sources"):
            with self.assertRaisesRegex(ValueError, "OPERATOR_MAPPING_OUTPUT_CARDINALITY"):
                campaign.current_operator_mapping_path(self.root)
        self.assertEqual(self.old.read_bytes(), self.expected_old)

    def test_mapping_must_match_current_build_even_with_valid_self_hash(self):
        self.mapping["build_sha256"] = "f" * 64
        unsigned = {key: value for key, value in self.mapping.items() if key != "mapping_sha256"}
        self.mapping["mapping_sha256"] = semantic_digest(unsigned)
        self.mapping_path.write_text(json.dumps(self.mapping, sort_keys=True) + "\n")
        self._install_mapping_gate([self._output_row(self.mapping_path)])
        with patch.object(campaign, "require_pinned_operator_mapping_sources"):
            with self.assertRaisesRegex(ValueError, "OPERATOR_MAPPING_CURRENT_BUILD_MISMATCH"):
                campaign.current_operator_mapping_path(self.root)

    def test_self_hash_must_be_valid_before_source_check(self):
        self.mapping["mapping_sha256"] = "0" * 64
        self.mapping_path.write_text(json.dumps(self.mapping, sort_keys=True) + "\n")
        self._install_mapping_gate([self._output_row(self.mapping_path)])
        with patch.object(campaign, "require_pinned_operator_mapping_sources"):
            with self.assertRaisesRegex(ValueError, "OPERATOR_MAPPING_SELF_HASH_MISMATCH"):
                campaign.current_operator_mapping_path(self.root)

    def test_campaign_copy_only_writes_and_reads_action_local_map(self):
        source = SOURCE.read_text()
        self.assertIn("mapping_path = Path(directory) / 'operator-mapping.json'", source)
        self.assertIn("mapping = current_operator_mapping_path(root)", source)
        self.assertNotIn("'--output', 'evidence/validation/operator-mapping.json'", source)
        self.assertNotIn("mapping = root / 'evidence/validation/operator-mapping.json'", source)


class QualifiedRuntime99ControllerBuildTests(unittest.TestCase):
    SCHEMA_FIXTURE_MANIFEST_SHA256 = '2e99ea0ff4e7625c3a3226c39e39ad7954b712033bfaeb562adb2403590cdd15'
    SCHEMA_FIXTURE_FILES = {
        'Q/recorder-backpressure-review-20261109-v1/activation-v11/strict-preflight-result-v3.json': (36969, 'c85993c33958d90f7e29e380da768d1b7e7b1ece11ba8316b8c27e8c1b541923'),
        'Q/recorder-backpressure-review-20261109-v1/stage-manifest-v11-v3.json': (17940, 'eecfbe85971a688468001084c49db2b5fa09795adde227c3be5f834401787216'),
        'evidence/deployment/generations/99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084/2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b/index.json': (13755, 'ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee'),
        'evidence/qualification/bounded-async-chunk-commit-v1/hosted-native-build-v1/workflow-v1/toolchain/root-reviewed-toolchain-manifest-v1.json': (3769, 'a21082bb0152134af4898044016841e4696e7018ae6795b3d64a5f5fbcd58eb9'),
        'evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v1/runtime99-parent-v1/build-manifest.json': (12278, '2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b'),
        'evidence/source/objects/99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084': (15144781, '99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084'),
        'python/current_native_qualification_transition.py': (81611, 'a0dfef7f96a617f6e7f53fdbb42c23dc4051c5172fe88123ef1fcd2dc96fc4d5'),
        'python/hosted_native_adoption/hosted_native_adoption_candidate.py': (24400, 'fc7fd844caa1831418e8826042551e574c85de5c493b90e24ddf93c3eca23a4b'),
    }
    PREFLIGHT_REL = 'Q/recorder-backpressure-review-20261109-v1/activation-v11/strict-preflight-result-v3.json'
    PARENT = {
        'source_freeze_sha256': '99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084',
        'build_manifest_sha256': '2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b',
        'deployment_index_sha256': 'ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee',
        'worker_package_sha256': 'abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad',
        'telemetry_layer_sha256': 'eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a',
        'function_prefix': 'harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75',
    }
    AUTHORITY = 'a' * 64

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='qualified-runtime99-controller-build-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def _parent_build(self):
        artifact_dir = 'evidence/build/artifacts/7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d'
        return {
            'schema_version': 5, 'architecture': 'x86_64',
            'source_freeze_sha256': self.PARENT['source_freeze_sha256'],
            'previous_build_manifest_sha256': 'e2a178a23c76b881cfd607a17c5a8d742ef9e7222ff8b79c5bbd5b83d15e0cfb',
            'controller_transition': {'authority_sha256': 'f' * 64,
                                     'parent_build_sha256': 'e2a178a23c76b881cfd607a17c5a8d742ef9e7222ff8b79c5bbd5b83d15e0cfb'},
            'package_sha256': self.PARENT['worker_package_sha256'],
            'telemetry_layer_sha256': self.PARENT['telemetry_layer_sha256'],
            'bootstrap_sha256': 'b' * 64, 'extension_sha256': 'c' * 64,
            'launcher_sha256': 'd' * 64, 'launcher_source_sha256': 'e' * 64,
            'launcher_license_sha256': 'f' * 64,
            'worker_package_path': artifact_dir + '/worker.zip',
            'telemetry_layer_path': artifact_dir + '/telemetry-layer.zip',
            'lambda_dir': artifact_dir + '/lambda',
            'build_toolchain': {'host_target': 'x86_64-unknown-linux-gnu'},
            'hosted_toolchain_manifest_ref': {
                'path': 'evidence/qualification/hosted-toolchain.json', 'bytes': 12, 'sha256': '1' * 64},
        }

    def _parent_freeze(self, source):
        from actions import digest
        return {'schema_version': 3, 'status': 'FROZEN', 'artifacts': [{
            'path': 'src/worker.rs', 'bytes': source.stat().st_size, 'sha256': digest(source),
            'archived_path': 'evidence/source/objects/' + digest(source)}]}

    def _write_real_schema_prefreeze_fixture(self, root, *, bad_binding=False):
        import hashlib
        import shutil
        from actions import digest
        cap_root = ROOT
        q_root = cap_root / 'Q/qualified-runtime99-controller-build-candidate-20261110-v3'
        manifest_path = q_root / 'fixture-manifest.json'
        manifest_raw = manifest_path.read_bytes()
        if hashlib.sha256(manifest_raw).hexdigest() != self.SCHEMA_FIXTURE_MANIFEST_SHA256:
            raise AssertionError('RUNTIME99_SCHEMA_FIXTURE_MANIFEST_HASH')
        manifest = json.loads(manifest_raw)
        if (manifest.get('schema') != 'qualified-runtime99-real-schema-fixture-manifest-v2'
                or manifest.get('fixture_only') is not True):
            raise AssertionError('RUNTIME99_SCHEMA_FIXTURE_MANIFEST_STATE')
        rows = manifest.get('files')
        expected = [{'path': path, 'bytes': size, 'sha256': sha}
                    for path, (size, sha) in sorted(self.SCHEMA_FIXTURE_FILES.items())]
        if rows != expected or len(rows) != 8:
            raise AssertionError('RUNTIME99_SCHEMA_FIXTURE_FILE_SET')
        fixture_root = q_root / 'fixtures/source-layout'
        for row in rows:
            rel = row['path']
            parts = Path(rel).parts
            if (not rel or Path(rel).is_absolute() or '\\' in rel
                    or any(part in ('', '.', '..') for part in parts)):
                raise AssertionError('RUNTIME99_SCHEMA_FIXTURE_UNSAFE_PATH:' + rel)
            source = fixture_root
            for part in parts:
                source = source / part
                if source.is_symlink():
                    raise AssertionError('RUNTIME99_SCHEMA_FIXTURE_SYMLINK:' + rel)
            raw = source.read_bytes()
            if len(raw) != row['bytes'] or hashlib.sha256(raw).hexdigest() != row['sha256']:
                raise AssertionError('RUNTIME99_SCHEMA_FIXTURE_FILE_HASH:' + rel)
            destination = root / rel
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(raw)
        preflight_path = root / self.PREFLIGHT_REL
        preflight_raw = preflight_path.read_bytes()
        preflight = json.loads(preflight_raw)
        preflight_ref = {'path': self.PREFLIGHT_REL, 'bytes': len(preflight_raw), 'sha256': digest(preflight_path)}
        review_rel = 'Q/test-fixtures/prefreeze-review.json'
        review_path = root / review_rel; review_path.parent.mkdir(parents=True, exist_ok=True)
        source_paths = list(preflight['source_patch_paths'])
        review = {
            'schema': 'runtime99-controller-prefreeze-source-plan-root-review-v1',
            'status': 'ROOT_REVIEWED_RUNTIME99_CONTROLLER_PREFREEZE_SOURCE_PLAN',
            'reviewed_by': 'test-fixture-not-an-approval', 'fixture_only': True,
            'parent_runtime': preflight['runtime_parent'],
            'allowed_source_paths': source_paths if not bad_binding else [],
            'source_patch_map': preflight['source_patch_map'],
            'native_parent_proof_refs': preflight['prior_native_proof_refs'],
            'staged_manifest_ref': preflight['staged_manifest_ref'],
            'preflight_result_ref': preflight_ref,
            'campaign_admission': False, 'deployment_authorized': False,
            'dispatch_authorized': False, 'query_invoked': False,
        }
        review_raw = (json.dumps(review, sort_keys=True, separators=(',', ':')) + '\n').encode()
        review_path.write_bytes(review_raw)
        bridge = {
            'status': 'ROOT_REVIEWED_RUNTIME99_PREFREEZE_SOURCE_PLAN_VERIFIED_NOT_ADMISSION',
            'source_patch_paths': source_paths, 'source_patch_map': preflight['source_patch_map'],
            'review_ref': {'path': review_rel, 'bytes': len(review_raw), 'sha256': digest(review_path)},
            'campaign_admission': False, 'deployment_authorized': False,
        }
        return preflight, bridge, preflight_ref

    def _load_real_schema_prefreeze(self, root, *, bad_binding=False, prepared=None):
        import importlib.util
        from unittest.mock import patch
        from campaign import _load_qualified_runtime99_controller_preflight
        if prepared is None:
            preflight, bridge, preflight_ref = self._write_real_schema_prefreeze_fixture(
                root, bad_binding=bad_binding)
        else:
            preflight, bridge, preflight_ref = prepared
        real_factory = importlib.util.spec_from_file_location
        def patched_factory(name, location, *args, **kwargs):
            spec = real_factory(name, location, *args, **kwargs)
            if name != 'qualified_runtime99_root_adoption_candidate':
                return spec
            actual_loader = spec.loader
            class BridgeOnlyLoader:
                def create_module(self, module_spec):
                    create = getattr(actual_loader, 'create_module', None)
                    return create(module_spec) if create is not None else None
                def exec_module(self, module):
                    actual_loader.exec_module(module)
                    module.runtime99_controller_source_bridge = lambda root_arg: bridge
            spec.loader = BridgeOnlyLoader()
            return spec
        with patch.object(importlib.util, 'spec_from_file_location', side_effect=patched_factory):
            return _load_qualified_runtime99_controller_preflight(root)

    def test_real_schema_strict_loader_reads_actual_refs_and_index_with_fixture_only_bridge(self):
        gate, proof = self._load_real_schema_prefreeze(self.root)
        self.assertEqual(proof['parent_build'], proof['preflight']['native_artifacts'])
        self.assertEqual(proof['parent_index']['generation']['build_manifest_sha256'],
                         gate.RUNTIME99_SOURCE_PARENT['build_manifest_sha256'])
        self.assertEqual(proof['hosted_toolchain_ref'], proof['parent_build']['hosted_toolchain_manifest_ref'])
        self.assertTrue((self.root / 'Q/test-fixtures/prefreeze-review.json').is_file())
        self.assertIs(proof['preflight']['campaign_admission'], False)

    def test_real_schema_loader_rejects_tampered_refs_and_review_binding(self):
        from actions import digest
        import shutil
        with tempfile.TemporaryDirectory(prefix='runtime99-loader-tamper-') as tmp:
            root = Path(tmp)
            prepared = self._write_real_schema_prefreeze_fixture(root)
            preflight_path = root / self.PREFLIGHT_REL
            preflight_path.write_bytes(preflight_path.read_bytes() + b' ')
            with self.assertRaisesRegex(Exception, 'REF_BYTES'):
                self._load_real_schema_prefreeze(root, prepared=prepared)
        with tempfile.TemporaryDirectory(prefix='runtime99-loader-binding-') as tmp:
            root = Path(tmp)
            prepared = self._write_real_schema_prefreeze_fixture(root, bad_binding=True)
            with self.assertRaisesRegex(RuntimeError, 'QUALIFIED_RUNTIME99_PREFLIGHT_BINDING'):
                self._load_real_schema_prefreeze(root, bad_binding=True, prepared=prepared)
        with tempfile.TemporaryDirectory(prefix='runtime99-loader-missing-index-') as tmp:
            root = Path(tmp)
            prepared = self._write_real_schema_prefreeze_fixture(root)
            preflight = json.loads((root / self.PREFLIGHT_REL).read_bytes())
            (root / preflight['parent_refs']['index']['path']).unlink()
            with self.assertRaisesRegex(Exception, 'REF_FILE'):
                self._load_real_schema_prefreeze(root, prepared=prepared)

    def test_rekey_changes_only_three_expected_fields_and_rejects_wrong_parent(self):
        from campaign import _qualified_runtime99_rekey_manifest
        parent = self._parent_build()
        original = copy.deepcopy(parent)
        result = _qualified_runtime99_rekey_manifest(parent, self.PARENT, '2' * 64, self.AUTHORITY)
        changed = {key for key in set(parent) | set(result) if parent.get(key) != result.get(key)}
        self.assertEqual(changed, {'source_freeze_sha256', 'previous_build_manifest_sha256', 'controller_transition'})
        self.assertEqual(parent, original)
        self.assertEqual(result['source_freeze_sha256'], '2' * 64)
        self.assertEqual(result['previous_build_manifest_sha256'], self.PARENT['build_manifest_sha256'])
        self.assertEqual(result['controller_transition'], {
            'authority_sha256': self.AUTHORITY, 'parent_build_sha256': self.PARENT['build_manifest_sha256']})
        wrong = dict(parent, package_sha256='0' * 64)
        with self.assertRaisesRegex(RuntimeError, 'QUALIFIED_RUNTIME99_REKEY_IDENTITY'):
            _qualified_runtime99_rekey_manifest(wrong, self.PARENT, '2' * 64, self.AUTHORITY)

    def test_compiler_input_closure_requires_exact_paths_sizes_and_hashes(self):
        from actions import digest
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            root = Path(tmp)
            source = root / 'src/worker.rs'
            source.parent.mkdir(parents=True)
            source.write_bytes(b'qualified native compiler input')
            freeze = self._parent_freeze(source)
            class Gate:
                @staticmethod
                def source_rows(value):
                    return {row['path']: {'path': row['path'], 'bytes': row['bytes'], 'sha256': row['sha256']}
                            for row in value['artifacts']}
                @staticmethod
                def _controller_patch_rows(before, after, patches):
                    return sorted(path for path in set(before) | set(after) if before.get(path) != after.get(path))
                @staticmethod
                def verify_changed_source_bytes(*args):
                    return None
            preflight = {'source_patch_map': {}, 'source_patch_paths': []}
            with patch.object(campaign, 'source_paths', return_value=[source]), \
                 patch.object(campaign, 'requires_worker_rebuild', return_value=True):
                inputs, patches = campaign._verify_qualified_runtime99_compiler_closure(
                    root, Gate, preflight, freeze, freeze)
                self.assertEqual(inputs, ['src/worker.rs'])
                self.assertEqual(patches, [])
                source.write_bytes(b'changed native compiler input')
                with self.assertRaisesRegex(RuntimeError, 'QUALIFIED_RUNTIME99_COMPILER_INPUT_CHANGED:src/worker.rs'):
                    campaign._verify_qualified_runtime99_compiler_closure(root, Gate, preflight, freeze, freeze)
                source.write_bytes(b'qualified native compiler input')
                extra = root / 'vendor/new-input.rs'
                extra.parent.mkdir(parents=True)
                extra.write_bytes(b'new compiler input')
                with patch.object(campaign, 'source_paths', return_value=[source, extra]):
                    with self.assertRaisesRegex(RuntimeError, 'QUALIFIED_RUNTIME99_COMPILER_INPUT_SET_CHANGED'):
                        campaign._verify_qualified_runtime99_compiler_closure(root, Gate, preflight, freeze, freeze)

    def test_native_artifact_guard_checks_archives_and_extracted_binaries(self):
        import zipfile
        from actions import digest
        from campaign import _verify_qualified_runtime99_native_artifacts
        root = self.root
        artifact = root / 'evidence/build/artifacts/native/lambda'
        (artifact / 'bootstrap').mkdir(parents=True)
        (artifact / 'telemetry-extension').mkdir(parents=True)
        bootstrap = artifact / 'bootstrap/bootstrap'; bootstrap.write_bytes(b'bootstrap-bytes')
        extension = artifact / 'telemetry-extension/bootstrap'; extension.write_bytes(b'helper-bytes')
        launcher = artifact.parent / 'telemetry-limit-launcher'; launcher.write_bytes(b'launcher-bytes')
        worker_zip = artifact.parent / 'worker.zip'
        with zipfile.ZipFile(worker_zip, 'w') as z:
            z.writestr('bootstrap', b'bootstrap-bytes')
        layer_zip = artifact.parent / 'telemetry-layer.zip'
        with zipfile.ZipFile(layer_zip, 'w') as z:
            z.writestr('extensions/granular-telemetry', b'launcher-bytes')
            z.writestr('granular-telemetry/telemetry-extension', b'helper-bytes')
            z.writestr('granular-telemetry/musl-COPYRIGHT.txt', b'license')
        launcher_source = root / 'src/bin/telemetry_limit_launcher.c'
        launcher_source.parent.mkdir(parents=True); launcher_source.write_bytes(b'launcher source')
        launcher_license = root / 'src/bin/musl-COPYRIGHT.txt'; launcher_license.write_bytes(b'license')
        parent = {
            'worker_package_path': str(worker_zip.relative_to(root)), 'package_sha256': digest(worker_zip),
            'telemetry_layer_path': str(layer_zip.relative_to(root)), 'telemetry_layer_sha256': digest(layer_zip),
            'lambda_dir': str(artifact.relative_to(root)), 'bootstrap_sha256': digest(bootstrap),
            'extension_sha256': digest(extension), 'launcher_sha256': digest(launcher),
            'launcher_source_sha256': digest(launcher_source), 'launcher_license_sha256': digest(launcher_license),
        }
        freeze = {'artifacts': [
            {'path': 'src/bin/telemetry_limit_launcher.c', 'bytes': launcher_source.stat().st_size,
             'sha256': digest(launcher_source)},
            {'path': 'src/bin/musl-COPYRIGHT.txt', 'bytes': launcher_license.stat().st_size,
             'sha256': digest(launcher_license)},
        ]}
        verified = _verify_qualified_runtime99_native_artifacts(root, parent, freeze)
        self.assertEqual(verified['telemetry_helper']['sha256'], digest(extension))
        self.assertEqual(verified['telemetry_launcher']['sha256'], digest(launcher))
        launcher.write_bytes(b'tampered launcher')
        with self.assertRaisesRegex(RuntimeError, 'QUALIFIED_RUNTIME99_LAUNCHER_HASH'):
            _verify_qualified_runtime99_native_artifacts(root, parent, freeze)

    def test_special_build_emits_rekey_and_proof_without_compiling(self):
        from actions import digest
        from campaign import build, _qualified_runtime99_rekey_manifest
        root = self.root
        (root / 'config').mkdir(parents=True)
        (root / 'config/campaign.json').write_text('{}')
        source = root / 'src/worker.rs'; source.parent.mkdir(parents=True); source.write_bytes(b'unchanged compiler input')
        freeze = root / 'evidence/source/freeze.json'; freeze.parent.mkdir(parents=True)
        freeze_doc = self._parent_freeze(source)
        freeze.write_text(json.dumps(freeze_doc, sort_keys=True) + '\n')
        freeze = freeze.resolve()
        source_freeze_sha = digest(freeze)
        verified = {'schema_version': 3, 'source_identity': 'fixture'}
        parent_build = self._parent_build()
        artifact_root = root / parent_build['worker_package_path']
        artifact_root.parent.mkdir(parents=True)
        artifact_root.write_bytes(b'worker package fixture')
        layer_path = root / parent_build['telemetry_layer_path']
        layer_path.write_bytes(b'telemetry layer fixture')
        lambda_root = root / parent_build['lambda_dir']
        (lambda_root / 'bootstrap').mkdir(parents=True)
        (lambda_root / 'telemetry-extension').mkdir(parents=True)
        (lambda_root / 'bootstrap/bootstrap').write_bytes(b'bootstrap fixture')
        (lambda_root / 'telemetry-extension/bootstrap').write_bytes(b'helper fixture')
        (lambda_root.parent / 'telemetry-limit-launcher').write_bytes(b'launcher fixture')
        class Gate:
            RUNTIME99_SOURCE_PARENT = QualifiedRuntime99ControllerBuildTests.PARENT
            RUNTIME99_SOURCE_AUTHORITY_SHA256 = QualifiedRuntime99ControllerBuildTests.AUTHORITY
            @staticmethod
            def source_rows(value):
                return {row['path']: {'path': row['path'], 'bytes': row['bytes'], 'sha256': row['sha256']}
                        for row in value['artifacts']}
            @staticmethod
            def _controller_patch_rows(before, after, patches):
                return sorted(path for path in set(before) | set(after) if before.get(path) != after.get(path))
            @staticmethod
            def verify_changed_source_bytes(*args):
                return None
            @staticmethod
            def read_json(root, ref, cap):
                path = Path(root) / ref['path']; raw = path.read_bytes()
                if len(raw) != ref['bytes'] or digest(path) != ref['sha256']:
                    raise AssertionError('strict freeze ref mismatch')
                return json.loads(raw)
        proof = {
            'bridge_status': 'ROOT_REVIEWED_RUNTIME99_PREFREEZE_SOURCE_PLAN_VERIFIED_NOT_ADMISSION',
            'bridge_review_ref': {'path': 'Q/prefreeze-review.json', 'bytes': 1, 'sha256': '1' * 64},
            'staged_manifest_ref': {'path': 'Q/staged.json', 'bytes': 1, 'sha256': '2' * 64},
            'preflight_result_ref': {'path': 'Q/preflight.json', 'bytes': 1, 'sha256': '3' * 64},
            'parent_refs': {'freeze': {'path': 'evidence/source/objects/' + self.PARENT['source_freeze_sha256'],
                                       'bytes': 10, 'sha256': self.PARENT['source_freeze_sha256']},
                            'build': {'path': 'evidence/qualification/runtime99-parent.json', 'bytes': 10,
                                      'sha256': self.PARENT['build_manifest_sha256']},
                            'index': {'path': 'evidence/deployment/generations/index.json', 'bytes': 10,
                                      'sha256': self.PARENT['deployment_index_sha256']}},
            'preflight': {'status': 'RUNTIME99_CONTROLLER_SUCCESSOR_PREFLIGHT_VALIDATED_PENDING_ROOT_REVIEW',
                          'campaign_admission': False, 'deployment_authorized': False,
                          'scientific_qualification_reuse': False, 'root_review_pending': True,
                          'source_patch_map': {}, 'source_patch_paths': [], 'prior_native_proof_refs': [],
                          'native_artifacts': parent_build},
            'parent_freeze': freeze_doc, 'parent_build': parent_build,
            'authority_sha256': self.AUTHORITY, 'hosted_toolchain_ref': parent_build['hosted_toolchain_manifest_ref'],
        }
        inventory = {'worker_package': {'path': parent_build['worker_package_path'], 'sha256': parent_build['package_sha256']}}
        with patch.object(campaign, 'require_verified_sources', return_value=verified), \
             patch.object(campaign, 'source_identity', return_value=verified), \
             patch.object(campaign, 'verify_sources', return_value=source_freeze_sha), \
             patch.object(campaign, 'freeze_sources', return_value=freeze), \
             patch.object(campaign, 'source_paths', return_value=[source]), \
             patch.object(campaign, 'requires_worker_rebuild', return_value=True), \
             patch.object(campaign, '_load_qualified_runtime99_controller_preflight', side_effect=[(Gate, proof), (Gate, proof)]), \
             patch.object(campaign, '_verify_qualified_runtime99_native_artifacts', side_effect=[inventory, inventory]), \
             patch.object(campaign, 'subprocess_checked', side_effect=AssertionError('rekey mode must not compile')):
            receipt = run_action(
                root, 'build', ['python', 'campaign.py', 'build', '--reuse-qualified-runtime99-controller'],
                lambda action: build(root, action, reuse_qualified_runtime99_controller=True))
        manifest_path = root / 'evidence/build/manifest.json'
        manifest = json.loads(manifest_path.read_bytes())
        expected = _qualified_runtime99_rekey_manifest(parent_build, self.PARENT, source_freeze_sha, self.AUTHORITY)
        self.assertEqual(manifest, expected)
        self.assertEqual(receipt['status'], 'SUCCEEDED')
        self.assertEqual(Path(receipt['cwd']).resolve(), root.resolve())
        self.assertEqual(receipt['result']['status'], 'BUILT_NOT_DEPLOYED')
        self.assertIn(manifest_path.resolve(), [(root / item['path']).resolve() for item in receipt['outputs']])
        proof_path = root / 'evidence/actions' / receipt['action_id'] / 'qualified-runtime99-controller-rekey-proof.json'
        self.assertIn(proof_path.resolve(), [(root / item['path']).resolve() for item in receipt['outputs']])
        proof_doc = json.loads(proof_path.read_bytes())
        self.assertIs(proof_doc['campaign_admission'], False)
        self.assertIs(proof_doc['deployment_authorized'], False)
        self.assertIs(proof_doc['scientific_qualification_reuse'], False)
        mark_gate(root, 'build', receipt)
        require_gate(root, 'build')
        manifest_path.write_text('{}')
        with self.assertRaisesRegex(ValueError, 'GATE_OUTPUT_CHANGED'):
            require_gate(root, 'build')

    def test_stale_freeze_scalar_refuses_before_loading_proofs_or_writing(self):
        from campaign import _build_qualified_runtime99_controller_rekey
        root = self.root
        freeze = root / 'evidence/source/freeze.json'
        freeze.parent.mkdir(parents=True)
        freeze.write_bytes(b'{"artifacts":[]}\n')
        action_dir = root / 'evidence/actions/build-stale'; action_dir.mkdir(parents=True)
        verified = {'schema_version': 3, 'source_identity': 'fixture'}
        with patch.object(campaign, '_load_qualified_runtime99_controller_preflight',
                          side_effect=AssertionError('stale freeze must fail before proof loading')):
            with self.assertRaisesRegex(RuntimeError, 'QUALIFIED_RUNTIME99_FREEZE_DIGEST_MISMATCH'):
                _build_qualified_runtime99_controller_rekey(root, action_dir, verified, freeze, '0' * 64)
        self.assertFalse((root / 'evidence/build/manifest.json').exists())
        self.assertEqual(list(action_dir.iterdir()), [])

    def test_freeze_drift_after_preflight_refuses_before_manifest_write(self):
        from actions import digest
        from campaign import _build_qualified_runtime99_controller_rekey
        root = self.root.resolve()
        freeze = root / 'evidence/source/freeze.json'; freeze.parent.mkdir(parents=True)
        freeze.write_text('{"artifacts":[]}\n')
        original_sha = digest(freeze)
        action_dir = root / 'evidence/actions/build-drift'; action_dir.mkdir(parents=True)
        verified = {'schema_version': 3, 'source_identity': 'fixture'}
        parent_build = self._parent_build()
        class Gate:
            RUNTIME99_SOURCE_PARENT = QualifiedRuntime99ControllerBuildTests.PARENT
            RUNTIME99_SOURCE_AUTHORITY_SHA256 = QualifiedRuntime99ControllerBuildTests.AUTHORITY
            @staticmethod
            def read_json(root_arg, ref, cap):
                return json.loads((Path(root_arg) / ref['path']).read_bytes())
        proof = {
            'bridge_review_ref': {'path': 'Q/review.json', 'bytes': 1, 'sha256': '1' * 64},
            'staged_manifest_ref': {'path': 'Q/staged.json', 'bytes': 1, 'sha256': '2' * 64},
            'preflight_result_ref': {'path': 'Q/preflight.json', 'bytes': 1, 'sha256': '3' * 64},
            'parent_refs': {'freeze': {'path': 'evidence/source/objects/parent', 'bytes': 1, 'sha256': '4' * 64},
                            'build': {'path': 'evidence/build/parent.json', 'bytes': 1, 'sha256': '5' * 64},
                            'index': {'path': 'evidence/deployment/index.json', 'bytes': 1, 'sha256': '6' * 64}},
            'preflight': {'native_artifacts': parent_build, 'prior_native_proof_refs': []},
            'parent_freeze': {'artifacts': []}, 'parent_build': parent_build,
            'authority_sha256': self.AUTHORITY, 'hosted_toolchain_ref': parent_build['hosted_toolchain_manifest_ref'],
        }
        proof['preflight'] = dict(proof['preflight'], native_artifacts=parent_build)
        def mutate_after_snapshot(*args):
            freeze.write_text('{"artifacts":[]} \n')
            return [], []
        changed_sha = None
        with patch.object(campaign, '_load_qualified_runtime99_controller_preflight',
                          side_effect=[(Gate, proof), (Gate, proof)]), \
             patch.object(campaign, '_verify_qualified_runtime99_compiler_closure', side_effect=mutate_after_snapshot), \
             patch.object(campaign, '_verify_qualified_runtime99_native_artifacts', return_value={}), \
             patch.object(campaign, 'source_identity', return_value=verified), \
             patch.object(campaign, 'verify_sources', side_effect=lambda _: digest(freeze)):
            with self.assertRaisesRegex(RuntimeError, 'QUALIFIED_RUNTIME99_SOURCE_CHANGED_BEFORE_WRITE'):
                _build_qualified_runtime99_controller_rekey(root, action_dir, verified, freeze, original_sha)
        self.assertNotEqual(digest(freeze), original_sha)
        self.assertFalse((root / 'evidence/build/manifest.json').exists())

    def test_reuse_modes_are_mutually_exclusive_before_any_campaign_io(self):
        from campaign import build
        with patch('campaign.require_verified_sources', side_effect=AssertionError('must reject first')):
            with self.assertRaisesRegex(ValueError, 'BUILD_REUSE_MODES_MUTUALLY_EXCLUSIVE'):
                build(self.root, self.root / 'action', reuse_identical_worker=True,
                      reuse_qualified_runtime99_controller=True)
