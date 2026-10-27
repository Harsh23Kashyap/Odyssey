import hashlib
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
CANDIDATE = Path(__file__).resolve().parents[1] / 'sources/candidate/python'
sys.path.insert(0, str(CANDIDATE))
import controller
import output_fixture_contract
import qualification
from actions import digest


class FixtureOnlyRequestTests(unittest.TestCase):
    def test_all_output_requests_have_no_source_parquet_inputs_or_query_plan_prediction(self):
        config = json.loads((ROOT / 'config/campaign.json').read_text())
        config['_config_sha256'] = digest(ROOT / 'config/campaign.json')
        config['_data_sha256'] = digest(ROOT / 'config/dataset-manifest.json')
        workloads = json.loads((ROOT / 'config/workloads.json').read_text())
        cells = [dict(row, auxiliary_kind='output', query=row['cell_id']) for row in workloads['output_cells']]
        self.assertEqual(len(cells), 12)

        def fixture_for(root, bucket, cell, sql_sha, data_sha, workload_sha, reference_sha):
            row_count = cell['row_count']
            return {
                'schema_version': 1, 'fixture_id': f'W{row_count}', 'manifest_sha256': '1' * 64,
                'catalog_sha256': '2' * 64, 'bucket': bucket, 'key': f'fixtures/W{row_count}.arrow',
                'version_id': 'version-1', 'storage_identity_mode':'VERSION_PINNED', 'version_state':'VERSIONED',
                'etag':'etag-1', 'bytes': 1000, 'sha256': '3' * 64, 'row_count': row_count,
                'schema': [], 'logical_digest': {}, 'logical_digest_sha256':'5'*64,
                'dataset_manifest_sha256': data_sha, 'workload_catalog_sha256': workload_sha,
                'reference_sha256': reference_sha, 'sql_sha256': sql_sha,
                'archive_receipt_sha256': '4' * 64,
            }

        with patch.object(output_fixture_contract, 'descriptor_for', side_effect=fixture_for):
            for index, cell in enumerate(cells):
                request = controller.build_request(ROOT, config, 'auxiliary', cell, f'fixture-only-test-{index}')
                values = request['preinvoke_snapshot']['values']
                self.assertEqual(request['inputs'], [], cell['cell_id'])
                self.assertEqual(request['preinvoke_snapshot']['availability'], 'OUTPUT_FIXTURE_ONLY_PREINVOKE')
                self.assertEqual(request['preinvoke_snapshot']['plan_status'], 'NOT_APPLICABLE_PREBUILT_OUTPUT_FIXTURE')
                self.assertIsNone(request['preinvoke_snapshot']['plan_fingerprint'])
                self.assertEqual((values['input_bytes'], values['input_rows'], values['object_count']), (0, 0, 0))
                self.assertEqual(values['fixture_rows'], cell['row_count'])

    def test_fixture_only_qualification_accepts_typed_no_plan_status(self):
        request = {
            'mode':'auxiliary', 'campaign_id':'c', 'auxiliary_cell_id':'Wipc-1000-m1769',
            'cell_id':'Wipc-1000-m1769', 'attempt_id':'a', 'block':'auxiliary',
            'spec':{}, 'expected_identities':{}, 'trace_enabled':False,
            'output_fixture':{'fixture_id':'W1000','schema':[]},
        }
        observation = {
            'schema_version':3, 'ids':{'campaign_id':'c','block':'auxiliary',
                'cell_id':'Wipc-1000-m1769','attempt_id':'a'},
            'spec':{}, 'query_success':True, 'correctness_success':True, 'cell':{'kind':'output'},
            'feature_snapshots':{'postplan':{
                'availability':'OUTPUT_FIXTURE_DECODED_NO_QUERY_PLAN',
                'plan_status':'NOT_APPLICABLE_PREBUILT_OUTPUT_FIXTURE',
                'sql_execution':False, 'nodes':[], 'fixture_digest_validation':'MATCH',
                'stage_availability':{
                    'fetch_ns':'NOT_APPLICABLE_SOURCE_PARQUET_NOT_FETCHED',
                    'input_verify_ns':'NOT_APPLICABLE_NO_SOURCE_PARQUET_INPUTS',
                    'registration_ns':'NOT_APPLICABLE_NO_TABLE_REGISTRATION',
                    'planning_ns':'NOT_APPLICABLE_NO_SQL_OR_PHYSICAL_PLAN',
                },
                'decoded_fixture_schema':[]}},
            'stages_ns':{}, 'trace_complete':False, 'cleanup':{},
        }
        report = qualification.qualify(request, observation, {}, False)
        self.assertNotIn('MISSING_PLAN_IDENTITY', report['qualification_errors'])
        self.assertNotIn('OUTPUT_FIXTURE_NO_PLAN_CONTRACT_INVALID', report['qualification_errors'])
        self.assertNotIn('OUTPUT_FIXTURE_NOT_APPLICABLE_STAGE_STATUS_INVALID', report['qualification_errors'])

    def test_fixture_only_qualification_rejects_numeric_skipped_stage(self):
        request = {
            'mode':'auxiliary', 'campaign_id':'c', 'auxiliary_cell_id':'Wipc-1000-m1769',
            'cell_id':'Wipc-1000-m1769', 'attempt_id':'a', 'block':'auxiliary',
            'spec':{}, 'expected_identities':{}, 'trace_enabled':False,
            'output_fixture':{'fixture_id':'W1000','schema':[]},
        }
        observation = {
            'schema_version':3, 'ids':{'campaign_id':'c','block':'auxiliary',
                'cell_id':'Wipc-1000-m1769','attempt_id':'a'},
            'spec':{}, 'query_success':True, 'correctness_success':True, 'cell':{'kind':'output'},
            'feature_snapshots':{'postplan':{
                'availability':'OUTPUT_FIXTURE_DECODED_NO_QUERY_PLAN',
                'plan_status':'NOT_APPLICABLE_PREBUILT_OUTPUT_FIXTURE',
                'sql_execution':False, 'nodes':[], 'fixture_digest_validation':'MATCH',
                'stage_availability':{
                    'fetch_ns':'NOT_APPLICABLE_SOURCE_PARQUET_NOT_FETCHED',
                    'input_verify_ns':'NOT_APPLICABLE_NO_SOURCE_PARQUET_INPUTS',
                    'registration_ns':'NOT_APPLICABLE_NO_TABLE_REGISTRATION',
                    'planning_ns':'NOT_APPLICABLE_NO_SQL_OR_PHYSICAL_PLAN',
                },
                'decoded_fixture_schema':[]}},
            'stages_ns':{'planning_ns':17}, 'trace_complete':False, 'cleanup':{},
        }
        report = qualification.qualify(request, observation, {}, False)
        self.assertIn('OUTPUT_FIXTURE_NOT_APPLICABLE_STAGE_PRESENT', report['qualification_errors'])

    def test_failed_fixture_only_qualification_accepts_declared_precollection_failure(self):
        request = {
            'mode':'auxiliary', 'campaign_id':'c', 'auxiliary_cell_id':'Wipc-1000-m1769',
            'cell_id':'Wipc-1000-m1769', 'attempt_id':'a', 'block':'auxiliary',
            'spec':{}, 'expected_identities':{}, 'trace_enabled':False,
            'output_fixture':{'fixture_id':'W1000','schema':[]},
        }
        observation = {
            'schema_version':3, 'ids':{'campaign_id':'c','block':'auxiliary',
                'cell_id':'Wipc-1000-m1769','attempt_id':'a'},
            'spec':{}, 'query_success':False, 'correctness_success':False,
            'failure':{'category':'AUXILIARY_OUTPUT_FAILURE','stage':'output_fixture_load'},
            'cell':{'kind':'output'},
            'feature_snapshots':{'postplan':{
                'availability':'OUTPUT_FIXTURE_DECLARED_PRECOLLECTION',
                'plan_status':'NOT_APPLICABLE_PREBUILT_OUTPUT_FIXTURE',
                'sql_execution':False, 'nodes':[],
                'stage_availability':{
                    'fetch_ns':'NOT_APPLICABLE_SOURCE_PARQUET_NOT_FETCHED',
                    'input_verify_ns':'NOT_APPLICABLE_NO_SOURCE_PARQUET_INPUTS',
                    'registration_ns':'NOT_APPLICABLE_NO_TABLE_REGISTRATION',
                    'planning_ns':'NOT_APPLICABLE_NO_SQL_OR_PHYSICAL_PLAN'}}},
            'stages_ns':{}, 'trace_complete':False, 'cleanup':{},
        }
        report = qualification.qualify(request, observation, {}, False)
        self.assertNotIn('OUTPUT_FIXTURE_NO_PLAN_CONTRACT_INVALID', report['qualification_errors'])
        self.assertFalse(report['benchmark_eligible'])


