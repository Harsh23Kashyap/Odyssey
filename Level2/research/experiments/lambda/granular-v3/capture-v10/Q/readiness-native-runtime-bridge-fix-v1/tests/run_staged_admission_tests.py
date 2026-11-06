"""Run proposed tests with their intended canonical ROOT and the staged adapter."""
import sys
import types
import unittest
from pathlib import Path

root=Path(__file__).resolve().parents[3]
candidate=root/"Q/readiness-native-runtime-bridge-fix-v1/candidate"
sys.path[:0]=[str(candidate/"python"),str(root/"python")]
module=types.ModuleType("staged_readiness_admission_tests")
module.__file__=str(root/"tests/test_readiness_budget_epoch_admission.py")
sys.modules[module.__name__]=module
exec(compile((candidate/"tests/test_readiness_budget_epoch_admission.py").read_bytes(),module.__file__,"exec"),module.__dict__)
suite=unittest.defaultTestLoader.loadTestsFromModule(module)
result=unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(0 if result.wasSuccessful() else 1)
