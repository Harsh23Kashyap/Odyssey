from __future__ import annotations
import copy
import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
import qualification_driver_v1 as driver
import tls_fixture_v1 as tls

HERE=Path(__file__).resolve().parent
ROOT=next(p for p in HERE.parents if (p/"python/record_command.py").is_file())
WRITER_PATH=ROOT/"evidence/qualification/current-output-w-hosted-v5/hosted_w_driver_v5.py"

def load_writer():
 spec=importlib.util.spec_from_file_location("w19_actual_v5_fixture_writer",WRITER_PATH)
 module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module)
 return module

class LowMemoryCandidateTests(unittest.TestCase):
 def test_actual_v5_writer_keeps_original_1769_matrix_unchanged(self):
  contract=json.loads((HERE/"qualification-inputs-v1.json").read_bytes())
  source_contract=json.loads(driver.pin(ROOT,contract["source_build_contract_ref"]).read_bytes())
  original=json.loads(driver.pin(ROOT,source_contract["control_refs"]["fixture_plan"]).read_bytes())
  self.assertEqual(driver.matrix_sha(original),contract["base_fixture_matrix_sha256"])
  self.assertEqual(driver.cell_matrix_sha(original),contract["base_cell_matrix_sha256"])
  with tempfile.TemporaryDirectory(dir=ROOT) as temp:
   stage=Path(temp)/"stage";source=stage/"source"
   for rel in ("results","tools","source/python"):(stage/rel).mkdir(parents=True,exist_ok=True)
   source_manifest=(json.dumps({"source":"synthetic test manifest"},sort_keys=True)+"\n").encode()
   exporter_ref=source_contract["fixture_source_body_refs"]["python/exporter_memory_fixture.py"]
   (source/"SOURCE-CANDIDATE-MANIFEST.json").write_bytes(source_manifest)
   (source/"python/exporter_memory_fixture.py").write_bytes(driver.pin(ROOT,exporter_ref).read_bytes())
   build_body=b'{"build":"synthetic offline writer integration"}\n'
   (stage/"results/build-manifest.json").write_bytes(build_body)
   build={"worker_sha256":"1"*64,"worker_zip_sha256":"2"*64}
   source_sha=hashlib.sha256(source_manifest).hexdigest();build_sha=hashlib.sha256(build_body).hexdigest()
   load_writer().prepare_fixture(ROOT,stage,source_contract,source,build["worker_sha256"],build["worker_zip_sha256"],source_sha)
   actual=json.loads((stage/"tools/fixture-plan.json").read_bytes())
   result=driver.verify_built_fixture_plan(ROOT,contract,build,source_sha,build_sha,actual)
   self.assertEqual(result,actual)
   self.assertEqual(driver.cell_matrix_sha(actual),driver.cell_matrix_sha(original))
   self.assertEqual(actual["negative_cases"],original["negative_cases"])
   self.assertEqual([row["request_id"] for row in actual["cases"]],[row["request_id"] for row in original["cases"]])
   self.assertTrue(all(row["cell"]==base["cell"] for row,base in zip(actual["cases"],original["cases"],strict=True)))
   tampered=copy.deepcopy(actual);tampered["cases"][0]["cell"]["memory_mb"]=10240
   with self.assertRaisesRegex(driver.Refused,"BUILD_ARTIFACT_FIXTURE_PLAN_BINDING"):
    driver.verify_built_fixture_plan(ROOT,contract,build,source_sha,build_sha,tampered)

 def test_pinned_actual_build_manifest_reconstructs_low_plan(self):
  contract=json.loads((HERE/"qualification-inputs-v1.json").read_bytes())
  build=json.loads(driver.pin(ROOT,contract["candidate_refs"]["output_build_manifest"]).read_bytes())
  build_sha=hashlib.sha256(driver.pin(ROOT,contract["candidate_refs"]["output_build_manifest"]).read_bytes()).hexdigest()
  expected=driver.reconstruct_writer_fixture_plan(ROOT,contract,build,build["output_source_manifest_sha256"],build_sha)
  static=json.loads(driver.pin(ROOT,contract["candidate_refs"]["low_memory_fixture_plan"]).read_bytes())
  self.assertEqual(expected,static)
  self.assertEqual(driver.matrix_sha(static),contract["fixture_matrix_sha256"])
  self.assertEqual(driver.cell_matrix_sha(static),contract["base_cell_matrix_sha256"])

 def test_low_memory_cells_match_catalog_and_preserve_five_negative_controls(self):
  plan=json.loads(driver.pin(ROOT,json.loads((HERE/"qualification-inputs-v1.json").read_bytes())["candidate_refs"]["low_memory_fixture_plan"]).read_bytes())
  contract=json.loads((HERE/"qualification-inputs-v1.json").read_bytes())
  catalog=json.loads(driver.pin(ROOT,contract["workload_catalog_ref"]).read_bytes())
  expected={f"W{fmt}-{n}-m1769" for fmt in ("ipc","parquet") for n in (1000,10000,100000)}
  self.assertEqual({row["cell"]["cell_id"] for row in plan["cases"]},expected)
  self.assertEqual(plan["negative_cases"],["wrong_bytes","corrupt_ipc_payload","wrong_row_count","schema_mismatch","logical_digest_mismatch"])
  catalog_by_id={row["cell_id"]:row for row in catalog["output_cells"]}
  for case in plan["cases"]:
   cell=case["cell"];target=catalog_by_id[cell["cell_id"]]
   for key in ("memory_mb","format","row_count","scale_factor","target_partitions"):
    self.assertEqual(cell[key],target[key],(cell["cell_id"],key))
   self.assertEqual(cell["memory_mb"],1769)
   self.assertEqual(cell["query"],cell["cell_id"])
   self.assertEqual(case["request"]["preinvoke_snapshot"]["values"]["memory_mb"],1769)
  self.assertEqual(driver.cell_matrix_sha(plan),contract["base_cell_matrix_sha256"])
  self.assertEqual(driver.matrix_sha(plan),contract["low_memory_fixture_matrix_sha256"])

 def test_runner_simulates_1769_with_two_gib_functional_container(self):
  contract=json.loads((HERE/"qualification-inputs-v1.json").read_bytes())
  plan=json.loads((HERE/"fixture-plan-low-memory-v1.json").read_bytes())
  source=(ROOT/"evidence/qualification/current-output-w-hosted-v4/templates/fixture_runner.py").read_text()
  patched=driver.patch_fixture_runner_next_barrier(tls.patch_fixture_runner(source))
  self.assertIn("'AWS_LAMBDA_FUNCTION_MEMORY_SIZE':str(cases[0]['cell']['memory_mb'])",patched)
  self.assertNotIn("AWS_LAMBDA_FUNCTION_MEMORY_SIZE':'10240'",patched)
  self.assertEqual({row["cell"]["memory_mb"] for row in plan["cases"]},{1769})
  self.assertEqual(contract["memory_contract"]["simulated_lambda_memory_mb"],1769)
  self.assertEqual(contract["memory_contract"]["local_container_memory_limit_bytes"],2*1024**3)
  self.assertFalse(contract["memory_contract"]["lambda_memory_qualification"])
  self.assertFalse(contract["memory_contract"]["resource_envelope_claim"])
  self.assertFalse(contract["memory_contract"]["performance_claim"])
  self.assertIn("'--memory=2g'",Path(driver.__file__).read_text())
  self.assertIn("'--tmpfs','/tmp:rw,nosuid,nodev,size=2g'",Path(driver.__file__).read_text())

if __name__=="__main__": unittest.main()
