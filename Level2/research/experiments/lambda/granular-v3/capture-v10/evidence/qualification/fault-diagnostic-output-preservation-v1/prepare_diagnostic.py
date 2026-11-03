"""Prepare exact inventories for two fixed, successful-but-incomplete diagnostic fault runs."""
from __future__ import annotations
import argparse,hashlib,json,os,re,stat,time,uuid
from pathlib import Path

HERE=Path(__file__).resolve().parent
NAMESPACE="fault-diagnostic-output-preservation-v1"
COMMON=Path("evidence/qualification/repaired-instrument-linux-admission-v1/fault-recovery-v1")
ASSESSOR_REL=COMMON/"assess_warm_run_faultfix_v1.py"
ASSESSOR_SHA256="8e2af36a0c390ba19c4e89b83422d233025ef0ac6faa410e370048d20c67c0b6"
FIXTURE_SHA256="152287c6900f2f83cfe1113a3524a2895edfda0bc880a30f1d6a152e6d2338fc"
BUILD_SHA256="0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715"
IMAGE="sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa"
HELPER_SHA256="8fbd1ad2b3e62b2ce728d6b416e423027529eacc7b89f10786154b59305bd1e9"
PROBE_SHA256="b9646288e8b0bea83623212a7df670e9a0506327952a90ce7cc740b059820f01"
ARCHIVE_CORE_SHA256="76bc393495a24ff64cbeadf1d9977de4508672be316937d47d82dd2854cefa6f"
SELECTED_SCOPE="uploaded-bodies-and-verified-copies"
ROOT_REVIEW_STATUS="ROOT_APPROVED_DIAGNOSTIC_FAULT_ARCHIVE"
MAX_FILES=600
MAX_BYTES=512*1024**2
MAX_JSON=32*1024**2
HEX64=re.compile(r"[0-9a-f]{64}\Z")
ACTION_RE=re.compile(r"[0-9a-f]{32}\Z")
CONFIGS={
 "trace_cap":{
  "run_id":"failure-trace_cap-run002","scenario_id":"failure-trace_cap","fault_case":"trace_cap",
  "failure_type":"TRACE_CAP","attempted_events":50000,"written_events":23831,
  "source_rel":COMMON/"failure-trace_cap-run002-output","work_rel":COMMON/"failure-trace_cap-run002-work",
  "host_action":"7331a9d382e84824b4f57a45106659a5","assessor_action":"75612cd5f08b428d91a2d4dc0ceccaf6",
  "listed_files":113,"listed_bytes":22906198},
 "collector_sink_failure":{
  "run_id":"failure-collector_sink_failure-run001","scenario_id":"failure-collector_sink_failure",
  "fault_case":"collector_sink_failure","failure_type":"COLLECTOR_SINK_FAILURE",
  "attempted_events":1000,"written_events":1000,
  "source_rel":COMMON/"failure-collector_sink_failure-run001-output",
  "work_rel":COMMON/"failure-collector_sink_failure-run001-work",
  "host_action":"aed9c47054914750a1c2e7d002d6167a",
  "assessor_action":"95722294817342069267c8fd8f5d85e3",
  "listed_files":114,"listed_bytes":18942169},
}

class PreparationError(RuntimeError):pass
def need(ok,code):
 if not ok:raise PreparationError(code)
