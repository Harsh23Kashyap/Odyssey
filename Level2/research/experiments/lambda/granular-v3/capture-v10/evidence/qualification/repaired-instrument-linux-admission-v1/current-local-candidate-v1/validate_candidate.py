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
    selected=isinstance(proof.get("proof_metadata"),dict) and proof.get("proof_metadata",{}).get("namespace")=="selected-shard-archive-v1"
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
        archive_dir=ROOT/"evidence/qualification/selected-shard-archive-v1"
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
        )
        if (review.get("status")!="ROOT_APPROVED_SELECTED_SHARD_ARCHIVE" or
            any(review.get(a)!=metadata.get(b) for a,b in review_pairs) or
            proof.get("manifest_file_sha256")!=metadata.get("manifest_file_sha256") or
            proof.get("manifest_sha256")!=metadata.get("manifest_sha256") or
            proof.get("root_review_sha256")!=review_sha256 or
            proof.get("expected_destination_bucket")!=expected_bucket or
            proof.get("expected_destination_key")!=expected_key or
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

SOURCE_BUILD_GLOBAL_PATH = "evidence/qualification/repaired-instrument-linux-admission-v1/source-build-archive-closure-v1/selected-source-build-manifest-v2/manifest.json"
CONTROL_MANIFEST_V2_PATH = "evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/control-closure-v1/manifest-v3.json"
ARCHIVE_PLAN_PATH = "evidence/qualification/archive-resume-after-local-qualification-v1/plan-v1.json"
REQUIRED_RAW_ARCHIVE_IDS = {
    "q6-actual-bootstrap-run003", "on-warm20-run007",
    "off-warm20-run001", "on-fresh1-run001", "on-fresh2-run001",
    "off-fresh1-run001", "off-fresh2-run001", "failed-tracecap-run001",
    "tracecap-run002", "collector-sink-run001",
}
Q6_PROOF_PATH = "evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-output/s3-preservation-proof.json"
Q6_ARCHIVE_PATH = "evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-output/al2023-full-bootstrap-5e2da099-79d2-48f7-9386-a2014a6ca93e.tar.gz"
Q6_RECEIPT_PATH = "evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-output/al2023-full-bootstrap-5e2da099-79d2-48f7-9386-a2014a6ca93e.receipt.json"
ON_WARM_PROOF_PATH = "evidence/qualification/warm-output-preservation-template-v1/runs/on-warm20-run007/53038f75ef974044a20d6557db166305/remote-proof.json"
ON_WARM_INTENT_PATH = "evidence/qualification/warm-output-preservation-template-v1/intents/on-warm20-run007/e1b185e8c8aa45b58d4bb581ff4b34fe/manifest.json"
ON_WARM_REVIEW_PATH = "evidence/qualification/warm-output-preservation-template-v1/intents/on-warm20-run007/e1b185e8c8aa45b58d4bb581ff4b34fe/root-review.json"

def _canonical_digest(value: dict, omit: str | None = None) -> str:
    data=dict(value)
    if omit is not None: data.pop(omit,None)
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode("utf-8")).hexdigest()

