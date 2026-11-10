#!/usr/bin/env python3
"""Verify the unified Linux result ZIP, GitHub run, S3 full GET, and native compatibility.
No cloud call, reserve read, ledger mutation, gate write, deployment, or admission.
"""
import argparse,hashlib,importlib.util,json,zipfile,io
from pathlib import Path,PurePosixPath
HERE=Path(__file__).resolve().parent;CAP=HERE.parents[1];CONTRACT=HERE/"qualification-contract-v4.json"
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
def ref(base,row):
 need(isinstance(row,dict) and set(row)=={"path","bytes","sha256"},"REF_SHAPE")
 rel=Path(row["path"]);need(not rel.is_absolute() and ".." not in rel.parts,"REF_UNSAFE_PATH")
 base=Path(base).resolve(strict=True);q=base; 
 for part in rel.parts:q=q/part;need(not q.is_symlink(),"REF_SYMLINK_COMPONENT")
 resolved=q.resolve(strict=True);need(resolved.is_relative_to(base) and resolved.is_file() and not resolved.is_symlink(),"REF_ESCAPE")
 raw=resolved.read_bytes();need(len(raw)==row["bytes"] and sha(raw)==row["sha256"],"REF_HASH_SIZE");return resolved,raw
def compat_check(contract):
 cp=contract["historical_checker"]["path"];p,raw=ref(CAP,contract["historical_checker"]);need(sha(raw)==contract["historical_checker"]["sha256"],"HISTORICAL_CHECKER_PIN")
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
 for key in ("runner_ref","input_pins_ref","root_execution_review_ref"):
  ref(CAP,contract["hosted_run"][key])
 review,_=readj(CAP/contract["hosted_run"]["root_execution_review_ref"]["path"])
 need(review.get("status")=="ROOT_REVIEWED_COMPONENT_HOST_EXECUTION" and review.get("execution_authorized") is True and review.get("qualification_admission") is False,"ROOT_HOST_REVIEW_SCOPE")
 # Preserve and bind the first artifact-quota failure; only a new run can supply the result.
 predecessor=contract["first_failed_run_evidence"]
 for k in ("quota_failure","job_metadata","artifact_failure_log"):ref(CAP,predecessor[k])
 failure,_=readj(CAP/predecessor["quota_failure"]["path"]);need(failure.get("run_id")==predecessor["expected_failed_run_id"] and failure.get("status")=="COMPONENT_EXECUTION_STEP_PASSED_ARCHIVE_UPLOAD_FAILED" and failure.get("qualification_admission") is False,"PRIOR_FAILURE_RECORD")
 # Verify upload locator, S3 PUT receipt, remote full GET proof, local downloaded archive and run logs.
 locator,_=ref(CAP,d["upload_locator_ref"]);loc,_=readj(locator);putpath,_=ref(CAP,d["put_receipt_ref"]);put,_=readj(putpath);proofpath,_=ref(CAP,d["full_get_proof_ref"]);proof,_=readj(proofpath)
 archivep,archive=ref(CAP,d["uploaded_archive_ref"]);need(loc.get("status")=="CAPABILITY_PREPARED_NOT_OBJECT_UPLOAD" and loc.get("if_none_match")=="*","UPLOAD_LOCATOR")
 need(put.get("schema")=="component-result-archive-upload-v1" and put.get("status")=="PUT_COMPLETED_REQUIRES_ROOT_FULL_GET" and put.get("run_id")==d.get("run_id"),"PUT_RECEIPT")
 need(put.get("bytes")==len(archive) and put.get("sha256")==sha(archive),"PUT_ARCHIVE_IDENTITY")
 need(proof.get("put_performed") is True and proof.get("bucket")==loc.get("bucket") and proof.get("key")==loc.get("key"),"FULL_GET_REMOTE_LOCATION")
 fg=proof.get("full_get",{});need(fg.get("bytes")==len(archive) and fg.get("sha256")==sha(archive) and proof.get("bytes")==len(archive) and proof.get("sha256")==sha(archive),"FULL_GET_ARCHIVE_HASH_SIZE")
 need(isinstance(proof.get("status"),str) and proof.get("status").startswith("FULL_REMOTE_") and "VERIFIED" in proof.get("status"),"FULL_GET_PROOF_STATUS")
 logp,log=ref(CAP,d["current_github_job_log_ref"]);meta_path,_=ref(CAP,d["current_github_run_metadata_ref"]);meta,_=readj(meta_path)
 members=safe_zip(archive);arch_result=json.loads(members["result.json"].decode(),object_pairs_hook=pairs,parse_constant=nf);result_source=arch_result
 runid=result_source.get("github",{}).get("GITHUB_RUN_ID");attempt=result_source.get("github",{}).get("GITHUB_RUN_ATTEMPT")
 need(isinstance(runid,str) and runid==str(d.get("run_id")) and str(meta.get("run_id"))==runid and str(meta.get("run_attempt"))==str(attempt),"GITHUB_RUN_BINDING")
 need(meta.get("conclusion")=="success" and meta.get("head_sha")==result_source.get("github",{}).get("GITHUB_SHA") and meta.get("workflow_ref")==result_source.get("github",{}).get("GITHUB_WORKFLOW_REF"),"GITHUB_RUN_METADATA")
 need(sha(archive)==put["sha256"] and put["sha256"].encode() in log,"PUT_RECEIPT_IN_GITHUB_LOG")
 need(result_source==arch_result,"ZIP_RESULT_EQUALS_LOCAL")
 pins=json.loads(members["input-pins.json"].decode(),object_pairs_hook=pairs,parse_constant=nf);expected_pins,_=ref(CAP,contract["hosted_run"]["input_pins_ref"]);expected_pin_doc,_=readj(expected_pins);need(pins==expected_pin_doc,"ZIP_INPUT_PINS")
 # Confirm the full stdout report is in the raw GitHub job log and the expected launcher marker is archived.
 canonical=json.dumps(arch_result,sort_keys=True).encode();need(canonical in log,"FULL_RESULT_IN_GITHUB_LOG")
 marker=b"GRANULAR_TELEMETRY_LAUNCHER_RLIMIT_AS requested_bytes=41943040 effective_bytes=41943040 hard_bytes=41943040";need(marker in members["native-run.stderr"],"EXACT_LAUNCHER_READBACK")
 need(arch_result.get("schema")==contract["hosted_run"]["result_schema"] and arch_result.get("status")=="THREE_COMPONENTS_PASSED_NOT_FULL_NATIVE_ADMISSION","COMPONENT_RESULT_STATUS")
 need(arch_result.get("lambda_invoked") is False and arch_result.get("campaign_admission") is False and arch_result.get("physical_rss_hard_cap") is False and arch_result.get("actual_helper_pressure_tested") is False,"COMPONENT_SCOPE")
 host=arch_result.get("host",{});need(host.get("os")=="Linux" and host.get("arch")=="x86_64" and "rustc 1.96.0 (ac68faa20" in host.get("rustc",""),"COMPONENT_HOST_TOOLCHAIN")
 w,h,n=(arch_result["reports"][k] for k in ("worker","helper","native"));N=contract["native"]
 need(w.get("result")=="pass" and w.get("cap_bytes")==N["worker_fixed_heap_bytes"] and w.get("denied_allocations",0)>0 and w.get("charged_live_final_bytes")==0 and w.get("charged_peak_bytes")<=w["cap_bytes"] and w.get("charged_saturation_permille",0)>=900 and w.get("saturation_recovered_each_round") is True,"WORKER_16M_COMPONENT")
 need(h.get("status")=="PASS_COMPONENT_ONLY" and h.get("cap_bytes")==N["helper_rust_global_alloc_cap_bytes"] and h.get("denied_allocations",0)>0 and h.get("high_water_bytes",N["helper_rust_global_alloc_cap_bytes"]+1)<=h["cap_bytes"] and h.get("recovery_after_denial") is True,"HELPER_31M_COMPONENT")
 need(n.get("status")=="PASS" and n.get("effective_before_bytes")==N["helper_rlimit_as_bytes"] and n.get("hard_before_bytes")==N["helper_rlimit_as_bytes"] and n.get("malloc_failed") is True and n.get("mmap_failed") is True and n.get("caps_unchanged") is True,"LAUNCHER_40M_NATIVE_COMPONENT")
 need(arch_result.get("binaries",{}).get("native",{}).get("sha256")==N["launcher_sha256"],"LAUNCHER_BINARY_SHA")
 compatibility=compat_check(contract)
 return {"schema":"telemetry-64m-addendum-archive-validation-v1","status":"ARCHIVED_LINUX_COMPONENTS_AND_NATIVE_COMPATIBILITY_VALIDATED_NOT_CAMPAIGN_ADMISSION","run_id":runid,"attempt":attempt,"bundle_archive":{"bytes":len(archive),"sha256":sha(archive),"remote_full_get_verified":True,"member_count":len(members)-1},"components":{"worker_fixed_heap":"PASS","helper_rust_global_alloc":"PASS","launcher_rlimit_as_native_malloc_and_mmap":"PASS"},"native_pressure_compatibility":compatibility,"active_source_freeze_sha256":contract["active_source_build"]["source_freeze"]["sha256"],"active_build_manifest_sha256":contract["active_source_build"]["build_manifest"]["sha256"],"recorder_loss_acknowledgements":"NOT_VALIDATED_HERE; use installed strict per-attempt review protocol separately","lambda_invoked":False,"deployment_authorized":False,"campaign_admission":False,"physical_rss_hard_cap":False,"limitations":contract["limitations"]}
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
