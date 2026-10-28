import copy
import importlib.util
import math
from pathlib import Path
import sys
import unittest

import numpy as np

HERE = Path(__file__).resolve()
for ancestor in HERE.parents:
    dependency_dir = ancestor / 'python'
    if (dependency_dir / 'workloads.py').is_file():
        sys.path.insert(0, str(dependency_dir))
        break
STAGED_MODELS = HERE.parents[1] / 'source' / 'python' / 'models.py'
SPEC = importlib.util.spec_from_file_location('staged_models', STAGED_MODELS)
models = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(models)


def component_row(cell_id, nodes):
    return {
        'cell_id': cell_id,
        'nodes': nodes,
    }


def component_node(index, family='scan', target=None):
    features = {
        'input_rows': float(index + 1),
        'input_bytes': float((index + 1) * 100),
        'partition_count': 1,
        'memory_mb': 1769,
        'target_partitions': 1,
    }
    return {
        'node_id': index,
        'name': f'{family.title()}Exec',
        'family': family,
        'model_supported': True,
        'target_status': 'VALIDATED',
        'feature_availability': 'PREINVOKE',
        'static_features': features,
        'targets_ns': {'operator_work_ns': float(target if target is not None else (index + 1) * 1000)},
    }


class CellBalancedComponentModelTests(unittest.TestCase):
    def test_cells_get_equal_total_weight_despite_unequal_node_counts(self):
        rows = [
            component_row('cell-a', [component_node(0), component_node(1), component_node(2)]),
            component_row('cell-b', [component_node(3)]),
        ]
        samples = models.operator_rows(rows)
        weights = models.cell_balanced_weights(samples)
        totals = {}
        for sample, weight in zip(samples, weights):
            totals[sample['cell_id']] = totals.get(sample['cell_id'], 0.0) + weight
        self.assertEqual(totals, {'cell-a': 1.0, 'cell-b': 1.0})
        self.assertEqual(len(samples), 4, 'all physical node rows must be retained')

        # Family fits independently normalize represented cells as well.
        mixed = [
            component_row('cell-a', [component_node(0, 'scan'), component_node(1, 'scan'),
                                     component_node(2, 'join')]),
            component_row('cell-b', [component_node(3, 'scan')]),
        ]
        scan_rows = [sample for sample in models.operator_rows(mixed) if sample['family'] == 'scan']
        scan_weights = models.cell_balanced_weights(scan_rows, family_balanced=True)
        self.assertAlmostEqual(sum(w for r, w in zip(scan_rows, scan_weights) if r['cell_id'] == 'cell-a'), 1.0)
        self.assertAlmostEqual(sum(w for r, w in zip(scan_rows, scan_weights) if r['cell_id'] == 'cell-b'), 1.0)

    def test_replicating_a_cells_whole_operator_rowset_does_not_change_fit(self):
        rows = [component_row(f'cell-{i}', [component_node(i * 2, target=1000 + i * 500),
                                             component_node(i * 2 + 1, target=1200 + i * 500)])
                for i in range(5)]
        baseline = models.fit_operators(rows, 1.0)
        duplicated = copy.deepcopy(rows)
        duplicated[0]['nodes'].extend(copy.deepcopy(duplicated[0]['nodes']))
        self.assertEqual(len(models.operator_rows(duplicated)), 12)
        after = models.fit_operators(duplicated, 1.0)
        np.testing.assert_allclose(baseline['pooled']['mean'], after['pooled']['mean'], rtol=1e-13, atol=1e-13)
        np.testing.assert_allclose(baseline['pooled']['std'], after['pooled']['std'], rtol=1e-13, atol=1e-13)
        np.testing.assert_allclose(baseline['pooled']['coefficients'], after['pooled']['coefficients'], rtol=1e-12, atol=1e-12)
        self.assertAlmostEqual(baseline['pooled']['intercept'], after['pooled']['intercept'], places=13)
        features = rows[2]['nodes'][0]['static_features']
        self.assertAlmostEqual(models.ridge_predict(baseline['pooled'], features),
                               models.ridge_predict(after['pooled'], features), places=8)

    def test_uniform_one_row_weights_match_existing_unweighted_ridge(self):
        rows = []
        for i in range(7):
            features = {name: float(i + 1) for name in models.NODE_FEATURES}
            rows.append({'cell_id': f'cell-{i}', 'features': features,
                         'targets': {'operator_work_ns': float((i + 1) * 900)}})
        plain = models.ridge_fit(rows, models.NODE_FEATURES, 'operator_work_ns', 1.0)
        uniform = models.ridge_fit(rows, models.NODE_FEATURES, 'operator_work_ns', 1.0,
                                   sample_weights=np.ones(len(rows)))
        for key in ('mean', 'std', 'coefficients', 'intercept'):
            np.testing.assert_allclose(plain[key], uniform[key], rtol=1e-13, atol=1e-13)

    def test_weighted_scaling_intercept_and_ridge_objective_use_training_rows(self):
        train = [
            {'cell_id': 'a', 'features': {'memory_mb': 2.0}, 'targets': {'y': 1.0}},
            {'cell_id': 'b', 'features': {'memory_mb': 4.0}, 'targets': {'y': 3.0}},
        ]
        weights = np.array([0.25, 0.75])
        fit = models.ridge_fit(train, ('memory_mb',), 'y', 1.0, sample_weights=weights)
        self.assertAlmostEqual(fit['mean'][0], 3.5)
        self.assertAlmostEqual(fit['std'][0], math.sqrt(0.75))
        log_y = np.log1p([1.0, 3.0])
        expected_intercept = float(np.dot(weights, log_y) / weights.sum())
        self.assertAlmostEqual(fit['intercept'], expected_intercept)
        z = (np.array([2.0, 4.0]) - 3.5) / math.sqrt(0.75)
        expected_coefficient = float(np.dot(weights * z, log_y - expected_intercept)
                                     / (np.dot(weights, z * z) + 1.0))
        self.assertAlmostEqual(fit['coefficients'][0], expected_coefficient)

        # A held-out extreme is absent from the supplied training fold and cannot
        # affect weighted preprocessing.
        held = {'cell_id': 'held', 'features': {'memory_mb': 1e9}, 'targets': {'y': 1e12}}
        again = models.ridge_fit(train, ('memory_mb',), 'y', 1.0, sample_weights=weights)
        self.assertEqual(fit, again)
        self.assertGreater(held['features']['memory_mb'], fit['mean'][0])

    def test_invalid_sample_weight_shape_and_values_are_rejected(self):
        rows = [
            {'cell_id': 'a', 'features': {'memory_mb': 2.0}, 'targets': {'y': 1.0}},
            {'cell_id': 'b', 'features': {'memory_mb': 4.0}, 'targets': {'y': 3.0}},
        ]
        invalid = ([1.0], [1.0, 0.0], [1.0, math.inf], [1.0, math.nan], [[1.0, 1.0]])
        for weights in invalid:
            with self.subTest(weights=weights), self.assertRaises(ValueError):
                models.ridge_fit(rows, ('memory_mb',), 'y', 1.0, sample_weights=weights)


if __name__ == '__main__':
    unittest.main()
