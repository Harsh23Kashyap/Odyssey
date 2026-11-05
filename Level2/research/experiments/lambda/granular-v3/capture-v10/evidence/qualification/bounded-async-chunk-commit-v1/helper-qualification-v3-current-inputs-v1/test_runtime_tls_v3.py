"""Focused tests for the versioned Phase B TLS staging fix."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "runtime-package-v3" / "fixture"
sys.path.insert(0, str(FIXTURE))
spec = importlib.util.spec_from_file_location("phase_b_tls_fixture_v2", FIXTURE / "protocol_fixture.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class OuterTlsCopyTests(unittest.TestCase):
    def test_outer_assets_copy_to_defined_temporary_destinations(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            private = root / "private"
            private.mkdir()
            source_cert = root / "outer-cert.pem"
            source_key = root / "outer-key.pem"
            source_cert.write_bytes(b"test-public-certificate")
            source_key.write_bytes(b"test-private-key")
            cert, key = module.copy_outer_tls_assets(private, source_cert, source_key)
            self.assertEqual(cert, private / "server-cert.pem")
            self.assertEqual(key, private / "server-key.pem")
            self.assertEqual(cert.read_bytes(), source_cert.read_bytes())
            self.assertEqual(key.read_bytes(), source_key.read_bytes())
            self.assertEqual(list(sorted(p.name for p in private.iterdir())),
                             ["server-cert.pem", "server-key.pem"])

if __name__ == "__main__":
    unittest.main()
