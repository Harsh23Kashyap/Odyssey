"""Narrow, hash-pinned readiness-cell cap amendment regression tests."""
import copy
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from actions import digest
from budget_policy import (CELL_CAP_APPROVAL_PATH, READINESS_CELL_AMENDMENT_PATH,
                           READINESS_CELL_AMENDMENT_SHA256, approved_cell_caps)
from campaign import configuration, requires_worker_rebuild
from controller import CellState, block_ledger_binding, cell_terminal_states

ROOT = next(parent for parent in Path(__file__).resolve().parents
            if (parent / 'Cargo.toml').is_file() and (parent / 'evidence/receipts/approvals').is_dir())
TARGET = 'Q3-sf2-m10240-n1'
CAMPAIGN = 'lambda-granular-v3-capture-r10'
APPROVAL = ROOT / CELL_CAP_APPROVAL_PATH
AMENDMENT = ROOT / 'evidence/receipts/approvals/readiness-cell-cap-amendment-2026-10-26.json'


class ReadinessCellCapAmendmentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.config = {
            'campaign_id': CAMPAIGN,
            'attempt_ceiling': 15584,
            'blocks': {'readiness': {
                'cells': 40, 'cap': 2, 'conditioning': 0, 'retained': 1,
            }},
        }
        # This suite verifies the pre-epoch cell-approval/amendment layer.
        # The independent epoch suite verifies the real 231-cap contract; this
        # test-only identity overlay preserves these fixtures' original scope.
        epoch = patch(
            'readiness_budget_epoch_admission.approved_absolute_cell_caps',
            side_effect=lambda root, config, prior_caps=None: dict(prior_caps or {}),
        )
        epoch.start()
        self.addCleanup(epoch.stop)
        # Keep this suite on the existing single/three-cell approval contract;
        # the new stress/calibration/overhead caps have independent tests.
        fresh_budget = patch('fresh_qualification_budget_policy.approved_cell_caps',
                             return_value={})
        fresh_budget.start()
        self.addCleanup(fresh_budget.stop)

    def install_approval(self, payload=None):
        path = self.root / CELL_CAP_APPROVAL_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        data = APPROVAL.read_bytes() if payload is None else payload
        path.write_bytes(data)
        return path

    def install_amendment(self, payload=None):
        path = self.root / READINESS_CELL_AMENDMENT_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        data = AMENDMENT.read_bytes() if payload is None else payload
        path.write_bytes(data)
        return path

    @staticmethod
    def failed_rows(cell_id, attempts, start=0):
        rows = []
        for n in range(start, start + attempts):
            attempt = f'{cell_id}-attempt-{n + 1}'
            rows.append({'record_type': 'DISPATCH', 'cell_id': cell_id,
                         'attempt_id': attempt})
            rows.append({'record_type': 'OUTCOME', 'cell_id': cell_id,
                         'attempt_id': attempt,
                         'qualification': {'benchmark_eligible': False},
                         'observation': {'failure': {'category': 'TIMEOUT'}}})
        return rows

    def test_missing_receipt_keeps_original_caps_and_config_unmodified(self):
        before = copy.deepcopy(self.config)
        self.assertEqual(approved_cell_caps(self.root, self.config), {})
        self.assertEqual(self.config, before)
        state = CellState(self.config['blocks']['readiness'], cell_id=TARGET)
        self.assertEqual(state.definition['cap'], 2)

    def test_exact_approval_enables_only_target_cell_at_four(self):
        self.install_approval()
        caps = approved_cell_caps(self.root, self.config)
        self.assertEqual(caps, {TARGET: 4})
        control = dict(self.config['blocks']['readiness'], approved_cell_caps=caps)
        target = CellState(control, cell_id=TARGET)
        other = CellState(control, cell_id='Q3-sf2-m10240-n2')
        self.assertEqual(target.definition['cap'], 4)
        self.assertEqual(other.definition['cap'], 2)
        self.assertEqual(self.config['blocks']['readiness']['cap'], 2)

    def test_campaign_configuration_attaches_only_validated_override(self):
        config_dir = self.root / 'config'
        config_dir.mkdir()
        shutil.copyfile(ROOT / 'config/campaign.json', config_dir / 'campaign.json')
        shutil.copyfile(ROOT / 'config/dataset-manifest.json', config_dir / 'dataset-manifest.json')
        with patch('campaign.telemetry_resource_contract', return_value={}):
            without = configuration(self.root)
            self.assertNotIn('approved_cell_caps', without['blocks']['readiness'])
            self.install_approval()
            with_receipt = configuration(self.root)
        self.assertEqual(with_receipt['blocks']['readiness']['approved_cell_caps'], {TARGET: 4})
        self.assertEqual(with_receipt['blocks']['readiness']['cap'], 2)
        self.assertEqual(with_receipt['attempt_ceiling'], 15584)

    def test_tampered_receipt_hash_is_rejected(self):
        self.install_approval(APPROVAL.read_bytes() + b' ')
        with self.assertRaisesRegex(ValueError, 'READINESS_CELL_APPROVAL_BYTES_CHANGED'):
            approved_cell_caps(self.root, self.config)

    def test_wrong_cell_is_rejected_even_with_matching_test_hash(self):
        data = json.loads(APPROVAL.read_text())
        data['cell_id'] = 'Q3-sf2-m10240-n2'
        path = self.install_approval((json.dumps(data, indent=2) + '\n').encode())
        with patch('budget_policy.CELL_CAP_APPROVAL_SHA256', digest(path)):
            with self.assertRaisesRegex(ValueError, 'READINESS_CELL_APPROVAL_SCOPE_CHANGED'):
                approved_cell_caps(self.root, self.config)

    def test_changed_global_cap_is_rejected(self):
        self.install_approval()
        before = copy.deepcopy(self.config)
        self.config['attempt_ceiling'] = 15585
        with self.assertRaisesRegex(ValueError, 'READINESS_CELL_APPROVAL_CONFIGURATION_CHANGED'):
            approved_cell_caps(self.root, self.config)
        self.config = before
        data = json.loads(APPROVAL.read_text())
        data['global_attempt_ceiling'] = 15585
        path = self.install_approval((json.dumps(data, indent=2) + '\n').encode())
        with patch('budget_policy.CELL_CAP_APPROVAL_SHA256', digest(path)):
            with self.assertRaisesRegex(ValueError, 'READINESS_CELL_APPROVAL_SCOPE_CHANGED'):
                approved_cell_caps(self.root, self.config)

    def test_historical_two_dispatches_remain_charged_with_two_target_uses_left(self):
        self.install_approval()
        control = dict(self.config['blocks']['readiness'],
                       approved_cell_caps=approved_cell_caps(self.root, self.config))
        state = CellState(control, self.failed_rows(TARGET, 2), cell_id=TARGET)
        self.assertEqual(len(state.dispatches), 2)
        self.assertEqual(state.definition['cap'] - len(state.dispatches), 2)
        self.assertTrue(state.can_dispatch())
        self.assertEqual(state.definition['cap'], 4)

    def test_pending_target_attempt_blocks_next_dispatch(self):
        self.install_approval()
        control = dict(self.config['blocks']['readiness'],
                       approved_cell_caps=approved_cell_caps(self.root, self.config))
        pending = [{'record_type': 'DISPATCH', 'cell_id': TARGET, 'attempt_id': 'pending-1'}]
        state = CellState(control, pending, cell_id=TARGET)
        with self.assertRaisesRegex(RuntimeError, 'UNRESOLVED_INVOCATION:pending-1'):
            state.can_dispatch()


    def test_exact_three_cell_amendment_adds_two_caps_without_changing_global_limits(self):
        self.install_approval()
        self.install_amendment()
        before = copy.deepcopy(self.config)
        caps = approved_cell_caps(self.root, self.config)
        self.assertEqual(caps, {
            'Q3-sf2-m10240-n1': 6,
            'Q6-sf2-m10240-n1': 4,
            'Q1-sf5-m10240-n1': 4,
        })
        control = dict(self.config['blocks']['readiness'], approved_cell_caps=caps)
        for cell, expected in caps.items():
            self.assertEqual(CellState(control, cell_id=cell).definition['cap'], expected)
        self.assertEqual(CellState(control, cell_id='Q6-sf5-m10240-n2').definition['cap'], 2)
        self.assertEqual(self.config, before)
        self.assertEqual(self.config['attempt_ceiling'], 15584)

    def test_existing_dispatches_remain_charged_and_leave_only_two_uses_per_cell(self):
        self.install_approval()
        self.install_amendment()
        caps = approved_cell_caps(self.root, self.config)
        control = dict(self.config['blocks']['readiness'], approved_cell_caps=caps)
        baseline = {'Q3-sf2-m10240-n1': 4, 'Q6-sf2-m10240-n1': 2,
                    'Q1-sf5-m10240-n1': 2}
        for cell, already_charged in baseline.items():
            rows = self.failed_rows(cell, already_charged)
            state = CellState(control, rows, cell_id=cell)
            self.assertEqual(len(state.dispatches), already_charged)
            self.assertEqual(state.definition['cap'] - len(state.dispatches), 2)
            self.assertTrue(state.can_dispatch())

    def test_campaign_configuration_attaches_three_caps_only_with_both_approvals(self):
        config_dir = self.root / 'config'
        config_dir.mkdir()
        shutil.copyfile(ROOT / 'config/campaign.json', config_dir / 'campaign.json')
        shutil.copyfile(ROOT / 'config/dataset-manifest.json', config_dir / 'dataset-manifest.json')
        self.install_approval()
        self.install_amendment()
        with patch('campaign.telemetry_resource_contract', return_value={}):
            configured = configuration(self.root)
        self.assertEqual(configured['blocks']['readiness']['approved_cell_caps'], {
            'Q3-sf2-m10240-n1': 6,
            'Q6-sf2-m10240-n1': 4,
            'Q1-sf5-m10240-n1': 4,
        })
        self.assertEqual(configured['blocks']['readiness']['cap'], 2)
        self.assertEqual(configured['attempt_ceiling'], 15584)

    def test_amendment_hash_is_pinned_and_wrong_cells_fail_closed(self):
        self.install_approval()
        path = self.install_amendment(AMENDMENT.read_bytes() + b' ')
        with self.assertRaisesRegex(ValueError, 'READINESS_CELL_CAP_AMENDMENT_BYTES_CHANGED'):
            approved_cell_caps(self.root, self.config)
        data = json.loads(AMENDMENT.read_text())
        data['cells'][1]['cell_id'] = 'Q6-sf2-m10240-n2'
        path.write_text(json.dumps(data, sort_keys=True, indent=2) + '\n')
        with patch('budget_policy.READINESS_CELL_AMENDMENT_SHA256', digest(path)):
            with self.assertRaisesRegex(ValueError, 'READINESS_CELL_CAP_AMENDMENT_SCOPE_CHANGED'):
                approved_cell_caps(self.root, self.config)

    def test_changed_global_or_shared_ceiling_is_rejected(self):
        self.install_approval()
        self.install_amendment()
        self.config['attempt_ceiling'] = 15585
        with self.assertRaisesRegex(ValueError, 'READINESS_CELL_APPROVAL_CONFIGURATION_CHANGED'):
            approved_cell_caps(self.root, self.config)
        self.config['attempt_ceiling'] = 15584
        path = self.install_amendment()
        data = json.loads(path.read_text())
        data['shared_readiness_ceiling'] = 182
        path.write_text(json.dumps(data, sort_keys=True, indent=2) + '\n')
        with patch('budget_policy.READINESS_CELL_AMENDMENT_SHA256', digest(path)):
            with self.assertRaisesRegex(ValueError, 'READINESS_CELL_CAP_AMENDMENT_SCOPE_CHANGED'):
                approved_cell_caps(self.root, self.config)

    def test_new_receipt_cannot_bypass_unchanged_q3_approval(self):
        self.install_amendment()
        with self.assertRaisesRegex(ValueError, 'READINESS_CELL_BASE_APPROVAL_MISSING'):
            approved_cell_caps(self.root, self.config)

    def test_r10_source_freeze_includes_hash_pinned_cell_approval(self):
        from archive import source_paths, freeze_sources
        from actions import atomic_create_json
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proof = root / 'evidence/receipts/approvals/r10-test.json'
            amendment = root / READINESS_CELL_AMENDMENT_PATH
            canonical = root / 'evidence/receipts/approvals/readiness-cell-cap-amendment-2026-10-26.json'
            atomic_create_json(proof, {'pinned': 'r10'})
            amendment.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(AMENDMENT, amendment)
            canonical.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(AMENDMENT, canonical)
            self.assertEqual(amendment.read_bytes(), canonical.read_bytes())
            self.assertEqual(digest(amendment), READINESS_CELL_AMENDMENT_SHA256)
            atomic_create_json(root / 'config/campaign.json', {
                'campaign_id': CAMPAIGN,
                'r10_readiness_amendment': {'approval_path': str(proof.relative_to(root)),
                                            'approval_sha256': digest(proof)},
            })
            listed = source_paths(root)
            self.assertIn(amendment.resolve(), listed)
            self.assertNotIn(canonical.resolve(), listed)
            self.assertFalse(requires_worker_rebuild(root, amendment))
            self.assertTrue(requires_worker_rebuild(root, canonical))
            frozen = json.loads(freeze_sources(root).read_text())
            item = next(row for row in frozen['artifacts']
                        if row['path'] == str(amendment.relative_to(root)))
            self.assertEqual((root / item['archived_path']).read_bytes(), amendment.read_bytes())
            amendment.write_bytes(amendment.read_bytes() + b' ')
            with self.assertRaisesRegex(ValueError, 'R10_READINESS_CELL_AMENDMENT_BYTES_MISSING_OR_CHANGED'):
                source_paths(root)

    def test_cell_terminal_state_uses_effective_cap(self):
        self.install_approval()
        control = dict(self.config['blocks']['readiness'],
                       approved_cell_caps=approved_cell_caps(self.root, self.config))
        order = [{'cell_id': TARGET}, {'cell_id': 'Q3-sf2-m10240-n2'}]
        rows = self.failed_rows(TARGET, 2) + self.failed_rows('Q3-sf2-m10240-n2', 2)
        states = cell_terminal_states(control, order, rows)
        self.assertEqual(states[TARGET]['terminal_status'], 'INCOMPLETE')
        self.assertEqual(states[TARGET]['attempts'], 2)
        self.assertEqual(states['Q3-sf2-m10240-n2']['terminal_status'], 'CAP_EXHAUSTED')

    def test_platform_binding_uses_effective_cap_for_terminal_full_block(self):
        self.install_approval()
        control = dict(self.config['blocks']['readiness'],
                       approved_cell_caps=approved_cell_caps(self.root, self.config))
        self.config['blocks']['readiness'] = control
        order = []
        records = []
        for n in range(40):
            cell_id = TARGET if n == 0 else f'readiness-{n:02d}'
            order.append({'cell_id': cell_id})
            if cell_id == TARGET:
                records.extend(self.failed_rows(cell_id, 2))
            else:
                attempt = f'{cell_id}-success'
                records.extend([
                    {'record_type': 'DISPATCH', 'cell_id': cell_id, 'attempt_id': attempt},
                    {'record_type': 'OUTCOME', 'cell_id': cell_id, 'attempt_id': attempt,
                     'cohort': 'readiness', 'observation': {'process_uuid': cell_id},
                     'qualification': {'benchmark_eligible': True}},
                ])
        order_path = self.root / 'evidence/orders/readiness.json'
        order_path.parent.mkdir(parents=True)
        order_path.write_text(json.dumps(order))
        ledger = self.root / 'evidence/raw/readiness.jsonl'
        ledger.parent.mkdir(parents=True)
        ledger.write_text(''.join(json.dumps(row) + '\n' for row in records))
        cohort = {'identity': {'test': True}, 'current_attempt_ids': None,
                  'restart_review_sha256': None}
        with patch('controller.deployment_generation_cohort', return_value=cohort):
            first = block_ledger_binding(self.root, self.config, 'readiness')
            self.assertFalse(first['terminal_full_block'])
            ledger.write_text(ledger.read_text() + ''.join(
                json.dumps(row) + '\n' for row in self.failed_rows(TARGET, 2, start=2)))
            final = block_ledger_binding(self.root, self.config, 'readiness')
        self.assertTrue(final['terminal_full_block'])


if __name__ == '__main__':
    unittest.main()
