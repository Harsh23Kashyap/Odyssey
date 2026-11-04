#!/usr/bin/env python3
"""Validate a source-bound local qualification evidence candidate; never issue PASS.

Input is a review inventory, not a gate. Each local category maps to one or more
role -> {path, sha256, bytes} bindings. Semantic checks read the bound JSON files
from disk. All evidence paths must stay inside CAPTURE and be regular files.
"""
from __future__ import annotations
import argparse, gzip, hashlib, json, os, stat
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


DEVICE_REBIND_ROW_FIELDS = ("path", "bytes", "sha256", "inode", "mode", "mtime_ns", "ctime_ns", "nlink", "kind")

def verify_device_rebind_rows(old_rows: list[dict], new_rows: list[dict], *, old_device: int, new_device: int, expected_count: int, expected_bytes: int) -> dict:
    """Require identical exact row sets except the approved st_dev transition."""
    if type(old_device) is not int or type(new_device) is not int or old_device == new_device:
        raise Pending("device_rebind:invalid_device_transition")
    if not isinstance(old_rows, list) or not isinstance(new_rows, list) or len(old_rows) != expected_count or len(new_rows) != expected_count:
        raise Pending("device_rebind:row_count_mismatch")
    def index(rows, expected_dev):
        out = {}
        for row in rows:
            if not isinstance(row, dict):
                raise Pending("device_rebind:malformed_row")
            path = row.get("path")
            if not isinstance(path, str) or not path or path in out:
                raise Pending("device_rebind:duplicate_or_missing_path")
            if type(row.get("dev")) is not int or row["dev"] != expected_dev:
                raise Pending("device_rebind:unexpected_row_device:" + path)
            required = {"path", "bytes", "sha256", "dev"}
            if not required.issubset(row):
                raise Pending("device_rebind:row_identity_fields_missing:" + path)
            if type(row.get("bytes")) is not int or row["bytes"] < 0 or not isinstance(row.get("sha256"), str) or len(row["sha256"]) != 64:
                raise Pending("device_rebind:invalid_content_identity:" + path)
            for field in ("inode", "mode", "mtime_ns", "ctime_ns", "nlink"):
                if field in row and type(row[field]) is not int:
                    raise Pending("device_rebind:invalid_stat_identity:" + path)
            if row.get("nlink", 1) != 1:
                raise Pending("device_rebind:hardlink_forbidden:" + path)
            out[path] = row
        return out
    old = index(old_rows, old_device); new = index(new_rows, new_device)
    if set(old) != set(new):
        raise Pending("device_rebind:path_set_changed")
    total = 0
    for path in sorted(old):
        before, after = old[path], new[path]
        if set(before) != set(after) or {k:v for k,v in before.items() if k != "dev"} != {k:v for k,v in after.items() if k != "dev"}:
            raise Pending("device_rebind:non_device_row_change:" + path)
        total += before["bytes"]
    if total != expected_bytes:
        raise Pending("device_rebind:source_bytes_mismatch")
    return {"row_count": len(old), "source_bytes": total, "old_device": old_device, "new_device": new_device, "only_changed_field": "dev"}

def verify_device_rebind_root(old_root: dict, new_root: dict, *, old_device: int, new_device: int) -> None:
    if not isinstance(old_root, dict) or not isinstance(new_root, dict) or old_root.get("dev") != old_device or new_root.get("dev") != new_device:
        raise Pending("device_rebind:root_device_mismatch")
    if set(old_root) != set(new_root) or {k:v for k,v in old_root.items() if k != "dev"} != {k:v for k,v in new_root.items() if k != "dev"}:
        raise Pending("device_rebind:root_identity_changed_beyond_device")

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
    freeze_component = freeze_sha
    expected_binaries = {
        "bootstrap": (f"evidence/build/artifacts/{freeze_component}/lambda/bootstrap/bootstrap", build.get("bootstrap_sha256")),
        "telemetry_extension": (f"evidence/build/artifacts/{freeze_component}/lambda/telemetry-extension/bootstrap", build.get("extension_sha256")),
        "telemetry_limit_launcher": (f"evidence/build/artifacts/{freeze_component}/telemetry-limit-launcher", build.get("launcher_sha256")),
    }
    for role, (rel, expected_hash) in expected_binaries.items():
        artifact = safe_file(rel)
        if not isinstance(expected_hash, str) or digest(artifact) != expected_hash:
            raise Pending("current_build_binary_hash_mismatch:" + role)
    return {**expected, "remote_trace_memory_identity": IDENTITY,
            "binary_roles": {k: {"path": v[0], "sha256": v[1]} for k,v in expected_binaries.items()}}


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

def validate_stream_archive_documents(manifest: dict, proof: dict, review: dict, *,
                                      manifest_file_sha256: str, proof_sha256: str,
                                      review_sha256: str, expected_bucket: str,
                                      expected_key: str) -> list[dict]:
    """Validate an S3-primary compressed archive and its exact source inventory.

    FULL_GET proves the exact compressed object SHA; it is not a native S3
    FULL_OBJECT checksum claim. Legacy inventories bind their full file list by
    manifest_file_sha256. New selected shards may also carry member rows in the
    remote proof, which are compared directly.
    """
    rows=manifest.get("files",manifest.get("rows"))
    if not isinstance(rows,list) or not rows:
        raise Pending("archive_identity:source_inventory_rows_missing")
    if type(manifest.get("file_count",manifest.get("row_count"))) is not int or manifest.get("file_count",manifest.get("row_count"))!=len(rows):
        raise Pending("archive_identity:source_inventory_count_mismatch")
    total=0; normalized=[]; seen=set()
    for row in rows:
        if not isinstance(row,dict): raise Pending("archive_identity:malformed_source_inventory_row")
        rel=row.get("path"); size=row.get("bytes"); sha=row.get("sha256")
        if not isinstance(rel,str) or not rel or PurePosixPath(rel).is_absolute() or any(x in ("", ".", "..") for x in PurePosixPath(rel).parts):
            raise Pending("archive_identity:unsafe_source_inventory_member")
        if rel in seen or type(size) is not int or size<0 or not isinstance(sha,str) or len(sha)!=64:
            raise Pending("archive_identity:duplicate_or_invalid_source_inventory_member")
        seen.add(rel); total+=size; normalized.append({"path":rel,"bytes":size,"sha256":sha})
    if manifest.get("source_bytes",manifest.get("raw_bytes"))!=total:
        raise Pending("archive_identity:source_inventory_bytes_mismatch")
    selected=isinstance(proof.get("proof_metadata"),dict) and proof.get("proof_metadata",{}).get("namespace")=="selected-shard-archive-v2"
    legacy=proof.get("status")=="REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED" and not selected
    if proof.get("status")!="REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED":
        raise Pending("archive_identity:compressed_full_get_proof_incomplete")
    if proof.get("range")!="FULL_GET" or proof.get("single_full_get") is not True:
        raise Pending("archive_identity:compressed_full_get_proof_incomplete")
    if (proof.get("bucket")!=expected_bucket or proof.get("key")!=expected_key or
        proof.get("expected_destination_bucket",expected_bucket)!=expected_bucket or
        proof.get("expected_destination_key",expected_key)!=expected_key):
        raise Pending("archive_identity:archive_key_or_bucket_mismatch")
    metadata=proof.get("proof_metadata",{}) if selected else {}
    if selected:
        if (metadata.get("shard_manifest_sha256")!=manifest_file_sha256 or
            metadata.get("manifest_file_sha256")!=proof.get("manifest_file_sha256") or
            metadata.get("manifest_sha256")!=proof.get("manifest_sha256") or
            metadata.get("rows_sha256")!=manifest.get("rows_sha256") or
            metadata.get("file_count")!=len(rows) or metadata.get("source_bytes")!=total):
            raise Pending("archive_identity:selected_shard_manifest_binding_mismatch")
        archive_dir=ROOT/"evidence/qualification/selected-shard-archive-v2"
        selected_codes={
            "writer_sha256":digest(archive_dir/"preserve_shard.py"),
            "validator_sha256":digest(archive_dir/"shard_manifest.py"),
            "archive_core_sha256":digest(archive_dir/"archive_core_shard.py"),
            "campaign_lock_sha256":digest(ROOT/"python/actions.py"),
        }
        if (metadata.get("base_archive_core_sha256")!="76bc393495a24ff64cbeadf1d9977de4508672be316937d47d82dd2854cefa6f" or
            any(metadata.get(k)!=v for k,v in selected_codes.items()) or
            any(review.get(k)!=v for k,v in selected_codes.items()) or
            review.get("base_archive_core_sha256")!=metadata.get("base_archive_core_sha256")):
            raise Pending("archive_identity:selected_shard_code_provenance_mismatch")
    elif (proof.get("manifest_file_sha256")!=manifest_file_sha256 or
          proof.get("inventory_sha256")!=manifest_file_sha256):
        raise Pending("archive_identity:manifest_file_sha_mismatch")
    if (proof.get("file_count",proof.get("member_count"))!=len(rows) or
        proof.get("source_bytes")!=total):
        raise Pending("archive_identity:remote_member_count_or_bytes_mismatch")
    if legacy:
        if (not isinstance(proof.get("manifest_sha256"),str) or len(proof["manifest_sha256"])!=64 or
            review.get("manifest_sha256")!=proof.get("manifest_sha256") or
            proof.get("root_review_sha256")!=review_sha256):
            raise Pending("archive_identity:root_review_or_canonical_manifest_mismatch")
    else:
        review_pairs=(
            ("namespace","namespace"),("manifest_file_sha256","manifest_file_sha256"),
            ("manifest_sha256","manifest_sha256"),("global_manifest_path","global_manifest_path"),
            ("global_manifest_file_sha256","global_manifest_file_sha256"),
            ("global_manifest_sha256","global_manifest_sha256"),
            ("global_manifest_canonical_sha256","global_manifest_canonical_sha256"),
            ("source_root","source_root"),("source_identity_sha256","source_identity_sha256"),
            ("source_freeze_sha256","source_freeze_sha256"),("build_manifest_sha256","build_manifest_sha256"),
            ("artifacts_sha256","artifacts_sha256"),("artifacts_count","artifacts_count"),
            ("source_mappings_sha256","source_mappings_sha256"),("source_mapping_count","source_mapping_count"),
            ("shard_id","shard_id"),("shard_index","shard_index"),
            ("shard_manifest_sha256","shard_manifest_sha256"),("shard_manifest_bytes","shard_manifest_bytes"),
            ("rows_sha256","rows_sha256"),("file_count","file_count"),("source_bytes","source_bytes"),
            ("archive_core_sha256","archive_core_sha256"),("base_archive_core_sha256","base_archive_core_sha256"),
            ("campaign_lock_sha256","campaign_lock_sha256"),("validator_sha256","validator_sha256"),
            ("writer_sha256","writer_sha256"),("destination_bucket","destination_bucket"),
            ("destination_key","destination_key"),
            ("device_transition_receipt_path","device_transition_receipt_path"),
            ("device_transition_receipt_sha256","device_transition_receipt_sha256"),
            ("root_rederivation_review_sha256","root_rederivation_review_sha256"),
            ("device_transition_review_path","device_transition_review_path"),
            ("device_transition_review_sha256","device_transition_review_sha256"),
            ("control_index_path","control_index_path"),("control_index_sha256","control_index_sha256"),
            ("control_part_id","control_part_id"),("control_review_index_path","control_review_index_path"),
        )
        if (review.get("status")!="ROOT_APPROVED_SELECTED_SHARD_ARCHIVE_V2" or
            any(review.get(a)!=metadata.get(b) for a,b in review_pairs) or
            proof.get("manifest_file_sha256")!=metadata.get("manifest_file_sha256") or
            proof.get("manifest_sha256")!=metadata.get("manifest_sha256") or
            proof.get("root_review_sha256")!=review_sha256 or
            proof.get("expected_destination_bucket",proof.get("bucket"))!=expected_bucket or
            proof.get("expected_destination_key",proof.get("key"))!=expected_key or
            metadata.get("destination_bucket")!=expected_bucket or metadata.get("destination_key")!=expected_key):
            raise Pending("archive_identity:selected_shard_review_binding_mismatch")
    if not isinstance(expected_bucket,str) or not expected_bucket or not isinstance(expected_key,str) or not expected_key:
        raise Pending("archive_identity:expected_remote_identity_missing")
    archive_bytes=proof.get("bytes",proof.get("compressed_bytes"))
    archive_sha=proof.get("sha256",proof.get("compressed_sha256"))
    if (type(archive_bytes) is not int or archive_bytes<=0 or
        not isinstance(archive_sha,str) or len(archive_sha)!=64 or
        not isinstance(proof.get("etag"),str) or not proof["etag"] or
        not isinstance(proof.get("request_id",proof.get("full_get_request_id")),str) or
        not proof.get("request_id",proof.get("full_get_request_id"))):
        raise Pending("archive_identity:compressed_object_identity_incomplete")
    if selected and proof.get("members") is None:
        raise Pending("archive_identity:selected_shard_remote_members_missing")
    if proof.get("members") is not None:
        remote=proof.get("members")
        if not isinstance(remote,list) or proof.get("member_count")!=len(remote):
            raise Pending("archive_identity:remote_member_list_incomplete")
        canon=[]
        for x in remote:
            if not isinstance(x,dict): raise Pending("archive_identity:malformed_remote_member")
            canon.append({"path":x.get("path"),"bytes":x.get("bytes"),"sha256":x.get("sha256")})
        if sorted(canon,key=lambda x:x["path"] or "")!=sorted(normalized,key=lambda x:x["path"]):
            raise Pending("archive_identity:remote_member_list_does_not_match_inventory")
        if proof.get("member_rows_sha256") is not None:
            raw=json.dumps(sorted(canon,key=lambda x:x["path"]),sort_keys=True,separators=(",",":")).encode()
            if hashlib.sha256(raw).hexdigest()!=proof["member_rows_sha256"]:
                raise Pending("archive_identity:remote_member_rows_sha_mismatch")
    elif proof.get("manifest_file_sha256")!=manifest_file_sha256:
        raise Pending("archive_identity:remote_members_not_bound_by_manifest")
    return normalized

