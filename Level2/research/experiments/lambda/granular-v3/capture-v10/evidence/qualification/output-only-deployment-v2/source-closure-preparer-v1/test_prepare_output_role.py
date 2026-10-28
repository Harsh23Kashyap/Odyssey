import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import prepare_output_role as prep


class SourceClosurePreparerTests(unittest.TestCase):
    def test_read_only_preflight_refuses_unarchived_catalog_and_pins_native_override(self):
        active_campaign_before = prep.MAIN_CONFIG.read_bytes()
        result = prep.preflight()
        self.assertEqual(result["status"], "PREFLIGHT_BLOCKED_ARCHIVE_NOT_VERIFIED")
        self.assertEqual(result["catalog_status"], "NOT_ARCHIVED")
        self.assertEqual(result["writes_performed"], 0)
        self.assertEqual(result["aws_calls"], 0)
        self.assertEqual(prep.MAIN_CONFIG.read_bytes(), active_campaign_before)
        self.assertIn("Cargo.lock", {row["path"] for row in result["source_files"]})
        self.assertIn("vendor/parquet-56.2.1", {"/".join(row["path"].split("/")[:2]) for row in result["source_files"]})
        sources = prep.source_overrides()
        for rel, expected in prep.RUNTIME_NATIVE.items():
            self.assertEqual(prep.sha_file(sources[rel]), expected)
        self.assertEqual(sources["config/output-fixture-catalog.json"], prep.ROLE / "config/output-fixture-catalog.json")
        self.assertEqual(result["vendored_registry_package_count"], 438)
        self.assertIn(".cargo/config.toml", {row["path"] for row in result["source_files"]})
        self.assertTrue(any(row["path"].startswith("vendor/registry-vendored/") for row in result["source_files"]))
        source_paths = {row["path"] for row in result["source_files"]}
        for name in ("apple.rs", "generated.rs", "llvm.rs", "parser.rs"):
            self.assertIn(f"vendor/registry-vendored/cc-1.4.5/src/target/{name}", source_paths)
        for rel in source_paths:
            self.assertFalse(any(rel == root or rel.startswith(root + "/") for root in prep.GENERATED_CACHE_ROOTS), rel)

    def test_finalization_requires_reviewed_full_get_catalog_before_destination_creation(self):
        destination = Path(tempfile.mkdtemp()) / "role-freeze"
        review = prep.CAPTURE / "evidence/qualification/fixture-archive-publisher-v2/publication-r1.reviewed.json"
        with self.assertRaisesRegex(prep.Refusal, "CATALOG_NOT_FULL_GET_VERIFIED"):
            prep.finalize(destination, prep.ROLE / "config/output-fixture-catalog.json", review)
        self.assertFalse(destination.exists())

    def test_finalization_scope_rejects_escape_reserve_and_symlink_parent(self):
        with self.assertRaisesRegex(prep.Refusal, "RECEIPT_PATH_SCOPE"):
            prep.scoped_relative("../outside/receipt.json", "RECEIPT_PATH_SCOPE")
        with self.assertRaisesRegex(prep.Refusal, "RECEIPT_PATH_SCOPE"):
            prep.scoped_relative("evidence/reserve/receipt.json", "RECEIPT_PATH_SCOPE")
        with tempfile.TemporaryDirectory(dir=prep.HERE) as temporary:
            base = Path(temporary)
            real = base / "real"
            real.mkdir()
            link = base / "link"
            os.symlink(real, link)
            with patch.object(prep, "SOURCE_CANDIDATE_PARENT", link):
                with self.assertRaisesRegex(prep.Refusal, "DESTINATION_PARENT_INVALID"):
                    prep.validate_destination(link / "candidate")
        with self.assertRaisesRegex(prep.Refusal, "DESTINATION_OUTSIDE_OUTPUT_ROLE_STAGING"):
            prep.validate_destination(prep.REPO / "src/new-output-role-source")
        traversal_destination = prep.SOURCE_CANDIDATE_PARENT / ".." / "src" / "new-output-role-source"
        with self.assertRaisesRegex(prep.Refusal, "DESTINATION_PATH_TRAVERSAL"):
            prep.validate_destination(traversal_destination)

    def test_archive_evidence_paths_are_rejected_before_any_reserve_or_external_read(self):
        inside_reserve = prep.CAPTURE / "evidence/reserve/not-a-real-catalog.json"
        outside = Path("/tmp/not-a-real-catalog.json")
        traversal = prep.CAPTURE / ".." / "outside/not-a-real-catalog.json"
        review = prep.CAPTURE / "evidence/qualification/fixture-archive-publisher-v2/publication-r1.reviewed.json"
        with self.assertRaisesRegex(prep.Refusal, "CATALOG_PATH_SCOPE"):
            prep.validate_archive(inside_reserve, review)
        with self.assertRaisesRegex(prep.Refusal, "CATALOG_PATH_SCOPE"):
            prep.validate_archive(outside, review)
        with self.assertRaisesRegex(prep.Refusal, "CATALOG_PATH_SCOPE"):
            prep.validate_archive(traversal, review)

    def test_cli_preflight_rejects_finalize_only_arguments(self):
        with patch("sys.argv", ["prepare_output_role.py", "--destination", "/tmp/unused-output-role"]):
            with self.assertRaisesRegex(prep.Refusal, "PREFLIGHT_DOES_NOT_ACCEPT_FINALIZATION_INPUTS"):
                prep.main()

    def test_safe_file_rejects_symlink_components(self):
        with tempfile.TemporaryDirectory(dir=prep.HERE) as temporary:
            base = Path(temporary)
            real = base / "real.txt"
            real.write_text("data")
            link = base / "link.txt"
            os.symlink(real, link)
            with self.assertRaisesRegex(prep.Refusal, "SYMLINK_NOT_ALLOWED"):
                prep.safe_file(link)

    def _tiny_registry_fixture(self, base: Path):
        repo = base / "repo"
        package_root = repo / "vendor/registry-vendored/demo-1.0.0"
        (package_root / "src/target").mkdir(parents=True)
        (repo / ".cargo").mkdir()
        (repo / "Cargo.toml").write_text("[package]\nname='fixture'\nversion='0.1.0'\nedition='2021'\n")
        (repo / ".cargo/config.toml").write_text(
            '[source.crates-io]\nreplace-with="vendored-sources"\n'
            '[source.vendored-sources]\ndirectory="vendor/registry-vendored"\n'
        )
        package_toml = package_root / "Cargo.toml"
        package_toml.write_text("[package]\nname='demo'\nversion='1.0.0'\nedition='2021'\n")
        nested = package_root / "src/target/llvm.rs"
        nested.write_text("pub const FIXTURE: bool = true;\n")
        package_checksum = "a" * 64
        (repo / "Cargo.lock").write_text(
            "version = 4\n\n[[package]]\nname = \"demo\"\nversion = \"1.0.0\"\n"
            "source = \"registry+https://github.com/rust-lang/crates.io-index\"\n"
            f"checksum = \"{package_checksum}\"\n"
        )
        marker = {
            "package": package_checksum,
            "files": {
                "Cargo.toml": prep.sha_file(package_toml),
                "src/target/llvm.rs": prep.sha_file(nested),
            },
        }
        marker_path = package_root / ".cargo-checksum.json"
        marker_path.write_text(json.dumps(marker, sort_keys=True))
        files = {
            ".cargo/config.toml": repo / ".cargo/config.toml",
            "Cargo.toml": repo / "Cargo.toml",
            "Cargo.lock": repo / "Cargo.lock",
            "vendor/registry-vendored/demo-1.0.0/Cargo.toml": package_toml,
            "vendor/registry-vendored/demo-1.0.0/src/target/llvm.rs": nested,
            "vendor/registry-vendored/demo-1.0.0/.cargo-checksum.json": marker_path,
        }
        return repo, package_checksum, marker_path, nested, files

    def test_cargo_validator_checks_package_checksum_full_membership_and_file_hashes(self):
        with tempfile.TemporaryDirectory(dir=prep.HERE) as temporary:
            base = Path(temporary)
            repo, package_checksum, marker_path, nested, files = self._tiny_registry_fixture(base)
            with patch.object(prep, "REPO", repo):
                self.assertEqual(prep.validate_cargo_closure(files), 1)
                without_nested_source = dict(files)
                without_nested_source.pop("vendor/registry-vendored/demo-1.0.0/src/target/llvm.rs")
                with self.assertRaisesRegex(prep.Refusal, "VENDOR_FILE_MEMBERSHIP_MISMATCH"):
                    prep.validate_cargo_closure(without_nested_source)
                nested.write_text("mutated nested source\n")
                with self.assertRaisesRegex(prep.Refusal, "VENDOR_FILE_SHA_MISMATCH:demo:1.0.0:src/target/llvm.rs"):
                    prep.validate_cargo_closure(files)
                nested.write_text("pub const FIXTURE: bool = true;\n")
                lock_path = repo / "Cargo.lock"
                lock_path.write_text(lock_path.read_text().replace(package_checksum, "b" * 64))
                with self.assertRaisesRegex(prep.Refusal, "LOCKED_CRATE_PACKAGE_CHECKSUM_MISMATCH:demo:1.0.0"):
                    prep.validate_cargo_closure(files)

    def test_generated_cache_filter_excludes_only_known_crate_root_caches(self):
        for root in prep.GENERATED_CACHE_ROOTS:
            self.assertTrue(prep.is_generated_cache_path(root))
            self.assertTrue(prep.is_generated_cache_path(root + "/debug/deps/example.rmeta"))
        self.assertFalse(prep.is_generated_cache_path("vendor/registry-vendored/cc-1.4.5/src/target/llvm.rs"))
        self.assertFalse(prep.is_generated_cache_path("vendor/parquet-56.2.1/src/target/writer.rs"))
        self.assertFalse(prep.is_generated_cache_path("src/target/production.rs"))

    def _mocked_finalize_inputs(self, base: Path, campaign_source: Path | None = None):
        destination = base / "candidate"
        catalog_path = base / "catalog.json"
        review_path = base / "review.json"
        catalog_path.write_bytes(b'{"status":"test-only"}\n')
        review_path.write_bytes(b'{"status":"test-only-review"}\n')
        pending = prep.ROLE / "config/output-fixture-catalog.json"
        source_map = {
            "config/campaign.json": campaign_source or prep.MAIN_CONFIG,
            "config/output-fixture-catalog.json": pending,
        }
        rows = [{"path": rel, "bytes": path.stat().st_size, "sha256": prep.sha_file(path)} for rel, path in sorted(source_map.items())]
        fake_catalog = {"fixtures": []}
        fake_review = {"reviewer": "unit-test-only"}
        evidence_pins = {str(catalog_path.absolute()): prep.sha_file(catalog_path), str(review_path.absolute()): prep.sha_file(review_path)}
        return destination, catalog_path, review_path, source_map, rows, fake_catalog, fake_review, evidence_pins

    def test_successful_finalization_copies_exact_source_and_provenance_bytes_in_isolation(self):
        with tempfile.TemporaryDirectory(dir=prep.HERE) as temporary:
            values = self._mocked_finalize_inputs(Path(temporary))
            destination, catalog_path, review_path, source_map, rows, fake_catalog, fake_review, pins = values
            with (
                patch.object(prep, "preflight", return_value={"source_files": rows}),
                patch.object(prep, "validate_archive", return_value=(fake_catalog, fake_review, pins)),
                patch.object(prep, "walk_sources", return_value=source_map),
                patch.object(prep, "validate_cargo_closure", return_value=438),
                patch.object(prep, "SOURCE_CANDIDATE_PARENT", destination.parent),
            ):
                result = prep.finalize(destination, catalog_path, review_path)
            self.assertEqual(result["status"], "OUTPUT_ROLE_SOURCE_CANDIDATE_ONLY_NOT_BUILD_OR_ADMISSION")
            self.assertFalse(result["campaign_admission"])
            self.assertEqual(prep.sha_file(destination / "config/campaign.json"), prep.MAIN_CONFIG_SHA)
            self.assertEqual(prep.sha_file(destination / "config/output-fixture-catalog.json"), pins[str(catalog_path.absolute())])
            self.assertEqual(prep.sha_file(destination / "provenance/fixtures/catalog-review.json"), pins[str(review_path.absolute())])
            self.assertEqual(result["files_manifest_sha256"], prep.sha_bytes(prep.canonical(result["files"])))

    def test_finalization_refuses_source_mutation_after_readonly_preflight(self):
        with tempfile.TemporaryDirectory(dir=prep.HERE) as temporary:
            base = Path(temporary)
            changed = base / "campaign.json"
            changed.write_bytes(b"changed active source")
            values = self._mocked_finalize_inputs(base, campaign_source=changed)
            destination, catalog_path, review_path, source_map, rows, fake_catalog, fake_review, pins = values
            # Pin the reviewed bytes then supply a later-mutated source at the same path.
            reviewed = base / "reviewed-campaign.json"
            reviewed.write_bytes(prep.MAIN_CONFIG.read_bytes())
            stale_rows = [dict(row) for row in rows]
            stale_rows[0].update(bytes=reviewed.stat().st_size, sha256=prep.sha_file(reviewed))
            with (
                patch.object(prep, "preflight", return_value={"source_files": stale_rows}),
                patch.object(prep, "validate_archive", return_value=(fake_catalog, fake_review, pins)),
                patch.object(prep, "walk_sources", return_value=source_map),
                patch.object(prep, "validate_cargo_closure", return_value=438),
                patch.object(prep, "SOURCE_CANDIDATE_PARENT", destination.parent),
            ):
                with self.assertRaisesRegex(prep.Refusal, "SOURCE_CHANGED_AFTER_PREFLIGHT:config/campaign.json"):
                    prep.finalize(destination, catalog_path, review_path)
            self.assertFalse(destination.exists())

    def test_finalization_refuses_source_file_removed_after_readonly_preflight(self):
        with tempfile.TemporaryDirectory(dir=prep.HERE) as temporary:
            base = Path(temporary)
            values = self._mocked_finalize_inputs(base)
            destination, catalog_path, review_path, source_map, rows, fake_catalog, fake_review, pins = values
            reduced = {"config/campaign.json": source_map["config/campaign.json"]}
            with (
                patch.object(prep, "preflight", return_value={"source_files": rows}),
                patch.object(prep, "validate_archive", return_value=(fake_catalog, fake_review, pins)),
                patch.object(prep, "walk_sources", return_value=reduced),
                patch.object(prep, "validate_cargo_closure", return_value=438),
                patch.object(prep, "SOURCE_CANDIDATE_PARENT", destination.parent),
            ):
                with self.assertRaisesRegex(prep.Refusal, "SOURCE_FILE_SET_CHANGED_AFTER_PREFLIGHT"):
                    prep.finalize(destination, catalog_path, review_path)
            self.assertFalse(destination.exists())

    def test_finalization_refuses_provenance_byte_drift_and_reports_partial_output(self):
        with tempfile.TemporaryDirectory(dir=prep.HERE) as temporary:
            base = Path(temporary)
            destination, catalog_path, review_path, source_map, rows, fake_catalog, fake_review, pins = self._mocked_finalize_inputs(base)
            altered_publisher = base / "publisher.py"
            altered_publisher.write_text("altered publisher")
            with (
                patch.object(prep, "PUBLISHER", altered_publisher),
                patch.object(prep, "preflight", return_value={"source_files": rows}),
                patch.object(prep, "validate_archive", return_value=(fake_catalog, fake_review, pins)),
                patch.object(prep, "walk_sources", return_value=source_map),
                patch.object(prep, "validate_cargo_closure", return_value=438),
                patch.object(prep, "SOURCE_CANDIDATE_PARENT", destination.parent),
            ):
                with self.assertRaisesRegex(prep.Refusal, "SOURCE_CHANGED_BEFORE_COPY:provenance/fixtures/publisher.py"):
                    prep.finalize(destination, catalog_path, review_path)
            self.assertTrue(destination.exists())
            self.assertTrue(any(destination.rglob("*")))


if __name__ == "__main__":
    unittest.main()
