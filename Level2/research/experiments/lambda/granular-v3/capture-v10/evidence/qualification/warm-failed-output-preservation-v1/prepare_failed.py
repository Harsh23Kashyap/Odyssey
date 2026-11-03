"""Prepare a root-review-required inventory of one explicitly FAILED trace-cap output.
This tool only reads the captured output and writes a manifest outside that output.
It never archives, deletes, or upgrades the failed terminal into a pass.
"""
from __future__ import annotations
import argparse, hashlib, json, os, re, stat, time, uuid
from pathlib import Path

HERE=Path(__file__).resolve().parent
NAMESPACE="warm-failed-output-preservation-v1"
RUN_ID="failure-trace_cap-run001"
SCENARIO="failure-trace_cap"
SOURCE_REL=Path("evidence/qualification/repaired-instrument-warm-protocol-v2")/(RUN_ID+"-output")
EXPECTED_ACTION="bafc8e83ceb94b049970834b0a35a4ab"
EXPECTED_FIXTURE_SHA="41e21801d4f65c1dca8d02bb41ddf17007ce5bbafdcaeb6a76bd748e99e7b444"
SELECTED_SCOPE="uploaded-bodies-and-verified-copies"
HELPER_SHA="8fbd1ad2b3e62b2ce728d6b416e423027529eacc7b89f10786154b59305bd1e9"
PROBE_SHA="b9646288e8b0bea83623212a7df670e9a0506327952a90ce7cc740b059820f01"
EXPECTED_FAILURE="ValueError: unsafe S3 retirement prefix"
ROOT_REVIEW_STATUS="ROOT_APPROVED_FAILED_TRACE_CAP_OUTPUT_PRESERVATION"
MAX_FILES=600
MAX_BYTES=512*1024**2
MAX_JSON=32*1024**2
HEX64=re.compile(r"[0-9a-f]{64}\Z")
ACTION_RE=re.compile(r"[0-9a-f]{32}\Z")

class PreparationError(RuntimeError): pass

def need(ok,code):
    if not ok: raise PreparationError(code)

def sha(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
    return h.hexdigest()

def read_json(path,cap=MAX_JSON):
    p=Path(path)
    need(not p.is_symlink() and p.is_file() and p.stat().st_size<=cap,"JSON_UNSAFE_OR_OVERSIZE:"+str(p))
    try:return json.loads(p.read_text())
    except Exception as e:raise PreparationError("JSON_INVALID:"+str(p)) from e

def file_identity(path):
    st=Path(path).lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_nlink==1,"SOURCE_MEMBER_TYPE_OR_LINK:"+str(path))
    return {"bytes":st.st_size,"mode":st.st_mode&0o777,"dev":st.st_dev,"inode":st.st_ino,"mtime_ns":st.st_mtime_ns}

def selected_members(rows,scope=SELECTED_SCOPE):
    need(scope==SELECTED_SCOPE,"FAILURE_SCOPE_NOT_ALLOWED")
    prefix=f"scenario/{SCENARIO}/capture/uploaded-objects/"
    copies={f"scenario/{SCENARIO}/capture/{n}" for n in
       ("telemetry-extension.bin","supplemental-pressure-probe.bin","evidence.json","partial-round-results.json")}
    bodies=[]
    for row in rows:
        rel=row["path"]
        if rel.startswith(prefix) and "/" not in rel[len(prefix):] and rel.endswith(".body"):
            bodies.append(row)
    need(bodies,"FAILED_SCOPE_HAS_NO_BODY_MEMBERS")
    selected=bodies+[row for row in rows if row["path"] in copies]
    need(copies.issubset({row["path"] for row in selected}),"FAILED_SCOPE_COPY_MISSING")
    return sorted(selected,key=lambda x:x["path"])

