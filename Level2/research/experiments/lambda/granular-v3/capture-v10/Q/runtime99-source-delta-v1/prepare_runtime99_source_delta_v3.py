"""Local-only, bounded source delta builder for the frozen runtime99 transition.

No network, AWS, reserve access, deployment, Lambda invocation, or canonical writes.
Archive creation requires --prepare and the canonical freeze/build identities below.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import stat
import tarfile
from pathlib import Path
from pathlib import PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "Q/runtime99-source-delta-v1/package-v3"
FREEZE_SHA = "a4e62859da4a348e8545dea37e828e1d2c9d782ae6d436412480d91dfbb9672c"
BUILD_SHA = "49420951b6d9fc65386337fc03269bebefb1cc0ecadcc286d39e69635a63caf1"
BUILD_CANDIDATE_SHA = "49420951b6d9fc65386337fc03269bebefb1cc0ecadcc286d39e69635a63caf1"
STAGED_SHA = "c06f51775a1ff7f510b5237447f99008ac557eaa0a7d139703450edc7485496c"
TRANSITION_SHA = "26ee807bdf677be03c20f50756bff8d961124d3fee547fdc8a7f7b4c9892d307"
SOURCE_CANDIDATE_SHA = "0f2a895c46430e438f246188dab42310f5cfd4253df62458745896fdc523dd9d"
PREFLIGHT_SHA = "22a90c9eea3e2f0e0b339cb9551b6baa02bcd86a36967e279a88890716805b08"
SOURCE_REVIEW_SHA = "258d2919d4b7bc94186d7eee7df0623e0ddedea575d234e3771bd079c33df51b"
V18 = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1/wip-v18"
STAGED = f"{V18}/staged-manifest-v18.json"
TRANSITION = f"{V18}/strict-source-transition-result-v1.json"
BUILD_CANDIDATE = f"{V18}/postfreeze-build-candidate-v1.json"
PREFLIGHT = f"{V18}/preflight-result-v9.json"
SOURCE_CANDIDATE = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1/source-transition-candidate-v1.json"
REVIEW = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1/source-transition-root-review-v1.json"
BASE_CLOSURE = "Q/source-seventeen-delta-v1/composite-remote-closure-v10.json"
BASE_CLOSURE_SHA = "1b71586b410396cb132b0d89d61b4154f59e3091534052467a5ba782793f2a5f"
BASELINE_FREEZE_SHA = "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
CHANGED = (
    "python/campaign.py", "python/controller.py",
    "python/current_generation_archive_auditor.py",
    "python/current_native_qualification_transition.py",
    "python/hosted_native_adoption/hosted_native_adoption_candidate.py",
    "python/readiness_budget_epoch_admission.py", "python/readiness_cell_cap_extension.py",
    "python/runtime99_controller_bridge.py", "python/runtime99_readiness_continuity.py",
    "tests/test_readiness_budget_epoch_admission.py", "tests/test_readiness_budget_epoch_policy.py",
    "tests/test_runtime99_controller_bridge.py",
)
MAX_FILE = 8 * 1024 * 1024
MAX_RAW = 64 * 1024 * 1024
MAX_GZIP = 32 * 1024 * 1024


def need(ok: bool, code: str) -> None:
    if not ok:
        raise ValueError(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read(rel: str, cap: int = MAX_FILE) -> bytes:
    p = Path(rel)
    need(not p.is_absolute() and ".." not in p.parts and "\\" not in rel, "UNSAFE_PATH")
    at = ROOT
    for i, part in enumerate(p.parts):
        at = at / part
        st = at.lstat()
        need(not stat.S_ISLNK(st.st_mode) and (i == len(p.parts)-1 or stat.S_ISDIR(st.st_mode)), "SYMLINK_OR_PATH_TYPE:" + rel)
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, "FILE_CAP_OR_TYPE:" + rel)
    body = at.read_bytes()
    need(len(body) == st.st_size, "SHORT_READ:" + rel)
    return body


def ref(rel: str, cap: int = MAX_FILE) -> dict:
    body = read(rel, cap)
    return {"path": rel, "bytes": len(body), "sha256": sha(body)}


def rows(freeze: dict) -> dict:
    result = {}
    for row in freeze.get("artifacts", []):
        path = row.get("path")
        need(isinstance(path, str) and path not in result, "FREEZE_DUPLICATE_PATH")
        result[path] = {"bytes": row.get("bytes"), "sha256": row.get("sha256")}
    return result


def safe_member_name(name: str) -> str:
    p = PurePosixPath(name)
    need(isinstance(name, str) and name and not p.is_absolute() and "\\" not in name and ":" not in name and all(part not in ("", ".", "..") for part in name.split("/")), "UNSAFE_V10_MEMBER_NAME")
    return name


def inherited_v10_members(closure: dict) -> tuple[dict[tuple[int, str], list[list[str]]], dict]:
    """Index verified old archive bodies by exact size/hash, independent of local alias paths."""
    outer = closure["outer_full_get"]
    descriptor_ref = outer["descriptor_ref"]
    descriptor_raw = read(descriptor_ref["path"], 256 * 1024)
    need(len(descriptor_raw) == descriptor_ref["bytes"] and sha(descriptor_raw) == descriptor_ref["sha256"], "V10_OUTER_DESCRIPTOR_REF")
    descriptor = json.loads(descriptor_raw)
    archive_row = descriptor.get("archive", {})
    packet_raw = read(archive_row.get("path", ""), MAX_GZIP)
    need(len(packet_raw) == outer["bytes"] and sha(packet_raw) == outer["sha256"] == archive_row.get("sha256"), "V10_PACKET_LOCAL_IDENTITY")
    found: dict[tuple[int, str], list[list[str]]] = {}
    pending = [(packet_raw, 0, [])]
    total_uncompressed = 0
    while pending:
        raw, depth, chain = pending.pop()
        need(depth <= 3, "V10_NESTED_ARCHIVE_DEPTH")
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tf:
            infos = tf.getmembers()
            need(len(infos) <= 1000, "V10_TAR_MEMBER_CAP")
            names = [safe_member_name(info.name) for info in infos]
            need(len(names) == len(set(names)), "V10_DUPLICATE_MEMBER_NAME")
            for info in infos:
                need(info.isfile() and not info.issym() and not info.islnk() and info.size <= MAX_RAW, "V10_MEMBER_TYPE_OR_CAP")
                body = tf.extractfile(info).read(info.size + 1)
                need(len(body) == info.size, "V10_MEMBER_SHORT_READ")
                total_uncompressed += len(body)
                need(total_uncompressed <= 256 * 1024 * 1024, "V10_EXPANDED_TOTAL_CAP")
                identity = (len(body), sha(body))
                found.setdefault(identity, []).append(chain + [info.name])
                if info.name.endswith((".tar.gz", ".tgz")):
                    pending.append((body, depth + 1, chain + [info.name]))
    provenance = {"base_composite_sha256": BASE_CLOSURE_SHA, "archive_sha256": outer["sha256"], "archive_bytes": outer["bytes"], "full_get_request_id": outer.get("request_id"), "full_get_proof_ref": outer.get("proof_ref"), "all_members_verified": outer.get("all_members_verified") is True, "nested_source_delta_members_verified": outer.get("nested_source_delta_members_verified") is True}
    need(provenance["all_members_verified"] and provenance["nested_source_delta_members_verified"], "V10_REMOTE_PROVENANCE_FLAGS")
    return found, provenance


def validate() -> dict:
    freeze_raw = read("evidence/source/freeze.json", 32 * 1024 * 1024)
    build_raw = read("evidence/build/manifest.json", 2 * 1024 * 1024)
    staged_raw = read(STAGED, 512 * 1024)
    transition_raw = read(TRANSITION, 512 * 1024)
    candidate_raw = read(BUILD_CANDIDATE, 512 * 1024)
    source_candidate_raw = read(SOURCE_CANDIDATE, 512 * 1024)
    preflight_raw = read(PREFLIGHT, 512 * 1024)
    base_raw = read(BASE_CLOSURE, 128 * 1024)
    need(sha(freeze_raw) == FREEZE_SHA, "CANONICAL_FREEZE_IDENTITY")
    need(sha(build_raw) == BUILD_SHA and len(build_raw) == 12278, "CANONICAL_BUILD_NOT_PUBLISHED_OR_MISMATCH")
    need(sha(staged_raw) == STAGED_SHA, "STAGED_MANIFEST_IDENTITY")
    need(sha(transition_raw) == TRANSITION_SHA, "STRICT_TRANSITION_PROOF_IDENTITY")
    need(sha(candidate_raw) == BUILD_CANDIDATE_SHA and len(candidate_raw) == 12278, "BUILD_CANDIDATE_IDENTITY")
    need(sha(source_candidate_raw) == SOURCE_CANDIDATE_SHA and len(source_candidate_raw) == 14308, "SOURCE_CANDIDATE_IDENTITY")
    need(sha(preflight_raw) == PREFLIGHT_SHA and len(preflight_raw) == 24730, "V18_PREFLIGHT_IDENTITY")
    need(sha(base_raw) == BASE_CLOSURE_SHA, "BASE_COMPOSITE_IDENTITY")
    base = json.loads(base_raw)
    need(base.get("status") == "CURRENT_SOURCE_BUILD_BYTES_PRESERVED_AND_VERIFIED_NOT_CAMPAIGN_ADMISSION", "BASE_COMPOSITE_STATUS")
    outer = base.get("outer_full_get", {})
    need(outer.get("all_members_verified") is True and outer.get("nested_source_delta_members_verified") is True, "BASE_OUTER_FULL_GET_STATE")
    freeze, build = json.loads(freeze_raw), json.loads(build_raw)
    staged, transition = json.loads(staged_raw), json.loads(transition_raw)
    build_candidate = json.loads(candidate_raw)
    source_candidate, preflight = json.loads(source_candidate_raw), json.loads(preflight_raw)
    need(freeze.get("status") == "FROZEN" and len(freeze.get("artifacts", [])) == 46004, "FREEZE_SHAPE")
    need(build.get("source_freeze_sha256") == FREEZE_SHA, "BUILD_FREEZE_BINDING")
    need(staged.get("schema") == "runtime99-controller-bridge-stage-manifest-v1" and staged.get("parent_freeze_sha256") == "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084", "STAGED_BINDING")
    need(staged.get("campaign_admission") is False and staged.get("deployment_authorized") is False, "STAGED_FLAGS")
    need(transition.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION" and transition.get("campaign_admission") is False and transition.get("deployment_authorized") is False and transition.get("scientific_qualification_reuse") is False, "TRANSITION_STATUS_OR_FLAGS")
    need(transition.get("binding", {}).get("changed_paths") == sorted(CHANGED), "TRANSITION_CHANGED_PATH_BINDING")
    need(build_candidate.get("source_freeze_sha256") == FREEZE_SHA and build_candidate.get("status") in ("BUILD_CANDIDATE_READY", "POSTFREEZE_BUILD_CANDIDATE_READY", None), "BUILD_CANDIDATE_BINDING")
    need(source_candidate.get("status") == "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_NOT_ADMISSION" and source_candidate.get("source_patch_paths") == sorted(CHANGED), "SOURCE_CANDIDATE_BINDING")
    need(preflight.get("status") == "RUNTIME99_CONTROLLER_SUCCESSOR_PREFLIGHT_VALIDATED_PENDING_ROOT_REVIEW", "PREFLIGHT_STATUS")
    current = rows(freeze)
    need(len(current) == 46004 and set(CHANGED) <= set(current), "CURRENT_SOURCE_PATHSET")
    staged_rows = {r.get("path"): r for r in staged.get("files", [])}
    need(set(staged_rows) == set(CHANGED), "STAGED_PATHSET")
    parent_freeze_ref = source_candidate.get("parent_refs", {}).get("freeze")
    need(isinstance(parent_freeze_ref, dict) and parent_freeze_ref.get("sha256") == BASELINE_FREEZE_SHA and parent_freeze_ref.get("bytes") == 15144781, "PARENT_FREEZE_REF")
    need(transition.get("binding", {}).get("active_current", {}).get("source_freeze_sha256") == parent_freeze_ref["sha256"], "STRICT_PARENT_FREEZE_BINDING")
    need(transition.get("binding", {}).get("active_current", {}).get("source_freeze_sha256") == parent_freeze_ref["sha256"], "STRICT_PARENT_FREEZE_BINDING")
    baseline_raw = read(parent_freeze_ref["path"], 32 * 1024 * 1024)
    need(len(baseline_raw) == parent_freeze_ref["bytes"] and sha(baseline_raw) == parent_freeze_ref["sha256"], "PARENT_FREEZE_BODY_IDENTITY")
    baseline = rows(json.loads(baseline_raw))
    need(set(current) - set(baseline) == {"python/runtime99_controller_bridge.py", "python/runtime99_readiness_continuity.py", "tests/test_runtime99_controller_bridge.py"}, "EXPECTED_ADDITIONS")
    need(set(baseline) - set(current) == set(), "UNEXPECTED_REMOVALS")
    changed = sorted(p for p in current if current[p] != baseline.get(p))
    need(tuple(changed) == tuple(sorted(CHANGED)), "EXACT_12_SOURCE_DELTA")
    for path in CHANGED:
        row, stage = current[path], staged_rows[path]
        need(stage.get("staged_bytes") == row["bytes"] and stage.get("staged_sha256") == row["sha256"], "STAGED_SOURCE_BINDING:" + path)
        patch = source_candidate.get("source_patch_map", {}).get(path)
        after = patch.get("after", {}) if isinstance(patch, dict) else {}
        before = patch.get("before", {}) if isinstance(patch, dict) else {}
        need(after == row and before == baseline.get(path), "SOURCE_CANDIDATE_PATCH_MAP:" + path)
    members = []
    for path in CHANGED:
        body = read(path, 4 * 1024 * 1024)
        row = current[path]
        need(len(body) == row["bytes"] and sha(body) == row["sha256"], "CANONICAL_SOURCE_BODY:" + path)
        st = (ROOT / path).lstat()
        members.append({"source_path": path, "archive_member": "source-delta/" + path, "bytes": len(body), "sha256": sha(body), "mode": stat.S_IMODE(st.st_mode), "body": body})
    proof_paths = [STAGED, TRANSITION, BUILD_CANDIDATE, SOURCE_CANDIDATE, PREFLIGHT, "evidence/build/manifest.json", BASE_CLOSURE]
    refs = [base.get("base", {}).get("remote_proof_ref"), base.get("prior_composite", {}).get("remote_packet_proof_ref"), outer.get("descriptor_ref"), outer.get("manifest_ref"), outer.get("local_member_audit_ref"), outer.get("proof_ref")]
    for item in refs:
        need(isinstance(item, dict) and isinstance(item.get("path"), str), "BASE_PROOF_REF_SHAPE")
        body = read(item["path"], 4 * 1024 * 1024)
        need(len(body) == item.get("bytes") and sha(body) == item.get("sha256"), "BASE_PROOF_REF_BINDING:" + item["path"])
        if item == outer.get("proof_ref"):
            old_proof = json.loads(body)
            need(old_proof.get("status") == "FULL_REMOTE_CONTROL_PACKET_AND_ALL_MEMBERS_VERIFIED" and old_proof.get("full_get") == {"bytes": outer.get("bytes"), "sha256": outer.get("sha256")} and old_proof.get("member_audit", {}).get("all_members_verified") is True, "BASE_OUTER_FULL_GET_PROOF")
        if item["path"] not in proof_paths:
            proof_paths.append(item["path"])
    need((ROOT / REVIEW).is_file() and not (ROOT / REVIEW).is_symlink(), "ROOT_TRANSITION_REVIEW_REQUIRED")
    proof_paths.append(REVIEW)
    review_doc = json.loads(read(REVIEW, 2 * 1024 * 1024))
    need(review_doc.get("status") == "ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION" and review_doc.get("campaign_admission") is False and review_doc.get("deployment_authorized") is False and review_doc.get("scientific_qualification_reuse") is False, "ROOT_TRANSITION_REVIEW_STATUS")
    need(review_doc.get("source_patch_paths") == sorted(CHANGED), "ROOT_REVIEW_SOURCE_PATH_BINDING")
    need(review_doc.get("source_patch_map") == source_candidate.get("source_patch_map"), "ROOT_REVIEW_PATCH_MAP_BINDING")
    source_review_ref = transition.get("binding", {}).get("source_review_ref")
    need(source_review_ref == {"path": REVIEW, "bytes": 13216, "sha256": SOURCE_REVIEW_SHA} and review_doc.get("candidate_ref") == {"path": SOURCE_CANDIDATE, "bytes": 14308, "sha256": SOURCE_CANDIDATE_SHA}, "STRICT_REVIEW_CANDIDATE_BINDING")
    inherited_members, inherited_provenance = inherited_v10_members(base)
    strict_refs = transition.get("binding", {}).get("proof_refs")
    need(isinstance(strict_refs, list) and 0 < len(strict_refs) <= 128, "STRICT_PROOF_REF_LIST")
    inherited_refs, new_proof_paths = [], []
    for item in strict_refs:
        need(isinstance(item, dict) and set(("path", "bytes", "sha256")) <= set(item), "STRICT_PROOF_REF_SHAPE")
        body = read(item["path"], 32 * 1024 * 1024)
        need(len(body) == item["bytes"] and sha(body) == item["sha256"], "STRICT_PROOF_REF_BODY:" + item["path"])
        if item["path"] == "evidence/source/freeze.json":
            continue
        identity = (item["bytes"], item["sha256"])
        if identity in inherited_members:
            inherited_refs.append({**item, "provenance": inherited_provenance, "remote_archive_member_chains": inherited_members[identity]})
        else:
            new_proof_paths.append(item["path"])
    proof_paths.extend(new_proof_paths)
    proof_paths = list(dict.fromkeys(proof_paths))
    proof_members = []
    for path in proof_paths:
        body = read(path, 32 * 1024 * 1024)
        st = (ROOT / path).lstat()
        proof_members.append({"source_path": path, "archive_member": "proofs/" + path, "bytes": len(body), "sha256": sha(body), "mode": stat.S_IMODE(st.st_mode), "body": body})
    inventory = [{k: v for k, v in m.items() if k != "body"} for m in members]
    inventory_raw = (json.dumps({"schema": "runtime99-source-path-inventory-v3", "source_freeze_sha256": FREEZE_SHA, "source_member_count": 46004, "changed_paths": list(CHANGED), "members": inventory}, sort_keys=True, indent=2) + "\n").encode()
    freeze_body = read("evidence/source/freeze.json", 32 * 1024 * 1024)
    need(sha(freeze_body) == FREEZE_SHA, "FREEZE_DRIFT_BEFORE_ARCHIVE")
    control = {
        "schema": "runtime99-source-delta-control-v3",
        "status": "LOCAL_SOURCE_DELTA_VERIFIED_PENDING_REVIEW_AND_REMOTE_READBACK",
        "source_freeze": ref("evidence/source/freeze.json", 32 * 1024 * 1024),
        "build_manifest": ref("evidence/build/manifest.json", 2 * 1024 * 1024),
        "build_candidate": ref(BUILD_CANDIDATE, 512 * 1024),
        "staged_manifest": ref(STAGED, 512 * 1024),
        "strict_transition_proof": ref(TRANSITION, 512 * 1024),
        "root_transition_review": ref(REVIEW, 2 * 1024 * 1024) if REVIEW in proof_paths else None,
        "prior_composite_closure": ref(BASE_CLOSURE, 128 * 1024),
        "changed_paths": list(CHANGED), "source_member_count": 46004,
        "base_composite_closure_sha256": BASE_CLOSURE_SHA,
        "inherited_remote_proof_refs": inherited_refs,
        "campaign_admission": False, "deployment_authorized": False,
        "full_qualification_claim": False, "native_recompiled_by_archiver": False,
        "lambda_invoked": False,
    }
    control_raw = (json.dumps(control, sort_keys=True, indent=2) + "\n").encode()
    all_members = members + proof_members + [
        {"source_path": "evidence/source/freeze.json", "archive_member": "controls/evidence/source/freeze.json", "bytes": len(freeze_body), "sha256": sha(freeze_body), "mode": 0o644, "body": freeze_body},
        {"source_path": "<inventory>", "archive_member": "controls/source-path-inventory-v3.json", "bytes": len(inventory_raw), "sha256": sha(inventory_raw), "mode": 0o644, "body": inventory_raw},
        {"source_path": "<control>", "archive_member": "controls/runtime99-source-delta-control-v3.json", "bytes": len(control_raw), "sha256": sha(control_raw), "mode": 0o644, "body": control_raw}]
    raw_total = sum(x["bytes"] for x in all_members)
    need(raw_total <= MAX_RAW, "RAW_ARCHIVE_CAP")
    member_names = [item["archive_member"] for item in all_members]
    need(len(member_names) == len(set(member_names)), "DUPLICATE_OUTPUT_MEMBER_NAME")
    return {"members": all_members, "control": control, "control_raw": control_raw, "inventory": inventory, "raw_total": raw_total, "changed": changed, "strict_proof_ref_count": len(strict_refs), "inherited_proof_ref_count": len(inherited_refs), "new_proof_paths": new_proof_paths}


def materialize() -> dict:
    need(not OUT.exists() and not OUT.is_symlink(), "OUTPUT_EXISTS")
    v = validate()
    OUT.mkdir(parents=True, exist_ok=False)
    archive = OUT / "runtime99-source-delta-v3.tar.gz"
    with archive.open("xb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
            with tarfile.open(fileobj=gz, mode="w") as tf:
                for m in v["members"]:
                    info = tarfile.TarInfo(m["archive_member"])
                    info.size, info.mode = m["bytes"], m["mode"]
                    info.uid = info.gid = info.mtime = 0
                    info.uname = info.gname = ""
                    tf.addfile(info, io.BytesIO(m["body"]))
    archive_raw = archive.read_bytes()
    need(len(archive_raw) <= MAX_GZIP, "GZIP_ARCHIVE_CAP")
    audit_members = []
    with tarfile.open(archive, "r:gz") as tf:
        infos = tf.getmembers()
        expected = {m["archive_member"]: m for m in v["members"]}
        need(len(infos) == len(expected) and {i.name for i in infos} == set(expected), "ARCHIVE_MEMBER_SET")
        for info in infos:
            row = expected[info.name]
            need(info.isfile() and not info.issym() and not info.islnk() and info.mode == row["mode"], "ARCHIVE_MEMBER_TYPE_MODE")
            body = tf.extractfile(info).read(row["bytes"] + 1)
            need(len(body) == row["bytes"] and sha(body) == row["sha256"], "ARCHIVE_MEMBER_BODY")
            audit_members.append({k: row[k] for k in ("archive_member", "bytes", "sha256", "mode")})
    manifest = {"schema": "runtime99-source-delta-manifest-v3", "status": "LOCAL_SOURCE_DELTA_VERIFIED_PENDING_REVIEW_AND_REMOTE_READBACK", "control": v["control"], "source_inventory": v["inventory"], "inherited_remote_proof_refs": v["control"]["inherited_remote_proof_refs"], "proof_members": [{k: m[k] for k in ("source_path", "archive_member", "bytes", "sha256", "mode")} for m in v["members"] if m["archive_member"].startswith("proofs/")], "archive": {"path": archive.name, "bytes": len(archive_raw), "sha256": sha(archive_raw)}, "member_count": len(audit_members), "raw_bytes": sum(m["bytes"] for m in audit_members)}
    manifest_raw = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode()
    audit = {"schema": "runtime99-source-delta-local-audit-v3", "status": "ALL_MEMBERS_VERIFIED", "archive_sha256": sha(archive_raw), "archive_bytes": len(archive_raw), "manifest_sha256": sha(manifest_raw), "member_count": len(audit_members), "raw_bytes": sum(m["bytes"] for m in audit_members), "members": audit_members}
    audit_raw = (json.dumps(audit, sort_keys=True, indent=2) + "\n").encode()
    desc = {"schema": "runtime99-source-delta-descriptor-v3", "status": "LOCAL_SOURCE_DELTA_VERIFIED_PENDING_REVIEW_AND_REMOTE_READBACK", "manifest": {"path": "manifest-v3.json", "bytes": len(manifest_raw), "sha256": sha(manifest_raw)}, "archive": {"path": archive.name, "bytes": len(archive_raw), "sha256": sha(archive_raw)}, "local_audit": {"path": "local-audit-v3.json", "bytes": len(audit_raw), "sha256": sha(audit_raw)}, "source_freeze_sha256": FREEZE_SHA, "build_manifest_sha256": BUILD_SHA, "source_member_count": 46004, "changed_path_count": 12, "campaign_admission": False, "deployment_authorized": False, "full_qualification_claim": False, "lambda_invoked": False}
    for name, body in (("manifest-v3.json", manifest_raw), ("local-audit-v3.json", audit_raw), ("descriptor-v3.json", (json.dumps(desc, sort_keys=True, indent=2)+"\n").encode())):
        with (OUT / name).open("xb") as f:
            f.write(body)
            f.flush()
    return {"status": audit["status"], "path": str(OUT.relative_to(ROOT)), "archive_bytes": len(archive_raw), "archive_sha256": sha(archive_raw), "member_count": len(audit_members)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--prepare", action="store_true", help="create local source archive only after all pinned identities match")
    ap.add_argument("--check-only", action="store_true", help="validate all pinned source/proof bindings and report counts without writing archive files")
    args = ap.parse_args()
    if args.check_only:
        v = validate()
        print(json.dumps({"status": "LOCAL_BINDINGS_VALIDATED_NO_FILES_WRITTEN", "canonical_freeze_sha256": FREEZE_SHA, "canonical_build_sha256": BUILD_SHA, "source_member_count": 46004, "changed_path_count": len(v["changed"]), "strict_proof_ref_count": v["strict_proof_ref_count"], "inherited_proof_ref_count": v["inherited_proof_ref_count"], "new_proof_body_count": len(v["new_proof_paths"]), "raw_member_bytes": v["raw_total"], "tar_member_count": len(v["members"]), "archive_output_created": False}, sort_keys=True))
        return 0
    if not args.prepare:
        print("REFUSED: local archive creation requires explicit --prepare; no files written")
        return 2
    print(json.dumps(materialize(), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
