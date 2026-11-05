"""Preflight-only gate for future Phase B helper qualification; performs no execution."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import stat

HERE = Path(__file__).resolve().parent
CANDIDATE = HERE / "candidate.json"
ROOT_REVIEW = HERE / "root-input-review-v3.json"
MAX_JSON = 1024 * 1024
HISTORICAL_HELPER_SHA256 = "8fbd1ad2b3e62b2ce728d6b416e423027529eacc7b89f10786154b59305bd1e9"
EXPECTED_LAUNCHER_SHA256 = "171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b"
EXPECTED_IMAGE_SHA256 = "36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091"
EXPECTED_OVERLAY_SHA256 = "44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04"
SUPERSEDED_CANDIDATE_SHA256 = "410a43b12ece6c8127ac44105e8fcaec53afe53307df1755e42d5506db4e5a7d"


class Refusal(RuntimeError):
    pass


def _sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _json_file(path: Path, limit: int = MAX_JSON) -> tuple[dict, bytes]:
    if path.is_symlink() or not path.is_file():
        raise Refusal(f"INPUT_NOT_REGULAR:{path.name}")
    size = path.stat().st_size
    if not 0 < size <= limit:
        raise Refusal(f"INPUT_JSON_SIZE:{path.name}")
    raw = path.read_bytes()
    if len(raw) != size:
        raise Refusal(f"INPUT_CHANGED_WHILE_READ:{path.name}")
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise Refusal(f"INPUT_JSON_INVALID:{path.name}") from error
    if not isinstance(value, dict):
        raise Refusal(f"INPUT_JSON_OBJECT_REQUIRED:{path.name}")
    return value, raw


def _safe_regular(root: Path, rel: str) -> Path:
    if not isinstance(rel, str) or not rel or Path(rel).is_absolute():
        raise Refusal("ARTIFACT_PATH_NOT_RELATIVE")
    parts = Path(rel).parts
    if any(part in ("", ".", "..") or part.lower() in ("reserve", "sealed-reserve")
           for part in parts):
        raise Refusal("ARTIFACT_PATH_COMPONENT_REJECTED")
    cursor = root
    for part in parts:
        cursor = cursor / part
        try:
            info = cursor.lstat()
        except FileNotFoundError as error:
            raise Refusal(f"ARTIFACT_MISSING:{rel}") from error
        if stat.S_ISLNK(info.st_mode):
            raise Refusal(f"ARTIFACT_SYMLINK:{rel}")
    if not stat.S_ISREG(cursor.stat().st_mode):
        raise Refusal(f"ARTIFACT_NOT_REGULAR:{rel}")
    try:
        cursor.resolve(strict=True).relative_to(root.resolve(strict=True))
    except ValueError as error:
        raise Refusal(f"ARTIFACT_OUTSIDE_ROOT:{rel}") from error
    return cursor


def _check_ref(root: Path, ref: object, name: str, *, elf: bool = False) -> dict:
    if not isinstance(ref, dict):
        raise Refusal(f"REVIEW_REF_MISSING:{name}")
    path = _safe_regular(root, ref.get("path"))
    expected = ref.get("sha256")
    if not isinstance(expected, str) or len(expected) != 64:
        raise Refusal(f"REVIEW_SHA_MISSING:{name}")
    actual = _sha_file(path)
    if actual != expected:
        raise Refusal(f"REVIEW_SHA_MISMATCH:{name}")
    info = path.stat()
    size = info.st_size
    actual_mode = stat.S_IMODE(info.st_mode)
    if type(ref.get("bytes")) is not int or ref["bytes"] != size:
        raise Refusal(f"REVIEW_BYTES_MISMATCH:{name}")
    if elf:
        declared_mode = ref.get("mode")
        if type(declared_mode) is not int or declared_mode != actual_mode:
            raise Refusal(f"REVIEW_MODE_MISMATCH:{name}")
        if not actual_mode & stat.S_IXOTH:
            raise Refusal(f"REVIEW_EXECUTABLE_MODE_REQUIRED:{name}")
        with path.open("rb") as stream:
            header = stream.read(64)
        if (len(header) != 64 or header[:4] != b"\x7fELF"
                or header[4] != 2 or header[5] != 1 or header[6] != 1):
            raise Refusal(f"REVIEW_ELF64_LITTLE_ENDIAN_REQUIRED:{name}")
        machine = int.from_bytes(header[18:20], "little")
        if machine != 62:
            raise Refusal(f"REVIEW_ELF_X86_64_REQUIRED:{name}")
    return {"path": ref["path"], "bytes": size, "mode": actual_mode, "sha256": actual}


def validate_reviewed_inputs(root: Path = HERE, candidate_path: Path = CANDIDATE,
                             review_path: Path = ROOT_REVIEW) -> dict:
    root = Path(root).resolve(strict=True)
    def bounded_input(value: Path, name: str) -> Path:
        path = Path(value)
        if not path.is_absolute():
            path = Path.cwd() / path
        parent = path.parent.resolve(strict=True)
        try:
            rel_parent = parent.relative_to(root)
        except ValueError as error:
            raise Refusal(f"INPUT_OUTSIDE_ROOT:{name}") from error
        rel = rel_parent / path.name
        return _safe_regular(root, rel.as_posix())
    candidate_file = bounded_input(Path(candidate_path), "candidate")
    review_file = bounded_input(Path(review_path), "root_review")
    candidate_doc, candidate_raw = _json_file(candidate_file)
    review_doc, _ = _json_file(review_file)
    if candidate_doc.get("schema") != "phase-b-whole-helper-qualification-candidate-v3":
        raise Refusal("CANDIDATE_SCHEMA")
    if candidate_doc.get("status") != "DRAFT_V3_WAITING_FOR_ROOT_REVIEWED_INPUT_AND_EXECUTION":
        raise Refusal("CANDIDATE_STATUS")
    if candidate_doc.get("supersedes_candidate_sha256") != SUPERSEDED_CANDIDATE_SHA256:
        raise Refusal("CANDIDATE_SUPERSESSION_BINDING")
    if candidate_doc.get("binary_mode_policy") != "DECLARED_MODE_AND_OTHER_EXECUTE_FOR_UID_65534":
        raise Refusal("CANDIDATE_BINARY_MODE_POLICY")
    if candidate_doc.get("execution_allowed") is not False:
        raise Refusal("CANDIDATE_MUST_REMAIN_DRAFT")
    if candidate_doc.get("historical_helper_sha256_excluded") != HISTORICAL_HELPER_SHA256:
        raise Refusal("CANDIDATE_HISTORICAL_HELPER_EXCLUSION")
    if candidate_doc.get("launcher_sha256") != EXPECTED_LAUNCHER_SHA256:
        raise Refusal("CANDIDATE_LAUNCHER_PIN")
    if candidate_doc.get("al2023_image_archive_sha256") != EXPECTED_IMAGE_SHA256:
        raise Refusal("CANDIDATE_IMAGE_PIN")
    if candidate_doc.get("python_overlay_manifest_sha256") != EXPECTED_OVERLAY_SHA256:
        raise Refusal("CANDIDATE_OVERLAY_PIN")
    if (candidate_doc.get("healthy_capture_rounds") != 2
            or candidate_doc.get("healthy_event_count_per_round") != 50_000
            or candidate_doc.get("launcher_rlimit_as_bytes") != 40 * 1024 * 1024
            or candidate_doc.get("helper_arena_bytes") != 10 * 1024 * 1024
            or candidate_doc.get("helper_chunk_bytes") != 4 * 1024 * 1024
            or candidate_doc.get("worker_ring_slots") != 4096
            or candidate_doc.get("worker_record_bytes") != 176
            or candidate_doc.get("producer_wait_ms") != 100):
        raise Refusal("CANDIDATE_RESOURCE_OR_PROTOCOL_CONTRACT")
    if review_doc.get("schema") != "phase-b-root-reviewed-input-set-v3":
        raise Refusal("ROOT_REVIEW_SCHEMA")
    if review_doc.get("status") != "ROOT_REVIEWED_PHASE_B_INPUT_SET_V3":
        raise Refusal("ROOT_REVIEW_STATUS")
    if review_doc.get("execution_allowed") is not True:
        raise Refusal("ROOT_REVIEW_EXECUTION_FLAG")
    if review_doc.get("scope") != "LOCAL_PROTOCOL_ONLY_NO_QUERY_NO_CLOUD":
        raise Refusal("ROOT_REVIEW_SCOPE")
    if review_doc.get("candidate_sha256") != hashlib.sha256(candidate_raw).hexdigest():
        raise Refusal("ROOT_REVIEW_CANDIDATE_BINDING")
    source_manifest = _check_ref(root, review_doc.get("source_manifest"), "source_manifest")
    if source_manifest["sha256"] != candidate_doc.get("source_manifest_sha256"):
        raise Refusal("CANDIDATE_SOURCE_MANIFEST_BINDING")
    manifest_path = _safe_regular(root, source_manifest["path"])
    source_doc, _ = _json_file(manifest_path, 4 * 1024 * 1024)
    if (source_doc.get("schema") != "phase-b-source-snapshot-manifest-v3"
            or source_doc.get("status") != "SOURCE_SNAPSHOT_HASHES_VERIFIED_V3"):
        raise Refusal("SOURCE_MANIFEST_STATUS")
    rows = source_doc.get("files")
    if type(rows) is not list or not rows or len(rows) > 128:
        raise Refusal("SOURCE_MANIFEST_ROWS")
    seen_paths = set()
    for row in rows:
        if not isinstance(row, dict) or row.get("path") in seen_paths:
            raise Refusal("SOURCE_MANIFEST_ROW")
        seen_paths.add(row.get("path"))
        source_path = _safe_regular(root, row.get("path"))
        if (type(row.get("bytes")) is not int or row["bytes"] != source_path.stat().st_size
                or not isinstance(row.get("sha256"), str)
                or _sha_file(source_path) != row["sha256"]):
            raise Refusal("SOURCE_MANIFEST_FILE_MISMATCH")
    source_generation = _check_ref(root, review_doc.get("source_generation"), "source_generation")
    build_manifest = _check_ref(root, review_doc.get("build_manifest"), "build_manifest")
    helper = _check_ref(root, review_doc.get("new_helper"), "new_helper", elf=True)
    if helper["sha256"] == HISTORICAL_HELPER_SHA256:
        raise Refusal("HISTORICAL_HELPER_CANNOT_QUALIFY_NEW_GENERATION")
    launcher = _check_ref(root, review_doc.get("launcher"), "launcher", elf=True)
    identity = review_doc.get("launcher_identity")
    if not isinstance(identity, dict):
        raise Refusal("LAUNCHER_IDENTITY_REVIEW_REQUIRED")
    mode = identity.get("mode")
    if mode == "EXACT_BASELINE":
        if identity.get("baseline_sha256") != EXPECTED_LAUNCHER_SHA256:
            raise Refusal("LAUNCHER_BASELINE_IDENTITY")
        if launcher["sha256"] != EXPECTED_LAUNCHER_SHA256:
            raise Refusal("LAUNCHER_IDENTITY_MISMATCH")
    elif mode == "ROOT_REVIEWED_SOURCE_IDENTICAL_REBUILD":
        if identity.get("baseline_sha256") != EXPECTED_LAUNCHER_SHA256:
            raise Refusal("LAUNCHER_BASELINE_IDENTITY")
        attestation = _check_ref(root, identity.get("build_attestation"),
                                 "launcher_build_attestation")
        attestation_doc, _ = _json_file(_safe_regular(root, attestation["path"]), 128 * 1024)
        if (attestation_doc.get("schema") != "phase-b-source-identical-launcher-build-v1"
                or attestation_doc.get("status") != "ROOT_REVIEWED_SOURCE_IDENTICAL_LAUNCHER_BUILD"
                or attestation_doc.get("launcher_sha256") != launcher["sha256"]
                or attestation_doc.get("source_generation_sha256") != source_generation["sha256"]
                or attestation_doc.get("build_manifest_sha256") != build_manifest["sha256"]):
            raise Refusal("LAUNCHER_REBUILD_ATTESTATION_BINDING")
        source_path = attestation_doc.get("launcher_source_path")
        source_sha = attestation_doc.get("launcher_source_sha256")
        if source_path != "src/bin/telemetry_limit_launcher.c":
            raise Refusal("LAUNCHER_SOURCE_PATH_NOT_CANONICAL")
        if not isinstance(source_path, str) or not isinstance(source_sha, str):
            raise Refusal("LAUNCHER_SOURCE_IDENTICAL_PROOF")
        source_file = _safe_regular(root, source_path)
        if (_sha_file(source_file) != source_sha
                or not isinstance(attestation_doc.get("build_receipt_sha256"), str)
                or len(attestation_doc["build_receipt_sha256"]) != 64):
            raise Refusal("LAUNCHER_SOURCE_IDENTICAL_PROOF")
    else:
        raise Refusal("LAUNCHER_IDENTITY_MODE")
    probe_source = _check_ref(root, review_doc.get("synthetic_probe_source"), "synthetic_probe_source")
    if probe_source["sha256"] != candidate_doc.get("synthetic_probe_source_sha256"):
        raise Refusal("SYNTHETIC_PROBE_SOURCE_BINDING")
    probe_elf = _check_ref(root, review_doc.get("synthetic_probe_elf"), "synthetic_probe_elf", elf=True)
    image = _check_ref(root, review_doc.get("al2023_image_archive"), "al2023_image_archive")
    if image["sha256"] != EXPECTED_IMAGE_SHA256:
        raise Refusal("AL2023_IMAGE_BINDING")
    overlay = _check_ref(root, review_doc.get("python_overlay_manifest"), "python_overlay_manifest")
    if overlay["sha256"] != EXPECTED_OVERLAY_SHA256:
        raise Refusal("PYTHON_OVERLAY_BINDING")
    fixture = _check_ref(root, review_doc.get("fixture_source"), "fixture_source")
    if fixture["sha256"] != candidate_doc.get("fixture_source_sha256"):
        raise Refusal("FIXTURE_SOURCE_BINDING")
    fields = {
        "source_generation_sha256": source_generation["sha256"],
        "build_manifest_sha256": build_manifest["sha256"],
        "new_helper_sha256": helper["sha256"],
        "new_helper_mode": helper["mode"],
        "synthetic_probe_elf_sha256": probe_elf["sha256"],
        "synthetic_probe_elf_mode": probe_elf["mode"],
        "launcher_sha256": launcher["sha256"],
        "launcher_mode": launcher["mode"],
        "launcher_identity_mode": mode,
    }
    for field, expected in fields.items():
        if review_doc.get(field) != expected:
            raise Refusal(f"ROOT_REVIEW_FIELD_MISMATCH:{field}")
    return {
        "status": "PHASE_B_REVIEWED_INPUTS_VALIDATED_PREFLIGHT_ONLY",
        "execution_performed": False,
        "query_performed": False,
        "cloud_calls_performed": False,
        "source_generation": source_generation,
        "build_manifest": build_manifest,
        "new_helper": helper,
        "launcher": launcher,
        "launcher_identity_mode": mode,
        "synthetic_probe_source": probe_source,
        "synthetic_probe_elf": probe_elf,
        "source_manifest": source_manifest,
        "fixture_source": fixture,
        "al2023_image_archive": image,
        "python_overlay_manifest": overlay,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--candidate", type=Path, default=CANDIDATE)
    parser.add_argument("--review", type=Path, default=ROOT_REVIEW)
    args = parser.parse_args(argv)
    try:
        result = validate_reviewed_inputs(args.repo_root, args.candidate, args.review)
    except (OSError, Refusal) as error:
        print(json.dumps({"status": "REFUSED", "reason": str(error)}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
