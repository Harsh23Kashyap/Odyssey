import ast, hashlib, importlib.util, sys, tempfile, types, unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / 'python/campaign.py'
ARCHIVE = ROOT / 'evidence/source/objects/3e65a33fa6f0d8795ae8c1909d1ae5764afbf10bd3c1061edb3b671f59a9ba7a'
CANDIDATE = Path(__file__).resolve().parents[1] / 'python/campaign.py'
PIN = '3e65a33fa6f0d8795ae8c1909d1ae5764afbf10bd3c1061edb3b671f59a9ba7a'

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def function(tree, name):
    found = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name]
    if len(found) != 1: raise AssertionError(name)
    return found[0]

def load_candidate():
    sys.path.insert(0, str(ROOT / 'python'))
    name = '_candidate_campaign_v2'
    spec = importlib.util.spec_from_file_location(name, CANDIDATE)
    module = importlib.util.module_from_spec(spec); sys.modules[name] = module; spec.loader.exec_module(module)
    return module


class CandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_tree = ast.parse(BASE.read_bytes())
        cls.cand_tree = ast.parse(CANDIDATE.read_bytes())

    def test_backend_pins_unchanged_and_candidate_isolated(self):
        self.assertEqual((BASE.stat().st_size, sha(BASE)), (110982, PIN))
        self.assertEqual((ARCHIVE.stat().st_size, sha(ARCHIVE)), (110982, PIN))
        self.assertNotEqual(CANDIDATE.resolve(), BASE.resolve())

    def test_shared_helper_is_exact_original_stress_branch(self):
        old = function(self.base_tree, 'qualification_platform_evidence')
        candidate = function(self.cand_tree, '_platform_stress_evidence')
        old_branch = old.body[4:9]
        helper_branch = candidate.body[3:-1]  # exact old branch after setup and current-stress gate
        self.assertEqual(ast.dump(ast.Module(body=old_branch, type_ignores=[]), include_attributes=False),
                         ast.dump(ast.Module(body=helper_branch, type_ignores=[]), include_attributes=False))
        self.assertIsInstance(candidate.body[0], ast.Expr)
        self.assertIn("'stress'", ast.dump(candidate.body[2], include_attributes=False))

    def test_qualification_calls_shared_helper_and_keeps_other_gate_checks(self):
        fn = function(self.cand_tree, 'qualification_platform_evidence')
        calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == '_platform_stress_evidence']
        self.assertEqual(len(calls), 1)
        names = [ast.unparse(n) for n in fn.body[:3]]
        self.assertTrue(any('readiness' in x and 'require_gate' in x for x in names))
        self.assertTrue(any('calibration' in x and 'require_gate' in x for x in names))

    def test_alias_only_bypasses_exact_sentinel_and_other_gates_remain_strict(self):
        main = function(self.cand_tree, '_run_alias_commands')
        src = ast.unparse(main)
        self.assertIn("name == 'platform-stress'", src)
        self.assertIn("digest(stress_gate) == HISTORICAL_STRESS_GATE_SHA256", src)
        self.assertIn('_platform_stress_evidence(selected_root)', src)
        self.assertIn('require_gate(selected_root, name)', src)
        self.assertIn("name == 'platform-stress'", src)
        self.assertLess(src.index('_platform_stress_evidence(selected_root)'), src.index('command_runner(command)'))

    def test_readonly_live_historical_proof_uses_current_stress_gate(self):
        gate = ROOT / 'evidence/gates/platform-stress.json'
        if not gate.is_file() or sha(gate) != 'f95c1ec9668cacdc6f1ffe588c6457fbf6668a270cbc148fd79d78a9e327426f':
            self.skipTest('current platform-stress gate is not the historical sentinel')
        sys.path.insert(0, str(ROOT / 'python'))
        spec = importlib.util.spec_from_file_location('_candidate_campaign_readonly', CANDIDATE)
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        proof = module._platform_stress_evidence(ROOT)
        self.assertEqual(proof['stress_mode'], 'EXPECTED_FAILURES_ACCOUNTED_WITH_PLATFORM_INCOMPLETE_NOT_ADMITTED')
        accounting = proof['stress_accounting']
        self.assertEqual((len(accounting['scientific_accepted_attempt_ids']),
                          len(accounting['expected_failure_attempts']),
                          len(accounting['historical_excluded_attempt_ids'])), (14, 4, 18))
        self.assertIs(accounting['platform_gate_eligible'], False)
        self.assertIs(accounting['gate_written'], False)

    def test_qualification_historical_and_current_returns_complete_refs(self):
        module = load_candidate()
        ref = {'path': 'python/expected_failure_accounting.py', 'bytes': 1, 'sha256': 'a' * 64}
        fault_ref = {'path': 'python/expected_fault_accounting.py', 'bytes': 1, 'sha256': 'b' * 64}
        producer_ref = {'path': 'python/fault_capture_binding_producer_v3.py', 'bytes': 1, 'sha256': 'c' * 64}
        binding_ref = {'path': 'evidence/fault-capture/binding.json', 'bytes': 1, 'sha256': 'd' * 64}
        fault = types.SimpleNamespace(evaluate=lambda root: {
            'status': 'FAULT_ACCOUNTING_VALIDATED', 'file_backed_fault_capture_verified': True,
            'scientific_sample_ids': [], 'platform_gate_eligible': False, 'platform_gate_written': False,
            'campaign_admission': False, 'full_platform_capture_claim': False,
            'module_ref': fault_ref, 'child_accounting_module_ref': producer_ref, 'consumed_refs': []})
        producer = types.SimpleNamespace(materialize_fault_capture_binding=lambda *args: {
            'status': 'CAPTURE_EVIDENCE_BOUND', 'validation_status': 'FAULT_ACCOUNTING_VALIDATED',
            'written': False, 'binding_ref': binding_ref})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def run_case(stress_accounting):
                proof = {'stress_mode': 'EXPECTED_FAILURES_ACCOUNTED_WITH_PLATFORM_INCOMPLETE_NOT_ADMITTED' if stress_accounting else 'CURRENT_FULL_PLATFORM_CAPTURE_GATE',
                         'stress_accounting': stress_accounting, 'stress_module_ref': ref if stress_accounting else None,
                         'gate_raw': b'gate', 'gate_digest': 'e' * 64, 'receipt_raw': b'receipt' if stress_accounting else None}
                with patch.object(module, 'require_gate'), patch.object(module, '_platform_stress_evidence', return_value=proof), \
                     patch.object(module, '_load_pinned_qualification_accounting_module', side_effect=[(fault, fault_ref), (producer, producer_ref)]), \
                     patch.object(module, '_validated_accounting_refs', side_effect=lambda _root, refs: refs):
                    return module.qualification_platform_evidence(root)
            hist_accounting = {'module_ref': ref, 'consumed_refs': []}
            historical = run_case(hist_accounting)
            self.assertEqual(historical['source_refs'][0], ref)
            self.assertEqual(historical['stress_mode'], 'EXPECTED_FAILURES_ACCOUNTED_WITH_PLATFORM_INCOMPLETE_NOT_ADMITTED')
            self.assertIn(ref, historical['consumed_refs'])
            current = run_case(None)
            self.assertEqual(current['stress_mode'], 'CURRENT_FULL_PLATFORM_CAPTURE_GATE')
            self.assertNotIn(ref, current['source_refs'])

    def test_alias_skips_only_historical_stress_child_and_still_runs_qualification(self):
        module = load_candidate(); events = []
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); gate = root/'evidence/gates/platform-stress.json'; gate.parent.mkdir(parents=True); gate.write_bytes(b'sentinel')
            sentinel = hashlib.sha256(b'sentinel').hexdigest()
            def runner(command): events.append(('child', command[0]))
            def gatecheck(_root, name): events.append(('gate', name))
            with patch.object(module, 'HISTORICAL_STRESS_GATE_SHA256', sentinel), \
                 patch.object(module, 'gate_path', return_value=gate), patch.object(module, 'digest', side_effect=lambda p: hashlib.sha256(p.read_bytes()).hexdigest()), \
                 patch.object(module, '_platform_stress_evidence', side_effect=lambda r: events.append(('proof', 'historical')) or {'stress_mode':'EXPECTED_FAILURES_ACCOUNTED_WITH_PLATFORM_INCOMPLETE_NOT_ADMITTED'}), \
                 patch.object(module, 'require_gate', side_effect=gatecheck):
                module._run_alias_commands([['stress'], ['platform', '--block', 'stress'], ['qualification']],
                                          ['run', '--until', 'qualification'], runner, root)
            self.assertEqual(events, [('child','stress'),('gate','stress'),('proof','historical'),('child','qualification'),('gate','qualification')])

    def test_alias_current_stress_gate_keeps_ordinary_child_and_gate_path(self):
        module=load_candidate(); events=[]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); gate=root/'evidence/gates/platform-stress.json'; gate.parent.mkdir(parents=True); gate.write_bytes(b'current')
            with patch.object(module, 'HISTORICAL_STRESS_GATE_SHA256', 'f' * 64), patch.object(module, 'gate_path', return_value=gate), \
                 patch.object(module, 'digest', side_effect=lambda p: hashlib.sha256(p.read_bytes()).hexdigest()), \
                 patch.object(module, '_platform_stress_evidence', side_effect=AssertionError('historical helper must not run')), \
                 patch.object(module, 'require_gate', side_effect=lambda _root,name: events.append(('gate',name))):
                module._run_alias_commands([['platform','--block','stress'],['qualification']], ['run','--until','qualification'],
                                           lambda c: events.append(('child',c[0])), root)
            self.assertEqual(events, [('child','platform'),('gate','platform-stress'),('child','qualification'),('gate','qualification')])

    def test_alias_invalid_historical_proof_stops_before_next_child(self):
        module = load_candidate(); events = []
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); gate=root/'evidence/gates/platform-stress.json'; gate.parent.mkdir(parents=True); gate.write_bytes(b'sentinel')
            sentinel=hashlib.sha256(b'sentinel').hexdigest()
            with patch.object(module, 'HISTORICAL_STRESS_GATE_SHA256', sentinel), \
                 patch.object(module, 'gate_path', return_value=gate), patch.object(module, 'digest', side_effect=lambda p: hashlib.sha256(p.read_bytes()).hexdigest()), \
                 patch.object(module, '_platform_stress_evidence', side_effect=ValueError('bad proof')):
                with self.assertRaisesRegex(ValueError, 'bad proof'):
                    module._run_alias_commands([['platform','--block','stress'],['qualification']], ['run','--until','qualification'], lambda c: events.append(c), root)
            self.assertEqual(events, [])

    def test_nonstress_gate_failure_blocks_following_alias_child(self):
        module=load_candidate(); events=[]
        with patch.object(module, 'require_gate', side_effect=lambda root,name: (_ for _ in ()).throw(ValueError('gate:'+name))):
            with self.assertRaisesRegex(ValueError, 'gate:platform-overhead'):
                module._run_alias_commands([['platform','--block','overhead'],['qualification']], ['run','--until','qualification'], lambda c: events.append(c), Path('/tmp'))
        self.assertEqual(events, [['platform','--block','overhead']])

    def test_ordinary_direct_platform_path_unchanged(self):
        old = function(self.base_tree, 'main')
        new = function(self.cand_tree, 'main')
        # Candidate edits only the alias checkpoint's require_gate call.
        old_src, new_src = ast.unparse(old), ast.unparse(new)
        self.assertIn("if raw and raw[0] == 'run':", old_src)
        self.assertIn('_run_alias_commands(commands, raw, run_child, ROOT)', new_src)
        old_dispatch = function(self.base_tree, 'dispatch')
        new_dispatch = function(self.cand_tree, 'dispatch')
        self.assertEqual(ast.dump(old_dispatch, include_attributes=False), ast.dump(new_dispatch, include_attributes=False))

if __name__ == '__main__': unittest.main()
