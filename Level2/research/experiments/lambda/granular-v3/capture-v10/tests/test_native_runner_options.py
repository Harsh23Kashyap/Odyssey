from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class NativeRunnerOptionsTests(unittest.TestCase):
    def rejected(self, *options):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'capture'
            result = subprocess.run([
                sys.executable, str(ROOT / 'python/native_remote_trace_runner.py'),
                '--extension', '/nonexistent/extension',
                '--launcher', '/nonexistent/launcher',
                '--probe', '/nonexistent/probe', '--output', str(output),
                *options,
            ], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 2)
            self.assertFalse(output.exists())
            return result.stderr

    def test_x86_requires_explicit_immutable_image(self):
        self.assertIn('explicitly pinned --image', self.rejected('--architecture', 'amd64'))

    def test_mutable_image_tag_is_rejected_before_capture(self):
        self.assertIn('immutable sha256 digest', self.rejected('--image', 'python:latest'))
