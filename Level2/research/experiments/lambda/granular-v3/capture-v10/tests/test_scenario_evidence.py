import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'python'))
from actions import atomic_create_json, digest, run_action
from scenario_evidence import DIRECT,SEMANTICS,finalize,load_receipt,production_sources

class ScenarioEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()
        for name,text in [('Cargo.toml','[workspace]\n'),('Cargo.lock','version = 4\n'),('src/lib.rs','// implementation\n'),
                          ('tests/rust_instrumentation_fixture.rs','// executed fixture\n')]:
            p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text)
        atomic_create_json(self.root/'config/dataset-manifest.json',{'files':[{'arrow_schema':'id: int64\nx: int32\nd: decimal128(15, 2)\ns: string\nt: date32[day]'}]})
    def executed(self,changes=None,marker=True):
        values={name:True for name in DIRECT}
        values.update(on_off_plan_and_result_parity=True,exact_typed_values=True,
            primitive_input_types_tested=['int32','decimal128(15, 2)','string','date32[day]'],
            sort_spill_write_read=True,native_spill_count=2,actual_sorted_rows=128,bounded_pool_bytes=8192,
            correct_order_and_multiplicity=True,stream_instance_links=True,
            corrupt_page_returned_error='actual corrupt-page error',trace_complete_on_query_error=True)
        for name,keys in SEMANTICS.items():
            values[name]=True;values.update({k:True for k in keys})
        if changes:values.update(changes)
        def operation(directory):
            folder=directory/'fixtures/example';folder.mkdir(parents=True)
            atomic_create_json(folder/'scenario-checks.json',values)
            atomic_create_json(folder/'shape-snappy.json',{'rows':128,'fields':['id: nonnull Int64']})
            outputs=[folder/'scenario-checks.json',folder/'shape-snappy.json']
            if marker:
                atomic_create_json(folder/'fixture-passed.json',{'passed':True,'scope':'test fixture'})
                outputs.append(folder/'fixture-passed.json')
            return {'artifact_paths':outputs}
        receipt=run_action(self.root,'actual-test-fixture',['cargo','test'],operation,
            inputs=[self.root/source['path'] for source in production_sources(self.root)]+[self.root/'tests/rust_instrumentation_fixture.rs'])
        directory=self.root/'evidence/actions'/receipt['action_id']
        return directory/'terminal.json',directory/'fixtures'
    def test_partial_report_is_durable_but_does_not_advertise(self):
        receipt,fixtures=self.executed()
        result=finalize(self.root,[receipt],[fixtures])
        self.assertFalse(result['complete']);self.assertFalse(result['advertised'])
        self.assertEqual(set(result['pending']),{'checksum_failure','storage_pressure','upload_failure'})
        self.assertFalse((self.root/'evidence/validation/scenario-evidence.json').exists())
        saved=json.loads((self.root/result['scenario_evidence_path']).read_text())
        self.assertEqual(saved['scenarios']['interrupted_execution']['action_receipt']['sha256'],digest(receipt))
        self.assertIn('not a process kill',saved['scenarios']['interrupted_execution']['scope'])
    def test_native_semantics_require_all_exact_assertions(self):
        receipt,fixtures=self.executed({'measured_zero_count_preserved':False,'future_custom_preserved':False})
        result=finalize(self.root,[receipt],[fixtures])
        self.assertIn('missing_vs_zero',result['pending']);self.assertIn('unknown_native_metrics',result['pending'])
    def test_types_require_exact_frozen_decimal_precision(self):
        receipt,fixtures=self.executed({'primitive_input_types_tested':['int32','decimal128(12, 2)','string','date32[day]']})
        result=finalize(self.root,[receipt],[fixtures]);self.assertIn('actual_input_types',result['pending'])
    def test_exact_type_matching_ignores_arrow_display_whitespace_only(self):
        receipt,fixtures=self.executed({'primitive_input_types_tested':['int32','decimal128(15,2)','string','date32[day]']})
        result=finalize(self.root,[receipt],[fixtures]);self.assertNotIn('actual_input_types',result['pending'])

    def test_fault_parser_requires_all_expected_attempts_and_matching_failures(self):
        from scenario_evidence import add_fault_claims
        from controller import cells,validate_fault_outcome,FAULT_CASES
        from actions import append_jsonl
        config={'matrix':{'queries':['Q6'],'scale_factors':[1],'memory_mb':[10240],'target_partitions':[1,2]},
                'blocks':{'faults':{'cells':16,'seed':1}}}
        atomic_create_json(self.root/'config/campaign.json',config)
        matrix=cells(config,'faults')
        observations={
            'checksum_mismatch':{'query_success':False,'failure':{'stage':'input_verify','message':'checksum mismatch'}},
            'input_corruption':{'query_success':False,'failure':{'stage':'input_verify'}},
            'storage_guard':{'query_success':False,'failure':{'message':'storage guard'}},
            'trace_cap':{'trace_complete':False,'trace_index':{'failure_reasons':['TRACE_CAP']}},
            'collector_sink_failure':{'trace_complete':False,'trace_index':{'failure_reasons':['SINK_FAILED']}},
            'incorrect_reference':{'query_success':True,'correctness_success':False},
            'missing_object':{'query_success':False,'failure':{'stage':'s3_transfer'}},
            'reference_hash_mismatch':{'query_success':False,'failure':{'stage':'reference_load','message':'hash mismatch'}}}
        ledger=self.root/'evidence/raw/faults.jsonl'
        def action(directory):
            for index,cell in enumerate(matrix):
                obs=observations[cell['fault_case']]
                append_jsonl(ledger,{'record_type':'DISPATCH','attempt_id':str(index),'cell_id':cell['cell_id']})
                append_jsonl(ledger,{'record_type':'OUTCOME','attempt_id':str(index),'cell_id':cell['cell_id'],
                    'observation':obs,'fault_validation':validate_fault_outcome(cell['fault_case'],obs)})
            return {'artifact_paths':[ledger]}
        receipt=run_action(self.root,'faults',['python','campaign.py','faults'],action,
            inputs=[self.root/'config/campaign.json'])
        gate={'receipt_path':f"evidence/actions/{receipt['action_id']}/terminal.json"}
        atomic_create_json(self.root/'evidence/gates/faults.json',gate)
        atomic_create_json(self.root/'evidence/gates/platform-faults.json',{'test_platform_gate':True})
        with patch('campaign.require_gate',return_value=gate):
            scenarios={};add_fault_claims(self.root,scenarios,[])
            self.assertEqual(set(scenarios),{'checksum_failure','storage_pressure','upload_failure'})
            self.assertIn('does not claim a full filesystem',scenarios['storage_pressure']['scope'])
            rows=ledger.read_text().splitlines();ledger.write_text('\n'.join(rows[:-1])+'\n')
            with self.assertRaisesRegex(ValueError,'OUTPUT_CHANGED'):
                add_fault_claims(self.root,{},[])

    def test_int64_needs_actual_separate_fixture_result(self):
        receipt,fixtures=self.executed({'on_off_plan_and_result_parity':False,'additional_input_types_in_separate_fixture':['int64']})
        result=finalize(self.root,[receipt],[fixtures]);self.assertIn('actual_input_types',result['pending'])
    def test_sort_hook_name_without_positive_spill_is_insufficient(self):
        receipt,fixtures=self.executed({'native_spill_count':0})
        result=finalize(self.root,[receipt],[fixtures]);self.assertIn('sort_spill_write_read',result['pending'])
    def test_mutated_test_output_is_rejected(self):
        receipt,fixtures=self.executed();path=fixtures/'example/scenario-checks.json';path.write_text('{}')
        with self.assertRaisesRegex(ValueError,'OUTPUT_CHANGED'):finalize(self.root,[receipt],[fixtures])
    def test_mutated_production_source_is_rejected(self):
        receipt,fixtures=self.executed();(self.root/'src/lib.rs').write_text('// changed\n')
        with self.assertRaisesRegex(ValueError,'SOURCE_CHANGED'):finalize(self.root,[receipt],[fixtures])
    def test_verified_local_manifest_binds_sources_checked_before_and_after_tests(self):
        sources=production_sources(self.root)
        def operation(directory):
            manifest=directory/'verified-source-identity.json'
            atomic_create_json(manifest,{'schema_version':3,'artifacts':sources})
            return {'status':'VERIFIED_LOCAL_ONLY','artifact_paths':[manifest]}
        receipt=run_action(self.root,'verify-local',['python','campaign.py','verify-local'],operation)
        path=self.root/'evidence/actions'/receipt['action_id']/'terminal.json'
        loaded=load_receipt(self.root,path)
        self.assertEqual(loaded['inputs']['src/lib.rs'],digest(self.root/'src/lib.rs'))
        (self.root/'src/lib.rs').write_text('// modified after verification\n')
        with self.assertRaisesRegex(ValueError,'VERIFIED_SOURCE_CHANGED'):load_receipt(self.root,path)

    def test_pending_or_unsuccessful_receipt_cannot_qualify(self):
        receipt,fixtures=self.executed()
        with self.assertRaisesRegex(ValueError,'REQUIRES_TERMINAL'):finalize(self.root,[receipt.with_name('started.json')],[fixtures])
        value=json.loads(receipt.read_text());value['status']='FAILED';receipt.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError,'NOT_SUCCESSFUL'):finalize(self.root,[receipt],[fixtures])
    def test_unrecorded_artifact_does_not_become_execution_evidence(self):
        receipt,fixtures=self.executed();extra=fixtures/'unbound';extra.mkdir()
        atomic_create_json(extra/'scenario-checks.json',{'compressed_pages':True})
        with self.assertRaisesRegex(ValueError,'NOT_BOUND_BY_COMPLETED'):finalize(self.root,[receipt],[fixtures])
    def test_omitting_production_identity_cannot_weaken_contract(self):
        receipt,fixtures=self.executed();identities=production_sources(self.root)[:1]
        result=finalize(self.root,[receipt],[fixtures],identities)
        self.assertTrue(any('MISSING_REQUIRED_SOURCE_IDENTITY' in error for error in result['source_binding_errors']))
    def test_missing_source_receipt_binding_is_reported(self):
        receipt,fixtures=self.executed();extra=self.root/'src/new.rs';extra.write_text('// added after test\n')
        result=finalize(self.root,[receipt],[fixtures]);self.assertTrue(any('SOURCE_NOT_BOUND' in error for error in result['source_binding_errors']))
    def test_repeat_partial_runs_are_immutable_unique_outputs(self):
        receipt,fixtures=self.executed();a=finalize(self.root,[receipt],[fixtures]);b=finalize(self.root,[receipt],[fixtures])
        self.assertNotEqual(a['scenario_evidence_path'],b['scenario_evidence_path'])
        self.assertTrue((self.root/a['scenario_evidence_path']).exists())
    def test_complete_publish_requires_all_fault_scenarios_then_is_immutable(self):
        receipt,fixtures=self.executed()
        def accepted_faults(root,scenarios,receipts):
            # Finalizer publication boundary only. The actual deployed fault parser
            # is separately tested and never run by this synthetic local fixture.
            base=copy.deepcopy(scenarios['corrupt_page'])
            for name in ('checksum_failure','storage_pressure','upload_failure'):
                scenarios[name]=copy.deepcopy(base)
        with patch('scenario_evidence.add_fault_claims',side_effect=accepted_faults):
            result=finalize(self.root,[receipt],[fixtures],include_faults=True)
            self.assertTrue(result['complete']);self.assertTrue(result['advertised'])
            canonical=self.root/'evidence/validation/scenario-evidence.json'
            before=digest(canonical)
            again=finalize(self.root,[receipt],[fixtures],include_faults=True)
            self.assertTrue(again['complete']);self.assertEqual(before,digest(canonical))

if __name__=='__main__':unittest.main()
