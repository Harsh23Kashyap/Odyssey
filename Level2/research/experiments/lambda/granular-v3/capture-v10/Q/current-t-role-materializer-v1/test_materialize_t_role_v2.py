import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
import types
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
CAP = HERE.parents[1]
STAGED = HERE / "staged" / "python"
sys.path.insert(0, str(HERE))
import materialize_t_role_v2 as materializer


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class MaterializerTests(unittest.TestCase):
    def test_actual_catalog_draft_has_112_preexecution_rows(self):
        result = materializer.draft(CAP)
        self.assertEqual(result["status"], "AWAITING_STRICT_QUALIFIED_CURRENT_W_ROLE")
        self.assertEqual(result["operator_cells"], 112)
        self.assertEqual(result["t112_executions"], 0)
        self.assertIsNone(result["qualified_w_role_ref"])
        self.assertTrue(result["preexecution_plans_only"])
        self.assertEqual(len(result["cells"]), 112)

    def test_finalize_without_strict_w_fails_before_writes(self):
        with self.assertRaisesRegex(ValueError, "STRICT_QUALIFIED_W_ROLE_REQUIRED"):
            materializer.finalize(CAP, None, "Q/current-t-role-materializer-v1/test-output")
        self.assertFalse((HERE / "test-output").exists())

    def test_refuses_cached_canonical_auxiliary_module(self):
        shadow = types.ModuleType("auxiliary_roles")
        shadow.__file__ = str(CAP / "python/auxiliary_roles.py")
        with mock.patch.dict(sys.modules, {"auxiliary_roles": shadow}):
            with self.assertRaisesRegex(ValueError, "STAGED_MODULE_CACHED_ORIGIN_MISMATCH"):
                materializer.load_pinned_staged_module("auxiliary_roles")

    def test_staged_loader_accepts_exact_synthetic_contract_only(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-t-role-") as tmp:
            root = Path(tmp)
            (root / "config").mkdir()
            workloads = json.loads((CAP / "config/workloads.json").read_text())
            (root / "config/workloads.json").write_text(json.dumps(workloads))
            (root / "staged").mkdir()
            for name in ("auxiliary_roles.py",):
                (root / "staged" / name).write_bytes((STAGED / name).read_bytes())
            (root / "staged" / "t_witness.py").write_text(
                "def validate(root, qualification, shared_identity, bound):\n"
                "    return [{'path': 'synthetic-witness.json', 'sha256': '" + "a" * 64 + "'}]\n")
            (root / "synthetic-witness.json").write_text("{}\n")
            (root / "evidence.json").write_text("{}\n")
            refs_dir = root / "refs"
            refs_dir.mkdir()
            rows = []
            templates = {t["template_id"]: t for t in workloads["operator_templates"]}
            for cell in workloads["operator_cells"]:
                template = templates[cell["template_id"]]
                plan = {"cell": {**cell, "template": template},
                        "sql_sha256": template["sql_sha256"], "query_executed": False}
                plan_raw = json.dumps(plan).encode()
                plan_path = refs_dir / f"{cell['cell_id']}-plan.json"
                plan_path.write_bytes(plan_raw)
                reference = {"identity": f"{cell['template_id']}-SF{cell['scale_factor']}",
                             "scale_factor": cell["scale_factor"],
                             "sql_sha256": template["sql_sha256"], "digest": {"synthetic": True}}
                ref_raw = json.dumps(reference).encode()
                ref_path = refs_dir / f"{cell['cell_id']}-reference.json"
                ref_path.write_bytes(ref_raw)
                rows.append({"cell_id": cell["cell_id"], "cell": cell, "template": template,
                    "preinvoke_plan": {"path": plan_path.relative_to(root).as_posix(), "sha256": sha(plan_raw)},
                    "reference": {"path": ref_path.relative_to(root).as_posix(), "sha256": sha(ref_raw)}})
            legacy = materializer.LEGACY_CHAIN
            current_chain = {key: {"path": f"synthetic/{key}.json", "bytes": 2,
                                   "sha256": "b" * 64} for key in materializer.CURRENT_CHAIN_KEYS}
            for ref in current_chain.values():
                p = root / ref["path"]
                p.parent.mkdir(exist_ok=True)
                p.write_bytes(b"{}")
            qualification = {
                "status": "PASSED_LOCAL_AUXILIARY_PREQUALIFICATION",
                "shared_worker_identity": {"source_freeze_sha256": "1" * 64,
                    "build_manifest_sha256": "2" * 64, "package_sha256": "3" * 64,
                    "telemetry_layer_sha256": "4" * 64},
                "scope": "LOCAL_FUNCTIONAL_W_AND_SYNTHETIC_T01_SHARED_SOURCE_ONLY",
                "bootstrap_helper_memory_qualified": False,
                "claims": {"bounded_digest_witness": True, "local_t_fixture_witness": True,
                    "aws_t_tested": False, "aws_w_tested": False,
                    "current_w_t01_bootstrap_witness": True},
                "evidence": [{"path": "evidence.json", "sha256": sha((root / "evidence.json").read_bytes())}],
                "local_t_witness_chain": legacy,
                "current_w_t01_bootstrap_chain": current_chain,
                "current_w_t01_raw_audit": materializer.CURRENT_RAW_AUDIT,
            }
            audit_path = root / materializer.CURRENT_RAW_AUDIT["path"]
            audit_path.parent.mkdir(parents=True)
            audit_path.write_bytes(b"x" * materializer.CURRENT_RAW_AUDIT["bytes"])
            qual_raw = json.dumps(qualification).encode()
            (root / "qualification.json").write_bytes(qual_raw)
            identity = {"source_freeze_sha256": "5" * 64,
                "build_manifest_sha256": "6" * 64, "worker_package_sha256": "7" * 64,
                "telemetry_layer_sha256": "8" * 64, "telemetry_layer_arn": "arn:synthetic"}
            role_manifest = {"source_freeze_sha256": "1" * 64,
                "build_manifest_sha256": "2" * 64, "package_sha256": "3" * 64,
                "telemetry_layer_sha256": "4" * 64}
            output_role = {"role": "output", "manifest_sha256": "9" * 64,
                "manifest": role_manifest,
                "functions": {1769: {"version": "1"}, 10240: {"version": "2"}}}
            qual_ref = {"path": "qualification.json", "sha256": sha(qual_raw)}
            manifest = {"schema_version": 1, "status": "QUALIFIED_AUXILIARY_T_ROLE",
                "main_identity": identity, "output_role_manifest_sha256": output_role["manifest_sha256"],
                "shared_worker_identity": {k: role_manifest[k] for k in (
                    "source_freeze_sha256", "build_manifest_sha256", "package_sha256", "telemetry_layer_sha256")},
                "scope": {"kind": "exact_operator_cells", "cells": sorted(c["cell_id"] for c in workloads["operator_cells"])},
                "workloads_sha256": sha((root / "config/workloads.json").read_bytes()),
                "qualification": qual_ref, "cells": rows}
            manifest_raw = json.dumps(manifest).encode()
            (root / "role.json").write_bytes(manifest_raw)
            spec = importlib.util.spec_from_file_location("auxiliary_roles", root / "staged" / "auxiliary_roles.py")
            module = importlib.util.module_from_spec(spec)
            sys.modules["auxiliary_roles"] = module
            sys.path.insert(0, str(root / "staged"))
            spec.loader.exec_module(module)
            ref = {"path": "role.json", "sha256": sha(manifest_raw)}
            loaded = module.load_t_role(root, ref, workloads, identity, output_role)
            self.assertEqual(len(loaded["cells"]), 112)
            self.assertEqual(loaded["functions"], output_role["functions"])

    def test_finalizer_emits_loader_valid_receipt_with_actual_t_evidence_and_synthetic_w(self):
        # The T evidence is the actual pinned legacy/current chain. Only W is
        # synthetic here, so this proves the emitted loader contract without
        # claiming W qualification or any AWS/Lambda execution.
        sys.path.insert(0, str(STAGED))
        sys.modules.pop("auxiliary_roles", None)
        sys.modules.pop("t_witness", None)
        import auxiliary_roles
        import t_witness
        shared = {"source_freeze_sha256": t_witness.CURRENT_W["source_manifest_sha256"],
            "build_manifest_sha256": t_witness.CURRENT_W["build_manifest_sha256"],
            "package_sha256": t_witness.CURRENT_W["worker_zip_sha256"],
            "telemetry_layer_sha256": t_witness.CURRENT_W["telemetry_layer_sha256"]}
        qualification = {"status": "PASSED_LOCAL_AUXILIARY_PREQUALIFICATION",
            "scope": "LOCAL_FUNCTIONAL_W_AND_SYNTHETIC_T01_SHARED_SOURCE_ONLY",
            "shared_worker_identity": shared, "bootstrap_helper_memory_qualified": False,
            "claims": materializer.CLAIMS, "local_t_witness_chain": materializer.LEGACY_CHAIN,
            "current_w_t01_bootstrap_chain": materializer.CURRENT_CHAIN_REFS,
            "current_w_t01_raw_audit": materializer.CURRENT_RAW_AUDIT}
        evidence = t_witness.validate(CAP, qualification, shared, auxiliary_roles.bound)
        with tempfile.TemporaryDirectory(prefix="t112-finalizer-") as tmp:
            root = Path(tmp)
            (root / "config").mkdir()
            for rel in (materializer.WORKLOADS, materializer.PREINVOKE_CATALOG):
                target = root / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((CAP / rel).read_bytes())
            _, _, rows = materializer.build_rows(CAP)
            refs = [{"path": materializer.WORKLOADS}, {"path": materializer.PREINVOKE_CATALOG}]
            for row in rows:
                refs.extend([row["preinvoke_plan"], row["reference"]])
            refs.extend(evidence)
            for ref in refs:
                source = CAP / ref["path"]
                target = root / ref["path"]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(source.read_bytes())
            (root / "config/campaign.json").write_text("{}\n")
            w_raw = b"synthetic W role fixture; not qualification evidence\n"
            (root / "synthetic-w-role.json").write_bytes(w_raw)
            identity = {"source_freeze_sha256": "9" * 64,
                "build_manifest_sha256": "8" * 64, "worker_package_sha256": "7" * 64,
                "telemetry_layer_sha256": "6" * 64, "telemetry_layer_arn": "arn:synthetic-runtime99"}
            manifest = {**shared, "main_identity": identity}
            output_role = {"role": "output", "manifest_sha256": sha(w_raw),
                "manifest": manifest,
                "functions": {1769: {"version": "17", "function_name": "synthetic-low",
                    "configuration": {"FunctionName": "synthetic-low"}},
                    10240: {"version": "9", "function_name": "synthetic-high",
                    "configuration": {"FunctionName": "synthetic-high"}}}}
            worker = types.ModuleType("worker_roles")
            worker.load_output_role = lambda *a, **k: output_role
            sys.modules.pop("auxiliary_roles", None)
            sys.modules.pop("t_witness", None)
            staged_aux = importlib.util.spec_from_file_location("auxiliary_roles", STAGED / "auxiliary_roles.py")
            aux_module = importlib.util.module_from_spec(staged_aux)
            sys.modules["auxiliary_roles"] = aux_module
            staged_aux.loader.exec_module(aux_module)
            w_ref = {"path": "synthetic-w-role.json", "sha256": sha(w_raw)}
            destination_rel = "Q/current-t-role-materializer-v1/synthetic-output"
            with mock.patch.object(materializer, "derive_main_identity", return_value=identity), \
                 mock.patch.dict(sys.modules, {"worker_roles": worker, "auxiliary_roles": aux_module}):
                result = materializer.finalize(root, w_ref, destination_rel)
                self.assertEqual(result["bound_preexecution_cells"], 112)
                self.assertFalse(result["lambda_invoked"])
                self.assertEqual(result["status"], "STAGED_T_ROLE_CANDIDATE_VALIDATED_NOT_INSTALLED")
                output_dir = root / destination_rel
                output_dir.mkdir(parents=True)
                role_raw = json.dumps(result["proposed_t_role_manifest"], sort_keys=True, indent=2).encode() + b"\n"
                qualification_raw = json.dumps(result["qualification_receipt"], sort_keys=True, indent=2).encode() + b"\n"
                (output_dir / "auxiliary-t-role.json").write_bytes(role_raw)
                (output_dir / "qualification.json").write_bytes(qualification_raw)
                role_ref = {"path": destination_rel + "/auxiliary-t-role.json", "sha256": sha(role_raw)}
                loaded = aux_module.load_t_role(root, role_ref, json.loads((root / materializer.WORKLOADS).read_bytes()), identity, output_role)
                self.assertEqual(len(loaded["cells"]), 112)
                emitted = json.loads((output_dir / "qualification.json").read_bytes())
                self.assertEqual(emitted["status"], "PASSED_LOCAL_AUXILIARY_PREQUALIFICATION")
                self.assertEqual(emitted["claims"], materializer.CLAIMS)
                self.assertEqual(emitted["shared_worker_identity"], shared)


if __name__ == "__main__":
    unittest.main(verbosity=2)
