#!/usr/bin/env python3
"""Validate a source-bound local qualification evidence candidate; never issue PASS.

Input is a review inventory, not a gate. Each local category maps to one or more
role -> {path, sha256, bytes} bindings. Semantic checks read the bound JSON files
from disk. All evidence paths must stay inside CAPTURE and be regular files.
"""
from __future__ import annotations
import argparse, hashlib, json, os, stat
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[4]
NS = Path(__file__).resolve().parent
FREEZE_PATH = "evidence/source/freeze.json"
BUILD_PATH = "evidence/build/manifest.json"
CONTRACT_PATH = "config/telemetry-allocation-contract-v2.json"
FAULTFIX_FIXTURE_SHA256 = "152287c6900f2f83cfe1113a3524a2895edfda0bc880a30f1d6a152e6d2338fc"
IDENTITY = {
    "worker_fixed_heap_bytes": 16 * 1024**2,
    "worker_producer_arena_bytes": 4 * 1024**2,
    "helper_rlimit_as_bytes": 40 * 1024**2,
    "helper_rust_global_alloc_cap_bytes": 31 * 1024**2,
    "shared_ring_mapping_bytes": 1_052_672,
    "ring_slots": 4096, "ring_record_bytes": 176,
    "trace_protocol_version": 1, "producer_wait_ms": 100,
}
LOCAL_CATEGORIES = (
    "actual_bootstrap_full_trace", "warm_trace_on", "warm_trace_off",
    "fresh_controls", "whole_memory_scope", "producer_wait",
    "failure_teardown", "archive_identity",
)

class Pending(Exception):
    pass

MAX_JSON_BYTES = 32 * 1024 * 1024

def _stable_stat(a, b) -> bool:
    return (stat.S_ISREG(a.st_mode) and stat.S_ISREG(b.st_mode) and
            a.st_dev == b.st_dev and a.st_ino == b.st_ino and
            a.st_size == b.st_size and a.st_mtime_ns == b.st_mtime_ns and
            a.st_ctime_ns == b.st_ctime_ns and a.st_nlink == b.st_nlink == 1)

def safe_file(rel: str) -> Path:
    if not isinstance(rel, str) or not rel:
        raise Pending("missing_or_unsafe_path")
    lexical = PurePosixPath(rel)
    if lexical.is_absolute() or any(part in ("", ".", "..") for part in lexical.parts):
        raise Pending("noncanonical_relative_path:" + rel)
    if any(part.casefold() in ("reserve", "sealed-reserve", "sealed_reserve") for part in lexical.parts):
        raise Pending("reserved_path_forbidden")
    base = ROOT.resolve(strict=True)
    p = base
    for part in lexical.parts:
        p = p / part
        try: st = p.lstat()
        except OSError: raise Pending("missing_or_unsafe:" + rel)
        if stat.S_ISLNK(st.st_mode):
            raise Pending("symlink_component_forbidden:" + rel)
    try:
        st = p.stat()
        resolved = p.resolve(strict=True)
    except OSError:
        raise Pending("missing_or_unsafe:" + rel)
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or not resolved.is_relative_to(base):
        raise Pending("not_private_regular_file:" + rel)
    return p

def _open_nofollow(path: Path):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    return os.fdopen(fd, "rb")

def digest(path: Path) -> str:
    try:
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            raise Pending("not_private_regular_file:" + str(path))
        with _open_nofollow(path) as stream:
            opened = os.fstat(stream.fileno())
            if not _stable_stat(before, opened):
                raise Pending("file_changed_before_hash:" + str(path))
            h=hashlib.sha256(); total=0
            for block in iter(lambda:stream.read(1024*1024),b""):
                total += len(block); h.update(block)
            after=os.fstat(stream.fileno())
            if total != after.st_size or not _stable_stat(opened,after):
                raise Pending("file_changed_during_hash:" + str(path))
        current=path.lstat()
        if not _stable_stat(after,current):
            raise Pending("file_replaced_after_hash:" + str(path))
        return h.hexdigest()
    except OSError as e:
        raise Pending("safe_hash_failed:" + str(path) + ":" + type(e).__name__)

def read_json(rel: str) -> dict:
    p=safe_file(rel)
    try:
        before=p.lstat()
        if before.st_size > MAX_JSON_BYTES:
            raise Pending("json_size_limit_exceeded:" + rel)
        with _open_nofollow(p) as stream:
            opened=os.fstat(stream.fileno())
            if not _stable_stat(before,opened):
                raise Pending("json_changed_before_read:" + rel)
            raw=stream.read(MAX_JSON_BYTES+1)
            after=os.fstat(stream.fileno())
            if len(raw)>MAX_JSON_BYTES or len(raw)!=after.st_size or not _stable_stat(opened,after):
                raise Pending("json_changed_or_size_limit_exceeded:" + rel)
        if not _stable_stat(after,p.lstat()):
            raise Pending("json_replaced_after_read:" + rel)
        value=json.loads(raw)
    except Pending:
        raise
    except (ValueError, OSError, UnicodeError) as e:
        raise Pending("invalid_json:" + rel + ":" + type(e).__name__)
    if not isinstance(value, dict):
        raise Pending("json_not_object:" + rel)
    return value

