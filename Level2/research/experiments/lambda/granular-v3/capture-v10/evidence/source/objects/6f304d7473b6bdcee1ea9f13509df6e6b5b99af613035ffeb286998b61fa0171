"""File-backed, read-only expected-fault accounting candidate.

The current faults order is configured, but this evaluator requires a real
fault ledger, a platform capture index, dispatch/receipt bodies, and their
cross-links before it accounts any outcomes. It never writes gates or
completeness flags.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import stat
import sys
import types
from typing import Any


SCHEMA = "EXPECTED_FAILURE_ACCOUNTING_CANDIDATE_V4"
STATUS = "ACCOUNTED_WITH_PLATFORM_COMPLETENESS_PRESERVED_NOT_ADMITTED"
CAMPAIGN_ID = "lambda-granular-v3-capture-r10"
CONFIG_REF = ("config/campaign.json", "68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da")
CONTROLLER_REF = ("python/controller.py", "c7714e2d0237d55c452e7b05d4f3ac887f2e9fd4bcc9955daa4b194700cb9f4c")
ORDER_REF = ("evidence/orders/faults.json", "e7ba249728744be50affa4b6107cdd8848548fa3d350720c71b15e54deecc75d")
V2_ACCOUNTING_REF = ("python/expected_failure_accounting.py",
                     "d51dacb7c6881ff987ecf4108cd78da8a6ceda75d778df4913d5b23c50219b44")
BINDING_PATH = "evidence/qualification/current-expected-failure-accounting-v1/fault-capture-binding-v1.json"
LEDGER_PATH = "evidence/raw/faults.jsonl"
MAX_ORDER_BYTES = 1 * 1024 * 1024
MAX_LEDGER_BYTES = 64 * 1024 * 1024
MAX_BINDING_BYTES = 2 * 1024 * 1024
MAX_INDEX_BYTES = 32 * 1024 * 1024
MAX_PLATFORM_OBJECT_BYTES = 64 * 1024 * 1024
MAX_PLATFORM_BYTES_TOTAL = 512 * 1024 * 1024
MAX_PLATFORM_OBJECTS = 20_000
MAX_RECEIPT_BYTES = 64 * 1024 * 1024
MAX_RECEIPTS_TOTAL = 512 * 1024 * 1024
MAX_RECEIPTS_PER_ATTEMPT = 256
MAX_TIMING_BYTES_TOTAL = 32 * 1024 * 1024
HASH_CHUNK_BYTES = 1024 * 1024


class AccountingError(ValueError):
    pass


def need(condition: bool, code: str) -> None:
    if not condition:
        raise AccountingError(code)


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha_file(path: Path, expected_bytes: int | None = None,
             max_bytes: int = MAX_RECEIPT_BYTES) -> tuple[int, str]:
    info = path.lstat()
    need(stat.S_ISREG(info.st_mode), "BOUND_PATH_NOT_REGULAR")
    need(info.st_size <= max_bytes, "BOUND_FILE_SIZE_CAP")
    if expected_bytes is not None:
        need(info.st_size == expected_bytes, "BOUND_FILE_LENGTH_MISMATCH")
    digest = hashlib.sha256()
    count = 0
    with path.open("rb", buffering=0) as stream:
        while True:
            chunk = stream.read(HASH_CHUNK_BYTES)
            if not chunk:
                break
            count += len(chunk)
            need(count <= max_bytes, "BOUND_FILE_SIZE_CAP")
            digest.update(chunk)
    need(count == info.st_size, "BOUND_FILE_CHANGED_DURING_READ")
    return count, digest.hexdigest()


def safe_path(root: Path, relative: str, allowed_prefix: str | None = None) -> Path:
    rel = PurePosixPath(relative)
    need(bool(rel.parts) and not rel.is_absolute() and ".." not in rel.parts,
         "BOUND_PATH_NOT_SAFE_RELATIVE")
    if allowed_prefix is not None:
        need(relative.startswith(allowed_prefix), "BOUND_PATH_OUTSIDE_REQUIRED_PREFIX")
    base = root.resolve()
    current = base
    for part in rel.parts:
        current = current / part
        need(not current.is_symlink(), "BOUND_PATH_SYMLINK")
    try:
        current.resolve(strict=True).relative_to(base)
    except (OSError, ValueError):
        raise AccountingError("BOUND_PATH_ESCAPES_ROOT_OR_MISSING") from None
    need(current.is_file(), "BOUND_FILE_MISSING")
    return current


def check_ref(root: Path, ref: dict, *, expected_path: str | None = None,
              allowed_prefix: str | None = None, max_bytes: int = MAX_RECEIPT_BYTES) -> tuple[Path, bytes]:
    need(isinstance(ref, dict), "FILE_REF_NOT_OBJECT")
    relative = ref.get("path")
    expected_bytes = ref.get("bytes")
    expected_sha = ref.get("sha256")
    need(isinstance(relative, str) and relative, "FILE_REF_PATH_MISSING")
    if expected_path is not None:
        need(relative == expected_path, "FILE_REF_PATH_MISMATCH")
    need(isinstance(expected_bytes, int) and not isinstance(expected_bytes, bool) and expected_bytes >= 0,
         "FILE_REF_LENGTH_MISSING")
    need(isinstance(expected_sha, str) and len(expected_sha) == 64, "FILE_REF_SHA_MISSING")
    path = safe_path(root, relative, allowed_prefix=allowed_prefix)
    actual_bytes, actual_sha = sha_file(path, expected_bytes, max_bytes)
    need(actual_sha == expected_sha, "BOUND_FILE_HASH_MISMATCH")
    return path, path.read_bytes()


def read_json_ref(root: Path, ref: dict, **kwargs) -> tuple[Path, dict]:
    path, raw = check_ref(root, ref, **kwargs)
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise AccountingError("BOUND_JSON_INVALID") from None
    need(isinstance(value, dict) or isinstance(value, list), "BOUND_JSON_WRONG_TYPE")
    return path, value


def _load_v2_accounting(root: Path):
    # Load the exact sibling production module; the logical installed path is still python/.
    path = Path(__file__).resolve().with_name("expected_failure_accounting.py")
    need(not path.is_symlink() and path.is_file(), "V2_ACCOUNTING_SOURCE_MISSING")
    source = path.read_bytes()
    need(len(source) <= MAX_INDEX_BYTES, "V2_ACCOUNTING_SOURCE_SIZE_CAP")
    digest = sha_bytes(source)
    need(digest == V2_ACCOUNTING_REF[1], "V2_ACCOUNTING_SOURCE_PIN_MISMATCH")
    expected_path = path.resolve(strict=True)
    module_name = "expected_failure_accounting_v2_pinned_" + digest[:16]
    cached = sys.modules.get(module_name)
    if cached is not None:
        need(getattr(cached, "__file__", None) == str(expected_path),
             "V2_ACCOUNTING_CACHED_ORIGIN_MISMATCH")
    module = types.ModuleType(module_name)
    module.__file__ = str(expected_path)
    module.__package__ = ""
    module.__spec__ = importlib.util.spec_from_file_location(module_name, expected_path)
    sys.modules[module_name] = module
    try:
        exec(compile(source, str(expected_path), "exec"), module.__dict__)
    except Exception as exc:
        raise AccountingError("V2_ACCOUNTING_IMPORT_FAILED:" + type(exc).__name__) from None
    return module


def _load_controller(root: Path):
    path = safe_path(root, CONTROLLER_REF[0])
    expected_path = path.resolve()
    source = path.read_bytes()
    need(len(source) <= MAX_INDEX_BYTES, "CONTROLLER_SOURCE_SIZE_CAP")
    need(sha_bytes(source) == CONTROLLER_REF[1], "CONTROLLER_SOURCE_PIN_MISMATCH")
    actual_sha = sha_bytes(source)

    # Refuse a stale or shadowed conventional import if one is already cached.
    cached = sys.modules.get("controller")
    if cached is not None:
        cached_file = getattr(cached, "__file__", None)
        try:
            cached_path = Path(cached_file).resolve(strict=True) if isinstance(cached_file, str) else None
        except (OSError, RuntimeError):
            cached_path = None
        need(cached_path == expected_path, "CONTROLLER_CACHED_MODULE_ORIGIN_MISMATCH")

    python_path = str(root / "python")
    if python_path not in sys.path:
        sys.path.insert(0, python_path)
    module_name = "_expected_failure_accounting_controller_" + actual_sha[:16]
    module = types.ModuleType(module_name)
    module.__file__ = str(expected_path)
    module.__package__ = ""
    module.__spec__ = importlib.util.spec_from_file_location(module_name, expected_path)
    sys.modules[module_name] = module
    try:
        exec(compile(source, str(expected_path), "exec"), module.__dict__)
    except Exception as exc:
        raise AccountingError("CONTROLLER_IMPORT_FAILED:" + type(exc).__name__) from None

    functions = []
    for name in ("cells", "read_records"):
        function = getattr(module, name, None)
        code = getattr(function, "__code__", None)
        need(callable(function) and code is not None, "CONTROLLER_CALLABLE_MISSING:" + name)
        need(getattr(function, "__module__", None) == module_name and
             Path(code.co_filename).resolve() == expected_path,
             "CONTROLLER_CALLABLE_ORIGIN_MISMATCH:" + name)
        functions.append(function)
    return tuple(functions), {"path": CONTROLLER_REF[0], "bytes": len(source), "sha256": actual_sha}


def _pin_static_inputs(root: Path) -> tuple[dict, list, Any]:
    for relative, expected_sha in (CONFIG_REF, CONTROLLER_REF, ORDER_REF):
        path = safe_path(root, relative)
        _, actual_sha = sha_file(path, max_bytes=MAX_INDEX_BYTES)
        need(actual_sha == expected_sha, "STATIC_INPUT_PIN_MISMATCH:" + relative)
    v2_path = Path(__file__).resolve().with_name("expected_failure_accounting.py")
    need(not v2_path.is_symlink() and v2_path.is_file(), "V2_ACCOUNTING_SOURCE_MISSING")
    _, actual_sha = sha_file(v2_path, max_bytes=MAX_INDEX_BYTES)
    need(actual_sha == V2_ACCOUNTING_REF[1], "V2_ACCOUNTING_SOURCE_PIN_MISMATCH")
    config = json.loads(safe_path(root, CONFIG_REF[0]).read_bytes())
    order_raw = safe_path(root, ORDER_REF[0]).read_bytes()
    need(len(order_raw) <= MAX_ORDER_BYTES, "FAULT_ORDER_SIZE_CAP")
    order = json.loads(order_raw)
    need(isinstance(order, list), "FAULT_ORDER_NOT_LIST")
    (cells, read_records), controller_ref = _load_controller(root)
    expected = cells(config, "faults")
    need(order == expected, "CONFIGURED_FAULT_ORDER_MISMATCH")
    need(len(order) == 16 and len({row.get("cell_id") for row in order}) == 16,
         "CONFIGURED_FAULT_CELL_COVERAGE")
    return config, order, read_records, {
        "config_ref": {"path": CONFIG_REF[0], "bytes": safe_path(root, CONFIG_REF[0]).stat().st_size,
                       "sha256": CONFIG_REF[1]},
        "order_ref": {"path": ORDER_REF[0], "bytes": len(order_raw), "sha256": ORDER_REF[1]},
        "controller_ref": controller_ref,
        "child_module_ref": {"path": V2_ACCOUNTING_REF[0], "bytes": len(v2_path.read_bytes()),
                              "sha256": actual_sha},
    }


def validate_outcome_identity_set(dispatches: list, outcomes: list, order: list) -> dict[str, dict]:
    """Prove a one-to-one dispatch/outcome identity mapping before index joins."""
    need(isinstance(order, list) and len(order) == 16, "FAULT_IDENTITY_ORDER_CARDINALITY")
    expected_cells = [row.get("cell_id") if isinstance(row, dict) else None for row in order]
    need(all(isinstance(cell, str) and cell for cell in expected_cells) and
         len(set(expected_cells)) == 16, "FAULT_IDENTITY_ORDER_CELLS")
    need(isinstance(dispatches, list) and isinstance(outcomes, list) and
         len(dispatches) == len(outcomes) == len(expected_cells),
         "FAULT_IDENTITY_ROW_CARDINALITY")

    dispatch_by_attempt = {}
    dispatch_by_cell = {}
    for row in dispatches:
        need(isinstance(row, dict), "FAULT_DISPATCH_IDENTITY_ROW")
        aid, cell = row.get("attempt_id"), row.get("cell_id")
        need(isinstance(aid, str) and aid and aid not in dispatch_by_attempt,
             "FAULT_DISPATCH_ID_DUPLICATE_OR_MISSING")
        need(cell in expected_cells and cell not in dispatch_by_cell,
             "FAULT_DISPATCH_CELL_DUPLICATE_OR_UNKNOWN")
        dispatch_by_attempt[aid] = row
        dispatch_by_cell[cell] = aid
    need(set(dispatch_by_cell) == set(expected_cells), "FAULT_DISPATCH_CELL_COVERAGE")

    outcome_by_attempt = {}
    outcome_by_cell = {}
    for row in outcomes:
        need(isinstance(row, dict), "FAULT_OUTCOME_IDENTITY_ROW")
        aid, cell = row.get("attempt_id"), row.get("cell_id")
        need(isinstance(aid, str) and aid and aid not in outcome_by_attempt,
             "FAULT_OUTCOME_ID_DUPLICATE_OR_MISSING")
        need(cell in expected_cells and cell not in outcome_by_cell,
             "FAULT_OUTCOME_CELL_DUPLICATE_OR_UNKNOWN")
        outcome_by_attempt[aid] = row
        outcome_by_cell[cell] = aid

    need(set(outcome_by_attempt) == set(dispatch_by_attempt),
         "FAULT_OUTCOME_ATTEMPT_SET_MISMATCH")
    need(set(outcome_by_cell) == set(expected_cells),
         "FAULT_OUTCOME_CELL_COVERAGE")
    for aid, outcome in outcome_by_attempt.items():
        dispatch = dispatch_by_attempt[aid]
        need(outcome.get("cell_id") == dispatch.get("cell_id") and
             outcome_by_cell.get(dispatch.get("cell_id")) == aid,
             "FAULT_OUTCOME_DISPATCH_CELL_MISMATCH")
    return outcome_by_attempt


def verify_index_ledger_binding(index: dict, ledger_ref: dict, order_ref: dict,
                                expected_capture_id: str) -> None:
    binding = index.get("ledger_binding")
    need(isinstance(binding, dict), "FAULT_INDEX_LEDGER_BINDING_MISSING")
    need(index.get("block") == "faults" and index.get("capture_id") == expected_capture_id,
         "FAULT_INDEX_SUBJECT_MISMATCH")
    need(index.get("schema_version") == 3, "FAULT_INDEX_SCHEMA")
    need(binding.get("block") == "faults" and binding.get("ledger_path") == ledger_ref["path"] and
         binding.get("ledger_sha256") == ledger_ref["sha256"], "FAULT_INDEX_LEDGER_LINK_MISMATCH")
    need(binding.get("order_path") == order_ref["path"] and binding.get("order_sha256") == order_ref["sha256"],
         "FAULT_INDEX_ORDER_LINK_MISMATCH")
    need(binding.get("terminal_full_block") is True, "FAULT_INDEX_NOT_TERMINAL_FULL_BLOCK")
    need(index.get("ledger_stable") is True and index.get("collection_complete") is True,
         "FAULT_INDEX_COLLECTION_INCOMPLETE")


def _verify_index_objects(root: Path, index_path: Path, index: dict,
                          expected_attempts: dict[str, dict]) -> list[dict]:
    base_rel = index_path.parent.relative_to(root).as_posix() + "/"
    raw_pages = index.get("raw_pages")
    global_objects = index.get("global_objects")
    telemetry_objects = index.get("telemetry_objects")
    need(isinstance(raw_pages, list) and raw_pages, "FAULT_RAW_PAGES_MISSING")
    need(isinstance(global_objects, list) and isinstance(telemetry_objects, list),
         "FAULT_PLATFORM_OBJECT_LISTS_MISSING")
    need(len(raw_pages) + len(global_objects) + len(telemetry_objects) <= MAX_PLATFORM_OBJECTS,
         "FAULT_PLATFORM_OBJECT_COUNT_CAP")
    total_bytes = 0
    raw_events: dict[str, str] = {}
    object_refs = []
    seen_paths: set[str] = set()
    for row in raw_pages:
        need(isinstance(row, dict), "FAULT_RAW_PAGE_ROW")
        relative = row.get("path")
        need(isinstance(relative, str) and relative.startswith(base_rel), "FAULT_RAW_PAGE_PATH")
        need(relative not in seen_paths, "FAULT_PLATFORM_OBJECT_DUPLICATE_PATH")
        seen_paths.add(relative)
        path = safe_path(root, relative, allowed_prefix=base_rel)
        size, digest = sha_file(path, max_bytes=MAX_PLATFORM_OBJECT_BYTES)
        total_bytes += size
        need(digest == row.get("sha256"), "FAULT_RAW_PAGE_HASH_MISMATCH")
        try:
            body = json.loads(path.read_bytes())
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise AccountingError("FAULT_RAW_PAGE_JSON_INVALID") from None
        need(isinstance(body, dict) and isinstance(body.get("response"), dict), "FAULT_RAW_PAGE_SCHEMA")
        for event in body["response"].get("events", []):
            if isinstance(event, dict) and isinstance(event.get("eventId"), str):
                raw_events[event["eventId"]] = event.get("message", "")
        object_refs.append({"path": relative, "sha256": digest, "bytes": size})
    telemetry_attempts = set()
    telemetry_reports = set()
    for kind, rows in (("global", global_objects), ("telemetry", telemetry_objects)):
        for row in rows:
            need(isinstance(row, dict), "FAULT_PLATFORM_OBJECT_ROW")
            relative = row.get("path")
            need(isinstance(relative, str) and relative.startswith(base_rel), "FAULT_PLATFORM_OBJECT_PATH")
            need(relative not in seen_paths, "FAULT_PLATFORM_OBJECT_DUPLICATE_PATH")
            seen_paths.add(relative)
            path = safe_path(root, relative, allowed_prefix=base_rel)
            expected_bytes = row.get("bytes")
            need(isinstance(expected_bytes, int) and expected_bytes >= 0, "FAULT_PLATFORM_OBJECT_LENGTH")
            size, digest = sha_file(path, expected_bytes, MAX_PLATFORM_OBJECT_BYTES)
            total_bytes += size
            need(digest == row.get("sha256"), "FAULT_PLATFORM_OBJECT_HASH_MISMATCH")
            try:
                body = json.loads(path.read_bytes())
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise AccountingError("FAULT_PLATFORM_OBJECT_JSON_INVALID") from None
            if kind == "telemetry":
                attempt_id = row.get("attempt_id")
                need(isinstance(attempt_id, str) and attempt_id in expected_attempts,
                     "FAULT_TELEMETRY_ATTEMPT_UNEXPECTED")
                expected_request = expected_attempts[attempt_id]["request_id"]
                need(row.get("request_id", expected_request) == expected_request,
                     "FAULT_TELEMETRY_REQUEST_ID_MISMATCH")
                events = body.get("events")
                need(isinstance(events, list), "FAULT_TELEMETRY_EVENTS_MISSING")
                observed_types = set()
                bound_event = False
                for event in events:
                    if not isinstance(event, dict):
                        continue
                    event_type = event.get("type")
                    record = event.get("record") or {}
                    if isinstance(event_type, str):
                        observed_types.add(event_type)
                    if isinstance(record, dict) and "requestId" in record:
                        need(record["requestId"] == expected_request,
                             "FAULT_TELEMETRY_REQUEST_ID_MISMATCH")
                        bound_event = True
                        if event_type == "platform.report":
                            telemetry_reports.add(attempt_id)
                need(bound_event, "FAULT_TELEMETRY_BATCH_NOT_BOUND_TO_REQUEST")
                need(set(row.get("event_types", [])) <= observed_types, "FAULT_TELEMETRY_EVENT_TYPE_MISMATCH")
                telemetry_attempts.add(attempt_id)
            object_refs.append({"path": relative, "sha256": digest, "bytes": size})
    need(total_bytes <= MAX_PLATFORM_BYTES_TOTAL, "FAULT_PLATFORM_TOTAL_BYTES_CAP")
    need(telemetry_attempts == set(expected_attempts), "FAULT_TELEMETRY_COVERAGE_MISMATCH")
    for attempt_id, expected in expected_attempts.items():
        join = expected["join"]
        referenced = join.get("event_ids")
        need(isinstance(referenced, list) and referenced, "FAULT_JOIN_EVENT_IDS_MISSING")
        need(set(referenced) <= raw_events.keys(), "FAULT_JOIN_RAW_PLATFORM_EVENTS_MISMATCH")
        if attempt_id in telemetry_reports:
            continue
        report = (join.get("platform") or {}).get("raw_report")
        prefix = "REPORT RequestId: " + expected["request_id"] + "\t"
        need(isinstance(report, str) and report.startswith(prefix)
             and any(isinstance(raw_events[event_id], str) and raw_events[event_id].strip() == report.strip()
                     for event_id in referenced),
             "FAULT_JOIN_RAW_REPORT_NOT_BOUND_TO_REQUEST")
    return object_refs


def _verify_dispatch_request(root: Path, dispatch: dict, cell: dict) -> tuple[Path, dict]:
    attempt_id = dispatch.get("attempt_id")
    need(isinstance(attempt_id, str) and attempt_id, "FAULT_DISPATCH_ATTEMPT_ID")
    relative = dispatch.get("request_path")
    expected_relative = f"evidence/attempts/faults/{cell['cell_id']}/{attempt_id}/request.json"
    need(relative == expected_relative, "FAULT_REQUEST_PATH_MISMATCH")
    path = safe_path(root, relative, allowed_prefix=f"evidence/attempts/faults/{cell['cell_id']}/{attempt_id}/")
    size, digest = sha_file(path, max_bytes=1024 * 1024)
    need(digest == dispatch.get("request_sha256"), "FAULT_REQUEST_HASH_MISMATCH")
    request = json.loads(path.read_bytes())
    for key, expected in (("campaign_id", CAMPAIGN_ID), ("block", "faults"),
                          ("attempt_id", attempt_id), ("cell_id", cell["cell_id"]),
                          ("fault_case", cell["fault_case"])):
        need(request.get(key) == expected, "FAULT_REQUEST_SUBJECT_MISMATCH:" + key)
    prefix = request.get("artifact_prefix")
    need(isinstance(prefix, str) and prefix.endswith("/" + attempt_id), "FAULT_REQUEST_ARTIFACT_PREFIX")
    need(dispatch.get("cell_id") == cell["cell_id"] and dispatch.get("block") == "faults",
         "FAULT_DISPATCH_SUBJECT_MISMATCH")
    timing_dir = dispatch.get("controller_timing_directory")
    expected_timing_prefix = f"evidence/attempts/faults/{cell['cell_id']}/{attempt_id}/controller-timings/"
    need(isinstance(timing_dir, str) and timing_dir.startswith(expected_timing_prefix),
         "FAULT_TIMING_RECEIPT_DIRECTORY")
    timing_path = safe_path_dir(root, timing_dir, expected_timing_prefix)
    return path, {"request": request, "timing_path": timing_path, "size": size, "sha256": digest}


def safe_path_dir(root: Path, relative: str, required_prefix: str) -> Path:
    rel = PurePosixPath(relative)
    need(not rel.is_absolute() and ".." not in rel.parts and relative.startswith(required_prefix),
         "FAULT_TIMING_PATH_UNSAFE")
    current = root.resolve()
    for part in rel.parts:
        current = current / part
        need(not current.is_symlink(), "FAULT_TIMING_PATH_SYMLINK")
    try:
        current.resolve(strict=True).relative_to(root.resolve())
    except (OSError, ValueError):
        raise AccountingError("FAULT_TIMING_DIRECTORY_MISSING") from None
    need(current.is_dir(), "FAULT_TIMING_DIRECTORY_MISSING")
    return current


def _verify_timing_receipts(root: Path, binding_row: dict, timing_dir: Path) -> list[dict]:
    refs = binding_row.get("controller_timing_files")
    need(isinstance(refs, list) and refs, "FAULT_TIMING_RECEIPTS_MISSING")
    actual_paths = []
    for path in timing_dir.rglob("*"):
        need(not path.is_symlink(), "FAULT_TIMING_RECEIPT_SYMLINK")
        if path.is_file():
            actual_paths.append(path.relative_to(root).as_posix())
    actual_paths.sort()
    listed_paths = [row.get("path") for row in refs if isinstance(row, dict)]
    need(len(refs) <= MAX_RECEIPTS_PER_ATTEMPT and listed_paths == sorted(listed_paths),
         "FAULT_TIMING_RECEIPT_MANIFEST_ORDER_OR_CAP")
    need(actual_paths == listed_paths and len(actual_paths) > 0, "FAULT_TIMING_RECEIPT_COVERAGE_MISMATCH")
    total = 0
    verified = []
    for ref in refs:
        path, _ = check_ref(root, ref, allowed_prefix=timing_dir.relative_to(root).as_posix() + "/",
                            max_bytes=4 * 1024 * 1024)
        size = path.stat().st_size
        total += size
        verified.append({"path": ref["path"], "bytes": size, "sha256": ref["sha256"]})
    need(total <= MAX_TIMING_BYTES_TOTAL, "FAULT_TIMING_RECEIPT_TOTAL_CAP")
    return verified


def _verify_attempt_receipt(root: Path, outcome: dict, dispatch_info: dict,
                             binding_row: dict) -> dict:
    attempt_id = outcome["attempt_id"]
    request_path = dispatch_info["request_path"]
    base = request_path.parent
    artifact_relative = outcome.get("artifact_index_path")
    need(artifact_relative == (base / "artifact-index.json").relative_to(root).as_posix(),
         "FAULT_ARTIFACT_INDEX_PATH_MISMATCH")
    receipt_ref = binding_row.get("artifact_index")
    artifact_index_path, artifact_index = read_json_ref(
        root, receipt_ref, expected_path=artifact_relative,
        allowed_prefix=base.relative_to(root).as_posix() + "/", max_bytes=MAX_INDEX_BYTES)
    need(isinstance(artifact_index, dict) and isinstance(artifact_index.get("artifacts"), list),
         "FAULT_ARTIFACT_INDEX_SCHEMA")
    artifacts = artifact_index["artifacts"]
    need(len(artifacts) <= MAX_RECEIPTS_PER_ATTEMPT, "FAULT_ARTIFACT_COUNT_CAP")
    seen = set()
    total = artifact_index_path.stat().st_size
    verified = []
    for entry in artifacts:
        need(isinstance(entry, dict), "FAULT_ARTIFACT_ROW")
        relative = entry.get("path")
        need(isinstance(relative, str) and relative not in seen, "FAULT_ARTIFACT_PATH_DUPLICATE_OR_MISSING")
        seen.add(relative)
        expected_prefix = base.relative_to(root).as_posix() + "/objects/"
        need(relative.startswith(expected_prefix), "FAULT_ARTIFACT_OUTSIDE_ATTEMPT")
        path = safe_path(root, relative, allowed_prefix=expected_prefix)
        compression = entry.get("compression")
        if compression is None:
            size, digest = sha_file(path, entry.get("bytes"), MAX_RECEIPT_BYTES)
            local_ref = {"path": relative, "bytes": size, "sha256": digest}
        else:
            from archive import verify_compressed

            need(isinstance(compression, dict) and compression.get("format") == "gzip"
                 and type(compression.get("decoded_bytes")) is int
                 and 0 <= compression["decoded_bytes"] <= MAX_RECEIPT_BYTES
                 and compression["decoded_bytes"] == entry.get("bytes")
                 and compression.get("decoded_sha256") == entry.get("sha256"),
                 "FAULT_ARTIFACT_COMPRESSION_BINDING_MISMATCH")
            compressed_size, compressed_digest = sha_file(
                path, compression.get("compressed_bytes"), MAX_RECEIPT_BYTES)
            need(compressed_digest == compression.get("compressed_sha256"),
                 "FAULT_ARTIFACT_COMPRESSED_HASH_MISMATCH")
            verify_compressed(path, compression)
            size, digest = compression["decoded_bytes"], compression["decoded_sha256"]
            local_ref = {"path": relative, "bytes": compressed_size, "sha256": compressed_digest}
        need(digest == entry.get("sha256"), "FAULT_ARTIFACT_BODY_HASH_MISMATCH")
        for proof_name in ("remote_verification", "source"):
            proof = entry.get(proof_name)
            if isinstance(proof, dict):
                if proof.get("sha256") is not None:
                    need(proof.get("sha256") == digest, "FAULT_ARTIFACT_REMOTE_RECEIPT_HASH_MISMATCH")
                if proof.get("bytes") is not None:
                    need(proof.get("bytes") == size, "FAULT_ARTIFACT_REMOTE_RECEIPT_LENGTH_MISMATCH")
        total += size
        verified.append(local_ref)
    need(total <= MAX_RECEIPTS_TOTAL, "FAULT_ARTIFACT_RECEIPT_TOTAL_CAP")
    timing_files = _verify_timing_receipts(root, binding_row, dispatch_info["timing_path"])
    return {"attempt_id": attempt_id,
            "artifact_index": {"path": artifact_relative, "bytes": artifact_index_path.stat().st_size,
                               "sha256": binding_row["artifact_index"]["sha256"]},
            "artifact_bodies": verified,
            "controller_timing_files": timing_files,
            "remote_only_trace_object_count": len(artifact_index.get("remote_only_trace_objects", []))}


def load_fault_capture_inputs(root: Path, binding_path: str = BINDING_PATH) -> dict[str, Any]:
    root = Path(root).resolve()
    config, order, read_records, static_refs = _pin_static_inputs(root)
    ledger_path = root / LEDGER_PATH
    need(ledger_path.exists() and not ledger_path.is_symlink(), "FAULT_LEDGER_MISSING")
    ledger_bytes, ledger_sha = sha_file(ledger_path, max_bytes=MAX_LEDGER_BYTES)
    need(ledger_bytes <= MAX_LEDGER_BYTES, "FAULT_LEDGER_SIZE_CAP")
    try:
        records = read_records(ledger_path)
    except Exception as exc:
        raise AccountingError("FAULT_LEDGER_INVALID:" + type(exc).__name__) from None
    manifest_path = safe_path(root, binding_path)
    manifest_bytes = manifest_path.read_bytes()
    need(len(manifest_bytes) <= MAX_BINDING_BYTES, "FAULT_BINDING_SIZE_CAP")
    binding = json.loads(manifest_bytes)
    need(binding.get("schema") == "expected-fault-capture-binding-v1" and
         binding.get("status") == "CAPTURE_EVIDENCE_BOUND", "FAULT_CAPTURE_BINDING_NOT_READY")
    need(binding.get("campaign_id") == CAMPAIGN_ID and binding.get("block") == "faults",
         "FAULT_CAPTURE_BINDING_SUBJECT")
    refs = binding.get("refs")
    need(isinstance(refs, dict), "FAULT_CAPTURE_REFS_MISSING")
    order_ref = refs.get("order")
    ledger_ref = refs.get("ledger")
    index_ref = refs.get("platform_index")
    order_path, bound_order = read_json_ref(root, order_ref, expected_path=ORDER_REF[0],
                                            max_bytes=MAX_ORDER_BYTES)
    need(sha_bytes(order_path.read_bytes()) == ORDER_REF[1] and bound_order == order,
         "FAULT_ORDER_BINDING_MISMATCH")
    need(ledger_ref.get("path") == LEDGER_PATH and ledger_ref.get("bytes") == ledger_bytes and
         ledger_ref.get("sha256") == ledger_sha, "FAULT_LEDGER_BINDING_MISMATCH")
    index_path_rel = index_ref.get("path") if isinstance(index_ref, dict) else None
    need(isinstance(index_path_rel, str) and index_path_rel.startswith("evidence/platform/faults/"),
         "FAULT_INDEX_BINDING_PATH")
    capture_id = PurePosixPath(index_path_rel).parts[3]
    need(PurePosixPath(index_path_rel).parts == ("evidence", "platform", "faults", capture_id, "index.json"),
         "FAULT_INDEX_BINDING_PATH")
    index_path, index = read_json_ref(root, index_ref, expected_path=index_path_rel,
                                      allowed_prefix=f"evidence/platform/faults/{capture_id}/",
                                      max_bytes=MAX_INDEX_BYTES)
    verify_index_ledger_binding(index, ledger_ref, order_ref, capture_id)

    cells = {row["cell_id"]: row for row in order}
    dispatches = [row for row in records if row.get("record_type") == "DISPATCH"]
    outcomes = [row for row in records if row.get("record_type") == "OUTCOME"]
    need(len(dispatches) == len(outcomes) == len(order), "FAULT_LEDGER_RECORD_COUNTS")
    need([row.get("cell_id") for row in dispatches] == [row["cell_id"] for row in order],
         "FAULT_DISPATCH_ORDER_MISMATCH")
    need([row.get("cell_id") for row in outcomes] == [row["cell_id"] for row in order],
         "FAULT_OUTCOME_ORDER_MISMATCH")
    attempt_ids = []
    dispatch_info = {}
    dispatch_request_refs = []
    for dispatch, cell in zip(dispatches, order):
        need(dispatch.get("schema_version") == 3 and dispatch.get("block") == "faults",
             "FAULT_DISPATCH_SCHEMA_OR_BLOCK")
        aid = dispatch.get("attempt_id")
        need(isinstance(aid, str) and aid not in attempt_ids, "FAULT_DISPATCH_ID_DUPLICATE_OR_MISSING")
        attempt_ids.append(aid)
        request_path, info = _verify_dispatch_request(root, dispatch, cell)
        info["request_path"] = request_path
        dispatch_info[aid] = info
        dispatch_request_refs.append({"path": request_path.relative_to(root).as_posix(),
                                      "bytes": info["size"], "sha256": info["sha256"]})

    outcome_by_attempt = validate_outcome_identity_set(dispatches, outcomes, order)
    joins = index.get("joins")
    need(isinstance(joins, list), "FAULT_INDEX_JOINS_MISSING")
    joins_by_attempt = {}
    expected_telemetry = {}
    for join in joins:
        aid = join.get("attempt_id") if isinstance(join, dict) else None
        need(isinstance(aid, str) and aid not in joins_by_attempt, "FAULT_INDEX_JOIN_ID_DUPLICATE_OR_MISSING")
        joins_by_attempt[aid] = join
    need(set(joins_by_attempt) == set(attempt_ids), "FAULT_INDEX_JOIN_COVERAGE_MISMATCH")
    for aid, row in outcome_by_attempt.items():
        observation = row.get("observation") or {}
        request_id = observation.get("request_id")
        need(isinstance(request_id, str) and request_id, "FAULT_OBSERVATION_REQUEST_ID_MISSING")
        join = joins_by_attempt[aid]
        need(join.get("cell_id") == row.get("cell_id") and join.get("request_id") == request_id,
             "FAULT_INDEX_JOIN_SUBJECT_MISMATCH")
        expected_telemetry[aid] = {"request_id": request_id, "join": join}
    telemetry = _verify_index_objects(root, index_path, index, expected_telemetry)

    receipt_rows = binding.get("attempt_receipts")
    need(isinstance(receipt_rows, list), "FAULT_RECEIPT_BINDINGS_MISSING")
    receipt_by_attempt = {}
    for row in receipt_rows:
        need(isinstance(row, dict), "FAULT_RECEIPT_BINDING_ROW")
        aid = row.get("attempt_id")
        need(isinstance(aid, str) and aid not in receipt_by_attempt, "FAULT_RECEIPT_BINDING_DUPLICATE")
        receipt_by_attempt[aid] = row
    need(set(receipt_by_attempt) == set(attempt_ids), "FAULT_RECEIPT_BINDING_COVERAGE_MISMATCH")
    receipt_proofs = []
    for row in outcomes:
        aid = row["attempt_id"]
        need(row.get("block") == "faults" and row.get("record_type") == "OUTCOME" and
             row.get("schema_version") == 3, "FAULT_OUTCOME_SCHEMA_OR_BLOCK")
        receipt_proofs.append(_verify_attempt_receipt(root, row, dispatch_info[aid], receipt_by_attempt[aid]))

    semantic_outcomes = []
    for row in outcomes:
        observation = row["observation"]
        fault_case = observation.get("fault_case", row.get("fault_case"))
        expected_case = dispatch_info[row["attempt_id"]]["request"]["fault_case"]
        need(fault_case == expected_case and row.get("fault_case", fault_case) == fault_case,
             "FAULT_CASE_PLAN_MISMATCH")
        eligible = row.get("qualification", {}).get("benchmark_eligible", row.get("benchmark_eligible"))
        need(eligible is False and row.get("benchmark_eligible", eligible) is False,
             "FAULT_CANNOT_BE_BENCHMARK_SAMPLE")
        semantic_outcomes.append({**row, "fault_case": fault_case, "benchmark_eligible": eligible})
    v2 = _load_v2_accounting(root)
    result = v2.audit_fault_accounting(config, order, semantic_outcomes, joins, root)
    consumed_refs = [static_refs["config_ref"], static_refs["order_ref"], static_refs["controller_ref"],
                     static_refs["child_module_ref"],
                     {"path": binding_path, "bytes": len(manifest_bytes), "sha256": sha_bytes(manifest_bytes)},
                     {"path": LEDGER_PATH, "bytes": ledger_bytes, "sha256": ledger_sha},
                     {"path": index_path_rel, "bytes": index_path.stat().st_size,
                      "sha256": index_ref["sha256"]}, *dispatch_request_refs]
    for receipt_proof in receipt_proofs:
        consumed_refs.append(receipt_proof["artifact_index"])
        consumed_refs.extend(receipt_proof["artifact_bodies"])
        consumed_refs.extend(receipt_proof["controller_timing_files"])
    consumed_refs.extend(telemetry)
    child_path = Path(__file__).resolve().with_name("expected_failure_accounting.py")
    child_source = child_path.read_bytes()
    result.update({
        "schema": SCHEMA,
        "status": STATUS,
        "module_ref": {"path": "python/expected_fault_accounting.py",
                       "bytes": Path(__file__).stat().st_size,
                       "sha256": sha_bytes(Path(__file__).read_bytes())},
        "child_accounting_module_ref": {"path": "python/expected_failure_accounting.py",
                       "bytes": len(child_source), "sha256": sha_bytes(child_source)},
        "consumed_refs": consumed_refs,
        "campaign_id": CAMPAIGN_ID,
        "file_backed_fault_capture_verified": True,
        "binding_path": binding_path,
        "binding_sha256": sha_bytes(manifest_bytes),
        "order_ref": {"path": ORDER_REF[0], "sha256": ORDER_REF[1]},
        "ledger_ref": {"path": LEDGER_PATH, "bytes": ledger_bytes, "sha256": ledger_sha},
        "platform_index_ref": {"path": index_path_rel, "bytes": index_path.stat().st_size,
                                "sha256": index_ref["sha256"]},
        "request_body_count": len(dispatches),
        "receipt_proofs": receipt_proofs,
        "platform_telemetry_links": telemetry,
        "platform_completeness_preserved": {
            key: index.get(key) for key in ("collection_complete", "ledger_stable",
                "current_cohort_platform_complete", "all_recorded_platform_complete",
                "current_cohort_runtime_done_complete", "all_recorded_runtime_done_complete")
        },
        "scientific_sample_ids": [],
        "platform_gate_eligible": False,
        "platform_gate_written": False,
        "campaign_admission": False,
        "full_platform_capture_claim": False,
        "deployment_or_dispatch_created": False,
        "lambda_invoked_by_accounting": False,
        "reserve_access": False,
        "receipt_sources_are_synthetic": False,
    })
    return result


def evaluate(root: Path) -> dict[str, Any]:
    return load_fault_capture_inputs(root)


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    try:
        result = evaluate(root)
    except AccountingError as exc:
        print(json.dumps({"schema": SCHEMA, "status": "REFUSED", "reason": str(exc),
                          "platform_gate_written": False, "campaign_admission": False,
                          "scientific_sample_ids": [], "lambda_invoked": False,
                          "reserve_access": False}, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
