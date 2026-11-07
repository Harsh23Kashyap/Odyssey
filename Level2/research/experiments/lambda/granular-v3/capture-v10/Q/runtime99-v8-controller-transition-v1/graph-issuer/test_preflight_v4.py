from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import subprocess
import sys
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("v8_graph_preflight_v4_tested", HERE / "preflight_v4.py")
assert SPEC and SPEC.loader
preflight = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(preflight)


def put(root: Path, rel: str, raw: bytes) -> dict:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return {"path": rel, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def jbytes(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True) + "\n").encode()


class PreflightTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.old = (preflight.CONTROLLER, preflight.RUNTIME,
                    preflight.V8_CANDIDATE, preflight.V8_REVIEW,
                    preflight.NATIVE_PARENT_BUILD, preflight.CONTROLLER_SNAPSHOT)
        controller = {
            "source_freeze_ref": put(self.root, "controller/freeze.json", b"freeze"),
            "build_manifest_ref": put(self.root, "controller/build.json", b"build"),
        }
        runtime_index = put(self.root, "runtime/index.json", b"index")
        candidate = put(self.root, "v8/candidate.json", jbytes({
            "schema": "t7-w-output-role-operator-map-controller-source-candidate-v8",
            "status": "ISOLATED_Q_SOURCE_CANDIDATE_AWAITING_ROOT_REVIEW"}))
        review = put(self.root, "v8/review.json", jbytes({
            "schema": "root-v8-controller-source-review-v1",
            "status": "FOURTEEN_CANDIDATE_ROWS_AND_BOTH_117_TEST_SUITES_VERIFIED_NOT_INSTALLED",
            "manifest": candidate, "campaign_admission": False,
            "deployment_authorized": False}))
        preflight.CONTROLLER = controller
        preflight.CONTROLLER_SNAPSHOT = controller
        preflight.RUNTIME = {"freeze_sha256": "runtime-freeze", "build_sha256": "runtime-build",
                             "index": runtime_index, "worker_sha256": "worker",
                             "layer_sha256": "layer", "function_prefix": "prefix"}
        preflight.V8_CANDIDATE = candidate
        preflight.V8_REVIEW = review
        native_parent = {
            "source_freeze_sha256": "old-freeze", "package_sha256": "pkg",
            "telemetry_layer_sha256": "layer", "bootstrap_sha256": "boot",
            "extension_sha256": "helper", "launcher_sha256": "launcher",
            "remote_trace_memory_identity": {"memory": 64}, "build_toolchain": "toolchain",
            "architecture": "x86_64", "bootstrap_build_profile": "release",
            "extension_build_profile": "release", "extension_profile_override": None,
            "extension_payload_install_path": "/opt/extensions", "launcher_rlimit_as_bytes": 1024,
            "lambda_dir": "native/lambda", "worker_package_path": "native/worker.zip",
            "telemetry_layer_path": "native/layer.zip",
        }
        parent_raw = jbytes(native_parent)
        parent_ref = put(self.root,
                         "evidence/build/history/manifest.json.native-parent.json", parent_raw)
        preflight.NATIVE_PARENT_BUILD = parent_ref
        predecessor_path = "evidence/build/history/manifest.json." + controller["build_manifest_ref"]["sha256"] + ".json"
        put(self.root, predecessor_path, b"build")
        self.native_parent = native_parent

    def tearDown(self) -> None:
        (preflight.CONTROLLER, preflight.RUNTIME,
         preflight.V8_CANDIDATE, preflight.V8_REVIEW,
         preflight.NATIVE_PARENT_BUILD, preflight.CONTROLLER_SNAPSHOT) = self.old
        self.tmp.cleanup()

    def successor_build(self, freeze_ref: dict) -> tuple[dict, bytes]:
        build = dict(self.native_parent)
        build["source_freeze_sha256"] = freeze_ref["sha256"]
        build["previous_build_manifest_sha256"] = preflight.NATIVE_PARENT_BUILD["sha256"]
        build["controller_transition"] = {
            "authority_sha256": "c" * 64,
            "parent_build_sha256": preflight.NATIVE_PARENT_BUILD["sha256"],
        }
        raw = jbytes(build)
        return build, raw

    def native_artifact_rows(self) -> list[dict]:
        p = self.native_parent
        return [
            {"role": "worker_package", "path": p["worker_package_path"], "bytes": 10, "sha256": p["package_sha256"]},
            {"role": "telemetry_layer", "path": p["telemetry_layer_path"], "bytes": 11, "sha256": p["telemetry_layer_sha256"]},
            {"role": "worker_elf", "path": p["lambda_dir"] + "/bootstrap/bootstrap", "bytes": 12, "sha256": p["bootstrap_sha256"]},
            {"role": "helper_elf", "path": p["lambda_dir"] + "/telemetry-extension/bootstrap", "bytes": 13, "sha256": p["extension_sha256"]},
            {"role": "launcher_elf", "path": "native/telemetry-limit-launcher", "bytes": 14, "sha256": p["launcher_sha256"]},
        ]

    def action_snapshots(self, action_id: str, refs: dict) -> None:
        keys = (
            "metadata_publisher_input_manifest_ref", "metadata_publisher_source_ref",
            "metadata_publisher_root_review_ref", "source_contract_ref",
            "source_transition_candidate_ref", "source_transition_root_review_ref",
            "strict_source_result_ref", "successor_freeze_ref",
            "successor_build_candidate_ref", "source_closure_ref",
        )
        snapshots = [{"path": str((self.root / refs[key]["path"]).resolve()),
                      "sha256": refs[key]["sha256"]} for key in keys]
        put(self.root, f"evidence/actions/{action_id}/input-snapshots.json", jbytes(snapshots))

    def publisher_provenance(self, refs: dict, action_id: str, operation: str,
                             result_status: str) -> dict:
        input_ref = put(self.root, preflight.EXACT_ORIGINS["metadata_publisher_input_manifest_ref"],
                        jbytes({"schema": "runtime99-build-rekey-v4-input-ref-manifest-v1",
                                "status": "ROOT_REVIEWED_RUNTIME99_BUILD_REKEY_V4_INPUT_REFS",
                                "reviewed_by": "root"}))
        source_ref = put(self.root, preflight.EXACT_ORIGINS["metadata_publisher_source_ref"], b"publisher-v5")
        refs["metadata_publisher_input_manifest_ref"] = input_ref
        refs["metadata_publisher_source_ref"] = source_ref
        preflight_doc = {
            "status": "RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_READY_NOT_PUBLISHED",
            "input_manifest_ref": input_ref, "publisher_ref": source_ref,
            "source_contract_ref": refs["source_contract_ref"],
            "source_candidate_ref": refs["source_transition_candidate_ref"],
            "source_transition_review_ref": refs["source_transition_root_review_ref"],
            "strict_source_result_ref": refs["strict_source_result_ref"],
            "source_freeze_ref": refs["successor_freeze_ref"],
            "build_candidate_ref": refs["successor_build_candidate_ref"],
            "predecessor_closure_ref": refs["source_closure_ref"],
            "fresh_native_build_performed": False, "campaign_admission": False,
            "deployment_authorized": False, "query_invoked": False, "reserve_opened": False,
        }
        preflight_ref = put(self.root, preflight.EXACT_ORIGINS["metadata_preflight_result_ref"],
                            jbytes(preflight_doc))
        review_doc = {
            "schema": "runtime99-native-preserving-build-rekey-publication-v4",
            "status": "ROOT_REVIEWED_RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_WITH_V6_PREDECESSOR_CLOSURE",
            "reviewed_by": "root", "input_manifest_ref": input_ref,
            "publisher_ref": source_ref, "actual_preflight_ref": preflight_ref,
            "source_contract_ref": refs["source_contract_ref"],
            "source_candidate_ref": refs["source_transition_candidate_ref"],
            "source_transition_review_ref": refs["source_transition_root_review_ref"],
            "strict_source_result_ref": refs["strict_source_result_ref"],
            "build_candidate_ref": refs["successor_build_candidate_ref"],
            "predecessor_closure_ref": refs["source_closure_ref"],
        }
        review_ref = put(self.root, preflight.EXACT_ORIGINS["metadata_publisher_root_review_ref"],
                         jbytes(review_doc))
        refs["metadata_preflight_result_ref"] = preflight_ref
        refs["metadata_publisher_root_review_ref"] = review_ref
        refs["metadata_publication_contract"] = {
            "operation": operation, "result_status": result_status}
        return {"input": input_ref, "source": source_ref, "preflight": preflight_ref,
                "review": review_ref}

    def closure_refs(self, prefix: str) -> tuple[dict, dict]:
        review = put(self.root, prefix + "/closure-review.json", jbytes({
            "schema": "runtime99-source-package-v6-s3-preservation-review-v1",
            "status": "ROOT_APPROVED_RUNTIME99_V6_SOURCE_PACKAGE_S3_PRESERVATION_ONLY",
            "campaign_admission": False, "deployment_authorized": False,
            "dispatch_authorized": False, "query_invoked": False, "reserve_access": False,
        }))
        closure = put(self.root, prefix + "/closure.json", jbytes({
            "schema": "runtime99-source-package-v6-remote-closure-candidate-v1",
            "status": "V6_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION",
            "source_freeze_sha256": preflight.CONTROLLER["source_freeze_ref"]["sha256"],
            "build_manifest_sha256": preflight.CONTROLLER["build_manifest_ref"]["sha256"],
            "root_preservation_review_ref": review,
        }))
        return closure, review

    def base_manifest(self) -> dict:
        return {
            "schema": preflight.SCHEMA,
            "campaign_id": preflight.CAMPAIGN_ID,
            "authority": {key: False for key in (
                "writes_performed", "cloud_calls_performed", "query_invoked",
                "deployment_authorized", "campaign_admission", "metadata_publication_authorized")},
            "controller_source_parent": json.loads(json.dumps(preflight.CONTROLLER)),
            "controller_source_parent_snapshot": json.loads(json.dumps(preflight.CONTROLLER_SNAPSHOT)),
            "active_runtime_parent": {"source_freeze_sha256": preflight.RUNTIME["freeze_sha256"],
                                       "build_manifest_sha256": preflight.RUNTIME["build_sha256"],
                                       "deployment_index_ref": preflight.RUNTIME["index"],
                                       "worker_package_sha256": preflight.RUNTIME["worker_sha256"],
                                       "telemetry_layer_sha256": preflight.RUNTIME["layer_sha256"],
                                       "function_prefix": preflight.RUNTIME["function_prefix"]},
            "v8_source_candidate_ref": preflight.V8_CANDIDATE,
            "v8_source_review_ref": preflight.V8_REVIEW,
            "refs": {key: None for key in preflight.FUTURE_REF_KEYS},
        }

    def test_missing_successor_and_publication_refs_refuse(self) -> None:
        # Canonical paths may already contain the newly published generation;
        # the C0/38aa parent is verified through separate immutable snapshots.
        put(self.root, "evidence/source/freeze.json", b"new-controller-freeze")
        put(self.root, "evidence/build/manifest.json", b"new-controller-build")
        with self.assertRaisesRegex(preflight.PreflightError, "FUTURE_REFS_NOT_ISSUED"):
            preflight.validate_manifest(self.root, self.base_manifest())

    def test_fixed_ref_digest_drift_refuses(self) -> None:
        manifest = self.base_manifest()
        manifest["controller_source_parent"]["build_manifest_ref"] = {
            **preflight.CONTROLLER["build_manifest_ref"], "sha256": "0" * 64}
        with self.assertRaisesRegex(preflight.PreflightError, "CONTROLLER_SOURCE_PARENT_HISTORICAL_BINDING"):
            preflight.validate_manifest(self.root, manifest)

    def test_exact_origins_bind_v5_and_reject_v4_source(self) -> None:
        refs = {key: {"path": path, "bytes": 1, "sha256": "0" * 64}
                for key, path in preflight.EXACT_ORIGINS.items()}
        preflight.check_exact_origins(refs)
        self.assertEqual(len(preflight.FUTURE_REF_KEYS), 19)
        self.assertEqual(set(refs) & set(preflight.FUTURE_REF_KEYS), set(preflight.EXACT_ORIGINS))
        refs["metadata_publisher_source_ref"]["path"] = (
            "Q/runtime99-v8-controller-transition-v1/metadata-publisher/"
            "publish_runtime99_build_rekey_v4_candidate.py")
        with self.assertRaisesRegex(preflight.PreflightError,
                                    "REF_ORIGIN:metadata_publisher_source_ref"):
            preflight.check_exact_origins(refs)

    def test_historical_v8_review_omission_and_false_are_non_authorizing(self) -> None:
        self.assertEqual(preflight._v8_review_deployment_provenance({}),
                         "ABSENT_NON_AUTHORIZING")
        self.assertEqual(preflight._v8_review_deployment_provenance(
            {"deployment_authorized": False}), "EXPLICIT_FALSE_NON_AUTHORIZING")

    def test_historical_v8_review_rejects_true_or_non_boolean_authority(self) -> None:
        for value in (True, "false", None, 0, 1):
            with self.subTest(value=value):
                with self.assertRaisesRegex(preflight.PreflightError,
                                            "V8_REVIEW_DEPLOYMENT_AUTHORITY"):
                    preflight._v8_review_deployment_provenance(
                        {"deployment_authorized": value})

    def test_publisher_chain_positive_fixture_binds_actual_target(self) -> None:
        refs = {key: put(self.root, "refs/" + key + ".dat", b"body-" + key.encode())
                for key in preflight.FUTURE_REF_KEYS}
        freeze_raw = jbytes({"source": "freeze"})
        freeze_ref = put(self.root, "refs/successor-freeze.json", freeze_raw)
        _, build_raw = self.successor_build(freeze_ref)
        build_ref = put(self.root, "refs/successor-build.json", build_raw)
        target_ref = put(self.root, "metadata/manifest.json", build_raw)
        refs["successor_freeze_ref"] = freeze_ref
        refs["successor_build_candidate_ref"] = build_ref
        source_candidate_ref = put(self.root, "refs/source-candidate.json", jbytes({"source": "candidate"}))
        source_review_ref = put(self.root, "refs/source-review.json", jbytes({"source": "review"}))
        refs["source_transition_candidate_ref"] = source_candidate_ref
        refs["source_transition_root_review_ref"] = source_review_ref
        refs["source_closure_ref"], refs["source_closure_root_review_ref"] = self.closure_refs("refs/closure")
        refs["metadata_target_generation_ref"] = target_ref
        refs["metadata_target_readback_ref"] = target_ref
        provenance = self.publisher_provenance(refs, "fixture-action", "fixture-rekey", "FIXTURE_PUBLISHED")
        result_ref = put(self.root, "evidence/actions/fixture-action/runtime99-native-build-rekey-publication.json", jbytes({
            "status": "FIXTURE_PUBLISHED", "action_id": "fixture-action",
            "successor_build_ref": build_ref, "source_candidate_ref": source_candidate_ref,
            "source_contract_ref": refs["source_contract_ref"],
            "predecessor_closure_ref": refs["source_closure_ref"],
            "source_transition_review_ref": source_review_ref,
            "source_transition": {"binding": {
                "successor": {"source_freeze_sha256": freeze_ref["sha256"],
                              "build_manifest_sha256": build_ref["sha256"]},
                "source_review_ref": source_review_ref}},
            "runtime_parent_build_ref": preflight.NATIVE_PARENT_BUILD,
            "native_artifact_fields_preserved": list(preflight.NATIVE_FIELDS),
            "actual_native_artifacts": self.native_artifact_rows(),
            "predecessor_history_ref": {
                "path": "evidence/build/history/manifest.json." + preflight.CONTROLLER["build_manifest_ref"]["sha256"] + ".json",
                "bytes": preflight.CONTROLLER["build_manifest_ref"]["bytes"],
                "sha256": preflight.CONTROLLER["build_manifest_ref"]["sha256"]},
            "campaign_admission": False, "deployment_authorized": False,
            "generation_index_created": False, "query_invoked": False, "reserve_opened": False}))
        refs["metadata_publication_result_ref"] = result_ref
        terminal_ref = put(self.root, "evidence/actions/fixture-action/terminal.json", jbytes({
            "status": "SUCCEEDED", "exit_code": 0, "operation": "fixture-rekey",
            "action_id": "fixture-action",
            "argv": ["python", str((self.root / preflight.EXACT_ORIGINS["metadata_publisher_source_ref"]).resolve()),
                     "--publish", "--input-ref-manifest", provenance["input"]["path"],
                     "--input-ref-manifest-sha256", provenance["input"]["sha256"],
                     "--decision", provenance["review"]["path"]]}))
        refs["metadata_publication_terminal_ref"] = terminal_ref
        self.action_snapshots("fixture-action", refs)
        verified = preflight._check_publisher_chain(self.root, refs)
        self.assertEqual(verified["target_ref"], target_ref)

    def test_publisher_result_cannot_point_at_different_target(self) -> None:
        refs = {key: put(self.root, "r/" + key, b"x") for key in preflight.FUTURE_REF_KEYS}
        freeze_ref = put(self.root, "r/freeze.json", jbytes({"f": 1}))
        _, build_raw = self.successor_build(freeze_ref)
        build_ref = put(self.root, "r/build.json", build_raw)
        target_ref = put(self.root, "r/target.json", jbytes({"b": 2}))
        refs["successor_freeze_ref"] = freeze_ref
        refs["successor_build_candidate_ref"] = build_ref
        source_candidate_ref = put(self.root, "r/source-candidate.json", jbytes({"source": "candidate"}))
        source_review_ref = put(self.root, "r/source-review.json", jbytes({"source": "review"}))
        refs["source_transition_candidate_ref"] = source_candidate_ref
        refs["source_transition_root_review_ref"] = source_review_ref
        refs["source_closure_ref"], refs["source_closure_root_review_ref"] = self.closure_refs("r/closure")
        refs["metadata_target_generation_ref"] = target_ref
        refs["metadata_target_readback_ref"] = target_ref
        provenance = self.publisher_provenance(refs, "a", "op", "ok")
        refs["metadata_publication_result_ref"] = put(self.root, "evidence/actions/a/runtime99-native-build-rekey-publication.json", jbytes({
            "status": "ok", "action_id": "a", "successor_build_ref": build_ref,
            "source_candidate_ref": source_candidate_ref,
            "source_contract_ref": refs["source_contract_ref"],
            "predecessor_closure_ref": refs["source_closure_ref"],
            "source_transition_review_ref": source_review_ref,
            "source_transition": {"binding": {
                "successor": {"source_freeze_sha256": freeze_ref["sha256"],
                              "build_manifest_sha256": build_ref["sha256"]},
                "source_review_ref": source_review_ref}},
            "runtime_parent_build_ref": preflight.NATIVE_PARENT_BUILD,
            "native_artifact_fields_preserved": list(preflight.NATIVE_FIELDS),
            "actual_native_artifacts": self.native_artifact_rows(),
            "predecessor_history_ref": {
                "path": "evidence/build/history/manifest.json." + preflight.CONTROLLER["build_manifest_ref"]["sha256"] + ".json",
                "bytes": preflight.CONTROLLER["build_manifest_ref"]["bytes"],
                "sha256": preflight.CONTROLLER["build_manifest_ref"]["sha256"]},
            "campaign_admission": False,
            "deployment_authorized": False, "generation_index_created": False,
            "query_invoked": False, "reserve_opened": False}))
        refs["metadata_publication_terminal_ref"] = put(self.root, "evidence/actions/a/terminal.json", jbytes({
            "status": "SUCCEEDED", "exit_code": 0, "operation": "op", "action_id": "a",
            "argv": ["python", str((self.root / preflight.EXACT_ORIGINS["metadata_publisher_source_ref"]).resolve()),
                     "--publish", "--input-ref-manifest", provenance["input"]["path"],
                     "--input-ref-manifest-sha256", provenance["input"]["sha256"],
                     "--decision", provenance["review"]["path"]]}))
        self.action_snapshots("a", refs)
        with self.assertRaisesRegex(preflight.PreflightError, "PUBLISHED_TARGET_NOT_SUCCESSOR_BUILD"):
            preflight._check_publisher_chain(self.root, refs)

    def test_source_contract_strict_result_and_review_join_exact_refs(self) -> None:
        controller = {
            "source_freeze_ref": put(self.root, "c/freeze.json", b"c0-freeze"),
            "build_manifest_ref": put(self.root, "c/build.json", b"c0-build"),
        }
        runtime = {
            "source_freeze_sha256": "rfreeze", "build_manifest_sha256": "rbuild",
            "deployment_index_ref": put(self.root, "r/index.json", b"rindex"),
            "worker_package_sha256": "worker", "telemetry_layer_sha256": "layer",
            "function_prefix": "prefix",
        }
        paths = [f"python/module_{i:02}.py" for i in range(25)]
        changed = paths[:2]
        patch_map = {path: {"before": "a" * 64, "after": "b" * 64} for path in changed}
        contract = {
            "schema": "runtime99-v8-controller-source-contract-v1",
            "status": "CUMULATIVE_25_PARENT99_SOURCE_SCOPE_STAGED_NOT_INSTALLED",
            "controller_source_parent": controller,
            "immutable_controller_source_parent_snapshots": preflight.CONTROLLER_SNAPSHOT,
            "parent_runtime": {
                "source_freeze_sha256": runtime["source_freeze_sha256"],
                "build_manifest_sha256": runtime["build_manifest_sha256"],
                "deployment_index_sha256": runtime["deployment_index_ref"]["sha256"],
                "worker_package_sha256": runtime["worker_package_sha256"],
                "telemetry_layer_sha256": runtime["telemetry_layer_sha256"],
                "function_prefix": runtime["function_prefix"]},
            "v8_candidate_ref": preflight.V8_CANDIDATE,
            "v8_root_review_ref": preflight.V8_REVIEW,
            "allowed_source_paths": paths,
            "files": [],
            "source_patch_paths": changed,
            "source_patch_map": patch_map,
            "campaign_admission": False,
            "deployment_authorized": False,
            "native_requalification_claimed": False,
        }
        for path in paths:
            raw = ("after:" + path).encode()
            put(self.root, path, raw)
            contract["files"].append({
                "path": path,
                "after": {"bytes": len(raw), "mode": 0o644,
                          "sha256": hashlib.sha256(raw).hexdigest()},
            })
        contract_ref = put(self.root, "source/contract.json", jbytes(contract))
        freeze_ref = put(self.root, "source/freeze.json", b"freeze-v8")
        build_ref = put(self.root, "source/build.json", b"build-v8")
        candidate = {
            "schema": "runtime99-controller-source-transition-candidate-v2",
            "status": "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_V2_NOT_ADMISSION",
            "source_contract_ref": contract_ref,
            "source_patch_paths": changed,
            "source_patch_map": patch_map,
            "runtime_parent": contract["parent_runtime"],
            "controller_source_parent": contract["controller_source_parent"],
            "successor_freeze_ref": freeze_ref,
            "successor_build_ref": build_ref,
        }
        candidate_ref = put(self.root, "source/candidate.json", jbytes(candidate))
        review_ref = put(self.root, "source/review.json", jbytes({
            "schema": "native-readiness-epoch-source-review-v2",
            "status": "ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V2",
            "candidate_ref": candidate_ref,
            "source_contract_ref": contract_ref,
            "runtime_parent": contract["parent_runtime"],
            "controller_source_parent": contract["controller_source_parent"],
            "successor_freeze_ref": freeze_ref,
            "successor_build_ref": build_ref,
        }))
        strict = {
            "status": "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION",
            "campaign_admission": False, "deployment_authorized": False,
            "scientific_qualification_reuse": False,
            "binding": {
                "status": "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_VERIFIED_NOT_ADMISSION",
                "source_contract_ref": contract_ref,
                "source_candidate_ref": candidate_ref,
                "source_review_ref": review_ref,
                "successor": {"source_freeze_sha256": freeze_ref["sha256"],
                              "build_manifest_sha256": build_ref["sha256"]},
                "source_patch_paths": changed,
            },
        }
        strict_ref = put(self.root, "source/strict.json", jbytes(strict))
        refs = {
            "source_contract_ref": contract_ref,
            "source_transition_candidate_ref": candidate_ref,
            "source_transition_root_review_ref": review_ref,
            "strict_source_result_ref": strict_ref,
            "successor_freeze_ref": freeze_ref,
            "successor_build_candidate_ref": build_ref,
        }
        result = preflight._check_source_contract(
            self.root, refs,
            controller,
            runtime,
        )
        self.assertEqual(result["source_contract_ref"], contract_ref)