def verify_launch_action(root,action_id):
    root=Path(root).resolve(strict=True)
    need(action_id==EXPECTED_ACTION and ACTION_RE.fullmatch(action_id),"FAILED_LAUNCH_ACTION_NOT_PINNED")
    receipt_path=root/"evidence/actions"/action_id/"terminal.json"
    need(not receipt_path.is_symlink() and receipt_path.is_file(),"LAUNCH_RECEIPT_MISSING")
    receipt=read_json(receipt_path)
    script=root/"evidence/qualification/repaired-instrument-warm-protocol-v2"/(RUN_ID+"-work")/"launch-reviewed.sh"
    need(script.is_file() and not script.is_symlink() and script.resolve(strict=True)==script,
         "LAUNCH_SCRIPT_UNSAFE")
    relative=f"evidence/qualification/repaired-instrument-warm-protocol-v2/{RUN_ID}-work/launch-reviewed.sh"
    expected=[ "bash", str(script) ]
    need(receipt.get("action_id")==action_id and receipt.get("operation")=="engineering-command"
      and receipt.get("cwd")==str(root) and receipt.get("argv") in (expected,["bash",relative])
      and receipt.get("status")=="SUCCEEDED" and receipt.get("exit_code")==0,
      "LAUNCH_ACTION_TERMINAL_MISMATCH")
    return sha(receipt_path)

def _terminal_snapshot(source):
    need((source/"container-exit-code.txt").read_text().strip()=="1","FAILED_CONTAINER_EXIT_NOT_ONE")
    need((source/"guest-exit-code.txt").read_text().strip()=="1","FAILED_GUEST_EXIT_NOT_ONE")
    guest=read_json(source/"guest-exit-receipt.json")
    copy=read_json(source/"results-copy-status.json")
    matrix=read_json(source/"scenario/matrix-receipt.json")
    runner=read_json(source/f"scenario/{SCENARIO}/runner-receipt.json")
    report=read_json(source/f"scenario/{SCENARIO}/capture/report.json")
    need(guest.get("status")=="GUEST_RUN_FAILED" and guest.get("guest_exit_code")==1
      and guest.get("container_exit_code")==1 and guest.get("main_admission") is False,
      "FAILED_GUEST_RECEIPT_MISMATCH")
    need(copy.get("results_copy_status")=="COPIED" and copy.get("copy_exit_code")==0
      and copy.get("guest_exit_code")==1 and copy.get("container_exit_code")==1,
      "FAILED_OUTPUT_COPY_RECEIPT_MISMATCH")
    need(matrix.get("scenario_id")==SCENARIO and matrix.get("scenario_count")==1
      and matrix.get("passed_count")==0 and matrix.get("status")=="SCENARIO_FAILED_FAIL_CLOSED"
      and isinstance(matrix.get("scenarios"),list) and len(matrix["scenarios"])==1
      and matrix["scenarios"][0].get("id")==SCENARIO and matrix["scenarios"][0].get("passed") is False,
      "FAILED_MATRIX_RECEIPT_MISMATCH")
    scenario=runner.get("scenario") or {}; result=runner.get("result") or {}
    need(scenario.get("id")==SCENARIO and scenario.get("kind")=="failure"
      and scenario.get("fault_case")=="trace_cap" and scenario.get("rounds")==1
      and scenario.get("trace_mode")=="on" and runner.get("passed") is False and runner.get("exit_code")==1
      and result.get("complete") is False and result.get("error")==EXPECTED_FAILURE,
      "FAILED_RUNNER_RECEIPT_MISMATCH")
    need(report.get("trace_mode")=="on" and report.get("fresh_process") is True
      and report.get("fault_case")=="trace_cap" and report.get("failure_case")=="trace_cap"
      and report.get("failure_type")=="TRACE_CAP" and report.get("fault_triggered") is True
      and report.get("complete") is False and report.get("error")==EXPECTED_FAILURE
      and report.get("fixture_sha256")==EXPECTED_FIXTURE_SHA
      and report.get("partial_evidence_retained") is True
      and report.get("worker_teardown_complete") is False
      and report.get("helper_teardown_complete") is True,
      "FAILED_REPORT_TERMINAL_MISMATCH")
    need(sha(source/f"scenario/{SCENARIO}/capture/report.json")==
         sha(source/f"scenario/{SCENARIO}/capture/evidence.json"),
         "FAILED_EVIDENCE_REPORT_BYTES_DIFFER")
    partial=read_json(source/f"scenario/{SCENARIO}/capture/partial-round-results.json")
    rounds=report.get("sequential_rounds")
    need(isinstance(rounds,list) and len(rounds)==1 and partial==rounds,
         "FAILED_PARTIAL_ROUNDS_NOT_EXACT_REPORT_DERIVATIVE")
    return {"classification":"FAILED_FAIL_CLOSED_DIAGNOSTIC","scenario_id":SCENARIO,
      "host_launch_status":"SUCCEEDED","container_exit_code":1,"guest_exit_code":1,
      "guest_status":"GUEST_RUN_FAILED","copy_status":"COPIED","copy_exit_code":0,
      "matrix_status":"SCENARIO_FAILED_FAIL_CLOSED","matrix_passed_count":0,
      "runner_passed":False,"runner_exit_code":1,"report_complete":False,
      "failure_type":"TRACE_CAP","error":EXPECTED_FAILURE,"observed_rounds":1,
      "partial_evidence_retained":True,"helper_teardown_complete":True,
      "worker_teardown_complete":False,"main_admission":False}