def bind(row: dict) -> Path:
    if not isinstance(row, dict) or set(("path", "sha256", "bytes")) - row.keys():
        raise Pending("malformed_evidence_binding")
    p = safe_file(row["path"])
    if p.stat().st_size != row["bytes"] or digest(p) != row["sha256"]:
        raise Pending("evidence_binding_mismatch:" + str(row["path"]))
    return p

def read_bound_json(row: dict) -> dict:
    bind(row)
    return read_json(row["path"])

def check_identity(manifest: dict) -> dict:
    freeze = safe_file(FREEZE_PATH); build_path = safe_file(BUILD_PATH)
    freeze_sha, build_sha = digest(freeze), digest(build_path)
    build = json.loads(build_path.read_text())
    pins = manifest.get("identity", {})
    expected = {
        "source_freeze_sha256": freeze_sha,
        "build_manifest_sha256": build_sha,
        "worker_package_sha256": build.get("package_sha256"),
        "telemetry_layer_sha256": build.get("telemetry_layer_sha256"),
    }
    if pins != expected:
        raise Pending("candidate_identity_does_not_match_current_build")
    if build.get("source_freeze_sha256") != freeze_sha or build.get("architecture") != "x86_64":
        raise Pending("current_build_freeze_or_architecture_mismatch")
    if build.get("remote_trace_memory_identity") != IDENTITY:
        raise Pending("current_build_memory_identity_mismatch")
    if build.get("launcher_rlimit_as_bytes") != 40 * 1024**2 or build.get("extension_payload_install_path") != "/opt/granular-telemetry/telemetry-extension":
        raise Pending("current_build_guard_mismatch")
    for key, expected_hash in (("worker_package_path", expected["worker_package_sha256"]), ("telemetry_layer_path", expected["telemetry_layer_sha256"])):
        artifact = safe_file(build[key])
        if digest(artifact) != expected_hash:
            raise Pending("current_build_artifact_hash_mismatch:" + key)
    return {**expected, "remote_trace_memory_identity": IDENTITY}


