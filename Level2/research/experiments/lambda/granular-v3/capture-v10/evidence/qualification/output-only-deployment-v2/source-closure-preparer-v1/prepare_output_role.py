"""Build a source-only output-role candidate closure after archive review.

Default invocation is read-only preflight. It does not contact AWS or mutate
the active source tree. ``--finalize`` requires an archived catalog and its
root review receipt and writes only to a new, caller-selected staging folder.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
CAPTURE = HERE.parents[3]
REPO = CAPTURE.parent
ROLE = CAPTURE / "evidence/qualification/output-only-deployment-v2/sources/candidate"
RUNTIME = CAPTURE / "evidence/qualification/output-fixture-runtime-v2/sources/candidate"
PUBLISHER = CAPTURE / "evidence/qualification/fixture-archive-publisher-v2/publish_fixtures.py"
FIXTURE_MANIFEST = CAPTURE / "evidence/qualification/output-fixture-preparation-v1/actual-fixtures-r3/manifest.json"
BUILD_RECIPE = CAPTURE / "evidence/qualification/output-only-deployment-v2/build-recipes.json"
MAIN_CONFIG = REPO / "config/campaign.json"
MAIN_CONFIG_SHA = "68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da"
FIXTURE_MANIFEST_SHA = "f1794dfab98c34c5b246f3119e79d0b4636d544fad4d26238d4926d8d9903ea7"
PUBLISHER_SHA = "d1eb7f7d717d34be33d84b010004e9fea4d99035bb61922aedbc444cfe4f9069"
RUNTIME_NATIVE = {
    "src/auxiliary.rs": "95e1ecf5a3c50344f7ce639fe7f0b9705c43e364ec2761a496ea69c106860b46",
    "src/bin/bootstrap.rs": "123b3c3a16b11c07fe9d4d4d8e925a32d0c95c1f9af5af79d1762c87532c625c",
    "src/s3.rs": "8651013d7155c18829f7b1e372a5e7085df35a7d87d9b341900e1bc2d6c25435",
    "src/lib.rs": "0b6a67198c81e58f0422f5647f4ce1734fbbfbe8fa0368c1dfbce7eec0489050",
}
ROLE_PYTHON = (
    "python/auxiliary_schema.py", "python/controller.py", "python/qualification.py",
    "python/campaign.py", "python/deployment_generation.py", "python/worker_roles.py",
    "python/output_fixture_contract.py",
)
ROLE_CONFIG = (
    "config/campaign.json", "config/workloads.json", "config/dataset-manifest.json",
    "config/auxiliary-preinvoke-catalog.json",
)
PATCH_DIRS = (
    "vendor/datafusion-50.3.0", "vendor/datafusion-optimizer-50.3.0",
    "vendor/datafusion-physical-plan-50.3.0", "vendor/datafusion-datasource-parquet-50.3.0",
    "vendor/parquet-56.2.1",
)
EXCLUDED_PARTS = {"target", ".git", "__pycache__", ".pytest_cache"}


class Refusal(ValueError):
    pass


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    return sha_bytes(path.read_bytes())


def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode()


def safe_file(path: Path) -> Path:
    """Resolve a path only after rejecting every symlink component."""
    absolute = path.absolute()
    cursor = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise Refusal(f"SYMLINK_NOT_ALLOWED:{path}")
    if not absolute.is_file():
        raise Refusal(f"FILE_REQUIRED:{path}")
    return absolute


def candidate_path(tree: Path, rel: str) -> Path:
    return safe_file(tree / rel)


def source_overrides() -> dict[str, Path]:
    result: dict[str, Path] = {}
    for rel in ROLE_PYTHON:
        result[rel] = candidate_path(ROLE, rel)
    for rel in ROLE_CONFIG:
        result[rel] = candidate_path(ROLE, rel)
    # Runtime-v2 is the source of truth for the new native path. The role-v2
    # staged native files can be older; never copy those over these pins.
    for rel, expected in RUNTIME_NATIVE.items():
        path = candidate_path(RUNTIME, rel)
        if sha_file(path) != expected:
            raise Refusal(f"RUNTIME_NATIVE_PIN_MISMATCH:{rel}")
        result[rel] = path
    for path in sorted((ROLE / "testdata/output-fixture").rglob("*")):
        if path.is_file():
            rel = path.relative_to(ROLE).as_posix()
            result[rel] = safe_file(path)
    return result


def walk_sources() -> dict[str, Path]:
    """Select actual build inputs; vendor patch trees are recursively pinned."""
    files: dict[str, Path] = {}
    for rel in ("Cargo.toml", "Cargo.lock"):
        files[rel] = safe_file(REPO / rel)
    for top in (REPO / "src", REPO / "crates/granular-trace"):
        for path in sorted(top.rglob("*")):
            if path.is_file() and not (set(path.parts) & EXCLUDED_PARTS):
                rel = path.relative_to(REPO).as_posix()
                files[rel] = safe_file(path)
    for rel in PATCH_DIRS:
        root = safe_file_dir(REPO / rel)
        for path in sorted(root.rglob("*")):
            if path.is_file() and not (set(path.parts) & EXCLUDED_PARTS):
                files[path.relative_to(REPO).as_posix()] = safe_file(path)
    for path in sorted((REPO / "python").rglob("*.py")):
        if not (set(path.parts) & EXCLUDED_PARTS):
            files[path.relative_to(REPO).as_posix()] = safe_file(path)
    for path in sorted((REPO / "config").glob("*.json")):
        files[path.relative_to(REPO).as_posix()] = safe_file(path)
    for rel, path in source_overrides().items():
        files[rel] = path
    return files


def safe_file_dir(path: Path) -> Path:
    absolute = path.absolute()
    cursor = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise Refusal(f"SYMLINK_NOT_ALLOWED:{path}")
    if not absolute.is_dir():
        raise Refusal(f"DIRECTORY_REQUIRED:{path}")
    return absolute


def validate_archive(catalog_path: Path, review_path: Path) -> tuple[dict, dict]:
    catalog_path = safe_file(catalog_path)
    review_path = safe_file(review_path)
    catalog_raw, review_raw = catalog_path.read_bytes(), review_path.read_bytes()
    catalog, review = json.loads(catalog_raw), json.loads(review_raw)
    need(catalog.get("status") == "ARCHIVED_FULL_OBJECT_GET_VERIFIED", "CATALOG_NOT_FULL_GET_VERIFIED")
    need(catalog.get("manifest_sha256") == FIXTURE_MANIFEST_SHA, "FIXTURE_MANIFEST_PIN_MISMATCH")
    need(review.get("status") == "ROOT_REVIEWED_FIXTURE_CATALOG", "CATALOG_REVIEW_REQUIRED")
    need(review.get("catalog_sha256") == sha_bytes(catalog_raw), "REVIEW_CATALOG_HASH_MISMATCH")
    need(review.get("publisher_sha256") == PUBLISHER_SHA, "REVIEW_PUBLISHER_PIN_MISMATCH")
    need(sha_file(PUBLISHER) == PUBLISHER_SHA, "PUBLISHER_SOURCE_CHANGED")
    need(sha_file(FIXTURE_MANIFEST) == FIXTURE_MANIFEST_SHA, "FIXTURE_SOURCE_MANIFEST_CHANGED")
    need(sha_file(MAIN_CONFIG) == MAIN_CONFIG_SHA, "MAIN_CAMPAIGN_CONFIG_CHANGED")
    entries = catalog.get("fixtures")
    expected = {"W1000", "W10000", "W100000"}
    need(isinstance(entries, list) and len(entries) == 3, "FIXTURE_SET_SIZE")
    need({x.get("identity") for x in entries} == expected, "FIXTURE_IDENTITIES")
    for entry in entries:
        need(entry.get("manifest_sha256", catalog["manifest_sha256"]) == catalog["manifest_sha256"], "ENTRY_MANIFEST_MISMATCH")
        need(entry.get("bucket") and entry.get("key") and entry.get("etag"), "ARCHIVE_IDENTITY_MISSING")
        mode, state, version = entry.get("storage_identity_mode"), entry.get("version_state"), entry.get("version_id")
        need((mode, state) in (("VERSION_PINNED", "VERSIONED"), ("UNVERSIONED_CONTENT_ADDRESSED", "UNVERSIONED"), ("UNVERSIONED_CONTENT_ADDRESSED", "NULL_VERSION")), "ARCHIVE_MODE_INVALID")
        need((state == "VERSIONED" and isinstance(version, str) and version not in ("", "null")) or (state == "UNVERSIONED" and version is None) or (state == "NULL_VERSION" and version == "null"), "ARCHIVE_VERSION_STATE_MISMATCH")
        receipt_path = safe_file(CAPTURE / entry["archive_receipt_path"])
        need(sha_file(receipt_path) == entry.get("archive_receipt_sha256"), "ARCHIVE_RECEIPT_HASH_MISMATCH")
        receipt = json.loads(receipt_path.read_bytes())
        for key in ("status", "bucket", "key", "bytes", "sha256", "version_id", "etag", "version_state", "storage_identity_mode"):
            expected_value = "FULL_OBJECT_GET_SHA256_MATCH" if key == "status" else entry.get("artifact_bytes") if key == "bytes" else entry.get("artifact_sha256") if key == "sha256" else entry.get(key)
            need(receipt.get(key) == expected_value, f"RECEIPT_MISMATCH:{key}")
        need(receipt.get("http_status") == 200 and receipt.get("complete_get") is True and receipt.get("publication_precondition") == "IfNoneMatch:*", "RECEIPT_GET_PROOF_MISSING")
    return catalog, review


def need(value: bool, message: str) -> None:
    if not value:
        raise Refusal(message)


def preflight() -> dict:
    need(sha_file(PUBLISHER) == PUBLISHER_SHA, "PUBLISHER_SOURCE_CHANGED")
    need(sha_file(FIXTURE_MANIFEST) == FIXTURE_MANIFEST_SHA, "FIXTURE_SOURCE_MANIFEST_CHANGED")
    need(sha_file(MAIN_CONFIG) == MAIN_CONFIG_SHA, "MAIN_CAMPAIGN_CONFIG_CHANGED")
    recipe = json.loads(safe_file(BUILD_RECIPE).read_bytes())
    need(recipe.get("status") == "REFERENCE_RECIPE_NOT_OUTPUT_BUILD_RECEIPT", "BUILD_RECIPE_STATUS_CHANGED")
    files = walk_sources()
    rows = [{"path": rel, "bytes": path.stat().st_size, "sha256": sha_file(path)} for rel, path in sorted(files.items())]
    catalog = json.loads(safe_file(ROLE / "config/output-fixture-catalog.json").read_bytes())
    return {"status": "PREFLIGHT_BLOCKED_ARCHIVE_NOT_VERIFIED" if catalog.get("status") != "ARCHIVED_FULL_OBJECT_GET_VERIFIED" else "PREFLIGHT_READY_FOR_REVIEWED_CATALOG", "source_file_count": len(rows), "source_files_sha256": sha_bytes(canonical(rows)), "main_campaign_config_sha256": MAIN_CONFIG_SHA, "runtime_native_source_pins": RUNTIME_NATIVE, "catalog_status": catalog.get("status"), "source_files": rows, "writes_performed": 0, "aws_calls": 0}


def finalize(destination: Path, catalog_path: Path, review_path: Path) -> dict:
    catalog, review = validate_archive(catalog_path, review_path)
    need(not destination.exists(), "DESTINATION_ALREADY_EXISTS")
    files = walk_sources()
    # Replace the staged catalog with the exact reviewed archived catalog.
    files["config/output-fixture-catalog.json"] = safe_file(catalog_path)
    destination.mkdir(parents=True, exist_ok=False)
    rows = []
    try:
        for rel, source in sorted(files.items()):
            target = destination / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            raw = target.read_bytes()
            rows.append({"path": rel, "bytes": len(raw), "sha256": sha_bytes(raw)})
        need(sha_file(destination / "config/campaign.json") == MAIN_CONFIG_SHA, "STAGED_CAMPAIGN_CHANGED")
        manifest = {"schema_version": 1, "status": "OUTPUT_ROLE_SOURCE_CANDIDATE_ONLY_NOT_BUILD_OR_ADMISSION", "source_root": str(destination), "main_campaign_config_sha256": MAIN_CONFIG_SHA, "catalog_sha256": sha_file(destination / "config/output-fixture-catalog.json"), "catalog_review_sha256": sha_file(review_path), "publisher_sha256": PUBLISHER_SHA, "files": rows, "files_manifest_sha256": sha_bytes(canonical(rows)), "build_command_from_reference_recipe": "cargo lambda build --release --locked --offline --x86-64 --features lambda --bin bootstrap --lambda-dir <output-source-freeze>/lambda --output-format binary -j 4", "build_status": "NOT_BUILT", "linux_qualification_status": "NOT_QUALIFIED", "deployment_status": "NOT_DEPLOYED", "campaign_admission": False}
        target_manifest = destination / "SOURCE-CANDIDATE-MANIFEST.json"
        target_manifest.write_bytes(canonical(manifest))
    except Exception:
        # Keep partial staging visible for forensics; never overwrite/retry it.
        raise
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--finalize", action="store_true")
    parser.add_argument("--archive-catalog", type=Path)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--destination", type=Path)
    args = parser.parse_args()
    if args.finalize:
        need(args.archive_catalog is not None and args.review is not None and args.destination is not None, "FINALIZE_ARGUMENTS_REQUIRED")
        result = finalize(args.destination, args.archive_catalog, args.review)
    else:
        need(args.archive_catalog is None and args.review is None and args.destination is None, "PREFLIGHT_DOES_NOT_ACCEPT_FINALIZATION_INPUTS")
        result = preflight()
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Refusal as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc), "writes_performed": 0, "aws_calls": 0}, sort_keys=True), file=sys.stderr)
        raise SystemExit(2)
