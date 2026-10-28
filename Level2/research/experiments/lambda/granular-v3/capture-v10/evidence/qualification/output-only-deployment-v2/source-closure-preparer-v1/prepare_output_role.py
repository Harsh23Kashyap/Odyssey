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
import tomllib

HERE = Path(__file__).resolve().parent
CAPTURE = HERE.parents[3]
REPO = CAPTURE
ROLE = CAPTURE / "evidence/qualification/output-only-deployment-v2/sources/candidate"
RUNTIME = CAPTURE / "evidence/qualification/output-fixture-runtime-v2/sources/candidate"
PUBLISHER = CAPTURE / "evidence/qualification/fixture-archive-publisher-v2/publish_fixtures.py"
COMBINED_REVIEW = CAPTURE / "evidence/qualification/output-runtime-combined-review-v2/review.json"
COMBINED_REVIEW_SHA = "8ec0d883a5004328d6f2380ccc70c0a7bcd94fd66508f407a1994d400b1d024c"
RUNTIME_IDENTITIES = CAPTURE / "evidence/qualification/output-fixture-runtime-v2/candidate-source-identities-r2.json"
RUNTIME_IDENTITIES_SHA = "fed1315030eac6d1f4ecdf0b122a4c66228ad0aac16769246060a232a0977031"
NATIVE_SYNC = CAPTURE / "evidence/qualification/output-only-deployment-v2/native-source-sync-r1.json"
NATIVE_SYNC_SHA = "a48a879bb43bdb8c6e21fe37659911d0f6f77521f89a73669fca593544c32cd3"
FIXTURE_MANIFEST = CAPTURE / "evidence/qualification/output-fixture-preparation-v1/actual-fixtures-r3/manifest.json"
BUILD_RECIPE = CAPTURE / "evidence/qualification/output-only-deployment-v2/build-recipes.json"
BUILD_RECIPE_SHA = "46f25f772496b5c12f85a0fb21def893d44be0a9008e35bfce4a484f15a7443d"
SOURCE_CANDIDATE_PARENT = CAPTURE / "evidence/qualification/output-only-deployment-v2/source-candidates"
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
    "config/auxiliary-preinvoke-catalog.json", "config/output-fixture-catalog.json",
)
GENERATED_CACHE_ROOTS = frozenset({
    "crates/granular-trace/target",
    "crates/telemetry-fixed-heap/target",
    "crates/telemetry-shared-ring/target",
})
OUTPUT_STATE = {"destination": None, "created": False, "files_written": 0}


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


def is_generated_cache_path(repo_relative: str) -> bool:
    """Exclude only known crate-root Cargo caches, never nested source targets."""
    return any(repo_relative == root or repo_relative.startswith(root + "/") for root in GENERATED_CACHE_ROOTS)


def walk_sources() -> dict[str, Path]:
    """Select actual build inputs; vendor patch trees are recursively pinned."""
    files: dict[str, Path] = {}
    for rel in ("Cargo.toml", "Cargo.lock", ".cargo/config.toml"):
        files[rel] = safe_file(REPO / rel)
    # These are explicit source roots. Do not exclude directories by basename:
    # vendored packages can contain real source below paths such as src/target.
    for top in (REPO / "src", REPO / "crates", REPO / "vendor", REPO / "config"):
        for path in sorted(top.rglob("*")):
            if path.is_file():
                rel = path.relative_to(REPO).as_posix()
                if not is_generated_cache_path(rel):
                    files[rel] = safe_file(path)
    for path in sorted((REPO / "python").rglob("*.py")):
        files[path.relative_to(REPO).as_posix()] = safe_file(path)
    for path in sorted((REPO / ".cargo").rglob("*")):
        if path.is_file():
            files[path.relative_to(REPO).as_posix()] = safe_file(path)
    for rel, path in source_overrides().items():
        files[rel] = path
    for label, root, names in (
        ("runtime-v2", CAPTURE / "evidence/qualification/output-fixture-runtime-v2/tests", ("test_fixture_only_request.py", "test_output_fixture_contract.py")),
        ("role-v2", CAPTURE / "evidence/qualification/output-only-deployment-v2/tests", ("test_fixture_only_request.py", "test_worker_roles.py", "test_request_parity.py", "test_controller_role_cohort.py")),
    ):
        for name in names:
            source = safe_file(root / name)
            files[f"qualification-tests/{label}/{name}"] = source
    return files


