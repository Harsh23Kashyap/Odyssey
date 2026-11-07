"""Run only the two focused runtime-manifest identity/admission regressions."""
import sys
import types
import unittest
from pathlib import Path

root=Path(__file__).resolve().parents[3]
candidate=root/"Q/readiness-dispatch-native-reference-fix-v1/candidate"
sys.path[:0]=[str(candidate/"python"),str(root/"python")]
module=types.ModuleType("runtime_manifest_focus_tests")
module.__file__=str(root/"tests/test_readiness_budget_epoch_admission.py")
sys.modules[module.__name__]=module
exec(compile((candidate/"tests/test_readiness_budget_epoch_admission.py").read_bytes(),
             module.__file__,"exec"),module.__dict__)
case=module.ReadinessEpochAdmissionTests
suite=unittest.TestSuite([
    case("test_active_build_identity_uses_pinned_runtime_manifest_not_controller_manifest"),
    case("test_actual_dispatch_path_validates_fresh_overlay_then_projects_readiness_view"),
    case("test_real_readiness_admit_passes_runtime_manifest_ref_to_identity_resolver"),
])
result=unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(0 if result.wasSuccessful() else 1)
