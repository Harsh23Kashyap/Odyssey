#!/usr/bin/env python3
"""Validate hosted Linux component result and compatible historical pressure evidence.
This is evidence checking only: no cloud, reserve, gate, deployment, or admission access.
"""
import argparse,hashlib,importlib.util,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
CAP=HERE.parents[1]
CONTRACT=HERE/"qualification-contract-v3.json"
class Reject(Exception):pass
def need(ok,code):
 if not ok:raise Reject(code)
def pairs(rows):
 d={}
 for k,v in rows:
  if k in d:raise Reject("DUPLICATE_JSON_KEY:"+k)
  d[k]=v
 return d
def nonfinite(_):raise Reject("NONFINITE_JSON_NUMBER")
def load(p,cap=64*1024*1024):
 p=Path(p);need(p.exists() and not p.is_symlink() and p.is_file(),"NOT_REGULAR_FILE:"+str(p));raw=p.read_bytes();need(0<len(raw)<=cap,"FILE_SIZE_CAP:"+str(p));return json.loads(raw.decode("utf-8"),object_pairs_hook=pairs,parse_constant=nonfinite),raw
def sha(b):return hashlib.sha256(b).hexdigest()
def sha_file(p):return sha(Path(p).read_bytes())
def verify_ref(base,ref):
 need(isinstance(ref,dict) and set(ref)=={"path","bytes","sha256"},"REF_SHAPE")
 rel=Path(ref["path"]);need(not rel.is_absolute() and ".." not in rel.parts,"REF_PATH_UNSAFE")
 base=Path(base).resolve(strict=True);c=base/rel;cur=base
 for part in rel.parts:
  cur=cur/part;need(not cur.is_symlink(),"REF_PATH_COMPONENT_SYMLINK")
 p=c.resolve(strict=True);need(p.is_relative_to(base) and p.is_file() and not p.is_symlink(),"REF_ESCAPE_OR_NOT_FILE")
 raw=p.read_bytes();need(len(raw)==ref["bytes"] and sha(raw)==ref["sha256"],"REF_RAW_IDENTITY_MISMATCH");return p,raw
def historical_pressure(contract):
 cdoc,_=load(HERE/"qualification-contract-v2.json")
 v2path,raw=verify_ref(CAP,contract["v2_mechanical_compatibility_checker"])
 need(v2path==HERE/"validate_addendum_v2.py" and sha(raw)==contract["v2_mechanical_compatibility_checker"]["sha256"],"V2_CHECKER_PIN")
 spec=importlib.util.spec_from_file_location("telemetry_validate_v2",v2path);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
 audit,_=load(HERE/"native-pressure-compatibility-audit-v1.json")
 return mod.check_old_native_compatibility(audit,cdoc)
