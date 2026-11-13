import copy
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import controller
import q18_crash_recovery as recovery

ROOT = Path(__file__).resolve().parents[1]


class Q18RecoveryTests(unittest.TestCase):
    def fixture(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        for rel in (recovery.APPROVAL_PATH, recovery.PROPOSAL_PATH):
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, target)
        return root

    def test_only_approved_cell_receives_one_slot(self):
        self.assertEqual(recovery.approved_caps(self.fixture()), {recovery.CELL: 9})

    def test_missing_approval_preserves_legacy_fixture(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(recovery.approved_caps(Path(td)), {})

    def test_changed_approval_rejected(self):
        root = self.fixture()
        path = root / recovery.APPROVAL_PATH
        approval = json.loads(path.read_bytes())
        approval['new_cell_cap'] = 10
        path.write_text(json.dumps(approval))
        with self.assertRaises(ValueError):
            recovery.approved_caps(root)

    def test_changed_proposal_rejected(self):
        root = self.fixture()
        (root / recovery.PROPOSAL_PATH).write_text('{}')
        with self.assertRaises(ValueError):
            recovery.approved_caps(root)

    def test_missing_review_does_not_acknowledge_crash(self):
        row = {'attempt_id': recovery.ATTEMPT, 'cell_id': recovery.CELL}
        self.assertFalse(recovery.reviewed_crash(self.fixture(), {}, 'overhead', row))

    def test_other_crash_does_not_receive_recovery(self):
        self.assertFalse(recovery.reviewed_crash(self.fixture(), {}, 'overhead',
                                                {'attempt_id': 'another-crash'}))

    def test_five_successes_require_cap_nine_and_keep_four_charges(self):
        definition = {'cap': 8, 'conditioning': 2, 'retained': 3}
        records = []
        for i in range(4):
            aid = 'old-' + str(i)
            records.extend([{'record_type': 'DISPATCH', 'attempt_id': aid, 'cell_id': recovery.CELL},
                            {'record_type': 'OUTCOME', 'attempt_id': aid, 'cell_id': recovery.CELL,
                             'cohort': 'excluded', 'qualification': {'benchmark_eligible': False}}])
        legacy = controller.CellState(definition, records, cell_id=recovery.CELL)
        amended = controller.CellState(dict(definition, approved_cell_caps={recovery.CELL: 9}),
                                       records, cell_id=recovery.CELL)
        for i in range(5):
            self.assertTrue(amended.can_dispatch())
            if i == 4:
                self.assertFalse(legacy.can_dispatch())
            aid = 'new-' + str(i)
            observation = {'process_uuid': 'same-process', 'lifecycle': 'warm'}
            cohort = amended.cohort(observation, True)
            pair = [{'record_type': 'DISPATCH', 'attempt_id': aid, 'cell_id': recovery.CELL},
                    {'record_type': 'OUTCOME', 'attempt_id': aid, 'cell_id': recovery.CELL,
                     'cohort': cohort, 'observation': observation,
                     'qualification': {'benchmark_eligible': True}}]
            for row in pair:
                amended.consume(copy.deepcopy(row))
                if i < 4:
                    legacy.consume(copy.deepcopy(row))
        self.assertTrue(amended.complete)
        self.assertFalse(legacy.complete)
        self.assertEqual(len(amended.dispatches), 9)
        self.assertEqual(amended.conditioned, 2)
        self.assertEqual(amended.retained, 3)
        self.assertEqual(sum(x.get('cohort') == 'excluded' for x in amended.outcomes.values()), 4)
        self.assertFalse(amended.can_dispatch())


if __name__ == '__main__':
    unittest.main()
