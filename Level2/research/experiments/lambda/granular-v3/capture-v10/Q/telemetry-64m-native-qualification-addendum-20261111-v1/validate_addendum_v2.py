#!/usr/bin/env python3
"""Strictly validate the staged telemetry allocation evidence bundle only.
No AWS calls, reserve reads, campaign gates, deployment or admission writes.
"""
import argparse,hashlib,json
from pathlib import Path
CAP=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent
CONTRACT=HERE/"qualification-contract-v2.json"
COMPAT=HERE/"native-pressure-compatibility-audit-v1.json"
class Reject(Exception):pass
def need(ok,code):
 if not ok: raise Reject(code)
def pairs(items):
 d={}
 for k,v in items:
  if k in d:raise Reject("DUPLICATE_JSON_KEY:"+k)
  d[k]=v
 return d
def nonfinite(_):raise Reject("NONFINITE_JSON_NUMBER")
def load(p,cap=64*1024*1024):
 p=Path(p);need(p.exists() and not p.is_symlink() and p.is_file(),"NOT_REGULAR_FILE:"+str(p));raw=p.read_bytes();need(0<len(raw)<=cap,"FILE_SIZE_CAP:"+str(p));return json.loads(raw.decode("utf-8"),object_pairs_hook=pairs,parse_constant=nonfinite),raw
def sha_bytes(b):return hashlib.sha256(b).hexdigest()
def sha_file(p):return sha_bytes(Path(p).read_bytes())
def checked_ref(base,ref):
 need(isinstance(ref,dict) and set(ref)=={"path","bytes","sha256"},"BAD_REF_SHAPE")
 rel=Path(ref["path"]);need(not rel.is_absolute() and ".." not in rel.parts,"UNSAFE_REF_PATH")
 base=Path(base).resolve(strict=True);candidate=base/rel;cur=base
 for part in rel.parts:
  cur=cur/part;need(not cur.is_symlink(),"REF_PATH_COMPONENT_SYMLINK")
 p=candidate.resolve(strict=True)
 need(p.is_relative_to(base) and p.is_file() and not p.is_symlink(),"REF_ESCAPES_OR_NOT_FILE")
 raw=p.read_bytes();need(len(raw)==ref["bytes"] and sha_bytes(raw)==ref["sha256"],"REF_RAW_IDENTITY_MISMATCH")
 return p,raw
