import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
import local_native_qualification_compatibility as verify


def write_json(root, rel, obj):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, sort_keys=True, separators=(",", ":")))


def put(root, rel, data):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest(), len(data)


class CompatibilityVerifierTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.old_parent_receipt = verify.PARENT_RECEIPT_SHA256
        self.old_parent_freeze = verify.PARENT_FREEZE_SHA256
        self.old_parent_build = verify.PARENT_BUILD_SHA256
        self.old_asset_copies_sha = verify.PARENT_ASSET_COPY_SHA256
        self.old_parent_freeze_bytes = verify.PARENT_FREEZE_BYTES
        self.old_parent_build_bytes = verify.PARENT_BUILD_BYTES
        self.old_parent_receipt_bytes = verify.PARENT_RECEIPT_BYTES
        self.make_fixture()
        verify.PARENT_RECEIPT_SHA256 = self.receipt_sha
        verify.PARENT_FREEZE_SHA256 = self.old_freeze_sha
        verify.PARENT_BUILD_SHA256 = self.old_build_sha
        verify.PARENT_ASSET_COPY_SHA256 = self.asset_copy_sha
        verify.PARENT_FREEZE_BYTES = self.asset_row_bytes["evidence/source/freeze.json"]
        verify.PARENT_BUILD_BYTES = self.asset_row_bytes["evidence/build/manifest.json"]
        verify.PARENT_RECEIPT_BYTES = self.asset_row_bytes[verify.PARENT_RECEIPT_PATH]

    def tearDown(self):
        verify.PARENT_RECEIPT_SHA256 = self.old_parent_receipt
        verify.PARENT_FREEZE_SHA256 = self.old_parent_freeze
        verify.PARENT_BUILD_SHA256 = self.old_parent_build
        verify.PARENT_ASSET_COPY_SHA256 = self.old_asset_copies_sha
        verify.PARENT_FREEZE_BYTES = self.old_parent_freeze_bytes
        verify.PARENT_BUILD_BYTES = self.old_parent_build_bytes
        verify.PARENT_RECEIPT_BYTES = self.old_parent_receipt_bytes
        self.tmp.cleanup()

    def make_fixture(self):
        ident = dict(verify.EXPECTED_MEMORY_IDENTITY)
        config_sha, config_size = put(self.root, "config/campaign.json", b'{"fixed":true}')
        input_sha, input_size = put(self.root, "config/sql/Q6.sql", b"select 1")
        cargo_sha, cargo_size = put(self.root, "Cargo.lock", b"lock")
        fixed = {
            "config/campaign.json": (config_sha, config_size),
            "config/sql/Q6.sql": (input_sha, input_size),
            "Cargo.lock": (cargo_sha, cargo_size),
        }
        old_rows = []
        new_rows = []
        for path, (sha, size) in fixed.items():
            object_path = "evidence/source/objects/" + sha
            put(self.root, object_path, (self.root / path).read_bytes())
            row = {"path": path, "sha256": sha, "bytes": size,
                   "mode": 420, "archived_path": object_path}
            old_rows.append(row)
            new_rows.append(dict(row))

        old_freeze_doc = {"schema_version": 3, "status": "FROZEN", "artifacts": old_rows}
        new_controller = b"controller-only-v2"
        new_controller_sha, new_controller_size = put(
            self.root, "python/campaign.py", new_controller)
        controller_path = "python/campaign.py"
        old_controller = b"controller-only-v1"
        old_controller_sha = hashlib.sha256(old_controller).hexdigest()
        old_controller_object = "evidence/source/objects/" + old_controller_sha
        put(self.root, old_controller_object, old_controller)
        old_rows.append({"path": controller_path, "sha256": old_controller_sha,
                         "bytes": len(old_controller), "mode": 420,
                         "archived_path": old_controller_object})
        new_rows.append({"path": controller_path, "sha256": new_controller_sha,
                         "bytes": new_controller_size, "mode": 420,
                         "archived_path": "evidence/source/objects/" + new_controller_sha})
        put(self.root, "evidence/source/objects/" + new_controller_sha, new_controller)

        old_doc = {"schema_version": 3, "status": "FROZEN", "artifacts": old_rows}
        new_doc = {"schema_version": 3, "status": "FROZEN", "artifacts": new_rows}
        old_raw = json.dumps(old_doc, sort_keys=True, separators=(",", ":")).encode()
        new_raw = json.dumps(new_doc, sort_keys=True, separators=(",", ":")).encode()
        self.old_freeze_sha = hashlib.sha256(old_raw).hexdigest()
        self.new_freeze_sha = hashlib.sha256(new_raw).hexdigest()
        self.parent_freeze_doc = old_doc
        self.successor_freeze_doc = new_doc

        old_build, old_native = self.make_build(self.old_freeze_sha, b"native-stable")
        new_build, new_native = self.make_build(self.new_freeze_sha, b"native-stable")
        old_build["verified_source_identity_sha256"] = verify._source_identity_sha(
            old_doc, verify._freeze_rows(old_doc))
        new_build["verified_source_identity_sha256"] = verify._source_identity_sha(
            new_doc, verify._freeze_rows(new_doc))
        self.old_build_sha = hashlib.sha256(
            json.dumps(old_build, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        new_build.update(
            build_mode=verify.REUSE_BUILD_MODE,
            previous_build_manifest_sha256=self.old_build_sha,
            reuse_check=verify.REUSE_CHECK,
            reuse_reason="EXPLICIT_IDENTICAL_WORKER_OPT_IN",
            reuse_identical_worker_requested=True,
        )
        self.new_build_sha = hashlib.sha256(
            json.dumps(new_build, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        write_json(self.root, verify.PARENT_FREEZE_PATH, old_doc)
        write_json(self.root, verify.PARENT_BUILD_PATH, old_build)
        write_json(self.root, verify.SUCCESSOR_FREEZE_PATH, new_doc)
        write_json(self.root, verify.SUCCESSOR_BUILD_PATH, new_build)
        for rel, doc in (
            (verify.PARENT_FREEZE_PATH, old_doc),
            (verify.PARENT_BUILD_PATH, old_build),
            (verify.SUCCESSOR_FREEZE_PATH, new_doc),
            (verify.SUCCESSOR_BUILD_PATH, new_build),
        ):
            self.assert_path_sha = hashlib.sha256(
                json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

        receipt = {
            "outcome": "PASS", "qualification_stage": "LOCAL_PINNED_X86_READINESS",
            "contract_id": verify.EXPECTED_CONTRACT,
            "source_freeze_sha256": self.old_freeze_sha,
            "build_manifest_sha256": self.old_build_sha,
            "architecture": "x86_64",
            "covered_scope": ["fixture-scope"],
            "remote_trace_memory_identity": ident,
            "main_campaign_admitted": False, "cloud_admission_separate": True,
            "candidate_validation": {"validated_categories": list(verify.EXPECTED_CATEGORIES)},
            "bootstrap_sha256": old_build["bootstrap_sha256"],
            "telemetry_extension_sha256": old_build["extension_sha256"],
            "launcher_sha256": old_build["launcher_sha256"],
            "worker_package_sha256": old_build["package_sha256"],
            "telemetry_layer_sha256": old_build["telemetry_layer_sha256"],
        }
        raw_receipt = json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode()
        self.receipt_sha = hashlib.sha256(raw_receipt).hexdigest()
        write_json(self.root, verify.PARENT_RECEIPT_PATH, receipt)
        receipt_bytes = (self.root / verify.PARENT_RECEIPT_PATH).read_bytes()
        put(self.root, verify.PARENT_RECEIPT_OBJECT_PATH, receipt_bytes)
        copy_sources = (
            ("evidence/source/freeze.json", verify.PARENT_FREEZE_PATH),
            ("evidence/build/manifest.json", verify.PARENT_BUILD_PATH),
            (verify.PARENT_RECEIPT_PATH, verify.PARENT_RECEIPT_OBJECT_PATH),
        )
        copy_rows = []
        self.asset_row_bytes = {}
        for source_path, object_path in copy_sources:
            data = (self.root / object_path).read_bytes()
            self.asset_row_bytes[source_path] = len(data)
            copy_rows.append({"source_path": source_path, "immutable_path": object_path,
                              "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        copy_manifest = {"status": "QUALIFIED_PREDECESSOR_BYTES_COPIED_TO_CONTENT_ADDRESSED_OBJECTS",
                         "rows": copy_rows}
        copy_raw = json.dumps(copy_manifest, sort_keys=True, separators=(",", ":")).encode()
        self.asset_copy_sha = hashlib.sha256(copy_raw).hexdigest()
        write_json(self.root, verify.PARENT_ASSET_COPY_PATH, copy_manifest)

        # Build a legitimate deterministic review after computing the same
        # report fields used by verify(). The review remains a fixture only.
        draft = self._compute_fixture_review(old_doc, new_doc, old_build, new_build, receipt)
        draft["schema"] = "local-native-controller-only-derivation-review-v2"
        draft["status"] = "ROOT_APPROVED_CONTROLLER_ONLY_NATIVE_DERIVATION_V2"
        verifier_sha = put(
            self.root,
            "python/local_native_qualification_compatibility.py",
            Path(verify.__file__).read_bytes(),
        )[0]
        draft["verifier_sha256"] = verifier_sha
        write_json(self.root, verify.ROOT_REVIEW_PATH, draft)

    def make_build(self, freeze_sha, native_bytes):
        artifact = verify._expected_artifact_paths(freeze_sha)
        n_sha, n_size = hashlib.sha256(native_bytes).hexdigest(), len(native_bytes)
        artifacts = {
            "package": native_bytes, "layer": native_bytes,
            "bootstrap": native_bytes, "extension": native_bytes,
            "launcher": native_bytes,
        }
        fields = {
            "package_sha256": n_sha, "telemetry_layer_sha256": n_sha,
            "bootstrap_sha256": n_sha, "extension_sha256": n_sha,
            "launcher_sha256": n_sha,
        }
        for name, key in (
            ("worker_package_path", "package"), ("telemetry_layer_path", "layer"),
            ("bootstrap", "bootstrap"), ("extension", "extension"),
            ("launcher", "launcher"),
        ):
            put(self.root, artifact[name], artifacts[key])
        build = {
            "source_freeze_sha256": freeze_sha, "verified_source_identity_sha256": "a" * 64,
            "architecture": "x86_64", "worker_package_path": artifact["worker_package_path"],
            "telemetry_layer_path": artifact["telemetry_layer_path"], "lambda_dir": artifact["lambda_dir"],
            **fields, "remote_trace_memory_identity": dict(verify.EXPECTED_MEMORY_IDENTITY),
            "launcher_rlimit_as_bytes": 40 * 1024 * 1024,
            "extension_payload_install_path": verify.EXPECTED_INSTALL_PATH,
            "extension_build_profile": dict(verify.EXPECTED_EXTENSION_PROFILE),
            "bootstrap_build_profile": dict(verify.EXPECTED_BOOTSTRAP_PROFILE),
            "extension_profile_override": verify.EXPECTED_EXTENSION_OVERRIDE,
            "build_toolchain": {"rustc": "pinned", "zig": "pinned"},
            "command": ["build", artifact["lambda_dir"]],
        }
        return build, n_sha

    def _compute_fixture_review(self, old_doc, new_doc, old_build, new_build, receipt):
        old_rows, new_rows = verify._freeze_rows(old_doc), verify._freeze_rows(new_doc)
        changes = verify._source_diff(old_rows, new_rows)
        old_identity = verify._native_identity(self.root, old_build, self.old_freeze_sha)
        new_identity = verify._native_identity(self.root, new_build, self.new_freeze_sha)
        return {
            "parent_receipt_sha256": self.receipt_sha,
            "parent_asset_copy_manifest_sha256": self.asset_copy_sha,
            "parent_source_freeze_sha256": self.old_freeze_sha,
            "parent_build_manifest_sha256": self.old_build_sha,
            "successor_source_freeze_sha256": self.new_freeze_sha,
            "successor_build_manifest_sha256": self.new_build_sha,
            "parent_verified_source_identity_sha256": old_build["verified_source_identity_sha256"],
            "successor_verified_source_identity_sha256": new_build["verified_source_identity_sha256"],
            "source_diff": changes,
            "source_diff_sha256": verify._canonical_sha(changes),
            "parent_source_byte_verification": verify._verify_frozen_source_bytes(
                self.root, old_rows, archived=True),
            "successor_source_byte_verification": verify._verify_frozen_source_bytes(
                self.root, new_rows, archived=False),
            "native_equality_sha256": verify._canonical_sha({
                "parent_receipt_sha256": self.receipt_sha,
                "parent_native_identity": old_identity,
                "successor_native_identity": new_identity,
                "equal": verify._native_equal(old_identity, new_identity),
            }),
        }

    def test_parent_receipt_native_artifact_hashes_join_verified_parent_build(self):
        fields = (
            "bootstrap_sha256", "telemetry_extension_sha256", "launcher_sha256",
            "worker_package_sha256", "telemetry_layer_sha256",
        )
        original_receipt = (self.root / verify.PARENT_RECEIPT_PATH).read_bytes()
        original_object = (self.root / verify.PARENT_RECEIPT_OBJECT_PATH).read_bytes()
        original_copy = (self.root / verify.PARENT_ASSET_COPY_PATH).read_bytes()
        original_constants = (
            verify.PARENT_RECEIPT_SHA256, verify.PARENT_RECEIPT_BYTES,
            verify.PARENT_ASSET_COPY_SHA256,
        )
        original_doc = json.loads(original_receipt)
        original_copy_doc = json.loads(original_copy)
        try:
            for field in fields:
                with self.subTest(field=field):
                    receipt = dict(original_doc)
                    receipt[field] = "0" * 64
                    write_json(self.root, verify.PARENT_RECEIPT_PATH, receipt)
                    receipt_bytes = (self.root / verify.PARENT_RECEIPT_PATH).read_bytes()
                    put(self.root, verify.PARENT_RECEIPT_OBJECT_PATH, receipt_bytes)
                    copies = json.loads(json.dumps(original_copy_doc))
                    for row in copies["rows"]:
                        if row["source_path"] == verify.PARENT_RECEIPT_PATH:
                            row["bytes"] = len(receipt_bytes)
                            row["sha256"] = hashlib.sha256(receipt_bytes).hexdigest()
                    write_json(self.root, verify.PARENT_ASSET_COPY_PATH, copies)
                    copy_bytes = (self.root / verify.PARENT_ASSET_COPY_PATH).read_bytes()
                    verify.PARENT_RECEIPT_SHA256 = hashlib.sha256(receipt_bytes).hexdigest()
                    verify.PARENT_RECEIPT_BYTES = len(receipt_bytes)
                    verify.PARENT_ASSET_COPY_SHA256 = hashlib.sha256(copy_bytes).hexdigest()
                    with self.assertRaisesRegex(verify.CompatibilityError,
                            "PARENT_RECEIPT_NATIVE_HASH_MISMATCH"):
                        verify.inspect(self.root)
        finally:
            (self.root / verify.PARENT_RECEIPT_PATH).write_bytes(original_receipt)
            (self.root / verify.PARENT_RECEIPT_OBJECT_PATH).write_bytes(original_object)
            (self.root / verify.PARENT_ASSET_COPY_PATH).write_bytes(original_copy)
            (verify.PARENT_RECEIPT_SHA256, verify.PARENT_RECEIPT_BYTES,
             verify.PARENT_ASSET_COPY_SHA256) = original_constants

    def test_parent_archived_frozen_row_bytes_are_verified(self):
        row = next(row for row in self.parent_freeze_doc["artifacts"]
                   if row["path"] == "Cargo.lock")
        path = self.root / row["archived_path"]
        path.write_bytes(path.read_bytes() + b"changed")
        with self.assertRaisesRegex(verify.CompatibilityError,
                "PARENT_ARCHIVED_SOURCE_BYTES_MISMATCH:Cargo.lock"):
            verify.inspect(self.root)

    def test_successor_current_frozen_row_bytes_are_verified(self):
        path = self.root / "Cargo.lock"
        path.write_bytes(path.read_bytes() + b"changed")
        with self.assertRaisesRegex(verify.CompatibilityError,
                "SUCCESSOR_CURRENT_SOURCE_BYTES_MISMATCH:Cargo.lock"):
            verify.inspect(self.root)

    def test_successor_reuse_manifest_must_reference_exact_parent_build(self):
        build, _ = verify._json(self.root, verify.SUCCESSOR_BUILD_PATH)
        build["previous_build_manifest_sha256"] = "0" * 64
        write_json(self.root, verify.SUCCESSOR_BUILD_PATH, build)
        with self.assertRaisesRegex(verify.CompatibilityError,
                "SUCCESSOR_REUSE_PARENT_BUILD_MISMATCH"):
            verify.inspect(self.root)

    def test_strict_cargo_unavailable_reuse_provenance_is_accepted(self):
        build, _ = verify._json(self.root, verify.SUCCESSOR_BUILD_PATH)
        build["reuse_reason"] = "CARGO_LAMBDA_UNAVAILABLE_STRICT_REUSE_FALLBACK"
        build["reuse_identical_worker_requested"] = False
        write_json(self.root, verify.SUCCESSOR_BUILD_PATH, build)
        result = verify.inspect(self.root)
        self.assertEqual(result["status"], "PRECHECK_ONLY_NOT_APPROVED")

    def test_reuse_reason_and_opt_in_flag_must_agree(self):
        build, _ = verify._json(self.root, verify.SUCCESSOR_BUILD_PATH)
        build["reuse_reason"] = "CARGO_LAMBDA_UNAVAILABLE_STRICT_REUSE_FALLBACK"
        build["reuse_identical_worker_requested"] = True
        write_json(self.root, verify.SUCCESSOR_BUILD_PATH, build)
        with self.assertRaisesRegex(verify.CompatibilityError, "SUCCESSOR_REUSE_REASON_INVALID"):
            verify.inspect(self.root)

    def test_build_normalization_does_not_mask_non_path_source_hash_strings(self):
        old = {"diagnostic_label": self.old_freeze_sha}
        new = {"diagnostic_label": self.new_freeze_sha}
        self.assertNotEqual(verify._normalize_build(old, self.old_freeze_sha, self.new_freeze_sha),
                            verify._normalize_build(new, self.old_freeze_sha, self.new_freeze_sha))

    def test_approved_exact_controller_only_transition_is_compatible_not_admitted(self):
        result = verify.verify(self.root)
        self.assertEqual(result["status"], "COMPATIBLE_LOCAL_NATIVE_PARENT_NOT_CAMPAIGN_ADMISSION")
        self.assertIs(result["local_native_evidence_reused"], True)
        self.assertIs(result["fresh_native_measurement"], False)
        self.assertIs(result["campaign_admission"], False)

    def test_unreviewed_or_modified_source_diff_refuses(self):
        review, _ = verify._json(self.root, verify.ROOT_REVIEW_PATH)
        review["source_diff"][0]["new_sha256"] = "0" * 64
        write_json(self.root, verify.ROOT_REVIEW_PATH, review)
        with self.assertRaisesRegex(verify.CompatibilityError, "ROOT_REVIEW_DIFF_MISMATCH"):
            verify.verify(self.root)

    def test_non_controller_source_change_refuses(self):
        changed = b"query changed"
        sha, size = put(self.root, "config/sql/Q6.sql", changed)
        doc, _ = verify._json(self.root, verify.SUCCESSOR_FREEZE_PATH)
        for row in doc["artifacts"]:
            if row["path"] == "config/sql/Q6.sql":
                row.update(sha256=sha, bytes=size)
        write_json(self.root, verify.SUCCESSOR_FREEZE_PATH, doc)
        build, _ = verify._json(self.root, verify.SUCCESSOR_BUILD_PATH)
        build["source_freeze_sha256"] = hashlib.sha256(
            json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        build["verified_source_identity_sha256"] = verify._source_identity_sha(
            doc, verify._freeze_rows(doc))
        write_json(self.root, verify.SUCCESSOR_BUILD_PATH, build)
        with self.assertRaisesRegex(verify.CompatibilityError, "NON_CONTROLLER_SOURCE_DIFF|CONFIG_OR_INPUT_MAP_CHANGED"):
            verify.inspect(self.root)

    def test_missing_added_row_in_root_review_refuses(self):
        review, _ = verify._json(self.root, verify.ROOT_REVIEW_PATH)
        review["source_diff"] = []
        review["source_diff_sha256"] = verify._canonical_sha([])
        write_json(self.root, verify.ROOT_REVIEW_PATH, review)
        with self.assertRaisesRegex(verify.CompatibilityError, "ROOT_REVIEW_BINDING_MISMATCH|ROOT_REVIEW_DIFF_MISMATCH"):
            verify.verify(self.root)

    def test_native_binary_change_refuses_even_with_manifest_rehash(self):
        path = self.root / verify._expected_artifact_paths(self.new_freeze_sha)["extension"]
        path.write_bytes(b"changed native")
        doc, _ = verify._json(self.root, verify.SUCCESSOR_BUILD_PATH)
        doc["extension_sha256"] = hashlib.sha256(b"changed native").hexdigest()
        write_json(self.root, verify.SUCCESSOR_BUILD_PATH, doc)
        with self.assertRaisesRegex(verify.CompatibilityError, "NON_SOURCE_BUILD_SETTING_CHANGED|NATIVE_RUNTIME_ARTIFACT_OR_PROFILE_CHANGED|BUILD_ARTIFACT_BYTES_MISMATCH"):
            verify.inspect(self.root)

    def test_added_allowlisted_controller_file_requires_exact_review_row(self):
        new_path = "python/local_native_qualification_compatibility.py"
        raw = b"controller helper v1"
        sha, size = put(self.root, new_path, raw)
        obj = "evidence/source/objects/" + sha
        put(self.root, obj, raw)
        doc, _ = verify._json(self.root, verify.SUCCESSOR_FREEZE_PATH)
        doc["artifacts"].append({"path": new_path, "sha256": sha, "bytes": size,
                                 "mode": 420, "archived_path": obj})
        write_json(self.root, verify.SUCCESSOR_FREEZE_PATH, doc)
        new_freeze_sha = hashlib.sha256(
            json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        new_build, _ = self.make_build(new_freeze_sha, b"native-stable")
        new_build["verified_source_identity_sha256"] = verify._source_identity_sha(
            doc, verify._freeze_rows(doc))
        new_build.update(
            build_mode=verify.REUSE_BUILD_MODE,
            previous_build_manifest_sha256=self.old_build_sha,
            reuse_check=verify.REUSE_CHECK,
            reuse_reason="EXPLICIT_IDENTICAL_WORKER_OPT_IN",
            reuse_identical_worker_requested=True,
        )
        write_json(self.root, verify.SUCCESSOR_BUILD_PATH, new_build)
        with self.assertRaisesRegex(verify.CompatibilityError, "ROOT_REVIEW_BINDING_MISMATCH|ROOT_REVIEW_DIFF_MISMATCH"):
            verify.verify(self.root)

    def test_non_allowlisted_controller_looking_python_path_refuses(self):
        raw = b"not in fixed allowlist"
        sha, size = put(self.root, "python/another_helper.py", raw)
        doc, _ = verify._json(self.root, verify.SUCCESSOR_FREEZE_PATH)
        doc["artifacts"].append({"path": "python/another_helper.py", "sha256": sha,
                                 "bytes": size, "mode": 420,
                                 "archived_path": "evidence/source/objects/" + sha})
        object_raw = raw
        put(self.root, "evidence/source/objects/" + sha, object_raw)
        write_json(self.root, verify.SUCCESSOR_FREEZE_PATH, doc)
        build, _ = verify._json(self.root, verify.SUCCESSOR_BUILD_PATH)
        build["source_freeze_sha256"] = hashlib.sha256(
            json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        build["verified_source_identity_sha256"] = verify._source_identity_sha(
            doc, verify._freeze_rows(doc))
        write_json(self.root, verify.SUCCESSOR_BUILD_PATH, build)
        with self.assertRaisesRegex(verify.CompatibilityError, "NON_CONTROLLER_SOURCE_DIFF"):
            verify.inspect(self.root)

    def test_toolchain_change_refuses(self):
        build, _ = verify._json(self.root, verify.SUCCESSOR_BUILD_PATH)
        build["build_toolchain"]["rustc"] = "different"
        write_json(self.root, verify.SUCCESSOR_BUILD_PATH, build)
        with self.assertRaisesRegex(verify.CompatibilityError, "NON_SOURCE_BUILD_SETTING_CHANGED"):
            verify.inspect(self.root)

    def test_input_profile_change_refuses(self):
        build, _ = verify._json(self.root, verify.SUCCESSOR_BUILD_PATH)
        build["extension_build_profile"]["opt_level"] = "s"
        write_json(self.root, verify.SUCCESSOR_BUILD_PATH, build)
        with self.assertRaisesRegex(verify.CompatibilityError, "NON_SOURCE_BUILD_SETTING_CHANGED"):
            verify.inspect(self.root)

    def test_content_addressed_parent_copy_map_is_exact_and_verified(self):
        result = verify.inspect(self.root)
        self.assertEqual(result["parent_asset_copy_manifest_sha256"], self.asset_copy_sha)
        copies = self.root / verify.PARENT_ASSET_COPY_PATH
        doc = json.loads(copies.read_text())
        doc["rows"][0]["immutable_path"] = "evidence/source/objects/" + "0" * 64
        write_json(self.root, verify.PARENT_ASSET_COPY_PATH, doc)
        with self.assertRaisesRegex(verify.CompatibilityError, "PARENT_ASSET_COPY_MANIFEST_SHA_MISMATCH"):
            verify.inspect(self.root)

    def test_corrupt_parent_content_addressed_freeze_refuses(self):
        path = self.root / verify.PARENT_FREEZE_PATH
        path.write_bytes(path.read_bytes() + b"x")
        with self.assertRaisesRegex(verify.CompatibilityError, "PARENT_ASSET_COPY_OBJECT_MISMATCH"):
            verify.inspect(self.root)

    def test_parent_asset_copy_source_set_must_be_exact(self):
        doc, _ = verify._json(self.root, verify.PARENT_ASSET_COPY_PATH)
        doc["rows"].append(dict(doc["rows"][0]))
        write_json(self.root, verify.PARENT_ASSET_COPY_PATH, doc)
        verify.PARENT_ASSET_COPY_SHA256 = hashlib.sha256(
            json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        with self.assertRaisesRegex(verify.CompatibilityError, "PARENT_ASSET_COPY_ROWS_INVALID"):
            verify.inspect(self.root)

    def test_missing_parent_snapshot_refuses_closed(self):
        (self.root / verify.PARENT_BUILD_PATH).unlink()
        with self.assertRaisesRegex(verify.CompatibilityError, "INPUT_PATH_UNSAFE"):
            verify.inspect(self.root)

    def test_symlink_in_parent_snapshot_is_refused(self):
        snapshot = self.root / verify.PARENT_FREEZE_PATH
        snapshot.unlink()
        target = self.root / "outside.json"
        target.write_text("{}")
        snapshot.symlink_to(target)
        with self.assertRaisesRegex(verify.CompatibilityError, "INPUT_PATH_UNSAFE"):
            verify.inspect(self.root)

    def test_wrong_parent_canonical_hash_refuses(self):
        verify.PARENT_RECEIPT_SHA256 = "0" * 64
        with self.assertRaisesRegex(verify.CompatibilityError, "PARENT_ASSET_COPY_ROW_BINDING_MISMATCH|PARENT_RECEIPT_SHA_MISMATCH"):
            verify.inspect(self.root)

    def test_unpinned_root_review_status_refuses(self):
        review, _ = verify._json(self.root, verify.ROOT_REVIEW_PATH)
        review["status"] = "READY_FOR_REVIEW"
        write_json(self.root, verify.ROOT_REVIEW_PATH, review)
        with self.assertRaisesRegex(verify.CompatibilityError, "ROOT_REVIEW_NOT_APPROVED"):
            verify.verify(self.root)



    def test_production_guard_accepts_reviewed_native_derivation_without_rewriting_parent(self):
        import campaign
        parent = (self.root / verify.PARENT_RECEIPT_PATH).read_bytes()
        allocation = {"qualification_receipt_path": verify.PARENT_RECEIPT_PATH,
                      "contract_id": verify.EXPECTED_CONTRACT,
                      "requested_scope": ["fixture-scope"]}
        campaign.require_telemetry_allocation_qualification(self.root, allocation)
        self.assertEqual((self.root / verify.PARENT_RECEIPT_PATH).read_bytes(), parent)

    def test_production_guard_rejects_missing_derivation_review(self):
        import campaign
        (self.root / verify.ROOT_REVIEW_PATH).unlink()
        allocation = {"qualification_receipt_path": verify.PARENT_RECEIPT_PATH,
                      "contract_id": verify.EXPECTED_CONTRACT,
                      "requested_scope": ["fixture-scope"]}
        with self.assertRaisesRegex(RuntimeError, "DEPLOYMENT_BLOCKED_TELEMETRY_ALLOCATION_SCOPE_NOT_PROVEN"):
            campaign.require_telemetry_allocation_qualification(self.root, allocation)

    def test_source_identity_hash_preserves_freeze_path_order(self):
        import campaign
        from unittest.mock import patch
        root = self.root.resolve()
        paths = [root / "python/a/z.py", root / "python/a.py"]
        for index, path in enumerate(paths):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"source-{index}")
        path_order = sorted(paths)
        self.assertNotEqual([str(path.relative_to(root)) for path in path_order],
                            sorted(str(path.relative_to(root)) for path in path_order))
        with patch.object(campaign, "source_paths", return_value=path_order):
            actual = campaign.source_identity(root)
        freeze_doc = {
            "schema_version": 3,
            "status": "FROZEN",
            "artifacts": [
                {"path": str(path.relative_to(root)), "bytes": path.stat().st_size,
                 "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
                for path in path_order
            ],
        }
        rows = verify._freeze_rows(freeze_doc)
        expected = hashlib.sha256(
            (json.dumps(actual, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
        ).hexdigest()
        self.assertEqual(verify._source_identity_sha(freeze_doc, rows), expected)

if __name__ == "__main__":
    unittest.main()
