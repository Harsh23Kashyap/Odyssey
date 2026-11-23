import copy
import json
from pathlib import Path
import unittest
from q18_unavailable import approved_unavailable, CELL as OFF
from q18_on_unavailable import CELL as ON
from q18_n1_unavailable import CELL as N1
from qualification import overhead_report
from controller import cell_terminal_states

ROOT = Path(__file__).resolve().parents[1]

class ApprovedOnUnavailableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = json.loads((ROOT/'config/campaign.json').read_text())
        with (ROOT/'evidence/raw/overhead.jsonl').open() as stream:
            cls.records = [json.loads(raw) for raw in stream if OFF in raw or ON in raw or N1 in raw]
        cls.dispositions = approved_unavailable(ROOT, cls.config, 'overhead', cls.records)

    def test_exact_lifetime_charges_and_no_success(self):
        states = cell_terminal_states(dict(self.config['blocks']['overhead'], approved_cell_caps={OFF:9, ON:8, N1:8}),
                                     [{'cell_id':OFF}, {'cell_id':ON}, {'cell_id':N1}], self.records,
                                     unavailable_controls=self.dispositions)
        for cell, charges in ((OFF,6),(ON,3),(N1,3)):
            self.assertEqual(states[cell]['attempts'], charges)
            self.assertEqual(states[cell]['retained'],0)
            self.assertEqual(states[cell]['feasibility_status'],'REVIEWED_CAPTURE_UNAVAILABLE')
        self.assertFalse(self.dispositions[ON]['further_attempts_permitted'])

    def test_changed_or_extra_on_row_rejected(self):
        for records in (self.records+[dict(record_type='DISPATCH',cell_id=ON,attempt_id='future')], copy.deepcopy(self.records)):
            if len(records)==len(self.records):
                next(r for r in records if r.get('cell_id')==ON)['attempt_id']='changed'
            with self.assertRaises(ValueError):
                approved_unavailable(ROOT,self.config,'overhead',records)

    def test_named_dispositions_count_as_two_missing_pairs(self):
        statuses = {}; pairs=[]
        for base in ['base-'+str(i) for i in range(158)]+[ON.rsplit('-',1)[0],N1.rsplit('-',1)[0]]:
            for treatment in ('off','on'):
                statuses[base+'-'+treatment]={'feasibility_status':'FEASIBLE_COMPLETE'}
                pairs.append(dict(cell_id=base,treatment=treatment,handler_total_ns=100))
        for cell, disposition in self.dispositions.items():
            statuses[cell]={'feasibility_status':'REVIEWED_CAPTURE_UNAVAILABLE','reviewed_unavailable':disposition}
        statuses[N1.rsplit('-',1)[0]+'-on']={'feasibility_status':'CONFIRMED_INFEASIBLE_IN_CAPTURE'}
        report=overhead_report(pairs,self.config,statuses)
        coverage=report['feasibility_coverage']
        self.assertTrue(coverage['complete'])
        self.assertEqual(len(coverage['reviewed_unavailable_controls']),2)
        self.assertEqual(report['paired_cells'],158)
        self.assertEqual(set(report['missing_cells']),{ON.rsplit('-',1)[0],N1.rsplit('-',1)[0]})
        self.assertFalse(coverage['original_full_matched_comparison_satisfied'])
        statuses[ON]['reviewed_unavailable']=dict(approval_sha256='wrong')
        self.assertFalse(overhead_report(pairs,self.config,statuses)['feasibility_coverage']['complete'])