def validate_cargo_closure(files: dict[str, Path]) -> int:
    manifest = tomllib.loads(safe_file(REPO / "Cargo.toml").read_text())
    cargo_config = tomllib.loads(safe_file(REPO / ".cargo/config.toml").read_text())
    source = cargo_config.get("source", {})
    replacement = source.get("crates-io", {}).get("replace-with")
    directory = source.get(replacement, {}).get("directory") if replacement else None
    need(replacement == "vendored-sources" and directory == "vendor/registry-vendored", "CARGO_REGISTRY_REPLACEMENT_CHANGED")
    for _, patch in manifest.get("patch", {}).get("crates-io", {}).items():
        path = patch.get("path") if isinstance(patch, dict) else None
        need(isinstance(path, str) and (REPO / path).is_dir() and f"{path}/Cargo.toml" in files, f"CARGO_PATCH_NOT_IN_SOURCE_CLOSURE:{path}")
    lock = tomllib.loads(safe_file(REPO / "Cargo.lock").read_text())
    registry = [pkg for pkg in lock.get("package", []) if pkg.get("source", "").startswith("registry+")]
    for package in registry:
        package_root = f"{directory}/{package['name']}-{package['version']}"
        marker_rel = f"{package_root}/.cargo-checksum.json"
        need(marker_rel in files, f"LOCKED_CRATE_NOT_VENDOR_PINNED:{package['name']}:{package['version']}")
        try:
            marker = json.loads(files[marker_rel].read_bytes())
        except (OSError, json.JSONDecodeError) as exc:
            raise Refusal(f"VENDOR_CHECKSUM_MARKER_INVALID:{package['name']}:{package['version']}") from exc
        lock_checksum = package.get("checksum")
        need(isinstance(lock_checksum, str) and len(lock_checksum) == 64, f"LOCKED_CRATE_CHECKSUM_MISSING:{package['name']}:{package['version']}")
        need(marker.get("package") == lock_checksum, f"LOCKED_CRATE_PACKAGE_CHECKSUM_MISMATCH:{package['name']}:{package['version']}")
        declared = marker.get("files")
        need(isinstance(declared, dict), f"VENDOR_FILE_CHECKSUM_MAP_INVALID:{package['name']}:{package['version']}")
        prefix = package_root + "/"
        actual_paths = {rel[len(prefix):] for rel in files if rel.startswith(prefix) and rel != marker_rel}
        need(actual_paths == set(declared), f"VENDOR_FILE_MEMBERSHIP_MISMATCH:{package['name']}:{package['version']}")
        for rel, expected_sha in declared.items():
            rel_path = Path(rel)
            need(not rel_path.is_absolute() and ".." not in rel_path.parts and rel != ".cargo-checksum.json", f"VENDOR_CHECKSUM_PATH_INVALID:{package['name']}:{package['version']}:{rel}")
            need(isinstance(expected_sha, str) and len(expected_sha) == 64, f"VENDOR_FILE_CHECKSUM_INVALID:{package['name']}:{package['version']}:{rel}")
            source_rel = prefix + rel_path.as_posix()
            need(source_rel in files, f"VENDOR_FILE_MISSING_FROM_SOURCE_CLOSURE:{package['name']}:{package['version']}:{rel}")
            need(sha_file(files[source_rel]) == expected_sha, f"VENDOR_FILE_SHA_MISMATCH:{package['name']}:{package['version']}:{rel}")
    return len(registry)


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


def scoped_relative(raw: str, label: str) -> Path:
    rel = Path(raw)
    need(not rel.is_absolute() and ".." not in rel.parts and not any("reserve" in part.lower() for part in rel.parts), label)
    return rel