def check_stream_archive_descriptor(entry: dict) -> tuple[str,list[dict]]:
    manifest_row=entry.get("source_inventory",{}); proof_row=entry.get("remote_proof",{}); review_row=entry.get("root_review",{})
    manifest_path=bind(manifest_row); proof_path=bind(proof_row); review_path=bind(review_row)
    manifest=read_json(manifest_row["path"]); proof=read_json(proof_row["path"]); review=read_json(review_row["path"])
    rows=validate_stream_archive_documents(manifest,proof,review,
        manifest_file_sha256=manifest_row["sha256"],proof_sha256=proof_row["sha256"],
        review_sha256=review_row["sha256"],expected_bucket=entry.get("expected_bucket"),
        expected_key=entry.get("expected_key"))
    source_rel=manifest.get("source_rel",entry.get("source_rel"))
    if not isinstance(source_rel,str) or PurePosixPath(source_rel).is_absolute() or any(x in ("..",) for x in PurePosixPath(source_rel).parts):
        raise Pending("archive_identity:unsafe_source_root")
    missing=[]
    restore=entry.get("restore_map"); offload=entry.get("offload_receipt"); offload_intent=entry.get("offload_intent"); offload_review=entry.get("offload_review")
    restored_members={}
    if restore or offload or offload_intent or offload_review:
        if not all((restore,offload,offload_intent,offload_review)):
            raise Pending("archive_identity:partial_offload_restore_binding")
        restore_doc=read_bound_json(restore); done=read_bound_json(offload); intent=read_bound_json(offload_intent); reclaim_review=read_bound_json(offload_review)
        if (restore_doc.get("archive_bucket")!=proof.get("bucket") or restore_doc.get("archive_key")!=proof.get("key") or
            restore_doc.get("archive_sha256")!=proof.get("sha256") or restore_doc.get("inventory_sha256")!=proof.get("inventory_sha256") or
            done.get("archive_bucket")!=proof.get("bucket") or done.get("archive_key")!=proof.get("key") or
            done.get("archive_sha256")!=proof.get("sha256") or done.get("inventory_sha256")!=proof.get("inventory_sha256") or
            done.get("remote_proof_sha256")!=proof_row["sha256"] or done.get("status") not in ("EXACT_REVIEWED_WARM_CACHE_MEMBERS_RECLAIMED","EXACT_REVIEWED_CACHE_MEMBERS_RECLAIMED") or
            intent.get("reclaim_review_sha256")!=offload_review["sha256"] or reclaim_review.get("status") not in ("ROOT_APPROVED_EXACT_WARM_BODY_RECLAIM","ROOT_APPROVED_EXACT_CACHE_RECLAIM")):
            raise Pending("archive_identity:offload_receipt_restore_map_archive_mismatch")
        selected=intent.get("selected_members",[]); mapped=restore_doc.get("members",[])
        if not isinstance(selected,list) or not isinstance(mapped,list): raise Pending("archive_identity:offload_member_maps_missing")
        selected_map={(x.get("path"),x.get("bytes"),x.get("sha256")):x for x in selected if isinstance(x,dict)}
        restored_members={(x.get("path"),x.get("bytes"),x.get("sha256")):x for x in mapped if isinstance(x,dict)}
        if type(done.get("removed_file_count")) is not int or done["removed_file_count"]!=len(selected) or type(done.get("removed_logical_bytes")) is not int or done["removed_logical_bytes"]!=sum(x["bytes"] for x in selected):
            raise Pending("archive_identity:offload_done_totals_mismatch")
    for row in rows:
        rel=(PurePosixPath(source_rel)/row["path"]).as_posix()
        try:
            path=safe_file(rel)
            if path.stat().st_size!=row["bytes"] or digest(path)!=row["sha256"]:
                raise Pending("archive_identity:local_source_member_mismatch:"+rel)
        except Pending as exc:
            if not str(exc).startswith("missing_or_unsafe:"):
                raise
            key=(row["path"],row["bytes"],row["sha256"])
            if key not in restored_members or key not in selected_map:
                raise Pending("archive_identity:source_member_missing_without_exact_restore:"+rel)
            missing.append(row)
    return proof["key"], missing

SOURCE_BUILD_GLOBAL_PATH = "evidence/qualification/filesystem-device-rebind-v1/selected-source-build-manifest-v3/manifest.json"
CONTROL_MANIFEST_V2_PATH = "evidence/qualification/filesystem-device-rebind-v1/control-closure-v4/index.json"
ARCHIVE_PLAN_PATH = "evidence/qualification/filesystem-device-rebind-v1/raw-archive-execution-plan-v1.json"
REQUIRED_RAW_ARCHIVE_IDS = {
    "q6-actual-bootstrap-run003", "on-warm20-run007",
    "off-warm20-run001", "on-fresh1-run001", "on-fresh2-run001",
    "off-fresh1-run001", "off-fresh2-run001", "failed-tracecap-run001",
    "tracecap-run002", "collector-sink-run001",
}
Q6_PROOF_PATH = "evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-output/s3-preservation-proof.json"
DEVICE_TRANSITION_PATH = "evidence/qualification/filesystem-device-rebind-v1/device-transition-receipt-v1.json"
DEVICE_TRANSITION_SHA256 = "1a23fc11ecb1a606483e23e7494c7f73ac60a76f8c69dc8c73d0d946a2c4ec93"
DEVICE_REDERIVATION_REVIEW_PATH = "evidence/qualification/filesystem-device-rebind-v1/root-rederivation-review-v1.json"
DEVICE_REDERIVATION_REVIEW_SHA256 = "6e1476cedf2ccc442a3d673fea9813846ab5b10faa80db5af8d469498391ac81"
DEVICE_GENERATED_REVIEW_PATH = "evidence/qualification/filesystem-device-rebind-v1/root-generated-transition-review-v1.json"
DEVICE_GENERATED_REVIEW_SHA256 = "5ba43a8f7523e1d2b762aba0bd4b565850abd3b39e3e9e3ed725fc906b8afef0"
DEVICE_OLD_DEV = 16777231
DEVICE_NEW_DEV = 16777234
DEVICE_NEW_GLOBAL_SHA256 = "23c9602f9eaaba93b33e8f5b2186acba50234de6ca045e3e5ed75f30da5df961"
DEVICE_NEW_GLOBAL_CONTENT_SHA256 = "574888babb81a8a5f62a38ed13efb9648a0a59225361333c6b6f1c3232622d6a"
DEVICE_OLD_GLOBAL_PATH = "evidence/qualification/repaired-instrument-linux-admission-v1/source-build-archive-closure-v1/selected-source-build-manifest-v2/manifest.json"
DEVICE_OLD_GLOBAL_SHA256 = "81312af0e1125bbed24a68fa46eb2a84f6d36ca57dd47e6a763e43dee82fe056"
DEVICE_OLD_CONTROL_PATH = "evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/control-closure-v1/manifest-v3.json"
DEVICE_OLD_CONTROL_SHA256 = "5403f93d439b8fdb7cd08b300c2b9b2accd9e55003e90396ca83911e77d3daab"
DEVICE_OLD_PLAN_SHA256 = "db82a1aa332b173c58dbf3608fe56477c915ce0f3c8f5d7141d4467baf662796"
DEVICE_PARENT_MAP_PATH = "evidence/qualification/filesystem-device-rebind-v1/parent-restore-map-v2.json"
DEVICE_PARENT_MAP_SHA256 = "a74069050af642095dd372be72d315ca4460588b6758d35dcbefcb62d97cc680"
DEVICE_RAW_PLAN_SHA256 = "7b05c83f87fd2418cdc87431158391bbfd354a112e20e64d8519217f915a5467"
Q6_ARCHIVE_PATH = "evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-output/al2023-full-bootstrap-5e2da099-79d2-48f7-9386-a2014a6ca93e.tar.gz"
Q6_RECEIPT_PATH = "evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-output/al2023-full-bootstrap-5e2da099-79d2-48f7-9386-a2014a6ca93e.receipt.json"
ON_WARM_PROOF_PATH = "evidence/qualification/warm-output-preservation-template-v1/runs/on-warm20-run007/53038f75ef974044a20d6557db166305/remote-proof.json"
ON_WARM_INTENT_PATH = "evidence/qualification/warm-output-preservation-template-v1/intents/on-warm20-run007/e1b185e8c8aa45b58d4bb581ff4b34fe/manifest.json"
ON_WARM_REVIEW_PATH = "evidence/qualification/warm-output-preservation-template-v1/intents/on-warm20-run007/e1b185e8c8aa45b58d4bb581ff4b34fe/root-review.json"