def _verify_content(source,rows,selected):
    by={r["path"]:r for r in rows}
    base=f"scenario/{SCENARIO}/capture/"
    need(by[base+"telemetry-extension.bin"]["sha256"]==HELPER_SHA
      and by[base+"supplemental-pressure-probe.bin"]["sha256"]==PROBE_SHA,
      "FAILED_VERIFIED_BINARY_SHA")
    need(sha(source/(base+"evidence.json"))==sha(source/(base+"report.json")),
      "FAILED_EVIDENCE_REPORT_SHA")
    partial=json.loads((source/(base+"partial-round-results.json")).read_text())
    report=json.loads((source/(base+"report.json")).read_text())
    need(partial==report.get("sequential_rounds") and len(partial)==1,"FAILED_PARTIAL_ROUNDS_BINDING")
    return {"helper_sha256":HELPER_SHA,"probe_sha256":PROBE_SHA,
      "evidence_equals_report":True,"partial_round_count":1,"partial_rounds_equal_report":True}

def _inventory(source):
    hash_file=source/"artifact-hashes.tsv"
    need(not hash_file.is_symlink() and hash_file.is_file() and hash_file.stat().st_size<=MAX_JSON,
      "LEGACY_HASH_MANIFEST_MISSING_OR_UNSAFE")
    legacy={}
    for line in hash_file.read_text().splitlines():
        pieces=line.split("  ",1)
        need(len(pieces)==2 and HEX64.fullmatch(pieces[0]),"LEGACY_HASH_ROW")
        raw=pieces[1]
        need(raw.startswith("./") and raw!="./","LEGACY_HASH_PATH")
        rel=raw[2:]; p=Path(rel)
        need(not p.is_absolute() and ".." not in p.parts and p.as_posix()==rel and rel not in legacy,
          "LEGACY_HASH_PATH")
        legacy[rel]=pieces[0]
    allpaths=list(source.rglob("*"))
    need(not any(p.is_symlink() for p in allpaths),"SOURCE_TREE_SYMLINK")
    files=sorted((p for p in allpaths if p.is_file()),key=lambda p:p.relative_to(source).as_posix())
    names={p.relative_to(source).as_posix() for p in files}
    need(names==set(legacy)|{"artifact-hashes.tsv","results-copy-status.json"},
      "SOURCE_FILE_SET_VS_LEGACY_HASHES")
    root_st=source.lstat()
    need(stat.S_ISDIR(root_st.st_mode),"SOURCE_ROOT_TYPE")
    rows=[];total=0
    for p in files:
        rel=p.relative_to(source).as_posix(); before=file_identity(p)
        digest=sha(p); after=file_identity(p)
        need(before==after,"SOURCE_MEMBER_CHANGED_WHILE_HASHING:"+rel)
        if rel in legacy:need(digest==legacy[rel],"LEGACY_SOURCE_HASH_MISMATCH:"+rel)
        rows.append({"path":rel,**before,"sha256":digest});total+=before["bytes"]
        need(total<=MAX_BYTES,"SOURCE_BYTE_CAP")
    need(len(rows)<=MAX_FILES,"SOURCE_FILE_COUNT_CAP")
    return rows,total,{"dev":root_st.st_dev,"inode":root_st.st_ino,
      "mode":root_st.st_mode&0o777,"mtime_ns":root_st.st_mtime_ns}