def validate_destination(destination: Path) -> Path:
    destination = destination.absolute()
    allowed = SOURCE_CANDIDATE_PARENT.absolute()
    need(".." not in destination.parts, "DESTINATION_PATH_TRAVERSAL")
    need(destination.parent == allowed, "DESTINATION_OUTSIDE_OUTPUT_ROLE_STAGING")
    need(not any("reserve" in part.lower() for part in destination.parts), "DESTINATION_PATH_SCOPE")
    need(not destination.exists(), "DESTINATION_ALREADY_EXISTS")
    # The staging parent may not exist until a reviewed archived catalog is
    # provided. Check every existing ancestor for symlinks before creating it.
    relative = allowed.relative_to(CAPTURE.absolute())
    cursor = CAPTURE.absolute()
    for part in relative.parts:
        cursor = cursor / part
        if cursor.exists():
            need(not cursor.is_symlink() and cursor.is_dir(), f"DESTINATION_PARENT_INVALID:{cursor}")
    return destination


def safe_evidence_input(path: Path, label: str) -> Path:
    absolute = path.absolute()
    need(".." not in absolute.parts, label)
    need(absolute.is_relative_to(CAPTURE.absolute()), label)
    need(not any("reserve" in part.lower() for part in absolute.parts), label)
    return safe_file(absolute)


