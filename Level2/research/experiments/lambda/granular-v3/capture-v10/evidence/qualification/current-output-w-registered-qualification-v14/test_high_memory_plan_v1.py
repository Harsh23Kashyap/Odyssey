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
CANDIDATE=HERE
WRITER_PATH=ROOT/"evidence/qualification/current-output-w-hosted-v5/hosted_w_driver_v5.py"

def load_writer():
 spec=importlib.util.spec_from_file_location("v12_actual_v5_fixture_writer",WRITER_PATH)
 module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module)
 return module

class HighMemoryCandidateTests(unittest.TestCase):
 def test_actual_v5_writer_base_plan_is_verified_then_projected(self):
  contract=json.loads((HERE/"qualification-inputs-v1.json").read_bytes())
  source_contract=json.loads(driver.pin(ROOT,contract["source_build_contract_ref"]).read_bytes())
  original=json.loads(driver.pin(ROOT,source_contract["control_refs"]["fixture_plan"]).read_bytes())
  self.assertEqual(driver.matrix_sha(original),contract["base_fixture_matrix_sha256"])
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
   local_contract=copy.deepcopy(contract)
   local_ref=local_contract["candidate_refs"]["projected_fixture_plan"]
   projected_path=HERE/"fixture-plan-high-memory-v1.json"
   projected_bytes=projected_path.read_bytes()
   local_ref.update({"path":projected_path.relative_to(ROOT).as_posix(),"bytes":len(projected_bytes),"sha256":hashlib.sha256(projected_bytes).hexdigest()})
   result=driver.verify_built_fixture_plan(ROOT,local_contract,build,source_sha,build_sha,actual)
   static=json.loads(projected_bytes)
   replacements={
    build["worker_sha256"]:original["output_bootstrap_sha256"],
    build["worker_zip_sha256"]:original["output_package_sha256"],
    source_sha:original["source_candidate_manifest_sha256"],
    driver.HELPER:original["canonical_helper_binary_sha256"],
    driver.LAYER:original["canonical_telemetry_layer_sha256"],
    build_sha:original["output_build_manifest_sha256"],
    driver.SOURCE:original["canonical_helper_source_freeze_sha256"],
    source_contract["current_worker_sha256"]:original["main_worker_sha256"],
   }
   def normalize(value):
    if isinstance(value,dict):return {k:normalize(v) for k,v in value.items()}
    if isinstance(value,list):return [normalize(v) for v in value]
    if isinstance(value,str):return replacements.get(value,value)
    return value
   normalized=normalize(result)
   normalized["al2023_loaded_image_id"]=original["al2023_loaded_image_id"]
   normalized["al2023_image_config_digest"]=original["al2023_image_config_digest"]
   normalized["source_freeze_sha256"]=original["source_freeze_sha256"]
   self.assertEqual(normalized,static)
   self.assertNotEqual(driver.matrix_sha(actual),driver.matrix_sha(result))

 def test_target_matrix_and_five_negative_controls(self):
  plan=json.loads((CANDIDATE/"fixture-plan-high-memory-v1.json").read_text())
  catalog=json.loads((ROOT/"evidence/qualification/output-only-deployment-v2/source-candidates/output-digest-windowed-r1/config/workloads.json").read_text())
  self.assertEqual({c["cell"]["cell_id"] for c in plan["cases"]},{f"W{f}-{n}-m10240" for f in ("ipc","parquet") for n in (1000,10000,100000)})
  catalog_by_id={row["cell_id"]:row for row in catalog["output_cells"]}
  for case in plan["cases"]:
   cell=case["cell"];target=catalog_by_id[cell["cell_id"]]
   for key in ("memory_mb","format","row_count","scale_factor","target_partitions"):
    self.assertEqual(cell[key],target[key],(cell["cell_id"],key))
   self.assertEqual(cell["query"],cell["cell_id"])
  self.assertTrue(all(c["cell"]["memory_mb"]==10240 and c["request"]["preinvoke_snapshot"]["values"]["memory_mb"]==10240 for c in plan["cases"]))
  self.assertEqual(plan["negative_cases"],["wrong_bytes","corrupt_ipc_payload","wrong_row_count","schema_mismatch","logical_digest_mismatch"])
  runtime=driver.expected_runtime_cases(plan)
  self.assertEqual(len(runtime),11)
  self.assertEqual([row["request_id"] for row in runtime[6:]], ["linux-negative-bad-bytes","linux-negative-bad-rows","linux-negative-bad-schema","linux-negative-bad-digest","linux-negative-corrupt-full-get"])
 def test_runner_sets_configured_memory_and_keeps_2g_functional_cgroup(self):
  source=(ROOT/"evidence/qualification/current-output-w-hosted-v4/templates/fixture_runner.py").read_text()
  tls_patched=tls.patch_fixture_runner(source)
  patched=driver.patch_fixture_runner_next_barrier(tls_patched)
  self.assertIn("'AWS_LAMBDA_FUNCTION_MEMORY_SIZE':str(cases[0]['cell']['memory_mb'])",patched)
  self.assertNotIn("'AWS_LAMBDA_FUNCTION_MEMORY_SIZE':'1769'",patched)
  driver_source=Path(driver.__file__).read_text()
  self.assertIn("'--memory=2g'",driver_source)
  self.assertIn("'--tmpfs','/tmp:rw,nosuid,nodev,size=2g'",driver_source)
  self.assertEqual(patched.count("wait_for_invocation_next_barrier(rt_state,ext_state,case_index+1,args.timeout_seconds)"),1)
  for marker in ("('bad_bytes',lambda r:r['output_fixture'].__setitem__('bytes',r['output_fixture']['bytes']+1))",
                 "('bad_rows',lambda r:r['output_fixture'].__setitem__('row_count',r['output_fixture']['row_count']+1))",
                 "('bad_schema',lambda r:r['output_fixture']['schema'][0].__setitem__('name','tampered'))",
                 "('bad_digest',lambda r:r['output_fixture']['logical_digest'].__setitem__('ordered_sha256','0'*64))",
                 "('corrupt_full_get',lambda r:None)"):
   self.assertIn(marker,patched)

if __name__=="__main__": unittest.main()
