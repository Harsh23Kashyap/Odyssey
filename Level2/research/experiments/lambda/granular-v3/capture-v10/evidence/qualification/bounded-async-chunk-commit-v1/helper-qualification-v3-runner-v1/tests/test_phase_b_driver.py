from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT))

import phase_b_driver as driver
from evidence_copy import copy_failure_files


def elf64_x86(machine: int = 62) -> bytes:
    header = bytearray(64)
    header[:7] = b"\x7fELF\x02\x01\x01"
    header[16:18] = (3).to_bytes(2, "little")
    header[18:20] = machine.to_bytes(2, "little")
    header[20:24] = (1).to_bytes(4, "little")
    header[52:54] = (64).to_bytes(2, "little")
    return bytes(header)


def put(root: Path, rel: str, data: bytes, mode: int = 0o644) -> dict:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(mode)
    return {"path": rel, "bytes": len(data), "mode": mode,
            "sha256": hashlib.sha256(data).hexdigest()}


class FutureInputGateTests(unittest.TestCase):
    def build_case(self, root: Path, helper=elf64_x86(),
                   candidate_hash_mutation=False):
        fixture_ref = put(root, "fixture.py", b"fixture")
        probe_source_ref = put(root, "probe.rs", b"probe-source")
        source_manifest = {
            "schema": "phase-b-source-snapshot-manifest-v3",
            "status": "SOURCE_SNAPSHOT_HASHES_VERIFIED_V3",
            "files": [fixture_ref, probe_source_ref],
        }
        source_manifest_raw = json.dumps(source_manifest, sort_keys=True).encode()
        (root / "source-manifest.json").write_bytes(source_manifest_raw)
        candidate = {
            "schema": "phase-b-whole-helper-qualification-candidate-v3",
            "status": "DRAFT_V3_WAITING_FOR_ROOT_REVIEWED_INPUT_AND_EXECUTION",
            "supersedes_candidate_sha256": "410a43b12ece6c8127ac44105e8fcaec53afe53307df1755e42d5506db4e5a7d",
            "binary_mode_policy": "DECLARED_MODE_AND_OTHER_EXECUTE_FOR_UID_65534",
            "execution_allowed": False,
            "historical_helper_sha256_excluded": driver.HISTORICAL_HELPER_SHA256,
            "launcher_sha256": driver.EXPECTED_LAUNCHER_SHA256,
            "al2023_image_archive_sha256": driver.EXPECTED_IMAGE_SHA256,
            "python_overlay_manifest_sha256": driver.EXPECTED_OVERLAY_SHA256,
            "healthy_capture_rounds": 2,
            "healthy_event_count_per_round": 50000,
            "launcher_rlimit_as_bytes": 40 * 1024 * 1024,
            "helper_arena_bytes": 10 * 1024 * 1024,
            "helper_chunk_bytes": 4 * 1024 * 1024,
            "worker_ring_slots": 4096,
            "worker_record_bytes": 176,
            "producer_wait_ms": 100,
            "fixture_source_sha256": fixture_ref["sha256"],
            "synthetic_probe_source_sha256": probe_source_ref["sha256"],
            "source_manifest_sha256": hashlib.sha256(source_manifest_raw).hexdigest(),
        }
        candidate_path = root / "candidate.json"
        candidate_path.write_text(json.dumps(candidate, sort_keys=True))
        raw = candidate_path.read_bytes()
        refs = {
            "source_manifest": {
                "path": "source-manifest.json",
                "bytes": len(source_manifest_raw),
                "sha256": hashlib.sha256(source_manifest_raw).hexdigest(),
            },
            "source_generation": put(root, "freeze.json", b"freeze"),
            "build_manifest": put(root, "build.json", b"build"),
            "new_helper": put(root, "helper.elf", helper, 0o755),
            "launcher": put(root, "launcher.elf", elf64_x86(), 0o755),
            "synthetic_probe_source": put(root, "probe.rs", b"probe-source"),
            "synthetic_probe_elf": put(root, "probe.elf", elf64_x86(), 0o755),
            "al2023_image_archive": put(root, "image.tar", b"image"),
            "python_overlay_manifest": put(root, "overlay.json", b"overlay"),
            "fixture_source": put(root, "fixture.py", b"fixture"),
        }
        review = {
            "schema": "phase-b-root-reviewed-input-set-v3",
            "status": "ROOT_REVIEWED_PHASE_B_INPUT_SET_V3",
            "execution_allowed": True,
            "scope": "LOCAL_PROTOCOL_ONLY_NO_QUERY_NO_CLOUD",
            "candidate_sha256": hashlib.sha256(raw).hexdigest(),
            **refs,
            "source_generation_sha256": refs["source_generation"]["sha256"],
            "build_manifest_sha256": refs["build_manifest"]["sha256"],
            "new_helper_sha256": refs["new_helper"]["sha256"],
            "new_helper_mode": refs["new_helper"]["mode"],
            "launcher_sha256": driver.EXPECTED_LAUNCHER_SHA256,
            "launcher_mode": refs["launcher"]["mode"],
            "launcher_identity": {"mode": "EXACT_BASELINE", "baseline_sha256": driver.EXPECTED_LAUNCHER_SHA256},
            "launcher_identity_mode": "EXACT_BASELINE",
            "synthetic_probe_elf_sha256": refs["synthetic_probe_elf"]["sha256"],
            "synthetic_probe_elf_mode": refs["synthetic_probe_elf"]["mode"],
        }
        review_path = root / "review.json"
        review_path.write_text(json.dumps(review))
        return candidate_path, review_path, review

    def test_actual_candidate_refuses_until_root_input_review_exists(self):
        capture_root = Path(__file__).resolve().parents[5]
        candidate = ROOT / "candidate.json"
        review = ROOT / "root-input-review-v3.json"
        if review.exists():
            self.skipTest("root review now exists; evaluate its exact approved pins")
        with self.assertRaisesRegex(driver.Refusal, "ARTIFACT_MISSING:.*root-input-review-v3.json"):
            driver.validate_reviewed_inputs(capture_root, candidate, review)

    def test_missing_future_review_refuses_without_creating_outputs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            candidate = root / "candidate.json"
            candidate.write_text(json.dumps({"schema": "phase-b-whole-helper-qualification-candidate-v3",
                "status": "DRAFT_V3_WAITING_FOR_ROOT_REVIEWED_INPUT_AND_EXECUTION",
                "execution_allowed": False}))
            with self.assertRaisesRegex(driver.Refusal, "ARTIFACT_MISSING:missing-review.json"):
                driver.validate_reviewed_inputs(root, candidate, root / "missing-review.json")
            self.assertEqual(sorted(p.name for p in root.iterdir()), ["candidate.json"])

    def test_valid_reviewed_input_set_is_preflight_only(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            candidate, review, doc = self.build_case(root)
            candidate_doc = json.loads(candidate.read_text())
            review_doc = json.loads(review.read_text())
            candidate_doc["launcher_sha256"] = doc["launcher"]["sha256"]
            candidate_doc["al2023_image_archive_sha256"] = doc["al2023_image_archive"]["sha256"]
            candidate_doc["python_overlay_manifest_sha256"] = doc["python_overlay_manifest"]["sha256"]
            candidate.write_text(json.dumps(candidate_doc, sort_keys=True))
            review_doc["candidate_sha256"] = hashlib.sha256(candidate.read_bytes()).hexdigest()
            review_doc["launcher_sha256"] = doc["launcher"]["sha256"]
            review_doc["launcher_identity"] = {"mode": "EXACT_BASELINE", "baseline_sha256": doc["launcher"]["sha256"]}
            review.write_text(json.dumps(review_doc))
            with (
                mock.patch.object(driver, "EXPECTED_LAUNCHER_SHA256", doc["launcher"]["sha256"]),
                mock.patch.object(driver, "EXPECTED_IMAGE_SHA256", doc["al2023_image_archive"]["sha256"]),
                mock.patch.object(driver, "EXPECTED_OVERLAY_SHA256", doc["python_overlay_manifest"]["sha256"]),
            ):
                result = driver.validate_reviewed_inputs(root, candidate, review)
            self.assertEqual(result["status"], "PHASE_B_REVIEWED_INPUTS_VALIDATED_PREFLIGHT_ONLY")
            self.assertFalse(result["execution_performed"])
            self.assertFalse(result["query_performed"])
            self.assertFalse(result["cloud_calls_performed"])
            self.assertEqual(result["new_helper"]["mode"], 0o755)
            self.assertEqual(result["launcher"]["mode"], 0o755)
            self.assertEqual(result["synthetic_probe_elf"]["mode"], 0o755)

    def test_explicit_root_review_accepts_source_identical_rebuilt_launcher_without_baseline_hash(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            candidate, review, doc = self.build_case(root)
            new_launcher_bytes = elf64_x86() + b"reproducible-relink"
            launcher_ref = put(root, "rebuilt-launcher.elf", new_launcher_bytes, 0o755)
            source_bytes = b"approved launcher source"
            source_ref = put(root, "src/bin/telemetry_limit_launcher.c", source_bytes)
            candidate_doc = json.loads(candidate.read_text())
            candidate_doc["al2023_image_archive_sha256"] = doc["al2023_image_archive"]["sha256"]
            candidate_doc["python_overlay_manifest_sha256"] = doc["python_overlay_manifest"]["sha256"]
            candidate.write_text(json.dumps(candidate_doc, sort_keys=True))
            review_doc = json.loads(review.read_text())
            attestation = {
                "schema": "phase-b-source-identical-launcher-build-v1",
                "status": "ROOT_REVIEWED_SOURCE_IDENTICAL_LAUNCHER_BUILD",
                "launcher_sha256": launcher_ref["sha256"],
                "launcher_source_path": source_ref["path"],
                "launcher_source_sha256": source_ref["sha256"],
                "source_generation_sha256": doc["source_generation"]["sha256"],
                "build_manifest_sha256": doc["build_manifest"]["sha256"],
                "build_receipt_sha256": "e" * 64,
            }
            attestation_path = root / "launcher-build-attestation.json"
            attestation_path.write_text(json.dumps(attestation, sort_keys=True))
            review_doc["launcher"] = launcher_ref
            review_doc["launcher_sha256"] = launcher_ref["sha256"]
            review_doc["launcher_mode"] = launcher_ref["mode"]
            review_doc["launcher_identity"] = {
                "mode": "ROOT_REVIEWED_SOURCE_IDENTICAL_REBUILD",
                "baseline_sha256": driver.EXPECTED_LAUNCHER_SHA256,
                "build_attestation": {
                    "path": attestation_path.name,
                    "bytes": attestation_path.stat().st_size,
                    "sha256": hashlib.sha256(attestation_path.read_bytes()).hexdigest(),
                },
            }
            review_doc["launcher_identity_mode"] = "ROOT_REVIEWED_SOURCE_IDENTICAL_REBUILD"
            review_doc["candidate_sha256"] = hashlib.sha256(candidate.read_bytes()).hexdigest()
            review.write_text(json.dumps(review_doc, sort_keys=True))
            with (
                mock.patch.object(driver, "EXPECTED_IMAGE_SHA256", doc["al2023_image_archive"]["sha256"]),
                mock.patch.object(driver, "EXPECTED_OVERLAY_SHA256", doc["python_overlay_manifest"]["sha256"]),
            ):
                result = driver.validate_reviewed_inputs(root, candidate, review)
            self.assertEqual(result["launcher"]["sha256"], launcher_ref["sha256"])
            self.assertEqual(result["launcher_identity_mode"],
                             "ROOT_REVIEWED_SOURCE_IDENTICAL_REBUILD")
            self.assertNotEqual(result["launcher"]["sha256"],
                                driver.EXPECTED_LAUNCHER_SHA256)

    def make_valid_review(self, root):
        candidate, review, doc = self.build_case(root)
        candidate_doc = json.loads(candidate.read_text())
        candidate_doc["launcher_sha256"] = doc["launcher"]["sha256"]
        candidate_doc["al2023_image_archive_sha256"] = doc["al2023_image_archive"]["sha256"]
        candidate_doc["python_overlay_manifest_sha256"] = doc["python_overlay_manifest"]["sha256"]
        candidate.write_text(json.dumps(candidate_doc, sort_keys=True))
        review_doc = json.loads(review.read_text())
        review_doc["candidate_sha256"] = hashlib.sha256(candidate.read_bytes()).hexdigest()
        review_doc["launcher_sha256"] = doc["launcher"]["sha256"]
        review_doc["launcher_identity"] = {"mode": "EXACT_BASELINE", "baseline_sha256": doc["launcher"]["sha256"]}
        review.write_text(json.dumps(review_doc, sort_keys=True))
        return candidate, review, doc

    def test_elf_refuses_0644_even_when_root_review_declares_that_mode(self):
        names = (
            ("new_helper", "new_helper_mode"),
            ("launcher", "launcher_mode"),
            ("synthetic_probe_elf", "synthetic_probe_elf_mode"),
        )
        for ref_name, mode_name in names:
            with self.subTest(ref=ref_name), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                candidate, review, doc = self.make_valid_review(root)
                ref = doc[ref_name]
                (root / ref["path"]).chmod(0o644)
                review_doc = json.loads(review.read_text())
                review_doc[ref_name]["mode"] = 0o644
                review_doc[mode_name] = 0o644
                review.write_text(json.dumps(review_doc, sort_keys=True))
                with (mock.patch.object(driver, "EXPECTED_LAUNCHER_SHA256", doc["launcher"]["sha256"]),
                      mock.patch.object(driver, "EXPECTED_IMAGE_SHA256", doc["al2023_image_archive"]["sha256"]),
                      mock.patch.object(driver, "EXPECTED_OVERLAY_SHA256", doc["python_overlay_manifest"]["sha256"])):
                    with self.assertRaisesRegex(driver.Refusal, "REVIEW_EXECUTABLE_MODE_REQUIRED:" + ref_name):
                        driver.validate_reviewed_inputs(root, candidate, review)

    def test_elf_refuses_mode_change_after_review(self):
        names = ("new_helper", "launcher", "synthetic_probe_elf")
        for ref_name in names:
            with self.subTest(ref=ref_name), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                candidate, review, doc = self.make_valid_review(root)
                (root / doc[ref_name]["path"]).chmod(0o644)
                with (mock.patch.object(driver, "EXPECTED_LAUNCHER_SHA256", doc["launcher"]["sha256"]),
                      mock.patch.object(driver, "EXPECTED_IMAGE_SHA256", doc["al2023_image_archive"]["sha256"]),
                      mock.patch.object(driver, "EXPECTED_OVERLAY_SHA256", doc["python_overlay_manifest"]["sha256"])):
                    with self.assertRaisesRegex(driver.Refusal, "REVIEW_MODE_MISMATCH:" + ref_name):
                        driver.validate_reviewed_inputs(root, candidate, review)

    def test_future_review_rejects_historical_helper_even_with_valid_elf_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            candidate, review, doc = self.build_case(root)
            helper_sha = doc["new_helper"]["sha256"]
            candidate_doc = json.loads(candidate.read_text())
            candidate_doc["historical_helper_sha256_excluded"] = helper_sha
            candidate_doc["launcher_sha256"] = doc["launcher"]["sha256"]
            candidate_doc["al2023_image_archive_sha256"] = doc["al2023_image_archive"]["sha256"]
            candidate_doc["python_overlay_manifest_sha256"] = doc["python_overlay_manifest"]["sha256"]
            candidate.write_text(json.dumps(candidate_doc, sort_keys=True))
            review_doc = json.loads(review.read_text())
            review_doc["candidate_sha256"] = hashlib.sha256(candidate.read_bytes()).hexdigest()
            review_doc["launcher_sha256"] = doc["launcher"]["sha256"]
            review_doc["launcher_identity"] = {"mode": "EXACT_BASELINE", "baseline_sha256": doc["launcher"]["sha256"]}
            review.write_text(json.dumps(review_doc))
            with (
                mock.patch.object(driver, "HISTORICAL_HELPER_SHA256", helper_sha),
                mock.patch.object(driver, "EXPECTED_LAUNCHER_SHA256", doc["launcher"]["sha256"]),
                mock.patch.object(driver, "EXPECTED_IMAGE_SHA256", doc["al2023_image_archive"]["sha256"]),
                mock.patch.object(driver, "EXPECTED_OVERLAY_SHA256", doc["python_overlay_manifest"]["sha256"]),
            ):
                with self.assertRaisesRegex(driver.Refusal, "HISTORICAL_HELPER_CANNOT_QUALIFY"):
                    driver.validate_reviewed_inputs(root, candidate, review)

    def test_review_rejects_non_x86_64_helper_elf(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            candidate, review, doc = self.build_case(root, helper=elf64_x86(machine=183))
            candidate_doc = json.loads(candidate.read_text())
            candidate_doc["launcher_sha256"] = doc["launcher"]["sha256"]
            candidate_doc["al2023_image_archive_sha256"] = doc["al2023_image_archive"]["sha256"]
            candidate_doc["python_overlay_manifest_sha256"] = doc["python_overlay_manifest"]["sha256"]
            candidate.write_text(json.dumps(candidate_doc, sort_keys=True))
            review_doc = json.loads(review.read_text())
            review_doc["candidate_sha256"] = hashlib.sha256(candidate.read_bytes()).hexdigest()
            review_doc["launcher_sha256"] = doc["launcher"]["sha256"]
            review_doc["launcher_identity"] = {"mode": "EXACT_BASELINE", "baseline_sha256": doc["launcher"]["sha256"]}
            review.write_text(json.dumps(review_doc))
            with (
                mock.patch.object(driver, "EXPECTED_LAUNCHER_SHA256", doc["launcher"]["sha256"]),
                mock.patch.object(driver, "EXPECTED_IMAGE_SHA256", doc["al2023_image_archive"]["sha256"]),
                mock.patch.object(driver, "EXPECTED_OVERLAY_SHA256", doc["python_overlay_manifest"]["sha256"]),
            ):
                with self.assertRaisesRegex(driver.Refusal, "ELF_X86_64_REQUIRED:new_helper"):
                    driver.validate_reviewed_inputs(root, candidate, review)

    def test_review_candidate_digest_mismatch_refuses(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            candidate, review, doc = self.build_case(root)
            candidate.write_text(candidate.read_text() + " ")
            with self.assertRaisesRegex(driver.Refusal, "ROOT_REVIEW_CANDIDATE_BINDING"):
                driver.validate_reviewed_inputs(root, candidate, review)

    def test_artifact_symlink_and_reserved_paths_refuse(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            target = root / "artifact"
            target.write_bytes(b"x")
            (root / "alias").symlink_to(target)
            with self.assertRaisesRegex(driver.Refusal, "ARTIFACT_SYMLINK"):
                driver._safe_regular(root, "alias")
            with self.assertRaisesRegex(driver.Refusal, "ARTIFACT_PATH_COMPONENT_REJECTED"):
                driver._safe_regular(root, "sealed-reserve/secret")


class FailurePreservationTests(unittest.TestCase):
    def test_failure_partial_tree_is_copied_with_sha_and_source_retained(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            scratch = root / "scratch"
            (scratch / "attempt" / "trace").mkdir(parents=True)
            body = b"committed-prefix-chunk\x00" * 31
            source = scratch / "attempt" / "trace" / "chunk-000.gtrace"
            source.write_bytes(body)
            output = root / "saved"
            rows = copy_failure_files([("attempt-1", scratch)], output)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["bytes"], len(body))
            self.assertEqual(rows[0]["sha256"], hashlib.sha256(body).hexdigest())
            self.assertEqual((output / rows[0]["path"]).read_bytes(), body)
            self.assertTrue(source.exists())

    def test_failure_preservation_rejects_symlink_and_capacity_without_partial_copy(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            scratch = root / "scratch"
            scratch.mkdir()
            (scratch / "body").write_bytes(b"12345")
            out = root / "saved"
            with self.assertRaisesRegex(ValueError, "BOUNDED_CAP"):
                copy_failure_files([("attempt", scratch)], out, max_bytes=4)
            self.assertFalse(out.exists())
            outside = root / "outside"
            outside.write_bytes(b"secret")
            (scratch / "link").symlink_to(outside)
            with self.assertRaisesRegex(ValueError, "SYMLINK"):
                copy_failure_files([("attempt", scratch)], out)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
