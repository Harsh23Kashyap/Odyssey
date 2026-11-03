"""Reusable scope validator for the eight approved warm output families."""
from __future__ import annotations
import hashlib, json, re, stat
from pathlib import Path

NAMESPACE="repaired-instrument-warm-protocol-v2"
SCENARIOS=("on-warm20","off-warm20","on-fresh1","on-fresh2",
 "off-fresh1","off-fresh2","failure-trace_cap","failure-collector_sink_failure")
RUN_RE=re.compile(r"(?P<scenario>"+ "|".join(re.escape(s) for s in SCENARIOS)+r")-run(?P<number>[0-9]{3})\Z")
HEX64=re.compile(r"[0-9a-f]{64}\Z")
ACTION_RE=re.compile(r"[0-9a-f]{32}\Z")
HELPER_SHA256="8fbd1ad2b3e62b2ce728d6b416e423027529eacc7b89f10786154b59305bd1e9"
PROBE_SHA256="b9646288e8b0bea83623212a7df670e9a0506327952a90ce7cc740b059820f01"
MAX_FILES=600
MAX_BYTES=512*1024**2
REVIEW_STATUS="ROOT_APPROVED_WARM_OUTPUT_PRESERVATION_SCOPE"
TREE_REL=Path("evidence/qualification")/NAMESPACE

def need(ok,code):
 if not ok: raise ValueError(code)

