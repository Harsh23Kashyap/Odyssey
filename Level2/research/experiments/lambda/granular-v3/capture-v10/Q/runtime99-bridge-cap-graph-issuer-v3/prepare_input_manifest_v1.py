#!/usr/bin/env python3
"""Prepare a pinned, explicitly incomplete v3 graph-input manifest template."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = HERE / "issuer-input-manifest-draft-v1.json"
EXPECTED_SHA = {
    "evidence/source/freeze.json": "e6be8f2f3ce1e73fa1928bd407ef0ad751ac559b328a0a1da520f5f0b24fb7e1",
    "evidence/build/manifest.json": "ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504",
    "Q/runtime99-controller-allowlist-v22/postfreeze-build-candidate-v1.json": "ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504",
    "evidence/actions/cf0d886456224fce83aa7df337985b9e/terminal.json": "82d6db6701fac72638ba5baa88dab9b4ae8df914868d3933ef483c8c5330d73e",
    "evidence/actions/cf0d886456224fce83aa7df337985b9e/runtime99-native-build-rekey-publication.json": "6663f212b6d7afab42f4e6e617d91a274e213258194ecf56be60c5b6cf7662f8",
    "Q/runtime99-controller-allowlist-v22/strict-source-transition-result-v1.json": "6d1a63d3cba1ab1c5f58d02798480ba1295831bbc5004b95fc1323ff0a8fa8fa",
    "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1/source-transition-candidate-v1.json": "73bdd2f990be93582f47e6bb7cbfa0fab1c76ecedb4a730186b57e6432b7d093",
    "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1/source-transition-root-review-v1.json": "37a96fc60af0cb51a9a7a9c73c95921f2c5ebccd76228b36720d6741555f784c",
    "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v4.json": "f5e10e7022a899bcae45e8ee942f2d61b090b484f2e32cbd87b9a81f0abbe4d8",
    "python/readiness_cell_cap_extension.py": "dcc57c03d1dd84f6ad9d19e188d842c4ceacf7909763620509e3582f01715c2a",
    "python/readiness_budget_epoch_admission.py": "90f785a27f53ee58f4b45e534a6431e60ceca67b6d645570cc2720eb0b014499",
    "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/owner-consent-v1.json": "108ef096a82761318484006ab09373f22a603780c4d4a22b9d1822c716c2dc85",
    "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/runtime99-continuity-v1/contract.json": "5dc30b8c3103a95ee06ddf44038e6f45e33eff54dd7c1364aca39362f3294f5f",
    "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/runtime99-continuity-v1/validation-result-v2.json": "13cf3eb13e7bcd7596acaf95200edcadbf7ff5b3aa37db48359d94790e5293f2",
    "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v2/python/runtime99_readiness_continuity.py": "3f5bec9dce404f9c39b13009f05e08ff095c33b5c0b4a5bc8657b67fd7b6938a",
    "evidence/deployment/generations/99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084/2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b/index.json": "ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee",
}


def file_ref(rel: str) -> dict:
    p = ROOT / rel
    if p.is_symlink() or not p.is_file():
        raise SystemExit("REF_PATH_NOT_REGULAR:" + rel)
    raw = p.read_bytes()
    st = p.stat()
    if len(raw) != st.st_size:
        raise SystemExit("REF_SHORT_READ:" + rel)
    actual = hashlib.sha256(raw).hexdigest()
    if rel in EXPECTED_SHA and actual != EXPECTED_SHA[rel]:
        raise SystemExit("PIN_DRIFT:" + rel)
    return {"path": rel, "bytes": len(raw), "sha256": actual}


def write_new(path: Path, raw: bytes) -> None:
    if path.exists() or path.is_symlink():
        raise SystemExit("DRAFT_ALREADY_EXISTS")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "wb") as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    os.link(tmp, path)
    tmp.unlink()
    dfd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def main() -> None:
    tri = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1"
    bridge = tri + "/controller-runtime99-bridge-candidate-v1"
    source_gate = "Q/runtime99-controller-allowlist-v22/strict-source-transition-result-v1.json"
    parent_freeze = "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
    parent_build = "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
    parent_index = "ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee"
    successor_freeze = "e6be8f2f3ce1e73fa1928bd407ef0ad751ac559b328a0a1da520f5f0b24fb7e1"
    successor_build = "ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504"
    cap_rel = tri + "/candidate-v4.json"
    module_rel = "python/readiness_cell_cap_extension.py"
    admission_rel = "python/readiness_budget_epoch_admission.py"
    source_rel = bridge + "/source-transition-candidate-v1.json"
    review_rel = bridge + "/source-transition-root-review-v1.json"
    owner_rel = tri + "/owner-consent-v1.json"
    continuity_dir = tri + "/runtime99-continuity-v1"
    publication_action = "evidence/actions/cf0d886456224fce83aa7df337985b9e"

    cap = json.loads((ROOT / cap_rel).read_bytes())
    require_cells = {
        "Q3-sf2-m10240-n1": 9,
        "Q6-sf2-m10240-n1": 7,
        "Q1-sf5-m10240-n1": 7,
        "Q6-sf5-m10240-n2": 6,
    }
    if cap.get("status") != "OWNER_APPROVED_ROOT_REVIEW_PENDING":
        raise SystemExit("CAP_CANDIDATE_NOT_PENDING")
    if any(cap.get("proposed_absolute_cell_caps", {}).get(k) != v for k, v in require_cells.items()):
        raise SystemExit("CAP_TARGET_DRIFT")
    if len(cap.get("proposed_absolute_cell_caps", {})) != 40:
        raise SystemExit("CAP_MAP_NOT_40_CELLS")
    current_caps = cap.get("current_absolute_cell_caps", {})
    proposed_caps = cap.get("proposed_absolute_cell_caps", {})
    changed_caps = {k for k in current_caps if current_caps.get(k) != proposed_caps.get(k)}
    if (len(current_caps) != 40
            or current_caps.get("Q3-sf2-m10240-n1") != 9
            or current_caps.get("Q6-sf2-m10240-n1") != 5
            or current_caps.get("Q1-sf5-m10240-n1") != 5
            or current_caps.get("Q6-sf5-m10240-n2") != 4
            or changed_caps != {"Q6-sf2-m10240-n1", "Q1-sf5-m10240-n1", "Q6-sf5-m10240-n2"}):
        raise SystemExit("CAP_SUCCESSOR_CHANGES_OUTSIDE_APPROVED_THREE_CELLS")
    scope = cap.get("scope", {})
    if (scope.get("shared_readiness_ceiling_before") != 231
            or scope.get("shared_readiness_ceiling_after") != 231
            or scope.get("global_attempt_ceiling_before") != 15584
            or scope.get("global_attempt_ceiling_after") != 15584
            or scope.get("all_previous_dispatches_remain_charged") is not True
            or scope.get("all_other_cells_unchanged") is not True
            or scope.get("dispatch_refunds") is not False):
        raise SystemExit("CAP_BUDGET_INVARIANT_DRIFT")

    source = json.loads((ROOT / source_rel).read_bytes())
    source_review = json.loads((ROOT / review_rel).read_bytes())
    gate = json.loads((ROOT / source_gate).read_bytes())
    gate_binding = gate.get("binding", {})
    if (gate.get("status") != "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"
            or gate_binding.get("successor") != {"source_freeze_sha256": successor_freeze,
                                                  "build_manifest_sha256": successor_build}
            or gate_binding.get("active_current", {}).get("source_freeze_sha256") != parent_freeze
            or gate_binding.get("active_current", {}).get("build_manifest_sha256") != parent_build
            or gate_binding.get("active_current", {}).get("deployment_index_sha256") != parent_index
            or gate_binding.get("campaign_admission") is not False
            or gate_binding.get("deployment_authorized") is not False
            or gate_binding.get("scientific_qualification_reuse") is not False):
        raise SystemExit("STRICT_SOURCE_GATE_BINDING_MISMATCH")
    if (source_review.get("candidate_ref") != file_ref(source_rel)
            or source_review.get("successor_freeze_ref") != file_ref("evidence/source/freeze.json")
            or source_review.get("successor_build_ref") != file_ref("Q/runtime99-controller-allowlist-v22/postfreeze-build-candidate-v1.json")
            or source_review.get("runtime_parent", {}).get("source_freeze_sha256") != parent_freeze
            or source_review.get("runtime_parent", {}).get("build_manifest_sha256") != parent_build
            or source_review.get("runtime_parent", {}).get("deployment_index_sha256") != parent_index
            or source.get("source_patch_paths") != gate_binding.get("changed_paths")):
        raise SystemExit("SOURCE_TRANSITION_REVIEW_BINDING_MISMATCH")

    terminal = json.loads((ROOT / (publication_action + "/terminal.json")).read_bytes())
    publication = json.loads((ROOT / (publication_action + "/runtime99-native-build-rekey-publication.json")).read_bytes())
    build = json.loads((ROOT / "evidence/build/manifest.json").read_bytes())
    if (terminal.get("operation") != "runtime99-native-build-rekey-v3"
            or terminal.get("status") != "SUCCEEDED"
            or terminal.get("exit_code") != 0
            or build.get("source_freeze_sha256") != successor_freeze
            or publication.get("status") != "RUNTIME99_CONTROLLER_REKEY_PUBLISHED_NOT_FRESH_NATIVE_BUILD"
            or publication.get("source_transition", {}).get("binding", {}).get("successor") != gate_binding.get("successor")
            or publication.get("fresh_native_build_performed") is not False
            or publication.get("generation_index_created") is not False
            or publication.get("query_invoked") is not False):
        raise SystemExit("POSTPUBLICATION_SOURCE_BUILD_BINDING_MISMATCH")

    continuity = json.loads((ROOT / (continuity_dir + "/validation-result-v2.json")).read_bytes())
    if (continuity.get("source_freeze_sha256") != parent_freeze
            or continuity.get("build_manifest_sha256") != parent_build
            or continuity.get("deployment_index_sha256") != parent_index
            or continuity.get("current_dispatches") != 37
            or continuity.get("current_settled") != 37
            or continuity.get("current_eligible") != 37
            or continuity.get("new_native_qualification_claimed") is not False
            or continuity.get("query_invoked") is not False
            or continuity.get("trace_reaudit_performed") is not False
            or continuity.get("reserve_opened") is not False):
        raise SystemExit("CONTINUITY_NOT_EXACT_37_PARENT")

    owner = json.loads((ROOT / owner_rel).read_bytes())
    expected_owner_cells = [
        {"cell_id": "Q6-sf2-m10240-n1", "old_absolute_cap": 5, "new_absolute_cap": 7, "additional_attempts_max": 2},
        {"cell_id": "Q1-sf5-m10240-n1", "old_absolute_cap": 5, "new_absolute_cap": 7, "additional_attempts_max": 2},
        {"cell_id": "Q6-sf5-m10240-n2", "old_absolute_cap": 4, "new_absolute_cap": 6, "additional_attempts_max": 2},
    ]
    if (owner.get("schema") != "readiness-three-cell-owner-consent-v1"
            or owner.get("status") != "OWNER_APPROVED_NOT_ACTIVATED"
            or owner.get("cells") != expected_owner_cells
            or owner.get("maximum_additional_attempts") != 6
            or owner.get("shared_readiness_ceiling") != 231
            or owner.get("global_attempt_ceiling") != 15584
            or owner.get("all_previous_dispatches_remain_charged") is not True
            or owner.get("all_other_cells_unchanged") is not True
            or owner.get("dispatch_refunds") is not False
            or owner.get("lambda_invocation_authorized_by_this_receipt_alone") is not False):
        raise SystemExit("OWNER_CONSENT_SCOPE_MISMATCH")

    doc = {
        "schema": "runtime99-bridge-cap-graph-issuer-input-manifest-v3",
        "status": "SOURCE_PACKAGE_CLOSURE_PENDING_NOT_ISSUABLE",
        "issuer_candidate": {"path": "Q/runtime99-bridge-cap-graph-issuer-v3/issue_graph_v3_candidate.py",
                             "version": 3},
        "predecessor_runtime": {
            "source_freeze_sha256": parent_freeze,
            "build_manifest_sha256": parent_build,
            "deployment_index_sha256": parent_index,
            "worker_package_sha256": "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad",
            "telemetry_layer_sha256": "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a",
            "function_prefix": "harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75",
            "index_ref": file_ref("evidence/deployment/generations/" + parent_freeze + "/" + parent_build + "/index.json"),
        },
        "successor_source_transition": {
            "freeze_ref": file_ref("evidence/source/freeze.json"),
            "build_manifest_ref": file_ref("evidence/build/manifest.json"),
            "build_candidate_ref": file_ref("Q/runtime99-controller-allowlist-v22/postfreeze-build-candidate-v1.json"),
            "publication_terminal_ref": file_ref(publication_action + "/terminal.json"),
            "publication_result_ref": file_ref(publication_action + "/runtime99-native-build-rekey-publication.json"),
            "strict_gate_result_ref": file_ref(source_gate),
            "source_candidate_ref": file_ref(source_rel),
            "source_root_review_ref": file_ref(review_rel),
        },
        "preserved_runtime_continuity": {
            "contract_ref": file_ref(continuity_dir + "/contract.json"),
            "verifier_ref": file_ref(tri + "/candidate-v2/python/runtime99_readiness_continuity.py"),
            "result_ref": file_ref(continuity_dir + "/validation-result-v2.json"),
            "required_current_dispatches": 37,
            "required_current_settled": 37,
            "required_current_eligible": 37,
            "new_native_qualification_claimed": False,
            "query_invoked": False,
            "trace_reaudit_performed": False,
            "predecessor_551_rows_eligible": False,
        },
        "approved_cap_scope": {
            "owner_consent_ref": file_ref(owner_rel),
            "pending_cap_candidate_ref": file_ref(cap_rel),
            "cap_module_ref": file_ref(module_rel),
            "admission_module_ref": file_ref(admission_rel),
            "target_absolute_caps": require_cells,
            "cell_count": 40,
            "additional_attempts_max": 6,
            "shared_readiness_ceiling": 231,
            "global_attempt_ceiling": 15584,
            "all_previous_dispatches_remain_charged": True,
            "all_other_cells_unchanged": True,
            "dispatch_refunds": False,
        },
        "source_package_closure": {
            "closure_ref": None,
            "root_review_ref": None,
            "status": "PENDING_NEW_V5_SOURCE_CLOSURE_FULL_GET",
            "requirements": [
                "closure must bind source freeze e6be8f2f3ce1e73fa1928bd407ef0ad751ac559b328a0a1da520f5f0b24fb7e1",
                "closure must bind published build ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504",
                "closure must include the actual source package descriptor, manifest, local audit, uploader, root preservation review and complete remote full-GET proof",
                "all source package member identities must be independently revalidated before root decision issuance",
                "do not reuse the prior f693/8f366 closure as evidence for this successor",
            ],
        },
        "planned_graph_write_paths": [
            bridge + "/bridge-candidate-v1.json",
            bridge + "/root-review-v1.json",
            bridge + "/activation-v1.json",
            tri + "/candidate-v4.json",
            tri + "/root-review-v4.json",
            tri + "/activation-v4.json",
            "Q/runtime99-bridge-cap-graph-issuer-v3/history/candidate-v4-before-f5e10e7022a899bcae45e8ee942f2d61b090b484f2e32cbd87b9a81f0abbe4d8.json",
        ],
        "campaign_admission": False,
        "deployment_authorized": False,
        "query_invoked": False,
        "cloud_calls_performed_by_issuer": False,
        "writes_performed": False,
    }
    raw = (json.dumps(doc, sort_keys=True, indent=2) + "\n").encode()
    write_new(OUT, raw)
    print(json.dumps({"status": doc["status"], "manifest_ref": {"path": OUT.relative_to(ROOT).as_posix(),
          "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()},
          "known_source_build_refs_validated": True, "closure_ref": None,
          "writes_performed": False, "campaign_admission": False,
          "deployment_authorized": False, "query_invoked": False}, sort_keys=True))


if __name__ == "__main__":
    main()