def _canonical_digest(value: dict, omit: str | None = None) -> str:
    data=dict(value)
    if omit is not None: data.pop(omit,None)
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode("utf-8")).hexdigest()

OLD_PLAN_PATH = "evidence/qualification/archive-resume-after-local-qualification-v1/plan-v2.json"
RAW_DRAFT_ROOT = "evidence/qualification/filesystem-device-rebind-v1/raw-input-drafts"
ROOT_REBIND_ACTION_ID = "53be9bf6b8104dd9bcb0d501d3c1f444"
ROOT_PARENT_VERIFY_ACTION_ID = "f51a74bf9292457893e618b0ac7b9717"

def _require_row_hash(root_review: dict, path: str, sha: str, label: str) -> None:
    obj = root_review.get(label)
    if not isinstance(obj, dict) or obj.get("path") != path or obj.get("sha256") != sha:
        raise Pending("device_rebind:root_review_binding_mismatch:" + label)

def _verify_device_transition() -> dict:
    if digest(safe_file(DEVICE_TRANSITION_PATH)) != DEVICE_TRANSITION_SHA256:
        raise Pending("device_rebind:transition_receipt_sha_mismatch")
    if digest(safe_file(DEVICE_REDERIVATION_REVIEW_PATH)) != DEVICE_REDERIVATION_REVIEW_SHA256:
        raise Pending("device_rebind:root_rederivation_review_sha_mismatch")
    if digest(safe_file(DEVICE_GENERATED_REVIEW_PATH)) != DEVICE_GENERATED_REVIEW_SHA256:
        raise Pending("device_rebind:generated_root_review_sha_mismatch")
    receipt = read_json(DEVICE_TRANSITION_PATH)
    authority = read_json(DEVICE_REDERIVATION_REVIEW_PATH)
    approval = read_json(DEVICE_GENERATED_REVIEW_PATH)
    if receipt.get("schema") != "filesystem-device-transition-receipt-v1" or receipt.get("status") != "DRAFT_DEVICE_REBIND_REQUIRES_ROOT_REVIEW":
        raise Pending("device_rebind:transition_receipt_state_mismatch")
    if authority.get("schema") != "filesystem-device-transition-review-v1" or authority.get("status") != "ROOT_APPROVED_CONTENT_VERIFIED_DEVICE_REDERIVATION":
        raise Pending("device_rebind:derivation_authority_state_mismatch")
    if approval.get("schema") != "root-generated-device-transition-review-v1" or approval.get("status") != "ROOT_APPROVED_DEVICE_TRANSITION_IDENTITY_EVIDENCE_ONLY":
        raise Pending("device_rebind:generated_identity_review_state_mismatch")
    if any(doc.get(flag) is not False for doc in (receipt, authority, approval) for flag in ("upload_authorized", "query_dispatch_authorized", "gate_update_authorized") if flag in doc):
        raise Pending("device_rebind:transition_authorizes_forbidden_action")
    if receipt.get("upload_authorized") is not False or authority.get("upload_authorized") is not False or approval.get("upload_authorized") is not False:
        raise Pending("device_rebind:upload_authorization_flag_invalid")
    old_root = receipt.get("old_root_identity"); new_root = receipt.get("new_root_identity")
    verify_device_rebind_root(old_root, new_root, old_device=DEVICE_OLD_DEV, new_device=DEVICE_NEW_DEV)
    if new_root != _current_device_root():
        raise Pending("device_rebind:current_root_identity_mismatch")
    if receipt.get("transition_scope") != {"only_changed_identity_field": "st_dev", "old_st_dev": DEVICE_OLD_DEV, "new_st_dev": DEVICE_NEW_DEV}:
        raise Pending("device_rebind:transition_scope_mismatch")
    if receipt.get("historical_volume_uuid_known") is not False or approval.get("historical_volume_uuid_continuity_claimed") is not False:
        raise Pending("device_rebind:historical_volume_identity_overclaimed")
    volume = receipt.get("current_volume", {})
    if (volume.get("volume_uuid") != "3F5FE3D4-1216-4130-83F0-A591EC2279AA" or
        volume.get("mount_point") != "/System/Volumes/Data" or volume.get("device_node") != "/dev/disk3s5"):
        raise Pending("device_rebind:current_volume_identity_mismatch")
    totals = receipt.get("audit_totals", {})
    if totals != {"jobs":45,"raw_jobs":8,"source_build_shards":36,"control_jobs":1,"rows":22816,"bytes_sha256_checked":1508639681,"sha_mismatches":0,"nondevice_stat_mismatches":0,"symlink_count":0,"hardlink_count":0,"raw_tree_extra_or_missing":0}:
        raise Pending("device_rebind:audit_totals_mismatch")
    audit = receipt.get("audit", {})
    term_rel = audit.get("terminal_path"); out_rel = audit.get("output_path")
    if (audit.get("action_id") != ROOT_REBIND_ACTION_ID or
        audit.get("terminal_sha256") != "cd3104eb14376a4245dc8d91edf536577baa88bbe93315fee28c04a25e66165c" or
        audit.get("output_sha256") != "372b20ad4423f095e72865da3364ae49d7d54d09f616749fbf7dd01237fbdd4a" or
        digest(safe_file(term_rel)) != audit.get("terminal_sha256") or digest(safe_file(out_rel)) != audit.get("output_sha256")):
        raise Pending("device_rebind:audit_receipt_mismatch")
    audit_terminal = read_json(term_rel)
    audit_output = read_json(out_rel)
    if audit_terminal.get("status") != "SUCCEEDED" or audit_terminal.get("exit_code") != 0 or audit_output.get("status") != "FULL_ROW_IDENTITY_SHA_AND_RAW_CLOSURE_AUDIT":
        raise Pending("device_rebind:audit_action_not_successful")
    old_plan_ref=receipt.get("old_plan",{})
    if old_plan_ref.get("path")!=OLD_PLAN_PATH or old_plan_ref.get("sha256")!=DEVICE_OLD_PLAN_SHA256 or old_plan_ref.get("bytes")!=safe_file(OLD_PLAN_PATH).stat().st_size:
        raise Pending("device_rebind:old_plan_pin_mismatch")
    if digest(safe_file(OLD_PLAN_PATH)) != DEVICE_OLD_PLAN_SHA256:
        raise Pending("device_rebind:old_plan_file_sha_mismatch")
    for name,path,sha in (("old_global_manifest",DEVICE_OLD_GLOBAL_PATH,DEVICE_OLD_GLOBAL_SHA256),("old_control_manifest",DEVICE_OLD_CONTROL_PATH,DEVICE_OLD_CONTROL_SHA256)):
        ref = receipt.get(name,{})
        if ref.get("path") != path or ref.get("sha256") != sha or digest(safe_file(path)) != sha:
            raise Pending("device_rebind:predecessor_manifest_pin_mismatch:"+name)
    if receipt.get("new_global_manifest",{}).get("path") != SOURCE_BUILD_GLOBAL_PATH or receipt.get("new_global_manifest",{}).get("file_sha256") != DEVICE_NEW_GLOBAL_SHA256:
        raise Pending("device_rebind:new_global_receipt_binding_mismatch")
    if approval.get("new_global_manifest",{}).get("path") != SOURCE_BUILD_GLOBAL_PATH or approval.get("new_global_manifest",{}).get("sha256") != DEVICE_NEW_GLOBAL_SHA256:
        raise Pending("device_rebind:new_global_root_review_binding_mismatch")
    if approval.get("old_global_manifest",{}).get("path") != DEVICE_OLD_GLOBAL_PATH or approval.get("old_global_manifest",{}).get("sha256") != DEVICE_OLD_GLOBAL_SHA256:
        raise Pending("device_rebind:old_global_root_review_binding_mismatch")
    if approval.get("transition_receipt",{}).get("path") != DEVICE_TRANSITION_PATH or approval.get("transition_receipt",{}).get("sha256") != DEVICE_TRANSITION_SHA256:
        raise Pending("device_rebind:transition_root_review_binding_mismatch")
    old_map_rel = "evidence/qualification/repaired-instrument-linux-admission-v1/actual-bootstrap-overlay-recovery-v1/parent-restore-map.json"
    old_map_sha = "8b395475efda182652cc31b7882f3d4e2f8f8d7952c05c4d461cf146535427b5"
    if digest(safe_file(DEVICE_PARENT_MAP_PATH)) != DEVICE_PARENT_MAP_SHA256 or digest(safe_file(old_map_rel)) != old_map_sha:
        raise Pending("device_rebind:parent_restore_map_sha_mismatch")
    new_map = read_json(DEVICE_PARENT_MAP_PATH); old_map = read_json(old_map_rel)
    if (new_map.get("schema") != "parent-gzip-restore-map-device-rebind-v2" or
        new_map.get("status") != "CURRENT_DEVICE_STAT_BOUND_TO_PRIOR_FULL_DECODE_VERIFICATION" or
        new_map.get("predecessor_map",{}).get("path") != old_map_rel or new_map.get("predecessor_map",{}).get("sha256") != old_map_sha or
        new_map.get("source_stat",{}).get("dev") != DEVICE_NEW_DEV or new_map.get("predecessor_map",{}).get("source_stat") != old_map.get("source_stat")):
        raise Pending("device_rebind:parent_map_transition_binding_mismatch")
    old_stat = old_map.get("source_stat",{}); new_stat = new_map.get("source_stat",{})
    if ({k:v for k,v in old_stat.items() if k != "dev"} != {k:v for k,v in new_stat.items() if k != "dev"} or
        new_map.get("source_sha256") != old_map.get("source_sha256") or new_map.get("full_decode_sha256") != old_map.get("full_decode_sha256")):
        raise Pending("device_rebind:parent_map_nondevice_identity_changed")
    parent_ref = receipt.get("parent_restore_map",{})
    if (parent_ref.get("new_map_path") != DEVICE_PARENT_MAP_PATH or parent_ref.get("new_source_stat") != new_stat or
        approval.get("parent_restore_map",{}).get("path") != DEVICE_PARENT_MAP_PATH or
        approval.get("parent_restore_map",{}).get("sha256") != DEVICE_PARENT_MAP_SHA256):
        raise Pending("device_rebind:parent_map_review_binding_mismatch")
    return {"transition_sha256":DEVICE_TRANSITION_SHA256,"global_sha256":DEVICE_NEW_GLOBAL_SHA256,"old_device":DEVICE_OLD_DEV,"new_device":DEVICE_NEW_DEV,"audit_rows":totals["rows"],"parent_map_sha256":DEVICE_PARENT_MAP_SHA256}