def check_old_native_compatibility(doc,contract):
 ref=contract["compatibility_audit"];p,raw=checked_ref(CAP,ref);need(p==COMPAT.resolve() and len(raw)==ref["bytes"],"COMPAT_AUDIT_PATH")
 need(doc.get("status")=="HISTORICAL_PRESSURE_PROOF_COMPATIBLE_WITH_ACTIVE_NATIVE_BYTES_NOT_ADMISSION","COMPAT_AUDIT_STATUS")
 expectedrefs=["old_report_ref","old_host_binding_ref","old_runner_receipt_ref","old_root_review_ref","old_binding_plan_ref","current_freeze_ref","current_manifest_ref"]
 loaded={}
 for key in expectedrefs:
  q,b=checked_ref(CAP,doc.get(key));loaded[key]=json.loads(b.decode("utf-8"),object_pairs_hook=pairs,parse_constant=nonfinite)
 report=loaded["old_report_ref"];host=loaded["old_host_binding_ref"];runner=loaded["old_runner_receipt_ref"];review=loaded["old_root_review_ref"];binding=loaded["old_binding_plan_ref"]
 m=loaded["current_manifest_ref"];freeze=loaded["current_freeze_ref"]
 need(review.get("status")=="ROOT_APPROVED_CURRENT_NATIVE_PRESSURE_HOSTED" and review.get("campaign_admission") is False,"OLD_REVIEW_SCOPE")
 need(runner.get("passed") is True and runner.get("exit_code")==0 and not runner.get("timed_out") and runner.get("teardown",{}).get("group_stopped") is True,"OLD_RUN_DID_NOT_PASS")
 oldf=binding["source_freeze"]["sha256"];oldb=binding["build_manifest"]["sha256"]
 need(report.get("source_freeze_sha256")==oldf and report.get("build_manifest_sha256")==oldb and host.get("inputs",{}).get("source_freeze_sha256")==oldf and host.get("inputs",{}).get("build_manifest_sha256")==oldb and review.get("source_freeze_sha256")==oldf and review.get("build_manifest_sha256")==oldb,"HISTORICAL_IDENTITIES_NOT_CONSISTENT")
 # The exact native-source row set used by the historical probe is rehashed against the current freeze and current workspace.
 frozen={x["path"]:x for x in freeze["artifacts"]}
 probe_rows=binding.get("current_probe_sources",[]);need(len(probe_rows)==27,"CURRENT_NATIVE_PROBE_ROW_COUNT")
 for row in probe_rows:
  cur=frozen.get(row["path"]);need(cur is not None and cur.get("sha256")==row["sha256"] and cur.get("bytes")==row["bytes"],"CURRENT_PROBE_SOURCE_FREEZE_MISMATCH")
  src=CAP/row["path"];need(src.is_file() and not src.is_symlink() and src.stat().st_size==row["bytes"] and sha_file(src)==row["sha256"],"CURRENT_PROBE_SOURCE_BYTES_MISMATCH")
 for row in binding.get("supplemental_probe_files",[]):
  src=CAP/row["path"];need(src.is_file() and not src.is_symlink() and src.stat().st_size==row["bytes"] and sha_file(src)==row["sha256"],"SUPPLEMENTAL_SOURCE_MISMATCH")
 # Existing root review declared exactly these 53 files; all but old freeze/build raw preimages must remain the same.
 rows=review.get("files",[]);need(len(rows)==53,"HISTORICAL_REVIEW_INPUT_COUNT")
 old_identity={"evidence/source/freeze.json":oldf,"evidence/build/manifest.json":oldb};exceptions=0
 for row in rows:
  if row["path"] in old_identity:
   need(row["sha256"]==old_identity[row["path"]],"OLD_ROOT_REVIEW_IDENTITY_ROW");exceptions+=1;continue
  src=CAP/row["path"];need(src.is_file() and not src.is_symlink() and src.stat().st_size==row["bytes"] and sha_file(src)==row["sha256"],"HISTORICAL_REVIEW_INPUT_DRIFT")
 need(exceptions==2,"EXPECTED_OLD_IDENTITY_ROWS")
 current_m=json.loads((CAP/"evidence/build/manifest.json").read_text(),object_pairs_hook=pairs)
 need(sha_file(CAP/"evidence/build/manifest.json")==contract["active_source_build"]["build_manifest_sha256"] and current_m==m,"ACTIVE_BUILD_MANIFEST_PIN")
 n=contract["native"]
 need(m["source_freeze_sha256"]==contract["active_source_build"]["source_freeze_sha256"] and m["bootstrap_sha256"]==n["bootstrap_sha256"] and m["extension_sha256"]==n["helper_sha256"] and m["launcher_sha256"]==n["launcher_sha256"] and m["package_sha256"]==n["worker_package_sha256"] and m["telemetry_layer_sha256"]==n["telemetry_layer_sha256"],"ACTIVE_NATIVE_BUILD_PINS")
 for k,pin in (("worker_package_path","package_sha256"),("telemetry_layer_path","telemetry_layer_sha256")):
  file=CAP/m[k];need(file.is_file() and not file.is_symlink() and sha_file(file)==m[pin],"CURRENT_NATIVE_ARCHIVE_BYTES")
 # Revalidate pressure semantics; never treat the incomplete fault trace as eligible.
 need(report.get("helper_sha256")==n["helper_sha256"] and report.get("launcher_sha256")==n["launcher_sha256"] and report.get("extension_sha256")==n["helper_sha256"],"PRESSURE_BINARY_PINS")
 need(report.get("fault_case")=="trace_cap" and report.get("failure_type")=="TRACE_CAP" and report.get("partial_evidence_retained") is True and report.get("worker_teardown_complete") is True and report.get("helper_teardown_complete") is True and report.get("worker_before_runtime_done",{}).get("trace_complete") is False,"PRESSURE_FAULT_SCOPE")
 need(report.get("used_real_aws_credentials") is False and "mock TLS S3" in report.get("s3_endpoint_scope","") and "TLS verification required" in report.get("truststore_contract","") and "--network=none" in runner.get("command",[]),"PRESSURE_PROTOCOL_SCOPE")
 need(report.get("simultaneous_pressure_overlap",{}).get("verified") is True and report.get("pressure_overlap_diagnostics",{}).get("verified") is True and report["pressure_overlap_diagnostics"].get("checks",{}).get("gated_response_at_least_400ms") is True,"PRESSURE_OVERLAP")
 heap=report["worker_before_runtime_done"]["heap"];need(heap["capacity_bytes"]==n["worker_fixed_heap_bytes"] and heap["charged_peak_bytes"]>=int(n["worker_fixed_heap_bytes"]*.85),"PRESSURE_WORKER_NEAR_CAP")
 need(report["helper_launcher_rlimit"]["effective_bytes"]==n["helper_rlimit_as_bytes"] and report["helper_launcher_rlimit"]["hard_bytes"]==n["helper_rlimit_as_bytes"],"PRESSURE_RLIMIT")
 need(any(x.get("cap_bytes")==n["helper_rust_global_alloc_cap_bytes"] for x in report.get("helper_allocator_snapshots",[])),"PRESSURE_HELPER_ALLOCATOR_CAP")
 need("invoke" in report.get("runtime_events",[]) and report.get("telemetry_batches") and any(x.get("method")=="PUT" for x in report.get("s3_events",[])),"PRESSURE_RUNTIME_TELEMETRY_EXPORT")
 need(host.get("host",{}).get("os")=="Linux" and host.get("host",{}).get("arch")=="x86_64" and host.get("container",{}).get("image_id")=="sha256:5f176494d138ca3d12cede890a65ea8f47fd6fcad536cb27ebb5378a588ac506" and host.get("cleanup",{}).get("container_absent") is True,"PRESSURE_HOST_RECEIPT")
 need(host.get("campaign_admission") is False,"PRESSURE_HOST_AUTHORITY")
 return {"historical_report_sha256":sha_bytes(checked_ref(CAP,contract["compatibility_audit"])[1]),"original_freeze_sha256":oldf,"original_build_manifest_sha256":oldb,"active_freeze_sha256":m["source_freeze_sha256"],"active_build_manifest_sha256":sha_file(CAP/"evidence/build/manifest.json"),"native_probe_source_rows_compatible":len(probe_rows),"historical_report_is_not_relabelled":True,"trace_remains_incomplete":True}
