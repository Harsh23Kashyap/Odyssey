import ast, hashlib, importlib.util, sys, unittest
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
        main = function(self.cand_tree, 'main')
        src = ast.unparse(main)
        self.assertIn("name == 'platform-stress'", src)
        self.assertIn("digest(stress_gate) == HISTORICAL_STRESS_GATE_SHA256", src)
        self.assertIn('_platform_stress_evidence(selected_root)', src)
        self.assertIn('require_gate(selected_root, name)', src)
        self.assertIn('if name == \'platform-stress\':', src)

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

    def test_ordinary_direct_platform_path_unchanged(self):
        old = function(self.base_tree, 'main')
        new = function(self.cand_tree, 'main')
        # Candidate edits only the alias checkpoint's require_gate call.
        old_src, new_src = ast.unparse(old), ast.unparse(new)
        self.assertIn("if raw and raw[0] == 'run':", old_src)
        self.assertIn("if raw and raw[0] == 'run':", new_src)
        self.assertIn("if command[0] == 'platform'", old_src)
        self.assertIn("if command[0] == 'platform'", new_src)

if __name__ == '__main__': unittest.main()