def sha_file(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as f:
  for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
 return h.hexdigest()

def expected_output(root,run_id):
 match=RUN_RE.fullmatch(str(run_id))
 need(bool(match) and 1<=int(match.group("number"))<=999,"RUN_ID_NOT_ALLOWED")
 base=Path(root).resolve(strict=True)
 source=base/TREE_REL/(str(run_id)+"-output")
 need(not source.is_symlink(),"SOURCE_SYMLINK")
 need(source.parent==base/TREE_REL and source.is_dir(),"SOURCE_OUTSIDE_FIXED_WARM_NAMESPACE")
 return source

def scenario_expectations(scenario_id):
 need(scenario_id in SCENARIOS,"SCENARIO_NOT_ALLOWED")
 if scenario_id.startswith("failure-"):
  fault_case=scenario_id[len("failure-"):]
  trace_mode="on"
 else:
  fault_case=None
  trace_mode="off" if scenario_id.startswith("off-") else "on"
 return {"fault_case":fault_case,"trace_mode":trace_mode,
  "fresh_process":"fresh" in scenario_id}

def _required_terminal_paths(scenario_id):
 return {
  "container":"container-exit-code.txt",
  "guest_exit":"guest-exit-code.txt",
  "guest":"guest-exit-receipt.json",
  "copy_status":"results-copy-status.json",
  "matrix":"scenario/matrix-receipt.json",
  "scenario_report":f"scenario/{scenario_id}/capture/report.json",
  "runner":f"scenario/{scenario_id}/runner-receipt.json"
 }

def validate_host_action(root,run_id,action_id,expected_sha=None):
 need(ACTION_RE.fullmatch(str(action_id)), "HOST_ACTION_ID")
 path=Path(root)/"evidence/actions"/action_id/"terminal.json"
 need(not path.is_symlink() and path.is_file() and path.stat().st_size<=MAX_BYTES, "HOST_ACTION_RECEIPT_MISSING")
 try: value=json.loads(path.read_text())
 except Exception as error: raise ValueError("HOST_ACTION_RECEIPT_JSON") from error
 root_path=Path(root).resolve(strict=True)
 expected_rel=f"evidence/qualification/{NAMESPACE}/{run_id}-work/launch-reviewed.sh"
 expected_path=root_path/expected_rel
 need(not expected_path.is_symlink() and expected_path.is_file(),"HOST_ACTION_SCRIPT_MISSING_OR_UNSAFE")
 expected_real=expected_path.resolve(strict=True)
 need(expected_real==expected_path,"HOST_ACTION_SCRIPT_PATH_NOT_CANONICAL")
 argv=value.get("argv")
 relative_ok=argv==["bash",expected_rel]
 absolute_ok=False
 if isinstance(argv,list) and len(argv)==2 and argv[0]=="bash" and isinstance(argv[1],str):
  candidate=Path(argv[1])
  try:
   absolute_ok=(candidate.is_absolute() and str(candidate)==str(expected_path)
    and not candidate.is_symlink() and candidate.resolve(strict=True)==expected_real)
  except (OSError,RuntimeError):
   absolute_ok=False
 need(value.get("action_id")==action_id and value.get("operation")=="engineering-command"
  and value.get("cwd")==str(root_path) and (relative_ok or absolute_ok)
  and value.get("status") in ("SUCCEEDED","FAILED")
  and isinstance(value.get("exit_code"),int)
  and ((value["status"]=="SUCCEEDED" and value["exit_code"]==0)
       or (value["status"]=="FAILED" and value["exit_code"]!=0)),
  "HOST_ACTION_TERMINAL_MISMATCH")
 digest=sha_file(path)
 need(expected_sha is None or digest==expected_sha,"HOST_ACTION_RECEIPT_SHA")
 return digest

def validate_manifest_shape(manifest,root):
 need(isinstance(manifest,dict),"MANIFEST_TYPE")
 run_id=manifest.get("run_id");match=RUN_RE.fullmatch(str(run_id))
 need(bool(match),"RUN_ID_NOT_ALLOWED")
 scenario_id=match.group("scenario")
 need(manifest.get("scenario_id")==scenario_id,"SCENARIO_ID_RUN_ID_MISMATCH")
 source=expected_output(root,run_id)
 need(manifest.get("namespace")==NAMESPACE,"NAMESPACE_NOT_ALLOWED")
 need(manifest.get("source_rel")==source.relative_to(Path(root).resolve()).as_posix(),"SOURCE_PATH_NOT_FIXED")
 need(ACTION_RE.fullmatch(str(manifest.get("host_action",""))),"HOST_ACTION_MISSING")
 action_sha=validate_host_action(root,run_id,manifest["host_action"],manifest.get("host_action_receipt_sha256"))
 need(manifest.get("host_action_receipt_sha256")==action_sha,"HOST_ACTION_RECEIPT_SHA_MISSING")
 need(HEX64.fullmatch(str(manifest.get("source_fixture_sha256",""))),"SOURCE_FIXTURE_SHA")
 need(manifest.get("source_fixture_status")=="BUILT_NOT_ADMITTED","FIXTURE_ADMISSION_STATUS")
 files=manifest.get("files")
 need(isinstance(files,list) and 0<len(files)<=MAX_FILES,"FILE_INVENTORY_CAP")
 names=set();total=0
 for row in files:
  need(isinstance(row,dict),"FILE_ROW_TYPE")
  rel=row.get("path");p=Path(rel or "")
  need(isinstance(rel,str) and rel not in names and not p.is_absolute()
   and ".." not in p.parts and p.as_posix()==rel,"FILE_PATH_UNSAFE_OR_DUPLICATE")
  need(all(isinstance(row.get(k),int) and row[k]>=0 for k in ("bytes","mode","dev","inode","mtime_ns")),"FILE_IDENTITY_MISSING")
  need(HEX64.fullmatch(str(row.get("sha256",""))),"FILE_SHA")
  names.add(rel);total+=row["bytes"]
 need(total<=MAX_BYTES,"SOURCE_BYTE_CAP")
 need(manifest.get("source_bytes")==total and manifest.get("file_count")==len(files),"SOURCE_TOTALS")
 need(all(isinstance(manifest.get(k),int) and manifest[k]>=0 for k in
  ("source_dev","source_inode","source_mode","source_mtime_ns")),"SOURCE_IDENTITY_MISSING")
 required=_required_terminal_paths(scenario_id)
 receipts=manifest.get("terminal_receipts")
 need(isinstance(receipts,list) and len(receipts)==len(required),"TERMINAL_RECEIPTS_MISSING")
 receipt_map={}
 for receipt in receipts:
  need(isinstance(receipt,dict),"TERMINAL_RECEIPT_TYPE")
  category=receipt.get("category")
  need(category in required and category not in receipt_map,"TERMINAL_RECEIPT_CATEGORY")
  path=required[category]
  need(receipt.get("path")==path and path in names,"TERMINAL_RECEIPT_PATH")
  row=next(r for r in files if r["path"]==path)
  need(receipt.get("sha256")==row["sha256"],"TERMINAL_RECEIPT_BINDING")
  receipt_map[category]=receipt
 need(set(receipt_map)==set(required),"TERMINAL_RECEIPT_COVERAGE")
 return source,files

def review_payload(manifest):
 return {
  "status":REVIEW_STATUS,"namespace":manifest["namespace"],"run_id":manifest["run_id"],
  "scenario_id":manifest["scenario_id"],"source_rel":manifest["source_rel"],
  "manifest_sha256":hashlib.sha256(json.dumps(manifest,sort_keys=True,separators=(",",":")).encode()).hexdigest(),
  "host_action":manifest["host_action"],"host_action_receipt_sha256":manifest["host_action_receipt_sha256"],
  "source_fixture_sha256":manifest["source_fixture_sha256"],
  "source_dev":manifest["source_dev"],"source_inode":manifest["source_inode"],
  "source_bytes":manifest["source_bytes"],"file_count":manifest["file_count"],
  "terminal_receipts":manifest["terminal_receipts"],
  "selected_scope":manifest.get("selected_scope","none")
 }

def verify_reviewed_tree(root,manifest,review):
 source,files=validate_manifest_shape(manifest,root)
 expected=review_payload(manifest)
 need(all(review.get(k)==v for k,v in expected.items()),"ROOT_REVIEW_BINDING")
 st=source.lstat()
 need(stat.S_ISDIR(st.st_mode) and
  (st.st_dev,st.st_ino,st.st_mode&0o777,st.st_mtime_ns)==
  (manifest["source_dev"],manifest["source_inode"],manifest["source_mode"],manifest["source_mtime_ns"]),
  "SOURCE_DIRECTORY_IDENTITY")
 paths=list(source.rglob("*"))
 need(not any(p.is_symlink() for p in paths),"SOURCE_TREE_SYMLINK")
 actual={p.relative_to(source).as_posix() for p in paths if p.is_file()}
 actual_dirs={p.relative_to(source).as_posix() for p in paths if p.is_dir()}
 expected_names={r["path"] for r in files}
 expected_dirs={parent.as_posix() for rel in expected_names for parent in Path(rel).parents if parent.as_posix()!="."}
 need(actual==expected_names,"SOURCE_FILE_SET_CHANGED")
 need(actual_dirs==expected_dirs,"SOURCE_DIRECTORY_CLOSURE")
 for row in files:
  p=source/row["path"]
  try:current=p.lstat()
  except OSError as error:raise ValueError("SOURCE_MEMBER_MISSING:"+row["path"]) from error
  need(stat.S_ISREG(current.st_mode) and current.st_nlink==1 and
   (current.st_dev,current.st_ino,current.st_size,current.st_mtime_ns,current.st_mode&0o777)==
   (row["dev"],row["inode"],row["bytes"],row["mtime_ns"],row["mode"]) and
   sha_file(p)==row["sha256"],"SOURCE_MEMBER_CHANGED:"+row["path"])
  if row["path"] in _required_terminal_paths(manifest["scenario_id"]).values():
   _verify_terminal_member(source,manifest["scenario_id"],row["path"])
 _verify_run_terminal(source,manifest["scenario_id"])
 verify_selected_content(source,files,manifest.get("selected_scope","none"),manifest["scenario_id"])
 return source,files

def _verify_terminal_member(source,scenario_id,rel):
 path=source/rel
 try:value=json.loads(path.read_text())
 except Exception:value=None
 if rel in ("container-exit-code.txt","guest-exit-code.txt"):
  need(path.read_text().strip().lstrip("-").isdigit(),"EXIT_CODE_RECEIPT_INVALID")
 elif rel=="guest-exit-receipt.json":
  need(isinstance(value,dict) and value.get("main_admission") is False
   and value.get("status") in ("GUEST_RUN_SUCCEEDED","GUEST_RUN_FAILED"),
   "GUEST_TERMINAL_RECEIPT_INVALID")
 elif rel=="results-copy-status.json":
  need(isinstance(value,dict) and value.get("results_copy_status")=="COPIED"
   and value.get("copy_exit_code")==0,"RESULTS_COPY_INCOMPLETE")
 elif rel=="scenario/matrix-receipt.json":
  need(isinstance(value,dict) and value.get("scenario_id")==scenario_id and
   value.get("scenario_count")==1 and isinstance(value.get("scenarios"),list)
   and len(value["scenarios"])==1 and value["scenarios"][0].get("id")==scenario_id,
   "MATRIX_SCENARIO_ID_MISMATCH")
 elif rel.endswith("/runner-receipt.json"):
  need(isinstance(value,dict) and value.get("scenario",{}).get("id")==scenario_id,
   "RUNNER_SCENARIO_ID_MISMATCH")
 elif rel.endswith("/capture/report.json"):
  expected=scenario_expectations(scenario_id)
  need(isinstance(value,dict) and value.get("trace_mode")==expected["trace_mode"]
   and value.get("fresh_process") is expected["fresh_process"]
   and value.get("fault_case")==expected["fault_case"],
   "MATRIX_REPORT_SCENARIO_MISMATCH")

def _verify_run_terminal(source,scenario_id):
 container=int((source/"container-exit-code.txt").read_text().strip())
 guest=int((source/"guest-exit-code.txt").read_text().strip())
 status=json.loads((source/"results-copy-status.json").read_text())
 receipt=json.loads((source/"guest-exit-receipt.json").read_text())
 need(status.get("container_exit_code")==container and status.get("guest_exit_code")==guest
  and status.get("copy_exit_code")==0 and status.get("results_copy_status")=="COPIED",
  "TERMINAL_EXIT_COPY_MISMATCH")
 need(receipt.get("container_exit_code")==container and receipt.get("guest_exit_code")==guest
  and receipt.get("status")==("GUEST_RUN_SUCCEEDED" if guest==0 else "GUEST_RUN_FAILED"),
  "GUEST_EXIT_STATUS_MISMATCH")

def selected_members(files,scope,scenario_id):
 if scope=="none":return []
 need(scenario_id in SCENARIOS,"SCENARIO_NOT_ALLOWED")
 base=f"scenario/{scenario_id}/capture/"
 body_prefix=base+"uploaded-objects/"
 body_scope=body_prefix+"*.body"
 copies={base+name for name in ("telemetry-extension.bin","supplemental-pressure-probe.bin",
  "evidence.json","partial-round-results.json")}
 need(scope in (body_scope,"uploaded-bodies-and-verified-copies"),"RECLAIM_SCOPE_NOT_ALLOWED")
 selected=[]
 for row in files:
  rel=row["path"]
  if rel.startswith(body_prefix) and Path(rel).parent.as_posix()==body_prefix.rstrip("/") and rel.endswith(".body"):
   selected.append(row)
 if scope=="uploaded-bodies-and-verified-copies":
  body_rows=list(selected)
  selected.extend(r for r in files if r["path"] in copies)
  need(body_rows,"UPLOADED_BODY_MEMBER_MISSING")
  need(copies.issubset({r["path"] for r in selected}),"VERIFIED_COPY_MEMBER_MISSING")
 need(selected,"NO_MEMBERS_FOR_REVIEWED_SCOPE")
 return sorted(selected,key=lambda row:row["path"])

def verify_selected_content(source,files,scope,scenario_id):
 selected=selected_members(files,scope,scenario_id)
 if scope=="none" or scope.endswith("/*.body"):return
 by={r["path"]:r for r in files};base=f"scenario/{scenario_id}/capture/"
 need(by[base+"telemetry-extension.bin"]["sha256"]==HELPER_SHA256
  and by[base+"supplemental-pressure-probe.bin"]["sha256"]==PROBE_SHA256,
  "VERIFIED_COPY_BINARY_SHA")
 report=Path(source)/base/"report.json";evidence=Path(source)/base/"evidence.json"
 partial=Path(source)/base/"partial-round-results.json"
 need(sha_file(evidence)==sha_file(report),"VERIFIED_EVIDENCE_REPORT_SHA")
 try:
  report_value=json.loads(report.read_text());partial_value=json.loads(partial.read_text())
 except Exception as error:raise ValueError("PARTIAL_ROUND_RESULTS_JSON") from error
 expected_rounds=20 if scenario_id.endswith("warm20") else 1
 rounds=report_value.get("sequential_rounds")
 need(report_value.get("requested_rounds")==expected_rounds
  and isinstance(rounds,list) and len(rounds)==expected_rounds
  and isinstance(partial_value,list) and len(partial_value)==expected_rounds,
  "PARTIAL_ROUND_RESULTS_SHAPE")
 expected=[dict(row) for row in rounds]
 for key in ("mock_s3_payloads_retired_after_verification","mock_s3_platform_payloads_retired_after_verification"):
  expected[-1].pop(key,None)
 need(partial_value==expected,"PARTIAL_ROUND_RESULTS_NOT_REPORT_DERIVATIVE")
