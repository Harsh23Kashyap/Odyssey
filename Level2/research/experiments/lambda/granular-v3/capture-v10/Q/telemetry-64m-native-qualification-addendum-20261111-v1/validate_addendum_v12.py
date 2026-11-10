#!/usr/bin/env python3
"""Verify the unified Linux result ZIP, GitHub run, S3 full GET, and native compatibility.
No cloud call, reserve read, ledger mutation, gate write, deployment, or admission.
"""
import argparse,hashlib,importlib.util,json,zipfile,io,re
from pathlib import Path,PurePosixPath
HERE=Path(__file__).resolve().parent;CAP=HERE.parents[1];CONTRACT=HERE/"qualification-contract-v6.json"
class Reject(Exception):pass
def need(ok,code):
 if not ok:raise Reject(code)
def pairs(rows):
 d={}
 for k,v in rows:
  if k in d:raise Reject("DUPLICATE_JSON_KEY:"+k)
  d[k]=v
 return d
def nf(_):raise Reject("NONFINITE_JSON")
def readj(p,limit=64*1024*1024):
 p=Path(p);need(p.is_file() and not p.is_symlink(),"JSON_NOT_REGULAR");b=p.read_bytes();need(0<len(b)<=limit,"JSON_SIZE_CAP");return json.loads(b.decode("utf-8"),object_pairs_hook=pairs,parse_constant=nf),b
