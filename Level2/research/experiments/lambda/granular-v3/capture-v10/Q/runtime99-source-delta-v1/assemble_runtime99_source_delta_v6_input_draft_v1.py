"""Assemble an unreviewed V6 input draft after actual V4 publication.

Default invocation refuses. With --assemble, this reads and validates local
evidence and writes one draft JSON under package-v6-input-drafts. It never
invokes the planner or archive writer, and it performs no network or canonical
mutation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
from pathlib import Path, PurePosixPath

CAP = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
ROOT_REVIEW_REL = "Q/runtime99-native-build-rekey-v4/root-publication-review-v1.json"
ROOT_REVIEW_SHA = "d2d99eadc6ffc0f30e517995181834ee254991d180a039026787fff9b419fab3"
PARENT_FREEZE_SHA = "e6be8f2f3ce1e73fa1928bd407ef0ad751ac559b328a0a1da520f5f0b24fb7e1"
PARENT_BUILD_SHA = "ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504"
MAX_FILE = 32 * 1024 * 1024
MAX_FREEZE = 20 * 1024 * 1024
MAX_RAW_JSON = 2 * 1024 * 1024
OUT_REL = "Q/runtime99-source-delta-v1/package-v6-input-drafts/v23-actual-publication-draft-v1.json"
FALSE_FLAGS = ("campaign_admission", "deployment_authorized", "dispatch_authorized",
               "query_invoked", "lambda_invoked", "reserve_access")
GRAPH_BASE = "Q/runtime99-bridge-cap-graph-issuer-v3/runs/aa2b08970f0545c28a60f2c354cbafbe/"
GRAPH_BEFORE_BASE = "Q/readiness-dispatch-native-reference-fix-v1/materialization-v1/beforeimages"
OUTER_FAILURE = "evidence/actions/f625a09bd2314cf2840e34073700e97d"
INNER_FAILURE = "evidence/actions/22ad7f1a54914b8d93c8e246ad394305"
FAILED_PUBLISH_OUTER = "evidence/actions/7632b261478b4992bc27245468bcf3b5"
RECONCILE_OUTER = "evidence/actions/3cbcd39cbda642a19589b6b55de1780f"
RECONCILE_INNER = "evidence/actions/832d09d2ec984abaaf152433d2968f92"
PUBLISHED_INNER = "evidence/actions/b48f8369834746a08aa336a32c3a4223"
RECONCILE_SCRIPT_REL = "Q/runtime99-native-build-rekey-v4/reconcile_published_gate_v1.py"
SOURCE_CANDIDATE_REL = (
    "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/"
    "controller-runtime99-bridge-candidate-v1/source-transition-candidate-v1.json"
)
SOURCE_REVIEW_REL = (
    "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/"
    "controller-runtime99-bridge-candidate-v1/source-transition-root-review-v1.json"
)
PREFREEZE_REVIEW_REL = (
    "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/"
    "controller-runtime99-bridge-candidate-v1/prefreeze-source-root-review-v1.json"
)
V23_BUILD_REL = "Q/runtime99-controller-allowlist-v23/postfreeze-build-candidate-v1.json"
V23_STRICT_REL = "Q/runtime99-controller-allowlist-v23/strict-source-transition-result-v1.json"
V23_PREFLIGHT_REL = "Q/runtime99-controller-allowlist-v23/candidate-v1/preflight-raw-v1.json"
V23_STAGE_REL = "Q/runtime99-controller-allowlist-v23/candidate-v1/staged-manifest-v23.json"
V4_PARENT_HISTORY_REL = (
    "evidence/build/history/manifest.json."
    "ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504.json"
)
NATIVE_FIELDS = [
    "package_sha256", "telemetry_layer_sha256", "bootstrap_sha256",
    "extension_sha256", "launcher_sha256", "remote_trace_memory_identity",
    "build_toolchain", "architecture", "bootstrap_build_profile",
    "extension_build_profile", "extension_profile_override",
    "extension_payload_install_path", "launcher_rlimit_as_bytes",
]


class DraftError(ValueError):
    pass


def need(value: bool, code: str) -> None:
    if not value:
        raise DraftError(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def safe_rel(value: object) -> str:
    need(isinstance(value, str) and value and "\\" not in value, "PATH_TYPE")
    path = PurePosixPath(value)
    need(not path.is_absolute() and path.as_posix() == value
         and all(part not in ("", ".", "..") for part in path.parts), "PATH_INVALID")
    return value


def read_file(rel: object, limit: int = MAX_FILE) -> tuple[bytes, int]:
    rel = safe_rel(rel)
    path = CAP
    parts = PurePosixPath(rel).parts
    for index, part in enumerate(parts):
        path = path / part
        info = path.lstat()
        need(not stat.S_ISLNK(info.st_mode)
             and (index == len(parts) - 1 or stat.S_ISDIR(info.st_mode)),
             "PATH_SYMLINK_OR_TYPE:" + rel)
    need(stat.S_ISREG(info.st_mode) and info.st_size <= limit, "FILE_TYPE_OR_CAP:" + rel)
    raw = path.read_bytes()
    need(len(raw) == info.st_size, "FILE_CHANGED:" + rel)
    return raw, stat.S_IMODE(info.st_mode)


def actual_ref(rel: str, limit: int = MAX_FILE) -> tuple[dict, bytes]:
    raw, _mode = read_file(rel, limit)
    return {"path": rel, "bytes": len(raw), "sha256": sha(raw)}, raw


def json_ref(rel: str, limit: int = MAX_RAW_JSON) -> tuple[dict, dict]:
    ref, raw = actual_ref(rel, limit)
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise DraftError("JSON_INVALID:" + rel) from None
    need(isinstance(value, dict), "JSON_NOT_OBJECT:" + rel)
    return ref, value


def action_evidence(action_id: str, files: tuple[str, ...], add_evidence) -> None:
    base = "evidence/actions/" + action_id + "/"
    for name in files:
        rel = base + name
        add_evidence(rel, "action-receipt")


def assemble(terminal_arg: str, result_arg: str, *, write: bool = True) -> dict:
    root_review_ref, root_review = json_ref(ROOT_REVIEW_REL)
    need(root_review_ref["sha256"] == ROOT_REVIEW_SHA
         and root_review.get("schema") == "runtime99-native-preserving-build-rekey-publication-v4"
         and root_review.get("status") == "ROOT_REVIEWED_RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_V4"
         and root_review.get("reviewed_by") == "root", "V4_ROOT_REVIEW_PIN_OR_STATE")

    source_freeze_ref, source_freeze_raw = actual_ref("evidence/source/freeze.json", MAX_FREEZE)
    parent_freeze_ref, parent_freeze_raw = actual_ref(
        "evidence/source/history/freeze.json." + PARENT_FREEZE_SHA + ".json", MAX_FREEZE)
    need(parent_freeze_ref["sha256"] == PARENT_FREEZE_SHA, "PARENT_FREEZE_PIN")
    old_freeze, new_freeze = json.loads(parent_freeze_raw), json.loads(source_freeze_raw)
    old_rows = {row["path"]: {"bytes": row["bytes"], "sha256": row["sha256"]}
                for row in old_freeze.get("artifacts", [])}
    new_rows = {row["path"]: {"bytes": row["bytes"], "sha256": row["sha256"]}
                for row in new_freeze.get("artifacts", [])}
    need(set(old_rows) == set(new_rows), "FREEZE_PATH_SET")
    changed = sorted(path for path in new_rows if old_rows[path] != new_rows[path])
    need(changed == ["python/readiness_budget_epoch_admission.py",
                     "python/readiness_cell_cap_extension.py",
                     "tests/test_readiness_budget_epoch_admission.py"], "SOURCE_DELTA_NOT_EXACT_THREE")
    delta_refs = []
    for path in changed:
        ref, raw = actual_ref(path)
        need(new_rows[path] == {"bytes": len(raw), "sha256": sha(raw)}, "SOURCE_DELTA_BODY:" + path)
        delta_refs.append({"archive_member": "source-delta/v6/" + path, "ref": ref})

    stage_ref, stage = json_ref(V23_STAGE_REL)
    preflight_ref, preflight = json_ref(V23_PREFLIGHT_REL)
    prefreeze_ref, prefreeze = json_ref(PREFREEZE_REVIEW_REL)
    need(prefreeze.get("reviewed_by") == "root"
         and prefreeze.get("staged_manifest_ref") == stage_ref
         and prefreeze.get("preflight_result_ref") == preflight_ref
         and stage.get("status") == "ISOLATED_PARENT99_CONTROLLER_BRIDGE_CANDIDATE"
         and preflight.get("status") == "RUNTIME99_CONTROLLER_SUCCESSOR_PREFLIGHT_VALIDATED_PENDING_ROOT_REVIEW",
         "V23_PREFREEZE_BINDING")

    candidate_ref, candidate = json_ref(SOURCE_CANDIDATE_REL)
    source_review_ref, source_review = json_ref(SOURCE_REVIEW_REL)
    build_candidate_ref, build_candidate = json_ref(V23_BUILD_REL)
    strict_ref, strict = json_ref(V23_STRICT_REL)
    need(candidate.get("successor_freeze_ref") == source_freeze_ref
         and candidate.get("successor_build_ref") == build_candidate_ref
         and source_review.get("candidate_ref") == candidate_ref
         and source_review.get("successor_freeze_ref") == source_freeze_ref
         and source_review.get("successor_build_ref") == build_candidate_ref,
         "V23_SOURCE_CANDIDATE_BINDING")
    need(strict.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"
         and strict.get("binding", {}).get("source_review_ref") == source_review_ref
         and strict.get("binding", {}).get("successor") == {
             "source_freeze_sha256": source_freeze_ref["sha256"],
             "build_manifest_sha256": build_candidate_ref["sha256"]},
         "V23_STRICT_BINDING")

    prepared = root_review.get("prepared_ref")
    need(isinstance(prepared, dict)
         and prepared.get("schema") == "runtime99-native-build-rekey-v4-prepared-v1"
         and prepared.get("status") == "ROOT_REVIEWED_INPUTS_VERIFIED_NOT_PUBLISHED",
         "V4_PREPARED_REF_SHAPE")
    prepared_successor = prepared.get("successor_refs", {})
    need(prepared_successor.get("source_freeze") == source_freeze_ref
         and prepared_successor.get("source_candidate") == candidate_ref
         and prepared_successor.get("source_review") == source_review_ref
         and prepared_successor.get("strict_source_result") == strict_ref
         and prepared_successor.get("build_candidate") == build_candidate_ref,
         "V4_REVIEW_NESTED_SUCCESSOR_BINDING")
    need(prepared.get("predecessor_history_destination") == V4_PARENT_HISTORY_REL,
         "V4_AD368_HISTORY_DESTINATION")

    terminal_rel = safe_rel(terminal_arg)
    result_rel = safe_rel(result_arg)
    need(terminal_rel.startswith("evidence/actions/") and terminal_rel.endswith("/terminal.json"),
         "PUBLICATION_TERMINAL_PATH")
    publication_terminal_ref, publication_terminal = json_ref(terminal_rel)
    publication_result_ref, publication_result = json_ref(result_rel)
    action_id = PurePosixPath(terminal_rel).parts[2]
    need(publication_terminal.get("action_id") == action_id
         and publication_terminal.get("operation") == "runtime99-native-build-rekey-v4"
         and publication_terminal.get("status") == "SUCCEEDED"
         and publication_terminal.get("exit_code") == 0,
         "V4_PUBLICATION_NOT_SUCCEEDED")
    need(publication_result.get("status") == "RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_PUBLISHED_NOT_DEPLOYED"
         and publication_result.get("successor_build_ref") == build_candidate_ref
         and publication_result.get("successor_source_freeze_ref") == source_freeze_ref
         and publication_result.get("root_review_ref") == root_review_ref,
         "V4_PUBLICATION_RESULT_BINDING")
    outputs = {row.get("path"): row for row in publication_terminal.get("outputs", [])
               if isinstance(row, dict)}
    canonical_ref, _canonical_raw = actual_ref("evidence/build/manifest.json")
    parent_build_ref, _parent_build_raw = actual_ref(V4_PARENT_HISTORY_REL)
    need(canonical_ref["bytes"] == build_candidate_ref["bytes"]
         and canonical_ref["sha256"] == build_candidate_ref["sha256"], "PUBLISHED_CANONICAL_BUILD_BINDING")
    need(parent_build_ref["bytes"] == 12278 and parent_build_ref["sha256"] == PARENT_BUILD_SHA,
         "PRESERVED_AD368_HISTORY_BODY")
    need(outputs.get(canonical_ref["path"]) == canonical_ref
         and outputs.get(publication_result_ref["path"]) == publication_result_ref,
         "V4_TERMINAL_OUTPUT_BINDING")
    need(publication_terminal.get("result", {}).get("status") == publication_result.get("status"),
         "V4_TERMINAL_RESULT_STATUS")

    failed_publish_ref, failed_publish = json_ref(FAILED_PUBLISH_OUTER + "/terminal.json")
    failed_publish_stderr_ref, failed_publish_stderr = actual_ref(
        FAILED_PUBLISH_OUTER + "/command.stderr.log")
    need(failed_publish.get("status") == "FAILED"
         and b"BUILD_GATE_NOT_CURRENT" in failed_publish_stderr,
         "FAILED_OUTER_PUBLICATION_ATTEMPT_NOT_PRESERVED")
    reconcile_outer_ref, reconcile_outer = json_ref(RECONCILE_OUTER + "/terminal.json")
    reconcile_inner_ref, reconcile_inner = json_ref(RECONCILE_INNER + "/terminal.json")
    reconcile_result_ref, reconcile_result = json_ref(
        RECONCILE_INNER + "/published-build-gate-reconciliation.json")
    need(reconcile_outer.get("status") == "SUCCEEDED"
         and reconcile_inner.get("operation") == "runtime99-build-gate-reconciliation-v1"
         and reconcile_inner.get("status") == "SUCCEEDED"
         and reconcile_inner.get("result", {}).get("status")
             == "PUBLISHED_BUILD_REVERIFIED_WITH_IMMUTABLE_PREDECESSOR_NOT_REPUBLISHED"
         and reconcile_result.get("status")
             == "PUBLISHED_BUILD_REVERIFIED_WITH_IMMUTABLE_PREDECESSOR_NOT_REPUBLISHED",
         "BUILD_GATE_RECONCILIATION_NOT_PASSED")
    reconcile_outputs = {row.get("path"): row for row in reconcile_inner.get("outputs", [])
                         if isinstance(row, dict)}
    need(reconcile_outputs.get(canonical_ref["path"]) == canonical_ref
         and reconcile_outputs.get(reconcile_result_ref["path"]) == reconcile_result_ref,
         "RECONCILIATION_OUTPUT_BINDING")

    graph_started_ref, graph_started = json_ref(GRAPH_BASE + "started.json")
    graph_terminal_ref, graph_terminal = json_ref(GRAPH_BASE + "terminal.json")
    need(graph_started.get("run_id") == graph_terminal.get("run_id")
         == "aa2b08970f0545c28a60f2c354cbafbe"
         and graph_terminal.get("status") == "LOCAL_BRIDGE_CAP_GRAPH_VALIDATED_NOT_CAMPAIGN_ADMISSION"
         and graph_terminal.get("campaign_admission") is False
         and graph_terminal.get("query_invoked") is False, "V3_GRAPH_STATE")
    need(len(graph_terminal.get("written_refs", [])) == 6, "V3_GRAPH_DOC_COUNT")
    beforeimages = []
    for index, original in enumerate(graph_terminal["written_refs"], 1):
        copy_rel = GRAPH_BEFORE_BASE + "/" + original["path"]
        copy_ref, copy_raw = actual_ref(copy_rel)
        need(copy_ref["bytes"] == original["bytes"] and copy_ref["sha256"] == original["sha256"]
             and len(copy_raw) == original["bytes"] and sha(copy_raw) == original["sha256"],
             "V3_GRAPH_BEFOREIMAGE:" + str(index))
        beforeimages.append({"kind": "v3-graph-beforeimage", "ref": copy_ref})
    history_ref, history_raw = actual_ref(graph_terminal.get("cap_candidate_history_ref", {}).get("path"))
    need(history_ref == graph_terminal.get("cap_candidate_history_ref"), "V3_CAP_HISTORY_BODY")
    beforeimages.append({"kind": "v3-cap-candidate-history", "ref": history_ref})

    outer = {
        "failed_readiness_receipt_ref": OUTER_FAILURE + "/terminal.json",
        "failed_readiness_started_ref": OUTER_FAILURE + "/command-started.json",
        "failed_readiness_stderr_ref": OUTER_FAILURE + "/command.stderr.log",
        "failed_readiness_exit_ref": OUTER_FAILURE + "/command-exit.json",
    }
    inner = {
        "failed_readiness_inner_started_ref": INNER_FAILURE + "/started.json",
        "failed_readiness_inner_terminal_ref": INNER_FAILURE + "/terminal.json",
    }
    failure_refs = {key: actual_ref(path)[0] for key, path in {**outer, **inner}.items()}
    outer_doc = json.loads(read_file(failure_refs["failed_readiness_receipt_ref"]["path"])[0])
    inner_doc = json.loads(read_file(failure_refs["failed_readiness_inner_terminal_ref"]["path"])[0])
    need(outer_doc.get("action_id") == "f625a09bd2314cf2840e34073700e97d"
         and outer_doc.get("status") == "FAILED"
         and inner_doc.get("action_id") == "22ad7f1a54914b8d93c8e246ad394305"
         and inner_doc.get("status") == "FAILED"
         and inner_doc.get("error", {}).get("message") == "READINESS_EPOCH_BUILD_MANIFEST_IDENTITY_MISMATCH",
         "FAILED_READINESS_PROOF_BINDING")

    additional = []
    def add_evidence(rel: str, kind: str) -> None:
        ref, _raw = actual_ref(rel)
        ordinal = len(additional) + 1
        member = f"proofs/v6-recipes/{ordinal:03d}-{kind}.bin"
        need(len(member.encode()) <= 99, "ADDITIONAL_MEMBER_NAME")
        additional.append({"kind": kind, "archive_member": member, "ref": ref})

    for rel, kind in (
        ("Q/runtime99-source-delta-v1/plan_runtime99_source_delta_v6_successor_v2.py", "v6-planner-source"),
        ("Q/runtime99-source-delta-v1/prepare_runtime99_source_delta_v6_successor_candidate.py", "v6-writer-source"),
        ("Q/runtime99-source-delta-v1/test_plan_runtime99_source_delta_v6_successor_v2.py", "v6-planner-tests"),
        ("Q/runtime99-source-delta-v1/assemble_runtime99_source_delta_v6_input_draft_v1.py", "v6-input-assembler-source"),
        ("Q/readiness-dispatch-native-reference-fix-v1/install_reviewed_fix_v1.py", "source-install-recipe"),
        ("Q/runtime99-controller-allowlist-v23/prepare_v23_candidate_and_preflight_v1.py", "v23-preflight-recipe"),
        ("Q/runtime99-controller-allowlist-v23/issue_prefreeze_review_v1.py", "v23-prefreeze-recipe"),
        ("Q/runtime99-controller-allowlist-v23/issue_source_successor_v1.py", "v23-source-issuance-recipe"),
        ("Q/runtime99-native-build-rekey-v4/prepare_input_refs_v1.py", "v4-publication-input-recipe"),
        ("Q/runtime99-native-build-rekey-v4/verify_runtime99_build_rekey_v4.py", "v4-publication-verifier"),
        ("Q/runtime99-native-build-rekey-v4/publish_runtime99_build_rekey_v4_candidate.py", "v4-publication-writer"),
        ("Q/runtime99-native-build-rekey-v4/test_runtime99_build_rekey_v4.py", "v4-publication-tests"),
        (RECONCILE_SCRIPT_REL, "v4-publication-gate-reconciliation-recipe"),
        ("Q/runtime99-native-build-rekey-v4/input-manifest-proposal-v1.json", "v4-publication-input-proposal"),
        ("Q/runtime99-native-build-rekey-v4/input-preflight-v1.json", "v4-publication-input-preflight"),
        ("Q/runtime99-native-build-rekey-v4/root-reviewed-input-refs-v1.json", "v4-reviewed-input-refs"),
        ("Q/runtime99-native-build-rekey-v4/root-prepared-v1.json", "v4-prepared-proof"),
    ):
        add_evidence(rel, kind)

    for action_id in (
        "9e89c98736794af2808f731a2af597ee",
        "a2fd25a4f8834212832f523f678da7d4",
        "adc04e5a11434ec89c7ce3b859e92bdc",
        "f28474c1aaf64efab26859d39c5e61f2",
        "d3795dae910a4022aedf8552ab7428ff",
        "fc7a4ea8487541e2b932b4d48b045c7b",
        "7632b261478b4992bc27245468bcf3b5",
        "3cbcd39cbda642a19589b6b55de1780f",
        "966f0f8b10b740e0856966cd8e023f4d",
        "57f2ccc39b334be9ba78351270505850",
    ):
        action_evidence(action_id, ("started.json", "command-started.json", "command.stdout.log",
                                     "command.stderr.log", "command-exit.json", "terminal.json",
                                     "input-snapshots.json"), add_evidence)
    for action_id in (PUBLISHED_INNER.rsplit("/", 1)[-1], RECONCILE_INNER.rsplit("/", 1)[-1]):
        action_evidence(action_id, ("started.json", "terminal.json", "input-snapshots.json"), add_evidence)
    for name in ("started.json", "terminal.json", "python-tests-started.json",
                 "python-tests-exit.json", "python-tests.stdout.log", "python-tests.stderr.log",
                 "verified-source-identity.json", "local-checks.json"):
        add_evidence("evidence/actions/49c752c9ef3c454ba85d3d70371b0833/" + name,
                     "public-verify-local-proof")

    add_evidence(ROOT_REVIEW_REL, "v4-root-publication-review")
    add_evidence(terminal_rel, "v4-publication-terminal")
    add_evidence(result_rel, "v4-publication-result")
    add_evidence(failed_publish_ref["path"], "v4-failed-outer-publication")
    add_evidence(failed_publish_stderr_ref["path"], "v4-failed-outer-publication-stderr")
    add_evidence(reconcile_outer_ref["path"], "v4-reconciliation-outer-terminal")
    add_evidence(reconcile_inner_ref["path"], "v4-reconciliation-inner-terminal")
    add_evidence(reconcile_result_ref["path"], "v4-reconciliation-result")

    draft = {
        "schema": "runtime99-source-delta-v6-input-manifest-v1",
        "status": "DRAFT_ACTUAL_PUBLICATION_BOUND_NOT_ROOT_REVIEWED",
        "campaign_id": "lambda-granular-v3-capture-r10",
        "schema_version": 1,
        "parent_freeze_ref": parent_freeze_ref,
        "parent_build_ref": parent_build_ref,
        "source_freeze_ref": source_freeze_ref,
        "canonical_build_ref": canonical_ref,
        "build_candidate_ref": build_candidate_ref,
        "source_candidate_ref": candidate_ref,
        "source_review_ref": source_review_ref,
        "strict_result_ref": strict_ref,
        "preflight_ref": preflight_ref,
        "stage_manifest_ref": stage_ref,
        "publication_review_ref": root_review_ref,
        "publication_terminal_ref": publication_terminal_ref,
        "publication_result_ref": publication_result_ref,
        "publication_operation": "runtime99-native-build-rekey-v4",
        "publication_result_status": "RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_PUBLISHED_NOT_DEPLOYED",
        "failed_outer_publication_ref": failed_publish_ref,
        "build_gate_reconciliation_outer_ref": reconcile_outer_ref,
        "build_gate_reconciliation_terminal_ref": reconcile_inner_ref,
        "build_gate_reconciliation_result_ref": reconcile_result_ref,
        "v3_graph_started_ref": graph_started_ref,
        "v3_graph_terminal_ref": graph_terminal_ref,
        "v3_graph_beforeimage_refs": beforeimages,
        **failure_refs,
        "source_delta_refs": delta_refs,
        "native_preserved_fields": NATIVE_FIELDS,
        "additional_evidence_refs": additional,
        **{flag: False for flag in FALSE_FLAGS},
        "draft_notes": [
            "Local unreviewed input draft only; root review is required before planner use.",
            "No archive preparation, network call, canonical mutation, deployment, query, or reserve access occurred.",
            "V5 parent archive remains embedded once; five verified S3 readback sidecars are planned separately.",
        ],
    }
    encoded = (json.dumps(draft, sort_keys=True, indent=2) + "\n").encode()
    need(len(encoded) <= MAX_RAW_JSON, "INPUT_DRAFT_SIZE_CAP")
    out_path = CAP / OUT_REL
    if write:
        need(not out_path.exists() and not out_path.is_symlink(), "DRAFT_OUTPUT_ALREADY_EXISTS")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(out_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        dir_fd = os.open(out_path.parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    return {
        "status": draft["status"] if write else "DRAFT_INPUT_VALIDATED_NOT_WRITTEN",
        "draft_ref": {"path": OUT_REL, "bytes": len(encoded), "sha256": sha(encoded)},
        "additional_evidence_count": len(additional),
        "beforeimage_count": len(beforeimages),
        "source_delta_count": len(delta_refs),
        "draft_written": write,
        "archive_prepared": False,
        "network_used": False,
        "campaign_admission": False,
        "deployment_authorized": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assemble", action="store_true")
    parser.add_argument("--dry-check", action="store_true")
    parser.add_argument("--publication-terminal-ref")
    parser.add_argument("--publication-result-ref")
    args = parser.parse_args()
    if args.assemble == args.dry_check:
        print("REFUSED: specify exactly one of --dry-check or --assemble")
        return 2
    if not args.publication_terminal_ref or not args.publication_result_ref:
        print("REFUSED: actual V4 publication terminal and result paths are required")
        return 2
    try:
        result = assemble(args.publication_terminal_ref, args.publication_result_ref,
                          write=args.assemble)
    except (OSError, DraftError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc),
                          "file_written": False, "archive_prepared": False,
                          "network_used": False}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