def review_payload(manifest):
    core={k:v for k,v in manifest.items() if k not in ("prepared_utc_ns","manifest_id")}
    return {"status":ROOT_REVIEW_STATUS,"namespace":NAMESPACE,"run_id":RUN_ID,
      "scenario_id":SCENARIO,
      "manifest_sha256":hashlib.sha256(json.dumps(core,sort_keys=True,separators=(",",":")).encode()).hexdigest(),
      "source_rel":manifest["source_rel"],"source_dev":manifest["source_dev"],
      "source_inode":manifest["source_inode"],"source_bytes":manifest["source_bytes"],
      "file_count":manifest["file_count"],"host_action":manifest["host_action"],
      "host_action_receipt_sha256":manifest["host_action_receipt_sha256"],
      "fixture_sha256":manifest["fixture_sha256"],"terminal":manifest["terminal"],
      "selected_scope":manifest["selected_scope"],"selected_count":manifest["selected_count"],
      "selected_bytes":manifest["selected_bytes"]}

def prepare_failure(root,output_home,host_action=EXPECTED_ACTION,fixture_sha=EXPECTED_FIXTURE_SHA,
                   selected_scope=SELECTED_SCOPE):
    root=Path(root).resolve(strict=True); output_home=Path(output_home).resolve()
    need(fixture_sha==EXPECTED_FIXTURE_SHA,"FAILED_FIXTURE_PIN")
    need(selected_scope==SELECTED_SCOPE,"FAILED_SCOPE_NOT_ALLOWED")
    source=root/SOURCE_REL
    need(not source.is_symlink() and source.is_dir(),"FAILED_SOURCE_NOT_FIXED_OUTPUT")
    action_sha=verify_launch_action(root,host_action)
    terminal=_terminal_snapshot(source)
    rows,total,source_identity=_inventory(source)
    selected=selected_members(rows,selected_scope)
    selected_bytes=sum(row["bytes"] for row in selected)
    _verify_content(source,rows,selected)
    report=read_json(source/f"scenario/{SCENARIO}/capture/report.json")
    need(report.get("fixture_sha256")==fixture_sha,"FAILED_FIXTURE_MISMATCH")
    after,after_total,after_identity=_inventory(source)
    need(rows==after and total==after_total and source_identity==after_identity,
      "FAILED_SOURCE_CHANGED_DURING_INVENTORY")
    manifest={"schema_version":1,"namespace":NAMESPACE,"run_id":RUN_ID,"scenario_id":SCENARIO,
      "source_rel":SOURCE_REL.as_posix(),"source_dev":source_identity["dev"],
      "source_inode":source_identity["inode"],"source_mode":source_identity["mode"],
      "source_mtime_ns":source_identity["mtime_ns"],"host_action":host_action,
      "host_action_receipt_sha256":action_sha,"fixture_sha256":fixture_sha,
      "terminal":terminal,"files":rows,"file_count":len(rows),"source_bytes":total,
      "selected_scope":selected_scope,"selected_count":len(selected),"selected_bytes":selected_bytes,
      "selected_content":_verify_content(source,rows,selected),
      "source_modified":False,"archive_created":False,"cloud_called":False,
      "main_admission":False,"prepared_utc_ns":time.time_ns()}
    mid=uuid.uuid4().hex
    out=output_home/"intents"/RUN_ID/mid
    out.mkdir(parents=True,mode=0o700)
    raw=(json.dumps(manifest,sort_keys=True,indent=2)+"\n").encode()
    fd=os.open(out/"manifest.json",os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"wb") as f:f.write(raw);f.flush();os.fsync(f.fileno())
    dfd=os.open(out,os.O_RDONLY)
    try:os.fsync(dfd)
    finally:os.close(dfd)
    return out,manifest

