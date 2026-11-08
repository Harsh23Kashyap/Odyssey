"""Durable, thin orchestration over the frozen CAP command frontdoor."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

import campaign as backend_facade

class OrchestrationRefusal(RuntimeError):
    pass

GATED_COMMANDS = {
    "prepare", "references", "verify-local", "freeze-source", "build", "forecast",
    "inputs", "input-heads", "deploy", "qualification", "operator-mapping", "freeze",
    "report", "close", "archive-upload", "confirmation", "reserve", "readiness",
    "stress", "calibration", "overhead", "faults", "auxiliary", "discovery",
    "model-freeze4", "model-report4", "model-replay4", "model-refit4",
}
SAFE_IDEMPOTENT_NO_ACTION = {"status", "render-journal"}
MAX_PLAN_INPUT_BYTES = 192 * 1024 * 1024


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _durable_create(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        with os.fdopen(fd, "wb", closefd=False) as out:
            out.write(data); out.flush(); os.fsync(out.fileno())
    finally:
        os.close(fd)
    dfd = os.open(path.parent, os.O_RDONLY)
    try: os.fsync(dfd)
    finally: os.close(dfd)


def _create_json(path: Path, value: dict) -> None:
    _durable_create(path, (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode())


def _append_event(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.write(fd, (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode())
        os.fsync(fd)
    finally:
        os.close(fd)
    dfd = os.open(path.parent, os.O_RDONLY)
    try: os.fsync(dfd)
    finally: os.close(dfd)


def _run_lock(root: Path):
    path = root / "evidence/locks/campaign-facade-v3.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise OrchestrationRefusal("ORCHESTRATOR_LOCK_SYMLINK")
    return path.open("a+")


def _input_refs(root: Path, raw: list[str], plan: list[list[str]]) -> list[dict]:
    candidates = {"config/campaign.json", "python/campaign.py", "evidence/source/freeze.json",
                  backend_facade.FROZEN_CAMPAIGN_OBJECT, *backend_facade.FRONTDOOR_PINS.keys()}
    tokens = list(raw)
    for command in plan:
        tokens.extend(command)
    index = 0
    while index < len(tokens):
        value = tokens[index]
        if value in ("--model-runbook", "--manifest", "--aux-model-input-manifest", "--source", "--proof"):
            if index + 1 < len(tokens): candidates.add(tokens[index + 1])
            index += 2
        else:
            index += 1
    refs = []
    for value in sorted(candidates):
        path = Path(value)
        if path.is_absolute():
            try: rel = path.resolve().relative_to(root)
            except ValueError: continue
        else:
            if ".." in path.parts: raise OrchestrationRefusal("PLAN_INPUT_PATH_TRAVERSAL")
            rel = path
        if "sealed-reserve" in rel.parts or rel.parts[:3] == ("evidence", "raw", "reserve.jsonl"):
            raise OrchestrationRefusal("PROTECTED_RESERVE_INPUT_PATH_FORBIDDEN")
        selected = root
        for part in rel.parts:
            selected = selected / part
            if selected.is_symlink(): raise OrchestrationRefusal("PLAN_INPUT_SYMLINK")
        if not selected.is_file(): continue
        if selected.stat().st_size > MAX_PLAN_INPUT_BYTES:
            raise OrchestrationRefusal("PLAN_INPUT_SIZE_CAP:" + rel.as_posix())
        refs.append({"path": rel.as_posix(), "bytes": selected.stat().st_size,
                     "sha256": _sha_file(selected)})
    return refs


def build_plan(root: Path, raw: list[str], backend=None) -> tuple[list[list[str]], list[dict]]:
    root = Path(root).resolve()
    backend = backend or backend_facade.load_frozen_backend(root)
    args = list(raw)
    if "--unseal-receipt" in args or any(x in ("archive-rehydrate", "cleanup") for x in args):
        raise OrchestrationRefusal("UNSEAL_REHYDRATE_OR_CLEANUP_FORBIDDEN")
    if "--proof" in args and (not args or args[0] != "reconcile" or "--block" not in args
                              or args[args.index("--block") + 1:args.index("--block") + 2] == ["reserve"]):
        raise OrchestrationRefusal("PROOF_ARGUMENT_ONLY_FOR_NONRESERVE_RECONCILE")
    if args and args[0] == "export":
        if "--block" in args:
            p = args.index("--block")
            if p + 1 < len(args) and args[p + 1] == "reserve":
                raise OrchestrationRefusal("RESERVE_EXPORT_FORBIDDEN")
    if "--block" in args:
        p = args.index("--block")
        selected = args[p + 1] if p + 1 < len(args) else None
        if selected == "reserve" and "--sealed-reserve" not in args:
            raise OrchestrationRefusal("RESERVE_REQUIRES_EXPLICIT_SEALED_SCOPE")
    if args and args[0] == "reserve" and "--sealed-reserve" not in args:
        raise OrchestrationRefusal("RESERVE_REQUIRES_EXPLICIT_SEALED_SCOPE")
    from operations import resolve_command_alias
    from model_production_adapter.cli import frontdoor_plan
    import operations
    import model_production_adapter.cli as adapter_cli
    backend_source = Path(getattr(backend, "__file__", Path(__file__).resolve().parents[3] / "python/campaign.py")).resolve()
    backend_root = backend_source.parents[1]
    for module, rel in ((operations, "python/operations.py"),
                        (adapter_cli, "python/model_production_adapter/cli.py")):
        expected = backend_facade.FRONTDOOR_PINS[rel]
        if (Path(module.__file__).resolve() != (backend_root / rel).resolve()
                or _sha_file(Path(module.__file__)) != expected):
            raise OrchestrationRefusal("FRONTDOOR_SOURCE_PIN_MISMATCH:" + rel)
    try:
        plan = frontdoor_plan(args, root, resolve_command_alias)
    except Exception as error:
        raise OrchestrationRefusal("FROZEN_FRONTDOOR_REJECTED:" + type(error).__name__ + ":" + str(error)) from None
    if not plan:
        raise OrchestrationRefusal("EMPTY_FRONTDOOR_PLAN")
    for command in plan:
        if not command: raise OrchestrationRefusal("EMPTY_COMMAND")
        has_reserve = command[0] == "reserve" or command[0] == "platform" and "--block" in command and command[command.index("--block") + 1] == "reserve"
        if has_reserve and "--sealed-reserve" not in command:
            raise OrchestrationRefusal("FRONTDOOR_DROPPED_SEALED_RESERVE_SCOPE")
        if "--unseal-receipt" in command:
            raise OrchestrationRefusal("UNSEAL_ARGUMENT_FORBIDDEN")
        if "--proof" in command and (command[0] != "reconcile" or "--block" not in command
                                     or command[command.index("--block") + 1] == "reserve"):
            raise OrchestrationRefusal("PROOF_ARGUMENT_ONLY_FOR_NONRESERVE_RECONCILE")
        if command[0] == "export" and "--block" in command and command[command.index("--block") + 1] == "reserve":
            raise OrchestrationRefusal("RESERVE_EXPORT_FORBIDDEN")
    return plan, _input_refs(root, args, plan)


def _gate_name(command: list[str]) -> str | None:
    name = command[0]
    if name == "platform" and "--block" in command:
        return "platform-" + command[command.index("--block") + 1]
    return {"model-freeze4": "freeze", "model-report4": "report",
            "model-replay4": "model-replay4", "model-refit4": "model-refit4"}.get(name, name if name in GATED_COMMANDS else None)


def _gate_snapshot(root: Path, gate_name: str, backend) -> dict:
    path = backend.gate_path(root, gate_name)
    if path.is_symlink(): raise OrchestrationRefusal("GATE_SYMLINK:" + gate_name)
    rel = path.absolute().relative_to(root).as_posix()
    safe = backend_facade._safe_path(root, rel)
    backend.require_gate(root, gate_name)
    if not safe.is_file(): raise OrchestrationRefusal("VERIFIED_GATE_MISSING:" + gate_name)
    return {"name": gate_name, "path": rel, "bytes": safe.stat().st_size, "sha256": _sha_file(safe)}


def _action_receipt_ref(root: Path, action_id: str | None) -> dict | None:
    if not isinstance(action_id, str) or not re.fullmatch(r"[0-9a-f]{32}", action_id):
        return None
    path = backend_facade._safe_path(root, "evidence/actions/" + action_id + "/terminal.json")
    if not path.is_file(): return None
    raw = path.read_bytes()
    if len(raw) > MAX_PLAN_INPUT_BYTES: raise OrchestrationRefusal("CHILD_PUBLIC_RECEIPT_SIZE_CAP")
    try: value = json.loads(raw)
    except json.JSONDecodeError: raise OrchestrationRefusal("CHILD_PUBLIC_RECEIPT_INVALID") from None
    if value.get("action_id") != action_id or value.get("status") not in ("SUCCEEDED", "FAILED", "INTERRUPTED"):
        raise OrchestrationRefusal("CHILD_PUBLIC_RECEIPT_IDENTITY")
    return {"path": path.resolve().relative_to(root).as_posix(), "bytes": len(raw),
            "sha256": _sha_bytes(raw), "action_id": action_id, "status": value["status"],
            "sensitivity": value.get("sensitivity")}


def _parse_child_result(stdout) -> dict:
    if isinstance(stdout, bytes): stdout = stdout.decode("utf-8", errors="replace")
    if not isinstance(stdout, str) or len(stdout.encode()) > 4 * 1024 * 1024:
        return {}
    for line in reversed(stdout.splitlines()):
        try: value = json.loads(line)
        except json.JSONDecodeError: continue
        if isinstance(value, dict): return {k: value.get(k) for k in ("action_id", "status", "command") if k in value}
    return {}


def _gate_for_step(command: list[str], alias: bool) -> str | None:
    gate = _gate_name(command)
    return gate if alias or gate is not None else None


def _verify_prior_step(root, command, terminal, backend, validator):
    if terminal.get("status") != "SUCCEEDED":
        raise OrchestrationRefusal("PRIOR_CHILD_TERMINAL_NOT_SUCCESSFUL")
    if terminal.get("route") == "EXACT_HISTORICAL_STRESS_ACCOUNTING":
        proof = validator()
        if proof != terminal.get("proof"):
            raise OrchestrationRefusal("PRIOR_HISTORICAL_STRESS_PROOF_CHANGED")
        return
    gate = terminal.get("gate")
    if gate:
        current = _gate_snapshot(root, gate["name"], backend)
        if current != gate: raise OrchestrationRefusal("PRIOR_STEP_GATE_BINDING_CHANGED")
        return
    action = terminal.get("child_action_receipt")
    if action:
        path = backend_facade._safe_path(root, action["path"])
        if not path.is_file() or path.stat().st_size != action["bytes"] or _sha_file(path) != action["sha256"]:
            raise OrchestrationRefusal("PRIOR_CHILD_RECEIPT_CHANGED")
        return
    if command and command[0] in SAFE_IDEMPOTENT_NO_ACTION:
        return
    raise OrchestrationRefusal("PRIOR_CHILD_COMPLETION_UNVERIFIABLE")


def _refuse_new_run_while_prior_outcome_unknown(root):
    base = backend_facade._safe_path(root, "evidence/orchestrations/v3")
    if not base.exists(): return
    runs = [path for path in base.iterdir() if path.is_dir() and not path.is_symlink()]
    if len(runs) > 4096: raise OrchestrationRefusal("ORCHESTRATION_RUN_COUNT_CAP")
    for run_dir in runs:
        started = run_dir / "started.json"
        terminal = run_dir / "terminal.json"
        if not started.is_file() or started.is_symlink():
            raise OrchestrationRefusal("ORCHESTRATION_DIRECTORY_WITHOUT_START")
        if not terminal.exists():
            raise OrchestrationRefusal("UNRESOLVED_PRIOR_RUN_REQUIRES_EXPLICIT_RESUME:" + run_dir.name)
        if terminal.is_symlink(): raise OrchestrationRefusal("ORCHESTRATION_TERMINAL_SYMLINK")


def run_plan(root: Path, raw: list[str], *, executor=None, backend=None,
             resume_run_id: str | None = None, historical_validator=None) -> dict:
    root = Path(root).resolve()
    backend = backend or backend_facade.load_frozen_backend(root)
    plan, inputs = build_plan(root, raw, backend=backend)
    alias = bool(raw and raw[0] == "run")
    validator = historical_validator or (lambda: backend_facade.validate_historical_stress(root, backend))
    envelope = {"root": str(root), "argv": list(raw), "commands": plan, "inputs": inputs,
                "backend_campaign_sha256": backend_facade.FROZEN_CAMPAIGN_SHA256}
    plan_sha = _sha_bytes(json.dumps(envelope, sort_keys=True, separators=(",", ":")).encode())
    if resume_run_id:
        if not re.fullmatch(r"[0-9a-f]{32}", resume_run_id): raise OrchestrationRefusal("RESUME_ID_FORMAT")
        run_id = resume_run_id
        run_dir = backend_facade._safe_path(root, "evidence/orchestrations/v3/" + run_id)
        start_path = backend_facade._safe_path(root, "evidence/orchestrations/v3/" + run_id + "/started.json")
        if not start_path.is_file(): raise OrchestrationRefusal("RESUME_START_MISSING")
        started = json.loads(start_path.read_bytes())
        if started.get("plan_sha256") != plan_sha: raise OrchestrationRefusal("RESUME_PLAN_CHANGED")
    else:
        _refuse_new_run_while_prior_outcome_unknown(root)
        run_id = uuid.uuid4().hex
        run_dir = backend_facade._safe_path(root, "evidence/orchestrations/v3/" + run_id)
        run_dir.mkdir(parents=True, exist_ok=False)
        started = {"schema_version": 1, "run_id": run_id, "status": "STARTED",
                   "started_utc_ns": time.time_ns(), "plan_sha256": plan_sha, "plan": envelope}
        _create_json(run_dir / "started.json", started)
        _append_event(run_dir / "events.jsonl", {"run_id": run_id, "event": "STARTED", "plan_sha256": plan_sha})
    event_path = backend_facade._safe_path(root, "evidence/orchestrations/v3/" + run_id + "/events.jsonl")
    terminal_run = backend_facade._safe_path(root, "evidence/orchestrations/v3/" + run_id + "/terminal.json")
    step_dir = backend_facade._safe_path(root, "evidence/orchestrations/v3/" + run_id + "/steps")
    if resume_run_id and terminal_run.exists():
        prior_run = json.loads(terminal_run.read_bytes())
        if prior_run.get("status") != "SUCCEEDED": raise OrchestrationRefusal("PRIOR_RUN_NOT_SUCCESSFUL")
    observations = []
    gate_before_child = None
    for index, command in enumerate(plan):
        step = f"{index:03d}"
        started_path = backend_facade._safe_path(root, "evidence/orchestrations/v3/" + run_id + "/steps/" + step + ".started.json")
        finished_path = backend_facade._safe_path(root, "evidence/orchestrations/v3/" + run_id + "/steps/" + step + ".terminal.json")
        gate_name = _gate_for_step(command, alias)
        special_stress = (alias and gate_name == "platform-stress")
        gate_path = backend_facade._safe_path(root, "evidence/gates/platform-stress.json") if special_stress else None
        special = bool(gate_path and gate_path.is_file() and not gate_path.is_symlink()
                       and _sha_file(gate_path) == backend.HISTORICAL_STRESS_GATE_SHA256)

        if started_path.exists():
            if not finished_path.is_file():
                raise OrchestrationRefusal("UNKNOWN_CHILD_OUTCOME_NO_AUTORETRY:" + step)
            prior = json.loads(finished_path.read_bytes())
            if prior.get("command") != command or prior.get("plan_sha256") != plan_sha:
                raise OrchestrationRefusal("PRIOR_STEP_COMMAND_CHANGED")
            _verify_prior_step(root, command, prior, backend, validator)
            observations.append({"step": index, "status": "PRIOR_TERMINAL_REVALIDATED_AND_SKIPPED"})
            continue
        if finished_path.exists(): raise OrchestrationRefusal("TERMINAL_WITHOUT_START")

        _create_json(started_path, {"schema_version": 1, "run_id": run_id,
                                    "step": index, "status": "STARTED",
                                    "started_utc_ns": time.time_ns(),
                                    "plan_sha256": plan_sha, "command": command,
                                    "sealed_scope": "--sealed-reserve" in command})
        _append_event(event_path, {"run_id": run_id, "step": index, "event": "STEP_STARTED"})
        if special:
            try:
                proof = validator()
            except Exception as error:
                terminal = {"schema_version": 1, "run_id": run_id, "step": index,
                            "status": "FAILED", "completed_utc_ns": time.time_ns(),
                            "plan_sha256": plan_sha, "command": command,
                            "reason": type(error).__name__ + ":" + str(error)}
                _create_json(finished_path, terminal)
                _append_event(event_path, {"run_id": run_id, "step": index, "event": "STEP_FAILED", "reason": "historical-stress-proof"})
                _create_json(terminal_run, {"schema_version": 1, "run_id": run_id,
                    "status": "FAILED", "completed_utc_ns": time.time_ns(),
                    "plan_sha256": plan_sha, "failed_step": index})
                raise OrchestrationRefusal("HISTORICAL_STRESS_PROOF_FAILED_STOP:" + str(error)) from None
            terminal = {"schema_version": 1, "run_id": run_id, "step": index,
                        "status": "SUCCEEDED", "completed_utc_ns": time.time_ns(),
                        "plan_sha256": plan_sha, "command": command,
                        "route": "EXACT_HISTORICAL_STRESS_ACCOUNTING", "proof": proof}
            _create_json(finished_path, terminal)
            _append_event(event_path, {"run_id": run_id, "step": index, "event": "HISTORICAL_STRESS_ACCOUNTED_NOT_GATE_PASSED"})
            observations.append({"step": index, "status": terminal["route"]})
            continue

        if executor is None:
            argv = [sys.executable, str(root / "python/campaign.py"), *command]
            def execute_child(cmd):
                proc = subprocess.run([sys.executable, str(root / "python/campaign.py"), *cmd],
                                      cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
                return {"returncode": proc.returncode, "stdout": proc.stdout,
                        "stderr_bytes": len(proc.stderr)}
            current_executor = execute_child
        else:
            current_executor = executor
        try:
            child = current_executor(command)
        except Exception:
            _append_event(event_path, {"run_id": run_id, "step": index, "event": "CHILD_OUTCOME_UNKNOWN_NO_AUTORETRY"})
            raise
        if isinstance(child, int): child = {"returncode": child}
        if not isinstance(child, dict) or type(child.get("returncode")) is not int:
            _append_event(event_path, {"run_id": run_id, "step": index, "event": "CHILD_OUTCOME_UNKNOWN_NO_AUTORETRY"})
            raise OrchestrationRefusal("CHILD_EXECUTOR_RESULT_INVALID")
        parsed = _parse_child_result(child.get("stdout", b""))
        action_id = child.get("action_id") or parsed.get("action_id")
        gate_snapshot = None
        failure = None
        if child["returncode"] != 0:
            failure = "CHILD_EXIT_NONZERO:" + str(child["returncode"])
        elif gate_name is not None:
            try: gate_snapshot = _gate_snapshot(root, gate_name, backend)
            except Exception as error: failure = "GATE_CHECK_FAILED:" + type(error).__name__
        child_ref = None
        if action_id:
            try: child_ref = _action_receipt_ref(root, action_id)
            except Exception as error: failure = failure or ("CHILD_RECEIPT_INVALID:" + type(error).__name__)
            if child_ref and child_ref.get("status") != "SUCCEEDED":
                failure = failure or "CHILD_ACTION_RECEIPT_NOT_SUCCESSFUL"
        status = "SUCCEEDED" if failure is None else "FAILED"
        terminal = {"schema_version": 1, "run_id": run_id, "step": index,
                    "status": status, "completed_utc_ns": time.time_ns(),
                    "plan_sha256": plan_sha, "command": command,
                    "child_exit_code": child["returncode"],
                    "child_action_receipt": child_ref, "gate": gate_snapshot,
                    "sensitivity": "SEALED_RESERVE" if "--sealed-reserve" in command else "PUBLIC"}
        if failure: terminal["failure"] = failure
        _create_json(finished_path, terminal)
        _append_event(event_path, {"run_id": run_id, "step": index,
            "event": "STEP_" + status, "child_exit_code": child["returncode"]})
        if failure:
            _create_json(terminal_run, {"schema_version": 1, "run_id": run_id,
                "status": "FAILED", "completed_utc_ns": time.time_ns(),
                "plan_sha256": plan_sha, "failed_step": index, "reason": failure})
            raise OrchestrationRefusal(failure)
        if gate_snapshot is None and child_ref is None and command[0] not in SAFE_IDEMPOTENT_NO_ACTION:
            _append_event(event_path, {"run_id": run_id, "step": index,
                "event": "SUCCESS_UNVERIFIABLE_CHILD_NO_AUTORETRY"})
            _create_json(terminal_run, {"schema_version": 1, "run_id": run_id,
                "status": "FAILED", "completed_utc_ns": time.time_ns(),
                "plan_sha256": plan_sha, "failed_step": index,
                "reason": "CHILD_SUCCESS_HAS_NO_GATE_OR_ACTION_RECEIPT"})
            raise OrchestrationRefusal("CHILD_SUCCESS_HAS_NO_GATE_OR_ACTION_RECEIPT")
        observations.append({"step": index, "status": "CHILD_SUCCEEDED",
                             "gate": gate_snapshot, "action_id": action_id})

    if not terminal_run.exists():
        _create_json(terminal_run, {"schema_version": 1, "run_id": run_id,
            "status": "SUCCEEDED", "completed_utc_ns": time.time_ns(),
            "plan_sha256": plan_sha, "step_count": len(plan)})
        _append_event(event_path, {"run_id": run_id, "event": "RUN_SUCCEEDED", "step_count": len(plan)})
    return {"run_id": run_id, "status": "SUCCEEDED", "plan_sha256": plan_sha,
            "step_count": len(plan), "observations": observations,
            "receipt_directory": run_dir.relative_to(root).as_posix()}


def main(argv=None):
    import argparse
    args = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description="Versioned durable facade over frozen CAP CLI")
    parser.add_argument("--root", type=Path)
    parser.add_argument("--execute", action="store_true", help="Execute planned CAP children")
    parser.add_argument("--resume", metavar="RUN_ID")
    opts, raw = parser.parse_known_args(args)
    root = (opts.root or Path(__file__).resolve().parents[3]).resolve()
    backend = backend_facade.load_frozen_backend(root)
    if not raw:
        parser.error("a frozen CAP command or alias is required")
    if opts.root is not None:
        raw = [raw[0], "--root", str(root), *raw[1:]]
    if not opts.execute:
        plan, refs = build_plan(root, raw, backend=backend)
        print(json.dumps({"status": "PLAN_ONLY_NO_CHILD_COMMANDS",
                          "commands": plan, "input_refs": refs}, sort_keys=True))
        return 0
    lock_path = root / "evidence/locks/campaign-facade-v3.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    if lock_path.is_symlink(): raise OrchestrationRefusal("ORCHESTRATOR_LOCK_SYMLINK")
    with lock_path.open("a+") as lock:
        try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError: raise OrchestrationRefusal("ANOTHER_FACADE_OPERATION_ACTIVE") from None
        result = run_plan(root, raw, backend=backend, resume_run_id=opts.resume)
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
