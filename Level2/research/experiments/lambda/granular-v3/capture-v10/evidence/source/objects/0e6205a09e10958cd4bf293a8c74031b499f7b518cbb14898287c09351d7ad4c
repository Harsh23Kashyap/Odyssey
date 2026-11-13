import copy
import json
from pathlib import Path
import unittest
import tempfile
from unittest.mock import patch

from controller import cell_terminal_states
from qualification import overhead_report
from q18_unavailable import approved_off_unavailable as approved_unavailable, CELL, STATUS, APPROVAL_SHA

ROOT = Path(__file__).resolve().parents[1]


class UnavailableControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = json.loads((ROOT / 'config/campaign.json').read_text())
        cls.records = []
        with (ROOT / 'evidence/raw/overhead.jsonl').open() as stream:
            for raw in stream:
                if CELL in raw:
                    row = json.loads(raw)
                    if row.get('cell_id') == CELL:
                        cls.records.append(row)
        cls.disposition = approved_unavailable(ROOT, cls.config, 'overhead', cls.records)

    def test_exact_six_charges_remain_excluded(self):
        self.assertEqual(list(self.disposition), [CELL])
        control = dict(self.config['blocks']['overhead'], approved_cell_caps={CELL: 9})
        result = cell_terminal_states(control, [{'cell_id': CELL}], self.records,
                                      unavailable_controls=self.disposition)[CELL]
        self.assertEqual(result['attempts'], 6)
        self.assertEqual(result['retained'], 0)
        self.assertEqual(result['feasibility_status'], STATUS)
        self.assertEqual(sum(result['failure_counts'].values()), 6)

    def test_future_attempt_invalidates_review(self):
        records = self.records + [{'record_type': 'DISPATCH', 'cell_id': CELL, 'attempt_id': 'future'}]
        with self.assertRaises(ValueError):
            approved_unavailable(ROOT, self.config, 'overhead', records)

    def test_changed_outcome_invalidates_review(self):
        records = copy.deepcopy(self.records)
        records[-1]['cohort'] = 'retained'
        with self.assertRaises(ValueError):
            approved_unavailable(ROOT, self.config, 'overhead', records)

    def test_unaffected_readiness_binding_keeps_original_format(self):
        from controller import block_ledger_binding
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'evidence/orders').mkdir(parents=True)
            (root / 'evidence/raw').mkdir(parents=True)
            cid = 'ready'
            (root / 'evidence/orders/readiness.json').write_text(json.dumps([{'cell_id': cid}]))
            rows = [dict(record_type='DISPATCH', cell_id=cid, attempt_id='one'),
                    dict(record_type='OUTCOME', cell_id=cid, attempt_id='one',
                         cohort='readiness', qualification={'benchmark_eligible': True},
                         observation={'process_uuid': 'process', 'lifecycle': 'warm'})]
            (root / 'evidence/raw/readiness.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows))
            config = {'blocks': {'readiness': {'cells': 1, 'cap': 1, 'conditioning': 0, 'retained': 1}}}
            with patch('controller.deployment_generation_cohort', return_value=None), \
                 patch('controller.calibration_epoch_view', return_value=None):
                binding = block_ledger_binding(root, config, 'readiness')
            self.assertTrue(binding['terminal_full_block'])
            self.assertEqual(set(binding), {'block', 'ledger_path', 'ledger_sha256',
                                           'order_path', 'order_sha256', 'terminal_full_block'})

    def test_other_block_has_no_exception(self):
        self.assertEqual(approved_unavailable(ROOT, self.config, 'auxiliary', []), {})

    def coverage(self):
        statuses, pairs = {}, []
        bases = ['base-' + str(i) for i in range(159)] + [CELL.rsplit('-', 1)[0]]
        for base in bases:
            for treatment in ('off', 'on'):
                statuses[base + '-' + treatment] = {'feasibility_status': 'FEASIBLE_COMPLETE'}
                pairs.append({'cell_id': base, 'treatment': treatment, 'handler_total_ns': 100})
        statuses[CELL] = {'feasibility_status': STATUS,
                          'reviewed_unavailable': self.disposition[CELL]}
        return statuses, pairs

    def test_full_accounting_discloses_one_missing_comparison(self):
        statuses, pairs = self.coverage()
        report = overhead_report(pairs, self.config, statuses)
        coverage = report['feasibility_coverage']
        self.assertTrue(coverage['complete'])
        self.assertFalse(coverage['original_full_matched_comparison_satisfied'])
        self.assertEqual(report['paired_cells'], 159)
        self.assertEqual(report['missing_cells'], [CELL.rsplit('-', 1)[0]])
        self.assertEqual(len(coverage['reviewed_unavailable_controls']), 1)
        self.assertEqual(coverage['feasibility_transitions'], [])

    def test_unapproved_second_exception_blocks_accounting(self):
        statuses, pairs = self.coverage()
        statuses['base-0-off'] = {'feasibility_status': STATUS,
                                'reviewed_unavailable': {'approval_sha256': APPROVAL_SHA}}
        self.assertFalse(overhead_report(pairs, self.config, statuses)['feasibility_coverage']['complete'])

    def test_incomplete_companion_still_blocks_accounting(self):
        statuses, pairs = self.coverage()
        statuses[CELL[:-3] + 'on']['feasibility_status'] = 'UNKNOWN'
        self.assertFalse(overhead_report(pairs, self.config, statuses)['feasibility_coverage']['complete'])
