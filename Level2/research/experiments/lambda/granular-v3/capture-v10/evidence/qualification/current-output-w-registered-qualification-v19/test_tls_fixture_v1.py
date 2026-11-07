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
        source=(HERE.parents[2]/'evidence/qualification/current-output-w-hosted-v4/templates/fixture_runner.py').read_text()
        patched=module.patch_fixture_runner(source)
        self.assertIn("QUALIFICATION_TLS_CA_CERTIFICATE",patched)
        self.assertIn("QUALIFICATION_TLS_SERVER_CERTIFICATE",patched)
        self.assertIn("'AWS_CA_BUNDLE':str(ca),'SSL_CERT_FILE':str(ca)",patched)
        self.assertIn("tls.load_cert_chain(cert,key)",patched)
        self.assertEqual(patched.count("tls.load_cert_chain(cert,key)"),1)
        self.assertIn("for case in runtime_cases:",patched)
        self.assertIn("negative_cases",patched)

    def test_runner_patch_refuses_unexpected_anchor_drift(self):
        source=(HERE.parents[2]/'evidence/qualification/current-output-w-hosted-v4/templates/fixture_runner.py').read_text()
        with self.assertRaisesRegex(ValueError,'TLS_BLOCK_ANCHOR_DRIFT'):
            module.patch_fixture_runner(source.replace("QUALIFICATION_TLS_CERTIFICATE","QUALIFICATION_TLS_CERTIFICATE_CHANGED",1))

    def test_workflow_resolution_uses_exact_repository_route(self):
        contract=json.loads((HERE/'qualification-inputs-v1.json').read_text())
        with tempfile.TemporaryDirectory() as temp:
            repo=Path(temp); cap_root=repo/'Level2/research/experiments/lambda/granular-v3/capture-v10'
            candidate=cap_root/contract['candidate_refs']['workflow']['path']; candidate.parent.mkdir(parents=True)
            candidate.write_bytes((HERE/'workflow-candidate-v1.yml').read_bytes())
            actual=repo/'.github/workflows/edinburgh-granular-v3-output-w-qualification-reuse.yml'
            actual.parent.mkdir(parents=True); actual.write_bytes(candidate.read_bytes())
            resolved=driver.resolve_reviewed_workflow(cap_root,'.github/workflows/edinburgh-granular-v3-output-w-qualification-reuse.yml',contract['workflow_ref'])
            self.assertEqual(resolved.resolve(),actual.resolve())

    def test_actual_runner_checkout_layout_binds_cap_candidate_to_repo_workflow(self):
        contract=json.loads((HERE/'qualification-inputs-v1.json').read_text())
        candidate_bytes=(HERE/'workflow-candidate-v1.yml').read_bytes()
        with tempfile.TemporaryDirectory() as temp:
            repo=Path(temp)
            cap_root=repo/'Level2/research/experiments/lambda/granular-v3/capture-v10'
            workflow=repo/'.github/workflows/edinburgh-granular-v3-output-w-qualification-reuse.yml'
            candidate=cap_root/contract['candidate_refs']['workflow']['path']
            candidate.parent.mkdir(parents=True);candidate.write_bytes(candidate_bytes)
            workflow.parent.mkdir(parents=True);workflow.write_bytes(candidate_bytes)
            self.assertFalse((cap_root/'.github/workflows/edinburgh-granular-v3-output-w-qualification-reuse.yml').exists())
            candidate_ref,actual=driver.validate_workflow_binding(
                cap_root,contract,
                '.github/workflows/edinburgh-granular-v3-output-w-qualification-reuse.yml')
            self.assertEqual(candidate_ref.resolve(),candidate.resolve())
            self.assertEqual(actual.resolve(),workflow.resolve())
            source=Path(driver.__file__).read_text()
            self.assertIn("workflow,actual_workflow=validate_workflow_binding(root,c,workflow_file)",source)
            workflow.write_bytes(candidate_bytes+b'\n# checkout drift\n')
            with self.assertRaisesRegex(driver.Refused,'WORKFLOW_BYTES_BINDING'):
                driver.validate_workflow_binding(
                    cap_root,contract,'.github/workflows/edinburgh-granular-v3-output-w-qualification-reuse.yml')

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
        self.assertEqual(contract['tls_helper_ref'],contract['candidate_refs']['tls_helper'])
        self.assertTrue(all('current-output-w-registered-qualification-v19/' in row['path']
                            for row in contract['candidate_refs'].values()))
        cap_prefix='Level2/research/experiments/lambda/granular-v3/capture-v10/'
        candidate_dir=contract['root_review_path'].removesuffix('/root-review-v1.json')
        required_sparse=(
            '/'+driver.WORKFLOW_REPO_REL,
            '/'+cap_prefix+candidate_dir+'/',
            '/'+cap_prefix+contract['source_build_contract_ref']['path'],
            '/'+cap_prefix+contract['source_build_review_ref']['path'],
            '/'+cap_prefix+contract['fixture_runner_base_ref']['path'],
            '/'+cap_prefix+'evidence/qualification/current-output-w-hosted-v4/templates/fixture-plan.json',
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


class OriginalBuildRunBindingTests(unittest.TestCase):
    def valid(self, **overrides):
        value={'run_id':str(driver.BUILD_RUN),'run_attempt':'1','head_sha':driver.HEAD_SHA}
        value.update(overrides)
        return value

    def test_accepts_exact_exported_string_identity_and_bounded_attempt(self):
        self.assertEqual(driver.original_build_binding(self.valid()),
                         (str(driver.BUILD_RUN),'1',driver.HEAD_SHA))
        self.assertEqual(driver.original_build_binding(self.valid(run_attempt='999999'))[1], '999999')

    def test_rejects_nonstring_or_wrong_run_id(self):
        for value in (driver.BUILD_RUN, True, str(driver.BUILD_RUN+1), '0'+str(driver.BUILD_RUN)):
            with self.subTest(value=value), self.assertRaisesRegex(driver.Refused,'ORIGINAL_BUILD_RUN_BINDING'):
                driver.original_build_binding(self.valid(run_id=value))

    def test_rejects_noncanonical_or_out_of_bound_attempt(self):
        for value in (1, True, '0', '-1', '+1', '01', '1000000', '١', ' 1', '1 '):
            with self.subTest(value=value), self.assertRaisesRegex(driver.Refused,'ORIGINAL_BUILD_RUN_BINDING'):
                driver.original_build_binding(self.valid(run_attempt=value))

    def test_rejects_wrong_head_and_nonstring_head(self):
        for value in ('183e8f400d7b5b656030d70a8d8063fe9d73bc3b', True, None):
            with self.subTest(value=value), self.assertRaisesRegex(driver.Refused,'ORIGINAL_BUILD_RUN_BINDING'):
                driver.original_build_binding(self.valid(head_sha=value))

    def test_manifest_must_match_receipt_identity_exactly(self):
        receipt=self.valid(); manifest=self.valid()
        self.assertEqual(driver.validate_build_bindings(receipt,manifest),
                         (str(driver.BUILD_RUN),'1',driver.HEAD_SHA))
        for key,value in [('run_attempt','2')]:
            bad=dict(manifest);bad[key]=value
            with self.subTest(key=key), self.assertRaisesRegex(driver.Refused,'HANDOFF_MANIFEST_ORIGINAL_RUN'):
                driver.validate_build_bindings(receipt,bad)

if __name__=='__main__': unittest.main()