def sha(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as f:
  for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
 return h.hexdigest()
def read_json(path,cap=MAX_JSON):
 p=Path(path);need(not p.is_symlink() and p.is_file() and p.stat().st_size<=cap,"JSON_UNSAFE_OR_OVERSIZE:"+str(p))
 try:return json.loads(p.read_text())
 except Exception as e:raise PreparationError("JSON_INVALID:"+str(p)) from e
def identity(path):
 st=Path(path).lstat()
 need(stat.S_ISREG(st.st_mode) and st.st_nlink==1,"SOURCE_MEMBER_TYPE_OR_LINK:"+str(path))
 return {"bytes":st.st_size,"mode":st.st_mode&0o777,"dev":st.st_dev,"inode":st.st_ino,"mtime_ns":st.st_mtime_ns}
def config_for_scenario(scenario):
 for cfg in CONFIGS.values():
  if cfg["scenario_id"]==scenario:return cfg
 raise PreparationError("SCENARIO_NOT_IN_FIXED_FAULT_ALLOWLIST")
def config_for_run(run_id):
 for cfg in CONFIGS.values():
  if cfg["run_id"]==run_id:return cfg
 raise PreparationError("RUN_NOT_IN_FIXED_FAULT_ALLOWLIST")
def inventory(source,cfg):
 hp=source/"artifact-hashes.tsv"
 need(not hp.is_symlink() and hp.is_file() and hp.stat().st_size<=MAX_JSON,"ARTIFACT_HASHES_UNSAFE")
 listed={}
 for line in hp.read_text().splitlines():
  parts=line.split("  ",1);need(len(parts)==2 and HEX64.fullmatch(parts[0]),"ARTIFACT_HASH_ROW")
  raw=parts[1];need(raw.startswith("./") and raw!="./","ARTIFACT_HASH_PATH")
  rel=raw[2:];p=Path(rel)
  need(not p.is_absolute() and ".." not in p.parts and p.as_posix()==rel and rel not in listed,"ARTIFACT_HASH_PATH")
  listed[rel]=parts[0]
 paths=list(source.rglob("*"));need(not any(p.is_symlink() for p in paths),"SOURCE_TREE_SYMLINK")
 files=sorted((p for p in paths if p.is_file()),key=lambda p:p.relative_to(source).as_posix())
 names={p.relative_to(source).as_posix() for p in files}
 need(names==set(listed)|{"artifact-hashes.tsv","results-copy-status.json"},"SOURCE_FILE_SET")
 st=source.lstat();need(stat.S_ISDIR(st.st_mode),"SOURCE_ROOT_TYPE")
 rows=[];total=0;listed_bytes=0
 for p in files:
  rel=p.relative_to(source).as_posix();before=identity(p);digest=sha(p);after=identity(p)
  need(before==after,"SOURCE_MEMBER_CHANGED_WHILE_HASHING:"+rel)
  if rel in listed:
   need(digest==listed[rel],"ARTIFACT_HASH_MISMATCH:"+rel);listed_bytes+=before["bytes"]
  rows.append({"path":rel,**before,"sha256":digest});total+=before["bytes"]
  need(total<=MAX_BYTES and len(rows)<=MAX_FILES,"SOURCE_CAP")
 need(len(listed)==cfg["listed_files"] and listed_bytes==cfg["listed_bytes"],"PINNED_LISTED_INVENTORY")
 return rows,total,listed_bytes,{"dev":st.st_dev,"inode":st.st_ino,"mode":st.st_mode&0o777,"mtime_ns":st.st_mtime_ns},sha(hp)
def verify_launch(root,cfg):
 root=Path(root).resolve(strict=True);aid=cfg["host_action"]
 need(ACTION_RE.fullmatch(aid),"HOST_ACTION_ID")
 rp=root/"evidence/actions"/aid/"terminal.json";rec=read_json(rp)
 script=root/cfg["work_rel"]/"launch-reviewed.sh"
 need(not script.is_symlink() and script.is_file(),"HOST_LAUNCH_SCRIPT")
 argv=["bash",(cfg["work_rel"]/"launch-reviewed.sh").as_posix()]
 need(rec.get("action_id")==aid and rec.get("operation")=="engineering-command"
  and rec.get("cwd")==str(root) and rec.get("argv")==argv
  and rec.get("status")=="SUCCEEDED" and rec.get("exit_code")==0,"HOST_LAUNCH_RECEIPT")
 return {"action_id":aid,"receipt_sha256":sha(rp),
  "script_rel":(cfg["work_rel"]/"launch-reviewed.sh").as_posix(),"script_sha256":sha(script)}
def _assessment(root,source,cfg,artifact_sha,listed_bytes):
 root=Path(root).resolve(strict=True);aid=cfg["assessor_action"];ap=root/"evidence/actions"/aid
 term=read_json(ap/"terminal.json");script=root/ASSESSOR_REL
 need(not script.is_symlink() and script.is_file() and sha(script)==ASSESSOR_SHA256,"ASSESSOR_SOURCE_PIN")
 argv=["python3","-B",ASSESSOR_REL.as_posix(),cfg["source_rel"].as_posix()]
 need(term.get("action_id")==aid and term.get("operation")=="engineering-command"
  and term.get("cwd")==str(root) and term.get("argv")==argv
  and term.get("status")=="SUCCEEDED" and term.get("exit_code")==0,"ASSESSOR_ACTION_TERMINAL")
 op=ap/"command.stdout.log";raw=op.read_bytes();need(len(raw)<=MAX_JSON,"ASSESSOR_OUTPUT_CAP")
 try:d=json.loads(raw)
 except Exception as e:raise PreparationError("ASSESSOR_JSON_INVALID") from e
 inv=d.get("artifact_inventory",{});binding=d.get("fixture_build_bindings",{})
 outcomes=d.get("terminal_outcomes",{});scenario=d.get("scenario",{})
 need(d.get("status")=="PASSED_DIAGNOSTIC_ONLY" and d.get("error") is None
  and d.get("failure_reasons")==[] and d.get("main_admission") is False
  and d.get("qualification_state")=="DIAGNOSTIC_ONLY_NOT_QUALIFICATION","ASSESSOR_DISPOSITION")
 need(d.get("output_directory")==str(root/cfg["source_rel"])
  and d.get("assessment_scope")=="offline single-output diagnostic; synthetic fixture is never main admission","ASSESSOR_SCOPE")
 need(binding.get("fixture_sha256")==FIXTURE_SHA256 and binding.get("build_manifest_sha256")==BUILD_SHA256
  and binding.get("container_image")==IMAGE,"ASSESSOR_BINDINGS")
 need(inv.get("manifest_sha256")==artifact_sha and inv.get("listed_files")==cfg["listed_files"]
  and inv.get("listed_bytes")==listed_bytes
  and inv.get("unlisted_sidecars")==["artifact-hashes.tsv","results-copy-status.json"]
  and inv.get("host_assessment_optional_and_untrusted") is False,"ASSESSOR_INVENTORY_BINDING")
 need(scenario.get("id")==cfg["scenario_id"] and scenario.get("requested_rounds")==1
  and scenario.get("actual_rounds")==1 and scenario.get("round_sequence")==[1]
  and scenario.get("fresh_process") is True and scenario.get("trace_mode")=="on","ASSESSOR_ROUND_BINDING")
 need(outcomes.get("container_exit_code")==0 and outcomes.get("guest_exit_code")==0
  and outcomes.get("guest_receipt_status")=="GUEST_RUN_SUCCEEDED"
  and outcomes.get("matrix_status")=="SCENARIO_COMPLETE" and outcomes.get("matrix_passed_count")==1
  and outcomes.get("output_copy_status")=="COPIED" and outcomes.get("runner_exit_code")==0
  and outcomes.get("runner_passed") is True and outcomes.get("workload_started") is True
  and outcomes.get("host_assessment_sidecar_used") is False,"ASSESSOR_TERMINAL")
 pressure=d.get("pressure",{});rounds=pressure.get("rounds",[])
 fault_assessment=d.get("fault_assessment")
 if cfg["fault_case"]=="collector_sink_failure":
  need(pressure.get("status")=="NOT_APPLICABLE_VERIFIED_COLLECTOR_SINK_FAILURE"
   and len(rounds)==1 and rounds[0].get("round")==1
   and rounds[0].get("checks",{}).get("worker_heap_capacity_exactly_16mib") is True
   and rounds[0].get("checks",{}).get("worker_heap_peak_within_16mib") is True
   and rounds[0].get("checks",{}).get("worker_pressure_bytes_exactly_10mib") is True,
   "ASSESSOR_SINK_PRESSURE_CAPS")
  need(isinstance(fault_assessment,dict)
   and fault_assessment.get("status")=="VERIFIED_EXPECTED_SINK_FAILURE"
   and fault_assessment.get("fault_case")=="collector_sink_failure"
   and fault_assessment.get("attempted_event_count")==cfg["attempted_events"]
   and fault_assessment.get("worker_trace_incomplete") is True
   and fault_assessment.get("late_receipt_status")=="INCOMPLETE"
   and fault_assessment.get("resources_complete") is True
   and fault_assessment.get("archive_complete") is True
   and fault_assessment.get("partial_workspace_retained_and_audited") is True
   and fault_assessment.get("network_overlap")=="NOT_APPLICABLE_NO_WORKER_CHUNK_PUT"
   and fault_assessment.get("request_chunk_put_count_from_raw_events")==0
   and fault_assessment.get("helper_vmsize_sample_available") is False
   and fault_assessment.get("late_sampler_target_samples",0)>0,
   "ASSESSOR_SINK_FAULT_PROOF")
 else:
  need(pressure.get("status")=="COMPLETE_ALL_REQUESTED_ROUNDS" and len(rounds)==1
   and rounds[0].get("round")==1 and rounds[0].get("passed") is True,"ASSESSOR_PRESSURE")
 return {"action_id":aid,"receipt_sha256":sha(ap/"terminal.json"),
  "stdout_sha256":sha(op),"assessment_source_sha256":ASSESSOR_SHA256,
  "status":d["status"],"qualification_state":d["qualification_state"],
  "failure_reasons":[],"main_admission":False,"scenario":scenario,
  "pressure_status":pressure["status"],"fault_assessment":fault_assessment,
  "manifest_sha256":artifact_sha}
def partial_rounds_match(report,partial):
 rows=report.get("sequential_rounds")
 need(isinstance(rows,list) and len(rows)==1 and isinstance(partial,list) and len(partial)==1,
  "PARTIAL_ROUND_COUNT")
 expected=dict(rows[0])
 allowed={"mock_s3_payloads_retired_after_verification",
  "mock_s3_platform_payloads_retired_after_verification"}
 need(allowed.issubset(expected) and not (allowed & set(partial[0])),"PARTIAL_ROUND_FIELDS")
 # The partial file is captured before exactly these two post-verification retirement receipts.
 for key in allowed:expected.pop(key)
 need(partial[0]==expected,"PARTIAL_ROUNDS_REPORT_BINDING")
 retired=rows[0]["mock_s3_payloads_retired_after_verification"]
 platform=rows[0]["mock_s3_platform_payloads_retired_after_verification"]
 need(retired.get("status")=="VERIFIED_PREFIX_PAYLOADS_RETIRED_FROM_MEMORY"
  and isinstance(retired.get("object_count"),int) and retired["object_count"]>0
  and isinstance(retired.get("retained_body_files"),list) and len(retired["retained_body_files"])>0
  and isinstance(platform.get("retired"),list) and len(platform["retired"])==1
  and isinstance(platform.get("skipped"),list) and len(platform["skipped"])==2,
  "RETIREMENT_PROOF_FIELDS")
 return True

def verify_output(root,source,cfg):
 root=Path(root).resolve(strict=True);source=Path(source)
 need(source==root/cfg["source_rel"] and not source.is_symlink() and source.is_dir(),"SOURCE_PATH_PIN")
 need((source/"container-exit-code.txt").read_text().strip()=="0"
  and (source/"guest-exit-code.txt").read_text().strip()=="0","OUTER_EXIT_CODES")
 guest=read_json(source/"guest-exit-receipt.json");copy=read_json(source/"results-copy-status.json")
 matrix=read_json(source/"scenario/matrix-receipt.json")
 runner=read_json(source/f"scenario/{cfg['scenario_id']}/runner-receipt.json")
 report=read_json(source/f"scenario/{cfg['scenario_id']}/capture/report.json")
 need(guest.get("status")=="GUEST_RUN_SUCCEEDED" and guest.get("classification")=="AL2023_WARM_PROTOCOL_LOCAL_FIXTURE_ONLY"
  and guest.get("container_exit_code")==0 and guest.get("guest_exit_code")==0
  and guest.get("overlay_members_verified") is True and guest.get("workload_started") is True
  and guest.get("main_admission") is False,"GUEST_TERMINAL")
 need(copy=={"container_exit_code":0,"copy_exit_code":0,"guest_exit_code":0,"results_copy_status":"COPIED"},"COPY_TERMINAL")
 need(matrix.get("passed_count")==1 and matrix.get("scenario_count")==1
  and matrix.get("scenario_id")==cfg["scenario_id"] and matrix.get("status")=="SCENARIO_COMPLETE"
  and matrix.get("scenarios")==[{"id":cfg["scenario_id"],"passed":True}],"MATRIX_TERMINAL")
 scenario=runner.get("scenario",{});result=runner.get("result",{})
 need(runner.get("exit_code")==0 and runner.get("passed") is True and runner.get("drains_done") is True
  and scenario=={"fault_case":cfg["fault_case"],"fresh_process":True,"id":cfg["scenario_id"],
   "kind":"failure","rounds":1,"trace_mode":"on"},"RUNNER_SUCCESSFUL_DIAGNOSTIC")
 need(result==report and report.get("complete") is True and report.get("error") is None
  and report.get("fixture_sha256")==FIXTURE_SHA256 and report.get("build_manifest_sha256")==BUILD_SHA256
  and report.get("container_image")==IMAGE,"REPORT_BINDING")
 worker=report.get("worker_before_runtime_done",{})
 if cfg["fault_case"]=="collector_sink_failure":
  overlap=report.get("simultaneous_pressure_overlap",{});rounds=overlap.get("rounds",[])
  worker_heap=report.get("worker_before_runtime_done",{}).get("heap",{})
  need(overlap.get("applicability")=="NOT_APPLICABLE" and overlap.get("verified") is False
   and len(rounds)==1 and rounds[0].get("applicability")=="NOT_APPLICABLE"
   and rounds[0].get("verified") is False and rounds[0].get("gate_observed") is False
   and rounds[0].get("gate_kind")=="none" and rounds[0].get("observed_worker_chunk_put_count")==0
   and rounds[0].get("worker_capacity_bytes")==16*1024*1024
   and 12*1024*1024<=rounds[0].get("worker_charged_peak_bytes_at_hold",0)<=16*1024*1024
   and rounds[0].get("helper_vm_samples_during_held_put")==[],
   "SINK_OVERLAP_NOT_APPLICABLE_PROOF")
  prefix=report.get("sequential_rounds",[{}])[0].get("artifact_prefix","")
  events=report.get("s3_events")
  need(isinstance(events,list) and prefix.startswith("campaigns/"),"SINK_RAW_S3_EVENTS")
  chunk_puts=[e for e in events if isinstance(e,dict) and e.get("method")=="PUT"
   and isinstance(e.get("key"),str) and e["key"].startswith(prefix+"/trace/chunk-")
   and e["key"].endswith(".gtrace")]
  need(not chunk_puts and worker_heap.get("capacity_bytes")==16*1024*1024
   and worker_heap.get("charged_peak_bytes",0)<=16*1024*1024
   and worker.get("pressure_bytes")==10*1024*1024,"SINK_RAW_EVENTS_OR_CAPACITY")
 need(report.get("fault_case")==cfg["fault_case"] and report.get("failure_case")==cfg["fault_case"]
  and report.get("failure_type")==cfg["failure_type"] and report.get("fault_triggered") is True
  and report.get("trace_mode")=="on" and report.get("fresh_process") is True
  and report.get("partial_evidence_retained") is True
  and report.get("worker_teardown_complete") is True and report.get("helper_teardown_complete") is True,
  "TYPED_FAILURE_TERMINAL")
 late=report.get("late_receipt",{})
 ti=report.get("trace_index_before_runtime_done",{});hm=report.get("helper_manifest_before_runtime_done",{})
 need(worker.get("status")=="incomplete" and worker.get("trace_complete") is False
  and worker.get("fault_case")==cfg["fault_case"]
  and worker.get("attempted_event_count")==cfg["attempted_events"]
  and worker.get("written_event_count")==cfg["written_events"]
  and late.get("status")=="INCOMPLETE" and late.get("trace_complete") is False
  and ti.get("complete") is False and hm.get("trace_complete") is False,
  "INTENTIONAL_TRACE_INCOMPLETE_PROOF")
 base=source/f"scenario/{cfg['scenario_id']}/capture/"
 need(sha(base/"evidence.json")==sha(base/"report.json"),"REPORT_EVIDENCE_BYTES")
 partial_rounds_match(report,read_json(base/"partial-round-results.json"))
 return {"classification":"PASSED_DIAGNOSTIC_ONLY_WITH_TYPED_INCOMPLETE_TRACE",
  "scenario_id":cfg["scenario_id"],"fault_case":cfg["fault_case"],"trace_failure_type":cfg["failure_type"],
  "trace_triggered":True,"worker_trace_complete":False,"worker_attempted_events":cfg["attempted_events"],
  "worker_written_events":cfg["written_events"],"late_receipt_status":"INCOMPLETE",
  "guest_status":"GUEST_RUN_SUCCEEDED","matrix_status":"SCENARIO_COMPLETE","main_admission":False}
def select_members(rows,source,cfg):
 scenario=cfg["scenario_id"];prefix=f"scenario/{scenario}/capture/uploaded-objects/"
 copies={f"scenario/{scenario}/capture/{n}" for n in
  ("telemetry-extension.bin","supplemental-pressure-probe.bin","evidence.json","partial-round-results.json")}
 bodies=[r for r in rows if r["path"].startswith(prefix) and "/" not in r["path"][len(prefix):] and r["path"].endswith(".body")]
 selected=bodies+[r for r in rows if r["path"] in copies]
 need(bodies and copies.issubset({r["path"] for r in selected}),"SELECTED_CONTENT_MISSING")
 by={r["path"]:r for r in rows};base=f"scenario/{scenario}/capture/"
 need(by[base+"telemetry-extension.bin"]["sha256"]==HELPER_SHA256
  and by[base+"supplemental-pressure-probe.bin"]["sha256"]==PROBE_SHA256,"PINNED_BINARY_COPY")
 report=read_json(source/(base+"report.json"))
 partial_rounds_match(report,read_json(source/(base+"partial-round-results.json")))
 need(sha(source/(base+"evidence.json"))==sha(source/(base+"report.json")),"EVIDENCE_REPORT_BYTES")
 return sorted(selected,key=lambda r:r["path"])
def review_payload(manifest):
 core={k:v for k,v in manifest.items() if k not in ("prepared_utc_ns","manifest_id")}
 return {"status":ROOT_REVIEW_STATUS,"namespace":NAMESPACE,"run_id":manifest["run_id"],
  "scenario_id":manifest["scenario_id"],
  "manifest_sha256":hashlib.sha256(json.dumps(core,sort_keys=True,separators=(",",":")).encode()).hexdigest(),
  "source_rel":manifest["source_rel"],"source_dev":manifest["source_dev"],"source_inode":manifest["source_inode"],
  "source_bytes":manifest["source_bytes"],"file_count":manifest["file_count"],
  "artifact_hash_manifest_sha256":manifest["artifact_hash_manifest_sha256"],
  "terminal":manifest["terminal"],"host_launch":manifest["host_launch"],
  "independent_assessment":manifest["independent_assessment"],
  "selected_scope":manifest["selected_scope"],"selected_count":manifest["selected_count"],
  "selected_bytes":manifest["selected_bytes"]}
def prepare(root,output_home,scenario_key):
 need(scenario_key in CONFIGS,"SCENARIO_NOT_IN_FIXED_FAULT_ALLOWLIST")
 cfg=CONFIGS[scenario_key];root=Path(root).resolve(strict=True);output_home=Path(output_home).resolve()
 source=root/cfg["source_rel"];need(not source.is_symlink() and source.is_dir(),"SOURCE_NOT_FIXED_OUTPUT")
 host=verify_launch(root,cfg);terminal=verify_output(root,source,cfg)
 rows,total,listed_bytes,source_ident,artifact_sha=inventory(source,cfg)
 assessment=_assessment(root,source,cfg,artifact_sha,listed_bytes)
 after,after_total,after_listed,after_ident,after_sha=inventory(source,cfg)
 need(rows==after and total==after_total and listed_bytes==after_listed
  and source_ident==after_ident and artifact_sha==after_sha,"SOURCE_CHANGED_DURING_INVENTORY")
 selected=select_members(rows,source,cfg)
 manifest={"schema_version":1,"namespace":NAMESPACE,"run_id":cfg["run_id"],"scenario_id":cfg["scenario_id"],
  "source_rel":cfg["source_rel"].as_posix(),"source_dev":source_ident["dev"],"source_inode":source_ident["inode"],
  "source_mode":source_ident["mode"],"source_mtime_ns":source_ident["mtime_ns"],
  "host_launch":host,"independent_assessment":assessment,"fixture_sha256":FIXTURE_SHA256,
  "build_manifest_sha256":BUILD_SHA256,"container_image":IMAGE,"terminal":terminal,
  "artifact_hash_manifest_sha256":artifact_sha,"listed_file_count":cfg["listed_files"],
  "listed_bytes":listed_bytes,"files":rows,"file_count":len(rows),"source_bytes":total,
  "selected_scope":SELECTED_SCOPE,"selected_count":len(selected),
  "selected_bytes":sum(r["bytes"] for r in selected),"source_modified":False,
  "archive_created":False,"cloud_called":False,"main_admission":False,
  "prepared_utc_ns":time.time_ns()}
 out=output_home/"intents"/cfg["run_id"]/uuid.uuid4().hex;out.mkdir(parents=True,mode=0o700)
 raw=(json.dumps(manifest,sort_keys=True,indent=2)+"\n").encode()
 fd=os.open(out/"manifest.json",os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,"wb") as f:f.write(raw);f.flush();os.fsync(f.fileno())
 dfd=os.open(out,os.O_RDONLY)
 try:os.fsync(dfd)
 finally:os.close(dfd)
 return out,manifest
def verify_reviewed_inventory(manifest_path,review_path,root):
 root=Path(root).resolve(strict=True);manifest=read_json(manifest_path)
 need(manifest.get("namespace")==NAMESPACE,"MANIFEST_NAMESPACE")
 cfg=config_for_run(manifest.get("run_id"))
 need(manifest.get("scenario_id")==cfg["scenario_id"]
  and manifest.get("terminal",{}).get("classification")=="PASSED_DIAGNOSTIC_ONLY_WITH_TYPED_INCOMPLETE_TRACE",
  "MANIFEST_SCOPE")
 source=root/cfg["source_rel"];terminal=verify_output(root,source,cfg)
 rows,total,listed_bytes,ident,artifact_sha=inventory(source,cfg)
 selected=select_members(rows,source,cfg)
 need(manifest.get("selected_scope")==SELECTED_SCOPE
  and manifest.get("selected_count")==len(selected)
  and manifest.get("selected_bytes")==sum(r["bytes"] for r in selected),"SELECTED_SCOPE_CHANGED")
 need(rows==manifest.get("files") and total==manifest.get("source_bytes")
  and len(rows)==manifest.get("file_count") and listed_bytes==manifest.get("listed_bytes")
  and artifact_sha==manifest.get("artifact_hash_manifest_sha256")
  and (ident["dev"],ident["inode"],ident["mode"],ident["mtime_ns"])==
   (manifest.get("source_dev"),manifest.get("source_inode"),manifest.get("source_mode"),manifest.get("source_mtime_ns"))
  and terminal==manifest.get("terminal"),"SOURCE_OR_TERMINAL_CHANGED")
 host=verify_launch(root,cfg);need(host==manifest.get("host_launch"),"HOST_ACTION_CHANGED")
 assessment=_assessment(root,source,cfg,artifact_sha,listed_bytes)
 need(assessment==manifest.get("independent_assessment"),"ASSESSMENT_CHANGED")
 review=read_json(review_path);expected=review_payload(manifest)
 need(all(review.get(k)==v for k,v in expected.items()),"ROOT_REVIEW_BINDING")
 return {"status":"ROOT_REVIEWED_DIAGNOSTIC_SOURCE_VERIFIED","run_id":cfg["run_id"],
  "scenario_id":cfg["scenario_id"],"terminal_classification":terminal["classification"],
  "fault_type":cfg["failure_type"],"trace_complete":False,"source_file_count":len(rows),
  "source_bytes":total,"selected_count":len(selected),"selected_bytes":sum(r["bytes"] for r in selected),
  "source_modified":False,"archive_created":False,"cloud_called":False,"main_admission":False}
def main():
 p=argparse.ArgumentParser()
 p.add_argument("--scenario",required=True,choices=sorted(CONFIGS))
 a=p.parse_args()
 root=Path(__file__).resolve().parents[3];out,manifest=prepare(root,HERE,a.scenario)
 print(json.dumps({"status":"DIAGNOSTIC_INVENTORY_PREPARED_ROOT_REVIEW_REQUIRED",
  "manifest_path":str(out/"manifest.json"),"root_review_path":str(out/"root-review.json"),
  "run_id":manifest["run_id"],"scenario_id":manifest["scenario_id"],
  "terminal_classification":manifest["terminal"]["classification"],"fault_type":config_for_run(manifest["run_id"])["failure_type"],
  "file_count":manifest["file_count"],"source_bytes":manifest["source_bytes"],
  "selected_count":manifest["selected_count"],"selected_bytes":manifest["selected_bytes"],
  "source_modified":False,"archive_created":False,"cloud_called":False,"main_admission":False},sort_keys=True))
if __name__=="__main__":main()
