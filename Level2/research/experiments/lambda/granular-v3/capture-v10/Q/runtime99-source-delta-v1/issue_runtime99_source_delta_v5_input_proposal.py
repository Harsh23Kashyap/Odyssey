"""Issue a local V5 source-package input proposal after actual V3 publication.

This helper only writes one pending-review JSON proposal under package-v5-inputs.
It does not approve the manifest, create the archive, or access remote services.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
from pathlib import Path, PurePosixPath

CAP = Path(__file__).resolve().parents[2]
OUT = "Q/runtime99-source-delta-v1/package-v5-inputs/input-manifest-proposal-v1.json"
FREEZE = "evidence/source/freeze.json"
FREEZE_SHA = "e6be8f2f3ce1e73fa1928bd407ef0ad751ac559b328a0a1da520f5f0b24fb7e1"
BUILD = "evidence/build/manifest.json"
BUILD_SHA = "ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504"
BUILD_CANDIDATE = "Q/runtime99-controller-allowlist-v22/postfreeze-build-candidate-v1.json"
SOURCE_CANDIDATE = (
    "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/"
    "controller-runtime99-bridge-candidate-v1/source-transition-candidate-v1.json")
SOURCE_REVIEW = (
    "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/"
    "controller-runtime99-bridge-candidate-v1/source-transition-root-review-v1.json")
STRICT = "Q/runtime99-controller-allowlist-v22/strict-source-transition-result-v1.json"
PREFLIGHT = "Q/runtime99-controller-allowlist-v22/candidate-v1/preflight-raw-v1.json"
STAGE = "Q/runtime99-controller-allowlist-v22/candidate-v1/staged-manifest-v22.json"
PUB_REVIEW = "Q/runtime99-native-build-rekey-v3/root-publication-review-v1.json"
MAX_FILE = 32 * 1024 * 1024
MAX_JSON = 2 * 1024 * 1024


class ProposalError(ValueError):
    pass


def need(ok: bool, code: str) -> None:
    if not ok:
        raise ProposalError(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read_file(rel: str, cap: int = MAX_FILE) -> bytes:
    q = PurePosixPath(rel)
    need(not q.is_absolute() and q.as_posix() == rel and "\\" not in rel
         and all(part not in ("", ".", "..") for part in q.parts), "PATH_INVALID")
    path = CAP
    for index, part in enumerate(q.parts):
        path = path / part
        st = path.lstat()
        need(not stat.S_ISLNK(st.st_mode)
             and (index == len(q.parts) - 1 or stat.S_ISDIR(st.st_mode)), "PATH_SYMLINK_OR_TYPE:" + rel)
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, "FILE_TYPE_OR_CAP:" + rel)
    raw = path.read_bytes()
    need(len(raw) == st.st_size, "FILE_CHANGED:" + rel)
    return raw


def ref(rel: str, cap: int = MAX_FILE) -> dict:
    raw = read_file(rel, cap)
    return {"path": rel, "bytes": len(raw), "sha256": sha(raw)}


def json_file(rel: str, cap: int = MAX_JSON) -> tuple[dict, dict]:
    body = read_file(rel, cap)
    try:
        value = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ProposalError("JSON_INVALID:" + rel) from None
    return {"path": rel, "bytes": len(body), "sha256": sha(body)}, value


def action_pair_for_publication() -> tuple[dict, dict]:
    actions = CAP / "evidence/actions"
    matches = []
    for terminal_path in actions.glob("*/terminal.json"):
        if terminal_path.is_symlink() or not terminal_path.is_file() or terminal_path.stat().st_size > MAX_JSON:
            continue
        rel = terminal_path.relative_to(CAP).as_posix()
        terminal_ref, terminal = json_file(rel)
        if (terminal.get("operation") != "runtime99-native-build-rekey-v3"
                or terminal.get("status") != "SUCCEEDED" or terminal.get("exit_code") != 0):
            continue
        outputs = terminal.get("outputs", [])
        canonical = next((x for x in outputs if isinstance(x, dict) and x.get("path") == BUILD), None)
        result = next((x for x in outputs if isinstance(x, dict)
                       and x.get("path", "").endswith("/runtime99-native-build-rekey-publication.json")), None)
        if canonical == {**ref(BUILD, MAX_JSON)} and result:
            result_ref = ref(result["path"], MAX_JSON)
            need(result_ref == result, "PUBLICATION_RESULT_OUTPUT_REF")
            result_body = json.loads(read_file(result["path"], MAX_JSON))
            if result_body.get("status") == "RUNTIME99_CONTROLLER_REKEY_PUBLISHED_NOT_FRESH_NATIVE_BUILD":
                matches.append((terminal_ref, terminal, result_ref, result_body))
    need(len(matches) == 1, "PUBLICATION_TERMINAL_NOT_UNIQUE_SUCCEEDED_AD368")
    terminal_ref, terminal, result_ref, result = matches[0]
    need(terminal.get("action_id") == PurePosixPath(terminal_ref["path"]).parts[2]
         and terminal.get("result", {}).get("status") == result.get("status"),
         "PUBLICATION_TERMINAL_RESULT_BINDING")
    need(result.get("successor_build_ref") == ref(BUILD_CANDIDATE, MAX_JSON),
         "PUBLICATION_SUCCESSOR_BUILD_BINDING")
    need(result.get("source_transition", {}).get("binding", {}).get("successor") == {
             "source_freeze_sha256": FREEZE_SHA, "build_manifest_sha256": BUILD_SHA},
         "PUBLICATION_SUCCESSOR_SOURCE_BINDING")
    return terminal_ref, result_ref


def make_proposal() -> dict:
    refs = {
        "source_freeze_ref": ref(FREEZE),
        "canonical_build_ref": ref(BUILD, MAX_JSON),
        "build_candidate_ref": ref(BUILD_CANDIDATE, MAX_JSON),
        "source_candidate_ref": ref(SOURCE_CANDIDATE, MAX_JSON),
        "source_review_ref": ref(SOURCE_REVIEW, MAX_JSON),
        "strict_result_ref": ref(STRICT, MAX_JSON),
        "preflight_ref": ref(PREFLIGHT, MAX_JSON),
        "stage_manifest_ref": ref(STAGE, MAX_JSON),
        "publication_review_ref": ref(PUB_REVIEW, MAX_JSON),
    }
    need(refs["source_freeze_ref"]["sha256"] == FREEZE_SHA, "V22_FREEZE_SHA")
    need(refs["canonical_build_ref"]["sha256"] == BUILD_SHA, "V22_CANONICAL_BUILD_NOT_PUBLISHED")
    need(refs["build_candidate_ref"]["sha256"] == BUILD_SHA, "V22_BUILD_CANDIDATE_SHA")
    strict = json.loads(read_file(STRICT, MAX_JSON))
    need(strict.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION",
         "STRICT_SOURCE_GATE_NOT_QUALIFIED")
    terminal_ref, result_ref = action_pair_for_publication()
    refs["publication_terminal_ref"] = terminal_ref
    refs["publication_result_ref"] = result_ref

    evidence: list[dict] = []
    used_members: set[str] = set()

    def add(kind: str, rel: str, member: str) -> None:
        member = PurePosixPath(member).as_posix()
        need(member.startswith("proofs/v22/") and len(member.encode("utf-8")) <= 99
             and member not in used_members, "ARCHIVE_MEMBER_NAME_OR_DUP:" + member)
        r = ref(rel)
        evidence.append({"kind": kind, "archive_member": member, "ref": r})
        used_members.add(member)

    native_dir = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1"
    for ordinal, name in enumerate(("candidate.json", "root-review-v1.json", "activation-v1.json"), 1):
        add("native_epoch_current_doc", f"{native_dir}/{name}", f"proofs/v22/epoch/current-{ordinal:02d}.json")
    before_dir = Path("Q/readiness-native-runtime-bridge-fix-v1/successor-docs-draft-v2/immutable-beforeimages")
    before_files = sorted((CAP / before_dir).glob("*.json"))
    need(len(before_files) == 3, "NATIVE_EPOCH_BEFOREIMAGE_COUNT")
    for ordinal, path in enumerate(before_files, 1):
        rel = path.relative_to(CAP).as_posix()
        add("native_epoch_beforeimage", rel, f"proofs/v22/epoch/before-{ordinal:02d}.json")
    add("native_epoch_beforeimage_manifest",
        "Q/readiness-native-runtime-bridge-fix-v1/successor-docs-draft-v2/beforeimages-and-bindings.json",
        "proofs/v22/epoch/bindings.json")

    retired_dir = CAP / "Q/readiness-native-runtime-bridge-fix-v1/retired-f69-graph-v1/beforeimages"
    retired_files = sorted(p for p in retired_dir.rglob("*") if p.is_file())
    need(len(retired_files) == 8 and all(not p.is_symlink() for p in retired_files),
         "RETIRED_GRAPH_BEFOREIMAGE_COUNT")
    for ordinal, path in enumerate(retired_files, 1):
        add("retired_graph_beforeimage", path.relative_to(CAP).as_posix(),
            f"proofs/v22/retired/{ordinal:02d}.bin")
    add("retired_graph_retirement_receipt",
        "Q/readiness-native-runtime-bridge-fix-v1/retired-f69-graph-v1/started.json",
        "proofs/v22/retired/started.json")
    add("retired_graph_retirement_receipt",
        "Q/readiness-native-runtime-bridge-fix-v1/retired-f69-graph-v1/terminal.json",
        "proofs/v22/retired/terminal.json")

    add("failed_source_issuance_receipt",
        "evidence/actions/03281745379446ed80d4555b4d034a72/terminal.json",
        "proofs/v22/issuance/failed-terminal.json")
    add("failed_source_review_copy",
        "Q/runtime99-controller-allowlist-v22/source-review-incomplete-patch-map-v1.json",
        "proofs/v22/issuance/rejected-review.json")
    add("source_review_repair_receipt",
        "evidence/actions/40383359c81f4910a380c43e8f5c5239/terminal.json",
        "proofs/v22/issuance/repair-terminal.json")
    add("successful_source_issuance_receipt", STRICT,
        "proofs/v22/issuance/strict-result.json")
    add("focused_test_receipt",
        "evidence/actions/963b6f89803c4ca9980bc7e47467e786/terminal.json",
        "proofs/v22/tests/verify-local-terminal.json")
    for ordinal, rel in enumerate(("tests/test_readiness_budget_epoch_admission.py",
                                    "tests/test_runtime99_controller_bridge.py"), 1):
        add("focused_test_source", rel, f"proofs/v22/tests/source-{ordinal:02d}.py")
    for name, member in (("python-tests-started.json", "python-tests-started.json"),
                         ("python-tests-exit.json", "python-tests-exit.json"),
                         ("python-tests.stdout.log", "python-tests.stdout.log"),
                         ("python-tests.stderr.log", "python-tests.stderr.log")):
        add("focused_test_execution_receipt",
            f"evidence/actions/963b6f89803c4ca9980bc7e47467e786/{name}",
            f"proofs/v22/tests/{member}")

    recipe_files = (
        ("Q/runtime99-controller-allowlist-v22/issue_source_successor_v1.py", "source-issuance.py"),
        ("Q/runtime99-controller-allowlist-v22/repair_review_patch_map_v1.py", "source-repair.py"),
        ("Q/runtime99-controller-allowlist-v22/issue_prefreeze_review_v1.py", "prefreeze-review.py"),
        ("Q/runtime99-controller-allowlist-v22/prepare_v22_candidate_and_preflight_v1.py", "stage-preflight.py"),
        ("Q/runtime99-controller-allowlist-v22/review_w_preservation_v4.py", "preservation-review.py"),
        ("Q/runtime99-native-build-rekey-v3/publish_runtime99_build_rekey_v3_candidate.py", "publisher-v3.py"),
        ("Q/runtime99-native-build-rekey-v3/prepare_runtime99_build_rekey_v3.py", "preflight-v3.py"),
        ("Q/runtime99-native-build-rekey-v3/root-reviewed-input-refs-v1.json", "input-refs-v3.json"),
        ("Q/runtime99-native-build-rekey-v3/issue_publication_review_v1.py", "review-issuer-v3.py"),
        ("Q/runtime99-native-build-rekey-v3/root-readonly-verification-v1.json", "root-preflight-v3.json"),
    )
    for ordinal, (rel, short) in enumerate(recipe_files, 1):
        add("publication_recipe_body" if "native-build-rekey-v3" in rel else "source_issuance_recipe_body",
            rel, f"proofs/v22/recipes/{ordinal:02d}-{short}")

    need(len(evidence) <= 128, "EVIDENCE_REF_COUNT_CAP")
    return {
        "schema": "runtime99-source-delta-v5-input-manifest-v1",
        "status": "V5_SOURCE_DELTA_INPUTS_PREPARED_PENDING_ROOT_REVIEW",
        "campaign_id": "lambda-granular-v3-capture-r10",
        "schema_version": 1,
        "source_freeze_ref": refs["source_freeze_ref"],
        "canonical_build_ref": refs["canonical_build_ref"],
        "build_candidate_ref": refs["build_candidate_ref"],
        "source_candidate_ref": refs["source_candidate_ref"],
        "source_review_ref": refs["source_review_ref"],
        "strict_result_ref": refs["strict_result_ref"],
        "preflight_ref": refs["preflight_ref"],
        "stage_manifest_ref": refs["stage_manifest_ref"],
        "publication_review_ref": refs["publication_review_ref"],
        "publication_terminal_ref": refs["publication_terminal_ref"],
        "publication_result_ref": refs["publication_result_ref"],
        "evidence_refs": evidence,
        "campaign_admission": False,
        "deployment_authorized": False,
        "dispatch_authorized": False,
        "scientific_qualification_reuse": False,
        "full_qualification_claim": False,
        "query_invoked": False,
        "lambda_invoked": False,
        "reserve_access": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-proposal", action="store_true",
                        help="write one pending-root-review input manifest; never creates archive")
    args = parser.parse_args()
    if not args.prepare_proposal:
        print("REFUSED: specify --prepare-proposal; no files written")
        return 2
    try:
        manifest = make_proposal()
        raw = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode()
        target = CAP / OUT
        need(not target.exists() and not target.is_symlink(), "PROPOSAL_ALREADY_EXISTS")
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        directory_fd = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        print(json.dumps({"status": manifest["status"], "path": OUT,
                          "bytes": len(raw), "sha256": sha(raw),
                          "evidence_ref_count": len(manifest["evidence_refs"]),
                          "publication_build_sha256": BUILD_SHA,
                          "archive_created": False, "network_used": False,
                          "campaign_admission": False}, sort_keys=True))
        return 0
    except (OSError, ProposalError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc),
                          "files_written": False, "archive_created": False,
                          "network_used": False}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
