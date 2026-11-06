import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = next(p for p in HERE.parents if (p / "python/record_command.py").is_file())
spec = importlib.util.spec_from_file_location("publish_native_epoch", HERE / "publish_native_epoch.py")
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)


def write(root: Path, rel: str, raw: bytes) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return path


def ref(rel: str, raw: bytes) -> dict:
    return {"path": rel, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


class NativeEpochPublisherTests(unittest.TestCase):
    def test_default_cli_is_read_only_and_does_not_create_root(self):
        with tempfile.TemporaryDirectory() as temp:
            absent = Path(temp) / "not-created"
            proc = subprocess.run([sys.executable, "-B", str(HERE / "publish_native_epoch.py"),
                                   "--root", str(absent)], capture_output=True, check=True)
            self.assertEqual(json.loads(proc.stdout)["status"], "DRY_RUN_NO_MUTATION")
            self.assertFalse(absent.exists())

    def test_rekey_matches_existing_schema5_helper_and_preserves_native_fields(self):
        helper = publisher._load_rekey(ROOT)
        parent = {"schema_version": 5, "source_freeze_sha256": "a" * 64,
                  "verified_source_identity_sha256": "native-source-id",
                  "package_sha256": "worker", "telemetry_layer_sha256": "layer",
                  "bootstrap_sha256": "bootstrap", "extension_sha256": "helper",
                  "launcher_sha256": "launcher", "build_toolchain": {"host": "linux"}}
        parent_raw = json.dumps(parent, sort_keys=True).encode()
        args = (parent, parent_raw, "a" * 64, "b" * 64, "c" * 64)
        raw, provenance = helper.derive_build(*args)
        result = json.loads(raw)
        self.assertEqual({k for k in result if result.get(k) != parent.get(k)}, publisher.REKEY_FIELDS)
        self.assertEqual(result["package_sha256"], parent["package_sha256"])
        self.assertEqual(result["build_toolchain"], parent["build_toolchain"])
        self.assertEqual(provenance["canonical_files_written"], False)

    def fixture(self, root: Path):
        gate_source = b'''import json\nfrom pathlib import Path\nCANDIDATE_PATH="evidence/candidate.json"\nREVIEW_PATH="evidence/review.json"\nAUTHORITY_PATH="evidence/authority.json"\nOLD_GATE_PATH="evidence/old-gate.py"\ndef verify(root, allocation):\n    data=json.loads((Path(root)/"evidence/build/manifest.json").read_bytes())\n    if data.get("marker") != "proposed": raise ValueError("PROPOSED_BUILD_REQUIRED")\n    if (Path(root)/"src/pinned.txt").read_bytes() != b"pinned-source": raise ValueError("SOURCE_MEMBER_REQUIRED")\n    return {"status":"QUALIFIED_NATIVE_READINESS_SOURCE_TRANSITION","campaign_admission":False,"deployment_authorized":False}\n'''
        source = b"pinned-source"
        gate_path = write(root, publisher.GATE_REL, gate_source)
        write(root, "src/pinned.txt", source)
        freeze = {"artifacts": [ref(publisher.GATE_REL, gate_source), ref("src/pinned.txt", source)]}
        write(root, publisher.FREEZE_REL, (json.dumps(freeze, sort_keys=True) + "\n").encode())
        old_build = b'{"marker":"old"}\n'
        write(root, publisher.BUILD_REL, old_build)
        write(root, publisher.ALLOCATION_REL, b'{"scope":[]}\n')
        docs = {
            "evidence/candidate.json": b'{"schema":"candidate"}\n',
            "evidence/review.json": b'{"schema":"review"}\n',
            "evidence/authority.json": b'{"schema":"authority"}\n',
            "evidence/old-gate.py": b"# immutable parent gate\n",
        }
        docs[publisher.REKEY_REL] = (ROOT / publisher.REKEY_REL).read_bytes()
        refs = []
        for rel, raw in docs.items():
            write(root, rel, raw)
            refs.append(ref(rel, raw))
        return gate_path, old_build, refs

    def test_isolated_gate_verifies_proposed_build_without_touching_canonical_build(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "capture"
            root.mkdir()
            gate_path, old_build, refs = self.fixture(root)
            proposed = b'{"marker":"proposed"}\n'
            result = publisher.verify_in_isolated_root(root, None, proposed, refs, {"scope": []})
            self.assertEqual(result["status"], "ISOLATED_FULL_NATIVE_SOURCE_GATE_PASSED_NOT_PUBLISHED")
            self.assertEqual((root / publisher.BUILD_REL).read_bytes(), old_build)
            self.assertEqual((root / publisher.GATE_REL).read_bytes(), gate_path.read_bytes())

    def test_isolated_gate_rejects_wrong_proposed_build_and_preserves_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "capture"
            root.mkdir()
            self.fixture(root)
            before = (root / "src/pinned.txt").read_bytes()
            with self.assertRaisesRegex(ValueError, "PROPOSED_BUILD_REQUIRED"):
                publisher.verify_in_isolated_root(root, None, b'{"marker":"wrong"}\n', [], {"scope": []})
            self.assertEqual((root / "src/pinned.txt").read_bytes(), before)
            self.assertEqual((root / publisher.BUILD_REL).read_bytes(), b'{"marker":"old"}\n')

    def test_freeze_member_hash_drift_refused_before_gate_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "capture"
            root.mkdir()
            self.fixture(root)
            (root / "src/pinned.txt").write_bytes(b"change-source")
            with self.assertRaisesRegex(ValueError, "STAGING_SOURCE_HASH_DRIFT:src/pinned.txt"):
                publisher.verify_in_isolated_root(root, None, b'{"marker":"proposed"}\n', [], {"scope": []})

    def test_freeze_path_traversal_and_duplicate_members_refused(self):
        with self.assertRaisesRegex(ValueError, "UNSAFE_RELATIVE_PATH"):
            publisher._source_rows({"artifacts": [{"path": "../outside", "bytes": 0, "sha256": "0"*64}]})
        with self.assertRaisesRegex(ValueError, "UNSAFE_RELATIVE_PATH"):
            publisher._safe_relative("evidence/sealed-reserve/opaque.json")
        with self.assertRaisesRegex(ValueError, "UNSAFE_RELATIVE_PATH"):
            publisher._safe_relative("evidence/sealed/opaque.json")
        row = {"path": "src/file", "bytes": 0, "sha256": hashlib.sha256(b"").hexdigest()}
        with self.assertRaisesRegex(ValueError, "FREEZE_ROW_IDENTITY"):
            publisher._source_rows({"artifacts": [row, row]})

    def test_referenced_symlink_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "capture"
            root.mkdir()
            self.fixture(root)
            outside = root.parent / "outside.txt"
            outside.write_bytes(b"outside")
            link = root / "src/link.txt"
            link.symlink_to(outside)
            with self.assertRaisesRegex(ValueError, "SYMLINK_PATH:src/link.txt"):
                publisher._stage_link(root, root.parent / "stage", "src/link.txt")

    def test_parent_review_successor_aliases_are_not_staged_as_active_refs(self):
        def fake_ref(path, char):
            return {"path": path, "bytes": 1, "sha256": char * 64}

        active_freeze = fake_ref("evidence/source/objects/" + "a"*64, "a")
        active_build = fake_ref("evidence/source/objects/" + "b"*64, "b")
        active_index = fake_ref("evidence/index.json", "c")
        successor_freeze = fake_ref(publisher.FREEZE_REL, "d")
        successor_build = fake_ref(publisher.BUILD_REL, "e")
        native_ref = fake_ref("evidence/native.json", "f")
        native_result = fake_ref("evidence/native-result.json", "1")
        archive = fake_ref("evidence/archive-closure.json", "2")
        contract = fake_ref("python/contract.json", "3")
        approval = fake_ref("python/approval.json", "4")
        old_freeze = fake_ref("evidence/source/objects/" + "5"*64, "5")
        old_build = fake_ref("evidence/source/objects/" + "6"*64, "6")
        runtime = {name: fake_ref("runtime/" + name, str(i))
                   for i, name in enumerate(("worker_package", "telemetry_layer", "worker", "helper", "launcher"), 1)}
        parent_auth_ref = fake_ref("evidence/old-authority.json", "7")
        parent_review_ref = fake_ref("evidence/old-review.json", "8")
        authority = {"parent_native_authority": parent_auth_ref,
            "parent_transition_review": parent_review_ref,
            "active_freeze": active_freeze, "active_build": active_build,
            "active_index": active_index, "original_budget_contract": contract,
            "original_budget_approval": approval}
        candidate = {"refs": {"contract": contract, "approval": approval,
            "qualified_native_receipt": native_ref, "native_result": native_result,
            "full_archive": archive, "active_freeze": active_freeze,
            "active_build": active_build, "active_index": active_index,
            "successor_freeze": successor_freeze, "successor_build": successor_build}}
        parent_authority = {"parent_freeze": old_freeze, "parent_build": old_build,
            "native_v3_qualification": native_ref, "native_v3_verifier_result": native_result,
            "full_archive_closure": archive, "runtime_artifacts": runtime}
        parent_review = {"parent_freeze": old_freeze, "parent_build": old_build,
            "native_v3_qualification": native_ref, "native_v3_verifier_result": native_result,
            "full_archive_closure": archive,
            # These are historical canonical aliases and are not read by the gate.
            "successor_freeze": fake_ref(publisher.FREEZE_REL, "9"),
            "successor_build": fake_ref(publisher.BUILD_REL, "0")}

        class FakeGate:
            AUTHORITY_PATH = "evidence/current-authority.json"
            def _ref_for(self, _root, path):
                return fake_ref(path, "a")
            def read_json(self, _root, ref_value, _cap):
                return {parent_auth_ref["path"]: parent_authority,
                        parent_review_ref["path"]: parent_review}[ref_value["path"]]

        refs = publisher._gate_dependency_refs(Path("."), FakeGate(), authority, candidate,
            fake_ref("evidence/candidate.json", "b"), fake_ref("evidence/review.json", "c"))
        by_path = {row["path"]: row for row in refs}
        self.assertEqual(by_path[publisher.FREEZE_REL], successor_freeze)
        self.assertEqual(by_path[publisher.BUILD_REL], successor_build)

    def test_publish_action_inputs_exclude_manifest_output_and_include_publisher_recipe(self):
        initial = {"candidate_ref": {"path": "evidence/candidate.json"},
            "review_ref": {"path": "evidence/review.json"},
            "isolated_verification": {"gate_result": {"binding": {"proof_refs": [
                {"path": publisher.BUILD_REL}, {"path": publisher.FREEZE_REL},
                {"path": "evidence/native.json"}]}}}}
        inputs = {str(path) for path in publisher._publish_action_inputs(Path("/capture"), initial)}
        self.assertNotIn("/capture/" + publisher.BUILD_REL, inputs)
        self.assertIn("/capture/" + publisher.PUBLISHER_REL, inputs)
        self.assertIn("/capture/" + publisher.FREEZE_REL, inputs)

    def test_publish_runs_only_under_campaign_lock(self):
        class FakeCampaign:
            def __init__(self):
                self.entered = False
            @contextmanager
            def campaign_lock(self, _root):
                self.entered = True
                yield
        campaign = FakeCampaign()
        self.assertEqual(publisher._under_campaign_lock(campaign, Path("/capture"), lambda: "ok"), "ok")
        self.assertTrue(campaign.entered)


if __name__ == "__main__":
    unittest.main()
