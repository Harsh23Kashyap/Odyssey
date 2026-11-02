import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT=Path(__file__).resolve().parent

class AdapterContract(unittest.TestCase):
    def test_current_build_and_al2023_identity_are_pinned(self):
        identity=json.loads((ROOT/'source-identity.json').read_text())
        self.assertEqual(identity['container_image']['archive_sha256'],'36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091')
        self.assertEqual(identity['python_overlay_manifest_sha256'],'44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04')
        self.assertEqual(identity['policy']['total_telemetry_budget_bytes'],67108864)
        self.assertEqual(identity['policy']['worker_fixed_heap_bytes'],16777216)
        self.assertEqual(identity['policy']['helper_address_space_limit_bytes'],41943040)
        self.assertEqual(identity['policy']['producer_wait_ms'],100)

    def test_fixture_references_al2023_and_disables_old_direct_execute(self):
        text=(ROOT/'full_bootstrap_fixture.py').read_text()
        self.assertIn('REPO_ROOT = FIXTURE_ROOT.parents[3]',text)
        self.assertIn('public.ecr.aws/lambda/provided@sha256:612c98',text)
        prep=(ROOT/'prepare.py').read_text()
        self.assertIn('actual-bootstrap-al2023-bundle',prep)
        self.assertIn('AL2023 adapter execution must use al2023_guest_runner.py',text)

    def test_container_consumes_outer_test_tls_pair(self):
        text=(ROOT/'full_bootstrap_container.py').read_text()
        self.assertIn('--tls-cert',text)
        self.assertIn('--tls-key',text)
        self.assertIn('load_cert_chain(str(cert), str(private_key))',text)
        self.assertNotIn('subprocess.run(["openssl", "req"',text)

    def test_runtime_directory_setup_keeps_existing_tls_tree(self):
        runner_path=ROOT/'al2023_guest_runner.py'
        with patch.object(sys, 'argv', [str(runner_path), 'fixture', 'bundle', 'overlay']):
            import importlib.util
            spec=importlib.util.spec_from_file_location('al2023_guest_runner_test', runner_path)
            runner=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(runner)
        with tempfile.TemporaryDirectory() as td:
            work=Path(td)/'work'
            work.mkdir(mode=0o700)
            tls=work/'scratch/full-bootstrap-fixture'
            tls.mkdir(parents=True)
            marker=tls/'preserved'
            marker.write_text('test-only')
            calls=[]
            output,scratch=runner.prepare_runtime_directories(work, chown=lambda *args: calls.append(args))
            self.assertTrue(marker.is_file())
            self.assertEqual((output,scratch),(work/'output',work/'scratch'))
            self.assertEqual(len(calls),2)
            self.assertEqual([c[1:] for c in calls],[(65534,65534),(65534,65534)])
            self.assertEqual(output.stat().st_mode & 0o777,0o755)
            self.assertEqual(scratch.stat().st_mode & 0o777,0o755)
            self.assertEqual(tls.stat().st_mode & 0o777,0o755)

    def test_guest_loads_pins_and_runs_target_preflight_before_bootstrap(self):
        runner=(ROOT/'al2023_guest_runner.py').read_text()
        self.assertLess(runner.index('al2023_target_preflight.py'),runner.index('full_bootstrap_container.py'))
        self.assertIn('IMAGE_ID=',runner)
        self.assertIn('OVERLAY_SHA=',runner)
        self.assertIn('timeout=600',runner)
        self.assertIn('--add-host=sandbox.localdomain:127.0.0.1',runner)
        self.assertIn('chown(path,65534,65534)',runner)
        self.assertIn('os.chown(tls/"key.pem",65534,65534)',runner)

    def test_vm_preparer_mounts_image_overlay_and_guards_disk(self):
        text=(ROOT/'vm_prepare.py').read_text()
        self.assertIn('qual-images',text)
        self.assertIn('qual-overlay',text)
        self.assertIn('floor plus 3 GiB',text)
        self.assertIn('launch-storage-guard.sh',text)
        self.assertIn('python_overlay}',text)
        self.assertIn('al2023_guest_runner.py',text)

    def test_seed_passes_manifest_pins(self):
        text=(ROOT/'seed-user-data.yaml').read_text()
        for marker in ('__FIXTURE_SHA__','__BUNDLE_SHA__','__OVERLAY_SHA__'):
            self.assertIn(marker,text)

if __name__=='__main__':
    unittest.main()