def sha(b):return hashlib.sha256(b).hexdigest()
def sha_file(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def ref(base,row):
 need(isinstance(row,dict) and set(row)=={"path","bytes","sha256"},"REF_SHAPE")
 rel=Path(row["path"]);need(not rel.is_absolute() and ".." not in rel.parts,"REF_UNSAFE_PATH")
 base=Path(base).resolve(strict=True);q=base; 
 for part in rel.parts:q=q/part;need(not q.is_symlink(),"REF_SYMLINK_COMPONENT")
 resolved=q.resolve(strict=True);need(resolved.is_relative_to(base) and resolved.is_file() and not resolved.is_symlink(),"REF_ESCAPE")
 raw=resolved.read_bytes();need(len(raw)==row["bytes"] and sha(raw)==row["sha256"],"REF_HASH_SIZE");return resolved,raw
def compat_check(contract):
 cp=contract["historical_checker"]["path"];checker_ref={k:contract["historical_checker"][k] for k in ("path","bytes","sha256")};p,raw=ref(CAP,checker_ref);need(sha(raw)==contract["historical_checker"]["sha256"],"HISTORICAL_CHECKER_PIN")
 cd,cb=ref(CAP,contract["historical_checker"]["contract"]);cdoc=json.loads(cb.decode(),object_pairs_hook=pairs,parse_constant=nf)
 spec=importlib.util.spec_from_file_location("historical_v2",p);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
 audit,_=readj(HERE/"native-pressure-compatibility-audit-v1.json")
 return mod.check_old_native_compatibility(audit,cdoc)
def safe_zip(raw):
 need(len(raw)<=2*1024*1024,"ZIP_TOTAL_CAP");z=zipfile.ZipFile(io.BytesIO(raw));names=[];data={}
 for i in z.infolist():
  name=i.filename;pp=PurePosixPath(name);need(not pp.is_absolute() and ".." not in pp.parts and "\\" not in name and name not in names,"ZIP_PATH_OR_DUPLICATE")
  mode=(i.external_attr>>16)&0xffff;kind=mode&0o170000;need(kind in (0,0o100000) and not i.is_dir(),"ZIP_SPECIAL_OR_DIRECTORY")
  names.append(name);need(i.file_size<=2*1024*1024,"ZIP_MEMBER_CAP");data[name]=z.read(i)
 need("archive-members.json" in data and "result.json" in data and "input-pins.json" in data and "native-run.stderr" in data,"ZIP_REQUIRED_MEMBERS")
 idx=json.loads(data["archive-members.json"].decode(),object_pairs_hook=pairs,parse_constant=nf);rows=idx.get("members");need(isinstance(rows,list),"ZIP_MEMBER_INDEX")
 expected={r["path"]:r for r in rows};actual=set(names)-{"archive-members.json"};need(set(expected)==actual,"ZIP_MEMBER_SET")
 for name,row in expected.items():need(len(data[name])==row["bytes"] and sha(data[name])==row["sha256"],"ZIP_MEMBER_HASH_SIZE:"+name)
 return data

def validate(closedir):
 contract,_=readj(CONTRACT);basedir=Path(closedir).absolute();need(not basedir.is_symlink(),"CLOSURE_DIR_SYMLINK");basedir=basedir.resolve(strict=True);need(basedir.is_relative_to(CAP.resolve(strict=True)) and basedir.is_dir(),"CLOSURE_DIR_SCOPE");d,b=readj(basedir/"archive-closure.json")
 need(d.get("schema")==contract["archive_closure_schema"]["schema"] and d.get("status")==contract["archive_closure_schema"]["required_status"],"ARCHIVE_CLOSURE_STATUS")
 # Pin the current reviewed host runner against the independent root review.
 wfroot=CAP.parents[5];wfrel=Path(contract["hosted_run"]["workflow_ref"]["workspace_relative_path"]);wf=wfroot/wfrel
 need(wf.is_file() and not wf.is_symlink() and wf.stat().st_size==contract["hosted_run"]["workflow_ref"]["bytes"] and sha(wf.read_bytes())==contract["hosted_run"]["workflow_ref"]["sha256"],"WORKFLOW_PIN")
 for key in ("runner_ref","input_pins_ref","original_execution_review_ref","signature_v4_correction_review_ref","signature_v4_stager_ref","result_locator_ref","signature_v4_preflight_ref"):
  ref(CAP,contract["hosted_run"][key])
 review,_=readj(CAP/contract["hosted_run"]["original_execution_review_ref"]["path"])
 review3,_=readj(CAP/contract["hosted_run"]["signature_v4_correction_review_ref"]["path"])
 need(review3.get("status")=="ROOT_REVIEWED_SIGNATURE_V4_STAGING_CORRECTION" and review3.get("admission") is False and review3.get("runner_unchanged_from")=="root-execution-review-v2.json","SIGNATURE_V4_CORRECTION_REVIEW")
 need(review3.get("second_run_id")==42914554319,"SIGNATURE_V4_RUN_BINDING")
 workspace=CAP.parents[5]
 def review_rows(review_doc):return {r.get("path"):r for r in review_doc.get("files",[]) if isinstance(r,dict)}
 r2=review_rows(review);r3=review_rows(review3)
 expected_repo_root=Path("Level2/research/experiments/lambda/granular-v3/capture-v10")
 runner_repo=(expected_repo_root/contract["hosted_run"]["runner_ref"]["path"]).as_posix()
 pins_repo=(expected_repo_root/contract["hosted_run"]["input_pins_ref"]["path"]).as_posix()
 workflow_repo=contract["hosted_run"]["workflow_ref"]["workspace_relative_path"]
 secret_repo=(expected_repo_root/contract["hosted_run"]["signature_v4_stager_ref"]["path"]).as_posix()
 need(r2.get(runner_repo,{}).get("sha256")==contract["hosted_run"]["runner_ref"]["sha256"] and r2.get(pins_repo,{}).get("sha256")==contract["hosted_run"]["input_pins_ref"]["sha256"],"ORIGINAL_REVIEW_RUNNER_PIN")
 need(r3.get(workflow_repo,{}).get("sha256")==contract["hosted_run"]["workflow_ref"]["sha256"] and r3.get(secret_repo,{}).get("sha256")==contract["hosted_run"]["signature_v4_stager_ref"]["sha256"],"CORRECTION_REVIEW_FILE_PINS")
 need(review.get("status")=="ROOT_REVIEWED_COMPONENT_HOST_EXECUTION" and review.get("execution_authorized") is True and review.get("qualification_admission") is False,"ROOT_HOST_REVIEW_SCOPE")
 # Preserve and bind the first artifact-quota failure; only a new run can supply the result.
 for failure_doc in contract["failed_runs"]:
  for key in ("receipt","jobs","logs","preflight_correction"):
   if key in failure_doc: ref(CAP,failure_doc[key])
 first,_=readj(CAP/contract["failed_runs"][0]["receipt"]["path"]);need(first.get("run_id")==42913927454 and first.get("status")=="COMPONENT_EXECUTION_STEP_PASSED_ARCHIVE_UPLOAD_FAILED" and first.get("qualification_admission") is False,"FIRST_PRIOR_FAILURE_RECORD")
 jobs2,_=readj(CAP/contract["failed_runs"][1]["jobs"]["path"]);logs2=(CAP/contract["failed_runs"][1]["logs"]["path"]).read_bytes();pre,_=readj(CAP/contract["failed_runs"][1]["preflight_correction"]["path"]);prior=pre.get("predecessor_failure",{});need("42914554319" in jobs2.get("url","") and jobs2.get("conclusion")=="failure" and pre.get("status")=="SIGNATURE_V4_CONDITIONAL_PUT_AND_FULL_GET_PREFLIGHT_PASSED" and b"HTTP Error 400" in logs2 and prior.get("http_status")==400 and prior.get("code")=="InvalidRequest" and "Signature Version 4" in prior.get("message","") and pre.get("capability_recorded") is False,"SECOND_PRIOR_FAILURE_RECORD")
 # Verify upload locator, S3 PUT receipt, remote full GET proof, local downloaded archive and run logs.
 need(d["upload_locator_ref"]==contract["hosted_run"]["result_locator_ref"],"RESULT_LOCATOR_REF_NOT_PINNED")
 locator,_=ref(CAP,d["upload_locator_ref"]);loc,_=readj(locator);putpath,_=ref(CAP,d["put_receipt_ref"]);put,_=readj(putpath);proofpath,_=ref(CAP,d["full_get_proof_ref"]);proof,_=readj(proofpath)
 archivep,archive=ref(CAP,d["uploaded_archive_ref"]);need(loc.get("status")=="CAPABILITY_PREPARED_NOT_OBJECT_UPLOAD" and loc.get("if_none_match")=="*","UPLOAD_LOCATOR")
 need(put.get("schema")=="component-result-archive-upload-v1" and put.get("status")=="PUT_COMPLETED_REQUIRES_ROOT_FULL_GET" and put.get("run_id")==d.get("run_id"),"PUT_RECEIPT")
 need(put.get("bytes")==len(archive) and put.get("sha256")==sha(archive),"PUT_ARCHIVE_IDENTITY")
 need(proof.get("schema")=="telemetry-linux-component-full-get-proof-v1" and proof.get("status")=="FULL_REMOTE_COMPONENT_RESULT_ARCHIVE_VERIFIED" and proof.get("put_performed") is True and proof.get("root_put_performed") is False and proof.get("bucket")==loc.get("bucket") and proof.get("key")==loc.get("key"),"FULL_GET_REMOTE_LOCATION")
 fg=proof.get("full_get",{});need(fg.get("bytes")==len(archive) and fg.get("sha256")==sha(archive) and proof.get("member_count")==22 and proof.get("all_members_size_sha_verified") is True,"FULL_GET_ARCHIVE_HASH_SIZE")
 need(isinstance(proof.get("status"),str) and proof.get("status").startswith("FULL_REMOTE_") and "VERIFIED" in proof.get("status"),"FULL_GET_PROOF_STATUS")
 logp,log=ref(CAP,d["current_github_job_log_ref"]);meta_path,_=ref(CAP,d["current_github_run_metadata_ref"]);meta,_=readj(meta_path)
 members=safe_zip(archive);arch_result=json.loads(members["result.json"].decode(),object_pairs_hook=pairs,parse_constant=nf);result_source=arch_result
 runid=result_source.get("github",{}).get("GITHUB_RUN_ID");attempt=result_source.get("github",{}).get("GITHUB_RUN_ATTEMPT")
 match=re.search(r"/actions/runs/(\d+)(?:/|$)",meta.get("url",""));job=next((j for j in meta.get("jobs",[]) if j.get("name")=="components"),None)
 need(isinstance(runid,str) and runid==str(d.get("run_id")) and match and match.group(1)==runid,"GITHUB_RUN_BINDING")
 need(attempt=="1" and meta.get("conclusion")=="success" and meta.get("headSha")==result_source.get("github",{}).get("GITHUB_SHA") and job and job.get("conclusion")=="success","GITHUB_RUN_METADATA")
 need(any(step.get("name")=="Run bounded Linux components with network-isolated execution" and step.get("conclusion")=="success" for step in job.get("steps",[])),"GITHUB_COMPONENT_STEP")
 need(result_source.get("github",{}).get("GITHUB_WORKFLOW_REF","").endswith("/.github/workflows/edinburgh-granular-v3-telemetry-components-v1.yml@refs/heads/codex/lambda-granular-v3-r10"),"GITHUB_WORKFLOW_REF")
 need(sha(archive)==put["sha256"] and put["sha256"].encode() in log,"PUT_RECEIPT_IN_GITHUB_LOG")
 need(result_source==arch_result,"ZIP_RESULT_EQUALS_LOCAL")
 pins=json.loads(members["input-pins.json"].decode(),object_pairs_hook=pairs,parse_constant=nf);expected_pins,_=ref(CAP,contract["hosted_run"]["input_pins_ref"]);expected_pin_doc,_=readj(expected_pins);need(pins==expected_pin_doc,"ZIP_INPUT_PINS");N=contract["native"]
 need(pins.get("schema")=="linux-telemetry-component-input-pins-v1" and pins.get("source_freeze_sha256")==contract["active_source_build"]["source_freeze"]["sha256"] and pins.get("build_manifest_sha256")==contract["active_source_build"]["build_manifest"]["sha256"] and pins.get("layer_sha256")==N["telemetry_layer_sha256"] and pins.get("launcher_sha256")==N["launcher_sha256"],"ZIP_ACTIVE_SOURCE_BUILD_PINS")
 for row in pins.get("files",[]):
  rel=Path(row["path"]);need(not rel.is_absolute() and ".." not in rel.parts,"INPUT_PIN_PATH")
  src=CAP/rel;need(src.is_file() and not src.is_symlink() and src.stat().st_size==row["bytes"] and sha_file(src)==row["sha256"],"INPUT_PIN_SOURCE_DRIFT")
 # Confirm the full stdout report is in the raw GitHub job log and the expected launcher marker is archived.
 canonical=json.dumps(arch_result,sort_keys=True).encode();need(canonical in log,"FULL_RESULT_IN_GITHUB_LOG")
 marker=b"GRANULAR_TELEMETRY_LAUNCHER_RLIMIT_AS requested_bytes=41943040 effective_bytes=41943040 hard_bytes=41943040";need(marker in members["native-run.stderr"],"EXACT_LAUNCHER_READBACK")
 need(arch_result.get("schema")==contract["hosted_run"]["result_schema"] and arch_result.get("status")=="THREE_COMPONENTS_PASSED_NOT_FULL_NATIVE_ADMISSION","COMPONENT_RESULT_STATUS")
 need(arch_result.get("lambda_invoked") is False and arch_result.get("campaign_admission") is False and arch_result.get("physical_rss_hard_cap") is False and arch_result.get("actual_helper_pressure_tested") is False,"COMPONENT_SCOPE")
 host=arch_result.get("host",{});need(host.get("os")=="Linux" and host.get("arch")=="x86_64" and "rustc 1.96.0 (ac68faa20" in host.get("rustc",""),"COMPONENT_HOST_TOOLCHAIN")
 w,h,n=(arch_result["reports"][k] for k in ("worker","helper","native"))
 need(w.get("result")=="pass" and w.get("cap_bytes")==N["worker_fixed_heap_bytes"] and w.get("denied_allocations",0)>0 and w.get("charged_live_final_bytes")==0 and w.get("charged_peak_bytes")<=w["cap_bytes"] and w.get("charged_saturation_permille",0)>=900 and w.get("saturation_recovered_each_round") is True,"WORKER_16M_COMPONENT")
 need(h.get("status")=="PASS_COMPONENT_ONLY" and h.get("cap_bytes")==N["helper_rust_global_alloc_cap_bytes"] and h.get("denied_allocations",0)>0 and h.get("high_water_bytes",N["helper_rust_global_alloc_cap_bytes"]+1)<=h["cap_bytes"] and h.get("recovery_after_denial") is True,"HELPER_31M_COMPONENT")
 need(n.get("component")=="standalone_c_rlimit_probe_payload" and n.get("probe_payload_is_helper_replacement") is True and n.get("helper_pressure_verified") is False and n.get("status")=="PASS" and n.get("effective_before_bytes")==N["helper_rlimit_as_bytes"] and n.get("hard_before_bytes")==N["helper_rlimit_as_bytes"] and n.get("request_bytes")==N["helper_rlimit_as_bytes"]+4096 and n.get("malloc_failed") is True and n.get("malloc_errno_is_enomem") is True and n.get("mmap_failed") is True and n.get("mmap_errno_is_enomem") is True and n.get("caps_unchanged") is True,"LAUNCHER_40M_NATIVE_COMPONENT")
 need(arch_result.get("binaries",{}).get("native",{}).get("sha256")==N["launcher_sha256"],"LAUNCHER_BINARY_SHA")
 compatibility=compat_check(contract)
 scpath,scraw=ref(CAP,contract["historical_pressure_scope_correction"]);sc=json.loads(scraw.decode(),object_pairs_hook=pairs,parse_constant=nf)
 need(sc.get("status")=="SCOPE_CORRECTION_RECORDED" and sc.get("correction",{}).get("executed_worker_bootstrap") is False and sc.get("correction",{}).get("executed_worker_bootstrap_sha256") is None,"PRESSURE_WORKER_SCOPE_CORRECTION")
 compat_audit,_=readj(HERE/"native-pressure-compatibility-audit-v1.json");need(sc.get("original_audit_ref",{}).get("sha256")==sha((HERE/"native-pressure-compatibility-audit-v1.json").read_bytes()),"SCOPE_CORRECTION_AUDIT_BINDING")
 old_report_ref=compat_audit["old_report_ref"];old_report_path,old_report_raw=ref(CAP,old_report_ref);old_report=json.loads(old_report_raw.decode(),object_pairs_hook=pairs,parse_constant=nf)
 need(sc["correction"]["executed_supplemental_probe_sha256"]==old_report.get("probe_sha256")==old_report.get("binary_snapshots",{}).get("supplemental_pressure_probe",{}).get("sha256") and old_report.get("probe_sha256")!="52069d3bb97e1eaca3722fbbcf03eac34f348957a03b76ac2199fa6c20807ccf","PRESSURE_PROBE_NOT_BOOTSTRAP")
 compatibility["compatibility_audit_sha256"]=compatibility.pop("historical_report_sha256")
 compatibility["historical_report_sha256"]=sha(old_report_raw)
 compatibility["execution_scope"]={"helper_sha256":old_report["helper_sha256"],"launcher_sha256":old_report["launcher_sha256"],"supplemental_probe_sha256":old_report["probe_sha256"],"worker_bootstrap_executed":False,"description":"Historical native pressure executed the production helper+launcher with remote-trace-probe; not the Lambda bootstrap ELF."}
 return {"schema":"telemetry-64m-addendum-archive-validation-v2","status":"ARCHIVED_LINUX_COMPONENTS_AND_NATIVE_COMPATIBILITY_VALIDATED_NOT_CAMPAIGN_ADMISSION","run_id":runid,"attempt":attempt,"bundle_archive":{"bytes":len(archive),"sha256":sha(archive),"remote_full_get_verified":True,"member_count":len(members)-1},"components":{"worker_fixed_heap":"PASS","helper_rust_global_alloc":"PASS","launcher_rlimit_as_native_malloc_and_mmap":"PASS"},"native_pressure_compatibility":compatibility,"active_source_freeze_sha256":contract["active_source_build"]["source_freeze"]["sha256"],"active_build_manifest_sha256":contract["active_source_build"]["build_manifest"]["sha256"],"recorder_loss_acknowledgements":"NOT_VALIDATED_HERE; use installed strict per-attempt review protocol separately","lambda_invoked":False,"deployment_authorized":False,"campaign_admission":False,"physical_rss_hard_cap":False,"limitations":contract["limitations"]}
def main():
 a=argparse.ArgumentParser();a.add_argument("--closure-dir",type=Path,required=True);a.add_argument("--output",type=Path,required=True);x=a.parse_args()
 try:result=validate(x.closure_dir)
 except Exception as e:print(json.dumps({"status":"REJECTED_FAIL_CLOSED","error":f"{type(e).__name__}:{e}","campaign_admission":False},sort_keys=True));raise SystemExit(2)
 dest=x.output.absolute();need(dest.is_relative_to(CAP/"Q"),"OUTPUT_OUTSIDE_Q");cur=CAP
 for part in dest.relative_to(CAP).parts[:-1]:cur=cur/part;need(not cur.is_symlink(),"OUTPUT_PARENT_SYMLINK")
 need(not dest.exists() and not dest.is_symlink(),"OUTPUT_MUST_BE_NEW");dest.parent.mkdir(parents=True,exist_ok=True)
 with dest.open("x") as f:json.dump(result,f,indent=2,sort_keys=True);f.write("\n")
 print(json.dumps(result,sort_keys=True))
if __name__=="__main__":main()
