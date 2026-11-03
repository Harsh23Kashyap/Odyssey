from pathlib import Path
import importlib.util
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "source"
ROOT = Path(__file__).resolve().parents[4]
V7 = ROOT / "evidence/qualification/repaired-instrument-warm-protocol-v2/input-bundle-actual-v7"
sys.path.insert(0, str(SOURCE))
sys.path.insert(1, str(V7))
sys.path.insert(2, str(V7 / "source-root/python"))
SPEC = importlib.util.spec_from_file_location("fault_recovery_pressure_fixture", SOURCE / "pressure_fixture.py")
fixture = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = fixture
SPEC.loader.exec_module(fixture)


class RetirementPrefixTests(unittest.TestCase):
    def test_allowlist_is_exactly_generated_normal_and_named_fault_prefixes(self):
        allowed = fixture.allowed_s3_retirement_prefixes()
        self.assertEqual(len(allowed), fixture.MAX_ROUNDS + 2)
        for number in range(1, fixture.MAX_ROUNDS + 1):
            self.assertIn(fixture.round_identity(number)[2], allowed)
        for fault in ("trace_cap", "collector_sink_failure"):
            self.assertIn(fixture.round_identity(1, fault)[2], allowed)

    def test_fault_prefix_passes_the_retirement_guard(self):
        with tempfile.TemporaryDirectory() as temporary:
            state = fixture.OwnedBoundedS3State(objects={}, events=[], output=temporary)
            for fault in ("trace_cap", "collector_sink_failure"):
                prefix = fixture.round_identity(1, fault)[2]
                with self.assertRaisesRegex(ValueError, "no S3 objects matched"):
                    state.retire_prefix(prefix)

    def test_broad_adjacent_malformed_and_unapproved_fault_prefixes_fail_closed(self):
        prefix = fixture.round_identity(1, "trace_cap")[2]
        unsafe = (
            "campaigns/fixture-campaign/faults/trace_cap",
            prefix + "/",
            prefix + "/../sibling",
            prefix + "-extra",
            "campaigns/fixture-campaign/faults/unknown/" + fixture.ATTEMPT,
            "campaigns/fixture-campaign/requests",
        )
        with tempfile.TemporaryDirectory() as temporary:
            state = fixture.OwnedBoundedS3State(objects={}, events=[], output=temporary)
            for candidate in unsafe:
                with self.subTest(prefix=candidate):
                    with self.assertRaisesRegex(ValueError, "unsafe S3 retirement prefix"):
                        state.retire_prefix(candidate)


if __name__ == "__main__":
    unittest.main()
