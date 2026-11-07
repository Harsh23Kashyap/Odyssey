import base64
import importlib.util
import json
import shutil
import tempfile
import uuid
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("materialize_output_role.py")
SPEC = importlib.util.spec_from_file_location("materialize_output_role", MODULE_PATH)
mat = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(mat)


def write_doc(root: Path, rel: str, doc: dict) -> dict:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(doc, sort_keys=True, indent=2) + "\n").encode()
    path.write_bytes(raw)
    return {"path": rel, "bytes": len(raw), "sha256": mat.sha_bytes(raw)}


class MaterializerTests(unittest.TestCase):
    def test_real_w12_t7_inputs_prepare_two_functions_without_index(self):
        candidate = mat._verify_current_w_inputs(mat.CAP)
        self.assertEqual(candidate["status"], "PREPARED_NOT_DEPLOYED_PENDING_REAL_READBACKS_AND_ROOT_REVIEW")
        self.assertEqual([x["memory_mb"] for x in candidate["function_candidates"]], [1769, 10240])
        self.assertIsNone(candidate["deployment_index_ref"])
        self.assertIsNone(candidate["published_function_configuration_readbacks_ref"])
        self.assertEqual(candidate["qualification_inputs"]["scope"],
                         "W12_LOCAL_FUNCTIONAL_ONLY_PLUS_SEPARATE_T7_LOCAL_T01_SF1_FUNCTIONAL_ONLY")
        self.assertFalse(candidate["claims"]["function_created"])
        self.assertFalse(candidate["claims"]["function_invoked"])

    def test_finalize_without_actual_readbacks_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "OUTPUT_LIVE_READBACKS_REQUIRED"):
            mat.validate_live_readbacks(mat.CAP, {}, index_ref=None, readbacks_ref=None, root_review_ref=None)

    def test_finalize_runs_unchanged_strict_loader_in_isolated_root_with_synthetic_readbacks(self):
        # This proves document/schema integration only. The fake readbacks and
        # review are temporary test inputs, not deployment evidence or authority.
        root = mat.CAP
        candidate = mat._verify_current_w_inputs(root)
        output_id = candidate["output_worker_identity"]
        package_sha = output_id["package_ref"]["sha256"]
        code_sha = base64.b64encode(bytes.fromhex(package_sha)).decode()
        prefix = candidate["function_candidates"][0]["function_name"].rsplit("-m", 1)[0]
        functions, captures = [], []
        for proposed in candidate["function_candidates"]:
            memory = proposed["memory_mb"]
            name = proposed["function_name"]
            config = dict(proposed["configuration_template"])
            config.update({"CodeSha256": code_sha, "Version": "7", "State": "Active",
                           "LastUpdateStatus": "Successful"})
            config["Layers"] = [{"Arn": arn, "CodeSize": 1024}
                                 for arn in config.get("Layers", [])]
            tags = dict(proposed["ownership_tags"])
            row = {"role": "output", "memory_mb": memory, "function_name": name, "version": "7",
                   "configuration": config, "tags": tags, "package_sha256": package_sha,
                   "source_freeze_sha256": output_id["source_manifest_ref"]["sha256"],
                   "build_manifest_sha256": output_id["role_build_binding_ref"]["sha256"],
                   "telemetry_layer_sha256": output_id["layer_ref"]["sha256"],
                   "telemetry_layer_arn": candidate["main_identity"]["telemetry_layer_arn"]}
            functions.append(row)
            captures.append({"memory_mb": memory, "function_name": name, "version": "7",
                             "configuration": config, "tags": tags})
        index = {"schema_version": 1, "status": "OUTPUT_ROLE_LIVE_METADATA_CAPTURED", "role": "output",
                 "function_prefix": prefix,
                 "source_freeze_sha256": output_id["source_manifest_ref"]["sha256"],
                 "build_manifest_sha256": output_id["role_build_binding_ref"]["sha256"],
                 "package_sha256": package_sha,
                 "telemetry_layer_sha256": output_id["layer_ref"]["sha256"],
                 "telemetry_layer_arn": candidate["main_identity"]["telemetry_layer_arn"],
                 "catalog_sha256": output_id["output_cell_catalog_sha256"],
                 "fixture_catalog_sha256": output_id["fixture_catalog_ref"]["sha256"],
                 "account": candidate["account"], "region": candidate["region"],
                 "main_identity": candidate["main_identity"], "functions": functions}
        out = root / mat.OUT
        scratch = Path(tempfile.mkdtemp(prefix="synthetic-readbacks-", dir=out))
        final_parent = out / "finalized"
        final_parent.mkdir(parents=True, exist_ok=True)
        destination = final_parent / ("synthetic-" + uuid.uuid4().hex)
        try:
            scratch_rel = scratch.relative_to(root).as_posix()
            candidate_ref = write_doc(root, f"{scratch_rel}/candidate.json", candidate)
            index_ref = write_doc(root, f"{scratch_rel}/index.json", index)
            readbacks = {"schema": "current-output-role-getfunction-readbacks-v1",
                         "status": "CAPTURED_GET_FUNCTION_CONFIGURATION_AND_TAGS",
                         "account": candidate["account"], "region": candidate["region"],
                         "function_invocation_count": 0, "index_ref": index_ref,
                         "functions": captures}
            readbacks_ref = write_doc(root, f"{scratch_rel}/readbacks.json", readbacks)
            review = {"schema": "current-output-role-live-readback-review-v1",
                      "status": "ROOT_REVIEWED_CURRENT_OUTPUT_ROLE_READBACKS",
                      "candidate_sha256": candidate_ref["sha256"],
                      "index_ref": index_ref, "readbacks_ref": readbacks_ref}
            review_ref = write_doc(root, f"{scratch_rel}/review.json", review)
            final = mat.finalize(root, candidate_ref, index_ref=index_ref,
                                 readbacks_ref=readbacks_ref, root_review_ref=review_ref,
                                 destination=destination)
            self.assertEqual(final["status"], "STRICT_WORKER_ROLE_LOADER_PASSED_NOT_INVOKED")
            self.assertEqual(final["function_invocation_count"], 0)
            role_ref = final["role_manifest_ref"]
            self.assertTrue((root / role_ref["path"]).is_file())
            self.assertEqual(json.loads((root / role_ref["path"]).read_text())["status"], "QUALIFIED_OUTPUT_ONLY")
            self.assertFalse(final["campaign_admission"])
            self.assertFalse(final["deployment_authorized"])
        finally:
            if destination.exists():
                shutil.rmtree(destination)
            shutil.rmtree(scratch)

    def test_finalize_rejects_missing_or_drifted_pinned_loader_dependency(self):
        candidate = mat._verify_current_w_inputs(mat.CAP)
        evidence = candidate["evidence_refs"]
        candidate["evidence_refs"] = [row for row in evidence if row["path"] != mat.WORKER_ROLES_REL]
        with self.assertRaisesRegex(ValueError, "OUTPUT_LOADER_DEPENDENCY_NOT_PINNED"):
            mat._validate_pinned_loader_dependencies(mat.CAP, candidate)

    def _candidate_and_readback_docs(self, root: Path):
        package = "3a" * 32
        source = "11" * 32
        build = "22" * 32
        layer = "33" * 32
        arn = "arn:aws:lambda:us-west-1:356764711652:layer:test:1"
        main = {"source_freeze_sha256": "44" * 32, "build_manifest_sha256": "55" * 32,
                "worker_package_sha256": "66" * 32, "telemetry_layer_sha256": layer,
                "telemetry_layer_arn": arn}
        plan = {"campaign_id": "test-campaign", "functions": []}
        for memory in mat.MEMORIES:
            name = f"output-test-m{memory}"
            conf = {"FunctionName": name, "Runtime": "provided.al2023", "Role": "role",
                    "Handler": "bootstrap", "Timeout": 900, "MemorySize": memory,
                    "Architectures": ["x86_64"], "EphemeralStorage": {"Size": 10240},
                    "Environment": {"Variables": {"BUILD_ID": package}}, "Layers": [arn]}
            plan["functions"].append({"memory_mb": memory, "function_name": name,
                                      "create_function_configuration_template": conf})
        candidate = {"schema": "current-output-role-deployment-candidate-v1",
            "status": "PREPARED_NOT_DEPLOYED_PENDING_REAL_READBACKS_AND_ROOT_REVIEW",
            "campaign_id": "test-campaign", "account": "356764711652", "region": "us-west-1",
            "profile": "test", "main_identity": main,
            "output_worker_identity": {"source_manifest_ref": {"sha256": source},
                "build_manifest_ref": {"sha256": build}, "role_build_binding_ref": {"sha256": build},
                "package_ref": {"sha256": package}, "layer_ref": {"sha256": layer},
                "output_cell_catalog_sha256": "77" * 32},
            "function_candidates": mat._function_candidates(plan, build, source)}
        code_sha = base64.b64encode(bytes.fromhex(package)).decode()
        prefix = "output-test"
        rows = []
        captures = []
        for row in candidate["function_candidates"]:
            memory, name = row["memory_mb"], row["function_name"]
            conf = dict(row["configuration_template"])
            conf["CodeSha256"] = code_sha
            conf["Version"] = "7"
            tags = row["ownership_tags"]
            rows.append({"role": "output", "memory_mb": memory, "function_name": name, "version": "7",
                         "configuration": conf, "tags": tags, "package_sha256": package,
                         "source_freeze_sha256": source, "build_manifest_sha256": build,
                         "telemetry_layer_sha256": layer})
            captures.append({"memory_mb": memory, "function_name": name, "version": "7",
                             "configuration": conf, "tags": tags})
        index = {"status": "OUTPUT_ROLE_LIVE_METADATA_CAPTURED", "role": "output",
                 "function_prefix": prefix, "source_freeze_sha256": source,
                 "build_manifest_sha256": build, "package_sha256": package,
                 "telemetry_layer_sha256": layer, "main_identity": main, "functions": rows,
                 "catalog_sha256": candidate["output_worker_identity"]["output_cell_catalog_sha256"]}
        index_ref = write_doc(root, "index.json", index)
        readbacks = {"schema": "current-output-role-getfunction-readbacks-v1",
                     "status": "CAPTURED_GET_FUNCTION_CONFIGURATION_AND_TAGS",
                     "account": candidate["account"], "region": candidate["region"],
                     "function_invocation_count": 0, "index_ref": index_ref, "functions": captures}
        readback_ref = write_doc(root, "readbacks.json", readbacks)
        review = {"schema": "current-output-role-live-readback-review-v1",
                  "status": "ROOT_REVIEWED_CURRENT_OUTPUT_ROLE_READBACKS",
                  "candidate_sha256": mat.sha_bytes((json.dumps(candidate, sort_keys=True, indent=2) + "\n").encode()),
                  "index_ref": index_ref, "readbacks_ref": readback_ref}
        review_ref = write_doc(root, "review.json", review)
        return candidate, index_ref, readback_ref, review_ref

    def test_readback_configuration_identity_drift_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            candidate, index_ref, readback_ref, review_ref = self._candidate_and_readback_docs(root)
            readbacks = json.loads((root / "readbacks.json").read_text())
            readbacks["functions"][0]["configuration"]["CodeSha256"] = "wrong"
            readback_ref = write_doc(root, "readbacks.json", readbacks)
            review = json.loads((root / "review.json").read_text())
            review["readbacks_ref"] = readback_ref
            review_ref = write_doc(root, "review.json", review)
            with self.assertRaisesRegex(ValueError, "OUTPUT_INDEX_READBACK_BYTES_MISMATCH|OUTPUT_FUNCTION_CONFIGURATION_DRIFT"):
                mat.validate_live_readbacks(root, candidate, index_ref=index_ref,
                    readbacks_ref=readback_ref, root_review_ref=review_ref)

    def test_review_must_bind_exact_immutable_index_and_readback_refs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            candidate, index_ref, readback_ref, review_ref = self._candidate_and_readback_docs(root)
            review = json.loads((root / "review.json").read_text())
            review["index_ref"] = {**index_ref, "sha256": "00" * 32}
            review_ref = write_doc(root, "review.json", review)
            with self.assertRaisesRegex(ValueError, "OUTPUT_READBACK_REVIEW_BINDING"):
                mat.validate_live_readbacks(root, candidate, index_ref=index_ref,
                    readbacks_ref=readback_ref, root_review_ref=review_ref)

    def test_aws_getfunction_layer_objects_are_compared_by_arn_and_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            candidate, index_ref, readback_ref, review_ref = self._candidate_and_readback_docs(root)
            index = json.loads((root / "index.json").read_text())
            readbacks = json.loads((root / "readbacks.json").read_text())
            for rows in (index["functions"], readbacks["functions"]):
                for row in rows:
                    config = row["configuration"]
                    config["Layers"] = [{"Arn": arn, "CodeSize": 1234}
                                         for arn in config["Layers"]]
            index_ref = write_doc(root, "index.json", index)
            readbacks["index_ref"] = index_ref
            readback_ref = write_doc(root, "readbacks.json", readbacks)
            review = json.loads((root / "review.json").read_text())
            review["index_ref"] = index_ref
            review["readbacks_ref"] = readback_ref
            review_ref = write_doc(root, "review.json", review)
            got_index, got_readbacks, _ = mat.validate_live_readbacks(
                root, candidate, index_ref=index_ref, readbacks_ref=readback_ref,
                root_review_ref=review_ref)
            self.assertEqual(got_index["functions"][0]["configuration"]["Layers"],
                             [{"Arn": "arn:aws:lambda:us-west-1:356764711652:layer:test:1", "CodeSize": 1234}])
            self.assertEqual(got_readbacks["functions"][0]["configuration"]["Layers"],
                             got_index["functions"][0]["configuration"]["Layers"])

    def test_published_version_zero_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            candidate, index_ref, readback_ref, review_ref = self._candidate_and_readback_docs(root)
            index = json.loads((root / "index.json").read_text())
            readbacks = json.loads((root / "readbacks.json").read_text())
            for row in index["functions"]:
                row["version"] = "0"
                row["configuration"]["Version"] = "0"
            for row in readbacks["functions"]:
                row["version"] = "0"
                row["configuration"]["Version"] = "0"
            index_ref = write_doc(root, "index.json", index)
            readbacks["index_ref"] = index_ref
            readback_ref = write_doc(root, "readbacks.json", readbacks)
            review = json.loads((root / "review.json").read_text())
            review["index_ref"] = index_ref
            review["readbacks_ref"] = readback_ref
            review_ref = write_doc(root, "review.json", review)
            with self.assertRaisesRegex(ValueError, "OUTPUT_FUNCTION_VERSION_OR_NAME"):
                mat.validate_live_readbacks(root, candidate, index_ref=index_ref,
                    readbacks_ref=readback_ref, root_review_ref=review_ref)


if __name__ == "__main__":
    unittest.main(verbosity=2)
