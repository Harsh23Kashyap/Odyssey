from __future__ import annotations

import ast
import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = ROOT / "Q/runtime99-v8-controller-transition-v1/source-contract"
STAGE = HERE / "staged"
CURRENT_FREEZE_SHA = "c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c"
CURRENT_BUILD_SHA = "38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a"
V8_MANIFEST_REL = "Q/t7-w-output-role-operator-map-integration-v8/source-candidate-v1.json"
V8_REVIEW_REL = "Q/t7-w-output-role-operator-map-integration-v8/root-independent-review-v1.json"
V23_MANIFEST_REL = "Q/runtime99-controller-allowlist-v23/candidate-v1/staged-manifest-v23.json"
V23_PREFLIGHT_REL = "Q/runtime99-controller-allowlist-v23/candidate-v1/preflight-metadata-v1.json"


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def ref(rel: str) -> dict:
    raw = (ROOT / rel).read_bytes()
    return {"path": rel, "bytes": len(raw), "sha256": sha(raw)}


def assignment_string_set(path: Path, variable: str) -> set[str]:
    tree = ast.parse(path.read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == variable for target in node.targets
        ):
            value = node.value
            if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == "frozenset":
                value = value.args[0]
            result = ast.literal_eval(value)
            if isinstance(result, (set, frozenset)) and all(isinstance(x, str) for x in result):
                return set(result)
    raise ValueError("STRING_PATH_SET_NOT_FOUND:" + variable)


