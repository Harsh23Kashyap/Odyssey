"""Validate the preserved incident and reject changed authority or evidence offline."""
import copy
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import q18_n1_crash_recovery as recovery

ROOT = Path(__file__).resolve().parents[1]


class ExactN1EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        binding = json.loads((ROOT / recovery.BASE / 'recovery-preservation-binding-v1.json').read_bytes())
        paths = {ref['path'] for ref in binding['evidence'].values()}
        paths.add(recovery.BASE + 'recovery-preservation-binding-v1.json')
        preservation = json.loads((ROOT / recovery.BASE / 'local-preservation-v1.json').read_bytes())
        for ref in preservation['evidence_refs']:
            paths.add(ref['path'])
            if 'source_path' in ref:
                paths.add(ref['source_path'])
        paths.update(['config/campaign.json', 'evidence/source/freeze.json',
                      'python/controller.py', 'python/q18_n1_crash_recovery.py',
                      'evidence/build/manifest.json', 'evidence/gates/deploy.json'])
        for relative in paths:
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, target)
        ledger = self.root / 'evidence/raw/overhead.jsonl'
        ledger.parent.mkdir(parents=True)
        with ledger.open('wb') as stream:
            for ref in preservation['evidence_refs']:
                if 'ledger_begin_offset' in ref:
                    stream.seek(ref['ledger_begin_offset'])
                    stream.write((self.root / ref['path']).read_bytes())
        self.config = json.loads((self.root / 'config/campaign.json').read_bytes())
        self.records = [json.loads((self.root / recovery.BASE / name).read_bytes())
                        for name in ('dispatch-original.json', 'outcome-original.json')]

    def validate(self):
        return recovery.preserved_failure(self.root, self.config, 'overhead',
                                          self.records[1], self.records)

    def test_exact_preserved_pair_is_eligible_for_review_only(self):
        before = copy.deepcopy(self.records)
        self.assertTrue(self.validate())
        self.assertEqual(before, self.records)
        self.assertFalse(recovery.reviewed_crash(self.root, self.config, 'overhead',
                                                self.records[1], self.records))

    def test_tampered_original_ledger_is_rejected(self):
        with (self.root / 'evidence/raw/overhead.jsonl').open('r+b') as stream:
            stream.seek(862303177)
            stream.write(b'!')
        with self.assertRaisesRegex(ValueError, 'original ledger bytes changed'):
            self.validate()

    def test_other_attempt_and_reserve_never_enter_review(self):
        self.assertFalse(recovery.preserved_failure(self.root, {}, 'reserve', {}, []))
        self.assertFalse(recovery.preserved_failure(self.root, {}, 'overhead',
                                                    {'attempt_id': 'other'}, []))

    def test_changed_cap_and_duplicated_charge_pair_are_rejected(self):
        self.config['blocks']['overhead']['cap'] = 9
        with self.assertRaisesRegex(ValueError, 'cap changed'):
            self.validate()
        self.config['blocks']['overhead']['cap'] = 8
        self.records.append(copy.deepcopy(self.records[1]))
        with self.assertRaisesRegex(ValueError, 'settled pair changed'):
            self.validate()

    def test_changed_remote_receipt_is_rejected(self):
        (self.root / recovery.BASE / 'incident-remote-preservation-v1.json').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'evidence hash changed'):
            self.validate()

    def test_path_escape_and_symlink_are_rejected(self):
        for path in ('../elsewhere', '/tmp/elsewhere', 'evidence/raw/reserve.jsonl',
                     recovery.BASE + 'sealed/record.json'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                recovery.checked_path(self.root, {'path': path, 'sha256': '0' * 64})
        source = self.root / recovery.BASE / 'dispatch-original.json'
        link = self.root / recovery.BASE / 'link.json'
        link.symlink_to(source)
        with self.assertRaisesRegex(ValueError, 'path or size'):
            recovery.checked_path(self.root, {'path': str(link.relative_to(self.root)),
                                               'sha256': hashlib.sha256(source.read_bytes()).hexdigest()})

    def review_fixture(self):
        identities = {'config': 'config/campaign.json', 'freeze': 'evidence/source/freeze.json',
                      'controller': 'python/controller.py', 'module': 'python/q18_n1_crash_recovery.py',
                      'build': 'evidence/build/manifest.json', 'deployment': 'evidence/gates/deploy.json'}
        return {'status': 'REVIEWED_EXACT_DELEGATED_SETTLED_EXTENSION_CRASH',
                'authority': 'DELEGATED_ROUTINE_ENGINEERING_NOT_EXACT_OWNER_APPROVAL',
                'attempt_id': recovery.ATTEMPT, 'cell_id': recovery.CELL,
                'binding_sha256': recovery.BINDING_SHA, 'automatic_future_recovery': False,
                'budget_refunded': False, 'trace_promoted': False, 'caps_changed': False,
                'scientific_coverage_changed': False, 'cell_declared_infeasible': False,
                'independent_implementation_review_passed': True,
                'reviewed_by': ['synthetic-reviewer-one', 'synthetic-reviewer-two'],
                'reviewed_utc': '2026-11-23T13:00:00+00:00',
                'rationale': 'Synthetic offline test activation only.',
                'active_identities': {key: hashlib.sha256((self.root / value).read_bytes()).hexdigest()
                                      for key, value in identities.items()}}

    def write_review(self, review):
        path = self.root / recovery.REVIEW_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(review))

    def test_source_bound_review_accepts_exact_scope_without_mutation(self):
        self.write_review(self.review_fixture())
        before = copy.deepcopy(self.records)
        self.assertTrue(recovery.reviewed_crash(self.root, self.config, 'overhead',
                                               self.records[1], self.records))
        self.assertEqual(before, self.records)

    def test_review_rejects_scope_changes_and_invented_owner_approval(self):
        mutations = {'authority': 'EXPLICIT_OWNER_APPROVAL', 'automatic_future_recovery': True,
                     'budget_refunded': True, 'trace_promoted': True, 'caps_changed': True,
                     'scientific_coverage_changed': True, 'cell_declared_infeasible': True}
        for key, value in mutations.items():
            review = self.review_fixture()
            review[key] = value
            self.write_review(review)
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'review scope changed'):
                recovery.reviewed_crash(self.root, self.config, 'overhead', self.records[1], self.records)

    def test_source_change_invalidates_otherwise_valid_review(self):
        self.write_review(self.review_fixture())
        (self.root / 'python/controller.py').write_text('# changed source\n')
        with self.assertRaisesRegex(ValueError, 'evidence hash changed'):
            recovery.reviewed_crash(self.root, self.config, 'overhead', self.records[1], self.records)


if __name__ == '__main__':
    unittest.main()