RAW_WRITER_BY_JOB = {
    "off-warm20-run001":"evidence/qualification/warm-output-preservation-template-v1/preserve.py",
    "on-fresh1-run001":"evidence/qualification/warm-output-preservation-template-v1/preserve.py",
    "on-fresh2-run001":"evidence/qualification/warm-output-preservation-template-v1/preserve.py",
    "off-fresh1-run001":"evidence/qualification/warm-output-preservation-template-v1/preserve.py",
    "off-fresh2-run001":"evidence/qualification/warm-output-preservation-template-v1/preserve.py",
    "failed-tracecap-run001":"evidence/qualification/warm-failed-output-preservation-v1/preserve_failed.py",
    "tracecap-run002":"evidence/qualification/fault-diagnostic-output-preservation-v1/preserve_diagnostic.py",
    "collector-sink-run001":"evidence/qualification/fault-diagnostic-output-preservation-v1/preserve_diagnostic.py",
}

def _verify_raw_device_rebind_job(job: dict, old_job: dict, transition: dict, approval: dict) -> dict:
    job_id = job.get("job")
    if job_id not in RAW_WRITER_BY_JOB or job.get("writer") != RAW_WRITER_BY_JOB[job_id]:
        raise Pending("device_rebind:raw_job_writer_not_allowlisted")
    manifest_rel = f"{RAW_DRAFT_ROOT}/{job_id}/manifest-v2.json"
    envelope_rel = f"{RAW_DRAFT_ROOT}/{job_id}/review-input-v1.json"
    review_rel = f"{RAW_DRAFT_ROOT}/{job_id}/root-review.json"
    if job.get("manifest") != manifest_rel or job.get("review") != review_rel:
        raise Pending("device_rebind:raw_job_paths_not_fixed:" + str(job_id))
    manifest_row = {"path":manifest_rel,"bytes":safe_file(manifest_rel).stat().st_size,"sha256":digest(safe_file(manifest_rel))}
    review_row = {"path":review_rel,"bytes":safe_file(review_rel).stat().st_size,"sha256":digest(safe_file(review_rel))}
    envelope_row = {"path":envelope_rel,"bytes":safe_file(envelope_rel).stat().st_size,"sha256":digest(safe_file(envelope_rel))}
    if manifest_row["sha256"] != job.get("manifest_sha256") or review_row["sha256"] != job.get("review_sha256"):
        raise Pending("device_rebind:raw_job_plan_hash_mismatch:" + str(job_id))
    old_rel = old_job.get("manifest"); old_review_rel = old_job.get("review")
    old_sha = old_job.get("manifest_sha256"); old_review_sha = old_job.get("review_sha256")
    if not all(isinstance(x,str) for x in (old_rel,old_review_rel,old_sha,old_review_sha)):
        raise Pending("device_rebind:old_raw_job_reference_missing:" + str(job_id))
    old_manifest = read_json(old_rel); new_manifest = read_json(manifest_rel)
    envelope = read_json(envelope_rel); review = read_json(review_rel)
    if (digest(safe_file(old_rel)) != old_sha or digest(safe_file(old_review_rel)) != old_review_sha or
        envelope.get("schema") != "device-rebind-review-input-v1" or envelope.get("status") != "DRAFT_NOT_ROOT_APPROVED" or
        envelope.get("old_manifest_path") != old_rel or envelope.get("old_manifest_sha256") != old_sha or
        envelope.get("old_review_path") != old_review_rel or envelope.get("old_review_sha256") != old_review_sha or
        envelope.get("new_manifest_sha256") != manifest_row["sha256"] or envelope.get("old_source_dev") != DEVICE_OLD_DEV or
        envelope.get("new_source_dev") != DEVICE_NEW_DEV or envelope.get("root_review_output_path") != review_rel):
        raise Pending("device_rebind:raw_review_input_predecessor_binding_mismatch:" + str(job_id))
    if (review.get("status") not in ("ROOT_APPROVED_WARM_OUTPUT_PRESERVATION_SCOPE","ROOT_APPROVED_FAILED_TRACE_CAP_OUTPUT_PRESERVATION","ROOT_APPROVED_DIAGNOSTIC_FAULT_ARCHIVE") or
        review.get("run_id") != new_manifest.get("run_id") or review.get("scenario_id") != new_manifest.get("scenario_id") or
        review.get("source_dev") != DEVICE_NEW_DEV or review.get("file_count") != job.get("source_file_count") or
        review.get("source_bytes") != job.get("source_bytes") or review.get("manifest_sha256") != envelope.get("expected_review_payload",{}).get("manifest_sha256")):
        raise Pending("device_rebind:raw_root_review_semantics_mismatch:" + str(job_id))
    device = review.get("device_rederivation",{})
    writer = RAW_WRITER_BY_JOB[job_id]
    if (device.get("new_manifest_path") != manifest_rel or device.get("new_manifest_sha256") != manifest_row["sha256"] or
        device.get("old_manifest_path") != old_rel or device.get("old_manifest_sha256") != old_sha or
        device.get("transition_path") != DEVICE_TRANSITION_PATH or device.get("transition_sha256") != DEVICE_TRANSITION_SHA256 or
        device.get("writer_path") != writer or device.get("writer_sha256") != digest(safe_file(writer))):
        raise Pending("device_rebind:raw_root_review_transition_binding_mismatch:" + str(job_id))
    expected_payload = envelope.get("expected_review_payload")
    if not isinstance(expected_payload,dict) or any(review.get(k) != v for k,v in expected_payload.items()):
        raise Pending("device_rebind:raw_root_review_does_not_match_review_input:" + str(job_id))
    if set(old_manifest) != set(new_manifest) or {k:v for k,v in old_manifest.items() if k not in ("source_dev","files")} != {k:v for k,v in new_manifest.items() if k not in ("source_dev","files")} :
        raise Pending("device_rebind:raw_manifest_nondevice_metadata_changed:" + str(job_id))
    if old_manifest.get("source_dev") != DEVICE_OLD_DEV or new_manifest.get("source_dev") != DEVICE_NEW_DEV:
        raise Pending("device_rebind:raw_manifest_root_device_mismatch:" + str(job_id))
    old_root = {"path":old_manifest.get("source_rel"),"dev":old_manifest.get("source_dev"),"inode":old_manifest.get("source_inode"),"mode":old_manifest.get("source_mode"),"mtime_ns":old_manifest.get("source_mtime_ns")}
    source_path = safe_file(old_rel).parent
    source_dir_rel = old_manifest.get("source_rel")
    source_dir = ROOT / source_dir_rel
    st = source_dir.lstat()
    new_root = {"path":source_dir_rel,"dev":st.st_dev,"inode":st.st_ino,"mode":stat.S_IMODE(st.st_mode),"mtime_ns":st.st_mtime_ns}
    verify_device_rebind_root(old_root,new_root,old_device=DEVICE_OLD_DEV,new_device=DEVICE_NEW_DEV)
    if new_manifest.get("files") is None or old_manifest.get("files") is None:
        raise Pending("device_rebind:raw_file_rows_missing:" + str(job_id))
    verify_device_rebind_rows(old_manifest["files"],new_manifest["files"],old_device=DEVICE_OLD_DEV,new_device=DEVICE_NEW_DEV,expected_count=job["source_file_count"],expected_bytes=job["source_bytes"])
    raw_approval = next((x for x in approval.get("raw_archives",[]) if isinstance(x,dict) and x.get("job")==job_id),None)
    if (raw_approval is None or raw_approval.get("manifest") != manifest_row or
        raw_approval.get("review_input") != envelope_row or raw_approval.get("root_review") != review_row):
        raise Pending("device_rebind:raw_root_approval_index_binding_mismatch:" + str(job_id))
    return {"job":job_id,"manifest":manifest_row,"review_input":envelope_row,"root_review":review_row,"old_manifest_path":old_rel,"old_manifest_sha256":old_sha}

def _verify_all_device_rebind_inputs() -> dict:
    base = _verify_device_transition()
    if digest(safe_file(ARCHIVE_PLAN_PATH)) != DEVICE_RAW_PLAN_SHA256:
        raise Pending("device_rebind:raw_execution_plan_sha_mismatch")
    raw_plan = read_json(ARCHIVE_PLAN_PATH)
    if (raw_plan.get("status") != "ROOT_REVIEWED_EIGHT_RAW_DEVICE_REDERIVED_ARCHIVES_NOT_EXECUTED" or
        raw_plan.get("stop_on_first_failure") is not True or raw_plan.get("archive_only") is not True or
        raw_plan.get("query_dispatch_authorized") is not False):
        raise Pending("device_rebind:raw_execution_plan_state_invalid")
    old_plan = read_json(OLD_PLAN_PATH)
    old_jobs = {x.get("job"):x for x in old_plan.get("jobs",[]) if isinstance(x,dict)}
    jobs = raw_plan.get("jobs")
    if not isinstance(jobs,list) or len(jobs) != 8 or {x.get("job") for x in jobs if isinstance(x,dict)} != set(RAW_WRITER_BY_JOB):
        raise Pending("device_rebind:raw_execution_job_set_mismatch")
    approved = read_json(DEVICE_GENERATED_REVIEW_PATH)
    checked=[]
    for job in jobs:
        if job.get("state") not in ("ROOT_REVIEWED_NOT_EXECUTED","ARCHIVE_SUCCEEDED") or job.get("query_dispatch") is not False:
            raise Pending("device_rebind:raw_execution_job_state_invalid:"+str(job.get("job")))
        checked.append(_verify_raw_device_rebind_job(job,old_jobs[job["job"]],read_json(DEVICE_TRANSITION_PATH),approved))
    return {**base,"raw_plan_sha256":DEVICE_RAW_PLAN_SHA256,"raw_jobs":checked}

