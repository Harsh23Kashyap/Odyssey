import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("packet_builder", HERE / "build_control_packet_v6.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class ControlPacketV6Tests(unittest.TestCase):
    def test_fixed_inputs_are_unique_bounded_and_include_delta_authorities(self):
        self.assertEqual(len(builder.FILES), len(set(builder.FILES)))
        self.assertLessEqual(builder.MAX_RAW, 256 * 1024 * 1024)
        self.assertLessEqual(builder.MAX_GZIP, 64 * 1024 * 1024)
        for expected in (
            "current-source-control-archive-v1/s3-full-readback-proof-v1.json",
            "Q/source-delta-archive-v1/package-v1/source-delta.tar.gz",
            "native-readiness-epoch-v1/source-transition-candidate-v1.json",
            "native-epoch-successor-v1/native-transition-authority-v1.json",
            "evidence/source/freeze.json",
            "evidence/build/manifest.json",
        ):
            self.assertTrue(any(expected in path for path in builder.FILES), expected)

    def test_actual_delta_inputs_are_closed_before_packet_build(self):
        delta = builder.verify_delta_inputs()
        self.assertEqual(delta["successor"]["source_freeze_sha256"], "8b657de7972352a2d2d25b40373e43a2dea1b68bba9b78d2c18e0875cfe76560")
        self.assertEqual(delta["successor"]["build_manifest_sha256"], "7f2ea73ce0a7a8d87f7c8cca5dd2294a2d6b703ed41a00f24210379c88f05eb5")
        self.assertFalse(delta["campaign_admission"])


if __name__ == "__main__":
    unittest.main()