def validate_archive(catalog_path: Path, review_path: Path) -> tuple[dict, dict, dict[str, str]]:
    catalog_path = safe_evidence_input(catalog_path, "CATALOG_PATH_SCOPE")
    review_path = safe_evidence_input(review_path, "REVIEW_PATH_SCOPE")
    catalog_raw, review_raw = catalog_path.read_bytes(), review_path.read_bytes()
    catalog, review = json.loads(catalog_raw), json.loads(review_raw)
    evidence_pins = {str(catalog_path): sha_bytes(catalog_raw), str(review_path): sha_bytes(review_raw)}
    need(catalog.get("status") == "ARCHIVED_FULL_OBJECT_GET_VERIFIED", "CATALOG_NOT_FULL_GET_VERIFIED")
    need(catalog.get("manifest_sha256") == FIXTURE_MANIFEST_SHA, "FIXTURE_MANIFEST_PIN_MISMATCH")
    need(review.get("status") == "ROOT_REVIEWED_FIXTURE_CATALOG", "CATALOG_REVIEW_REQUIRED")
    need(isinstance(review.get("reviewer"), str) and bool(review["reviewer"].strip()), "CATALOG_REVIEWER_MISSING")
    need(review.get("catalog_sha256") == sha_bytes(catalog_raw), "REVIEW_CATALOG_HASH_MISMATCH")
    need(review.get("publisher_sha256") == PUBLISHER_SHA, "REVIEW_PUBLISHER_PIN_MISMATCH")
    need(sha_file(PUBLISHER) == PUBLISHER_SHA, "PUBLISHER_SOURCE_CHANGED")
    need(sha_file(FIXTURE_MANIFEST) == FIXTURE_MANIFEST_SHA, "FIXTURE_SOURCE_MANIFEST_CHANGED")
    need(sha_file(MAIN_CONFIG) == MAIN_CONFIG_SHA, "MAIN_CAMPAIGN_CONFIG_CHANGED")
    manifest = json.loads(FIXTURE_MANIFEST.read_bytes())
    config = json.loads(MAIN_CONFIG.read_bytes())
    need(catalog.get("source_pins") == {k: manifest["source_pins"][k] for k in ("dataset_manifest_sha256", "workload_catalog_sha256")}, "CATALOG_SOURCE_PINS_MISMATCH")
    entries = catalog.get("fixtures")
    expected = {"W1000", "W10000", "W100000"}
    need(isinstance(entries, list) and len(entries) == 3, "FIXTURE_SET_SIZE")
    need({x.get("identity") for x in entries} == expected, "FIXTURE_IDENTITIES")
    manifest_entries = {x["identity"]: x for x in manifest.get("fixtures", [])}
    need(set(manifest_entries) == expected, "FIXTURE_MANIFEST_IDENTITIES")
    key_prefix = config["aws"]["artifact_prefix"].rstrip("/") + "/output-fixtures/sha256/"
    for entry in entries:
        source_entry = manifest_entries[entry["identity"]]
        for field in ("row_count", "format", "artifact_bytes", "artifact_sha256", "schema", "native_types", "logical_digest", "logical_digest_sha256", "sql_sha256", "reference_sha256"):
            need(entry.get(field) == source_entry.get(field), f"ENTRY_SOURCE_MISMATCH:{entry['identity']}:{field}")
        for field, value in catalog["source_pins"].items():
            need(entry.get(field) == value, f"ENTRY_SOURCE_PIN_MISMATCH:{entry['identity']}:{field}")
        need(entry.get("bucket") and entry.get("key") and entry.get("etag"), "ARCHIVE_IDENTITY_MISSING")
        need(entry["bucket"] == config["aws"]["bucket"], "ARCHIVE_BUCKET_MISMATCH")
        need(entry["key"] == key_prefix + entry["artifact_sha256"], "ARCHIVE_KEY_NOT_CONTENT_ADDRESSED")
        mode, state, version = entry.get("storage_identity_mode"), entry.get("version_state"), entry.get("version_id")
        need((mode, state) in (("VERSION_PINNED", "VERSIONED"), ("UNVERSIONED_CONTENT_ADDRESSED", "UNVERSIONED"), ("UNVERSIONED_CONTENT_ADDRESSED", "NULL_VERSION")), "ARCHIVE_MODE_INVALID")
        need((state == "VERSIONED" and isinstance(version, str) and version not in ("", "null")) or (state == "UNVERSIONED" and version is None) or (state == "NULL_VERSION" and version == "null"), "ARCHIVE_VERSION_STATE_MISMATCH")
        receipt_rel = scoped_relative(entry.get("archive_receipt_path", ""), "RECEIPT_PATH_SCOPE")
        receipt_path = safe_file(CAPTURE / receipt_rel)
        receipt_raw = receipt_path.read_bytes()
        receipt_sha = sha_bytes(receipt_raw)
        need(receipt_sha == entry.get("archive_receipt_sha256"), "ARCHIVE_RECEIPT_HASH_MISMATCH")
        evidence_pins[str(receipt_path)] = receipt_sha
        receipt = json.loads(receipt_raw)
        for key in ("status", "bucket", "key", "bytes", "sha256", "version_id", "etag", "version_state", "storage_identity_mode"):
            expected_value = "FULL_OBJECT_GET_SHA256_MATCH" if key == "status" else entry.get("artifact_bytes") if key == "bytes" else entry.get("artifact_sha256") if key == "sha256" else entry.get(key)
            need(receipt.get(key) == expected_value, f"RECEIPT_MISMATCH:{key}")
        need(receipt.get("http_status") == 200 and receipt.get("complete_get") is True and receipt.get("publication_precondition") == "IfNoneMatch:*", "RECEIPT_GET_PROOF_MISSING")
        need(receipt.get("manifest_sha256") == FIXTURE_MANIFEST_SHA and receipt.get("publisher_sha256") == PUBLISHER_SHA and receipt.get("configuration_sha256") == MAIN_CONFIG_SHA, "RECEIPT_SOURCE_IDENTITY_MISMATCH")
        outcome = receipt.get("conditional_put_outcome")
        need(outcome in ("ACKNOWLEDGED", "PREEXISTING_CONDITIONAL_CONFLICT", "PUT_ACK_UNKNOWN_RECONCILED_BY_FULL_GET"), "RECEIPT_PUT_OUTCOME")
        need((outcome == "ACKNOWLEDGED" and receipt.get("put_error") is None) or (outcome != "ACKNOWLEDGED" and isinstance(receipt.get("put_error"), dict)), "RECEIPT_PUT_ERROR_SHAPE")
    return catalog, review, evidence_pins


def need(value: bool, message: str) -> None:
    if not value:
        raise Refusal(message)


