#!/usr/bin/env python3
"""Fail-closed validator for the 64 MiB telemetry addendum result bundle.
It validates local component results and a separately hosted exact-native receipt;
it never reads protected reserve data, calls AWS, deploys, or admits a campaign.
"""
import argparse,hashlib,json,sys
from pathlib import Path
CAP=Path(__file__).resolve().parents[2]
CONTRACT=Path(__file__).with_name("qualification-contract.json")
MANIFEST_REL=Path("evidence/build/manifest.json")
class Reject(Exception):pass
def need(ok,code):
 if not ok:raise Reject(code)
def pairs(rows):
 d={}
 for k,v in rows:
  if k in d:raise Reject("DUPLICATE_JSON_KEY:"+k)
  d[k]=v
 return d
def bad(x):raise Reject("NONFINITE_JSON_NUMBER")
def readj(p):
 p=Path(p);need(p.is_file() and not p.is_symlink(),"INPUT_NOT_REGULAR:"+str(p))
 raw=p.read_bytes();need(0<len(raw)<=32*1024*1024,"INPUT_SIZE:"+str(p))
 return json.loads(raw.decode("utf-8"),object_pairs_hook=pairs,parse_constant=bad),raw
def sha(b):return hashlib.sha256(b).hexdigest()
def ref_verify(base,r):
 need(isinstance(r,dict) and set(r)=={"path","bytes","sha256"},"BAD_FILE_REF")
 rel=Path(r["path"]);need(not rel.is_absolute() and ".." not in rel.parts,"UNSAFE_FILE_REF")
 candidate=base/rel;need(not candidate.is_symlink(),"REF_SYMLINK");cur=base
 for part in rel.parts:
  cur=cur/part;need(not cur.is_symlink(),"REF_PATH_COMPONENT_SYMLINK")
 p=candidate.resolve(strict=True);need(p.is_file() and not p.is_symlink(),"REF_NOT_REGULAR")
 raw=p.read_bytes();need(len(raw)==r["bytes"] and sha(raw)==r["sha256"],"REF_IDENTITY_MISMATCH")
 return p,raw