def _check_current_build_archive_authority(global_row: dict, pins: dict) -> tuple[dict,list[dict]]:
    if global_row.get("path") != SOURCE_BUILD_GLOBAL_PATH:
        raise Pending("archive_identity:source_build_global_manifest_path_mismatch")
    bind(global_row); g=read_json(global_row["path"])
    if (g.get("schema")!="selected-source-build-archive-manifest-v1" or
        g.get("status")!="LOCAL_SOURCE_BUILD_SHARD_INVENTORY_ONLY_NOT_ARCHIVED" or
        global_row.get("sha256")!="81312af0e1125bbed24a68fa46eb2a84f6d36ca57dd47e6a763e43dee82fe056" or
        g.get("content_sha256")!="248aba738eb7844d216a1925ac2033e90cab22d0076ad22a1067a0dd348a58cb" or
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
    return g,shards

def _verify_shard_inventory_rows(global_shard: dict, descriptor: dict) -> list[dict]:
    row=descriptor.get("source_inventory",{})
    if not isinstance(row,dict): raise Pending("archive_identity:source_shard_inventory_binding_missing")
    expected_path=SOURCE_BUILD_GLOBAL_PATH.rsplit("/",1)[0]+"/"+global_shard["source_rel"]
    if row.get("path")!=expected_path or row.get("sha256")!=global_shard.get("shard_manifest_sha256") or row.get("bytes")!=global_shard.get("shard_manifest_bytes"):
        raise Pending("archive_identity:source_shard_inventory_not_global_shard")
    doc=read_bound_json(row)
    if (doc.get("schema")!="selected-source-build-archive-shard-v2" or
        doc.get("shard_index")!=global_shard["shard_index"] or
        doc.get("source_freeze_sha256")!="0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039" or
        doc.get("build_manifest_sha256")!="0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715" or
        doc.get("files")!=global_shard.get("files") or doc.get("rows_sha256")!=global_shard.get("rows_sha256") or
        doc.get("file_count")!=global_shard.get("file_count") or doc.get("source_bytes")!=global_shard.get("source_bytes")):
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

def _check_archive_closure_shape(closure: dict) -> tuple[list[dict],list[dict]]:
    if closure.get("schema")!="current-local-archive-identity-closure-v1" or closure.get("status")!="ARCHIVE_CLOSURE_EVIDENCE_ONLY_NOT_ADMISSION":
        raise Pending("archive_identity:closure_schema_or_status")
    source=closure.get("source_build",{})
    shards=source.get("shard_archives")
    if not isinstance(shards,list) or len(shards)!=36:
        raise Pending("archive_identity:requires_all_36_source_build_shard_archives")
    indices=[x.get("shard_index") for x in shards if isinstance(x,dict)]
    if len(indices)!=36 or set(indices)!=set(range(36)):
        raise Pending("archive_identity:source_build_shard_archive_set_incomplete")
    archives=closure.get("raw_archives")
    if not isinstance(archives,list) or len(archives)!=10:
        raise Pending("archive_identity:requires_exact_ten_raw_archives")
    ids=[x.get("archive_id") for x in archives if isinstance(x,dict)]
    if len(ids)!=10 or set(ids)!=REQUIRED_RAW_ARCHIVE_IDS:
        raise Pending("archive_identity:raw_archive_id_set_mismatch")
    return shards,archives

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

def check_control_transitive_asset_aliases(control_doc: dict) -> dict:
    coverage=control_doc.get("transitive_reference_coverage",{})
    aliases=coverage.get("asset_restoration_aliases")
    if not isinstance(aliases,list) or len(aliases)!=2:
        raise Pending("archive_identity:control_transitive_asset_aliases_incomplete")
    rows={x.get("path"):x for x in control_doc.get("rows",[]) if isinstance(x,dict)}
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

def check_archive_identity_closure(closure_row: dict, pins: dict, current_candidate: dict | None = None) -> dict:
    closure=read_bound_json(closure_row)
    shard_descriptors,archives=_check_archive_closure_shape(closure)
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
        if (meta.get("namespace")!="selected-shard-archive-v1" or meta.get("global_manifest_path")!=SOURCE_BUILD_GLOBAL_PATH or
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
    control=closure.get("control_metadata_archive")
    if not isinstance(control,dict) or control.get("source_inventory",{}).get("path")!=CONTROL_MANIFEST_V2_PATH:
        raise Pending("archive_identity:control_metadata_archive_descriptor_missing_or_wrong_manifest")
    control_doc=read_bound_json(control["source_inventory"])
    if (control_doc.get("status")!="LOCAL_SELECTED_CONTROL_INVENTORY_ONLY_NOT_ARCHIVED" or
        control_doc.get("archive_proof_required") is not True or control_doc.get("main_campaign_admitted") is not False):
        raise Pending("archive_identity:control_metadata_manifest_not_archiveable_state")
    if current_candidate is None:
        raise Pending("archive_identity:current_candidate_context_missing")
    _check_control_candidate_binding(control_doc,current_candidate)
    refs=control_doc.get("candidate_reference_coverage",[])
    rowmap={x.get("path"):(x.get("bytes"),x.get("sha256")) for x in control_doc.get("rows",[])}
    if any(rowmap.get(x.get("path"))!=(x.get("bytes"),x.get("sha256")) for x in refs):
        raise Pending("archive_identity:control_metadata_candidate_reference_coverage_incomplete")
    asset_aliases=check_control_transitive_asset_aliases(control_doc)
    for name in control_doc.get("transitive_reference_coverage",{}).get("protected_unarchived_dependencies",[]):
        if name.get("state","").startswith("PENDING"):
            raise Pending("archive_identity:control_metadata_transitive_dependency_pending:"+str(name.get("path")))
    check_stream_archive_descriptor(control)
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
    return {"source_shards":len(by_index),"raw_archives":checked,"control_metadata":control["source_inventory"]["sha256"],"transitive_assets":asset_aliases}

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