def main():
 a=argparse.ArgumentParser();a.add_argument("--bundle",type=Path,required=True);a.add_argument("--output",type=Path,required=True);x=a.parse_args()
 contract,_=load(CONTRACT);bundle=x.bundle.resolve(strict=True);need(bundle.is_dir() and not bundle.is_symlink(),"BUNDLE_DIRECTORY")
 worker,_=load(bundle/"worker-fixed-heap-probe.json");helper,_=load(bundle/"helper-rust-allocator-probe.json");asprobe,_=load(bundle/"helper-address-space-probe.json")
 n=contract["native"]
 need(worker.get("status") in ("PASS_COMPONENT_ONLY","COMPONENT_PASS_NOT_FULL_NATIVE_ADMISSION") and worker.get("report",{}).get("cap_bytes")==n["worker_fixed_heap_bytes"] and worker.get("report",{}).get("denied_allocations",0)>0 and worker.get("report",{}).get("recovery_after_denial",worker.get("report",{}).get("saturation_recovered_each_round")) is True,"WORKER_COMPONENT_RESULT")
 need(worker.get("os")=="Linux" and worker.get("arch")=="x86_64" and worker.get("scope") not in (None,""),"WORKER_HOST_IDENTITY")
 need(helper.get("status")=="PASS_COMPONENT_ONLY_NOT_CAMPAIGN_ADMISSION" and helper.get("source_allocator",{}).get("sha256")==contract["component_sources"]["helper_allocator"]["sha256"] and helper.get("probe_source",{}).get("sha256")==contract["component_sources"]["helper_probe"]["sha256"],"HELPER_SOURCE_BINDING")
 need(helper.get("host",{}).get("os")=="Linux" and helper.get("host",{}).get("arch")=="x86_64" and helper.get("toolchain",{}).get("network")=="offline-enforced","HELPER_HOST_TOOLCHAIN")
 hr=helper.get("report",{});need(hr.get("cap_bytes")==n["helper_rust_global_alloc_cap_bytes"] and hr.get("denied_allocations",0)>0 and hr.get("high_water_bytes",n["helper_rust_global_alloc_cap_bytes"]+1)<=n["helper_rust_global_alloc_cap_bytes"] and hr.get("recovery_after_denial") is True,"HELPER_COMPONENT_RESULT")
 need(asprobe.get("status")=="PASS_COMPONENT_ONLY" and asprobe.get("launcher_sha256")==n["launcher_sha256"] and asprobe.get("rlimit_as_soft_bytes")==n["helper_rlimit_as_bytes"] and asprobe.get("rlimit_as_hard_bytes")==n["helper_rlimit_as_bytes"] and asprobe.get("malloc_denied_enomem") is True and asprobe.get("mmap_denied_enomem") is True,"AS_COMPONENT_RESULT")
 need(asprobe.get("scope")=="exact production launcher plus disposable C child; not production helper allocation" and asprobe.get("payload_path")=="/opt/granular-telemetry/telemetry-extension","AS_SCOPE")
 compat,_=load(COMPAT);native_pressure=check_old_native_compatibility(compat,contract)
 result={"schema":"telemetry-64m-allocation-evidence-validator-v2","status":"LOCAL_COMPONENTS_AND_NATIVE_PRESSURE_COMPATIBILITY_PASS_NOT_CAMPAIGN_ADMISSION","active_source_freeze_sha256":contract["active_source_build"]["source_freeze_sha256"],"active_build_manifest_sha256":contract["active_source_build"]["build_manifest_sha256"],"historical_native_pressure":native_pressure,"components":{"worker_fixed_heap":"PASS_COMPONENT_ONLY","helper_rust_global_allocator":"PASS_COMPONENT_ONLY","helper_rlimit_as":"PASS_COMPONENT_ONLY"},"reviewed_recorder_loss_set":"NOT_VALIDATED_BY_THIS_TOOL; use installed strict per-attempt review protocol separately","deployment_authorized":False,"campaign_admission":False,"lambda_invoked_by_validator":False,"physical_rss_hard_cap":False,"limitations":contract["limitations"]}
 out=x.output
 need(not out.exists() and not out.is_symlink(),"OUTPUT_MUST_BE_NEW");out.parent.mkdir(parents=True,exist_ok=True)
 with out.open("x") as f:json.dump(result,f,indent=2,sort_keys=True);f.write("\n")
 print(json.dumps(result,sort_keys=True))
if __name__=="__main__":main()