def main():
 p=argparse.ArgumentParser();p.add_argument("--bundle",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
 contract,_=load(CONTRACT);bundle=a.bundle.resolve(strict=True);need(bundle.is_dir() and not bundle.is_symlink(),"BUNDLE_DIR")
 resultp=bundle/"result.json";result,raw=load(resultp)
 need(result.get("schema")==contract["hosted_component_run"]["result_schema"] and result.get("status")=="THREE_COMPONENTS_PASSED_NOT_FULL_NATIVE_ADMISSION","LINUX_RESULT_STATUS")
 need(result.get("lambda_invoked") is False and result.get("campaign_admission") is False and result.get("physical_rss_hard_cap") is False and result.get("actual_helper_pressure_tested") is False,"LINUX_RESULT_AUTHORITY_OR_SCOPE")
 host=result.get("host",{});need(host.get("os")=="Linux" and host.get("arch")=="x86_64" and "rustc 1.96.0 (ac68faa20" in host.get("rustc",""),"LINUX_HOST_TOOLCHAIN")
 run=contract["hosted_component_run"]
 runner_path,runner_raw=verify_ref(CAP,run["runner_ref"]);need(sha(runner_raw)==run["runner_ref"]["sha256"],"HOSTED_RUNNER_REF")
 pin_ref=run["input_pins_ref"];pinpath,pinraw=verify_ref(CAP,pin_ref);pins=json.loads(pinraw.decode("utf-8"),object_pairs_hook=pairs,parse_constant=nonfinite)
 workspace=CAP.parents[5];wfrel=Path(run["workflow_ref"]["workspace_relative_path"]);need(not wfrel.is_absolute() and ".." not in wfrel.parts,"WORKFLOW_REF_PATH")
 workflow=workspace/wfrel;need(workflow.is_file() and not workflow.is_symlink() and workflow.stat().st_size==run["workflow_ref"]["bytes"] and sha_file(workflow)==run["workflow_ref"]["sha256"],"WORKFLOW_REF_RAW_IDENTITY")
 need(result.get("github",{}).get("workflow_ref","").endswith("/.github/workflows/edinburgh-granular-v3-telemetry-components-v1.yml@refs/heads/codex/lambda-granular-v3-r10"),"GITHUB_WORKFLOW_REF")
 need(pins.get("source_freeze_sha256")==contract["active_source_build"]["source_freeze_sha256"] and pins.get("build_manifest_sha256")==contract["active_source_build"]["build_manifest_sha256"] and pins.get("layer_sha256")==contract["native"]["telemetry_layer_sha256"] and pins.get("launcher_sha256")==contract["native"]["launcher_sha256"],"HOSTED_INPUT_PIN_IDENTITY")
 reports=result.get("reports",{});need(set(reports)=={"worker","helper","native"},"COMPONENT_REPORT_SET")
 w,h,n=(reports[k] for k in ("worker","helper","native"));N=contract["native"]
 need(w.get("result")=="pass" and w.get("cap_bytes")==N["worker_fixed_heap_bytes"] and w.get("denied_allocations",0)>0 and w.get("charged_live_final_bytes")==0 and w.get("charged_peak_bytes")<=w.get("cap_bytes") and w.get("charged_saturation_permille",0)>=900 and w.get("saturation_recovered_each_round") is True,"WORKER_COMPONENT")
 need(h.get("status")=="PASS_COMPONENT_ONLY" and h.get("cap_bytes")==N["helper_rust_global_alloc_cap_bytes"] and h.get("denied_allocations",0)>0 and h.get("high_water_bytes",N["helper_rust_global_alloc_cap_bytes"]+1)<=N["helper_rust_global_alloc_cap_bytes"] and h.get("recovery_after_denial") is True,"HELPER_COMPONENT")
 need(n.get("status")=="PASS" and n.get("effective_before_bytes")==N["helper_rlimit_as_bytes"] and n.get("hard_before_bytes")==N["helper_rlimit_as_bytes"] and n.get("malloc_failed") is True and n.get("mmap_failed") is True and n.get("caps_unchanged") is True,"RLIMIT_AS_COMPONENT")
 binaries=result.get("binaries",{});need(binaries.get("native",{}).get("sha256")==N["launcher_sha256"] and binaries.get("native",{}).get("bytes")==23632,"EXACT_LAUNCHER_BINARY")
 as_source=CAP/pins.get("as_probe","");pinrow=next((r for r in pins.get("files",[]) if r.get("path")==pins.get("as_probe")),None)
 need(pinrow is not None and as_source.is_file() and not as_source.is_symlink() and as_source.stat().st_size==pinrow["bytes"] and sha_file(as_source)==pinrow["sha256"],"AS_PROBE_SOURCE_PIN")
 need(isinstance(result.get("native_probe_sha256"),str) and len(result["native_probe_sha256"])==64 and all(c in "0123456789abcdef" for c in result["native_probe_sha256"]),"AS_PROBE_BINARY_RESULT")
 stderr=bundle/"native-run.stderr";need(stderr.is_file() and not stderr.is_symlink() and stderr.stat().st_size<65536,"NATIVE_STDERR")
 marker=b"GRANULAR_TELEMETRY_LAUNCHER_RLIMIT_AS requested_bytes=41943040 effective_bytes=41943040 hard_bytes=41943040"
 need(marker in stderr.read_bytes(),"LAUNCHER_RLIMIT_READBACK")
 pressure=historical_pressure(contract)
 need(result.get("network_isolation")=="sudo unshare --net for each execution; env -i; separate private mount namespace" and result.get("execution_as_ceiling_bytes")==268435456,"EXECUTION_ISOLATION_BOUND")
 need(result.get("binaries",{}).get("worker",{}).get("sha256") and result.get("binaries",{}).get("helper",{}).get("sha256"),"PROBE_BINARY_IDENTITIES")
 for name,expected in (("worker",pins["worker_probe"]),("helper",pins["helper_probe"])):
  source=CAP/expected;row=next((r for r in pins.get("files",[]) if r.get("path")==expected),None);need(row is not None and source.is_file() and not source.is_symlink() and source.stat().st_size==row["bytes"] and sha_file(source)==row["sha256"],"COMPONENT_PROBE_SOURCE_PIN:"+name)
 out={"schema":"telemetry-64m-addendum-v3-validation-v1","status":"THREE_COMPONENTS_AND_COMPATIBLE_PRESSURE_EVIDENCE_VALIDATED_NOT_CAMPAIGN_ADMISSION","component_run_ref":{"path":str(resultp.relative_to(CAP)),"bytes":len(raw),"sha256":sha(raw)},"active_source_freeze_sha256":contract["active_source_build"]["source_freeze_sha256"],"active_build_manifest_sha256":contract["active_source_build"]["build_manifest_sha256"],"historical_native_pressure":pressure,"component_summary":{"worker_fixed_heap":"PASS_COMPONENT_ONLY","helper_rust_global_alloc":"PASS_COMPONENT_ONLY","helper_rlimit_as_malloc_and_mmap":"PASS_COMPONENT_ONLY"},"recorder_loss_acknowledgements":"NOT_VALIDATED_HERE; installed exact-attempt strict review required","lambda_invoked_by_validator":False,"deployment_authorized":False,"campaign_admission":False,"physical_rss_hard_cap":False,"limitations":contract["limitations"]}
 dest=a.output;need(not dest.exists() and not dest.is_symlink(),"OUTPUT_MUST_BE_NEW");dest.parent.mkdir(parents=True,exist_ok=True)
 with dest.open("x") as f:json.dump(out,f,indent=2,sort_keys=True);f.write("\n")
 print(json.dumps(out,sort_keys=True))
if __name__=="__main__":main()
