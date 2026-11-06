from __future__ import annotations
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('w_tls_fixture_v1',HERE/'tls_fixture_v1.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
driver_spec=importlib.util.spec_from_file_location('w_qualification_driver_v1',HERE/'qualification_driver_v1.py')
driver=importlib.util.module_from_spec(driver_spec);sys.modules[driver_spec.name]=driver;driver_spec.loader.exec_module(driver)

class TLSFixtureTests(unittest.TestCase):
    def test_ca_and_server_leaf_have_distinct_valid_roles(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); assets=module.generate(root/'tls')
            self.assertTrue(assets['ca_private_key_deleted_before_fixture'])
            self.assertEqual(assets['leaf_private_key_mode'],0o600)
            self.assertTrue(assets['validation']['ca_as_leaf_rejected'])
            self.assertTrue(assets['validation']['leaf_verify_hostname_localhost'].endswith(': OK'))
            self.assertTrue(assets['validation']['leaf_verify_ip_127_0_0_1'].endswith(': OK'))
            self.assertFalse((root/'tls/test-ca.key').exists())
            self.assertEqual(assets['classification'],module.CLASSIFICATION)

    def test_runner_patch_changes_only_ca_and_leaf_wiring(self):
        source=(HERE.parent/'current-output-w-hosted-v4/templates/fixture_runner.py').read_text()
        patched=module.patch_fixture_runner(source)
        self.assertIn("QUALIFICATION_TLS_CA_CERTIFICATE",patched)
        self.assertIn("QUALIFICATION_TLS_SERVER_CERTIFICATE",patched)
        self.assertIn("'AWS_CA_BUNDLE':str(ca),'SSL_CERT_FILE':str(ca)",patched)
        self.assertIn("tls.load_cert_chain(cert,key)",patched)
        self.assertEqual(patched.count("tls.load_cert_chain(cert,key)"),1)
        self.assertIn("for case in runtime_cases:",patched)
        self.assertIn("negative_cases",patched)

    def test_runner_patch_refuses_unexpected_anchor_drift(self):
        source=(HERE.parent/'current-output-w-hosted-v4/templates/fixture_runner.py').read_text()
        with self.assertRaisesRegex(ValueError,'TLS_BLOCK_ANCHOR_DRIFT'):
            module.patch_fixture_runner(source.replace("QUALIFICATION_TLS_CERTIFICATE","QUALIFICATION_TLS_CERTIFICATE_CHANGED",1))

    def test_workflow_resolution_uses_repository_root_and_real_pins(self):
        cap_root=HERE.parents[2]
        contract=json.loads((HERE/'qualification-inputs-v1.json').read_text())
        actual=driver.resolve_reviewed_workflow(cap_root,
            '.github/workflows/edinburgh-granular-v3-output-w-qualify-v6.yml',
            contract['workflow_ref'])
        self.assertEqual(actual,cap_root.parents[5]/'.github/workflows/edinburgh-granular-v3-output-w-qualify-v6.yml')
        self.assertEqual(actual.stat().st_size,contract['workflow_ref']['bytes'])
        self.assertEqual(driver.digest(actual),contract['workflow_ref']['sha256'])

    def test_workflow_resolution_rejects_alternate_and_traversal_paths(self):
        cap_root=HERE.parents[2]
        contract=json.loads((HERE/'qualification-inputs-v1.json').read_text())
        for rel in ('../.github/workflows/edinburgh-granular-v3-output-w-qualify-v6.yml',
                    '/.github/workflows/edinburgh-granular-v3-output-w-qualify-v6.yml',
                    '.github/workflows/other.yml'):
            with self.subTest(path=rel),self.assertRaisesRegex(driver.Refused,'WORKFLOW_PATH_BINDING'):
                driver.resolve_reviewed_workflow(cap_root,rel,contract['workflow_ref'])

if __name__=='__main__': unittest.main()