def preflight() -> dict:
    need(sha_file(PUBLISHER) == PUBLISHER_SHA, "PUBLISHER_SOURCE_CHANGED")
    need(sha_file(FIXTURE_MANIFEST) == FIXTURE_MANIFEST_SHA, "FIXTURE_SOURCE_MANIFEST_CHANGED")
    need(sha_file(MAIN_CONFIG) == MAIN_CONFIG_SHA, "MAIN_CAMPAIGN_CONFIG_CHANGED")
    need(sha_file(COMBINED_REVIEW) == COMBINED_REVIEW_SHA, "COMBINED_SOURCE_REVIEW_CHANGED")
    need(sha_file(RUNTIME_IDENTITIES) == RUNTIME_IDENTITIES_SHA, "RUNTIME_SOURCE_IDENTITIES_CHANGED")
    need(sha_file(NATIVE_SYNC) == NATIVE_SYNC_SHA, "ROLE_NATIVE_SYNC_REVIEW_CHANGED")
    review = json.loads(COMBINED_REVIEW.read_bytes())
    runtime_identities = json.loads(RUNTIME_IDENTITIES.read_bytes())
    need(review.get("status") == "NO_BLOCKING_SOURCE_FINDINGS_STAGED_COMMIT_ONLY_NOT_CLOUD_ADMISSION", "COMBINED_REVIEW_STATUS")
    staged_subject = review.get("combined_role_source_files", {})
    for rel, identity in staged_subject.items():
        if rel.startswith("sources/candidate/"):
            candidate_rel = rel.removeprefix("sources/candidate/")
            path = safe_file(ROLE / candidate_rel)
            need(sha_file(path) == identity.get("sha256"), f"REVIEWED_ROLE_SOURCE_CHANGED:{candidate_rel}")
    for name, expected in review.get("combined_role_tests", {}).items():
        need(sha_file(CAPTURE / "evidence/qualification/output-only-deployment-v2" / name) == expected, f"REVIEWED_ROLE_TEST_CHANGED:{name}")
    for name, expected in runtime_identities.get("test_files", {}).items():
        need(sha_file(CAPTURE / "evidence/qualification/output-fixture-runtime-v2" / name) == expected, f"REVIEWED_RUNTIME_TEST_CHANGED:{name}")
    recipe = json.loads(safe_file(BUILD_RECIPE).read_bytes())
    need(sha_file(BUILD_RECIPE) == BUILD_RECIPE_SHA, "BUILD_RECIPE_CHANGED")
    need(recipe.get("status") == "REFERENCE_RECIPE_NOT_OUTPUT_BUILD_RECEIPT", "BUILD_RECIPE_STATUS_CHANGED")
    files = walk_sources()
    registry_packages = validate_cargo_closure(files)
    rows = [{"path": rel, "bytes": path.stat().st_size, "sha256": sha_file(path)} for rel, path in sorted(files.items())]
    catalog = json.loads(safe_file(ROLE / "config/output-fixture-catalog.json").read_bytes())
    return {"status": "PREFLIGHT_BLOCKED_ARCHIVE_NOT_VERIFIED" if catalog.get("status") != "ARCHIVED_FULL_OBJECT_GET_VERIFIED" else "PREFLIGHT_READY_FOR_REVIEWED_CATALOG", "preparer_sha256": sha_file(Path(__file__)), "source_file_count": len(rows), "source_files_sha256": sha_bytes(canonical(rows)), "vendored_registry_package_count": registry_packages, "main_campaign_config_sha256": MAIN_CONFIG_SHA, "build_recipe_sha256": BUILD_RECIPE_SHA, "combined_source_review_path": str(COMBINED_REVIEW.relative_to(CAPTURE)), "combined_source_review_sha256": COMBINED_REVIEW_SHA, "runtime_source_identities_sha256": RUNTIME_IDENTITIES_SHA, "runtime_native_source_pins": RUNTIME_NATIVE, "catalog_status": catalog.get("status"), "source_files": rows, "writes_performed": 0, "aws_calls": 0}


