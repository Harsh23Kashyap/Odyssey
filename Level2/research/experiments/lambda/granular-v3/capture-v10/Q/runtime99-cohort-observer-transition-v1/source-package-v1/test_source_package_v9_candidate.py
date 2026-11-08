from __future__ import annotations

import hashlib
import importlib.util
import json
import tarfile
import gzip
import io
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
CAP = HERE.parents[2]
SOURCE = HERE / "prepare_runtime99_source_package_v9_candidate.py"
spec = importlib.util.spec_from_file_location("runtime99_source_package_v9_candidate_test", SOURCE)
package = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(package)


class V9SourcePackageTests(unittest.TestCase):
    def test_v8_parent_is_replayed_from_actual_full_get_archive(self):
        refs = {
            "parent_v8_archive_ref": {"path": package.V8_ARCHIVE, "bytes": 105896037,
                                      "sha256": "f9b1a2614e57a2375648fdfceb603a872dceaa4d49162e4885d03da24aa235a0"},
            "parent_v8_manifest_ref": {"path": "Q/runtime99-source-delta-v1/package-v8-candidate/manifest-v8-candidate.json", "bytes": 6060, "sha256": "fc5cc88e1b77b1779e4a16a2745fce6e2a348cae52c77fd36997c26aaf69c632"},
            "parent_v8_local_audit_ref": {"path": "Q/runtime99-source-delta-v1/package-v8-candidate/local-audit-v8-candidate.json", "bytes": 29618, "sha256": "75a10c47ce1a6a4f976514312cf5b7074c219c0855f9e9dd25159e8e8bc6f140"},
            "parent_v8_descriptor_ref": {"path": "Q/runtime99-source-delta-v1/package-v8-candidate/descriptor-v8-candidate.json", "bytes": 1109, "sha256": "5dd27d099f729c26cbc43d3308cf067281e4ecb22dd5bccb1d7926c2d0cab632"},
            "parent_v8_input_manifest_ref": {"path": "Q/runtime99-source-delta-v1/package-v8-inputs/root-reviewed-input-manifest-v1.json", "bytes": 35976, "sha256": "f34a372233d6de19aa19e258e2b58bb7a9c0fe6f5e4d01c8f3a70875b40b58b9"},
            "parent_v8_closure_ref": {"path": package.V8_CLOSURE, "bytes": 64984, "sha256": "416fb627863202a8e40e0427d0d8b999d14a3fd6179d70a80b34263098188b62"},
            "parent_v8_root_review_ref": {"path": "Q/runtime99-source-delta-v1/package-v8-preservation-candidate/root-s3-preservation-review-v8.json", "bytes": 3940, "sha256": "80cecbd8d735ad82783359fa374574342c85773283bd261d2e00ed650dd3dfa4"},
        }
        module_ref, _, rows = package.verify_v8(CAP, refs)
        self.assertEqual(module_ref["path"], package.V8_PUBLISHER)
        self.assertEqual(len(rows[0][2]), 105896037)
        self.assertEqual(rows[0][1]["sha256"], refs["parent_v8_archive_ref"]["sha256"])
        self.assertEqual(len(rows), 11)  # seven parent refs, uploader, publisher, replay helper, finalizer

    def test_actual_five_native_bodies_bind_to_published_runtime99_build(self):
        build = json.loads((CAP / "evidence/build/history/manifest.json.2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b.json").read_bytes())
        rows = []
        lambda_dir = build["lambda_dir"]
        path_map = {
            "worker_package": build["worker_package_path"],
            "telemetry_layer": build["telemetry_layer_path"],
            "worker_elf": lambda_dir + "/bootstrap/bootstrap",
            "helper_elf": lambda_dir + "/telemetry-extension/bootstrap",
            "launcher_elf": str(package.PurePosixPath(lambda_dir).parent / "telemetry-limit-launcher"),
        }
        for role, path in path_map.items():
            raw = (CAP / path).read_bytes()
            member = package.NATIVE[role][2]
            rows.append({"role": role, "archive_member": member,
                         "ref": {"path": path, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()},
                         "mode": (CAP / path).stat().st_mode & 0o777})
        verified = package.verify_native(CAP, build, rows)
        self.assertEqual(len(verified), 5)
        self.assertEqual({row[0] for row in verified}, {value[2] for value in package.NATIVE.values()})
        wrong = [dict(row) for row in rows]
        wrong[0] = dict(wrong[0], mode=0)
        with self.assertRaisesRegex(package.PackageError, "NATIVE_IDENTITY"):
            package.verify_native(CAP, build, wrong)

    def test_archive_stream_checks_member_name_mode_hash_and_caps(self):
        data = b"source bytes"
        member = "source-delta/v9/python/example.py"
        row = {"archive_member": member, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
               "mode": 0o644, "body": data, "kind": "source"}
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tf:
            info = tarfile.TarInfo(member); info.size = len(data); info.mode = 0o644; info.mtime = 0
            tf.addfile(info, io.BytesIO(data))
        archive = gzip.compress(buf.getvalue(), compresslevel=9, mtime=0)
        self.assertEqual(package.verify_archive(archive, [row]), (1, len(data)))
        with self.assertRaisesRegex(package.PackageError, "ARCHIVE_MEMBER_HASH"):
            package.verify_archive(archive, [dict(row, sha256="0" * 64)])
        with self.assertRaisesRegex(package.PackageError, "PATH_RESERVED"):
            package.safe_rel("proofs/reserve/file")

    def test_missing_or_mutated_future_refs_refuse_without_output(self):
        self.assertFalse((CAP / package.OUTPUT_ARCHIVE).exists())
        with self.assertRaisesRegex(package.PackageError, "REF_SHAPE"):
            package.read_ref(CAP, {"path": package.V8_ARCHIVE})
        with self.assertRaisesRegex(package.PackageError, "REF_BYTES_CHANGED"):
            package.read_ref(CAP, {"path": package.V8_ARCHIVE, "bytes": 105896037,
                                   "sha256": "0" * 64}, 192 * 1024 * 1024)
        self.assertFalse((CAP / package.OUTPUT_ARCHIVE).exists())

    def test_package_limits_are_finite_and_separate_from_telemetry_limit(self):
        self.assertEqual(package.MAX_RAW, 384 * 1024 * 1024)
        self.assertEqual(package.MAX_ARCHIVE, 192 * 1024 * 1024)
        self.assertEqual(package.MAX_MEMBERS, 384)
        self.assertEqual(package.OUTPUT_ARCHIVE,
                         "Q/runtime99-cohort-observer-transition-v1/source-package-v1/runtime99-source-delta-v9-candidate.tar.gz")

    def test_t01_pretransition_source_bytes_and_receipt_are_actual_fixed_refs(self):
        freeze_ref, _, _ = package.actual_ref(CAP, package.T01_PRETRANSITION_FREEZE["path"], package.MAX_FILE)
        receipt_ref, _, _ = package.actual_ref(CAP, package.T01_PRETRANSITION_RECEIPT["path"], package.MAX_JSON)
        self.assertEqual(freeze_ref, package.T01_PRETRANSITION_FREEZE)
        self.assertEqual(receipt_ref, package.T01_PRETRANSITION_RECEIPT)

    def test_source_package_inputs_do_not_depend_on_successor_graph_pack(self):
        body = SOURCE.read_text()
        required_block = body.split("refs_needed = [", 1)[1].split("]", 1)[0]
        self.assertNotIn("graph_pack_descriptor_ref", required_block)
        self.assertNotIn("graph_pack_root_decision_ref", required_block)
        # The successor graph pack consumes this V9 closure, so it cannot be
        # required to construct the closure's own archive.
        self.assertEqual(package.INPUT_REL,
                         "Q/runtime99-cohort-observer-transition-v1/source-package-v1/package-input-manifest-v1.json")


if __name__ == "__main__":
    unittest.main()
