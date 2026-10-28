"""Evidence-only synthetic pipeline checks; never loads captured or reserve records."""
import copy
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest import mock
import numpy as np

HERE = Path(__file__).resolve()
for ancestor in HERE.parents:
    if (ancestor/'python/workloads.py').is_file():
        sys.path.insert(0, str(ancestor/'python'))
        ROOT = ancestor
        break

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

models = load('balanced_pipeline_models', HERE.parents[1]/'source/python/models.py')
original = load('untouched_current_models', ROOT/'python/models.py')

def row(i, auxiliary=False):
    features = {name: float(i+1) for name in models.BASE}
    features.update(memory_mb=1769., target_partitions=1.)
    nodes = []
    for j in range(1+i%3):
        nodes.append(dict(node_id=j, name='ScanExec', family='scan', model_supported=True,
            target_status='VALIDATED', feature_availability='PREINVOKE',
            static_features={name: float(i+j+1) for name in models.NODE_FEATURES},
            targets_ns={'operator_work_ns': float(1000+i*40+j*10)}))
    return dict(cell_id=('aux-' if auxiliary else 'main-')+str(i), query='Q'+str(i%5),
        scale_factor=i+1, memory_mb=1769, target_partitions=1,
        related_query_ids=['Q'+str(i%5)], nodes=nodes, features=features,
        outer_stage_names=['fetch_ns','query_collect_ns','other_ns'],
        targets={'fetch_ns':1000.+i*10, 'query_collect_ns':2000.+i*20,
                 'other_ns':100.+i, 'handler_ns':3100.+i*31})

class ComponentPipelineIsolationTests(unittest.TestCase):
    def test_uniform_weights_match_untouched_current_implementation(self):
        rows=[dict(cell_id=str(i),features={'memory_mb':float(i+2),'input_rows':float(i*i+1)},
                   targets={'time':float(100+i*13)}) for i in range(9)]
        old=original.ridge_fit(rows,('memory_mb','input_rows'),'time',1.)
        new=models.ridge_fit(rows,('memory_mb','input_rows'),'time',1.,sample_weights=np.ones(9))
        for key in ('mean','std','coefficients','intercept'):
            np.testing.assert_allclose(new[key],old[key],rtol=1e-12,atol=1e-12)

    def test_family_threshold_and_equal_cell_mass(self):
        four=[row(i) for i in range(4)]
        self.assertNotIn('scan',models.fit_operators(four,1.)['families'])
        five=four+[row(4)]
        fitted=models.fit_operators(five,1.)
        self.assertIn('scan',fitted['families'])
        nodes=models.operator_rows(five)
        weights=models.cell_balanced_weights(nodes, family_balanced=True)
        for cell in five:
            self.assertAlmostEqual(sum(w for n,w in zip(nodes,weights) if n['cell_id']==cell['cell_id']),1.)
        self.assertEqual(len(nodes),sum(len(r['nodes']) for r in five))

    def test_actual_nested_candidate_pipeline_excludes_outer_and_component_held_cells(self):
        rows=[row(i) for i in range(15)]
        auxiliary=[row(i,True) for i in range(15)]+[row(100,True)]
        outer_train,outer_held=models.folds(rows)[0]
        forbidden={r['cell_id'] for r in outer_held}
        forbidden_tuples={(r['scale_factor'],r['memory_mb'],r['target_partitions']) for r in outer_held}
        safe_aux=models.filter_auxiliary(auxiliary,outer_held)
        fit_calls=[]; summary_calls=[]; filter_calls=[]
        real_fit=models.fit_operators; real_summary=models.operator_summary; real_filter=models.filter_auxiliary
        def fit_spy(training,alpha):
            ids={r['cell_id'] for r in training}
            self.assertTrue(ids.isdisjoint(forbidden))
            self.assertFalse(any(r['cell_id'].startswith('aux-') and (r['scale_factor'],r['memory_mb'],r['target_partitions']) in forbidden_tuples for r in training))
            fitted=real_fit(training,alpha)
            self.assertEqual(set(fitted['pooled']['training_cell_ids']),ids)
            fit_calls.append(ids)
            return fitted
        def summary_spy(fitted,held):
            training=set(fitted['pooled']['training_cell_ids'])
            self.assertNotIn(held['cell_id'],training)
            if held['cell_id'].startswith('main-'):
                self.assertNotIn('aux-'+held['cell_id'].split('-',1)[1],training)
            summary_calls.append((held['cell_id'],training))
            return real_summary(fitted,held)
        def filter_spy(aux,held,dimension=None):
            result=real_filter(aux,held,dimension)
            tuples={(r['scale_factor'],r['memory_mb'],r['target_partitions']) for r in held}
            if dimension is None:
                self.assertFalse(any((r['scale_factor'],r['memory_mb'],r['target_partitions']) in tuples for r in result))
            filter_calls.append(({r['cell_id'] for r in held},{r['cell_id'] for r in result}))
            return result
        with mock.patch.object(models,'fit_operators',side_effect=fit_spy), mock.patch.object(models,'operator_summary',side_effect=summary_spy), mock.patch.object(models,'filter_auxiliary',side_effect=filter_spy), mock.patch.object(models,'ALPHAS',(1.,)):
            fitted=models.select_alpha(outer_train,'C',safe_aux)
            for held in outer_held:
                prediction=models.predict_candidate(fitted,held)
                self.assertTrue(np.isfinite(prediction['handler_ns']))
        self.assertGreater(len(fit_calls),5)
        self.assertGreater(len(summary_calls),len(outer_train))
        self.assertGreater(len(filter_calls),5)
        self.assertTrue(any(len({cell for cell in ids if cell.startswith('main-')})<len(outer_train) for ids in fit_calls))
        self.assertEqual(set(fitted['training_cell_ids']),{r['cell_id'] for r in outer_train})

    def test_auxiliary_dimension_and_unknown_query_relationship_exclusions(self):
        held=[row(0)]
        same=row(0,True); unrelated=row(1,True); unknown=row(2,True); unknown.pop('related_query_ids')
        related=row(3,True);related['related_query_ids']=[held[0]['query']]
        selected=models.filter_auxiliary([same,unrelated,unknown,related],held,'query')
        self.assertEqual([r['cell_id'] for r in selected],[unrelated['cell_id']])
        for dimension in ('scale_factor','memory_mb'):
            other=copy.deepcopy(unrelated);other[dimension]=held[0][dimension]+1
            self.assertEqual(models.filter_auxiliary([same,other],held,dimension),[other])

    def test_duplicate_cells_rejected_and_prediction_ignores_realized_targets(self):
        cells=[row(i) for i in range(5)]
        with self.assertRaises(ValueError):models.fit_operators(cells+[copy.deepcopy(cells[0])],1.)
        fitted=models.fit_operators(cells,1.)
        held=row(20);before=models.operator_summary(fitted,held)
        for node in held['nodes']:node['targets_ns']['operator_work_ns']=1e99
        held['targets']={name:1e99 for name in held['targets']}
        self.assertEqual(before,models.operator_summary(fitted,held))

if __name__=='__main__':unittest.main()
