#!/usr/bin/env python3
"""Versioned orchestration facade candidate; frozen CAP backend is unchanged."""
from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

FROZEN_CAMPAIGN_SHA256 = "3e65a33fa6f0d8795ae8c1909d1ae5764afbf10bd3c1061edb3b671f59a9ba7a"
FROZEN_CAMPAIGN_BYTES = 110982
FROZEN_CAMPAIGN_OBJECT = "evidence/source/objects/3e65a33fa6f0d8795ae8c1909d1ae5764afbf10bd3c1061edb3b671f59a9ba7a"
SOURCE_FREEZE_MANIFEST_SHA256 = "75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5"
SOURCE_FREEZE_MANIFEST_BYTES = 15147700
HISTORICAL_STRESS_GATE_SHA256 = "f95c1ec9668cacdc6f1ffe588c6457fbf6668a270cbc148fd79d78a9e327426f"
STRESS_PROOF_BODY_SLICE = (4, 9)
STRESS_PROOF_SPAN = (1074, 1118)
EXPECTED_STRESS_MODE = "EXPECTED_FAILURES_ACCOUNTED_WITH_PLATFORM_INCOMPLETE_NOT_ADMITTED"
EXPECTED_MISSING_IDS = sorted(("293e760b-cb6c-488c-b47c-6ce668e4e133",
                              "454ca257-7203-4b2c-8cc2-387d2dc832c9"))
FRONTDOOR_PINS = {
    "python/operations.py": "c163a9c82294f011e5458ac0eb34e1f876a32d3988a0358a3f18afffdded713d",
    "python/model_production_adapter/cli.py": "c8723d835410903538286c440bf044a8eddb4bd78d3309d920c2a3201c0f1a10",
    "python/expected_failure_accounting.py": "84bfcc6d57e2f885a69a4e7c141829ac5f61e6c1a2420a24a6af0013d2512b8a",
}
SAFE_COMMANDS = {"readiness", "stress", "platform", "calibration", "overhead", "faults", "operator-mapping", "qualification"}


class Refusal(RuntimeError):
    pass


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _safe_path(root: Path, relative: str) -> Path:
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts:
        raise Refusal("UNSAFE_BACKEND_PATH")
    path = root
    for part in rel.parts:
        path = path / part
        if path.is_symlink():
            raise Refusal("BACKEND_PATH_SYMLINK")
    return path


def verify_frozen_python_closure(root: Path) -> dict:
    """Bind every Python runtime module to the immutable source-freeze index."""
    root = Path(root).resolve()
    manifest_path = _safe_path(root, "evidence/source/freeze.json")
    if (not manifest_path.is_file()
            or manifest_path.stat().st_size != SOURCE_FREEZE_MANIFEST_BYTES
            or file_sha256(manifest_path) != SOURCE_FREEZE_MANIFEST_SHA256):
        raise Refusal("SOURCE_FREEZE_MANIFEST_PIN_MISMATCH")
    try:
        manifest = json.loads(manifest_path.read_bytes())
    except (json.JSONDecodeError, OSError):
        raise Refusal("SOURCE_FREEZE_MANIFEST_INVALID") from None
    if manifest.get("status") != "FROZEN":
        raise Refusal("SOURCE_FREEZE_NOT_FROZEN")
    python_rows = [row for row in manifest.get("artifacts", [])
                   if isinstance(row, dict) and isinstance(row.get("path"), str)
                   and row["path"].startswith("python/") and row["path"].endswith(".py")]
    if len(python_rows) != 100:
        raise Refusal("FROZEN_PYTHON_CLOSURE_COUNT_CHANGED")
    validated = []
    for row in python_rows:
        relative = row["path"]
        source = _safe_path(root, relative)
        archived = _safe_path(root, row.get("archived_path", ""))
        expected_sha = row.get("sha256")
        expected_bytes = row.get("bytes")
        if (not isinstance(expected_sha, str) or len(expected_sha) != 64
                or type(expected_bytes) is not int or not source.is_file()
                or source.stat().st_size != expected_bytes or file_sha256(source) != expected_sha
                or not archived.is_file() or archived.stat().st_size != expected_bytes
                or file_sha256(archived) != expected_sha):
            raise Refusal("FROZEN_PYTHON_SOURCE_CHANGED:" + relative)
        validated.append(relative)
    campaign_rows = [row for row in python_rows if row["path"] == "python/campaign.py"]
    if len(campaign_rows) != 1 or campaign_rows[0]["sha256"] != FROZEN_CAMPAIGN_SHA256:
        raise Refusal("FROZEN_CAMPAIGN_NOT_IN_SOURCE_FREEZE")
    return {"path": "evidence/source/freeze.json", "bytes": SOURCE_FREEZE_MANIFEST_BYTES,
            "sha256": SOURCE_FREEZE_MANIFEST_SHA256, "python_source_count": len(validated)}


