"""Pure tests for retired graph source mapping and publication review bindings."""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "runtime99_source_delta_v6_planner_v2_tests",
    HERE / "plan_runtime99_source_delta_v6_successor_v2.py",
)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC is not None and SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class PlannerV2PureTests(unittest.TestCase):
    def test_graph_docs_source_from_exact_beforeimage_and_keep_original_ref(self):
        written = [{"path": "gone/current.json", "bytes": 4, "sha256": "a" * 64}]
        beforeimages = [{"kind": "retired-document", "ref": {
            "path": "Q/retired/before.json", "bytes": 4, "sha256": "a" * 64,
        }}]
        resolved = MODULE.resolve_graph_document_sources(written, beforeimages)
        self.assertEqual(resolved, [{
            "archive_member": "proofs/v3-graph/document-01.json",
            "source_ref": beforeimages[0]["ref"],
            "original_ref": written[0],
            "beforeimage_kind": "retired-document",
        }])

    def test_graph_docs_without_matching_beforeimage_fail_closed(self):
        with self.assertRaisesRegex(MODULE.PlanError, "V3_GRAPH_BEFOREIMAGE_BODY_MISSING"):
            MODULE.resolve_graph_document_sources(
                [{"path": "gone/current.json", "bytes": 4, "sha256": "a" * 64}],
                [{"kind": "different", "ref": {
                    "path": "Q/retired/other.json", "bytes": 5, "sha256": "b" * 64,
                }}],
            )

    def test_actual_retired_v3_graph_refs_resolve_to_installer_beforeimages(self):
        cap = HERE.parents[1]
        terminal = __import__("json").loads((cap / (
            "Q/runtime99-bridge-cap-graph-issuer-v3/runs/"
            "aa2b08970f0545c28a60f2c354cbafbe/terminal.json"
        )).read_bytes())
        root = "Q/readiness-dispatch-native-reference-fix-v1/materialization-v1/beforeimages"
        beforeimages = []
        for row in terminal["written_refs"]:
            original_path = Path(row["path"])
            copy_path = f"{root}/{original_path.as_posix()}"
            body = (cap / copy_path).read_bytes()
            import hashlib
            self.assertEqual(len(body), row["bytes"])
            self.assertEqual(hashlib.sha256(body).hexdigest(), row["sha256"])
            beforeimages.append({"kind": "source-install-beforeimage", "ref": {
                "path": copy_path, "bytes": len(body),
                "sha256": hashlib.sha256(body).hexdigest(),
            }})
        resolved = MODULE.resolve_graph_document_sources(terminal["written_refs"], beforeimages)
        self.assertEqual(len(resolved), 6)
        self.assertEqual([row["original_ref"]["path"] for row in resolved],
                         [row["path"] for row in terminal["written_refs"]])
        self.assertTrue(all(row["source_ref"]["path"].startswith(root + "/")
                            for row in resolved))

    def test_publication_review_accepts_exact_v3_flat_binding(self):
        build = {"path": "build.json", "bytes": 2, "sha256": "a" * 64}
        freeze = {"path": "freeze.json", "bytes": 3, "sha256": "b" * 64}
        review = {"successor_build_manifest_sha256": build["sha256"],
                  "successor_source_freeze_sha256": freeze["sha256"],
                  "build_candidate_ref": build}
        self.assertTrue(MODULE.publication_review_binds(review, build, freeze))

    def test_publication_review_accepts_actual_v3_root_review(self):
        cap = HERE.parents[1]
        review = __import__("json").loads((cap /
            "Q/runtime99-native-build-rekey-v3/root-publication-review-v1.json").read_bytes())
        build = review["build_candidate_ref"]
        freeze = {"path": "evidence/source/freeze.json", "bytes": 15145652,
                  "sha256": review["successor_source_freeze_sha256"]}
        self.assertTrue(MODULE.publication_review_binds(review, build, freeze))

    def test_publication_review_accepts_exact_v4_prepared_ref_binding(self):
        build = {"path": "build.json", "bytes": 2, "sha256": "a" * 64}
        freeze = {"path": "freeze.json", "bytes": 3, "sha256": "b" * 64}
        review = {"prepared_ref": {
            "schema": "runtime99-native-build-rekey-v4-prepared-v1",
            "status": "ROOT_REVIEWED_INPUTS_VERIFIED_NOT_PUBLISHED",
            "successor_refs": {"build_candidate": build, "source_freeze": freeze},
        }}
        self.assertTrue(MODULE.publication_review_binds(review, build, freeze))

    def test_publication_review_rejects_mismatched_v4_prepared_ref(self):
        build = {"path": "build.json", "bytes": 2, "sha256": "a" * 64}
        freeze = {"path": "freeze.json", "bytes": 3, "sha256": "b" * 64}
        wrong_build = dict(build, sha256="c" * 64)
        review = {"prepared_ref": {
            "schema": "runtime99-native-build-rekey-v4-prepared-v1",
            "status": "ROOT_REVIEWED_INPUTS_VERIFIED_NOT_PUBLISHED",
            "successor_refs": {"build_candidate": wrong_build, "source_freeze": freeze},
        }}
        self.assertFalse(MODULE.publication_review_binds(review, build, freeze))


if __name__ == "__main__":
    unittest.main()
