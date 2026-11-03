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

fixture=load(HERE/"pressure_fixture_v4.py","pressure_fixture_v4_under_test")
stager=load(HERE/"stage_input_bundle_v4.py","stage_input_bundle_v4_under_test")

class PressureFixtureV4Tests(unittest.TestCase):
 def test_v4_twenty_round_http_retirement_preserves_history_and_hot_caps(self):
  events=[]; objects={}
  with tempfile.TemporaryDirectory() as td:
   gate={"enabled":False,"key_suffix":None,"entered":threading.Event(),
         "release":threading.Event(),"timeout_seconds":1,"lock":threading.Lock()}
   handler=fixture.gate_aware_s3_handler(objects,events,Path(td),gate)
   server=fixture.harness.ThreadingHTTPServer(("127.0.0.1",0),handler)
   thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
   opener=build_opener(ProxyHandler({}))
   def request(method,key,body=None,extra_headers=None):
    data=body if method=="PUT" else None
    headers={"If-None-Match":"*","x-amz-meta-sha256":hashlib.sha256(body).hexdigest()} if method=="PUT" else {}
    headers.update(extra_headers or {})
    req=Request(f"http://127.0.0.1:{server.server_port}/{fixture.BUCKET}/{key}",
       data=data,headers=headers,method=method)
    try:
     with opener.open(req,timeout=4) as response: return response.status,response.read(),response.headers
    except HTTPError as exc: return exc.code,exc.read(),exc.headers
   try:
    retired_keys=[]
    for round_no in range(20):
     rid=f"r{round_no:02d}"
     prefix=f"campaigns/{fixture.CAMPAIGN}/requests/{rid}"
     for i in range(13):
      key=f"{prefix}/trace/object-{i:02d}"
      body=f"{rid}-request-{i}".encode()
      self.assertEqual(request("PUT",key,body)[0],200); retired_keys.append((key,body))
     platform=[]
     for suffix in ("platform-raw", "platform-status-a", "platform-status-b"):
      key=f"campaigns/{fixture.CAMPAIGN}/{suffix}/{rid}"
      if suffix=="platform-raw":
       body=json.dumps({"requestId":rid,"round":round_no},sort_keys=True).encode()
      else:
       body=json.dumps({"runtime_done_archived_requests":[rid],
        "helper_capture_archived_requests":[rid],"accepted_batches":1,"exported_batches":1},sort_keys=True).encode()
      self.assertEqual(request("PUT",key,body)[0],200); platform.append((key,body))
     self.assertEqual(handler.retire_prefix(prefix)["object_count"],13)
     retired_platform=handler.retire_completed_platform_payloads(rid)
     self.assertEqual(len(retired_platform["retired"]),3)
     retired_keys.extend(platform)
     self.assertLessEqual(len(objects),64)
     self.assertLessEqual(handler.state.stored_bytes,64*1024*1024)
    self.assertEqual(len(handler.state.retired),320)
    registry=Path(td)/"retired-object-registry.jsonl"
    self.assertLessEqual(registry.stat().st_size,4096*1024)
    reloaded=fixture.OwnedBoundedS3State({},events,td)
    self.assertEqual(len(reloaded.retired),320)
    self.assertEqual(len(objects),0)
    for key,body in (retired_keys[0],retired_keys[-1]):
     status,got,headers=request("GET",key)
     self.assertEqual((status,got),(200,body))
     self.assertEqual(headers.get("ETag"),'"'+hashlib.md5(body).hexdigest()+'"')
     self.assertEqual(headers.get("x-amz-meta-sha256"),hashlib.sha256(body).hexdigest())
     self.assertEqual(headers.get("x-amz-version-id"),"fixture-v1")
     self.assertEqual(request("GET",key,extra_headers={"If-Match":headers["ETag"]})[:2],(200,body))
     with opener.open(Request(f"http://127.0.0.1:{server.server_port}/{fixture.BUCKET}/{key}?versionId=fixture-v1",
        method="GET"),timeout=4) as exact_version:
      self.assertEqual((exact_version.status,exact_version.read()),(200,body))
     wrong=Request(f"http://127.0.0.1:{server.server_port}/{fixture.BUCKET}/{key}",
       headers={"If-Match":'"wrong"'},method="GET")
     with self.assertRaises(HTTPError) as mismatch: opener.open(wrong,timeout=4)
     self.assertEqual(mismatch.exception.code,412)
     wrong_version=Request(f"http://127.0.0.1:{server.server_port}/{fixture.BUCKET}/{key}?versionId=wrong",
       method="GET")
     with self.assertRaises(HTTPError) as version_mismatch: opener.open(wrong_version,timeout=4)
     self.assertEqual(version_mismatch.exception.code,412)
     status,_,headers=request("HEAD",key)
     self.assertEqual(status,200); self.assertEqual(int(headers["Content-Length"]),len(body))
     self.assertEqual(request("PUT",key,body)[0],412)
    row=handler.state.retired[retired_keys[0][0]]
    Path(row["body_path"]).write_bytes(b"corrupt")
    self.assertEqual(request("GET",retired_keys[0][0])[0],500)
   finally:
    server.shutdown(); server.server_close(); thread.join(2)

 def test_v4_pending_global_status_is_skipped_and_registry_exhaustion_fails_closed(self):
  events=[]; objects={}
  with tempfile.TemporaryDirectory() as td:
   state=fixture.OwnedBoundedS3State(objects,events,td)
   key=f"campaigns/{fixture.CAMPAIGN}/platform-status/pending"
   path=Path(td)/"uploaded-objects"/"status.body"; path.parent.mkdir(parents=True)
   body=json.dumps({"runtime_done_archived_requests":["r"],"helper_capture_archived_requests":["r"],
                    "accepted_batches":2,"exported_batches":1}).encode(); path.write_bytes(body)
   objects[key]={"body":body,"sha256":hashlib.sha256(body).hexdigest(),
                 "etag":'"'+hashlib.md5(body).hexdigest()+'"'}
   state.stored_bytes=len(body)
   events.append({"method":"PUT","status":200,"key":key,"body_path":str(path),
                  "bytes":len(body),"sha256":hashlib.sha256(body).hexdigest()})
   self.assertEqual(state.retire_completed_platform_payloads("r")["retired"],[])
   state.MAX_RETIRED_OBJECTS=0
   request_key=f"campaigns/{fixture.CAMPAIGN}/requests/r/trace/a"
   request_path=Path(td)/"uploaded-objects"/"request.body"; request_path.write_bytes(b"body")
   objects[request_key]={"body":b"body","sha256":hashlib.sha256(b"body").hexdigest(),
                         "etag":'"'+hashlib.md5(b"body").hexdigest()+'"'}
   state.stored_bytes+=4
   events.append({"method":"PUT","status":200,"key":request_key,"body_path":str(request_path),
                  "bytes":4,"sha256":hashlib.sha256(b"body").hexdigest()})
   with self.assertRaises(ValueError): state.retire_prefix(f"campaigns/{fixture.CAMPAIGN}/requests/r")
   self.assertIn(request_key,objects,"registry exhaustion must preserve hot source object")
  self.assertEqual(fixture.harness.MAX_S3_OBJECTS,64)
  self.assertEqual(fixture.harness.MAX_S3_TOTAL_BYTES,64*1024*1024)

 def test_v4_preexisting_body_name_collision_is_preserved_and_put_uses_next_name(self):
  with tempfile.TemporaryDirectory() as td:
   output=Path(td); body_dir=output/"uploaded-objects"; body_dir.mkdir()
   existing=body_dir/"object-0001.body"; existing.write_bytes(b"preexisting immutable data")
   events=[]; objects={}
   gate={"enabled":False,"key_suffix":None,"entered":threading.Event(),
         "release":threading.Event(),"timeout_seconds":1,"lock":threading.Lock()}
   handler=fixture.gate_aware_s3_handler(objects,events,output,gate)
   server=fixture.harness.ThreadingHTTPServer(("127.0.0.1",0),handler)
   thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
   body=b"new body after restart collision"
   key=f"campaigns/{fixture.CAMPAIGN}/requests/restart/trace/new"
   req=Request(f"http://127.0.0.1:{server.server_port}/{fixture.BUCKET}/{key}",data=body,
    headers={"If-None-Match":"*","x-amz-meta-sha256":hashlib.sha256(body).hexdigest()},method="PUT")
   try:
    with build_opener(ProxyHandler({})).open(req,timeout=4) as response:
     self.assertEqual(response.status,200)
    self.assertEqual(existing.read_bytes(),b"preexisting immutable data")
    self.assertEqual(events[0]["body_path"],str(body_dir/"object-0002.body"))
    self.assertEqual(Path(events[0]["body_path"]).read_bytes(),body)
   finally:
    server.shutdown(); server.server_close(); thread.join(2)

 def test_v4_platform_retirement_requires_exact_raw_id_and_complete_status_membership(self):
  with tempfile.TemporaryDirectory() as td:
   events=[]; objects={}; state=fixture.OwnedBoundedS3State(objects,events,td)
   def add(key,payload):
    body=json.dumps(payload,sort_keys=True).encode(); path=Path(td)/"uploaded-objects"/(str(len(events))+".body")
    path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(body)
    objects[key]={"body":body,"sha256":hashlib.sha256(body).hexdigest(),
                  "etag":'"'+hashlib.md5(body).hexdigest()+'"'}
    state.stored_bytes+=len(body)
    events.append({"method":"PUT","status":200,"key":key,"body_path":str(path),
                   "bytes":len(body),"sha256":hashlib.sha256(body).hexdigest()})
   add(f"campaigns/{fixture.CAMPAIGN}/platform-raw/pending",{"requestId":"r20-other"})
   add(f"campaigns/{fixture.CAMPAIGN}/platform-status/missing-helper",
       {"runtime_done_archived_requests":["r20"],"helper_capture_archived_requests":[],
        "accepted_batches":1,"exported_batches":1})
   result=state.retire_completed_platform_payloads("r20")
   self.assertEqual(result["retired"],[])
   self.assertEqual(len(objects),2)

 def test_v4_stager_binds_new_fixture_and_leaves_prior_sources_pinned(self):
  actual=json.loads((HERE/"build-actual-v1/build-result.json").read_text())
  binary=ROOT/actual["path"]
  paths,expected,_=stager.collect_paths(binary,actual["sha256"])
  candidate=HERE/"pressure_fixture_v4.py"
  digest=hashlib.sha256(candidate.read_bytes()).hexdigest()
  self.assertEqual(paths["pressure_fixture.py"],candidate)
  self.assertEqual(expected["pressure_fixture.py"],digest)
  self.assertEqual(stager.EXPECTED_PRESSURE_FIXTURE_SHA256,digest)
  self.assertEqual(hashlib.sha256((HERE/"pressure_fixture_v2.py").read_bytes()).hexdigest(),
                   "663d931c152737d6a39f07eafd5a0ecd38dd0bd14969f80beb61e4f3e0484ce4")
  self.assertEqual(hashlib.sha256((HERE/"pressure_fixture_v3.py").read_bytes()).hexdigest(),
                   "63f67703c3ebb94bb89c77dfdfa6b75d65c16c4e3b9a7fe259256e70184b03e0")
  v2_stager=(HERE/"stage_input_bundle_v2.py").read_text()
  self.assertIn('V2_PRESSURE_FIXTURE=HERE/"pressure_fixture_v2.py"',v2_stager)
  self.assertNotIn("pressure_fixture_v4.py",v2_stager)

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
  source=(HERE/"pressure_fixture_v4.py").read_text()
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
  proc=subprocess.run([sys.executable,str(HERE/"pressure_fixture_v4.py"),
   "--binary","/bin/true","--probe-binary","/bin/true",
   "--supplemental-probe-source",str(HERE/"pressure_fixture_v4.py"),
   "--output",str(HERE),"--binding-plan",str(HERE/"stage_input_bundle_v4.py"),
   "--launcher-binary","/bin/true","--trace-mode","off",
   "--fault-case","collector_sink_failure"],capture_output=True,text=True,timeout=5,env={**os.environ,"PYTHONPATH":str(SOURCE_PYTHON)})
  self.assertEqual(proc.returncode,2)
  self.assertIn("trace-off fault injection is unsupported",proc.stderr)

 def test_v4_preserves_live_worker_and_helper_pressure_limits(self):
  source=(HERE/"pressure_fixture_v4.py").read_text()
  self.assertIn('live > 16 * 1024 * 1024',source)
  self.assertIn('peak < 12 * 1024 * 1024',source)
  self.assertIn('int(fields["pressure_bytes"]) != 10 * 1024 * 1024',source)
  self.assertIn('<= 40 * 1024 * 1024',source)
  self.assertIn('requested_bytes") == 40 * 1024 * 1024',source)
  self.assertIn('31 * 1024 * 1024',source)

if __name__=="__main__":
 unittest.main()