def validate_fault_run(report_row: dict, run: dict, pins: dict) -> dict:
    """Check one current fault run and its independent diagnostic assessor."""
    report_path=report_row["path"]
    report=read_json(report_path)
    fault=report.get("fault_case")
    expected_type={"trace_cap":"TRACE_CAP","collector_sink_failure":"COLLECTOR_SINK_FAILURE"}.get(fault)
    if expected_type is None or report.get("failure_case")!=fault or report.get("failure_type")!=expected_type:
        raise Pending("failure_teardown:fault_type_or_case_mismatch")
    if report.get("source_freeze_sha256")!=pins["source_freeze_sha256"] or report.get("build_manifest_sha256")!=pins["build_manifest_sha256"]:
        raise Pending("failure_teardown:report_identity_mismatch")
    if (report.get("complete") is not True or report.get("error") is not None or
        report.get("fault_triggered") is not True or report.get("helper_teardown_complete") is not True or
        report.get("worker_teardown_complete") is not True or report.get("partial_evidence_retained") is not True):
        raise Pending("failure_teardown:intentional_fault_or_teardown_incomplete")
    if report.get("fixture_sha256")!=FAULTFIX_FIXTURE_SHA256:
        raise Pending("failure_teardown:fixture_snapshot_mismatch")
    executed=[x for x in report.get("executed_fixture_inputs",[]) if isinstance(x,dict) and x.get("path")=="/qualification/pressure_fixture.py"]
    if len(executed)!=1 or executed[0].get("sha256")!=FAULTFIX_FIXTURE_SHA256:
        raise Pending("failure_teardown:executed_fixture_snapshot_missing")
    rounds=report.get("sequential_rounds")
    if not isinstance(rounds,list) or len(rounds)!=1:
        raise Pending("failure_teardown:requires_one_fault_round")
    row=rounds[0]; worker=row.get("worker_before_runtime_done",{}); idx=row.get("trace_index_before_runtime_done",{})
    if (worker.get("fault_case")!=fault or worker.get("trace_complete") is not False or
        worker.get("trace_status")=="complete" or worker.get("status")!="incomplete" or
        type(worker.get("attempted_event_count")) is not int or type(worker.get("written_event_count")) is not int or
        worker["written_event_count"]<=0 or worker["written_event_count"]>worker["attempted_event_count"] or idx.get("complete") is not False or
        idx.get("written_events")!=worker.get("written_event_count")):
        raise Pending("failure_teardown:intentional_incomplete_trace_not_proven")
    if fault=="trace_cap":
        if worker.get("attempted_event_count")!=50000 or worker.get("written_event_count")>=50000 or "TRACE_STORAGE_CAP_EXCEEDED" not in idx.get("failure_reasons",[]):
            raise Pending("failure_teardown:trace_cap_fault_not_observed")
    elif worker.get("attempted_event_count")!=1000 or worker.get("written_event_count")!=1000:
        raise Pending("failure_teardown:collector_sink_fault_event_count_mismatch")
    late=row.get("late_receipt",{}); retention=row.get("retention_integrity",{}).get("audit",{})
    if (row.get("helper_receipt_settled") is not True or row.get("helper_receipt_incomplete") is not True or
        late.get("status")!="INCOMPLETE" or late.get("trace_complete") is not False or
        late.get("resources_complete") is not True or late.get("archive_complete") is not True or
        late.get("final_workspace_cleanup") is not False or late.get("retained_chunks_complete") is not True or
        type(late.get("retained_chunk_count")) is not int or late.get("retained_chunk_count")<1 or
        row.get("partial_workspace_retained") is not True or row.get("workspace_removed_after_receipt") is not False or
        retention.get("complete") is not True):
        raise Pending("failure_teardown:incomplete_receipt_or_retention_audit_missing")
    runner=read_bound_json(run.get("runner_receipt",{}))
    if runner.get("passed") is not True or runner.get("exit_code")!=0 or runner.get("drains_done") is not True:
        raise Pending("failure_teardown:runner_receipt_failed")
    rr=runner.get("result",{})
    if (rr.get("fault_case")!=fault or rr.get("failure_case")!=fault or rr.get("failure_type")!=expected_type or
        rr.get("fault_triggered") is not True or rr.get("complete") is not True or rr.get("error") is not None or
        rr.get("helper_teardown_complete") is not True or rr.get("worker_teardown_complete") is not True or
        rr.get("partial_evidence_retained") is not True or rr.get("fixture_sha256")!=FAULTFIX_FIXTURE_SHA256 or
        rr.get("source_freeze_sha256")!=pins["source_freeze_sha256"] or rr.get("build_manifest_sha256")!=pins["build_manifest_sha256"]):
        raise Pending("failure_teardown:runner_report_disagrees")
    runner_fixture=[x for x in rr.get("executed_fixture_inputs",[]) if isinstance(x,dict) and x.get("path")=="/qualification/pressure_fixture.py"]
    if len(runner_fixture)!=1 or runner_fixture[0].get("sha256")!=FAULTFIX_FIXTURE_SHA256:
        raise Pending("failure_teardown:runner_fixture_snapshot_mismatch")
    matrix=read_bound_json(run.get("matrix_receipt",{}))
    if matrix.get("status")!="SCENARIO_COMPLETE" or matrix.get("scenario_id")!="failure-"+fault or matrix.get("passed_count")!=1:
        raise Pending("failure_teardown:matrix_scenario_not_complete")
    fixture_path=bind(run.get("fixture_source",{}))
    if digest(fixture_path)!=FAULTFIX_FIXTURE_SHA256:
        raise Pending("failure_teardown:local_fixture_source_hash_mismatch")
    stdout_row=run.get("assessor_stdout",{}); stdout_path=bind(stdout_row)
    exit_doc=read_bound_json(run.get("assessor_exit",{})); terminal=read_bound_json(run.get("assessor_terminal",{}))
    assessment=read_json(stdout_row["path"]); build=read_json(BUILD_PATH)
    if bind(run.get("assessor_script",{})) is None: raise Pending("failure_teardown:assessor_script_missing")
    ab=assessment.get("fixture_build_bindings",{})
    if (assessment.get("status")!="PASSED_DIAGNOSTIC_ONLY" or
        assessment.get("qualification_state")!="DIAGNOSTIC_ONLY_NOT_QUALIFICATION" or
        assessment.get("error") is not None or assessment.get("failure_reasons")!=[] or
        assessment.get("main_admission") is not False or
        ab.get("source_freeze_sha256")!=pins["source_freeze_sha256"] or
        ab.get("build_manifest_sha256")!=pins["build_manifest_sha256"] or
        ab.get("fixture_sha256")!=FAULTFIX_FIXTURE_SHA256 or
        ab.get("helper_sha256")!=build.get("extension_sha256") or ab.get("launcher_sha256")!=build.get("launcher_sha256")):
        raise Pending("failure_teardown:independent_assessor_identity_or_diagnostic_result")
    outcomes=assessment.get("terminal_outcomes",{})
    if (outcomes.get("guest_exit_code")!=0 or outcomes.get("container_exit_code")!=0 or
        outcomes.get("runner_passed") is not True or outcomes.get("matrix_status")!="SCENARIO_COMPLETE"):
        raise Pending("failure_teardown:assessor_terminal_outcomes_mismatch")
    if (exit_doc.get("exit_code")!=0 or exit_doc.get("stdout_sha256")!=digest(stdout_path) or
        terminal.get("status")!="SUCCEEDED" or terminal.get("exit_code")!=0 or
        terminal.get("action_id")!=Path(run["assessor_terminal"]["path"]).parent.name):
        raise Pending("failure_teardown:assessor_action_receipt_or_output_digest_mismatch")
    argv=terminal.get("argv",[])
    if run["assessor_script"]["path"] not in argv or not any(str(a).endswith("assess_warm_run_faultfix_v1.py") for a in argv):
        raise Pending("failure_teardown:assessor_script_not_action_input")
    output_dir=Path(report_path).parents[3].as_posix()
    if output_dir not in argv:
        raise Pending("failure_teardown:assessor_did_not_assess_bound_run")
    return {"fault_case":fault,"failure_type":expected_type,"report_sha256":report_row["sha256"],
            "assessor_status":assessment["status"],"fixture_sha256":FAULTFIX_FIXTURE_SHA256}