def load_frozen_backend(root: Path):
    root = Path(root).resolve()
    verify_frozen_python_closure(root)
    source = _safe_path(root, "python/campaign.py")
    archived = _safe_path(root, FROZEN_CAMPAIGN_OBJECT)
    if not source.is_file() or not archived.is_file():
        raise Refusal("FROZEN_CAMPAIGN_SOURCE_MISSING")
    if (source.stat().st_size != FROZEN_CAMPAIGN_BYTES
            or archived.stat().st_size != FROZEN_CAMPAIGN_BYTES
            or file_sha256(source) != FROZEN_CAMPAIGN_SHA256
            or file_sha256(archived) != FROZEN_CAMPAIGN_SHA256):
        raise Refusal("FROZEN_CAMPAIGN_SOURCE_PIN_MISMATCH")
    for relative, expected in FRONTDOOR_PINS.items():
        pinned = _safe_path(root, relative)
        if not pinned.is_file() or file_sha256(pinned) != expected:
            raise Refusal("FRONTDOOR_SOURCE_PIN_MISMATCH:" + relative)
    python_dir = str((root / "python").resolve())
    if python_dir not in sys.path:
        sys.path.insert(0, python_dir)
    name = "_frozen_campaign_" + FROZEN_CAMPAIGN_SHA256[:16]
    spec = importlib.util.spec_from_file_location(name, source)
    if spec is None or spec.loader is None:
        raise Refusal("FROZEN_CAMPAIGN_IMPORT_SPEC")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if Path(module.__file__).resolve() != source.resolve():
        raise Refusal("FROZEN_CAMPAIGN_MODULE_ORIGIN")
    return module


def _extract_stress_proof(module, source_bytes: bytes):
    if hashlib.sha256(source_bytes).hexdigest() != FROZEN_CAMPAIGN_SHA256:
        raise Refusal("FROZEN_CAMPAIGN_SOURCE_PIN_MISMATCH")
    tree = ast.parse(source_bytes, filename=module.__file__)
    functions = [node for node in tree.body
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                 and node.name == "qualification_platform_evidence"]
    if len(functions) != 1:
        raise Refusal("STRESS_PROOF_FUNCTION_SHAPE")
    body = functions[0].body
    start, end = STRESS_PROOF_BODY_SLICE
    if len(body) < end:
        raise Refusal("STRESS_PROOF_BODY_TOO_SHORT")
    selected = body[start:end]
    if ((selected[0].lineno, selected[-1].end_lineno) != STRESS_PROOF_SPAN
            or not isinstance(selected[0], ast.Assign)
            or not isinstance(selected[-1], ast.If)):
        raise Refusal("STRESS_PROOF_AST_SPAN_CHANGED")
    return ast.Module(body=selected, type_ignores=[])


