from __future__ import annotations
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import unittest

HERE=Path(__file__).resolve().parent
CAP=HERE.parents[2]
spec=importlib.util.spec_from_file_location('w_qualification_driver_v10_fixture_plan',HERE/'qualification_driver_v1.py')
driver=importlib.util.module_from_spec(spec);sys.modules[spec.name]=driver;spec.loader.exec_module(driver)
writer_spec=importlib.util.spec_from_file_location('w_build_writer_v5_fixture_reconstruction',CAP/'evidence/qualification/current-output-w-hosted-v5/hosted_w_driver_v5.py')
writer=importlib.util.module_from_spec(writer_spec);sys.modules[writer_spec.name]=writer;writer_spec.loader.exec_module(writer)

class FixturePlanReconstructionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contract=json.loads((HERE/'qualification-inputs-v1.json').read_bytes())
        cls.source_contract=json.loads(driver.pin(CAP,cls.contract['source_build_contract_ref']).read_bytes())
        cls.original=json.loads(driver.pin(CAP,cls.source_contract['control_refs']['fixture_plan']).read_bytes())
        cls.build={
            'worker_sha256':'1'*64,
            'worker_zip_sha256':'2'*64,
        }
        cls.source_manifest_sha='3'*64
        cls.build_manifest_sha='4'*64

    def actual_writer_plan(self):
        import tempfile
        with tempfile.TemporaryDirectory(dir=CAP) as td:
            stage=Path(td)/'stage';source=stage/'source'
            for rel in ('results','tools','source/python'):(stage/rel).mkdir(parents=True,exist_ok=True)
            source_manifest=(json.dumps({'source':'synthetic test manifest'},sort_keys=True)+'\n').encode()
            (source/'SOURCE-CANDIDATE-MANIFEST.json').write_bytes(source_manifest)
            exporter_ref=self.source_contract['fixture_source_body_refs']['python/exporter_memory_fixture.py']
            exporter=driver.pin(CAP,exporter_ref).read_bytes()
            (source/'python/exporter_memory_fixture.py').write_bytes(exporter)
            build_body=b'{"build":"synthetic offline writer integration"}\n'
            (stage/'results/build-manifest.json').write_bytes(build_body)
            worker_sha='1'*64;package_sha='2'*64
            writer.prepare_fixture(CAP,stage,self.source_contract,source,worker_sha,package_sha,
                                   hashlib.sha256(source_manifest).hexdigest())
            plan=json.loads((stage/'tools/fixture-plan.json').read_bytes())
            return plan,hashlib.sha256(source_manifest).hexdigest(),hashlib.sha256(build_body).hexdigest(),{
                'worker_sha256':worker_sha,'worker_zip_sha256':package_sha,
            }

    def test_actual_v5_writer_plan_matches_exact_reconstruction_and_baseline(self):
        self.assertEqual(driver.matrix_sha(self.original),self.contract['fixture_matrix_sha256'])
        actual,source_sha,build_manifest_sha,build=self.actual_writer_plan()
        self.assertEqual(len(actual['cases']),6)
        self.assertEqual(len(actual['negative_cases']),5)
        # The v5 writer changes package/layer identities inside case rows, so the
        # emitted plan hash must not be compared directly with the pre-build matrix.
        self.assertNotEqual(driver.matrix_sha(actual),self.contract['fixture_matrix_sha256'])
        expected=driver.verify_built_fixture_plan(CAP,self.contract,build,source_sha,build_manifest_sha,copy.deepcopy(actual))
        self.assertEqual(actual,expected)

    def test_exact_v5_writer_plan_rejects_a_changed_case(self):
        actual,source_sha,build_manifest_sha,build=self.actual_writer_plan()
        bad=copy.deepcopy(actual);bad['cases'][0]['cell']['row_count']+=1
        with self.assertRaisesRegex(driver.Refused,'BUILD_ARTIFACT_FIXTURE_PLAN_BINDING'):
            driver.verify_built_fixture_plan(CAP,self.contract,build,source_sha,build_manifest_sha,bad)

    def test_rejects_changed_approved_baseline_matrix_pin(self):
        bad_contract=dict(self.contract,fixture_matrix_sha256='0'*64)
        with self.assertRaisesRegex(driver.Refused,'PINNED_BASE_FIXTURE_MATRIX_BINDING'):
            driver.reconstruct_writer_fixture_plan(CAP,bad_contract,self.build,self.source_manifest_sha,self.build_manifest_sha)

if __name__=='__main__':
    unittest.main()