def check_report(cat: str, reports: list[dict], pins: dict, entry: dict | None = None) -> None:
    """Validate known actual report semantics; unknown schemas remain pending."""
    docs = []
    for row in reports:
        bind(row)
        doc = read_json(row["path"])
        docs.append(doc)
        if doc.get("source_freeze_sha256") != pins["source_freeze_sha256"] or doc.get("build_manifest_sha256") != pins["build_manifest_sha256"]:
            # Some authoritative Q6 outputs use an identity map to bind these separately.
            if cat != "actual_bootstrap_full_trace":
                raise Pending(cat + ":report_identity_mismatch")
    if cat == "actual_bootstrap_full_trace":
        assessments = [d for d in docs if d.get("status") == "LOCAL_AL2023_Q6_FUNCTIONAL_CAPTURE_VERIFIED_NOT_ADMISSION"]
        if len(assessments) != 1:
            raise Pending(cat + ":assessment_missing_or_unexpected")
        d = assessments[0]
        if not all(d.get(k) is True for k in ("query_success", "correctness_success", "trace_complete", "archive_complete", "cleanup_success")):
            raise Pending(cat + ":functional_checks_incomplete")
        if d.get("main_campaign_admission") is not False:
            raise Pending(cat + ":admission_boundary_missing")
        maps = [x for x in docs if x.get("schema") == "q6-current-build-identity-map-v1"]
        if len(maps) != 1:
            raise Pending(cat + ":current_q6_identity_map_missing_or_stale")
        identity = maps[0].get("current_source_build_identity", {})
        q6 = maps[0].get("q6_current_build_identity", {})
        if identity.get("source_freeze_sha256") != pins["source_freeze_sha256"] or identity.get("build_manifest_sha256") != pins["build_manifest_sha256"] or maps[0].get("state") != "IDENTITY_MAP_ONLY_NOT_ADMISSION":
            raise Pending(cat + ":current_q6_identity_map_missing_or_stale")
        rows = q6.get("q6_binary_rows", [])
        if len(rows) != 3:
            raise Pending(cat + ":q6_binary_identity_rows_incomplete")
        for row in rows:
            for path_key, hash_key in (("current_artifact_path", "current_manifest_sha256"), ("q6_bundle_path", "q6_bundle_observed_sha256"), ("q6_fixture_path", "q6_fixture_observed_sha256")):
                path = safe_file(row[path_key])
                if digest(path) != row[hash_key] or path.stat().st_size != row["bytes"]:
                    raise Pending(cat + ":q6_binary_identity_mismatch:" + path_key)
            if not all(row.get(k) is True for k in ("current_matches_manifest", "q6_bundle_matches_current", "q6_fixture_matches_current", "q6_selected_manifest_matches_observed")):
                raise Pending(cat + ":q6_binary_rows_not_identical")
        archive = maps[0].get("trace_archive_evidence", {})
        archive_path = safe_file(archive.get("archive_path", ""))
        proof_path = safe_file(archive.get("s3_proof_path", ""))
        receipt_path = safe_file(archive.get("archive_receipt_path", ""))
        proof = read_json(str(proof_path.relative_to(ROOT)))
        receipt = read_json(str(receipt_path.relative_to(ROOT)))
        if digest(archive_path) != archive.get("archive_sha256") or archive_path.stat().st_size != archive.get("archive_bytes"):
            raise Pending(cat + ":q6_archive_local_identity_mismatch")
        if digest(proof_path) != archive.get("s3_proof_sha256") or proof.get("sha256") != archive.get("archive_sha256") or proof.get("bytes") != archive.get("archive_bytes") or proof.get("checksum_type") != "FULL_OBJECT":
            raise Pending(cat + ":q6_archive_remote_proof_mismatch")
        if digest(receipt_path) != archive.get("archive_receipt_sha256") or receipt.get("archive_sha256") != archive.get("archive_sha256") or receipt.get("archive_bytes") != archive.get("archive_bytes"):
            raise Pending(cat + ":q6_archive_receipt_mismatch")
    elif cat in ("warm_trace_on", "warm_trace_off"):
        if len(docs) != 1:
            raise Pending(cat + ":one_report_required")
        d = docs[0]; mode = "on" if cat == "warm_trace_on" else "off"
        if d.get("qualification_state") != "DIAGNOSTIC_ONLY_NOT_QUALIFICATION" or d.get("requested_rounds") != 20 or d.get("trace_mode") != mode or d.get("complete") is not True or d.get("error") is not None:
            raise Pending(cat + ":warm_report_semantics")
        rounds = d.get("sequential_rounds")
        if not isinstance(rounds, list) or len(rounds) != 20:
            raise Pending(cat + ":requires_twenty_round_rows")
        worker_ids=[]; helper_ids=[]
        for r in rounds:
            worker=r.get("worker_before_runtime_done",{})
            overlap=r.get("simultaneous_pressure_overlap",{})
            helper=overlap.get("helper_target_identity",{})
            wid=(worker.get("worker_pid"),worker.get("worker_start_ticks"))
            hid=(helper.get("host_pid"),helper.get("start_ticks"))
            if (not all(isinstance(v,int) and not isinstance(v,bool) for v in (*wid,*hid)) or
                worker.get("status") != "complete" or overlap.get("verified") is not True or overlap.get("gate_observed") is not True or
                helper.get("exe") != "/opt/granular-telemetry/telemetry-extension" or
                r.get("helper_receipt_settled") is not True or r.get("helper_receipt_incomplete") is not False or
                r.get("workspace_removed_after_receipt") is not True):
                raise Pending(cat + ":round_process_or_settled_receipt_evidence")
            worker_ids.append(wid); helper_ids.append(hid)
            idx=r.get("trace_index_before_runtime_done",{})
            if mode == "off":
                if (worker.get("attempted_event_count") != 0 or idx.get("attempted_events") != 0 or
                    idx.get("written_events") != 0 or idx.get("enabled") is not False):
                    raise Pending(cat + ":zero_event_rounds_unproven")
            else:
                if worker.get("trace_mode") != "on" or worker.get("trace_complete") is not True or idx.get("enabled") is not True or idx.get("attempted_events") != 50000 or idx.get("written_events") != 50000:
                    raise Pending(cat + ":trace_on_round_not_complete")
        if len(set(worker_ids)) != 1 or len(set(helper_ids)) != 1:
            raise Pending(cat + ":warm_helper_or_worker_identity_changed")
    elif cat == "fresh_controls":
        if len(docs) != 4:
            raise Pending(cat + ":requires_four_control_reports")
        bindings = (entry or {}).get("run_bindings", [])
        if len(bindings) != 4:
            raise Pending(cat + ":requires_four_independently_bound_vm_executions")
        report_by_path = {row["path"]: doc for row, doc in zip(reports, docs)}
        treatments = {"on": [], "off": []}
        host_pids=[]; qmps=[]; inode_ids=[]; worker_ids=[]; helper_ids=[]
        for b in bindings:
            rel=b.get("report_path")
            d=report_by_path.get(rel)
            if d is None: raise Pending(cat + ":run_binding_report_not_in_category")
            runner=read_bound_json(b.get("runner_receipt",{}))
            prep=read_bound_json(b.get("preparation_receipt",{}))
            guard=read_bound_json(b.get("host_guard_receipt",{}))
            qmp_row=b.get("qmp_path_file",{})
            qmp_file=bind(qmp_row)
            qmp_text=qmp_file.read_text().strip()
            qcow_path=bind(b.get("private_qcow",{}))
            st=qcow_path.stat()
            if prep.get("scenario") not in ("on-fresh1","on-fresh2","off-fresh1","off-fresh2") or prep.get("parent_sha256") != "5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7" or prep.get("input_manifest_sha256") != "12d6c206f1206f8b7399ce7d4672373724e65013b3570acba6f6c79a43eae11d":
                raise Pending(cat + ":preparation_parent_or_scenario_mismatch")
            scenario=prep["scenario"]
            mode="on" if scenario.startswith("on-") else "off"
            if scenario not in rel or d.get("trace_mode") != mode or d.get("requested_rounds") != 1:
                raise Pending(cat + ":report_treatment_does_not_match_vm_recipe")
            if runner.get("passed") is not True or runner.get("exit_code") != 0 or runner.get("drains_done") is not True:
                raise Pending(cat + ":runner_receipt_not_successful")
            rr=runner.get("result",{})
            if rr.get("complete") is not True or rr.get("fresh_process") is not True or rr.get("source_freeze_sha256") != pins["source_freeze_sha256"] or rr.get("build_manifest_sha256") != pins["build_manifest_sha256"]:
                raise Pending(cat + ":runner_result_identity_or_completion")
            if guard.get("status") != "PROCESS_EXITED" or guard.get("process_reaped") is not True or not isinstance(guard.get("host_pid"),int) or guard.get("qmp_socket_path") != qmp_text:
                raise Pending(cat + ":host_guard_or_qmp_receipt_mismatch")
            if prep.get("status") != "PREPARED_NOT_LAUNCHED" or qmp_text != guard.get("qmp_socket_path"):
                raise Pending(cat + ":prepared_vm_or_qmp_identity_missing")
            host_pids.append(guard["host_pid"]); qmps.append(qmp_text); inode_ids.append((st.st_dev,st.st_ino))
            worker=d.get("worker_before_runtime_done",{})
            wpid=worker.get("worker_pid"); wticks=worker.get("worker_start_ticks")
            if not isinstance(wpid,int) or not isinstance(wticks,int) or worker.get("status") != "complete":
                raise Pending(cat + ":actual_worker_pid_start_ticks_missing")
            ov=d.get("simultaneous_pressure_overlap",{})
            rounds=ov.get("rounds",[])
            if ov.get("verified") is not True or len(rounds)!=1:
                raise Pending(cat + ":actual_overlap_helper_identity_missing")
            helper=rounds[0].get("helper_target_identity",{})
            hpid=helper.get("host_pid"); hticks=helper.get("start_ticks")
            if not isinstance(hpid,int) or not isinstance(hticks,int) or helper.get("exe") != "/opt/granular-telemetry/telemetry-extension":
                raise Pending(cat + ":actual_helper_pid_start_ticks_missing")
            worker_ids.append((wpid,wticks)); helper_ids.append((hpid,hticks))
            treatments[mode].append((scenario,worker_ids[-1],helper_ids[-1]))
        if sorted(len(v) for v in treatments.values()) != [2,2]:
            raise Pending(cat + ":requires_two_fresh_controls_per_trace_treatment")
        if len(set(host_pids))!=4 or len(set(qmps))!=4 or len(set(inode_ids))!=4:
            raise Pending(cat + ":vm_host_qmp_or_private_disk_identity_not_distinct")
        for mode, runs in treatments.items():
            if len({r[0] for r in runs})!=2 or len({r[1] for r in runs})!=2 or len({r[2] for r in runs})!=2:
                raise Pending(cat + ":reused_process_identity_within_treatment")
    elif cat == "whole_memory_scope":
        accounting = [d for d in docs if d.get("classification") == "SOURCE_BOUND_FINITE_ALLOCATION_AND_PROCESS_ADDRESS_SPACE_ACCOUNTING_NOT_QUALIFICATION"]
        runs = [d for d in docs if d.get("helper_launcher_rlimit") and d.get("helper_allocator_snapshots")]
        if len(accounting) != 1 or len(runs) != 1:
            raise Pending(cat + ":source_accounting_and_current_run_report_required")
        d = accounting[0]; run = runs[0]
        env = d.get("allocation_envelope", {})
        if d.get("source_freeze_sha256") != pins["source_freeze_sha256"] or d.get("build_manifest_sha256") != pins["build_manifest_sha256"]:
            raise Pending(cat + ":accounting_identity_mismatch")
        if d.get("source_modified") is not False or d.get("reserve_accessed") is not False or env.get("accounted_bytes") != 56*1024**2 or env.get("unassigned_headroom_bytes") != 8*1024**2 or env.get("total_bytes") != 64*1024**2:
            raise Pending(cat + ":finite_accounting_scope_invalid")
        rlim = run.get("helper_launcher_rlimit", {})
        alloc = run.get("helper_allocator_snapshots", [])
        if rlim.get("effective_bytes") != 40*1024**2 or rlim.get("hard_bytes") != 40*1024**2 or not alloc or any(x.get("cap_bytes") != 31*1024**2 or x.get("denied_allocations") != 0 for x in alloc):
            raise Pending(cat + ":helper_whole_process_or_allocator_limits_unverified")
        if run.get("simultaneous_pressure_overlap", {}).get("verified") is not True:
            raise Pending(cat + ":concurrent_worker_helper_observation_missing")
    elif cat == "producer_wait":
        if len(docs) < 1:
            raise Pending(cat + ":wait_observation_missing")
        values = []
        def walk(v):
            if isinstance(v, dict):
                for k, x in v.items():
                    if k in ("max_observed_wait_ms", "producer_wait_max_ms", "observed_wait_ms") and isinstance(x, (int, float)) and not isinstance(x, bool): values.append(float(x))
                    if k in ("producer_max_wait_ns", "max_producer_wait_ns") and isinstance(x, (int, float)) and not isinstance(x, bool): values.append(float(x) / 1_000_000)
                    walk(x)
            elif isinstance(v, list):
                for x in v: walk(x)
        for d in docs: walk(d)
        summaries = [d.get("run007", {}) for d in docs if isinstance(d.get("run007"), dict)]
        for d in docs:
            for r in d.get("sequential_rounds", []) if isinstance(d.get("sequential_rounds"), list) else []:
                idx = r.get("trace_index_before_runtime_done", {}) if isinstance(r, dict) else {}
                if isinstance(idx.get("producer_max_wait_ns"), (int, float)) and not isinstance(idx.get("producer_max_wait_ns"), bool):
                    values.append(float(idx["producer_max_wait_ns"]) / 1_000_000)
        if summaries:
            values.append(float(summaries[0].get("producer_max_wait_observed_ns", 10**30)) / 1_000_000)
            if 100 not in summaries[0].get("producer_wait_configured_ms", []):
                raise Pending(cat + ":frozen_100ms_wait_configuration_missing")
        if not values or max(values) > 100:
            raise Pending(cat + ":measured_wait_not_found_or_over_100ms")
    elif cat == "failure_teardown":
        if len(docs) != 2:
            raise Pending(cat + ":requires_corrected_trace_cap_and_sink_failure_reports")
        bindings=(entry or {}).get("run_bindings",[])
        if len(bindings)!=2:
            raise Pending(cat + ":requires_independent_fault_assessment_bindings")
        outcomes=[validate_fault_run(row,b,pins) for row,b in zip(reports,bindings)]
        if {x["fault_case"] for x in outcomes}!={"trace_cap","collector_sink_failure"}:
            raise Pending(cat + ":fault_cases_incomplete")
    elif cat == "archive_identity":
        if len(docs) != 1:
            raise Pending(cat + ":archive_closure_manifest_required")
        d = docs[0]
        if d.get("source_freeze_sha256") != pins["source_freeze_sha256"] or d.get("build_manifest_sha256") != pins["build_manifest_sha256"]:
            raise Pending(cat + ":archive_identity_mismatch")
        members = d.get("members")
        if not isinstance(members, list) or not members:
            raise Pending(cat + ":closure_members_missing")
        for m in members:
            bind(m)
            if m.get("kind") == "raw_archive":
                if not m.get("restoration_key") or not isinstance(m.get("remote_proof"), dict):
                    raise Pending(cat + ":raw_archive_remote_proof_or_restore_identity_missing")
                proof_row = m["remote_proof"]
                proof_path = safe_file(proof_row.get("path", ""))
                if digest(proof_path) != proof_row.get("sha256") or proof_path.stat().st_size != proof_row.get("bytes"):
                    raise Pending(cat + ":raw_archive_proof_file_hash_mismatch")
                proof_doc = read_json(str(proof_path.relative_to(ROOT)))
                matches = []
                def scan(v):
                    if isinstance(v, dict):
                        if (v.get("sha256") == m.get("sha256") and v.get("bytes") == m.get("bytes") and
                            v.get("checksum_type") == "FULL_OBJECT" and v.get("full_get_sha256_verified") is True and
                            v.get("key") == m.get("restoration_key")):
                            matches.append(v)
                        for x in v.values(): scan(x)
                    elif isinstance(v, list):
                        for x in v: scan(x)
                scan(proof_doc)
                if len(matches) != 1:
                    raise Pending(cat + ":raw_archive_full_get_proof_does_not_match_exact_member")
    else:
        raise Pending("unknown_category:" + cat)