def validate_historical_stress(root: Path, module=None) -> dict:
    """Execute the exact pinned production AST branch; return only metadata."""
    root = Path(root).resolve()
    backend = module or load_frozen_backend(root)
    # This may only account for historical platform capture after ordinary
    # stress terminality has independently passed its current gate.
    backend.require_gate(root, "stress")
    source = _safe_path(root, "python/campaign.py")
    trusted_gate = _safe_path(root, "evidence/gates/platform-stress.json")
    trusted_receipt = _safe_path(root, backend.HISTORICAL_STRESS_RECEIPT_PATH)
    if not trusted_gate.is_file() or not trusted_receipt.is_file():
        raise Refusal("HISTORICAL_STRESS_GATE_OR_RECEIPT_MISSING")
    if (backend.HISTORICAL_STRESS_GATE_SHA256 != HISTORICAL_STRESS_GATE_SHA256
            or file_sha256(trusted_gate) != HISTORICAL_STRESS_GATE_SHA256):
        raise Refusal("NOT_THE_EXACT_HISTORICAL_STRESS_SENTINEL")
    raw = source.read_bytes()
    projected = _extract_stress_proof(backend, raw)
    namespace = dict(vars(backend))
    namespace["root"] = root
    start, end = STRESS_PROOF_BODY_SLICE
    try:
        exec(compile(projected, str(source), "exec"), namespace, namespace)
    except ValueError as error:
        raise Refusal("FROZEN_STRESS_VALIDATOR_REJECTED:" + str(error)) from None
    mode = namespace.get("stress_mode")
    accounting = namespace.get("stress_accounting")
    if mode != EXPECTED_STRESS_MODE or not isinstance(accounting, dict):
        raise Refusal("HISTORICAL_STRESS_ROUTE_NOT_ACCEPTED")
    missing = (accounting.get("platform_completeness_preserved") or {}).get(
        "current_missing_runtime_done_attempts")
    if (accounting.get("status") != "ACCOUNTED_WITH_PLATFORM_INCOMPLETE_NOT_ADMITTED"
            or accounting.get("accounting_complete") is not True
            or len(accounting.get("scientific_accepted_attempt_ids", [])) != 14
            or len(accounting.get("expected_failure_attempts", [])) != 4
            or len(accounting.get("historical_excluded_attempt_ids", [])) != 18
            or accounting.get("platform_gate_eligible") is not False
            or accounting.get("gate_written") is not False
            or accounting.get("scientific_failure_rows_included") is not False
            or missing != EXPECTED_MISSING_IDS):
        raise Refusal("HISTORICAL_STRESS_ACCOUNTING_NOT_EXACT")
    gate_path = namespace.get("gate_path_value")
    if not isinstance(gate_path, Path) or not gate_path.is_file():
        raise Refusal("HISTORICAL_STRESS_GATE_NOT_PRESENT")
    receipt_path = trusted_receipt
    return {
        "status": mode,
        "accounting_complete": True,
        "accepted_count": 14,
        "expected_failure_count": 4,
        "historical_excluded_count": 18,
        "missing_runtime_done_ids": missing,
        "platform_gate_eligible": False,
        "gate_written": False,
        "gate_ref": {"path": "evidence/gates/platform-stress.json",
                      "bytes": trusted_gate.stat().st_size,
                      "sha256": file_sha256(trusted_gate)},
        "receipt_ref": {"path": backend.HISTORICAL_STRESS_RECEIPT_PATH,
                         "bytes": receipt_path.stat().st_size,
                         "sha256": file_sha256(receipt_path)},
        "backend_source_sha256": FROZEN_CAMPAIGN_SHA256,
        "projected_ast_span": {"function": "qualification_platform_evidence",
                                "body_slice": [start, end],
                                "source_lines": list(STRESS_PROOF_SPAN)},
    }


def build_plan(root: Path, raw: list[str], backend=None) -> list[list[str]]:
    if any(token in ("--sealed-reserve", "--unseal-receipt", "--proof")
           or token in ("export", "reserve", "archive-rehydrate", "cleanup") for token in raw):
        raise Refusal("PROTECTED_OR_UNSEAL_OPERATION_FORBIDDEN")
    if "--until" not in raw or raw[raw.index("--until") + 1:raw.index("--until") + 2] != ["qualification"]:
        raise Refusal("CANDIDATE_SUPPORTS_QUALIFICATION_ALIAS_ONLY")
    backend = backend or load_frozen_backend(root)
    backend_source = Path(getattr(backend, "__file__", Path(__file__).resolve().parents[3] / "python/campaign.py")).resolve()
    backend_root = backend_source.parents[1]
    from operations import resolve_command_alias
    from model_production_adapter.cli import frontdoor_plan
    import operations
    import model_production_adapter.cli as adapter_cli
    if (Path(operations.__file__).resolve() != (backend_root / "python/operations.py").resolve()
            or Path(adapter_cli.__file__).resolve() != (backend_root / "python/model_production_adapter/cli.py").resolve()
            or file_sha256(Path(operations.__file__)) != FRONTDOOR_PINS["python/operations.py"]
            or file_sha256(Path(adapter_cli.__file__)) != FRONTDOOR_PINS["python/model_production_adapter/cli.py"]):
        raise Refusal("FRONTDOOR_MODULE_ORIGIN_OR_PIN_MISMATCH")
    plan = frontdoor_plan(raw, root, resolve_command_alias)
    if not plan or any(not command or command[0] not in SAFE_COMMANDS for command in plan):
        raise Refusal("FRONTDOOR_PLAN_OUTSIDE_SAFE_COMMAND_SET")
    return plan