def verify_reviewed_inventory(manifest_path,review_path,root):
    root=Path(root).resolve(strict=True)
    manifest=read_json(manifest_path)
    need(manifest.get("namespace")==NAMESPACE and manifest.get("run_id")==RUN_ID
      and manifest.get("scenario_id")==SCENARIO and manifest.get("terminal",{}).get("classification")
        =="FAILED_FAIL_CLOSED_DIAGNOSTIC","FAILED_MANIFEST_SCOPE")
    source=root/SOURCE_REL
    need(not source.is_symlink() and source.is_dir(),"FAILED_SOURCE_NOT_FIXED_OUTPUT")
    terminal=_terminal_snapshot(source)
    rows,total,identity=_inventory(source)
    selected=selected_members(rows,manifest.get("selected_scope"))
    _verify_content(source,rows,selected)
    need(manifest.get("files")==rows and manifest.get("file_count")==len(rows)
      and manifest.get("source_bytes")==total and manifest.get("selected_count")==len(selected)
      and manifest.get("selected_bytes")==sum(r["bytes"] for r in selected)
      and (manifest.get("source_dev"),manifest.get("source_inode"),manifest.get("source_mode"),
        manifest.get("source_mtime_ns"))==(identity["dev"],identity["inode"],identity["mode"],identity["mtime_ns"])
      and manifest.get("terminal")==terminal,"FAILED_SOURCE_OR_TERMINAL_CHANGED")
    action_sha=verify_launch_action(root,manifest.get("host_action"))
    need(action_sha==manifest.get("host_action_receipt_sha256"),"FAILED_HOST_ACTION_CHANGED")
    review=read_json(review_path)
    expected=review_payload(manifest)
    need(all(review.get(k)==v for k,v in expected.items()),"FAILED_ROOT_REVIEW_BINDING")
    return {"status":"ROOT_REVIEWED_FAILED_TRACE_CAP_SOURCE_VERIFIED","run_id":RUN_ID,
      "scenario_id":SCENARIO,"terminal_classification":"FAILED_FAIL_CLOSED_DIAGNOSTIC",
      "source_file_count":len(rows),"source_bytes":total,"selected_count":len(selected),
      "selected_bytes":sum(r["bytes"] for r in selected),"source_modified":False,
      "archive_created":False,"cloud_called":False,"main_admission":False}

def main():
    root=Path(__file__).resolve().parents[3]
    p=argparse.ArgumentParser()
    p.add_argument("--prepare-failed-trace-cap",action="store_true")
    p.add_argument("--host-action",default=EXPECTED_ACTION)
    p.add_argument("--fixture-sha256",default=EXPECTED_FIXTURE_SHA)
    a=p.parse_args()
    need(a.prepare_failed_trace_cap,"EXPLICIT_FAILURE_INVENTORY_PREPARATION_REQUIRED")
    out,manifest=prepare_failure(root,HERE,a.host_action,a.fixture_sha256)
    print(json.dumps({"status":"FAILED_TRACE_CAP_INVENTORY_PREPARED_ROOT_REVIEW_REQUIRED",
      "manifest_path":str(out/"manifest.json"),"root_review_path":str(out/"root-review.json"),
      "scenario_id":SCENARIO,"terminal_classification":"FAILED_FAIL_CLOSED_DIAGNOSTIC",
      "file_count":manifest["file_count"],"source_bytes":manifest["source_bytes"],
      "selected_count":manifest["selected_count"],"selected_bytes":manifest["selected_bytes"],
      "source_modified":False,"archive_created":False,"cloud_called":False,
      "main_admission":False},sort_keys=True))
if __name__=="__main__":main()
