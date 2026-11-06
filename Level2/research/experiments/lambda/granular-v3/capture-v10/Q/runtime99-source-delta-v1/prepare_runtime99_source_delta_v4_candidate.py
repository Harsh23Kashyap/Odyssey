"""Candidate local-only builder for the runtime99 post-V18 source delta.

Default invocation is inert. --check-only validates inputs and audits a bounded
deterministic archive in memory; --prepare writes a local package. This script
has no network, AWS, GitHub, reserve, Lambda, deployment, or canonical-write
code. Publication proof is a required input before archive validation.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import stat
import tarfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
V21 = "Q/runtime99-controller-allowlist-v21"
OUT = HERE / "package-v4-candidate"
FREEZE = "evidence/source/freeze.json"
BUILD = "evidence/build/manifest.json"
FREEZE_SHA = "f693a310c76c48ed359cc51daf2a1fc6999421d153ebe02b1a44b633daf610d6"
FREEZE_BYTES = 15145652
ROW_COUNT = 46004
BUILD_SHA = "8f366f6d11a95b7ab385b666b34954522064a008e1c57824908ca82d07f5936b"
BUILD_CANDIDATE = f"{V21}/postfreeze-build-candidate-v1.json"
BUILD_CANDIDATE_SHA = "8f366f6d11a95b7ab385b666b34954522064a008e1c57824908ca82d07f5936b"
STRICT = f"{V21}/strict-source-transition-result-v1.json"
STRICT_SHA = "47b7946f909fb6983ddeb8925d822df89526873df395631b1cb4ffb47be3774c"
SOURCE_CANDIDATE = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1/source-transition-candidate-v1.json"
SOURCE_CANDIDATE_SHA = "e2abcca7eb30ec474e8463ac77c82def2cdf34d7b99d417f79c5c402fe92299c"
SOURCE_REVIEW = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1/source-transition-root-review-v1.json"
SOURCE_REVIEW_SHA = "6159511ba4da0e81a103a782e07f5af83d8ddf99040c25d98543d56a57e74c33"
PREFREEZE_REVIEW = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1/prefreeze-source-root-review-v1.json"
PREFREEZE_REVIEW_SHA = "35bafa1e4fc9a428112f5574677dd460c22d61881e380ce4b4c2f5ffe9bfc6ee"
PREFREEZE_REVIEW_BYTES = 13603
PREFLIGHT = f"{V21}/public-preflight-actual-replay-v1.json"
PREFLIGHT_SHA = "d12c05659bc2c96c04f8d12259bf94b44df5e68a4492ff3eb65143877405f28c"
FIXTURE_MANIFEST = f"{V21}/retired-v18-graph-fixture-v4.json"
FIXTURE_SHA = "c57f657d756daa15055f24798e9e08959694f41ab9c34aa9ea09173b3c38731e"
FIXTURE_OUTCOME = "Q/runtime99-bridge-cap-graph-issuer-v1/retired-allowlist-failure-v1/outcome.json"
FIXTURE_OUTCOME_SHA = "68a15028c12f7da1d153ff83737625b86b27de207996aeceaff4239cd3b09ccf"
PUBLISHER = "Q/runtime99-native-build-rekey-v2/publish_runtime99_build_rekey_v2.py"
PUBLISHER_SHA = "b2d9c050669f3c27396197a28528f04b8788a5547d235ed6546254d6d691658a"
PUBLISHER_BYTES = 27993
PUBLICATION_REVIEW = "Q/runtime99-native-build-rekey-v2/root-publication-review-v1.json"
PUBLICATION_REVIEW_SHA = "2c07edc46820cb7d349d11435effcac423dd1b4ed51e62a45352dbc477bd584d"
PUBLICATION_REVIEW_BYTES = 5013
PUBLICATION_TERMINAL = "evidence/actions/606b6f2b745d41348bb50c94c92f8bd1/terminal.json"
PUBLICATION_TERMINAL_SHA = "ec95237fb9d408eaae4d2a60fca90d624b6f06d543f6c457a2e22a8a5b3510c0"
PUBLICATION_TERMINAL_BYTES = 18553
PUBLICATION_RESULT = "evidence/actions/606b6f2b745d41348bb50c94c92f8bd1/runtime99-native-build-rekey-publication.json"
PUBLICATION_RESULT_SHA = "667ad51ab30c076890a0044aabfa6f8e045fa6d35242059bcb5a26c7b2a0c495"
PUBLICATION_RESULT_BYTES = 24139
BASE_DIR = HERE / "package-v3"
BASE_ARCHIVE = BASE_DIR / "runtime99-source-delta-v3.tar.gz"
BASE_ARCHIVE_SHA = "49ec9aa65c52a7a1cbf8d99e3ea26152a9f5635ba9f7b62e0e5671a871f04329"
BASE_ARCHIVE_BYTES = 2664811
BASE_CLOSURE = "Q/runtime99-source-delta-v1/composite-remote-closure-v4.json"
BASE_CLOSURE_SHA = "5fb4f118e1285911e7be559ce786ed0ab46b9c0cc63a0e0425c614944e4b7667"
BASE_FILES = (
    ("descriptor-v3.json", "6c9e42b2015a41e99cac3bc3a06608f3e32cf6a7ecfdd953ed6010a2a9fcae87", 995),
    ("manifest-v3.json", "e59041d365099aae4698f133a7267d2eb3050e9b962c5db372e034fa39ec7eeb", 83212),
    ("local-audit-v3.json", "e1a73f4e805ac005d4d32643ad48d61fab1f56d87f5ece5b8e9bd900793525cb", 8834),
    ("root-s3-preservation-review-v1.json", "5b6ffc209557ec46165918fe0f97c6c3b625934616afd8a031362784b8de8076", 2582),
    ("preserve_runtime99_source_package_v1.py", "cdfb0bbbe79d1a282a5acd60e63e4330c4ef04951a06a7f43c54fd9c4b421450", 32813),
    ("s3-preservation-proof-v1.json", "d7c854a3c9776c70bc951427594e1777726711efb63080bd7ed46d0487f5c309", 52335),
)
CHANGED = {
    "python/readiness_cell_cap_extension.py": (39502, "ddf5bb9b2f2d6a2ada352dde700a7224ec2928288ef3870ecc3a725af0c7262b"),
    "python/runtime99_controller_bridge.py": (31242, "188c2965af13b5967d0b56d3489458b846517624eec703e2ca25162dd52c8d8f"),
    "tests/test_runtime99_controller_bridge.py": (45089, "d1f17ec8829f045220e48f28f614218db0fc4f4147b7f626df0a943d4dc9028e"),
}
OLD_CHANGED = {
    "python/readiness_cell_cap_extension.py": (39502, "180799742e76a96b2f9f12982b68051b4516fda142b2b6789145bfdb70301e24"),
    "python/runtime99_controller_bridge.py": (31216, "88eaf1ff454472fcbb312f558d63e5bf62b42d389f8b80677e0042538d5720b7"),
    "tests/test_runtime99_controller_bridge.py": (37987, "d460bd5d16e7b24521e808449a6f5cbdfff47a0698d9ae9f5ff873aca16d8730"),
}
MAX_FILE = 32 * 1024 * 1024
MAX_RAW = 96 * 1024 * 1024
MAX_GZIP = 32 * 1024 * 1024


def need(ok: bool, code: str) -> None:
    if not ok:
        raise ValueError(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read(rel: str, cap: int = MAX_FILE) -> bytes:
    p = PurePosixPath(rel)
    need(isinstance(rel, str) and rel and not p.is_absolute() and "\\" not in rel and ":" not in rel and all(x not in ("", ".", "..") for x in rel.split("/")), "UNSAFE_RELATIVE_PATH")
    at = ROOT
    parts = p.parts
    for i, part in enumerate(parts):
        at = at / part
        st = at.lstat()
        need(not stat.S_ISLNK(st.st_mode), "SYMLINK:" + rel)
        if i < len(parts) - 1:
            need(stat.S_ISDIR(st.st_mode), "NON_DIRECTORY_PARENT:" + rel)
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, "FILE_TYPE_OR_CAP:" + rel)
    with at.open("rb") as f:
        body = f.read(cap + 1)
    need(len(body) == st.st_size and len(body) <= cap, "FILE_READ_LENGTH:" + rel)
    return body


def identity(raw: bytes) -> dict:
    return {"bytes": len(raw), "sha256": sha(raw)}


def add(members: list[dict], name: str, source: str, body: bytes, mode: int) -> None:
    safe = PurePosixPath(name)
    need(not safe.is_absolute() and "\\" not in name and all(x not in ("", ".", "..") for x in name.split("/")), "UNSAFE_ARCHIVE_NAME")
    need(len(body) <= MAX_FILE, "PER_FILE_CAP:" + name)
    need(not any(m["archive_member"] == name for m in members), "DUPLICATE_ARCHIVE_NAME:" + name)
    members.append({"archive_member": name, "source_path": source, **identity(body), "mode": mode & 0o777, "body": body})


def source_mode(rel: str) -> int:
    p = ROOT / rel
    st = p.lstat()
    need(stat.S_ISREG(st.st_mode) and not stat.S_ISLNK(st.st_mode), "SOURCE_NOT_REGULAR:" + rel)
    return stat.S_IMODE(st.st_mode)


def tar_index(raw: bytes, cap_total: int = MAX_RAW) -> tuple[dict, int]:
    indexed, expanded = {}, 0
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tf:
        infos = tf.getmembers()
        need(len(infos) <= 2000, "TAR_MEMBER_COUNT_CAP")
        for info in infos:
            p = PurePosixPath(info.name)
            need(not p.is_absolute() and "\\" not in info.name and all(x not in ("", ".", "..") for x in info.name.split("/")), "UNSAFE_TAR_MEMBER")
            need(info.name not in indexed and info.isfile() and not info.issym() and not info.islnk() and info.size <= MAX_FILE, "TAR_TYPE_NAME_OR_CAP")
            body = tf.extractfile(info).read(info.size + 1)
            need(len(body) == info.size, "TAR_MEMBER_TRUNCATED")
            expanded += len(body)
            need(expanded <= cap_total, "TAR_EXPANDED_CAP")
            indexed[info.name] = {"body": body, "mode": info.mode, **identity(body)}
    return indexed, expanded


def make_archive(members: list[dict]) -> bytes:
    bio = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=bio, mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w") as tf:
            for m in members:
                ti = tarfile.TarInfo(m["archive_member"])
                ti.size, ti.mode = m["bytes"], m["mode"]
                ti.uid = ti.gid = ti.mtime = 0
                ti.uname = ti.gname = ""
                tf.addfile(ti, io.BytesIO(m["body"]))
    raw = bio.getvalue()
    need(len(raw) <= MAX_GZIP, "GZIP_ARCHIVE_CAP")
    return raw


def validate() -> dict:
    freeze_raw, build_raw = read(FREEZE), read(BUILD, 2 * 1024 * 1024)
    build_candidate_raw = read(BUILD_CANDIDATE, 512 * 1024)
    strict_raw = read(STRICT, 512 * 1024)
    source_candidate_raw = read(SOURCE_CANDIDATE, 512 * 1024)
    review_raw = read(SOURCE_REVIEW, 512 * 1024)
    prefreeze_raw = read(PREFREEZE_REVIEW, 512 * 1024)
    preflight_raw = read(PREFLIGHT, 512 * 1024)
    fixture_raw = read(FIXTURE_MANIFEST, 512 * 1024)
    outcome_raw = read(FIXTURE_OUTCOME, 512 * 1024)
    publisher_raw = read(PUBLISHER, 512 * 1024)
    publication_review_raw = read(PUBLICATION_REVIEW, 512 * 1024)
    terminal_raw = read(PUBLICATION_TERMINAL, 512 * 1024)
    publication_result_raw = read(PUBLICATION_RESULT, 512 * 1024)
    base_closure_raw = read(BASE_CLOSURE, 512 * 1024)
    base_archive_rel = str(BASE_ARCHIVE.relative_to(ROOT))
    base_archive_raw = read(base_archive_rel, MAX_GZIP)
    for raw, expected, label in (
        (freeze_raw, FREEZE_SHA, "FREEZE"), (build_raw, BUILD_SHA, "CANONICAL_BUILD"),
        (build_candidate_raw, BUILD_CANDIDATE_SHA, "UNPUBLISHED_BUILD_CANDIDATE"),
        (strict_raw, STRICT_SHA, "STRICT_PROOF"), (source_candidate_raw, SOURCE_CANDIDATE_SHA, "SOURCE_CANDIDATE"),
        (review_raw, SOURCE_REVIEW_SHA, "SOURCE_REVIEW"), (prefreeze_raw, PREFREEZE_REVIEW_SHA, "PREFREEZE_REVIEW"),
        (preflight_raw, PREFLIGHT_SHA, "PREFLIGHT"), (fixture_raw, FIXTURE_SHA, "FIXTURE_MANIFEST"),
        (outcome_raw, FIXTURE_OUTCOME_SHA, "FIXTURE_OUTCOME"), (base_closure_raw, BASE_CLOSURE_SHA, "V18_CLOSURE"),
        (publisher_raw, PUBLISHER_SHA, "PUBLISHER"), (publication_review_raw, PUBLICATION_REVIEW_SHA, "PUBLICATION_REVIEW"),
        (terminal_raw, PUBLICATION_TERMINAL_SHA, "PUBLICATION_TERMINAL"),
        (publication_result_raw, PUBLICATION_RESULT_SHA, "PUBLICATION_RESULT"),
    ):
        need(sha(raw) == expected, label + "_SHA256")
    need(len(terminal_raw) == PUBLICATION_TERMINAL_BYTES and len(publication_result_raw) == PUBLICATION_RESULT_BYTES, "PUBLICATION_RECEIPT_LENGTH")
    need(len(prefreeze_raw) == PREFREEZE_REVIEW_BYTES, "PREFREEZE_REVIEW_LENGTH")
    need(len(freeze_raw) == FREEZE_BYTES and len(base_archive_raw) == BASE_ARCHIVE_BYTES and sha(base_archive_raw) == BASE_ARCHIVE_SHA, "FREEZE_OR_BASE_ARCHIVE_SIZE_HASH")
    need(len(build_raw) == 12278 and sha(build_raw) == BUILD_SHA == BUILD_CANDIDATE_SHA, "PUBLISHED_CANONICAL_BUILD_IDENTITY")
    freeze, strict, candidate, review = map(json.loads, (freeze_raw, strict_raw, source_candidate_raw, review_raw))
    base_closure, fixture, build_candidate = map(json.loads, (base_closure_raw, fixture_raw, build_candidate_raw))
    publication_review, terminal = json.loads(publication_review_raw), json.loads(terminal_raw)
    publication_result = json.loads(publication_result_raw)
    need(freeze.get("status") == "FROZEN" and len(freeze.get("artifacts", [])) == ROW_COUNT, "FREEZE_SHAPE")
    need(strict.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION" and strict.get("campaign_admission") is False and strict.get("deployment_authorized") is False and strict.get("scientific_qualification_reuse") is False, "STRICT_FLAGS")
    need(candidate.get("campaign_admission") is False and candidate.get("deployment_authorized") is False, "SOURCE_CANDIDATE_FLAGS")
    need(review.get("campaign_admission") is False and review.get("deployment_authorized") is False and review.get("scientific_qualification_reuse") is False, "SOURCE_REVIEW_FLAGS")
    need(build_candidate.get("campaign_admission") is False, "BUILD_CANDIDATE_ADMISSION_FLAG")
    need(build_candidate.get("source_freeze_sha256") == FREEZE_SHA, "BUILD_CANDIDATE_FREEZE_BINDING")
    need(publication_review.get("status") == "ROOT_REVIEWED_RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_WITH_V18_PREDECESSOR_CLOSURE" and publication_review.get("campaign_admission") is False and publication_review.get("deployment_authorized") is False, "PUBLICATION_REVIEW_STATUS")
    need(publication_review.get("build_candidate_ref") == {"bytes": len(build_candidate_raw), "path": BUILD_CANDIDATE, "sha256": BUILD_CANDIDATE_SHA} and publication_review.get("publisher_ref") == {"bytes": PUBLISHER_BYTES, "path": PUBLISHER, "sha256": PUBLISHER_SHA}, "PUBLICATION_REVIEW_BINDINGS")
    need(terminal.get("operation") == "runtime99-native-build-rekey-v2" and terminal.get("status") == "SUCCEEDED" and terminal.get("action_id") == "606b6f2b745d41348bb50c94c92f8bd1" and terminal.get("exit_code") == 0, "PUBLICATION_TERMINAL_STATUS")
    terminal_outputs = {x.get("path"): x for x in terminal.get("outputs", []) if isinstance(x, dict)}
    need(terminal_outputs.get(BUILD) == {"bytes": 12278, "path": BUILD, "sha256": BUILD_SHA} and terminal_outputs.get(PUBLICATION_RESULT) == {"bytes": PUBLICATION_RESULT_BYTES, "path": PUBLICATION_RESULT, "sha256": PUBLICATION_RESULT_SHA}, "PUBLICATION_TERMINAL_OUTPUT_BINDINGS")
    need(publication_result.get("status") == "RUNTIME99_CONTROLLER_REKEY_PUBLISHED_NOT_FRESH_NATIVE_BUILD" and publication_result.get("campaign_admission") is False and publication_result.get("deployment_authorized") is False and publication_result.get("generation_index_created") is False and publication_result.get("query_invoked") is False and publication_result.get("reserve_opened") is False, "PUBLICATION_RESULT_STATUS")
    successor_ref = publication_result.get("successor_build_ref", {})
    need(successor_ref.get("sha256") == BUILD_CANDIDATE_SHA and successor_ref.get("bytes") == len(build_candidate_raw) and successor_ref.get("path") == BUILD_CANDIDATE, "PUBLISHED_SUCCESSOR_BINDING")
    need(publication_result.get("source_transition", {}).get("status") == strict.get("status"), "PUBLISHED_STRICT_TRANSITION_BINDING")
    need(fixture.get("schema") == "runtime99-historical-v18-retired-graph-fixture-v1" and fixture.get("status") == "REAL_RETIRED_V18_GRAPH_INPUTS_HASH_PINNED_TEST_FIXTURE" and fixture.get("network_or_reserve_access") is False, "FIXTURE_SCOPE")
    need(fixture.get("member_count") == 57 and len(fixture.get("members", [])) == 57 and fixture.get("logical_bytes") == 46100439, "FIXTURE_COUNTS")
    need(strict.get("binding", {}).get("source_review_ref") == {"path": SOURCE_REVIEW, "bytes": len(review_raw), "sha256": SOURCE_REVIEW_SHA}, "STRICT_REVIEW_BINDING")

    base_members, base_expanded = tar_index(base_archive_raw, 128 * 1024 * 1024)
    base_freeze = base_members.get("controls/evidence/source/freeze.json")
    need(base_freeze is not None and base_freeze["sha256"] == "a4e62859da4a348e8545dea37e828e1d2c9d782ae6d436412480d91dfbb9672c" and base_freeze["bytes"] == FREEZE_BYTES, "V18_EMBEDDED_FREEZE_IDENTITY")
    old_rows = {r.get("path"): {"bytes": r.get("bytes"), "sha256": r.get("sha256")} for r in json.loads(base_freeze["body"]).get("artifacts", [])}
    new_rows = {r.get("path"): {"bytes": r.get("bytes"), "sha256": r.get("sha256")} for r in freeze.get("artifacts", [])}
    need(len(old_rows) == ROW_COUNT and len(new_rows) == ROW_COUNT and set(old_rows) == set(new_rows), "V18_FREEZE_PATHSET")
    actual_changed = sorted(p for p in new_rows if new_rows[p] != old_rows[p])
    need(actual_changed == sorted(CHANGED), "EXACT_THREE_PATH_DELTA")
    for path, ident in CHANGED.items():
        need(new_rows[path] == {"bytes": ident[0], "sha256": ident[1]}, "CURRENT_FREEZE_ROW:" + path)
        body = read(path)
        need(identity(body) == {"bytes": ident[0], "sha256": ident[1]}, "CURRENT_SOURCE_BODY:" + path)
    for path, ident in OLD_CHANGED.items():
        need(old_rows[path] == {"bytes": ident[0], "sha256": ident[1]}, "V18_FREEZE_ROW:" + path)
    need(base_closure.get("status") == "SOURCE_PACKAGE_AND_SIX_SIDECARS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION", "V18_REMOTE_CLOSURE_STATUS")
    source_archive = base_closure.get("source_archive", {})
    nested_audit = source_archive.get("nested_member_audit", {})
    need(source_archive.get("full_get_sha256_verified") is True and source_archive.get("bytes") == BASE_ARCHIVE_BYTES and source_archive.get("sha256") == BASE_ARCHIVE_SHA and source_archive.get("nested_member_count") == 33, "V18_REMOTE_ARCHIVE_BINDING")
    need(nested_audit.get("status") == "ALL_33_NESTED_SOURCE_MEMBERS_VERIFIED" and nested_audit.get("member_count") == 33 and len(nested_audit.get("members", [])) == 33 and all(m.get("verified") is True for m in nested_audit.get("members", [])), "V18_NESTED_MEMBER_AUDIT")
    remote_objects = base_closure.get("objects", [])
    need(len(remote_objects) == 6, "V18_REMOTE_OBJECT_COUNT")
    for obj in remote_objects:
        objpath, objbytes, objsha, get = obj.get("path"), obj.get("bytes"), obj.get("sha256"), obj.get("get", {})
        need(obj.get("status") == "FULL_GET_SHA256_VERIFIED" and isinstance(objpath, str) and type(objbytes) is int and isinstance(objsha, str), "V18_REMOTE_OBJECT_SHAPE")
        need(get.get("http_status") == 200 and get.get("body_bytes") == objbytes and get.get("body_sha256") == objsha and get.get("content_length") == objbytes, "V18_REMOTE_OBJECT_GET_PROOF")
        local_obj = read(objpath, MAX_FILE)
        need(identity(local_obj) == {"bytes": objbytes, "sha256": objsha}, "V18_REMOTE_OBJECT_LOCAL_BODY:" + objpath)

    base_audit_raw = read("Q/runtime99-source-delta-v1/package-v3/local-audit-v3.json", 512 * 1024)
    base_audit = json.loads(base_audit_raw)
    need(base_audit.get("archive_sha256") == BASE_ARCHIVE_SHA and base_audit.get("archive_bytes") == BASE_ARCHIVE_BYTES and base_audit.get("member_count") == len(base_members), "V18_LOCAL_AUDIT_BINDING")
    audited = {m.get("archive_member"): m for m in base_audit.get("members", [])}
    need(set(audited) == set(base_members), "V18_LOCAL_AUDIT_MEMBER_SET")
    for name, item in base_members.items():
        need(audited[name].get("bytes") == item["bytes"] and audited[name].get("sha256") == item["sha256"] and audited[name].get("mode") == item["mode"], "V18_LOCAL_AUDIT_MEMBER:" + name)

    members: list[dict] = []
    for path in sorted(CHANGED):
        body = read(path)
        add(members, "source-delta/" + path, path, body, source_mode(path))
    # Bind the canonical build to the published candidate identity.
    add(members, "controls/evidence/build/manifest.json", BUILD, build_raw, source_mode(BUILD))
    add(members, "controls/published-build-candidate.json", BUILD_CANDIDATE, build_candidate_raw, source_mode(BUILD_CANDIDATE))
    for path, raw, label in (
        (STRICT, strict_raw, "strict-transition-proof.json"), (SOURCE_CANDIDATE, source_candidate_raw, "source-transition-candidate.json"),
        (SOURCE_REVIEW, review_raw, "source-transition-root-review.json"), (PREFREEZE_REVIEW, prefreeze_raw, "prefreeze-review.json"),
        (PREFLIGHT, preflight_raw, "preflight.json"), (FIXTURE_MANIFEST, fixture_raw, "retired-v18-fixture-manifest.json"),
        (FIXTURE_OUTCOME, outcome_raw, "retired-v18-fixture-outcome.json"), (BASE_CLOSURE, base_closure_raw, "v18-composite-remote-closure.json"),
    ):
        add(members, "proofs/" + label, path, raw, source_mode(path))
    for path, raw, label in (
        (PUBLISHER, publisher_raw, "native-build-rekey-publisher-v2.py"),
        (PUBLICATION_REVIEW, publication_review_raw, "native-build-rekey-root-review.json"),
        (PUBLICATION_TERMINAL, terminal_raw, "native-build-rekey-terminal.json"),
        (PUBLICATION_RESULT, publication_result_raw, "native-build-rekey-publication-result.json"),
    ):
        add(members, "proofs/" + label, path, raw, source_mode(path))
    add(members, "proofs/v18-base-source-delta-v3.tar.gz", base_archive_rel, base_archive_raw, source_mode(base_archive_rel))
    for filename, expected_sha, expected_bytes in BASE_FILES:
        path = f"Q/runtime99-source-delta-v1/package-v3/{filename}"
        raw = read(path)
        need(len(raw) == expected_bytes and sha(raw) == expected_sha, "V18_SIDECAR_IDENTITY:" + filename)
        add(members, "proofs/v18-base/" + filename, path, raw, source_mode(path))

    # Add the new complete freeze before proof-reference reconciliation so its
    # strict reference is covered by that exact archive member, without duplication.
    add(members, "controls/evidence/source/freeze.json", FREEZE, freeze_raw, source_mode(FREEZE))

    fixture_ids: dict[str, tuple[int, str]] = {}
    for row in fixture["members"]:
        need(set(("root_path", "source_path", "bytes", "sha256")) <= set(row), "FIXTURE_ROW_SHAPE")
        src = row["source_path"]
        raw = read(src)
        need(len(raw) == row["bytes"] and sha(raw) == row["sha256"], "FIXTURE_BODY_IDENTITY:" + src)
        ident = (row["bytes"], row["sha256"])
        prior = fixture_ids.get(row["sha256"])
        need(prior is None or prior == ident, "FIXTURE_SHA_COLLISION")
        if prior is None:
            fixture_ids[row["sha256"]] = ident
            add(members, "fixtures/retired-v18-graph-fixture-v4/" + row["sha256"], src, raw, source_mode(src))
    fixture_physical_bytes = sum(m["bytes"] for m in members if m["archive_member"].startswith("fixtures/"))
    need(len(fixture["members"]) == 57 and len(fixture_ids) == 53 and fixture.get("logical_bytes") == 46100439 and fixture_physical_bytes <= fixture.get("logical_bytes"), "ALL_UNIQUE_FIXTURE_BODIES")

    # Every strict reference must be locally represented, inherited from the fully read V18 archive,
    # or present among the complete immutable fixture bodies. Include otherwise-uncovered bodies.
    known = {(m["bytes"], m["sha256"]) for m in members}
    inherited = {(m["bytes"], m["sha256"]) for m in base_members.values()}
    fixture_identity = {(m["bytes"], m["sha256"]) for m in members if m["archive_member"].startswith("fixtures/")}
    refs = strict.get("binding", {}).get("proof_refs", [])
    need(isinstance(refs, list) and len(refs) == 35, "STRICT_PROOF_REF_COUNT")
    inherited_refs, direct_refs = [], []
    for ref in refs:
        need(isinstance(ref, dict) and set(("path", "bytes", "sha256")) <= set(ref), "STRICT_REF_SHAPE")
        ident = (ref["bytes"], ref["sha256"])
        if ident in known or ident in inherited or ident in fixture_identity:
            inherited_refs.append(ref)
            continue
        body = read(ref["path"])
        need(identity(body) == {"bytes": ref["bytes"], "sha256": ref["sha256"]}, "STRICT_REF_BODY:" + ref["path"])
        add(members, "proofs/strict-refs/" + ref["path"], ref["path"], body, source_mode(ref["path"]))
        known.add(ident)
        direct_refs.append(ref)

    inventory = {
        "schema": "runtime99-source-delta-v4-source-inventory",
        "campaign_id": "lambda-granular-v3-runtime99-controller-allowlist-v21",
        "source_freeze": {"path": FREEZE, **identity(freeze_raw), "rows": ROW_COUNT},
        "v18_parent_freeze_sha256": "a4e62859da4a348e8545dea37e828e1d2c9d782ae6d436412480d91dfbb9672c",
        "exact_changed_paths": sorted(CHANGED),
        "fixture_manifest_sha256": FIXTURE_SHA,
        "fixture_member_count": 57,
        "fixture_unique_body_count": len(fixture_ids),
        "fixture_physical_unique_bytes": fixture_physical_bytes,
        "fixture_logical_bytes": 46100439,
    }
    inventory_raw = (json.dumps(inventory, sort_keys=True, indent=2) + "\n").encode()
    control = {
        "schema": "runtime99-source-delta-control-v4-candidate",
        "status": "LOCAL_DELTA_INPUTS_VALIDATED_UNPUBLISHED_PENDING_ROOT_REVIEW",
        "campaign_id": inventory["campaign_id"], "schema_version": 4,
        "canonical_freeze": {"path": FREEZE, **identity(freeze_raw), "rows": ROW_COUNT},
        "canonical_build_manifest": {"path": BUILD, **identity(build_raw)},
        "published_build_ref": {"path": BUILD, **identity(build_raw), "publication_candidate_path": BUILD_CANDIDATE},
        "strict_transition_proof": {"path": STRICT, **identity(strict_raw)},
        "source_candidate": {"path": SOURCE_CANDIDATE, **identity(source_candidate_raw)},
        "source_review": {"path": SOURCE_REVIEW, **identity(review_raw)},
        "preflight": {"path": PREFLIGHT, **identity(preflight_raw)},
        "publication_terminal": {"path": PUBLICATION_TERMINAL, **identity(terminal_raw)},
        "publication_result": {"path": PUBLICATION_RESULT, **identity(publication_result_raw)},
        "v18_remote_closure": {"path": BASE_CLOSURE, **identity(base_closure_raw), "full_get_verified": True},
        "strict_proof_ref_count": len(refs), "strict_refs_covered_by_base_fixture_or_members": len(inherited_refs),
        "strict_refs_added_as_bodies": len(direct_refs), "strict_refs_added": direct_refs,
        "exact_changed_paths": sorted(CHANGED), "historical_fixture_members": 57,
        "historical_fixture_unique_bodies": len(fixture_ids), "historical_fixture_physical_unique_bytes": fixture_physical_bytes,
        "campaign_admission": False, "deployment_authorized": False,
        "scientific_qualification_reuse": False, "full_qualification_claim": False,
        "build_candidate_published": True, "fresh_native_build_performed": False, "lambda_invoked": False,
        "network_or_reserve_access": False,
    }
    control_raw = (json.dumps(control, sort_keys=True, indent=2) + "\n").encode()
    add(members, "controls/source-path-inventory-v4.json", "<generated-inventory>", inventory_raw, 0o644)
    add(members, "controls/runtime99-source-delta-control-v4.json", "<generated-control>", control_raw, 0o644)
    raw_total = sum(m["bytes"] for m in members)
    need(raw_total <= MAX_RAW and all(m["bytes"] <= MAX_FILE for m in members), "PACKAGE_RAW_CAP")
    archive = make_archive(members)
    index, expanded = tar_index(archive, MAX_RAW)
    expected = {m["archive_member"]: m for m in members}
    need(set(index) == set(expected) and len(index) == len(members), "ARCHIVE_MEMBER_SET")
    audit = []
    for name, actual in index.items():
        row = expected[name]
        need(actual["bytes"] == row["bytes"] and actual["sha256"] == row["sha256"] and actual["mode"] == row["mode"], "ARCHIVE_MEMBER_IDENTITY_OR_MODE:" + name)
        audit.append({k: row[k] for k in ("archive_member", "source_path", "bytes", "sha256", "mode")})
    return {"members": members, "archive": archive, "control": control, "inventory": inventory,
            "audit": audit, "raw_total": raw_total, "expanded": expanded,
            "strict_refs": len(refs), "covered_refs": len(inherited_refs), "direct_refs": len(direct_refs),
            "changed_paths": actual_changed, "fixture_unique_count": len(fixture_ids), "fixture_physical_bytes": fixture_physical_bytes}


def prepare(v: dict) -> dict:
    need(not OUT.exists() and not OUT.is_symlink(), "OUTPUT_ALREADY_EXISTS")
    OUT.mkdir(parents=True, exist_ok=False)
    archive_path = OUT / "runtime99-source-delta-v4-candidate.tar.gz"
    with archive_path.open("xb") as f:
        f.write(v["archive"])
        f.flush()
        os.fsync(f.fileno())
    ar = archive_path.read_bytes()
    need(sha(ar) == sha(v["archive"]) and len(ar) <= MAX_GZIP, "WRITTEN_ARCHIVE_HASH")
    audit = {"schema": "runtime99-source-delta-v4-candidate-local-audit", "status": "ALL_ARCHIVE_MEMBERS_HASHED_AND_MODE_VERIFIED", "archive": {"path": archive_path.name, **identity(ar)}, "member_count": len(v["audit"]), "raw_bytes": v["raw_total"], "members": v["audit"]}
    audit_raw = (json.dumps(audit, sort_keys=True, indent=2) + "\n").encode()
    manifest = {"schema": "runtime99-source-delta-v4-candidate-manifest", "status": "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION", "campaign_id": v["control"]["campaign_id"], "schema_version": 4, "control": v["control"], "inventory": v["inventory"], "archive": {"path": archive_path.name, **identity(ar)}, "local_audit_sha256": sha(audit_raw), "member_count": len(v["audit"]), "raw_bytes": v["raw_total"], "campaign_admission": False, "deployment_authorized": False, "full_qualification_claim": False}
    manifest_raw = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode()
    descriptor = {"schema": "runtime99-source-delta-v4-candidate-descriptor", "status": "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION", "campaign_id": manifest["campaign_id"], "schema_version": 4, "archive": manifest["archive"], "manifest": {"path": "manifest-v4-candidate.json", **identity(manifest_raw)}, "local_audit": {"path": "local-audit-v4-candidate.json", **identity(audit_raw)}, "campaign_admission": False, "deployment_authorized": False, "full_qualification_claim": False}
    for filename, body in (("manifest-v4-candidate.json", manifest_raw), ("local-audit-v4-candidate.json", audit_raw), ("descriptor-v4-candidate.json", (json.dumps(descriptor, sort_keys=True, indent=2) + "\n").encode())):
        with (OUT / filename).open("xb") as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
    return {"status": audit["status"], "output": str(OUT), **identity(ar), "member_count": len(v["audit"]), "raw_bytes": v["raw_total"]}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--check-only", action="store_true", help="validate and audit an in-memory archive; write no files")
    group.add_argument("--prepare", action="store_true", help="write a local candidate package after all pinned checks pass")
    args = ap.parse_args()
    if not args.check_only and not args.prepare:
        print("REFUSED: specify --check-only or --prepare; no files written")
        return 2
    result = validate()
    if args.check_only:
        print(json.dumps({"status": "IN_MEMORY_ARCHIVE_AUDIT_PASSED_NO_FILES_WRITTEN", "campaign_id": result["control"]["campaign_id"], "schema_version": 4, "changed_paths": result["changed_paths"], "strict_proof_refs": result["strict_refs"], "refs_covered_by_base_fixture_or_members": result["covered_refs"], "refs_added_as_bodies": result["direct_refs"], "fixture_logical_rows": 57, "fixture_unique_bodies": result["fixture_unique_count"], "fixture_physical_unique_bytes": result["fixture_physical_bytes"], "raw_member_bytes": result["raw_total"], "archive_bytes": len(result["archive"]), "archive_sha256": sha(result["archive"]), "member_count": len(result["audit"]), "campaign_admission": False, "deployment_authorized": False, "build_candidate_published": True, "files_written": False}, sort_keys=True))
        return 0
    print(json.dumps(prepare(result), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
