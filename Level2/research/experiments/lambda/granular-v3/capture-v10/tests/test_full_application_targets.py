"""Cross-language wire and full versus prefix target checks; synthetic only."""
import copy,json,hashlib,unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'python'))
import application_timing as a
import models
from test_models import record

class FullTargetTests(unittest.TestCase):
    def test_actual_rust_serialization_is_valid_python_input(self):
        fixture=json.loads((Path(__file__).parent/'fixtures/rust-application-completion.json').read_text())
        raw=fixture['serialized_json'].encode()
        self.assertEqual(len(raw),fixture['bytes'])
        self.assertEqual(hashlib.sha256(raw).hexdigest(),fixture['sha256'])
        value=json.loads(raw);self.assertEqual(value,fixture['completion'])
        request={n:value[n] for n in ('campaign_id','block','cell_id','attempt_id')}
        request.update(application_timing_contract=a.CONTRACT,expected_identities=value['identities'])
        self.assertEqual(a.validate_completion(value,request),value)
        prefix=value['application_stages_ns']['handler_prefix_ns']
        observation=dict(stages_ns={'handler_ns':prefix,'fetch_ns':prefix,'query_collect_ns':0},
            outer_stage_names=['fetch_ns','query_collect_ns'])
        mapped=a.model_partition(observation,value)
        self.assertEqual(mapped['handler_ns'],value['application_stages_ns']['handler_ns'])
        self.assertEqual(sum(mapped[n] for n in ['fetch_ns','query_collect_ns','finalization_suffix_ns']),mapped['handler_ns'])

    def full(self,index=0):
        r=record(index);prefix=r['stages_ns']['handler_ns']
        r.update(application_timing_contract=a.CONTRACT,model_target_boundary=a.CONTRACT,
            model_outer_stage_names=['fetch_ns','query_collect_ns','setup_ns','finalization_suffix_ns'])
        r['model_stages_ns']=dict(r['stages_ns'],handler_ns=prefix+100,setup_ns=prefix-r['stages_ns']['fetch_ns']-r['stages_ns']['query_collect_ns'],finalization_suffix_ns=100)
        return r

    def test_canonical_targets_use_full_and_keep_raw_prefix(self):
        r=self.full();raw=copy.deepcopy(r['stages_ns'])
        result=models.canonical_targets(r)
        self.assertEqual(result['handler_ns'],raw['handler_ns']+100)
        self.assertEqual(result['other_ns'],result['setup_ns']+100)
        self.assertEqual(r['stages_ns'],raw)

    def test_full_contract_without_derived_targets_cannot_use_prefix(self):
        r=self.full();del r['model_stages_ns']
        with self.assertRaises(models.Unavailable):models.canonical_targets(r)
        r=self.full();del r['model_target_boundary']
        with self.assertRaises(models.Unavailable):models.canonical_targets(r)

    def test_cell_mean_carries_full_boundary_and_suffix(self):
        r=self.full();rows,excluded=models.cell_means([r],repetitions=1)
        self.assertFalse(excluded)
        self.assertEqual(rows[0]['target_boundary'],a.CONTRACT)
        self.assertIn('finalization_suffix_ns',rows[0]['outer_stage_names'])
        self.assertEqual(rows[0]['targets']['handler_ns'],r['model_stages_ns']['handler_ns'])

    def test_same_cell_mixed_boundary_is_rejected(self):
        r=self.full();legacy=record(0);legacy['attempt_id']='other'
        with self.assertRaisesRegex(ValueError,'mixed prefix/full'):
            models.cell_means([r,legacy],repetitions=2)

    def test_same_cell_mixed_outer_catalog_is_rejected(self):
        r=self.full();second=copy.deepcopy(r);second['attempt_id']='other'
        second['model_outer_stage_names']=list(reversed(second['model_outer_stage_names']))
        with self.assertRaisesRegex(ValueError,'outer-stage catalog'):
            models.cell_means([r,second],repetitions=2)

    def test_legacy_stays_explicit_legacy(self):
        r=record(0);self.assertEqual(models.target_boundary(r),'LEGACY_PREFIX_TIMING')
        self.assertEqual(models.canonical_targets(r)['handler_ns'],r['stages_ns']['handler_ns'])


class DiagnosticBoundaryTests(unittest.TestCase):
    def test_full_prefix_and_suffix_are_named_separately(self):
        from qualification import _resource_diagnostics
        obs={'boundary':{'handler':a.PREFIX_BOUNDARY},'stages_ns':{'handler_ns':100,'query_collect_ns':30},
            'model_target_boundary':a.CONTRACT,'model_stages_ns':{'handler_ns':150,'finalization_suffix_ns':50}}
        result=_resource_diagnostics(None,{'observation':obs})
        self.assertEqual(result['values']['handler_ns'],150)
        self.assertEqual(result['values']['handler_prefix_ns'],100)
        self.assertEqual(result['values']['finalization_suffix_ns'],50)
        self.assertEqual(result['scope']['handler_timing_boundary'],a.CONTRACT)

    def test_missing_full_diagnostic_does_not_substitute_prefix(self):
        from qualification import _resource_diagnostics
        result=_resource_diagnostics(None,{'observation':{'boundary':{'handler':a.PREFIX_BOUNDARY},'stages_ns':{'handler_ns':100}}})
        self.assertIsNone(result['values']['handler_ns'])
        self.assertEqual(result['values']['handler_prefix_ns'],100)

    def test_legacy_diagnostic_keeps_explicit_boundary(self):
        from qualification import _resource_diagnostics
        result=_resource_diagnostics(None,{'observation':{'stages_ns':{'handler_ns':100}}})
        self.assertEqual(result['values']['handler_ns'],100)
        self.assertEqual(result['scope']['handler_timing_boundary'],'LEGACY_PREFIX_TIMING')
