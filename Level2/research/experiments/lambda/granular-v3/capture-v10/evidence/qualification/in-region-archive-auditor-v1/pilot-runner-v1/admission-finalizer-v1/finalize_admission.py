#!/usr/bin/env python3
"""Root-reviewed local finalizer for one e760 posthoc auditor admission.

This program never calls AWS. Its --apply action archives the active resume
acknowledgement byte-for-byte, makes the existing campaign stop operational,
records a generation-scoped query-dispatch closure, and refreshes a pending
review candidate. Running it is an explicit local control-plane mutation.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
COMMON_ROOT = ROOT.parent
DEPLOY = ROOT / "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1"
PILOT = ROOT / "evidence/qualification/in-region-archive-auditor-v1/pilot-runner-v1"
PREP = PILOT / "e760-pilot-preparation-v2"
INSPECTION = DEPLOY / "aws-deployment-v1/verified-inspection.json"
STOP_REQUEST = ROOT / "evidence/control/stop-request.json"
STOP_ACK = ROOT / "evidence/control/stop-resumed.json"
CONTROL_HISTORY = ROOT / "evidence/control/history"
FINAL_DIR = PILOT / "admission-finalizer-v1"
EXPECTED_INSPECTION_SHA = "b6dea445b4f43f99fe679e7acd5cea49bbca51d108b01f9055c40b3a4a2cfdef"
EXPECTED_STOP_REQUEST_SHA = "05952a787ddab1725009b7151061d1daa1e18d3c41f631e8cf1cd362d333cb33"
EXPECTED_STOP_ACK_SHA = "48959de91270782eb19d892b7adb8ba16822eb73c6b91b17d346d404cafa2c9e"
EXPECTED_DEPLOYMENT_REVIEW_SHA = "57f80208dc75be19a214fa67ef74d37b7db6469602a408b44aef9db36fc7a818"
EXPECTED_PACKAGE_SHA = "7ba9da8fb81f444c162ae6827406b3a29c7a4637822afc3bf874fe25e92879ff"
EXPECTED_CAMPAIGN = "lambda-granular-v3-capture-r10"


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("utf-8")


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def file_sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            h.update(block)
    return h.hexdigest()


def dispatch_pair_summary(lines) -> tuple[int, int]:
    """Return dispatch/terminal counts; never return IDs in evidence output."""
    dispatches: set[str] = set()
    settled: set[str] = set()
    terminal_rows = 0
    for line_no, line in enumerate(lines, 1):
        if not line.endswith(b"\n"):
            raise ValueError(f"TORN_QUERY_LEDGER_LINE:{line_no}")
        row = json.loads(line)
        record_type = row.get("record_type")
        attempt = row.get("attempt_id")
        if record_type == "DISPATCH":
            if not isinstance(attempt, str) or attempt in dispatches:
                raise ValueError("DUPLICATE_OR_INVALID_DISPATCH_ID")
            dispatches.add(attempt)
        elif record_type in {"OUTCOME", "RESOLUTION"}:
            if not isinstance(attempt, str):
                raise ValueError("INVALID_TERMINAL_ID")
            if attempt in settled:
                raise ValueError("DUPLICATE_TERMINAL_RECORD")
            settled.add(attempt)
            terminal_rows += 1
    if not settled <= dispatches or dispatches - settled:
        raise ValueError("QUERY_DISPATCH_UNSETTLED_OR_ORPHAN_TERMINAL")
    return len(dispatches), terminal_rows


def write_new(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb", closefd=False) as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    finally:
        os.close(fd)
    fsync_dir(path.parent)


def fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("MODULE_LOAD_FAILED:" + name)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    python_dir = str(ROOT / "python")
    inserted = python_dir not in sys.path
    if inserted:
        sys.path.insert(0, python_dir)
    try:
        spec.loader.exec_module(module)
    finally:
        if inserted:
            try:
                sys.path.remove(python_dir)
            except ValueError:
                pass
    return module


def load_admission():
    sys.path.insert(0, str(DEPLOY))
    import admission
    return admission


def _ledger_pairs(admission) -> dict:
    """Verify every query DISPATCH is settled without exporting row contents."""
    snapshot = admission.query_snapshot()
    roots = {ROOT.resolve()}
    config, _ = admission.read_config(admission.CONFIG_PATH, current=True)
    roots.update((ROOT / item).resolve() for item in config.get("related_campaign_roots", []))
    dispatch_count = terminal_count = 0
    ledger_proofs = []
    for root in sorted(roots, key=str):
        related, _ = admission.read_config(root / "config/campaign.json")
        for block in sorted(related["blocks"]):
            path = admission.ledger_path(root, block)
            # Reserve is handled by query_snapshot's count-only protected path.
            # A nonzero reserve count cannot be matched here without reading
            # protected outcome identities, so this finalizer fails closed.
            if block == "reserve":
                reserve_count = snapshot_count_for_root_block(snapshot, str(root), block)
                if reserve_count:
                    raise ValueError("RESERVE_DISPATCH_PRESENT_REQUIRES_SEALED_PAIR_PROOF")
                continue
            if not path.exists():
                ledger_proofs.append({"path": str(path.relative_to(COMMON_ROOT)), "sha256": sha(b""),
                                      "bytes": 0, "dispatches": 0, "settled": 0})
                continue
            if path.is_symlink():
                raise ValueError("QUERY_LEDGER_SYMLINK")
            digest = hashlib.sha256()
            byte_count = 0
            lines = []
            with path.open("rb") as stream:
                for line in stream:
                    digest.update(line)
                    byte_count += len(line)
                    lines.append(line)
            file_dispatches, terminals = dispatch_pair_summary(lines)
            dispatch_count += file_dispatches
            terminal_count += terminals
            ledger_proofs.append({"path": str(path.relative_to(COMMON_ROOT)), "sha256": digest.hexdigest(),
                                  "bytes": byte_count, "dispatches": file_dispatches,
                                  "settled": file_dispatches})
    if dispatch_count != snapshot["query_dispatches"]:
        raise ValueError("QUERY_DISPATCH_COUNT_SNAPSHOT_MISMATCH")
    return {"dispatches": dispatch_count, "settled_dispatches": dispatch_count,
            "terminal_rows": terminal_count, "ledger_proofs": ledger_proofs,
            "snapshot_fingerprint": snapshot["snapshot_fingerprint"],
            "snapshot": snapshot}


def snapshot_count_for_root_block(snapshot: dict, root_text: str, block: str) -> int:
    for campaign in snapshot["campaigns"]:
        if str(Path(campaign["root"]).resolve()) == str(Path(root_text).resolve()):
            return campaign["dispatches_by_block"][block]["dispatches"]
    raise ValueError("CAMPAIGN_ROOT_NOT_IN_QUERY_SNAPSHOT")


def assert_no_controller_process(root: Path, ps_output: str | None = None) -> None:
    if ps_output is None:
        result = subprocess.run(["ps", "-axo", "pid=,command="], check=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                timeout=10)
        ps_output = result.stdout
    campaign_roots = {root.resolve()}
    try:
        campaign_config = json.loads((root / "config/campaign.json").read_bytes())
        campaign_roots.update((root / relative).resolve()
                              for relative in campaign_config.get("related_campaign_roots", []))
    except (OSError, ValueError, TypeError):
        raise ValueError("CAMPAIGN_ROOT_CATALOG_UNAVAILABLE")
    script_paths = {str((campaign_root / "python/campaign.py").resolve())
                    for campaign_root in campaign_roots}
    commands = {"prepare", "historical", "references", "verify-local", "freeze-source",
                "verify-archive", "build", "forecast", "usage", "inputs", "input-heads",
                "deploy", "smoke", "readiness", "stress", "calibration", "overhead",
                "qualification", "operator-mapping", "auxiliary", "discovery", "freeze",
                "confirmation", "reserve", "export", "platform", "replay", "report",
                "close", "archive-upload", "archive-rehydrate", "cleanup", "reconcile",
                "faults", "status", "render-journal", "run"}
    this_pid = os.getpid()
    for line in ps_output.splitlines():
        columns = line.strip().split(None, 1)
        if len(columns) != 2:
            continue
        try:
            pid = int(columns[0])
        except ValueError:
            continue
        command = columns[1]
        if pid == this_pid:
            continue
        try:
            argv = __import__("shlex").split(command)
        except ValueError:
            argv = command.split()
        for index, token in enumerate(argv[:-1]):
            script_token = token.replace("\\\\", "/")
            is_campaign_script = (script_token in script_paths
                                  or script_token == "python/campaign.py"
                                  or script_token.endswith("/python/campaign.py")
                                  or script_token == "campaign.py")
            action = argv[index + 1].lstrip("-")
            # Match executed CLI shapes only; source greps, compilation and test
            # commands mention campaign.py as an operand but have no action token.
            if is_campaign_script and action in commands:
                raise ValueError("ACTIVE_QUERY_CONTROLLER_PROCESS_PRESENT")


def shared_lock(admission):
    path = admission._shared_lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        raise RuntimeError("SHARED_DISPATCH_LOCK_BUSY")
    return handle


def validate_static_inputs() -> tuple[dict, dict, dict]:
    receipt = json.loads((PREP / "preparation-receipt.json").read_bytes())
    plan_raw = (PREP / "job-plan.json").read_bytes()
    plan = json.loads(plan_raw)
    if (receipt.get("status") != "PREPARED_LOCAL_ONLY" or receipt.get("invoke_performed") is not False
            or receipt.get("s3_mutations") != 0 or receipt.get("lambda_mutations") != 0
            or receipt.get("package_sha256") != EXPECTED_PACKAGE_SHA
            or sha(plan_raw) != receipt.get("job_plan_sha256")
            or plan.get("session_id") != receipt.get("session_id") or len(plan.get("jobs", [])) != 1
            or plan["jobs"][0].get("mode") != "ANALYSIS"
            or plan["jobs"][0]["manifest"].get("block") == "reserve"):
        raise ValueError("PILOT_PREPARATION_INVALID_OR_NOT_NONRESERVE")
    inspection_raw = INSPECTION.read_bytes()
    if sha(inspection_raw) != EXPECTED_INSPECTION_SHA:
        raise ValueError("DEPLOYMENT_INSPECTION_HASH_MISMATCH")
    inspection = json.loads(inspection_raw)
    published = inspection.get("function", {}).get("published_version_1", {})
    if (inspection.get("package_sha256") != EXPECTED_PACKAGE_SHA
            or inspection.get("review_receipt_sha256") != EXPECTED_DEPLOYMENT_REVIEW_SHA
            or inspection.get("lambda_invocations") != 0 or inspection.get("mutations") != 0
            or published.get("version") != "1" or published.get("state") != "Active"
            or published.get("code_sha256_base64") != inspection.get("function", {}).get("code_sha256_base64")):
        raise ValueError("DEPLOYED_FUNCTION_INSPECTION_INVALID")
    stop_raw = STOP_REQUEST.read_bytes()
    if sha(stop_raw) != EXPECTED_STOP_REQUEST_SHA:
        raise ValueError("STOP_REQUEST_CHANGED")
    stop = json.loads(stop_raw)
    ack_path = STOP_ACK
    if not ack_path.exists():
        # Recover safely after a crash between archiving the exact bytes and
        # completing the stop/freeze receipts. Never reconstruct or normalize.
        ack_path = CONTROL_HISTORY / f"stop-resumed.json.{EXPECTED_STOP_ACK_SHA}.json"
    ack_raw = ack_path.read_bytes()
    ack = json.loads(ack_raw)
    if (ack.get("operation") != "RESUME_AFTER_REVIEW"
            or ack.get("stop_request_sha256") != EXPECTED_STOP_REQUEST_SHA
            or stop.get("campaign_id") != EXPECTED_CAMPAIGN
            or stop.get("operation") != "STOP_AFTER_CURRENT_ATTEMPT"):
        raise ValueError("CURRENT_STOP_ACK_NOT_MATCHED")
    if sha(ack_raw) != EXPECTED_STOP_ACK_SHA:
        raise ValueError("STOP_ACK_HASH_MISMATCH")
    return {"receipt": receipt, "plan": plan, "plan_sha256": sha(plan_raw)}, inspection, {
        "request_sha256": sha(stop_raw), "ack_bytes": ack_raw, "ack_sha256": sha(ack_raw)}


def verify_root_authorization(path: Path, expected_sha: str, plan_info: dict,
                             inspection_sha: str, ack_sha: str, ledger: dict) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError("ROOT_AUTHORIZATION_MISSING")
    raw = path.read_bytes()
    if sha(raw) != expected_sha:
        raise ValueError("ROOT_AUTHORIZATION_HASH_MISMATCH")
    approval = json.loads(raw)
    required = {"status": "APPROVED", "action": "FINALIZE_QUERY_DISPATCH_CLOSE_AND_REFRESH_REVIEW",
                "session_id": plan_info["receipt"]["session_id"],
                "job_plan_sha256": plan_info["plan_sha256"],
                "package_sha256": EXPECTED_PACKAGE_SHA,
                "inspection_sha256": inspection_sha,
                "finalizer_source_sha256": file_sha(HERE / "finalize_admission.py"),
                "stop_ack_sha256": ack_sha,
                "query_dispatches_at_review": ledger["dispatches"],
                "query_ledger_fingerprint": ledger["snapshot_fingerprint"],
                "combined_dispatches_at_review": ledger["snapshot"]["combined_dispatches"],
                "allow_operational_stop": True,
                "allow_generation_scoped_query_close": True}
    if any(approval.get(key) != value for key, value in required.items()):
        raise ValueError("ROOT_AUTHORIZATION_SCOPE_MISMATCH")
    return approval


def archive_resume_ack(ack_info: dict) -> dict:
    raw = ack_info["ack_bytes"]
    digest = ack_info["ack_sha256"]
    destination = CONTROL_HISTORY / f"stop-resumed.json.{digest}.json"
    CONTROL_HISTORY.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        if destination.is_symlink() or destination.read_bytes() != raw:
            raise ValueError("CONTENT_ADDRESSED_STOP_ACK_COLLISION")
    else:
        write_new(destination, raw)
    if STOP_ACK.exists():
        if STOP_ACK.is_symlink() or STOP_ACK.read_bytes() != raw:
            raise ValueError("ACTIVE_STOP_ACK_CHANGED_DURING_FINALIZATION")
        STOP_ACK.unlink()
        fsync_dir(STOP_ACK.parent)
    return {"path": str(destination.relative_to(ROOT)), "sha256": digest,
            "bytes": len(raw), "byte_identical": destination.read_bytes() == raw,
            "active_acknowledgement_removed": not STOP_ACK.exists()}


def call_active_stop_requested() -> dict:
    module = load_module("active_capture_controller_for_stop_check", ROOT / "python/controller.py")
    config = json.loads((ROOT / "config/campaign.json").read_bytes())
    observed = module.stop_requested(ROOT, config)
    expected = {"path": "evidence/control/stop-request.json",
                "sha256": EXPECTED_STOP_REQUEST_SHA, "state": "STOP_REQUESTED"}
    if observed != expected:
        raise ValueError("ACTIVE_CONTROLLER_STOP_GATE_NOT_STOP_REQUESTED")
    return observed


def make_freeze_receipt(*, authorization: dict, plan_info: dict, ledger: dict,
                        stop_ack_archive: dict, stop_state: dict) -> dict:
    snapshot = ledger["snapshot"]
    config, config_sha = load_admission().read_config(ROOT / "config/campaign.json", current=True)
    controller_sha = file_sha(ROOT / "python/controller.py")
    return {
        "schema_version": 1, "status": "APPROVED", "operation": "QUERY_DISPATCH_CLOSED",
        "approval_basis": "root executed the hash-bound finalizer authorization",
        "root_authorization_sha256": authorization["_sha256"],
        "campaign_id": config["campaign_id"], "campaign_config_sha256": config_sha,
        "controller_source_sha256": controller_sha,
        "scope": "current campaign config and controller source generation only; expires when a new combined-ledger bridge is installed",
        "no_future_query_dispatches": True,
        "query_dispatches_at_close": ledger["dispatches"],
        "query_terminal_dispatches_at_close": ledger["settled_dispatches"],
        "query_ledger_proofs": ledger["ledger_proofs"],
        "snapshot_fingerprint": snapshot["snapshot_fingerprint"],
        "snapshot_analysis_dispatches": snapshot["analysis_dispatches"],
        "snapshot_combined_dispatches": snapshot["combined_dispatches"],
        "operational_stop": stop_state,
        "deactivated_resume_acknowledgement": stop_ack_archive,
        "created_utc_ns": time.time_ns(),
    }


def refreshed_review(plan_info: dict, inspection: dict, inspection_sha: str,
                     freeze_path: Path, freeze_sha: str, snapshot: dict) -> dict:
    review = json.loads((PREP / "root-review-template.json").read_bytes())
    published = inspection["function"]["published_version_1"]
    package = json.loads((DEPLOY / "package/build-receipt.json").read_bytes())
    review.update({
        "status": "PENDING_ROOT_REVIEW", "session_id": plan_info["receipt"]["session_id"],
        "job_plan_sha256": plan_info["plan_sha256"],
        "function_name": published["function_name"],
        "function_arn": f"arn:aws:lambda:{inspection['region']}:{inspection['account']}:function:{published['function_name']}:{published['version']}",
        "published_function_version": published["version"],
        "package_sha256": package["package_sha256"],
        "source_manifest_sha256": package["source_manifest_sha256"],
        "dependency_lock_sha256": package["dependency_lock_sha256"],
        "deployment_config_sha256": package["deployment_config_sha256"],
        "build_receipt_sha256": file_sha(DEPLOY / "package/build-receipt.json"),
        "workflow_scripts": package["workflow_scripts"],
        "snapshot_query_dispatches": snapshot["query_dispatches"],
        "snapshot_analysis_dispatches": snapshot["analysis_dispatches"],
        "snapshot_combined_dispatches": snapshot["combined_dispatches"],
        "snapshot_fingerprint": snapshot["snapshot_fingerprint"],
        "controller_source_sha256": snapshot["controller_source_sha256"],
        "query_dispatch_freeze_receipt": {"path": str(freeze_path.relative_to(ROOT)), "sha256": freeze_sha},
        "deployment_inspection_proof": {"path": str(INSPECTION.relative_to(ROOT)),
                                         "sha256": inspection_sha,
                                         "state": "Active", "version": published["version"],
                                         "code_sha256_base64": published["code_sha256_base64"]},
        "approval_scope": "one nonreserve e760 trace analysis job; no worker/query invoke; no reserve access",
    })
    return review


def validate_candidate_with_admission(review: dict, plan_sha: str) -> None:
    """Exercise deployed admission checks without turning the saved draft approved."""
    admission = load_admission()
    package_bindings = load_module("pilot_runner_for_finalizer", PILOT / "pilot_runner.py")._package_bindings()
    temporary = dict(review)
    temporary["status"] = "APPROVED"  # in-memory validator fixture only; never persisted as approval
    raw = canonical(temporary) + b"\n"
    with tempfile.TemporaryDirectory(prefix="auditor-admission-check-") as directory:
        path = Path(directory) / "candidate.json"
        path.write_bytes(raw)
        admission._load_review(path, sha(raw), package_bindings, plan_sha)


def write_approval_template(path: Path) -> None:
    if path.is_symlink():
        raise ValueError("AUTHORIZATION_TEMPLATE_SYMLINK")
    path = path.resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError("AUTHORIZATION_TEMPLATE_OUTSIDE_REPO")
    plan_raw = (PREP / "job-plan.json").read_bytes()
    plan = json.loads(plan_raw)
    ledger = _ledger_pairs(load_admission())
    ack_source = STOP_ACK if STOP_ACK.exists() else (
        CONTROL_HISTORY / f"stop-resumed.json.{EXPECTED_STOP_ACK_SHA}.json")
    ack_raw = ack_source.read_bytes()
    if sha(ack_raw) != EXPECTED_STOP_ACK_SHA:
        raise ValueError("STOP_ACK_CHANGED_BEFORE_TEMPLATE")
    assert_no_controller_process(ROOT)
    template = {
        "schema_version": 1, "status": "PENDING_ROOT_REVIEW",
        "action": "FINALIZE_QUERY_DISPATCH_CLOSE_AND_REFRESH_REVIEW",
        "campaign_id": EXPECTED_CAMPAIGN, "session_id": plan["session_id"],
        "job_plan_sha256": sha(plan_raw), "package_sha256": EXPECTED_PACKAGE_SHA,
        "inspection_sha256": file_sha(INSPECTION),
        "finalizer_source_sha256": file_sha(HERE / "finalize_admission.py"),
        "stop_ack_sha256": sha(ack_raw),
        "query_dispatches_at_review": ledger["dispatches"],
        "query_ledger_fingerprint": ledger["snapshot_fingerprint"],
        "combined_dispatches_at_review": ledger["snapshot"]["combined_dispatches"],
        "allow_operational_stop": False,
        "allow_generation_scoped_query_close": False,
        "scope": "archive the active resume acknowledgement, activate the existing stop request, and close query dispatches for this generation",
        "query_ledger_proofs": ledger["ledger_proofs"],
        "warning": "Root must inspect current settled query ledgers and change status plus both allow flags only after deciding to execute the local finalizer.",
    }
    write_new(path, canonical(template) + b"\n")


def apply(approval_path: Path, approval_sha: str, output_dir: Path) -> dict:
    admission = load_admission()
    lock = shared_lock(admission)
    try:
        if output_dir.is_symlink():
            raise ValueError("OUTPUT_DIR_SYMLINK")
        output_dir = output_dir.resolve()
        if not output_dir.is_relative_to(ROOT):
            raise ValueError("OUTPUT_DIR_OUTSIDE_REPO_OR_SYMLINK")
        if output_dir.exists() and any(output_dir.iterdir()):
            raise ValueError("FINALIZER_OUTPUT_NOT_EMPTY")
        output_dir.mkdir(parents=True, exist_ok=True)
        plan_info, inspection, ack_info = validate_static_inputs()
        assert_no_controller_process(ROOT)
        ledger = _ledger_pairs(admission)
        approval = verify_root_authorization(approval_path, approval_sha, plan_info,
                                             EXPECTED_INSPECTION_SHA, ack_info["ack_sha256"], ledger)
        stop_archive = archive_resume_ack(ack_info)
        stop_state = call_active_stop_requested()
        freeze = make_freeze_receipt(authorization={**approval, "_sha256": approval_sha},
                                     plan_info=plan_info, ledger=ledger,
                                     stop_ack_archive=stop_archive, stop_state=stop_state)
        freeze_path = output_dir / "query-dispatch-closed.json"
        review_path = output_dir / "root-review-v3.json"
        if freeze_path.exists() or review_path.exists():
            raise ValueError("FINALIZER_OUTPUT_EXISTS")
        freeze_raw = canonical(freeze) + b"\n"
        write_new(freeze_path, freeze_raw)
        review = refreshed_review(plan_info, inspection, EXPECTED_INSPECTION_SHA,
                                  freeze_path, sha(freeze_raw), ledger["snapshot"])
        review_raw = canonical(review) + b"\n"
        write_new(review_path, review_raw)
        validate_candidate_with_admission(review, plan_info["plan_sha256"])
        return {"status": "FINALIZED_PENDING_PILOT_REVIEW", "query_dispatches": ledger["dispatches"],
                "settled_dispatches": ledger["settled_dispatches"],
                "stop_state": stop_state, "ack_archive": stop_archive,
                "freeze_path": str(freeze_path.relative_to(ROOT)), "freeze_sha256": sha(freeze_raw),
                "review_path": str(review_path.relative_to(ROOT)), "review_sha256": sha(review_raw),
                "admission_validation": "PASS_WITH_STATUS_TEMPORARILY_APPROVED_IN_MEMORY_ONLY",
                "aws_calls": 0, "lambda_invokes": 0}
    finally:
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        lock.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write-authorization-template", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--authorization", type=Path)
    parser.add_argument("--authorization-sha256")
    parser.add_argument("--output-dir", type=Path,
                        default=FINAL_DIR / "e760-pilot-finalization-v1")
    args = parser.parse_args()
    if args.write_authorization_template:
        write_approval_template(args.write_authorization_template)
        print(json.dumps({"status": "TEMPLATE_WRITTEN", "path": str(args.write_authorization_template)}))
        return
    if not args.apply or args.authorization is None or args.authorization_sha256 is None:
        parser.error("use --write-authorization-template PATH, or --apply with root authorization and SHA256")
    print(json.dumps(apply(args.authorization, args.authorization_sha256, args.output_dir), indent=2))


if __name__ == "__main__":
    main()