class DefaultRootCliTests(unittest.TestCase):
    def test_cli_without_root_uses_cap_and_refuses_missing_future_refs(self) -> None:
        manifest = {
            "schema": preflight.SCHEMA,
            "campaign_id": preflight.CAMPAIGN_ID,
            "authority": {key: False for key in (
                "writes_performed", "cloud_calls_performed", "query_invoked",
                "deployment_authorized", "campaign_admission", "metadata_publication_authorized")},
            "controller_source_parent": preflight.CONTROLLER,
            "controller_source_parent_snapshot": preflight.CONTROLLER_SNAPSHOT,
            "active_runtime_parent": {
                "source_freeze_sha256": preflight.RUNTIME["freeze_sha256"],
                "build_manifest_sha256": preflight.RUNTIME["build_sha256"],
                "deployment_index_ref": preflight.RUNTIME["index"],
                "worker_package_sha256": preflight.RUNTIME["worker_sha256"],
                "telemetry_layer_sha256": preflight.RUNTIME["layer_sha256"],
                "function_prefix": preflight.RUNTIME["function_prefix"],
            },
            "v8_source_candidate_ref": preflight.V8_CANDIDATE,
            "v8_source_review_ref": preflight.V8_REVIEW,
            "refs": {key: None for key in preflight.FUTURE_REF_KEYS},
            "graph_output_namespace": preflight.GRAPH_OUTPUT_NAMESPACE,
        }
        raw = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode()
        sha = hashlib.sha256(raw).hexdigest()
        rel = "Q/runtime99-v8-controller-transition-v1/graph-issuer/cli-default-root-fixture.json"
        path = Path(__file__).resolve().parents[3] / rel
        try:
            path.write_bytes(raw)
            run = subprocess.run(
                [sys.executable, "-B", str(HERE / "preflight_v4.py"),
                 "--manifest", rel, "--manifest-sha256", sha],
                cwd=Path(__file__).resolve().parents[3],
                capture_output=True, text=True, timeout=30,
            )
            self.assertNotEqual(run.returncode, 0)
            self.assertIn("FUTURE_REFS_NOT_ISSUED", run.stderr)
            self.assertNotIn("MANIFEST_MISSING", run.stderr)
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