def _check_current_build_archive_authority(global_row: dict, pins: dict) -> tuple[dict,list[dict]]:
    transition = _verify_all_device_rebind_inputs()
    if global_row.get("path") != SOURCE_BUILD_GLOBAL_PATH:
        raise Pending("archive_identity:source_build_global_manifest_path_mismatch")
    bind(global_row); g=read_json(global_row["path"])
    if (g.get("schema")!="selected-source-build-archive-manifest-v3" or
        g.get("status")!="DRAFT_DEVICE_REBIND_REQUIRES_ROOT_REVIEW" or
        global_row.get("sha256")!=DEVICE_NEW_GLOBAL_SHA256 or
        g.get("content_sha256")!=DEVICE_NEW_GLOBAL_CONTENT_SHA256 or
        _canonical_digest(g,"content_sha256")!=g.get("content_sha256")):
        raise Pending("archive_identity:source_build_global_manifest_identity_or_canonical_hash_mismatch")
    if g.get("source_freeze",{}).get("sha256")!=pins["source_freeze_sha256"] or g.get("build_manifest",{}).get("sha256")!=pins["build_manifest_sha256"]:
        raise Pending("archive_identity:source_build_global_freeze_or_build_mismatch")
    freeze=read_json(FREEZE_PATH)
    mappings=[{"source_path":x["path"],"archived_path":x["archived_path"],"sha256":x["sha256"],"bytes":x["bytes"]} for x in freeze.get("artifacts",[])]
    if len(mappings)!=45971 or mappings!=g.get("source_mappings"):
        raise Pending("archive_identity:source_mapping_rows_do_not_match_current_freeze")
    map_sha=hashlib.sha256(json.dumps(mappings,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
    if g.get("source_mapping_count")!=len(mappings) or g.get("source_mappings_sha256")!=map_sha:
        raise Pending("archive_identity:source_mapping_digest_or_count_mismatch")
    expected_roles=[
      {"role":"source-freeze","path":FREEZE_PATH,"bytes":safe_file(FREEZE_PATH).stat().st_size,"sha256":pins["source_freeze_sha256"]},
      {"role":"build-manifest","path":BUILD_PATH,"bytes":safe_file(BUILD_PATH).stat().st_size,"sha256":pins["build_manifest_sha256"]},
      {"role":"worker-package-zip","path":json.loads(safe_file(BUILD_PATH).read_text())["worker_package_path"],"bytes":safe_file(json.loads(safe_file(BUILD_PATH).read_text())["worker_package_path"]).stat().st_size,"sha256":pins["worker_package_sha256"]},
      {"role":"telemetry-layer-zip","path":json.loads(safe_file(BUILD_PATH).read_text())["telemetry_layer_path"],"bytes":safe_file(json.loads(safe_file(BUILD_PATH).read_text())["telemetry_layer_path"]).stat().st_size,"sha256":pins["telemetry_layer_sha256"]},
      {"role":"launcher","path":pins["binary_roles"]["telemetry_limit_launcher"]["path"],"bytes":safe_file(pins["binary_roles"]["telemetry_limit_launcher"]["path"]).stat().st_size,"sha256":pins["binary_roles"]["telemetry_limit_launcher"]["sha256"]},
      {"role":"worker-elf","path":pins["binary_roles"]["bootstrap"]["path"],"bytes":safe_file(pins["binary_roles"]["bootstrap"]["path"]).stat().st_size,"sha256":pins["binary_roles"]["bootstrap"]["sha256"]},
      {"role":"helper-elf","path":pins["binary_roles"]["telemetry_extension"]["path"],"bytes":safe_file(pins["binary_roles"]["telemetry_extension"]["path"]).stat().st_size,"sha256":pins["binary_roles"]["telemetry_extension"]["sha256"]},
    ]
    if g.get("artifacts")!=expected_roles or g.get("artifacts_count")!=7:
        raise Pending("archive_identity:source_build_artifact_role_paths_or_hashes_mismatch")
    if g.get("source_mapping_count")!=45971 or g.get("unique_object_count")!=21213 or g.get("selected_file_count")!=21220 or g.get("selected_source_bytes")!=943123850:
        raise Pending("archive_identity:source_build_selected_totals_mismatch")
    shards=g.get("shards")
    if not isinstance(shards,list) or len(shards)!=36 or [x.get("shard_index") for x in shards]!=list(range(36)):
        raise Pending("archive_identity:source_build_shard_inventory_incomplete")
    oldg=read_json(DEVICE_OLD_GLOBAL_PATH)
    if digest(safe_file(DEVICE_OLD_GLOBAL_PATH))!=DEVICE_OLD_GLOBAL_SHA256 or oldg.get("schema")!="selected-source-build-archive-manifest-v1":
        raise Pending("device_rebind:old_global_manifest_identity_mismatch")
    verify_device_rebind_root(oldg.get("source_root"),g.get("source_root"),old_device=DEVICE_OLD_DEV,new_device=DEVICE_NEW_DEV)
    old_shards=oldg.get("shards")
    if not isinstance(old_shards,list) or len(old_shards)!=36:
        raise Pending("device_rebind:old_global_shard_set_incomplete")
    old_by={x.get("shard_index"):x for x in old_shards if isinstance(x,dict)}
    total_count=total_bytes=0
    for shard in shards:
        before=old_by.get(shard.get("shard_index"))
        if before is None or before.get("source_bytes")!=shard.get("source_bytes") or before.get("file_count")!=shard.get("file_count"):
            raise Pending("device_rebind:global_shard_predecessor_mismatch")
        verify_device_rebind_rows(before.get("files"),shard.get("files"),old_device=DEVICE_OLD_DEV,new_device=DEVICE_NEW_DEV,expected_count=shard["file_count"],expected_bytes=shard["source_bytes"])
        total_count+=shard["file_count"];total_bytes+=shard["source_bytes"]
    if total_count!=21220 or total_bytes!=943123850 or g.get("source_root")!=_current_device_root():
        raise Pending("device_rebind:global_v3_total_or_current_root_mismatch")
    return g,shards

def _current_device_root() -> dict:
    st = ROOT.lstat()
    return {"path": ".", "dev": st.st_dev, "inode": st.st_ino, "mode": stat.S_IMODE(st.st_mode), "mtime_ns": st.st_mtime_ns}

def _verify_shard_inventory_rows(global_shard: dict, descriptor: dict) -> list[dict]:
    row=descriptor.get("source_inventory",{})
    if not isinstance(row,dict): raise Pending("archive_identity:source_shard_inventory_binding_missing")
    expected_path=SOURCE_BUILD_GLOBAL_PATH.rsplit("/",1)[0]+"/"+global_shard["source_rel"]
    if row.get("path")!=expected_path or row.get("sha256")!=global_shard.get("shard_manifest_sha256") or row.get("bytes")!=global_shard.get("shard_manifest_bytes"):
        raise Pending("archive_identity:source_shard_inventory_not_global_shard")
    doc=read_bound_json(row)
    if (doc.get("schema")!="selected-source-build-archive-shard-v3" or
        doc.get("shard_index")!=global_shard["shard_index"] or
        doc.get("source_freeze_sha256")!="0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039" or
        doc.get("build_manifest_sha256")!="0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715" or
        doc.get("files")!=global_shard.get("files") or doc.get("rows_sha256")!=global_shard.get("rows_sha256") or
        doc.get("file_count")!=global_shard.get("file_count") or doc.get("source_bytes")!=global_shard.get("source_bytes") or doc.get("source_root")!=_current_device_root()):
        raise Pending("archive_identity:source_shard_external_inventory_mismatch")
    return doc["files"]

def _verify_native_q6_archive(desc: dict, q6_map: dict) -> dict:
    if desc.get("archive_id")!="q6-actual-bootstrap-run003" or desc.get("method")!="native_full_object":
        raise Pending("archive_identity:q6_archive_method_or_id_mismatch")
    archive=desc.get("archive_file",{}); proofrow=desc.get("remote_proof",{}); receiptrow=desc.get("receipt",{})
    if archive.get("path")!=Q6_ARCHIVE_PATH or proofrow.get("path")!=Q6_PROOF_PATH or receiptrow.get("path")!=Q6_RECEIPT_PATH:
        raise Pending("archive_identity:q6_archive_local_paths_mismatch")
    bind(archive); proof=read_bound_json(proofrow); receipt=read_bound_json(receiptrow)
    a=q6_map.get("trace_archive_evidence",{})
    expected_bucket=a.get("s3_proof_bucket"); expected_key=a.get("s3_proof_key")
    if (not isinstance(expected_bucket,str) or not expected_bucket or not isinstance(expected_key,str) or not expected_key or
        desc.get("expected_bucket")!=expected_bucket or desc.get("expected_key")!=expected_key or
        proof.get("status")!="RESULT_ARCHIVE_S3_FULL_SHA_VERIFIED_LOCAL_RETAINED" or proof.get("checksum_type")!="FULL_OBJECT" or
        proof.get("sha256")!=archive["sha256"] or proof.get("bytes")!=archive["bytes"] or
        archive["sha256"]!=a.get("archive_sha256") or archive["bytes"]!=a.get("archive_bytes") or
        proof.get("bucket")!=expected_bucket or proof.get("key")!=expected_key or
        receipt.get("archive_sha256")!=archive["sha256"] or receipt.get("archive_bytes")!=archive["bytes"]):
        raise Pending("archive_identity:q6_native_full_object_proof_mismatch")
    return {"archive_id":desc["archive_id"],"method":"native_full_object","sha256":archive["sha256"],"bytes":archive["bytes"]}

def _check_archive_closure_shape(closure: dict) -> tuple[list[dict],list[dict],list[dict]]:
    if closure.get("schema")!="current-local-archive-identity-closure-v2" or closure.get("status")!="ARCHIVE_CLOSURE_EVIDENCE_ONLY_NOT_ADMISSION":
        raise Pending("archive_identity:closure_schema_or_status")
    source=closure.get("source_build",{})
    shards=source.get("shard_archives")
    if not isinstance(shards,list) or len(shards)!=36:
        raise Pending("archive_identity:requires_all_36_source_build_shard_archives")
    indices=[x.get("shard_index") for x in shards if isinstance(x,dict)]
    if len(indices)!=36 or set(indices)!=set(range(36)):
        raise Pending("archive_identity:source_build_shard_archive_set_incomplete")
    controls=closure.get("control_metadata_archives")
    if not isinstance(controls,list) or len(controls)!=2:
        raise Pending("archive_identity:requires_exact_two_control_metadata_archives")
    control_ids=[x.get("control_part_id") for x in controls if isinstance(x,dict)]
    if len(control_ids)!=2 or set(control_ids)!={"candidate-v2-control-metadata-part-a","candidate-v2-control-metadata-part-b"}:
        raise Pending("archive_identity:control_metadata_part_set_mismatch")
    if closure.get("control_index",{}).get("path")!=CONTROL_MANIFEST_V2_PATH:
        raise Pending("archive_identity:control_index_path_mismatch")
    archives=closure.get("raw_archives")
    if not isinstance(archives,list) or len(archives)!=10:
        raise Pending("archive_identity:requires_exact_ten_raw_archives")
    ids=[x.get("archive_id") for x in archives if isinstance(x,dict)]
    if len(ids)!=10 or set(ids)!=REQUIRED_RAW_ARCHIVE_IDS:
        raise Pending("archive_identity:raw_archive_id_set_mismatch")
    return shards,controls,archives

def read_recovery_receipt(rel: str) -> dict:
    path=safe_file(rel);before=path.lstat()
    if before.st_size>MAX_JSON_BYTES: raise Pending("recovery_receipt_size_limit")
    with _open_nofollow(path) as stream:
        opened=os.fstat(stream.fileno())
        if not _stable_stat(before,opened): raise Pending("recovery_receipt_changed_before_read")
        raw=stream.read(MAX_JSON_BYTES+1);after=os.fstat(stream.fileno())
    if len(raw)>MAX_JSON_BYTES or not _stable_stat(opened,after) or not _stable_stat(after,path.lstat()):
        raise Pending("recovery_receipt_changed_during_read")
    # This one historical source-only receipt ended in literal backslash+n bytes.
    if not raw.endswith(b"\\n"): raise Pending("overlay_recovery_receipt_suffix_mismatch")
    try: doc=json.loads(raw[:-2])
    except (ValueError,UnicodeError) as exc: raise Pending("overlay_recovery_receipt_invalid_json:"+type(exc).__name__)
    if not isinstance(doc,dict): raise Pending("overlay_recovery_receipt_not_object")
    return doc

def _validate_parent_action_receipts(verification: dict, rows: dict) -> None:
    expected_term="evidence/actions/f51a74bf9292457893e618b0ac7b9717/terminal.json"
    expected_stdout="evidence/actions/f51a74bf9292457893e618b0ac7b9717/command.stdout.log"
    term_rel=verification.get("terminal_path");stdout_rel=verification.get("stdout_path")
    if (term_rel!=expected_term or stdout_rel!=expected_stdout or term_rel not in rows or stdout_rel not in rows or
        rows[term_rel].get("sha256")!=verification.get("terminal_sha256") or
        rows[stdout_rel].get("sha256")!=verification.get("stdout_sha256")):
        raise Pending("archive_identity:parent_gzip_action_receipt_binding_mismatch")
    bind(rows[term_rel]);bind(rows[stdout_rel])
    terminal=read_json(term_rel);observed=read_json(stdout_rel)
    if (terminal.get("action_id")!=ROOT_PARENT_VERIFY_ACTION_ID or terminal.get("status")!="SUCCEEDED" or terminal.get("exit_code")!=0 or
        observed.get("status")!="PARENT_GZIP_CURRENT_CONTENT_AND_NONDEVICE_IDENTITY_VERIFIED" or
        observed.get("source_bytes")!=473563136 or observed.get("source_sha256")!="5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7" or
        observed.get("decoded_sha256")!="5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7" or
        observed.get("sidecar_sha256")!="f6ceb45f6472f5bb9328641a0421873d195afb2b24feae5c29be3951c7c4df92" or
        observed.get("cloud_called") is not False or observed.get("map_written") is not False or
        observed.get("current_source_stat")!=verification.get("current_source_stat")):
        raise Pending("archive_identity:parent_gzip_action_receipt_semantics_mismatch")

def check_control_transitive_asset_aliases(control_doc: dict, row_union: dict | None = None) -> dict:
    coverage=control_doc.get("transitive_reference_coverage",{})
    aliases=coverage.get("asset_restoration_aliases")
    if not isinstance(aliases,list) or len(aliases)!=2:
        raise Pending("archive_identity:control_transitive_asset_aliases_incomplete")
    rows=(row_union if row_union is not None else
          {x.get("path"):x for x in control_doc.get("rows",[]) if isinstance(x,dict)})
    expected_parent=("evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2",473563136,
        "5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7")
    expected_overlay=("evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-work/fresh-overlay.qcow2",196864,
        "5e5424236ed6938afcf597620d5931a87786ddc4b64b8ac3b01632c6cc461bcc")
    by_logical={x.get("logical_path"):x for x in aliases if isinstance(x,dict)}
    if set(by_logical)!={expected_parent[0],expected_overlay[0]}:
        raise Pending("archive_identity:control_transitive_asset_alias_set_mismatch")
    parent=by_logical[expected_parent[0]]
    if (parent.get("logical_bytes"),parent.get("logical_sha256"))!=expected_parent[1:]:
        raise Pending("archive_identity:parent_gzip_logical_identity_mismatch")
    for key in ("representation_path","proof_path","restore_map_path"):
        rel=parent.get(key)
        if rel not in rows: raise Pending("archive_identity:parent_gzip_dependency_row_missing:"+str(rel))
        bind(rows[rel])
    sidecar=rows[parent["representation_path"]]
    proof_doc=read_json(parent["proof_path"]); restore=read_json(parent["restore_map_path"])
    if (proof_doc.get("status")!="SIDECAR_FULL_DECODE_SHA_VERIFIED_SOURCE_RETAINED" or
        proof_doc.get("classification")!="LOCAL_PARENT_LOSSLESS_SIDECAR_SOURCE_RETAINED_NOT_S3_ARCHIVED" or
        proof_doc.get("source_path_still_present") is not True or proof_doc.get("source_retained") is not True or
        proof_doc.get("cloud_called") is not False or proof_doc.get("main_admission") is not False or
        proof_doc.get("source_bytes")!=expected_parent[1] or proof_doc.get("source_sha256")!=expected_parent[2] or
        proof_doc.get("decoded_bytes")!=expected_parent[1] or proof_doc.get("decoded_sha256")!=expected_parent[2] or
        proof_doc.get("sidecar_path")!=str((ROOT/parent["representation_path"]).resolve()) or
        proof_doc.get("sidecar_bytes")!=sidecar.get("bytes") or proof_doc.get("sidecar_sha256")!=sidecar.get("sha256") or
        restore.get("encoding")!="gzip" or restore.get("source_path")!=expected_parent[0] or
        restore.get("source_bytes")!=expected_parent[1] or restore.get("source_sha256")!=expected_parent[2] or
        restore.get("sidecar_path")!=parent["representation_path"] or restore.get("sidecar_bytes")!=sidecar.get("bytes") or
        restore.get("sidecar_sha256")!=sidecar.get("sha256") or restore.get("full_decode_bytes")!=expected_parent[1] or
        restore.get("full_decode_sha256")!=expected_parent[2] or restore.get("source_retained") is not True or
        restore.get("cloud_called") is not False):
        raise Pending("archive_identity:parent_gzip_proof_or_restore_identity_mismatch")
    if restore.get("schema")!="parent-gzip-restore-map-device-rebind-v2" or restore.get("status")!="CURRENT_DEVICE_STAT_BOUND_TO_PRIOR_FULL_DECODE_VERIFICATION":
        raise Pending("archive_identity:parent_restore_map_v2_state_mismatch")
    if restore.get("predecessor_map",{}).get("path")!="evidence/qualification/repaired-instrument-linux-admission-v1/actual-bootstrap-overlay-recovery-v1/parent-restore-map.json" or restore.get("predecessor_map",{}).get("sha256")!="8b395475efda182652cc31b7882f3d4e2f8f8d7952c05c4d461cf146535427b5":
        raise Pending("archive_identity:parent_restore_map_predecessor_mismatch")
    verification=restore.get("verification",{})
    if (verification.get("action_id")!=ROOT_PARENT_VERIFY_ACTION_ID or verification.get("status")!="PARENT_GZIP_CURRENT_CONTENT_AND_NONDEVICE_IDENTITY_VERIFIED" or
        verification.get("terminal_sha256")!="e9dfaadeb104e093b7fb0671cff3b7d373986f4d8e66140d3c66f1ce1ab424d1" or
        verification.get("stdout_sha256")!="f3b38a90036cca64cdd7b33db730aa750135363b6fa11bd40779763c6960a0e6"):
        raise Pending("archive_identity:parent_gzip_current_verification_mismatch")
    _validate_parent_action_receipts(verification,rows)
    if restore.get("transition_receipt_path")!=DEVICE_TRANSITION_PATH or restore.get("source_stat",{}).get("dev")!=DEVICE_NEW_DEV:
        raise Pending("archive_identity:parent_restore_map_transition_mismatch")
    original=safe_file(expected_parent[0]);original_stat=original.stat()
    saved_stat=restore.get("source_stat",{})
    if (original_stat.st_size!=expected_parent[1] or digest(original)!=expected_parent[2] or
        saved_stat.get("dev")!=original_stat.st_dev or saved_stat.get("ino")!=original_stat.st_ino or
        saved_stat.get("size")!=original_stat.st_size or saved_stat.get("mode")!=stat.S_IMODE(original_stat.st_mode) or
        saved_stat.get("uid")!=original_stat.st_uid or saved_stat.get("gid")!=original_stat.st_gid or
        saved_stat.get("nlink")!=original_stat.st_nlink or saved_stat.get("mtime_ns")!=original_stat.st_mtime_ns):
        raise Pending("archive_identity:parent_gzip_source_retained_identity_mismatch")
    decoded_hash=hashlib.sha256();decoded_bytes=0
    try:
        with gzip.open(ROOT/parent["representation_path"],"rb") as stream:
            while True:
                block=stream.read(8*1024*1024)
                if not block:break
                decoded_hash.update(block);decoded_bytes+=len(block)
    except (OSError,EOFError) as exc:
        raise Pending("archive_identity:parent_gzip_decode_failed:"+type(exc).__name__)
    if decoded_bytes!=expected_parent[1] or decoded_hash.hexdigest()!=expected_parent[2]:
        raise Pending("archive_identity:parent_gzip_full_decode_mismatch")
    overlay=by_logical[expected_overlay[0]]
    if (overlay.get("logical_bytes"),overlay.get("logical_sha256"))!=expected_overlay[1:]:
        raise Pending("archive_identity:overlay_candidate_logical_identity_mismatch")
    for key in ("representation_path","proof_path"):
        rel=overlay.get(key)
        if rel not in rows: raise Pending("archive_identity:overlay_recovery_row_missing:"+str(rel))
        bind(rows[rel])
    candidate=rows[overlay["representation_path"]];receipt=read_recovery_receipt(overlay["proof_path"])
    if (candidate.get("bytes")!=expected_overlay[1] or candidate.get("sha256")!=expected_overlay[2] or
        receipt.get("schema")!="q6-private-overlay-byte-identity-recovery-v1" or
        receipt.get("status")!="RECOVERED_BYTE_IDENTICAL_CANDIDATE_NOT_ORIGINAL" or
        receipt.get("vm_started") is not False or receipt.get("original_provenance")!="The missing original file was not restored; this is a newly generated candidate checked byte-identical against the prior preparation receipt." or
        receipt.get("expected_original_bytes")!=expected_overlay[1] or receipt.get("expected_original_sha256")!=expected_overlay[2] or
        receipt.get("candidate_path")!=overlay["representation_path"] or receipt.get("candidate_bytes")!=expected_overlay[1] or
        receipt.get("candidate_sha256")!=expected_overlay[2]):
        raise Pending("archive_identity:overlay_candidate_provenance_mismatch")
    return {"parent_gzip_decode":"VERIFIED_LOCAL_NOT_REMOTE","overlay":"BYTE_IDENTICAL_NEW_CANDIDATE_NOT_ORIGINAL"}

def _candidate_reference_map(candidate: dict) -> dict:
    categories=candidate.get("categories",{})
    if not isinstance(categories,dict): raise Pending("archive_identity:candidate_categories_malformed")
    out={}
    def walk(value):
        if isinstance(value,dict):
            path=value.get("path"); sha=value.get("sha256"); size=value.get("bytes")
            if isinstance(path,str) and isinstance(sha,str) and type(size) is int:
                identity=(size,sha)
                if path in out and out[path]!=identity: raise Pending("archive_identity:candidate_reference_conflict:"+path)
                out[path]=identity
            for child in value.values(): walk(child)
        elif isinstance(value,list):
            for child in value: walk(child)
    for category,value in categories.items():
        if category!="archive_identity": walk(value)
    return out

def _check_control_candidate_binding(control_doc: dict, current_candidate: dict) -> None:
    expected_path="evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/candidate-input-partial-v2.json"
    if control_doc.get("candidate_input_path")!=expected_path:
        raise Pending("archive_identity:control_candidate_base_path_mismatch")
    base_path=safe_file(expected_path)
    base_sha=digest(base_path); base_size=base_path.stat().st_size
    if base_sha!=control_doc.get("candidate_input_sha256"):
        raise Pending("archive_identity:control_candidate_base_sha_mismatch")
    control_rows={r.get("path"):(r.get("bytes"),r.get("sha256")) for r in control_doc.get("rows",[]) if isinstance(r,dict)}
    if control_rows.get(expected_path)!=(base_size,base_sha):
        raise Pending("archive_identity:control_candidate_base_row_mismatch")
    base=read_json(expected_path)
    if (base.get("schema")!="current-local-candidate-input-v1" or
        base.get("categories",{}).get("archive_identity",{}).get("reports")!=[]):
        raise Pending("archive_identity:control_candidate_base_not_frozen_partial")
    required=set(LOCAL_CATEGORIES)-{"archive_identity"}
    base_categories=base.get("categories",{}); current_categories=current_candidate.get("categories",{})
    if set(base_categories)-{"archive_identity"}!=required or not isinstance(current_categories,dict):
        raise Pending("archive_identity:control_candidate_base_category_set_mismatch")
    if current_candidate.get("schema")!=base.get("schema") or current_candidate.get("identity")!=base.get("identity"):
        raise Pending("archive_identity:current_candidate_identity_differs_from_frozen_base")
    for category in required:
        if current_categories.get(category)!=base_categories.get(category):
            raise Pending("archive_identity:current_candidate_category_differs_from_frozen_base:"+category)
    base_refs=_candidate_reference_map(base)
    current_base={"categories":{k:v for k,v in current_categories.items() if k!="archive_identity"}}
    if _candidate_reference_map(current_base)!=base_refs:
        raise Pending("archive_identity:current_candidate_references_differ_from_frozen_base")
    refs=control_doc.get("candidate_reference_coverage",[])
    actual={x.get("path"):(x.get("bytes"),x.get("sha256")) for x in refs if isinstance(x,dict)}
    if (len(refs)!=len(actual) or control_doc.get("candidate_reference_count")!=len(base_refs) or actual!=base_refs):
        raise Pending("archive_identity:control_candidate_reference_coverage_not_exact")

def _check_control_review_index(doc: dict, *, part_id: str, manifest_row: dict,
                                review_row: dict, control_index_row: dict,
                                index_part: dict) -> None:
    expected_status="ROOT_REVIEWED_CONTROL_V4_PART_NOT_UPLOADED"
    if (doc.get("schema")!="filesystem-device-rebind-control-v4-part-review-index-v1" or
        doc.get("status")!=expected_status or doc.get("part_id")!=part_id or
        doc.get("manifest_path")!=manifest_row.get("path") or
        doc.get("manifest_sha256")!=manifest_row.get("sha256") or
        doc.get("root_review_path")!=review_row.get("path") or
        doc.get("root_review_sha256")!=review_row.get("sha256") or
        doc.get("control_index_path")!=control_index_row.get("path") or
        doc.get("control_index_sha256")!=control_index_row.get("sha256") or
        doc.get("destination_bucket")!=index_part.get("destination_bucket") or
        doc.get("destination_key")!=index_part.get("destination_key") or
        doc.get("file_count")!=index_part.get("file_count") or
        doc.get("source_bytes")!=index_part.get("source_bytes") or
        doc.get("cloud_called") is not False or doc.get("main_campaign_admitted") is not False):
        raise Pending("archive_identity:control_part_review_index_binding_mismatch:"+part_id)

def _control_rows_union(part_docs: dict, control_index: dict) -> tuple[list[dict],dict]:
    rows=[]
    for part_id in ("candidate-v2-control-metadata-part-a","candidate-v2-control-metadata-part-b"):
        doc=part_docs.get(part_id)
        if not isinstance(doc,dict) or not isinstance(doc.get("rows"),list):
            raise Pending("archive_identity:control_part_rows_missing:"+part_id)
        rows.extend(doc["rows"])
    by_path={}
    for row in rows:
        path=row.get("path") if isinstance(row,dict) else None
        if not isinstance(path,str) or path in by_path:
            raise Pending("archive_identity:control_part_duplicate_or_malformed_path")
        by_path[path]=row
    canonical=sorted([{"path":r["path"],"bytes":r["bytes"],"sha256":r["sha256"]} for r in rows],key=lambda x:x["path"])
    union_sha=hashlib.sha256(json.dumps(canonical,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
    if (union_sha!=control_index.get("total_rows_sha256") or
        control_index.get("total_file_count")!=len(by_path) or
        control_index.get("total_source_bytes")!=sum(x["bytes"] for x in canonical)):
        raise Pending("archive_identity:control_index_aggregate_union_mismatch")
    return rows,by_path

def _require_control_member_refs(all_rows: dict, descriptors: list[dict]) -> None:
    # This finite closure covers evidence documents that authorize and prove the
    # source/raw archives. The control archive's own manifests, approvals, proof,
    # index, and final candidate are intentionally external to avoid hash cycles.
    for desc in descriptors:
        for key in ("source_inventory","remote_proof","root_review","archive_file","receipt",
                    "offload_receipt","offload_intent","offload_review","restore_map"):
            ref=desc.get(key)
            if not isinstance(ref,dict) or not isinstance(ref.get("path"),str):
                continue
            found=all_rows.get(ref["path"])
            if found is None or found.get("bytes")!=ref.get("bytes") or found.get("sha256")!=ref.get("sha256"):
                raise Pending("archive_identity:control_metadata_missing_evidence_reference:"+ref["path"])

def check_archive_identity_closure(closure_row: dict, pins: dict, current_candidate: dict | None = None) -> dict:
    closure=read_bound_json(closure_row)
    shard_descriptors,control_descriptors,archives=_check_archive_closure_shape(closure)
    source=closure.get("source_build",{})
    global_row=source.get("global_manifest",{})
    g,global_shards=_check_current_build_archive_authority(global_row,pins)
    descriptors=shard_descriptors
    by_index={}
    all_rows=[]
    for desc in descriptors:
        if not isinstance(desc,dict) or type(desc.get("shard_index")) is not int or desc["shard_index"] in by_index:
            raise Pending("archive_identity:duplicate_or_malformed_source_shard_descriptor")
        idx=desc["shard_index"]
        if idx<0 or idx>=36: raise Pending("archive_identity:source_shard_index_out_of_range")
        shard_doc=_verify_shard_inventory_rows(global_shards[idx],desc)
        key,missing=check_stream_archive_descriptor(desc)
        proof=read_bound_json(desc["remote_proof"]);meta=proof.get("proof_metadata",{})
        if (meta.get("namespace")!="selected-shard-archive-v2" or meta.get("global_manifest_path")!=SOURCE_BUILD_GLOBAL_PATH or
            meta.get("global_manifest_file_sha256")!=global_row["sha256"] or meta.get("global_manifest_canonical_sha256")!=g["content_sha256"] or
            meta.get("source_root")!=g.get("source_root") or meta.get("source_identity_sha256")!=_canonical_digest(g.get("source_root",{})) or
            meta.get("shard_index")!=idx or meta.get("shard_manifest_sha256")!=desc["source_inventory"]["sha256"] or
            desc.get("source_rel")!="." or
            meta.get("rows_sha256")!=global_shards[idx]["rows_sha256"] or meta.get("file_count")!=global_shards[idx]["file_count"] or
            meta.get("source_bytes")!=global_shards[idx]["source_bytes"] or meta.get("source_freeze_sha256")!=pins["source_freeze_sha256"] or
            meta.get("build_manifest_sha256")!=pins["build_manifest_sha256"] or meta.get("artifacts_sha256")!=g["artifacts_sha256"] or
            meta.get("artifacts_count")!=g["artifacts_count"] or meta.get("source_mappings_sha256")!=g["source_mappings_sha256"] or
            meta.get("source_mapping_count")!=g["source_mapping_count"]):
            raise Pending("archive_identity:source_shard_remote_authority_binding_mismatch")
        by_index[idx]=(key,proof);all_rows.extend(shard_doc)
    if set(by_index)!=set(range(36)): raise Pending("archive_identity:source_build_shard_archive_set_incomplete")
    row_identity={(x["path"],x["bytes"],x["sha256"]) for x in all_rows}
    expected={(x["path"],x["bytes"],x["sha256"]) for sh in global_shards for x in sh["files"]}
    if row_identity!=expected or len(all_rows)!=len(expected):
        raise Pending("archive_identity:source_build_shard_member_union_mismatch")
    control_index_row=closure.get("control_index",{})
    if control_index_row.get("path")!=CONTROL_MANIFEST_V2_PATH:
        raise Pending("archive_identity:control_index_descriptor_missing")
    control_index=read_bound_json(control_index_row)
    if (control_index.get("schema")!="filesystem-device-rebind-control-v4-index-v1" or
        control_index.get("status")!="LOCAL_TWO_PART_CONTROL_CLOSURE_NOT_ARCHIVED" or
        control_index.get("main_campaign_admitted") is not False or control_index.get("cloud_called") is not False or
        control_index.get("transition_receipt")!={"path":DEVICE_TRANSITION_PATH,"sha256":DEVICE_TRANSITION_SHA256}):
        raise Pending("archive_identity:control_index_state_or_transition_binding_mismatch")
    index_sha=control_index_row.get("sha256")
    parts=control_index.get("parts")
    if not isinstance(parts,list) or len(parts)!=2:
        raise Pending("archive_identity:control_index_part_count_mismatch")
    part_by={x.get("part_id"):x for x in parts if isinstance(x,dict)}
    if set(part_by)!={"candidate-v2-control-metadata-part-a","candidate-v2-control-metadata-part-b"}:
        raise Pending("archive_identity:control_index_part_set_mismatch")
    if (control_index.get("total_file_count")!=sum(x.get("file_count",-1) for x in parts) or
        control_index.get("total_source_bytes")!=sum(x.get("source_bytes",-1) for x in parts) or
        control_index.get("total_file_count",0)>1200):
        raise Pending("archive_identity:control_index_declared_totals_mismatch")
    part_docs={};part_summary=[]
    for desc in control_descriptors:
        part_id=desc.get("control_part_id");entry=part_by.get(part_id)
        if entry is None:
            raise Pending("archive_identity:control_part_not_in_index:"+str(part_id))
        manifest_row=desc.get("source_inventory",{})
        review_row=desc.get("root_review",{})
        proof_row=desc.get("remote_proof",{})
        review_index_row=desc.get("review_index",{})
        fixed_review_dir="evidence/qualification/selected-shard-archive-v2/reviews/control-v4-part-a" if part_id.endswith("-a") else "evidence/qualification/selected-shard-archive-v2/reviews/control-v4-part-b"
        fixed_review_path=fixed_review_dir+"/root-review.json"
        fixed_review_index=fixed_review_dir+"/index.json"
        if (manifest_row.get("path")!=entry.get("manifest_path") or manifest_row.get("sha256")!=entry.get("manifest_sha256") or
            review_row.get("path")!=fixed_review_path or desc.get("review_index_path")!=fixed_review_index or
            review_index_row.get("path")!=fixed_review_index or entry.get("review_index_path")!=fixed_review_index):
            raise Pending("archive_identity:control_part_descriptor_index_binding_mismatch:"+str(part_id))
        manifest=read_bound_json(manifest_row);review=read_bound_json(review_row)
        review_index=read_bound_json(review_index_row)
        _check_control_review_index(review_index,part_id=part_id,manifest_row=manifest_row,
          review_row=review_row,control_index_row=control_index_row,index_part=entry)
        if (manifest.get("schema")!="selected-control-metadata-archive-manifest-v1" or
            manifest.get("status")!="LOCAL_SELECTED_CONTROL_INVENTORY_ONLY_NOT_ARCHIVED" or
            manifest.get("shard_id")!=part_id or manifest.get("shard_index") is not None or
            manifest.get("source_rel")!="." or manifest.get("archive_proof_required") is not True or
            manifest.get("canonical_receipt_written") is not False or manifest.get("main_campaign_admitted") is not False or
            manifest.get("unresolved_candidate_references")!=[]):
            raise Pending("archive_identity:control_part_manifest_state_mismatch:"+str(part_id))
        rows=manifest.get("rows")
        if (not isinstance(rows,list) or len(rows)!=entry.get("file_count") or len(rows)>600 or
            manifest.get("row_count")!=entry.get("file_count")):
            raise Pending("archive_identity:control_part_count_mismatch:"+str(part_id))
        total=sum(x.get("bytes",-1) for x in rows if isinstance(x,dict))
        if total!=entry.get("source_bytes") or manifest.get("raw_bytes")!=total or total>384*1024*1024:
            raise Pending("archive_identity:control_part_byte_cap_mismatch:"+str(part_id))
        if (manifest.get("global_manifest_path")!=SOURCE_BUILD_GLOBAL_PATH or
            manifest.get("global_manifest_file_sha256")!=DEVICE_NEW_GLOBAL_SHA256 or
            manifest.get("global_manifest_sha256")!=DEVICE_NEW_GLOBAL_CONTENT_SHA256 or
            manifest.get("source_identity")!=g.get("source_root") or
            manifest.get("source_freeze_sha256")!=pins["source_freeze_sha256"] or
            manifest.get("build_manifest_sha256")!=pins["build_manifest_sha256"] or
            manifest.get("source_identity_sha256")!=_canonical_digest(g.get("source_root",{}))):
            raise Pending("archive_identity:control_part_global_identity_mismatch:"+str(part_id))
        if any(type(x.get("dev")) is not int or x.get("dev")!=DEVICE_NEW_DEV for x in rows if isinstance(x,dict)):
            raise Pending("archive_identity:control_part_source_device_mismatch:"+str(part_id))
        rows_sha=hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
        if rows_sha!=entry.get("rows_sha256"):
            raise Pending("archive_identity:control_part_rows_digest_mismatch:"+str(part_id))
        if (review.get("status")!="ROOT_APPROVED_SELECTED_SHARD_ARCHIVE_V2" or
            review.get("namespace")!="selected-shard-archive-v2" or review.get("shard_id")!=part_id or
            review.get("control_index_path")!=CONTROL_MANIFEST_V2_PATH or review.get("control_index_sha256")!=index_sha or
            review.get("control_part_id")!=part_id or review.get("control_review_index_path")!=entry.get("review_index_path") or
            review.get("device_transition_receipt_path")!=DEVICE_TRANSITION_PATH or review.get("device_transition_receipt_sha256")!=DEVICE_TRANSITION_SHA256 or
            review.get("device_transition_review_path")!=DEVICE_GENERATED_REVIEW_PATH or review.get("device_transition_review_sha256")!=DEVICE_GENERATED_REVIEW_SHA256 or
            review.get("destination_bucket")!="harsh-lambda-full-v1-356764711652" or
            entry.get("destination_bucket")!="harsh-lambda-full-v1-356764711652" or
            not isinstance(entry.get("destination_key"),str) or
            not entry["destination_key"].startswith("campaigns/lambda-granular-v3-capture-r10/qualification/selected-shard-archive-v2/v2/") or
            review.get("destination_key")!=entry.get("destination_key")):
            raise Pending("archive_identity:control_part_root_review_binding_mismatch:"+str(part_id))
        if (desc.get("expected_bucket")!=entry.get("destination_bucket") or
            desc.get("expected_key")!=entry.get("destination_key")):
            raise Pending("archive_identity:control_part_destination_mismatch:"+str(part_id))
        key,_missing=check_stream_archive_descriptor(desc)
        proof=read_bound_json(proof_row);meta=proof.get("proof_metadata",{})
        if (key!=entry.get("destination_key") or meta.get("namespace")!="selected-shard-archive-v2" or
            meta.get("control_index_path")!=CONTROL_MANIFEST_V2_PATH or meta.get("control_index_sha256")!=index_sha or
            meta.get("control_part_id")!=part_id or meta.get("control_review_index_path")!=entry.get("review_index_path")):
            raise Pending("archive_identity:control_part_remote_proof_binding_mismatch:"+str(part_id))
        part_docs[part_id]=manifest
        part_summary.append({"control_part_id":part_id,"key":key,"rows":len(rows),"source_bytes":total})
    _part_rows,all_rows=_control_rows_union(part_docs,control_index)
    if current_candidate is None:
        raise Pending("archive_identity:current_candidate_context_missing")
    part_a=part_docs["candidate-v2-control-metadata-part-a"]
    _check_control_candidate_binding(part_a,current_candidate)
    part_b=part_docs["candidate-v2-control-metadata-part-b"]
    aliases=check_control_transitive_asset_aliases(part_b,all_rows)
    for dep in part_b.get("transitive_reference_coverage",{}).get("protected_unarchived_dependencies",[]):
        if dep.get("state","").startswith("PENDING"):
            raise Pending("archive_identity:control_metadata_transitive_dependency_pending:"+str(dep.get("path")))
    required_transition_paths=(
        DEVICE_TRANSITION_PATH,DEVICE_REDERIVATION_REVIEW_PATH,DEVICE_GENERATED_REVIEW_PATH,
        DEVICE_PARENT_MAP_PATH,SOURCE_BUILD_GLOBAL_PATH,
        "evidence/qualification/selected-shard-archive-v2/reviews/source-build-shards/index.json",
        "evidence/qualification/selected-shard-archive-v2/source-execution-plan-v1.json",
        "evidence/qualification/filesystem-device-rebind-v1/raw-archive-execution-plan-v1.json",
        "evidence/qualification/filesystem-device-rebind-v1/raw-eight-proof-review-v1.json",
        "evidence/qualification/filesystem-device-rebind-v1/current-local-candidate-v2/validate_candidate.py",
        "evidence/qualification/filesystem-device-rebind-v1/current-local-candidate-v2/assemble.py")
    for rel in required_transition_paths:
        if rel not in all_rows:
            raise Pending("archive_identity:control_metadata_missing_transition_or_route_provenance:"+rel)
        bind(all_rows[rel])
    for desc in shard_descriptors:
        _verify_shard_inventory_rows(global_shards[desc["shard_index"]],desc)
    _require_control_member_refs(all_rows,[{"source_inventory":global_row},*shard_descriptors,*archives])
    old_control=read_json(DEVICE_OLD_CONTROL_PATH)
    old_rows={x.get("path"):x for x in old_control.get("rows",[]) if isinstance(x,dict)}
    part_a_rows={x.get("path"):x for x in part_a.get("rows",[]) if isinstance(x,dict)}
    if len(old_rows)!=433:
        raise Pending("archive_identity:old_control_inventory_count_mismatch")
    for path,row in old_rows.items():
        current=part_a_rows.get(path)
        if (current is None or set(current)!=set(row) or
            {k:v for k,v in current.items() if k!="dev"}!={k:v for k,v in row.items() if k!="dev"} or
            current.get("dev")!=DEVICE_NEW_DEV):
            raise Pending("archive_identity:old_control_row_not_preserved_except_device:"+str(path))
    plan=read_json(ARCHIVE_PLAN_PATH)
    plan_jobs={x["job"]:x for x in plan.get("jobs",[]) if isinstance(x,dict) and isinstance(x.get("job"),str)}
    if set(plan_jobs)!=REQUIRED_RAW_ARCHIVE_IDS-{"q6-actual-bootstrap-run003","on-warm20-run007"}:
        raise Pending("archive_identity:planned_raw_archive_job_set_mismatch")
    checked=[]
    q6_rows=[x for x in archives if x.get("archive_id")=="q6-actual-bootstrap-run003"]
    if len(q6_rows)!=1: raise Pending("archive_identity:q6_archive_descriptor_missing")
    q6_map=read_json("evidence/qualification/repaired-instrument-linux-admission-v1/evidence-collector-v1/q6-current-build-identity-map-v1.json")
    checked.append(_verify_native_q6_archive(q6_rows[0],q6_map))
    for desc in archives:
        aid=desc.get("archive_id")
        if aid=="q6-actual-bootstrap-run003": continue
        if aid=="on-warm20-run007":
            if (desc.get("method")!="stream_full_get" or desc.get("source_inventory",{}).get("path")!=ON_WARM_INTENT_PATH or
                desc.get("remote_proof",{}).get("path")!=ON_WARM_PROOF_PATH or desc.get("root_review",{}).get("path")!=ON_WARM_REVIEW_PATH):
                raise Pending("archive_identity:onwarm_archive_identity_binding_mismatch")
        else:
            planned=plan_jobs[aid]
            if (desc.get("method")!="stream_full_get" or desc.get("source_inventory",{}).get("path")!=planned["manifest"] or
                desc.get("source_inventory",{}).get("sha256")!=planned["manifest_sha256"] or
                desc.get("root_review",{}).get("path")!=planned["review"] or
                desc.get("root_review",{}).get("sha256")!=planned["review_sha256"]):
                raise Pending("archive_identity:planned_output_archive_binding_mismatch:"+str(aid))
        key,missing=check_stream_archive_descriptor(desc)
        proof=read_bound_json(desc["remote_proof"])
        if proof.get("range")!="FULL_GET" or proof.get("single_full_get") is not True or proof.get("source_retained") is not True:
            raise Pending("archive_identity:stream_archive_full_get_or_retention_mismatch:"+aid)
        checked.append({"archive_id":aid,"method":"stream_full_get","key":key,"missing_source_members":len(missing)})
    return {"source_shards":len(by_index),"raw_archives":checked,"control_metadata_parts":part_summary,"control_index_sha256":index_sha,"transitive_assets":aliases}

def check_report(cat: str, reports: list[dict], pins: dict, entry: dict | None = None, current_candidate: dict | None = None) -> None:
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
        expected_roles = [
            ("bootstrap", "bootstrap", "evidence/build/artifacts/" + pins["source_freeze_sha256"] + "/lambda/bootstrap/bootstrap"),
            ("telemetry-extension", "telemetry_extension", "evidence/build/artifacts/" + pins["source_freeze_sha256"] + "/lambda/telemetry-extension/bootstrap"),
            ("telemetry-limit-launcher", "telemetry_limit_launcher", "evidence/build/artifacts/" + pins["source_freeze_sha256"] + "/telemetry-limit-launcher"),
        ]
        if [r.get("name") for r in rows] != [r[0] for r in expected_roles]:
            raise Pending(cat + ":q6_binary_roles_not_exact_current_build_roles")
        for row, (map_name, role, exact_path) in zip(rows, expected_roles):
            if row.get("current_artifact_path") != exact_path or row.get("current_manifest_sha256") != pins["binary_roles"][role]["sha256"]:
                raise Pending(cat + ":q6_binary_current_role_path_or_build_hash_mismatch:" + role)
            if row.get("bytes") != safe_file(exact_path).stat().st_size:
                raise Pending(cat + ":q6_binary_build_size_mismatch:" + role)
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
        if len(reports) != 1:
            raise Pending(cat + ":one_archive_closure_report_required")
        check_archive_identity_closure(reports[0],pins,current_candidate)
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
            check_report(cat, rows, pins, entry, manifest)
            checked[cat]="SEMANTICS_AND_HASHES_CHECKED"
        except Pending as e:
            problems.append(str(e))
    # archive_identity performs the complete global-shard, control-shard, and raw-archive closure check.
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
