from pathlib import Path
import hashlib, importlib.util, json, sys, unittest, threading, tempfile, time, subprocess, os
from urllib.request import Request, ProxyHandler, build_opener
from urllib.error import HTTPError

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
V1=ROOT/"evidence/qualification/repaired-instrument-warm-protocol-v1"
SOURCE_PYTHON=HERE/"input-bundle-actual-v4/source-root/python"
sys.path.insert(0,str(V1))
sys.path.insert(0,str(SOURCE_PYTHON))

def load(path,name):
 spec=importlib.util.spec_from_file_location(name,path)
 module=importlib.util.module_from_spec(spec)
 sys.modules[name]=module
 spec.loader.exec_module(module)
 return module

fixture=load(HERE/"pressure_fixture_v3.py","pressure_fixture_v3_under_test")
stager=load(HERE/"stage_input_bundle_v3.py","stage_input_bundle_v3_under_test")

class PressureFixtureV3Tests(unittest.TestCase):
 def test_v3_stager_binds_new_fixture_and_leaves_v2_sources_pinned(self):
  actual=json.loads((HERE/"build-actual-v1/build-result.json").read_text())
  binary=ROOT/actual["path"]
  paths,expected,_=stager.collect_paths(binary,actual["sha256"])
  candidate=HERE/"pressure_fixture_v3.py"
  digest=hashlib.sha256(candidate.read_bytes()).hexdigest()
  self.assertEqual(paths["pressure_fixture.py"],candidate)
  self.assertEqual(expected["pressure_fixture.py"],digest)
  self.assertEqual(stager.EXPECTED_PRESSURE_FIXTURE_SHA256,digest)
  self.assertEqual(hashlib.sha256((HERE/"pressure_fixture_v2.py").read_bytes()).hexdigest(),
                   "663d931c152737d6a39f07eafd5a0ecd38dd0bd14969f80beb61e4f3e0484ce4")
  v2_stager=(HERE/"stage_input_bundle_v2.py").read_text()
  self.assertIn('V2_PRESSURE_FIXTURE=HERE/"pressure_fixture_v2.py"',v2_stager)
  self.assertNotIn("pressure_fixture_v3.py",v2_stager)

 def test_gate_policy_selects_real_off_control_artifact_and_marks_sink_failure_na(self):
  prefix="campaigns/fixture-campaign/requests/request-1"
  on=fixture.pressure_gate_policy("on",None,prefix)
  off=fixture.pressure_gate_policy("off",None,prefix)
  cap=fixture.pressure_gate_policy("on","trace_cap",prefix)
  sink=fixture.pressure_gate_policy("on","collector_sink_failure",prefix)
  self.assertEqual(on["key_suffix"],prefix+"/trace/chunk-00000000.gtrace")
  self.assertEqual(cap["key_suffix"],prefix+"/trace/chunk-00000000.gtrace")
  self.assertEqual(off["applicability"],"REQUIRED")
  self.assertEqual(off["gate_kind"],"trace_index_control_artifact")
  self.assertEqual(off["key_suffix"],prefix+"/trace/trace-index.json")
  self.assertEqual(sink["applicability"],"NOT_APPLICABLE")
  self.assertIsNone(sink["key_suffix"])
  self.assertFalse(fixture.network_overlap_contract_satisfied(
      {"applicability":"NOT_APPLICABLE","verified":False,"rounds":[{"applicability":"NOT_APPLICABLE","verified":False,"gate_observed":False,"observed_worker_chunk_put_count":0}]},None))
  self.assertTrue(fixture.network_overlap_contract_satisfied(
      {"applicability":"REQUIRED","verified":True,"rounds":[{"applicability":"REQUIRED","verified":True,"gate_observed":True}]},None))
  self.assertFalse(fixture.network_overlap_contract_satisfied(
      {"applicability":"REQUIRED","verified":False,"rounds":[{"applicability":"REQUIRED","verified":False,"gate_observed":False}]},None))

 def test_off_gate_is_bound_to_unconditional_real_trace_index_upload_and_keeps_zero_chunk_check(self):
  production=(HERE/"input-bundle-actual-v4/source-root/src/bin/remote_trace_session.rs").read_text()
  start=production.index("fn start_trace_artifacts(")
  index=production.index('hash_file(&trace.join("trace-index.json")',start)
  upload=production.index("let index_ref = upload_artifact(",index)
  journals=production.index('for filename in ["chunks.jsonl", "uploads.jsonl", "collector-s3.jsonl"]',upload)
  self.assertLess(index,upload);self.assertLess(upload,journals)
  source=(HERE/"pressure_fixture_v3.py").read_text()
  self.assertIn('elif args.trace_mode == "off" and args.fault_case is None:',source)
  self.assertIn('if index.get("written_events", 0) != 0 or chunks or metadata:',source)
  self.assertIn("trace_index_control_artifact",source)

 def test_sink_failure_na_is_accepted_only_when_real_fault_retention_checks_pass(self):
  overlap=fixture.aggregate_pressure_overlaps([{
   "applicability":"NOT_APPLICABLE","verified":False,"gate_observed":False,
   "observed_worker_chunk_put_count":0}],1)
  self.assertFalse(overlap["verified"])
  alloc=[{"boundary":name,"cap_bytes":31*1024*1024,"high_water_bytes":1*1024*1024,
          "denied_allocations":0} for name in ("startup","shutdown")]
  receipt={"status":"INCOMPLETE","trace_complete":False,"resources_complete":True,
           "archive_complete":True,"final_workspace_cleanup":False}
  round_result={"late_receipt":receipt,"worker_before_runtime_done":{"trace_complete":False},
   "retention_integrity":{"audit":{"complete":True}},"helper_receipt_settled":True,
   "helper_receipt_incomplete":True,"partial_workspace_retained":True}
  kwargs={"extension_exit_code":0,"round_results":[round_result],
   "sampler_domains_count":1,"requested_rounds":1,"pressure_overlap":overlap,
   "fallible_exhaustion":{"observed":True},
   "helper_launcher_rlimit":{"requested_bytes":40*1024*1024,"effective_bytes":40*1024*1024,
      "hard_bytes":40*1024*1024,"vm_size_before_bytes":10*1024*1024},
   "helper_allocator_snapshots":alloc,"fault_case":"collector_sink_failure"}
  self.assertTrue(fixture.completion_predicate(**kwargs))
  round_result["partial_workspace_retained"]=False
  self.assertFalse(fixture.completion_predicate(**kwargs))
  round_result["partial_workspace_retained"]=True
  round_result["late_receipt"]=dict(receipt,trace_complete=True)
  self.assertFalse(fixture.completion_predicate(**kwargs))

 def _exercise_gate(self, policy, key_suffix, enabled=True, probe_wrong_key=False):
  events=[]; objects={}; entered=threading.Event(); release=threading.Event()
  with tempfile.TemporaryDirectory() as td:
   gate={"enabled":enabled,"key_suffix":key_suffix,"entered":entered,"release":release,
         "timeout_seconds":3,"lock":threading.Lock()}
   handler=fixture.gate_aware_s3_handler(objects,events,Path(td),gate)
   server=fixture.harness.ThreadingHTTPServer(("127.0.0.1",0),handler)
   thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
   opener=build_opener(ProxyHandler({}))
   def put(suffix):
    body=b"gate-body"
    req=Request(f"http://127.0.0.1:{server.server_port}/{fixture.BUCKET}/{suffix}",
       data=body,headers={"If-None-Match":"*","x-amz-meta-sha256":hashlib.sha256(body).hexdigest()},method="PUT")
    return opener.open(req,timeout=4).status
   try:
    if probe_wrong_key:
     self.assertEqual(put(key_suffix.rsplit("/",2)[0]+"/trace/chunk-00000000.gtrace"),200)
     self.assertFalse(entered.is_set(),"chunk PUT must not trigger an OFF index gate")
    suffix=key_suffix or f"campaigns/{fixture.CAMPAIGN}/requests/test/trace/disabled-probe"
    result={}
    sender=threading.Thread(target=lambda: result.setdefault("status",put(suffix)),daemon=True)
    sender.start()
    if enabled and key_suffix:
     self.assertTrue(entered.wait(2),"expected target PUT did not enter gate")
     self.assertTrue(sender.is_alive(),"target PUT response was not held")
     release.set()
    sender.join(4)
    self.assertFalse(sender.is_alive(),"PUT request did not finish")
    self.assertEqual(result.get("status"),200)
    self.assertEqual(entered.is_set(),enabled and key_suffix is not None)
    return events,gate
   finally:
    release.set(); server.shutdown(); server.server_close(); thread.join(2)

 def test_loopback_off_gate_holds_only_trace_index_put(self):
  policy=fixture.pressure_gate_policy("off",None,"campaigns/fixture-campaign/requests/r")
  events,gate=self._exercise_gate(policy,policy["key_suffix"],probe_wrong_key=True)
  target=[e for e in events if e.get("key","").endswith("trace-index.json")]
  self.assertEqual(len(target),1)
  self.assertTrue(target[0].get("response_gate_released"))
  self.assertGreater(target[0].get("response_hold_ns",0),0)

 def test_loopback_on_and_trace_cap_still_hold_chunk_zero(self):
  for mode,fault in (("on",None),("on","trace_cap")):
   with self.subTest(fault=fault):
    policy=fixture.pressure_gate_policy(mode,fault,"campaigns/fixture-campaign/requests/r")
    events,gate=self._exercise_gate(policy,policy["key_suffix"])
    target=[e for e in events if e.get("key","").endswith("chunk-00000000.gtrace")]
    self.assertEqual(len(target),1)
    self.assertTrue(target[0].get("response_gate_released"))
    self.assertGreater(target[0].get("response_hold_ns",0),0)

 def test_loopback_sink_failure_disabled_gate_does_not_hold(self):
  policy=fixture.pressure_gate_policy("on","collector_sink_failure","campaigns/fixture-campaign/requests/r")
  self.assertIsNone(policy["key_suffix"])
  events,gate=self._exercise_gate(policy,None,enabled=False)
  self.assertEqual(len(events),1)
  self.assertNotIn("response_gate_released",events[0])

 def test_required_overlap_rejects_missing_or_empty_round_evidence(self):
  for rounds in (None,[],()):
   self.assertFalse(fixture.network_overlap_contract_satisfied(
    {"applicability":"REQUIRED","verified":True,"rounds":rounds},None))
  self.assertFalse(fixture.network_overlap_contract_satisfied(
   {"applicability":"REQUIRED","verified":True,"rounds":[None]},None))

 def test_cli_rejects_trace_off_with_fault_injection(self):
  proc=subprocess.run([sys.executable,str(HERE/"pressure_fixture_v3.py"),
   "--binary","/bin/true","--probe-binary","/bin/true",
   "--supplemental-probe-source",str(HERE/"pressure_fixture_v3.py"),
   "--output",str(HERE),"--binding-plan",str(HERE/"stage_input_bundle_v3.py"),
   "--launcher-binary","/bin/true","--trace-mode","off",
   "--fault-case","collector_sink_failure"],capture_output=True,text=True,timeout=5,env={**os.environ,"PYTHONPATH":str(SOURCE_PYTHON)})
  self.assertEqual(proc.returncode,2)
  self.assertIn("trace-off fault injection is unsupported",proc.stderr)

 def test_v3_preserves_live_worker_and_helper_pressure_limits(self):
  source=(HERE/"pressure_fixture_v3.py").read_text()
  self.assertIn('live > 16 * 1024 * 1024',source)
  self.assertIn('peak < 12 * 1024 * 1024',source)
  self.assertIn('int(fields["pressure_bytes"]) != 10 * 1024 * 1024',source)
  self.assertIn('<= 40 * 1024 * 1024',source)
  self.assertIn('requested_bytes") == 40 * 1024 * 1024',source)
  self.assertIn('31 * 1024 * 1024',source)

if __name__=="__main__":
 unittest.main()