def main() -> None:
    current_freeze_raw = (ROOT / "evidence/source/freeze.json").read_bytes()
    if sha(current_freeze_raw) != CURRENT_FREEZE_SHA:
        raise ValueError("CURRENT_SOURCE_FREEZE_CHANGED")
    current_freeze = json.loads(current_freeze_raw)
    current_rows = {row["path"]: row for row in current_freeze["artifacts"]}
    build_raw = (ROOT / "evidence/build/manifest.json").read_bytes()
    if sha(build_raw) != CURRENT_BUILD_SHA:
        raise ValueError("CURRENT_BUILD_CHANGED")
    build = json.loads(build_raw)
    if build.get("source_freeze_sha256") != CURRENT_FREEZE_SHA:
        raise ValueError("CURRENT_BUILD_SOURCE_BINDING_CHANGED")

    v8 = json.loads((ROOT / V8_MANIFEST_REL).read_bytes())
    v8_review = json.loads((ROOT / V8_REVIEW_REL).read_bytes())
    if (v8.get("schema") != "t7-w-output-role-operator-map-controller-source-candidate-v8"
            or v8.get("status") != "ISOLATED_Q_SOURCE_CANDIDATE_AWAITING_ROOT_REVIEW"
            or v8_review.get("schema") != "root-v8-controller-source-review-v1"
            or v8_review.get("status") != "FOURTEEN_CANDIDATE_ROWS_AND_BOTH_117_TEST_SUITES_VERIFIED_NOT_INSTALLED"
            or v8_review.get("manifest") != ref(V8_MANIFEST_REL)):
        raise ValueError("V8_SOURCE_CANDIDATE_OR_REVIEW_BINDING")
    v23 = json.loads((ROOT / V23_MANIFEST_REL).read_bytes())
    v23_preflight = json.loads((ROOT / V23_PREFLIGHT_REL).read_bytes())
    if (v23.get("schema") != "runtime99-controller-bridge-stage-manifest-v1"
            or v23.get("parent_freeze_sha256") != "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
            or v23_preflight.get("schema") != "runtime99-controller-v23-preflight-metadata-v1"
            or v23_preflight.get("status") != "READ_ONLY_PREFLIGHT_RESULT_RECORDED_NOT_REVIEWED_NOT_FROZEN"):
        raise ValueError("V23_ALLOWLIST_PROVENANCE_BINDING")

    v23_bridge = ROOT / "Q/runtime99-controller-allowlist-v23/candidate-v1/staged/python/runtime99_controller_bridge.py"
    v23_allowed = assignment_string_set(v23_bridge, "ALLOWED_CONTROLLER_PATCHES")
    v8_rows = {row["path"]: row for row in v8["files"]}
    v8_paths = set(v8_rows)
    allowed = v23_allowed | v8_paths
    if len(v23_allowed) != 12 or len(v8_paths) != 14 or len(allowed) != 25:
        raise ValueError("CUMULATIVE_SOURCE_PATH_COUNT_MISMATCH")
    if len(v8_paths & v23_allowed) != 1 or "python/campaign.py" not in v8_paths & v23_allowed:
        raise ValueError("CUMULATIVE_SOURCE_OVERLAP_MISMATCH")

    v8_stage = ROOT / "Q/t7-w-output-role-operator-map-integration-v8/staged"
    STAGE.mkdir(parents=True, exist_ok=False)
    rows = []
    for relative in sorted(allowed):
        source_row = current_rows.get(relative)
        live = ROOT / relative
        if source_row is None:
            if live.exists() or live.is_symlink():
                raise ValueError("UNFROZEN_CURRENT_SOURCE_PATH:" + relative)
            current_before = None
        else:
            if live.is_symlink() or not live.is_file():
                raise ValueError("CURRENT_SOURCE_PATH_INVALID:" + relative)
            live_raw = live.read_bytes()
            if len(live_raw) != source_row["bytes"] or sha(live_raw) != source_row["sha256"]:
                raise ValueError("CURRENT_SOURCE_FREEZE_ROW_MISMATCH:" + relative)
            current_before = {"bytes": len(live_raw), "sha256": sha(live_raw),
                              "mode": live.stat().st_mode & 0o777}

        if relative in v8_rows:
            candidate = v8_rows[relative]["candidate"]
            staged_source = ROOT / candidate["path"]
            staged_raw = staged_source.read_bytes()
            if len(staged_raw) != candidate["bytes"] or sha(staged_raw) != candidate["sha256"]:
                raise ValueError("V8_SOURCE_ROW_MISMATCH:" + relative)
            expected_before = v8_rows[relative]["before"]
            if expected_before.get("exists"):
                if (current_before is None or current_before["bytes"] != expected_before["bytes"]
                        or current_before["sha256"] != expected_before["sha256"]):
                    raise ValueError("V8_BEFOREIMAGE_NOT_CURRENT:" + relative)
            elif current_before is not None:
                raise ValueError("V8_NEW_FILE_ALREADY_EXISTS:" + relative)
            mode = staged_source.stat().st_mode & 0o777
        else:
            if current_before is None:
                raise ValueError("V23_ALLOWED_PATH_HAS_NO_CURRENT_BODY:" + relative)
            staged_raw = live.read_bytes()
            mode = live.stat().st_mode & 0o777

        destination = STAGE / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(staged_raw)
        destination.chmod(mode)
        rows.append({"path": relative, "current_c0c_before": current_before,
                     "after": {"bytes": len(staged_raw), "sha256": sha(staged_raw), "mode": mode},
                     "v8_overlay": relative in v8_rows})

    # Exact scope/provenance is kept beside the staged tree for later source-contract derivation.
    value = {
        "schema": "runtime99-v8-composite-stage-v1",
        "status": "STAGED_C0C_SOURCE_PLUS_REVIEWED_V8_OVERLAY_NOT_INSTALLED",
        "controller_source_parent": {"freeze": ref("evidence/source/freeze.json"),
                                      "build": ref("evidence/build/manifest.json")},
        "v8_candidate_ref": ref(V8_MANIFEST_REL),
        "v8_root_review_ref": ref(V8_REVIEW_REL),
        "v23_stage_manifest_ref": ref(V23_MANIFEST_REL),
        "v23_preflight_metadata_ref": ref(V23_PREFLIGHT_REL),
        "v23_allowed_source_paths": sorted(v23_allowed),
        "v8_source_paths": sorted(v8_paths),
        "allowed_source_paths": sorted(allowed),
        "files": rows,
        "campaign_admission": False,
        "deployment_authorized": False,
        "native_requalification_claimed": False,
        "canonical_changed": False,
    }
    out = HERE / "composite-stage-v1.json"
    out.write_text(json.dumps(value, sort_keys=True, indent=2) + "\n")
    print(json.dumps({"path": out.relative_to(ROOT).as_posix(), "bytes": out.stat().st_size,
                      "sha256": sha(out.read_bytes()), "source_paths": len(rows)}, sort_keys=True))


if __name__ == "__main__":
    main()