def validate(bundle):
 contract,cr=readj(CONTRACT);need(contract["schema"]=="telemetry-64m-addendum-contract-v1","CONTRACT_SCHEMA")
 current,mb=readj(CAP/MANIFEST_REL);pins=contract["active_source_build"];native=contract["native"]
 need(sha(mb)==pins["build_manifest_sha256"] and current["source_freeze_sha256"]==pins["source_freeze_sha256"],"ACTIVE_BUILD_PIN_MISMATCH")
 need(current["bootstrap_sha256"]==native["bootstrap_sha256"] and current["extension_sha256"]==native["helper_sha256"] and current["launcher_sha256"]==native["launcher_sha256"] and current["package_sha256"]==native["worker_package_sha256"] and current["telemetry_layer_sha256"]==native["telemetry_layer_sha256"],"ACTIVE_NATIVE_BYTES_CHANGED")
 b=Path(bundle).resolve(strict=True);need(b.is_dir() and not b.is_symlink(),"BUNDLE_DIR_INVALID")
 worker,_=readj(b/"worker-fixed-heap-probe.json");helper,_=readj(b/"helper-rust-allocator-probe.json");asprobe,_=readj(b/"helper-address-space-probe.json");bind,_=readj(b/"current-native-pressure-binding.json");losses,_=readj(b/"current-deployed-recorder-loss-set.json")
 need(worker.get("status")=="PASS_COMPONENT_ONLY" and worker.get("cap_bytes")==native["worker_fixed_heap_bytes"] and worker.get("denied_allocations",0)>0 and worker.get("recovery_after_denial") is True and worker.get("physical_rss_claim") is False,"WORKER_COMPONENT_RESULT")
 need(helper.get("status")=="PASS_COMPONENT_ONLY_NOT_CAMPAIGN_ADMISSION" and helper.get("source_allocator",{}).get("sha256")=="ab4f61a819f6b142cb56d7472fa63bab818cdc9afc85114878da433210a3dad6","HELPER_SOURCE_BINDING")
 hr=helper.get("report",{});need(hr.get("status")=="PASS_COMPONENT_ONLY" and hr.get("cap_bytes")==native["helper_rust_global_alloc_cap_bytes"] and hr.get("denied_allocations",0)>0 and hr.get("high_water_bytes",native["helper_rust_global_alloc_cap_bytes"]+1)<=native["helper_rust_global_alloc_cap_bytes"] and hr.get("recovery_after_denial") is True,"HELPER_COMPONENT_RESULT")
 need(asprobe.get("status")=="PASS_COMPONENT_ONLY" and asprobe.get("launcher_sha256")==native["launcher_sha256"] and asprobe.get("rlimit_as_soft_bytes")==native["helper_rlimit_as_bytes"] and asprobe.get("rlimit_as_hard_bytes")==native["helper_rlimit_as_bytes"] and asprobe.get("mmap_denied_enomem") is True,"ADDRESS_SPACE_COMPONENT_RESULT")
 need(bind.get("schema")=="current-native-telemetry-pressure-binding-v1" and bind.get("status")=="CURRENT_NATIVE_PRESSURE_IDENTITY_VERIFIED_NOT_ADMISSION","PRESSURE_BINDING_STATUS")
 for k,v in (("source_freeze_sha256",pins["source_freeze_sha256"]),("build_manifest_sha256",pins["build_manifest_sha256"]),("parent_native_build_sha256",pins["parent_native_build_sha256"]),("worker_sha256",native["bootstrap_sha256"]),("helper_sha256",native["helper_sha256"]),("launcher_sha256",native["launcher_sha256"]),("worker_package_sha256",native["worker_package_sha256"]),("telemetry_layer_sha256",native["telemetry_layer_sha256"])):need(bind.get(k)==v,"PRESSURE_BINDING_"+k.upper())
 rp,rb=ref_verify(CAP,bind.get("pressure_report_ref",{}));report=json.loads(rb.decode("utf-8"),object_pairs_hook=pairs,parse_constant=bad)
 need(report.get("source_freeze_sha256")==pins["source_freeze_sha256"] and report.get("build_manifest_sha256")==pins["build_manifest_sha256"],"PRESSURE_REPORT_SOURCE_IDENTITY")
 need(report.get("helper_sha256")==native["helper_sha256"] and report.get("launcher_sha256")==native["launcher_sha256"] and report.get("extension_sha256")==native["helper_sha256"],"PRESSURE_REPORT_BINARY_IDENTITY")
 worker_sha=report.get("worker_sha256") or report.get("bootstrap_sha256") or report.get("binary_snapshots",{}).get("bootstrap",{}).get("sha256")
 need(worker_sha==native["bootstrap_sha256"],"PRESSURE_REPORT_WORKER_IDENTITY")
 package_sha=report.get("worker_package_sha256") or report.get("package_sha256")
 need(package_sha==native["worker_package_sha256"],"PRESSURE_REPORT_WORKER_PACKAGE_IDENTITY")
 layer_sha=report.get("telemetry_layer_sha256") or report.get("layer_sha256")
 need(layer_sha==native["telemetry_layer_sha256"],"PRESSURE_REPORT_LAYER_IDENTITY")
 heap=report.get("worker_before_runtime_done",{}).get("heap",{})
 need(heap.get("capacity_bytes")==native["worker_fixed_heap_bytes"],"PRESSURE_REPORT_WORKER_HEAP_CAP")
 snapshots=report.get("helper_allocator_snapshots",[])
 need(any(isinstance(s,dict) and s.get("cap_bytes")==native["helper_rust_global_alloc_cap_bytes"] for s in snapshots),"PRESSURE_REPORT_HELPER_ALLOCATOR_CAP")
 need(report.get("helper_launcher_rlimit",{}).get("effective_bytes")==native["helper_rlimit_as_bytes"] and report.get("helper_launcher_rlimit",{}).get("hard_bytes")==native["helper_rlimit_as_bytes"],"PRESSURE_REPORT_RLIMIT")
 need(losses.get("schema")=="reviewed-current-native-recorder-loss-set-v1" and losses.get("source_freeze_sha256")==pins["source_freeze_sha256"] and losses.get("build_manifest_sha256")==pins["build_manifest_sha256"],"LOSS_SET_SOURCE_IDENTITY")
 rows=losses.get("losses");need(isinstance(rows,list) and len(rows)>=1,"LOSS_SET_EMPTY")
 seen=set()
 for row in rows:
  need(isinstance(row,dict),"LOSS_ROW_SHAPE");aid=row.get("attempt_id");need(isinstance(aid,str) and aid and aid not in seen,"LOSS_ATTEMPT_DUPLICATE_OR_EMPTY");seen.add(aid)
  need(row.get("settled") is True and row.get("charged") is True and row.get("benchmark_eligible") is False and row.get("trace_complete") is False and row.get("archive_complete") is False,"LOSS_PROMOTION_OR_REFUND")
  need(row.get("reviewed_recorder_capacity_loss") is True,"LOSS_NOT_REVIEWED")
  counts=row.get("event_counts",{});a=counts.get("attempted");w=counts.get("written");r=counts.get("rejected");need(all(isinstance(x,int) and not isinstance(x,bool) and x>=0 for x in (a,w,r)) and a==w+r and r>0,"LOSS_EVENT_ACCOUNTING")
 return {"schema":"telemetry-64m-addendum-validation-v1","status":"LOCAL_COMPONENTS_AND_CURRENT_NATIVE_EVIDENCE_VALIDATED_NOT_CAMPAIGN_ADMISSION","active_source_build":{"source_freeze_sha256":pins["source_freeze_sha256"],"build_manifest_sha256":pins["build_manifest_sha256"]},"loss_count":len(rows),"component_probes":{"worker":"PASS_COMPONENT_ONLY","helper_rust_allocator":"PASS_COMPONENT_ONLY","helper_address_space":"PASS_COMPONENT_ONLY"},"pressure_report_ref":{"path":str(rp.relative_to(CAP)),"bytes":len(rb),"sha256":sha(rb)},"worker_package_sha256":native["worker_package_sha256"],"telemetry_layer_sha256":native["telemetry_layer_sha256"],"campaign_admission":False,"deployment_authorized":False,"lambda_invoked_by_validator":False,"physical_rss_hard_cap":False}

def main():
 p=argparse.ArgumentParser();p.add_argument("bundle",type=Path);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
 try:r=validate(a.bundle)
 except Exception as e:
  print(json.dumps({"status":"REJECTED_FAIL_CLOSED","error":f"{type(e).__name__}:{e}","campaign_admission":False},sort_keys=True));raise SystemExit(2)
 out=a.output
 if out.exists():raise SystemExit("OUTPUT_ALREADY_EXISTS")
 out.parent.mkdir(parents=True,exist_ok=True)
 with out.open("x") as f:json.dump(r,f,indent=2,sort_keys=True);f.write("\n")
 print(json.dumps(r,sort_keys=True))
if __name__=="__main__":main()