def run_plan(root: Path, raw: list[str], *, executor, backend=None,
             historical_validator=None) -> list[dict]:
    """Orchestrate using normal CAP children; no retries or broad exception handling."""
    root = Path(root).resolve()
    backend = backend or load_frozen_backend(root)
    plan = build_plan(root, raw, backend=backend)
    validator = historical_validator or (lambda: validate_historical_stress(root, backend))
    observations = []
    for command in plan:
        gate_name = ("platform-" + command[command.index("--block") + 1]
                     if command[0] == "platform" and "--block" in command else command[0])
        if gate_name == "platform-stress":
            gate_path = _safe_path(root, "evidence/gates/platform-stress.json")
            if backend.gate_path(root, "platform-stress").resolve() != gate_path.resolve():
                raise Refusal("STRESS_GATE_PATH_BINDING_MISMATCH")
            if gate_path.is_file() and not gate_path.is_symlink() \
                    and file_sha256(gate_path) == backend.HISTORICAL_STRESS_GATE_SHA256:
                proof = validator()
                observations.append({"step": "platform:stress", "status": "EXACT_HISTORICAL_ACCOUNTING_ACCEPTED_NOT_GATE_PASSED",
                                    "proof": proof})
                continue
        status = executor(command)
        if status != 0:
            raise Refusal("CHILD_COMMAND_FAILED:" + command[0] + ":" + str(status))
        backend.require_gate(root, gate_name)
        observations.append({"step": command[0], "status": "CHILD_SUCCEEDED_GATE_VERIFIED"})
    return observations


def main(argv=None):
    raw = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--execute", action="store_true",
                        help="Execute normal child commands; omitted mode is validation-only.")
    args, rest = parser.parse_known_args(raw)
    root = (args.root or Path(__file__).resolve().parents[3]).resolve()
    if args.root is not None:
        rest = ["--root", str(root), *rest]
    backend = load_frozen_backend(root)
    if not args.execute:
        if rest and "--until" in rest:
            plan = build_plan(root, rest, backend=backend)
            print(json.dumps({"status": "PLAN_ONLY_NO_CHILD_COMMANDS", "commands": plan}))
            return 0
        proof = validate_historical_stress(root, backend)
        print(json.dumps({"status": "READ_ONLY_HISTORICAL_STRESS_PROOF_VALIDATED", "proof": proof}))
        return 0

    def child(command):
        return subprocess.run([sys.executable, str(root / "python/campaign.py"), *command],
                              cwd=root, check=False).returncode
    observations = run_plan(root, rest, executor=child, backend=backend)
    print(json.dumps({"status": "ALIAS_PLAN_COMPLETED_WITH_QUALIFICATION_REQUIRED",
                      "observations": observations}))
    return 0


def build_plan(root: Path, raw: list[str], backend=None):
    from orchestrator import build_plan as implementation
    return implementation(root, raw, backend)


def run_plan(root: Path, raw: list[str], *, executor=None, backend=None,
             resume_run_id=None, historical_validator=None):
    from orchestrator import run_plan as implementation
    return implementation(root, raw, executor=executor, backend=backend,
                          resume_run_id=resume_run_id,
                          historical_validator=historical_validator)


def main(argv=None):
    from orchestrator import main as implementation
    return implementation(argv)


if __name__ == "__main__":
    raise SystemExit(main())
