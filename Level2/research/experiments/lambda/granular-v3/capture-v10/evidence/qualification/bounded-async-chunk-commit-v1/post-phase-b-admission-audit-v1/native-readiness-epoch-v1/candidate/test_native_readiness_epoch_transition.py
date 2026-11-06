import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("native_readiness_epoch_gate", HERE / "native_readiness_epoch_transition.py")
GATE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GATE)


def row(raw):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

def repository_root():
    for parent in Path(__file__).resolve().parents:
        if ((parent / "config/campaign.json").is_file()
                and (parent / "evidence/source/objects" / GATE.ACTIVE_FREEZE_SHA256).is_file()):
            return parent
    raise RuntimeError("NATIVE_EPOCH_TEST_REPOSITORY_ROOT_NOT_FOUND")


class ExactDeltaTests(unittest.TestCase):
    def test_exact_current_to_successor_delta_and_normalized_gate_pin(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            gate_path = root / "python/current_native_qualification_transition.py"
            gate_path.parent.mkdir(parents=True)
            gate_bytes = b'AUTHORITY_SHA256="' + b"a" * 64 + b'"\n'
            gate_path.write_bytes(gate_bytes)
            before = {"python/campaign.py": row(b"campaign-old"),
                      "python/current_native_qualification_transition.py": row(b"old-gate")}
            after = {"python/campaign.py": row(b"campaign-new"),
                     "python/current_native_qualification_transition.py": row(gate_bytes)}
            patches = {
                "python/campaign.py": {"before": before["python/campaign.py"],
                                       "after": after["python/campaign.py"]},
                "python/current_native_qualification_transition.py": {
                    "before": before["python/current_native_qualification_transition.py"],
                    "after": {"bytes": len(gate_bytes),
                              "normalized_sha256": GATE.normalized_gate_sha256(gate_bytes)},
                },
            }
            self.assertEqual(GATE.exact_delta(before, after, patches, root), sorted(patches))

    def test_exact_delta_rejects_unlisted_changed_path(self):
        before = {"python/campaign.py": row(b"a"), "python/current_native_qualification_transition.py": row(b"g")}
        after = dict(before, **{"python/campaign.py": row(b"b"), "python/admission.py": row(b"new")})
        patches = {"python/campaign.py": {"before": before["python/campaign.py"],
                                          "after": after["python/campaign.py"]}}
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(GATE.TransitionError, "PATCH_SET_NOT_EXACT"):
                GATE.exact_delta(before, after, patches, Path(d))

    def test_exact_delta_rejects_wrong_before_row(self):
        before = {"python/policy.py": row(b"old")}
        after = {"python/policy.py": row(b"new")}
        patches = {"python/policy.py": {"before": row(b"tampered"), "after": after["python/policy.py"]}}
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(GATE.TransitionError, "PATCH_BEFORE_NOT_DERIVED"):
                GATE.exact_delta(before, after, patches, Path(d))

    def test_normalized_gate_patch_cannot_be_used_for_other_path(self):
        before = {"python/policy.py": row(b"old")}
        after = {"python/policy.py": row(b"new")}
        patches = {"python/policy.py": {"before": before["python/policy.py"],
                                        "after": {"bytes": 3, "normalized_sha256": "a" * 64}}}
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(GATE.TransitionError, "NORMALIZED_HASH_PATH"):
                GATE.exact_delta(before, after, patches, Path(d))

    def test_normalized_pin_detects_gate_body_change(self):
        before = {"python/current_native_qualification_transition.py": row(b"old")}
        altered = b'AUTHORITY_SHA256="' + b"a" * 64 + b'"\n#changed\n'
        after = {"python/current_native_qualification_transition.py": row(altered)}
        patches = {"python/current_native_qualification_transition.py": {
            "before": before["python/current_native_qualification_transition.py"],
            "after": {"bytes": len(altered), "normalized_sha256": "0" * 64},
        }}
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            gate_path = root / "python/current_native_qualification_transition.py"
            gate_path.parent.mkdir(parents=True)
            gate_path.write_bytes(altered)
            with self.assertRaisesRegex(GATE.TransitionError, "NORMALIZED_GATE_PATCH"):
                GATE.exact_delta(before, after, patches, root)


class NativeIdentityTests(unittest.TestCase):
    def build(self):
        return {
            "package_sha256": "1" * 64, "telemetry_layer_sha256": "2" * 64,
            "bootstrap_sha256": "3" * 64, "extension_sha256": "4" * 64,
            "launcher_sha256": "5" * 64, "remote_trace_memory_identity": {"cap": 64},
            "build_toolchain": {"rustc": "pinned"}, "architecture": "x86_64",
            "bootstrap_build_profile": {"profile": "release"},
            "extension_build_profile": {"profile": "release"},
            "extension_profile_override": "z", "extension_payload_install_path": "/opt/ext",
            "launcher_rlimit_as_bytes": 41943040, "source_freeze_sha256": "6" * 64,
        }

    def test_same_native_build_fields_accepted(self):
        parent = self.build()
        active = dict(parent)
        successor = dict(parent, source_freeze_sha256="a" * 64)
        GATE.validate_native_bytes(parent, active, successor)

    def test_native_binary_or_memory_identity_drift_refused(self):
        parent = self.build()
        active = dict(parent)
        successor = dict(parent, bootstrap_sha256="f" * 64)
        with self.assertRaisesRegex(GATE.TransitionError, "QUALIFIED_NATIVE_BYTES_CHANGED:bootstrap_sha256"):
            GATE.validate_native_bytes(parent, active, successor)

    def test_extra_build_field_refused(self):
        parent = self.build()
        active = dict(parent)
        successor = dict(parent, new_field=True)
        with self.assertRaisesRegex(GATE.TransitionError, "BUILD_KEYSET_DRIFT"):
            GATE.validate_native_bytes(parent, active, successor)


class ActualParentChainTests(unittest.TestCase):
    def test_real_immutable_7b_to_34dd_chain(self):
        root = repository_root()
        old_gate = GATE.load_old_gate(root)
        old_authority_ref = {
            "path": old_gate.AUTHORITY_PATH,
            "bytes": (root / old_gate.AUTHORITY_PATH).stat().st_size,
            "sha256": old_gate.AUTHORITY_SHA256,
        }
        old_authority = GATE.read_json(root, old_authority_ref)
        review_ref = {
            "path": old_gate.REVIEW_PATH,
            "bytes": (root / old_gate.REVIEW_PATH).stat().st_size,
            "sha256": GATE.sha((root / old_gate.REVIEW_PATH).read_bytes()),
        }
        active_freeze_ref = {
            "path": "evidence/source/objects/" + GATE.ACTIVE_FREEZE_SHA256,
            "bytes": (root / "evidence/source/objects" / GATE.ACTIVE_FREEZE_SHA256).stat().st_size,
            "sha256": GATE.ACTIVE_FREEZE_SHA256,
        }
        active_build_ref = {
            "path": "evidence/source/objects/" + GATE.ACTIVE_BUILD_SHA256,
            "bytes": (root / "evidence/source/objects" / GATE.ACTIVE_BUILD_SHA256).stat().st_size,
            "sha256": GATE.ACTIVE_BUILD_SHA256,
        }
        native = GATE.read_json(root, old_authority["native_v3_qualification"])
        result = GATE.read_json(root, old_authority["native_v3_verifier_result"])
        archive = GATE.read_json(root, old_authority["full_archive_closure"])
        authority = {
            "parent_native_authority": old_authority_ref,
            "parent_transition_review": review_ref,
            "qualified_parent_source_map_sha256": GATE.source_map_sha256(
                GATE.source_rows(GATE.read_json(root, old_authority["parent_freeze"]))),
            "active_source_map_sha256": GATE.source_map_sha256(
                GATE.source_rows(GATE.read_json(root, active_freeze_ref))),
        }
        allocation = {"contract_id": native["contract_id"], "requested_scope": native["covered_scope"]}
        old_gate2, _, _, parent_build, active_build = GATE.verify_immutable_parent_chain(
            root, authority, active_freeze_ref, active_build_ref, native, result, archive, allocation)
        self.assertEqual(old_gate2.AUTHORITY_SHA256, old_gate.AUTHORITY_SHA256)
        self.assertEqual(parent_build["bootstrap_sha256"], active_build["bootstrap_sha256"])
        self.assertEqual(active_build["source_freeze_sha256"], GATE.ACTIVE_FREEZE_SHA256)

    def test_active_deployment_index_matches_actual_four_memory_set(self):
        root = repository_root()
        index_path = next((root / "evidence/deployment/generations").glob(
            GATE.ACTIVE_FREEZE_SHA256 + "/" + GATE.ACTIVE_BUILD_SHA256 + "/index.json"))
        ref = {"path": str(index_path.relative_to(root)),
               "bytes": index_path.stat().st_size, "sha256": GATE.sha(index_path.read_bytes())}
        index = json.loads(GATE.read_ref(root, ref))
        self.assertEqual(sorted(row["memory_mb"] for row in index["functions"]), list(GATE.MEMORIES))
        self.assertEqual(index["generation"]["source_freeze_sha256"], GATE.ACTIVE_FREEZE_SHA256)


class SourceTransitionIntegrationTests(unittest.TestCase):
    def test_full_source_transition_passes_before_successor_index_exists(self):
        import copy
        import os
        import shutil
        import tempfile

        actual_root = repository_root()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            def copy_ref(ref, hardlink=False):
                src = actual_root / ref["path"]
                dst = root / ref["path"]
                dst.parent.mkdir(parents=True, exist_ok=True)
                if hardlink and not dst.exists():
                    os.link(src, dst)
                else:
                    shutil.copyfile(src, dst)
                return dict(ref)

            old_gate = GATE.load_old_gate(actual_root)
            old_auth_ref = {"path": old_gate.AUTHORITY_PATH,
                            "bytes": (actual_root / old_gate.AUTHORITY_PATH).stat().st_size,
                            "sha256": old_gate.AUTHORITY_SHA256}
            old_auth = GATE.read_json(actual_root, old_auth_ref)
            old_review_ref = {"path": old_gate.REVIEW_PATH,
                              "bytes": (actual_root / old_gate.REVIEW_PATH).stat().st_size,
                              "sha256": GATE.sha((actual_root / old_gate.REVIEW_PATH).read_bytes())}
            old_review = GATE.read_json(actual_root, old_review_ref)
            old_gate_source_ref={"path":GATE.OLD_GATE_PATH,
                                "bytes":(actual_root/GATE.OLD_GATE_PATH).stat().st_size,
                                "sha256":GATE.sha((actual_root/GATE.OLD_GATE_PATH).read_bytes())}
            for ref in (old_gate_source_ref, old_auth_ref, old_review_ref, old_auth["parent_freeze"], old_auth["parent_build"],
                        old_auth["native_v3_qualification"], old_auth["native_v3_verifier_result"],
                        old_auth["full_archive_closure"]):
                copy_ref(ref)
            for ref in old_auth["runtime_artifacts"].values():
                copy_ref(ref, hardlink=True)

            parent_freeze = GATE.read_json(actual_root, old_auth["parent_freeze"])
            parent_build = GATE.read_json(actual_root, old_auth["parent_build"])
            active_freeze_ref = {"path": "evidence/source/objects/" + GATE.ACTIVE_FREEZE_SHA256,
                                 "bytes": (actual_root / "evidence/source/objects" / GATE.ACTIVE_FREEZE_SHA256).stat().st_size,
                                 "sha256": GATE.ACTIVE_FREEZE_SHA256}
            active_build_ref = {"path": "evidence/source/objects/" + GATE.ACTIVE_BUILD_SHA256,
                                "bytes": (actual_root / "evidence/source/objects" / GATE.ACTIVE_BUILD_SHA256).stat().st_size,
                                "sha256": GATE.ACTIVE_BUILD_SHA256}
            active_freeze = GATE.read_json(actual_root, active_freeze_ref)
            active_build = GATE.read_json(actual_root, active_build_ref)
            active_index_path = next((actual_root / "evidence/deployment/generations").glob(
                GATE.ACTIVE_FREEZE_SHA256 + "/" + GATE.ACTIVE_BUILD_SHA256 + "/index.json"))
            active_index_ref = {"path": str(active_index_path.relative_to(actual_root)),
                                "bytes": active_index_path.stat().st_size,
                                "sha256": GATE.sha(active_index_path.read_bytes())}
            active_index = json.loads(GATE.read_ref(actual_root, active_index_ref))
            for ref in (active_freeze_ref, active_build_ref, active_index_ref,
                        old_auth["native_v3_qualification"], old_auth["native_v3_verifier_result"],
                        old_auth["full_archive_closure"]):
                copy_ref(ref)
            # Preserve the exact fixed readiness contract and recorded approval.
            contract_ref = {"path": "python/readiness_budget_epoch_contract.json",
                            "bytes": (actual_root / "python/readiness_budget_epoch_contract.json").stat().st_size,
                            "sha256": GATE.sha((actual_root / "python/readiness_budget_epoch_contract.json").read_bytes())}
            approval_ref = {"path": "evidence/qualification/readiness-budget-epoch-v1/approval-record.json",
                            "bytes": (actual_root / "evidence/qualification/readiness-budget-epoch-v1/approval-record.json").stat().st_size,
                            "sha256": GATE.sha((actual_root / "evidence/qualification/readiness-budget-epoch-v1/approval-record.json").read_bytes())}
            for ref in (contract_ref, approval_ref):
                copy_ref(ref)
            contract = GATE.read_json(root, contract_ref)
            approval = GATE.read_json(root, approval_ref)

            active_rows = GATE.source_rows(active_freeze)
            parent_rows = GATE.source_rows(parent_freeze)
            successor = copy.deepcopy(active_freeze)
            successor_rows = {row["path"]: row for row in successor["artifacts"]}
            campaign_path = "python/campaign.py"
            gate_path = "python/current_native_qualification_transition.py"
            extra_path = "python/readiness_budget_epoch_v2_fixture_only.py"
            campaign_bytes = b"controller successor test fixture\n"
            extra_bytes = b"budget controller test fixture\n"
            campaign_after = {"bytes": len(campaign_bytes), "sha256": hashlib.sha256(campaign_bytes).hexdigest()}
            extra_after = {"bytes": len(extra_bytes), "sha256": hashlib.sha256(extra_bytes).hexdigest()}
            # The gate itself is pinned after the pre-successor authority is formed.
            gate_source = (HERE / "native_readiness_epoch_transition.py").read_bytes()
            normalized_gate = GATE.normalized_gate_sha256(gate_source)
            gate_after_norm = {"bytes": len(gate_source), "normalized_sha256": normalized_gate}
            gate_after_norm["bytes"] += 62  # quoted 64-hex authority pin replaces None

            row_map = {row["path"]: row for row in successor["artifacts"]}
            row_map[campaign_path]["bytes"] = campaign_after["bytes"]
            row_map[campaign_path]["sha256"] = campaign_after["sha256"]
            row_map[gate_path]["bytes"] = gate_after_norm["bytes"]
            # Raw gate SHA is filled after authority pin; freeze uses that final raw SHA.
            row_map[extra_path] = {"path": extra_path, **extra_after}
            successor["artifacts"] = sorted(row_map.values(), key=lambda x: x["path"])
            active_ref = copy_ref(active_freeze_ref)
            active_build_ref_copy = copy_ref(active_build_ref)
            # Reserve the successor path as the canonical candidate freeze/build in this temp root.
            freeze_path = root / "evidence/source/freeze.json"
            freeze_path.parent.mkdir(parents=True, exist_ok=True)
            build_path = root / "evidence/build/manifest.json"
            build_path.parent.mkdir(parents=True, exist_ok=True)
            successor_freeze_ref = {"path": "evidence/source/freeze.json", "bytes": 0, "sha256": ""}
            successor_build_ref = {"path": "evidence/build/manifest.json", "bytes": 0, "sha256": ""}

            row_before = lambda mp, path: mp.get(path)
            new_patches = {
                campaign_path: {"before": active_rows[campaign_path], "after": campaign_after},
                gate_path: {"before": active_rows[gate_path], "after": gate_after_norm},
                extra_path: {"before": None, "after": extra_after},
            }
            cumulative_patches = {
                campaign_path: {"before": parent_rows[campaign_path], "after": campaign_after},
                gate_path: {"before": None, "after": gate_after_norm},
                extra_path: {"before": None, "after": extra_after},
            }
            active_generation = active_index["generation"]
            ten = next(x for x in active_index["functions"] if x["memory_mb"] == 10240)
            deployment_identity = {"function_name": ten["function_name"], "version": ten["version"],
                                   "package_sha256": ten["package_sha256"], "memory_mb": ten["memory_mb"],
                                   "source_freeze_sha256": ten["source_freeze_sha256"],
                                   "build_manifest_sha256": ten["build_manifest_sha256"]}
            authority = {
                "schema": "native-qualified-readiness-epoch-authority-v1",
                "status": "ROOT_APPROVED_NATIVE_READINESS_EPOCH_AUTHORITY",
                "normalized_gate_sha256": normalized_gate,
                "parent_native_authority": old_auth_ref,
                "parent_transition_review": old_review_ref,
                "qualified_parent_source_map_sha256": GATE.source_map_sha256(parent_rows),
                "active_source_map_sha256": GATE.source_map_sha256(active_rows),
                "active_freeze": active_freeze_ref,
                "active_build": active_build_ref,
                "active_index": active_index_ref,
                "active_generation": active_generation,
                "deployment_identity": deployment_identity,
                "original_budget_contract": contract_ref,
                "original_budget_approval": approval_ref,
                "approved_scope": contract["scope"],
                "readiness_epoch_controller_patches": new_patches,
                "cumulative_controller_patches": cumulative_patches,
            }
            authority_raw = (json.dumps(authority, indent=2, sort_keys=True) + "\n").encode()
            authority_sha = hashlib.sha256(authority_raw).hexdigest()
            authority_path = root / GATE.AUTHORITY_PATH
            authority_path.parent.mkdir(parents=True, exist_ok=True)
            authority_path.write_bytes(authority_raw)
            previous_authority_sha = GATE.AUTHORITY_SHA256
            self.addCleanup(setattr, GATE, "AUTHORITY_SHA256", previous_authority_sha)
            GATE.AUTHORITY_SHA256 = authority_sha
            gate_source = gate_source.replace(b"AUTHORITY_SHA256=None",
                                              f'AUTHORITY_SHA256="{authority_sha}"'.encode(), 1)
            gate_after_norm["bytes"] = len(gate_source)
            gate_path_abs = root / gate_path
            gate_path_abs.parent.mkdir(parents=True, exist_ok=True)
            gate_path_abs.write_bytes(gate_source)
            actual_gate_row = {"bytes": len(gate_source), "sha256": hashlib.sha256(gate_source).hexdigest()}
            row_map[gate_path]["bytes"] = actual_gate_row["bytes"]
            row_map[gate_path]["sha256"] = actual_gate_row["sha256"]
            successor["artifacts"] = sorted(row_map.values(), key=lambda x: x["path"])
            successor_raw = (json.dumps(successor, indent=2, sort_keys=True) + "\n").encode()
            successor_freeze_ref.update(bytes=len(successor_raw), sha256=hashlib.sha256(successor_raw).hexdigest())
            freeze_path.write_bytes(successor_raw)
            successor_build = copy.deepcopy(active_build)
            successor_build["source_freeze_sha256"] = successor_freeze_ref["sha256"]
            successor_build["previous_build_manifest_sha256"] = GATE.ACTIVE_BUILD_SHA256
            successor_build["controller_transition"] = {"authority_sha256": authority_sha,
                                                        "parent_build_sha256": GATE.ACTIVE_BUILD_SHA256}
            successor_build_raw = (json.dumps(successor_build, indent=2, sort_keys=True) + "\n").encode()
            successor_build_ref.update(bytes=len(successor_build_raw), sha256=hashlib.sha256(successor_build_raw).hexdigest())
            build_path.write_bytes(successor_build_raw)
            (root / campaign_path).parent.mkdir(parents=True, exist_ok=True)
            (root / campaign_path).write_bytes(campaign_bytes)
            (root / extra_path).write_bytes(extra_bytes)

            native_ref = old_auth["native_v3_qualification"]
            verifier_ref = old_auth["native_v3_verifier_result"]
            archive_ref = old_auth["full_archive_closure"]
            candidate = {
                "schema": "native-readiness-epoch-source-transition-candidate-v1",
                "status": "READY_FOR_ROOT_SOURCE_TRANSITION_REVIEW",
                "campaign_admission": False, "deployment_authorized": False,
                "scientific_qualification_reuse": False,
                "active_generation": active_generation, "deployment_identity": deployment_identity,
                "refs": {"contract":contract_ref, "approval":approval_ref,
                    "qualified_native_receipt":native_ref, "native_result":verifier_ref,
                    "full_archive":archive_ref, "active_freeze":active_freeze_ref,
                    "active_build":active_build_ref, "active_index":active_index_ref,
                    "successor_freeze":successor_freeze_ref, "successor_build":successor_build_ref},
            }
            cpath = root / GATE.CANDIDATE_PATH
            cpath.parent.mkdir(parents=True, exist_ok=True)
            craw = (json.dumps(candidate, indent=2, sort_keys=True) + "\n").encode()
            cpath.write_bytes(craw)
            candidate_ref = {"path":GATE.CANDIDATE_PATH,"bytes":len(craw),"sha256":hashlib.sha256(craw).hexdigest()}
            review = {"schema":"native-readiness-epoch-source-review-v1",
                "status":"ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION",
                "candidate_ref":candidate_ref,"authority_sha256":authority_sha,
                "successor_freeze_ref":successor_freeze_ref,"successor_build_ref":successor_build_ref,
                "scientific_qualification_reuse":False,"campaign_admission":False,
                "deployment_authorized":False}
            review_path = root / GATE.REVIEW_PATH
            review_path.parent.mkdir(parents=True, exist_ok=True)
            review_path.write_text(json.dumps(review, indent=2, sort_keys=True)+"\n")
            # Test-only authority in a temporary tree; no root signature is asserted.
            GATE.AUTHORITY_PATH = GATE.AUTHORITY_PATH
            native_doc=GATE.read_json(actual_root,old_auth["native_v3_qualification"])
            result = GATE.verify(root, {"contract_id": native_doc["contract_id"],
                                        "requested_scope": []})
            self.assertEqual(result["status"], "QUALIFIED_NATIVE_READINESS_SOURCE_TRANSITION")
            self.assertFalse(result["campaign_admission"])
            self.assertFalse(result["deployment_authorized"])
            self.assertFalse((root / "evidence/deployment/generations" /
                              successor_freeze_ref["sha256"] / successor_build_ref["sha256"] / "index.json").exists())

            # Synthetic-only postdeployment documents exercise the complete gate API.
            # They are temporary test data and make no production approval claim.
            gen = {"source_freeze_sha256": successor_freeze_ref["sha256"],
                   "build_manifest_sha256": successor_build_ref["sha256"],
                   "worker_package_sha256": active_build["package_sha256"],
                   "telemetry_layer_sha256": active_build["telemetry_layer_sha256"],
                   "function_prefix": "synthetic-readiness-successor"}
            functions = []
            for memory in GATE.MEMORIES:
                name = f"{gen['function_prefix']}-m{memory}"
                functions.append({
                    "memory_mb": memory, "function_name": name, "version": "1",
                    "package_sha256": gen["worker_package_sha256"],
                    "telemetry_layer_sha256": gen["telemetry_layer_sha256"],
                    "source_freeze_sha256": gen["source_freeze_sha256"],
                    "build_manifest_sha256": gen["build_manifest_sha256"],
                    "telemetry_extension_status": "DEPLOYED",
                    "configuration": {"MemorySize": memory, "Version": "1", "State": "Active",
                        "LastUpdateStatus": "Successful", "Runtime": "provided.al2023", "PackageType": "Zip"},
                })
            synthetic_index = {"schema_version": 1, "generation": gen, "functions": functions}
            idx_rel = ("evidence/deployment/generations/" + gen["source_freeze_sha256"] + "/" +
                       gen["build_manifest_sha256"] + "/index.json")
            idx_path = root / idx_rel
            idx_path.parent.mkdir(parents=True, exist_ok=True)
            idx_raw = (json.dumps(synthetic_index, sort_keys=True, indent=2) + "\n").encode()
            idx_path.write_bytes(idx_raw)
            idx_ref = {"path": idx_rel, "bytes": len(idx_raw), "sha256": GATE.sha(idx_raw)}
            ten = next(item for item in functions if item["memory_mb"] == 10240)
            successor_deployment = {key: ten[key] for key in ("function_name", "version", "package_sha256")}
            restart_path = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/readiness-restart-review-v1.json"
            restart_raw = b'{"status":"SYNTHETIC_RESTART_REVIEW_FIXTURE_ONLY"}\n'
            restart_abs = root / restart_path
            restart_abs.parent.mkdir(parents=True, exist_ok=True)
            restart_abs.write_bytes(restart_raw)
            restart_ref = {"path": restart_path, "bytes": len(restart_raw), "sha256": GATE.sha(restart_raw)}
            readiness_candidate = {
                "schema": "readiness-budget-native-epoch-transition-candidate-v1",
                "status": "NATIVE_READINESS_EPOCH_TRANSITION_CANDIDATE_NOT_ADMISSION",
                "contract_sha256": contract_ref["sha256"], "approval_sha256": approval_ref["sha256"],
                "successor_generation": gen, "successor_index_ref": idx_ref,
                "successor_deployment_identity": successor_deployment,
                "restart_review_ref": restart_ref,
                "native_transition_gate_ref": GATE._ref_for(root, "python/current_native_qualification_transition.py"),
                "scientific_qualification_reuse": False, "campaign_admission": False,
            }
            readiness_candidate_path = root / GATE.READINESS_CANDIDATE_PATH
            readiness_candidate_path.parent.mkdir(parents=True, exist_ok=True)
            def write_readiness_documents(candidate_doc, review_status="ROOT_REVIEWED_READINESS_NATIVE_EPOCH",
                                          activation_status="ACTIVE_FOR_READINESS_EPOCH"):
                candidate_raw = (json.dumps(candidate_doc, sort_keys=True, indent=2) + "\n").encode()
                readiness_candidate_path.write_bytes(candidate_raw)
                candidate_ref = {"path": GATE.READINESS_CANDIDATE_PATH, "bytes": len(candidate_raw),
                                 "sha256": GATE.sha(candidate_raw)}
                review_doc = {"schema": "readiness-budget-native-epoch-review-v1", "status": review_status,
                    "candidate_ref": candidate_ref, "contract_sha256": contract_ref["sha256"],
                    "approval_sha256": approval_ref["sha256"], "generation": candidate_doc["successor_generation"],
                    "generation_index_sha256": idx_ref["sha256"], "deployment_identity": successor_deployment,
                    "restart_review_ref": restart_ref, "scientific_qualification_reuse": False,
                    "campaign_admission": False}
                review_raw = (json.dumps(review_doc, sort_keys=True, indent=2) + "\n").encode()
                review_path = root / GATE.READINESS_REVIEW_PATH
                review_path.parent.mkdir(parents=True, exist_ok=True)
                review_path.write_bytes(review_raw)
                activation_doc = {"schema": "readiness-budget-native-epoch-activation-v1",
                    "status": activation_status, "candidate_ref": candidate_ref,
                    "root_review_sha256": GATE.sha(review_raw), "contract_sha256": contract_ref["sha256"],
                    "approval_sha256": approval_ref["sha256"], "generation": candidate_doc["successor_generation"],
                    "generation_index_sha256": idx_ref["sha256"], "deployment_identity": successor_deployment,
                    "restart_review_ref": restart_ref, "scientific_qualification_reuse": False,
                    "campaign_admission": False}
                activation_path = root / GATE.READINESS_ACTIVATION_PATH
                activation_path.parent.mkdir(parents=True, exist_ok=True)
                activation_path.write_text(json.dumps(activation_doc, sort_keys=True, indent=2) + "\n")
                return candidate_ref
            readiness_ref = write_readiness_documents(readiness_candidate)
            deployed_result = GATE.verify_native_epoch_transition(root,
                {"contract_id": native_doc["contract_id"], "requested_scope": []}, readiness_ref)
            self.assertEqual(deployed_result["status"], "NATIVE_QUALIFIED_READINESS_EPOCH_TRANSITION_VERIFIED_NOT_ADMISSION")
            self.assertEqual(deployed_result["active_current"]["deployment_index_sha256"], idx_ref["sha256"])
            self.assertEqual(deployed_result["successor"], deployed_result["active_current"])
            self.assertFalse(deployed_result["campaign_admission"])
            self.assertFalse(deployed_result["deployment_authorized"])
            proof_paths = [row["path"] for row in deployed_result["proof_refs"]]
            self.assertEqual(len(proof_paths), len(set(proof_paths)))
            self.assertTrue({GATE.AUTHORITY_PATH, GATE.OLD_GATE_PATH, GATE.REVIEW_PATH,
                old_auth["parent_freeze"]["path"], old_auth["parent_build"]["path"]} <= set(proof_paths))
            source_review_abs = root / GATE.REVIEW_PATH
            source_review_raw = source_review_abs.read_bytes()
            self.assertIn(GATE.REVIEW_PATH, {row["path"] for row in deployed_result["proof_refs"]})
            source_review_abs.unlink()
            with self.assertRaisesRegex(GATE.TransitionError, "REQUIRED_REVIEW_FILE_MISSING"):
                GATE.verify_native_epoch_transition(root, {"contract_id": native_doc["contract_id"],
                    "requested_scope": []}, readiness_ref)
            source_review_abs.write_bytes(source_review_raw)
            source_review_doc = json.loads(source_review_raw)
            source_review_doc["status"] = "DRAFT"
            source_review_abs.write_text(json.dumps(source_review_doc, sort_keys=True, indent=2) + "\n")
            with self.assertRaisesRegex(GATE.TransitionError, "SOURCE_TRANSITION_REVIEW_STATUS"):
                GATE.verify_native_epoch_transition(root, {"contract_id": native_doc["contract_id"],
                    "requested_scope": []}, readiness_ref)
            source_review_abs.write_bytes(source_review_raw)

            # Root review and activation statuses are independent required bindings.
            write_readiness_documents(readiness_candidate, review_status="DRAFT")
            with self.assertRaisesRegex(GATE.TransitionError, "READINESS_ROOT_REVIEW_FIELDS"):
                GATE.verify_native_epoch_transition(root, {"contract_id": native_doc["contract_id"],
                    "requested_scope": []}, GATE._ref_for(root, GATE.READINESS_CANDIDATE_PATH))
            write_readiness_documents(readiness_candidate, activation_status="DRAFT")
            with self.assertRaisesRegex(GATE.TransitionError, "READINESS_ACTIVATION_FIELDS"):
                GATE.verify_native_epoch_transition(root, {"contract_id": native_doc["contract_id"],
                    "requested_scope": []}, GATE._ref_for(root, GATE.READINESS_CANDIDATE_PATH))
            wrong_generation = copy.deepcopy(readiness_candidate)
            wrong_generation["successor_generation"]["function_prefix"] = "unreviewed-generation"
            wrong_ref = write_readiness_documents(wrong_generation)
            with self.assertRaisesRegex(GATE.TransitionError, "INDEX_GENERATION"):
                GATE.verify_native_epoch_transition(root, {"contract_id": native_doc["contract_id"],
                    "requested_scope": []}, wrong_ref)
            idx_path.write_bytes(idx_raw + b"tamper")
            good_ref = write_readiness_documents(readiness_candidate)
            with self.assertRaisesRegex(GATE.TransitionError, "REF_BYTES|REF_SHA"):
                GATE.verify_native_epoch_transition(root, {"contract_id": native_doc["contract_id"],
                    "requested_scope": []}, good_ref)
            idx_path.write_bytes(idx_raw)
            with self.assertRaisesRegex(GATE.TransitionError, "REF_BYTES"):
                GATE.verify_native_epoch_transition(root, {"contract_id": native_doc["contract_id"],
                    "requested_scope": []}, {"path":GATE.READINESS_CANDIDATE_PATH,"bytes":0,"sha256":"0"*64})
            (root / campaign_path).write_bytes(b"unreviewed changed campaign")
            with self.assertRaisesRegex(GATE.TransitionError, "SUCCESSOR_CHANGED_SOURCE_BYTES:" + campaign_path):
                GATE.verify(root, {"contract_id":native_doc["contract_id"],"requested_scope":[]})


if __name__ == "__main__":
    unittest.main()