if __name__ == '__main__':
    unittest.main()

class NonOutputParityTests(unittest.TestCase):
    def test_main_and_operator_request_bytes_match_runtime_v1(self):
        import importlib.util
        from actions import digest
        original_path = ROOT / 'evidence/qualification/output-fixture-runtime-v1/sources/candidate/python/controller.py'
        spec = importlib.util.spec_from_file_location('runtime_v1_controller', original_path)
        original = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(original)
        config = json.loads((ROOT / 'config/campaign.json').read_text())
        config['_config_sha256'] = digest(ROOT / 'config/campaign.json')
        config['_data_sha256'] = digest(ROOT / 'config/dataset-manifest.json')
        workloads = json.loads((ROOT / 'config/workloads.json').read_text())
        main = original.cells(config, 'discovery')
        auxiliary = [row for row in original.cells(config, 'auxiliary', workloads)
                     if row.get('auxiliary_kind') == 'operator']
        self.assertEqual((len(main), len(auxiliary)), (160, 112))
        for block, rows in (('discovery', main), ('auxiliary', auxiliary)):
            for index, cell in enumerate(rows):
                attempt_id = f'parity-{block}-{index}'
                left = original.build_request(ROOT, config, block, cell, attempt_id)
                right = controller.build_request(ROOT, config, block, cell, attempt_id)
                self.assertEqual(json.dumps(left, separators=(',', ':'), ensure_ascii=False),
                                 json.dumps(right, separators=(',', ':'), ensure_ascii=False),
                                 f'{block}:{cell["cell_id"]}')