def finalize(destination: Path, catalog_path: Path, review_path: Path) -> dict:
    preparer_sha = sha_file(Path(__file__))
    # Repeat all candidate/source pins at the finalization boundary. This also
    # refuses a newer, unreviewed staged-role or runtime source snapshot.
    preflight_result = preflight()
    catalog, review, archive_pins = validate_archive(catalog_path, review_path)
    destination = validate_destination(destination)
    files = walk_sources()
    expected_source_rows = {row["path"]: row for row in preflight_result["source_files"]}
    need(set(files) == set(expected_source_rows), "SOURCE_FILE_SET_CHANGED_AFTER_PREFLIGHT")
    for rel, source in files.items():
        if rel == "config/output-fixture-catalog.json":
            continue
        expected_row = expected_source_rows.get(rel)
        need(expected_row is not None and source.stat().st_size == expected_row["bytes"] and sha_file(source) == expected_row["sha256"], f"SOURCE_CHANGED_AFTER_PREFLIGHT:{rel}")
    # Replace the staged catalog with the exact reviewed archived catalog.
    files["config/output-fixture-catalog.json"] = safe_file(catalog_path)
    provenance = {
        "provenance/fixtures/catalog.json": safe_file(catalog_path),
        "provenance/fixtures/catalog-review.json": safe_file(review_path),
        "provenance/fixtures/preparation-manifest.json": safe_file(FIXTURE_MANIFEST),
        "provenance/fixtures/publisher.py": safe_file(PUBLISHER),
        "provenance/source/build-recipes.json": safe_file(BUILD_RECIPE),
        "provenance/source/combined-runtime-role-review.json": safe_file(COMBINED_REVIEW),
        "provenance/source/runtime-candidate-identities.json": safe_file(RUNTIME_IDENTITIES),
        "provenance/source/native-sync-review.json": safe_file(NATIVE_SYNC),
    }
    for entry in catalog["fixtures"]:
        rel = scoped_relative(entry["archive_receipt_path"], "RECEIPT_PATH_SCOPE")
        provenance[f"provenance/fixtures/receipts/{entry['identity']}.json"] = safe_file(CAPTURE / rel)
    files.update(provenance)
    validate_cargo_closure(files)
    expected_copy = {rel: dict(expected_source_rows[rel]) for rel in files if rel in expected_source_rows}
    # These added provenance copies are pinned to reviewed identities rather
    # than recaptured from disk after the evidence validation boundary.
    provenance_pins = {
        "provenance/fixtures/catalog.json": archive_pins[str(safe_file(catalog_path))],
        "provenance/fixtures/catalog-review.json": archive_pins[str(safe_file(review_path))],
        "provenance/fixtures/preparation-manifest.json": FIXTURE_MANIFEST_SHA,
        "provenance/fixtures/publisher.py": PUBLISHER_SHA,
        "provenance/source/build-recipes.json": BUILD_RECIPE_SHA,
        "provenance/source/combined-runtime-role-review.json": COMBINED_REVIEW_SHA,
        "provenance/source/runtime-candidate-identities.json": RUNTIME_IDENTITIES_SHA,
        "provenance/source/native-sync-review.json": NATIVE_SYNC_SHA,
    }
    for entry in catalog["fixtures"]:
        provenance_pins[f"provenance/fixtures/receipts/{entry['identity']}.json"] = entry["archive_receipt_sha256"]
    for rel, expected_sha in provenance_pins.items():
        source = files[rel]
        expected_copy[rel] = {"bytes": source.stat().st_size, "sha256": expected_sha}
    expected_copy["config/output-fixture-catalog.json"] = {"bytes": safe_file(catalog_path).stat().st_size, "sha256": archive_pins[str(safe_file(catalog_path))]}
    OUTPUT_STATE.update(destination=str(destination), created=False, files_written=0)
    SOURCE_CANDIDATE_PARENT.mkdir(parents=True, exist_ok=True)
    destination.mkdir(parents=True, exist_ok=False)
    OUTPUT_STATE["created"] = True
    rows = []
    try:
        for rel, source in sorted(files.items()):
            safe_file(source)
            target = destination / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            source_raw = source.read_bytes()
            source_sha = sha_bytes(source_raw)
            need(len(source_raw) == expected_copy[rel]["bytes"] and source_sha == expected_copy[rel]["sha256"], f"SOURCE_CHANGED_BEFORE_COPY:{rel}")
            target.write_bytes(source_raw)
            OUTPUT_STATE["files_written"] += 1
            raw = target.read_bytes()
            need(len(raw) == expected_copy[rel]["bytes"] and sha_bytes(raw) == expected_copy[rel]["sha256"], f"COPY_BYTES_MISMATCH:{rel}")
            rows.append({"path": rel, "bytes": len(raw), "sha256": sha_bytes(raw)})
        # Catch source changes during the copy and ensure archive proof inputs
        # stayed byte-identical through candidate creation.
        row_by_path = {item["path"]: item for item in rows}
        for rel, source in files.items():
            safe_file(source)
            row = row_by_path[rel]
            need(source.stat().st_size == expected_copy[rel]["bytes"] and sha_file(source) == expected_copy[rel]["sha256"] and row["bytes"] == expected_copy[rel]["bytes"] and row["sha256"] == expected_copy[rel]["sha256"], f"SOURCE_CHANGED_DURING_COPY:{rel}")
        catalog_after, _, archive_pins_after = validate_archive(catalog_path, review_path)
        need(catalog_after == catalog and archive_pins_after == archive_pins and sha_file(destination / "config/output-fixture-catalog.json") == archive_pins[str(safe_file(catalog_path))], "ARCHIVE_EVIDENCE_CHANGED_DURING_COPY")
        need(sha_file(Path(__file__)) == preparer_sha, "PREPARER_CHANGED_DURING_COPY")
        need(sha_file(destination / "config/campaign.json") == MAIN_CONFIG_SHA, "STAGED_CAMPAIGN_CHANGED")
        recipe = json.loads(safe_file(BUILD_RECIPE).read_bytes())
        manifest = {"schema_version": 1, "status": "OUTPUT_ROLE_SOURCE_CANDIDATE_ONLY_NOT_BUILD_OR_ADMISSION", "source_root": str(destination), "main_role_identity": {key: recipe["main_role"][key] for key in ("deployed_source_freeze_sha256", "deployed_build_manifest_sha256", "deployment_index_sha256", "worker_package_sha256", "telemetry_layer_sha256")}, "main_campaign_config_sha256": MAIN_CONFIG_SHA, "build_recipe_sha256": BUILD_RECIPE_SHA, "combined_source_review_path": str(COMBINED_REVIEW.relative_to(CAPTURE)), "combined_source_review_sha256": COMBINED_REVIEW_SHA, "runtime_source_identities_sha256": RUNTIME_IDENTITIES_SHA, "catalog_sha256": sha_file(destination / "config/output-fixture-catalog.json"), "catalog_review_sha256": sha_file(destination / "provenance/fixtures/catalog-review.json"), "publisher_sha256": PUBLISHER_SHA, "preparer_sha256": preparer_sha, "files": rows, "files_manifest_sha256": sha_bytes(canonical(rows)), "build_command_from_reference_recipe": recipe["output_role"]["command"], "build_status": "NOT_BUILT", "linux_qualification_status": "NOT_QUALIFIED", "deployment_status": "NOT_DEPLOYED", "campaign_admission": False}
        target_manifest = destination / "SOURCE-CANDIDATE-MANIFEST.json"
        target_manifest.write_bytes(canonical(manifest))
        OUTPUT_STATE["files_written"] += 1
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
        print(json.dumps({"status": "REFUSED", "reason": str(exc), "destination_created": OUTPUT_STATE["created"], "files_written": OUTPUT_STATE["files_written"], "partial_output_retained": OUTPUT_STATE["created"], "aws_calls": 0}, sort_keys=True), file=sys.stderr)
        raise SystemExit(2)
