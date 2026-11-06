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

    def test_workflow_resolution_uses_repository_root_and_exact_route(self):
        cap_root=HERE.parents[2]
        contract=json.loads((HERE/'qualification-inputs-v1.json').read_text())
        actual=driver.reviewed_workflow_path(cap_root,
            '.github/workflows/edinburgh-granular-v3-output-w-qualification-reuse.yml')
        self.assertEqual(actual,cap_root.parents[5]/'.github/workflows/edinburgh-granular-v3-output-w-qualification-reuse.yml')
        self.assertTrue(actual.is_file())

    def test_workflow_resolution_rejects_alternate_and_traversal_paths(self):
        cap_root=HERE.parents[2]
        contract=json.loads((HERE/'qualification-inputs-v1.json').read_text())
        for rel in ('../.github/workflows/edinburgh-granular-v3-output-w-qualification-reuse.yml',
                    '/.github/workflows/edinburgh-granular-v3-output-w-qualification-reuse.yml',
                    '.github/workflows/other.yml'):
            with self.subTest(path=rel),self.assertRaisesRegex(driver.Refused,'WORKFLOW_PATH_BINDING'):
                driver.resolve_reviewed_workflow(cap_root,rel,contract['workflow_ref'])

    def test_candidate_workflow_sparse_paths_and_cli_match_contract(self):
        contract=json.loads((HERE/'qualification-inputs-v1.json').read_text())
        workflow=(HERE/'workflow-candidate-v1.yml').read_text()
        cap_prefix='Level2/research/experiments/lambda/granular-v3/capture-v10/'
        candidate_dir=contract['root_review_path'].removesuffix('/root-review-v1.json')
        required_sparse=(
            '/'+driver.WORKFLOW_REPO_REL,
            '/'+cap_prefix+candidate_dir+'/',
            '/'+cap_prefix+contract['source_build_contract_ref']['path'],
            '/'+cap_prefix+contract['source_build_review_ref']['path'],
            '/'+cap_prefix+contract['fixture_runner_base_ref']['path'],
            '/'+cap_prefix+contract['runtime_stager_ref']['path'],
            '/'+cap_prefix+contract['overlay_manifest_ref']['path'],
        )
        for path in required_sparse:
            with self.subTest(path=path):
                self.assertIn(path,workflow)
        self.assertEqual(workflow.count('--workflow-file '+driver.WORKFLOW_REPO_REL),2)
        self.assertEqual(workflow.count(candidate_dir+'/qualification_driver_v1.py'),2)
        self.assertIn('workflow_dispatch:',workflow)
        self.assertNotIn('\n  push:',workflow)
        self.assertNotIn('evidence/qualification/evidence/qualification/',workflow)

if __name__=='__main__': unittest.main()