def validate(manifest: dict, *, fixture_mode: bool = False) -> dict:
    problems=[]; checked={}
    try:
        pins=check_identity(manifest)
    except Pending as e:
        pins={}; problems.append(str(e))
    categories=manifest.get("categories", {})
    if not isinstance(categories, dict): categories={}; problems.append("categories_not_object")
    for cat in LOCAL_CATEGORIES:
        entry=categories.get(cat)
        if not isinstance(entry, dict):
            problems.append("missing_category:"+cat); continue
        rows=entry.get("reports")
        if not isinstance(rows, list) or not rows:
            problems.append("missing_reports:"+cat); continue
        try:
            check_report(cat, rows, pins, entry)
            checked[cat]="SEMANTICS_AND_HASHES_CHECKED"
        except Pending as e:
            problems.append(str(e))
    # Require the archive closure inventory to include all checked evidence
    # reports and current source/build/package/layer identities byte-for-byte.
    archive_entry=categories.get("archive_identity", {})
    archive_rows=archive_entry.get("reports", []) if isinstance(archive_entry, dict) else []
    if archive_rows and isinstance(archive_rows[0], dict):
        try:
            closure=read_json(archive_rows[0]["path"])
            members=closure.get("members", [])
            by_path={m.get("path"):m for m in members if isinstance(m,dict)}
            required=[FREEZE_PATH, BUILD_PATH]
            if pins:
                build=json.loads(safe_file(BUILD_PATH).read_text())
                required.extend((build["worker_package_path"],build["telemetry_layer_path"]))
            for cat in LOCAL_CATEGORIES:
                entry=categories.get(cat,{})
                for row in entry.get("reports",[]) if isinstance(entry,dict) else []:
                    if isinstance(row,dict): required.append(row.get("path"))
            for rel in required:
                if not rel or rel not in by_path:
                    raise Pending("archive_closure_omits_evidence:" + str(rel))
                m=by_path[rel]; actual=safe_file(rel)
                if m.get("sha256") != digest(actual) or m.get("bytes") != actual.stat().st_size:
                    raise Pending("archive_closure_member_mismatch:" + str(rel))
        except (Pending, KeyError, TypeError, ValueError) as e:
            problems.append(str(e))
            checked.pop("archive_identity",None)
    # Archive closure additionally requires every referenced source/output to
    # appear as a byte/hash binding in the explicit inventory, including raw files.
    if len(checked)==len(LOCAL_CATEGORIES):
        result="FIXTURE_VALIDATION_ONLY" if fixture_mode else "READY_FOR_INDEPENDENT_REVIEW_NOT_ISSUED"
    else:
        result="PENDING_EVIDENCE_OR_VALIDATION"
    return {"schema_version":1,"candidate_status":result,"canonical_receipt_written":False,
            "local_categories_required":list(LOCAL_CATEGORIES),"categories_checked":checked,
            "pending_reasons":problems,"identity":pins,
            "cloud_admission_separate":True,"main_campaign_admitted":False}

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("manifest", type=Path)
    ap.add_argument("--fixture-mode", action="store_true", help="Never yield review-ready status; tests only.")
    ap.add_argument("--output", type=Path)
    args=ap.parse_args()
    try:
        mf=safe_file(str(args.manifest))
        manifest=read_json(str(mf.relative_to(ROOT)))
        if manifest.get("schema") != "current-local-candidate-input-v1": raise Pending("candidate_schema_mismatch")
        result=validate(manifest,fixture_mode=args.fixture_mode)
    except (Pending, ValueError, OSError, UnicodeError) as e:
        result={"schema_version":1,"candidate_status":"PENDING_EVIDENCE_OR_VALIDATION","canonical_receipt_written":False,"pending_reasons":[str(e)],"main_campaign_admitted":False,"cloud_admission_separate":True}
    payload=json.dumps(result,sort_keys=True,indent=2)+"\n"
    if args.output:
        base=NS.resolve(strict=True)
        raw=args.output
        if raw.is_absolute():
            try: rel=raw.relative_to(NS)
            except ValueError: raise SystemExit("output must remain in candidate namespace")
        else:
            rel=raw
        if any(part in ("", ".", "..") or part.casefold() in ("reserve","sealed-reserve","sealed_reserve") for part in rel.parts):
            raise SystemExit("noncanonical or reserved output path")
        out=base
        for part in rel.parts:
            out=out/part
            if out.exists() or out.is_symlink():
                st=out.lstat()
                if stat.S_ISLNK(st.st_mode): raise SystemExit("symlink output path forbidden")
        if out.exists():
            st=out.stat()
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1: raise SystemExit("unsafe output target")
        out.write_text(payload)
    else: print(payload,end="")
    if result["candidate_status"]=="PENDING_EVIDENCE_OR_VALIDATION": raise SystemExit(2)
if __name__=="__main__": main()
