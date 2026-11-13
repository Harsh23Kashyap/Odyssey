import ast
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

def find_cap_root(start):
    for candidate in (Path(start).resolve(), *Path(start).resolve().parents):
        if (candidate / "config/campaign.json").is_file() and (candidate / "python/controller.py").is_file():
            return candidate
    raise AssertionError("CAP_ROOT_NOT_FOUND")


CAP = find_cap_root(__file__)
STAGE = CAP / "Q/runtime99-v8-controller-transition-v1/source-contract/staged"
HERE = STAGE
STAGED_CONTROLLER = STAGE / "python/controller.py"
BRIDGE_PATH = STAGE / "python/runtime99_controller_bridge.py"
TRANSITION_PATH = STAGE / "python/current_native_qualification_transition.py"
sys.path.insert(0, str(STAGE / "python"))

def load_bridge():
    spec = importlib.util.spec_from_file_location("runtime99_bridge_test", BRIDGE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def load_transition():
    spec = importlib.util.spec_from_file_location("runtime99_transition_test", TRANSITION_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

class Runtime99BridgeTests(unittest.TestCase):
    def test_postinstall_q3_parent_review_replays_only_frozen_cas_and_tri_stays_inert(self):
        cap_path=STAGE/"python/readiness_cell_cap_extension.py"
        spec=importlib.util.spec_from_file_location("runtime99_three_cell_cap_postinstall_test",cap_path)
        cap=importlib.util.module_from_spec(spec); spec.loader.exec_module(cap)
        repo=next(p for p in Path(__file__).resolve().parents
                  if (p/"config/campaign.json").is_file() and (p/"evidence/source/freeze.json").is_file())
        q3_path=repo/cap.TRI_Q3_MODULE_REL
        q3_spec=importlib.util.spec_from_file_location("runtime99_q3_parent_for_test",q3_path)
        q3=importlib.util.module_from_spec(q3_spec); q3_spec.loader.exec_module(q3)
        with tempfile.TemporaryDirectory(prefix="runtime99-cap-postinstall-") as td:
            root=Path(td)
            def copy_rel(rel, source=None):
                src=(source or repo)/rel
                dst=root/rel; dst.parent.mkdir(parents=True,exist_ok=True)
                if rel == "python/fresh_qualification_budget_policy.py":
                    pin = q3.EXPECTED_SOURCE_PINS[rel]
                    archived = repo / "evidence/source/objects" / pin["sha256"]
                    raw = archived.read_bytes()
                    if len(raw) != pin["bytes"] or hashlib.sha256(raw).hexdigest() != pin["sha256"]:
                        raise AssertionError("historical budget policy source changed")
                    dst.write_bytes(raw)
                else:
                    shutil.copyfile(src,dst)
                return dst
            # The candidate tree models the actual successor bytes while its
            # Q3 replay data comes from the immutable runtime99 freeze below.
            copy_rel("python/readiness_cell_cap_extension.py",STAGE)
            for rel in cap.TRI_EXPECTED_SOURCE_PINS:
                copy_rel(rel, STAGE if rel in ("python/readiness_budget_epoch_admission.py",
                                               cap.TRI_BRIDGE_MODULE_REL) else repo)
            for rel in cap.TRI_Q3_MODULE_REF,:
                copy_rel(rel["path"])
            q3_paths=set(q3.EXPECTED_SOURCE_PINS)|set(q3.PATCHED_SOURCE_BEFORE)|set(q3.EXPECTED_PATCH_PATHS)
            q3_paths.update((q3.CANDIDATE_REL,q3.OWNER_REL,q3.REVIEW_REL,q3.ACTIVATION_REL))
            for rel in sorted(q3_paths):
                if rel=="python/readiness_cell_cap_extension.py" or rel in q3.EXPECTED_PATCH_PATHS: continue
                copy_rel(rel)
            for rel in (cap.TRI_OWNER_REL,
                        cap.TRI_DIR+"/runtime99-continuity-v1/contract.json",
                        cap.TRI_DIR+"/runtime99-continuity-v1/validation-result-v2.json",
                        "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v2/python/runtime99_readiness_continuity.py"):
                copy_rel(rel)
            legacy_candidate=json.loads((repo/(cap.TRI_DIR+"/candidate-v3.json")).read_bytes())
            legacy_candidate["schema"]="readiness-cell-cap-extension-three-cell-candidate-v5"
            legacy_candidate["source_pins"]=cap.TRI_EXPECTED_SOURCE_PINS
            candidate_path=root/cap.TRI_CANDIDATE_REL
            candidate_path.parent.mkdir(parents=True,exist_ok=True)
            candidate_path.write_text(json.dumps(legacy_candidate,sort_keys=True,indent=2)+"\n")
            freeze_rel="evidence/source/objects/"+cap.TRI_Q3_RUNTIME99_FREEZE_SHA256
            copy_rel(freeze_rel)
            frozen=json.loads((root/freeze_rel).read_bytes())
            for row in frozen["artifacts"]:
                if row.get("path") in q3.EXPECTED_PATCH_PATHS:
                    copy_rel("evidence/source/objects/"+row["sha256"])
            config=json.loads((root/"config/campaign.json").read_bytes())
            contract=json.loads((root/"python/readiness_budget_epoch_contract.json").read_bytes())
            caps={cell:count+2 for cell,count in contract["scope"]["baseline_current_campaign_dispatches"].items()}
            result=cap.apply_readiness_cell_cap_extension(root,config,caps,cap.EXPECTED_AMENDMENT)
            self.assertEqual(len(result),40)
            self.assertEqual(result["Q3-sf2-m10240-n1"],9)
            self.assertEqual(result["Q6-sf2-m10240-n1"],5)
            self.assertEqual(result["Q1-sf5-m10240-n1"],5)
            self.assertEqual(result["Q6-sf5-m10240-n2"],4)
            expected=dict(caps); expected["Q3-sf2-m10240-n1"]=9
            self.assertEqual(result,expected)
            first=next(row for row in frozen["artifacts"] if row.get("path") in q3.EXPECTED_PATCH_PATHS)
            parent_object=root/"evidence/source/objects"/first["sha256"]
            parent_object.write_bytes(b"tampered historical parent")
            with self.assertRaisesRegex(cap.ReadinessCellCapExtensionError,
                                        "TRI_Q3_PARENT_PATCH_CAS"):
                cap.apply_readiness_cell_cap_extension(root,config,caps,cap.EXPECTED_AMENDMENT)

    def test_r10_parent_generation_keeps_normal_runtime_without_bridge_fallback(self):
        tree = ast.parse(STAGED_CONTROLLER.read_text())
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                        and n.name == "resolve_operation_generation")
        module_ast = ast.Module(body=[function], type_ignores=[])
        current = SimpleNamespace(
            source_freeze_sha256="99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084",
            build_manifest_sha256="2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b")
        calls = []
        deployment_module = types.ModuleType("deployment_generation")
        deployment_module.resolve_generation = lambda *a, **kw: current
        bridge_module = types.ModuleType("runtime99_controller_bridge")
        bridge_module.runtime99_bridge_authority_selected = lambda root: False
        bridge_module.resolve_runtime99 = lambda *a, **kw: calls.append((a, kw)) or ("wrong", "bridge")
        old_dep = sys.modules.get("deployment_generation")
        old_bridge = sys.modules.get("runtime99_controller_bridge")
        try:
            sys.modules["deployment_generation"] = deployment_module
            sys.modules["runtime99_controller_bridge"] = bridge_module
            ns = {}
            exec(compile(module_ast, str(STAGED_CONTROLLER), "exec"), ns)
            result = ns["resolve_operation_generation"]("root", {"campaign_id":"lambda-granular-v3-capture-r10"}, "worker", "layer", purpose="readiness")
            self.assertEqual(result, (current, None))
            self.assertEqual(calls, [])
        finally:
            if old_dep is None: sys.modules.pop("deployment_generation", None)
            else: sys.modules["deployment_generation"] = old_dep
            if old_bridge is None: sys.modules.pop("runtime99_controller_bridge", None)
            else: sys.modules["runtime99_controller_bridge"] = old_bridge

    def test_r10_parent_with_selected_bridge_never_calls_legacy_resolver(self):
        tree = ast.parse(STAGED_CONTROLLER.read_text())
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                        and n.name == "resolve_operation_generation")
        current = SimpleNamespace(
            source_freeze_sha256="99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc0f8078b084",
            build_manifest_sha256="2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b")
        calls = []
        deployment_module = types.ModuleType("deployment_generation")
        deployment_module.resolve_generation = lambda *a, **kw: (_ for _ in ()).throw(
            AssertionError("selected bridge fell through to legacy resolver"))
        bridge_module = types.ModuleType("runtime99_controller_bridge")
        bridge_module.runtime99_bridge_authority_selected = lambda root: True
        expected = ("validated-runtime", {"status": "RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_VERIFIED"})
        bridge_module.resolve_runtime99 = lambda *a, **kw: calls.append((a, kw)) or expected
        old_dep = sys.modules.get("deployment_generation")
        old_bridge = sys.modules.get("runtime99_controller_bridge")
        try:
            sys.modules["deployment_generation"] = deployment_module
            sys.modules["runtime99_controller_bridge"] = bridge_module
            ns = {}
            exec(compile(ast.Module(body=[function], type_ignores=[]), str(STAGED_CONTROLLER), "exec"), ns)
            result = ns["resolve_operation_generation"]("root", {"campaign_id":"lambda-granular-v3-capture-r10"},
                                                        "worker", "layer", purpose="readiness")
            self.assertEqual(result, expected)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][1], {"purpose":"readiness"})
        finally:
            if old_dep is None: sys.modules.pop("deployment_generation", None)
            else: sys.modules["deployment_generation"] = old_dep
            if old_bridge is None: sys.modules.pop("runtime99_controller_bridge", None)
            else: sys.modules["runtime99_controller_bridge"] = old_bridge

    def test_r10_successor_routes_to_explicit_bridge(self):
        tree = ast.parse(STAGED_CONTROLLER.read_text())
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                        and n.name == "resolve_operation_generation")
        current = SimpleNamespace(source_freeze_sha256="successor-freeze",
                                  build_manifest_sha256="successor-build")
        calls = []
        deployment_module = types.ModuleType("deployment_generation")
        deployment_module.resolve_generation = lambda *a, **kw: current
        bridge_module = types.ModuleType("runtime99_controller_bridge")
        bridge_module.runtime99_bridge_authority_selected = lambda root: True
        expected = ("runtime99-generation", {"status":"RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_VERIFIED"})
        bridge_module.resolve_runtime99 = lambda *a, **kw: calls.append((a, kw)) or expected
        old_dep = sys.modules.get("deployment_generation")
        old_bridge = sys.modules.get("runtime99_controller_bridge")
        try:
            sys.modules["deployment_generation"] = deployment_module
            sys.modules["runtime99_controller_bridge"] = bridge_module
            ns = {}
            exec(compile(ast.Module(body=[function], type_ignores=[]), str(STAGED_CONTROLLER), "exec"), ns)
            result = ns["resolve_operation_generation"]("root", {"campaign_id":"lambda-granular-v3-capture-r10"}, "worker", "layer", purpose="calibration")
            self.assertEqual(result, expected)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][1], {"purpose":"calibration"})
        finally:
            if old_dep is None: sys.modules.pop("deployment_generation", None)
            else: sys.modules["deployment_generation"] = old_dep
            if old_bridge is None: sys.modules.pop("runtime99_controller_bridge", None)
            else: sys.modules["runtime99_controller_bridge"] = old_bridge

    def test_bridge_resolver_preserves_legacy_default_without_selector(self):
        bridge=load_bridge(); expected=object(); calls=[]
        deployment=types.SimpleNamespace(resolve_generation=lambda *a,**kw: calls.append((a,kw)) or expected)
        with tempfile.TemporaryDirectory() as td:
            with patch.dict(sys.modules, {"deployment_generation": deployment}), \
                 patch.object(bridge,"_verify_source_transition",
                       side_effect=AssertionError("inactive bridge ran strict source gate")):
                result=bridge.resolve_runtime99(td,{"campaign_id":"lambda-granular-v3-capture-r10"},
                                                "worker.zip","layer.zip",purpose="readiness")
            self.assertIs(result[0],expected)
            self.assertIsNone(result[1])
            self.assertEqual(len(calls),1)

    def test_inactive_context_needs_no_successor_source_documents(self):
        bridge=load_bridge()
        with tempfile.TemporaryDirectory() as td:
            self.assertIsNone(bridge.validate_runtime99_context(
                td, {"campaign_id":"lambda-granular-v3-capture-r10"}, None, None, None))

    def test_partial_bridge_selector_never_falls_back_to_legacy(self):
        bridge=load_bridge(); sentinel=RuntimeError("selected bridge must validate")
        deployment=types.SimpleNamespace(resolve_generation=lambda *a,**kw:
                                         (_ for _ in ()).throw(AssertionError("invalid selected bridge fell back")))
        with tempfile.TemporaryDirectory() as td:
            candidate=Path(td)/bridge.CANDIDATE_REL
            candidate.parent.mkdir(parents=True); candidate.write_text("{}")
            with patch.dict(sys.modules, {"deployment_generation": deployment}), \
                 patch.object(bridge,"_verify_source_transition",side_effect=sentinel) as strict:
                with self.assertRaisesRegex(RuntimeError,"selected bridge must validate"):
                    bridge.resolve_runtime99(td,{"campaign_id":"lambda-granular-v3-capture-r10"},
                                             "worker.zip","layer.zip")
            strict.assert_called_once()

    def test_inactive_dispatch_lock_rejects_bridge_authority_added_after_context(self):
        bridge=load_bridge()
        with tempfile.TemporaryDirectory() as td:
            self.assertIsNone(bridge.assert_runtime99_bridge_locked(td,{},None,None,None,None))
            candidate=Path(td)/bridge.CANDIDATE_REL
            candidate.parent.mkdir(parents=True); candidate.write_text("{}")
            with self.assertRaisesRegex(bridge.Runtime99BridgeError,
                                        "BRIDGE_AUTHORITY_APPEARED_AFTER_CONTEXT"):
                bridge.assert_runtime99_bridge_locked(td,{},None,None,None,None)

    def test_missing_bridge_authority_fails_closed(self):
        bridge = load_bridge()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            with self.assertRaisesRegex(bridge.Runtime99BridgeError, "PATH_MISSING"):
                bridge.validate_active_bridge_authority(root)

    def test_parent_replay_uses_verified_cas_bytes_when_live_successor_differs(self):
        gate = load_transition()
        old = b"parent source bytes"
        new = b"installed successor source bytes"
        digest = hashlib.sha256(old).hexdigest()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            live = root / "python/controller.py"
            live.parent.mkdir(parents=True)
            live.write_bytes(new)
            cas = root / "evidence/source/objects" / digest
            cas.parent.mkdir(parents=True)
            cas.write_bytes(old)
            rows = {"python/controller.py": {"bytes": len(old), "sha256": digest}}
            with self.assertRaisesRegex(gate.TransitionError, "SUCCESSOR_CHANGED_SOURCE_BYTES"):
                gate.verify_changed_source_bytes(root, ["python/controller.py"], rows)
            gate.verify_changed_source_bytes(root, ["python/controller.py"], rows, source_objects=True)
            cas.write_bytes(b"tampered parent object")
            with self.assertRaisesRegex(gate.TransitionError, "PARENT_SOURCE_OBJECT_BYTES"):
                gate.verify_changed_source_bytes(root, ["python/controller.py"], rows, source_objects=True)

    def test_historical_normalized_gate_delta_reads_after_row_cas_only_in_parent_replay(self):
        gate=load_transition()
        path="python/current_native_qualification_transition.py"
        parent=b"old gate bytes"; parent_sha=hashlib.sha256(parent).hexdigest()
        frozen=b"AUTHORITY_SHA256=None\n"; frozen_sha=hashlib.sha256(frozen).hexdigest()
        after={path:{"bytes":len(frozen),"sha256":frozen_sha}}
        patch_row={path:{"before":{"bytes":len(parent),"sha256":parent_sha},
            "after":{"bytes":len(frozen),"normalized_sha256":gate.normalized_gate_sha256(frozen)}}}
        before={path:{"bytes":len(parent),"sha256":parent_sha}}
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); live=root/path; live.parent.mkdir(parents=True)
            live.write_bytes(b"AUTHORITY_SHA256=\""+b"1"*64+b"\"\n")
            cas=root/"evidence/source/objects"/frozen_sha; cas.parent.mkdir(parents=True); cas.write_bytes(frozen)
            with self.assertRaisesRegex(gate.TransitionError,"NORMALIZED_GATE_BYTES"):
                gate.exact_delta(before,after,patch_row,root)
            gate.RUNTIME99_USE_PARENT_GATE_SNAPSHOT=True
            try:
                self.assertEqual(gate.exact_delta(before,after,patch_row,root),[path])
                cas.write_bytes(b"tampered historical gate")
                with self.assertRaises(Exception):
                    gate.exact_delta(before,after,patch_row,root)
            finally:
                gate.RUNTIME99_USE_PARENT_GATE_SNAPSHOT=False

    def test_locked_dispatch_requires_provenance_before_any_lookup(self):
        bridge = load_bridge()
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaisesRegex(bridge.Runtime99BridgeError,
                                       "BRIDGE_LOCKED_PROVENANCE_REQUIRED"):
                bridge.assert_runtime99_bridge_locked(td, {}, None, None, None, {})

    def test_source_gate_preflight_checks_exact_staged_patch_map_and_stays_pending(self):
        gate = load_transition()
        patch_paths = sorted(gate.RUNTIME99_CONTROLLER_PATCH_PATHS | gate.RUNTIME99_TEST_PATCH_PATHS)
        repo = Path(os.environ.get("EDINBURGH_TEST_SOURCE_ROOT") or next(p for p in Path(__file__).resolve().parents
                    if (p / "config/campaign.json").is_file() and (p / "evidence/source/freeze.json").is_file())).resolve()
        immutable_parent = repo / "Q/current-output-role-pretransition-source-bytes-v1"
        current_freeze_raw = (immutable_parent / gate.CONTROLLER_SOURCE_CURRENT["freeze"]["path"]).read_bytes()
        current_freeze = json.loads(current_freeze_raw)
        controller_rows = {row["path"]: {"bytes": row["bytes"], "sha256": row["sha256"]}
                           for row in current_freeze["artifacts"]}
        parent_rows = {}
        manifest_rows = []
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for rel in ("evidence/source/freeze.json", "evidence/build/manifest.json"):
                destination = root / rel
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(immutable_parent / rel, destination)
            staged_root = root / "bundle/staged"
            for index, rel in enumerate(patch_paths):
                raw = ("new-source-" + str(index)).encode()
                dest = staged_root / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(raw)
                dest.chmod(0o644)
                new = rel in {"python/runtime99_controller_bridge.py",
                              "python/runtime99_readiness_continuity.py"}
                old_raw = ("old-source-" + str(index)).encode()
                if not new:
                    parent_rows[rel] = {"bytes":len(old_raw),"sha256":hashlib.sha256(old_raw).hexdigest()}
                manifest_rows.append({
                    "path":rel,
                    "parent_source_bytes":None if new else len(old_raw),
                    "parent_source_sha256":None if new else hashlib.sha256(old_raw).hexdigest(),
                    "candidate_new_file":new,
                    "current_controller_source":controller_rows.get(rel),
                    "staged_bytes":len(raw),
                    "staged_sha256":hashlib.sha256(raw).hexdigest(),
                    "staged_mode":0o644,
                })
            parent_freeze = {"artifacts": [
                {"path": rel, "bytes": row["bytes"], "sha256": row["sha256"]}
                for rel, row in sorted(parent_rows.items())
            ]}
            manifest = {"status":"RUNTIME99_V8_COMPOSITE_SOURCE_CANDIDATE_PENDING_REVIEW",
                        "parent_freeze_sha256":gate.RUNTIME99_SOURCE_PARENT["source_freeze_sha256"],
                        "controller_source_parent":gate.CONTROLLER_SOURCE_PARENT,
                        "immutable_controller_source_parent_snapshots":gate.CONTROLLER_SOURCE_PARENT_HISTORY,
                        "files":manifest_rows}
            manifest_raw = json.dumps(manifest,sort_keys=True,separators=(",",":")).encode()
            manifest_path = root / "bundle/staged-manifest.json"
            manifest_path.parent.mkdir(parents=True,exist_ok=True)
            manifest_path.write_bytes(manifest_raw)
            prior = {"binding":{"successor":{
                "source_freeze_sha256":gate.RUNTIME99_SOURCE_PARENT["source_freeze_sha256"],
                "build_manifest_sha256":gate.RUNTIME99_SOURCE_PARENT["build_manifest_sha256"]},
                "proof_refs":[],"native_artifacts":{}}}
            generation = SimpleNamespace(source_freeze_sha256=gate.RUNTIME99_SOURCE_PARENT["source_freeze_sha256"],
                build_manifest_sha256=gate.RUNTIME99_SOURCE_PARENT["build_manifest_sha256"],
                worker_package_sha256=gate.RUNTIME99_SOURCE_PARENT["worker_package_sha256"],
                telemetry_layer_sha256=gate.RUNTIME99_SOURCE_PARENT["telemetry_layer_sha256"],
                function_prefix=gate.RUNTIME99_SOURCE_PARENT["function_prefix"])
            index = {"functions":[{"memory_mb":10240,"function_name":"fixture","version":"1",
                "package_sha256":gate.RUNTIME99_SOURCE_PARENT["worker_package_sha256"]}]}
            with patch.object(gate,"_verify_immutable_parent_native_to_runtime99",return_value=prior), \
                 patch.object(gate,"_runtime99_parent_view",return_value=(parent_freeze, {}, index, generation, {}, {}, {})):
                result = gate.preflight_runtime99_controller_successor(root,{},
                    {"path":"bundle/staged-manifest.json","bytes":len(manifest_raw),
                     "sha256":hashlib.sha256(manifest_raw).hexdigest()})
                self.assertEqual(result["source_patch_paths"],patch_paths)
                (staged_root/patch_paths[0]).write_bytes(b"tampered")
                with self.assertRaisesRegex(gate.TransitionError,"RUNTIME99_PREFLIGHT_SOURCE_IDENTITY"):
                    gate.preflight_runtime99_controller_successor(root,{},
                        {"path":"bundle/staged-manifest.json","bytes":len(manifest_raw),
                         "sha256":hashlib.sha256(manifest_raw).hexdigest()})
            self.assertEqual(result["status"],"RUNTIME99_CONTROLLER_SUCCESSOR_PREFLIGHT_VALIDATED_PENDING_ROOT_REVIEW")
            self.assertTrue(result["root_review_pending"])
            self.assertFalse(result["campaign_admission"])
            self.assertEqual(result["source_patch_paths"],patch_paths)

    def test_source_preflight_rejects_missing_required_patch(self):
        gate = load_transition()
        included=sorted(gate.RUNTIME99_CONTROLLER_PATCH_PATHS - {"python/runtime99_readiness_continuity.py"})
        before={p:{"bytes":4,"sha256":"0"*64} for p in included}
        after={p:{"bytes":4,"sha256":"1"*64} for p in included}
        patch_map={p:{"before":before[p],"after":after[p]} for p in included}
        with self.assertRaisesRegex(gate.TransitionError,"RUNTIME99_REQUIRED_PATCH_MISSING"):
            gate._controller_patch_rows(before,after,patch_map)

    def test_source_preflight_rejects_patch_outside_allowlist(self):
        gate=load_transition()
        before={"python/unrelated.py":{"bytes":1,"sha256":"0"*64}}
        after={"python/unrelated.py":{"bytes":1,"sha256":"1"*64}}
        patch_map={"python/unrelated.py":{"before":before["python/unrelated.py"],
                                         "after":after["python/unrelated.py"]}}
        with self.assertRaisesRegex(gate.TransitionError,"RUNTIME99_PATCH_ALLOWLIST"):
            gate._controller_patch_rows(before,after,patch_map)

    def test_source_gate_candidate_selects_strict_branch_without_legacy_fallback(self):
        gate = load_transition()
        called=[]
        sentinel=RuntimeError("strict_runtime99_branch")
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            candidate=root/gate.RUNTIME99_SOURCE_CANDIDATE_PATH
            candidate.parent.mkdir(parents=True,exist_ok=True)
            candidate.write_text("{}")
            with patch.object(gate,"_verify_runtime99_controller_successor",side_effect=sentinel) as strict, \
                 patch.object(gate,"_verify_parent_551_to_runtime99",side_effect=lambda *a:called.append("legacy")):
                with self.assertRaisesRegex(RuntimeError,"strict_runtime99_branch"):
                    gate.verify(root,{})
            strict.assert_called_once()
            self.assertEqual(called,[])

    def test_partial_new_transition_selector_never_falls_back(self):
        gate=load_transition()
        called=[]
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            review=root/gate.RUNTIME99_SOURCE_REVIEW_PATH
            review.parent.mkdir(parents=True,exist_ok=True)
            review.write_text("{}")
            with patch.object(gate,"_verify_parent_551_to_runtime99",side_effect=lambda *a:called.append("legacy")):
                with self.assertRaisesRegex(gate.TransitionError,"REQUIRED_REVIEW_FILE_MISSING"):
                    gate.verify(root,{})
            self.assertEqual(called,[])

    def test_execute_attempt_threads_bridge_into_real_dispatch_lock(self):
        import contextlib
        import uuid
        import time
        import shutil
        tree = ast.parse(STAGED_CONTROLLER.read_text())
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "execute_attempt")
        calls = []
        bridge = {"status":"RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_VERIFIED"}
        bridge_module = types.ModuleType("runtime99_controller_bridge")
        bridge_module.assert_runtime99_bridge_locked = lambda *args, **kwargs: calls.append((args, kwargs))
        admission_module = types.ModuleType("readiness_budget_epoch_admission")
        admission_module.admit_readiness_dispatch = lambda *args: None
        remote_module = types.ModuleType("remote_archive")
        remote_module.enforce_cache = lambda *args: None
        class Timer:
            def __init__(self, *args, **kwargs): self.directory = args[0]
            def activate(self): return contextlib.nullcontext()
        class State:
            eligible_attempt_ids = None
            def consume(self, row): pass
        class StopBeforeAppend(RuntimeError): pass
        namespace = {"Path":Path, "uuid":uuid, "time":time,
            "shutil":types.SimpleNamespace(disk_usage=lambda root: SimpleNamespace(free=60*1024**3)),
            "ControllerTimings":Timer, "timed_call":lambda name, fn, *a, **kw: fn(*a, **kw),
            "build_request":lambda *a: {"trace_enabled":False},
            "atomic_create_json":lambda *a: None, "digest":lambda path: "0"*64,
            "ledger_path":lambda root, block: Path(root)/"ledger.jsonl",
            "shared_budget_lock":lambda *a: contextlib.nullcontext(),
            "calibration_epoch_requested":lambda *a: False,
            "assert_dispatch_budget":lambda *a: (_ for _ in ()).throw(StopBeforeAppend()),
            "append_jsonl":lambda *a: self.fail("must stop before dispatch append"),
            "Path":Path}
        old = {name:sys.modules.get(name) for name in ("runtime99_controller_bridge","readiness_budget_epoch_admission","remote_archive")}
        try:
            sys.modules["runtime99_controller_bridge"] = bridge_module
            sys.modules["readiness_budget_epoch_admission"] = admission_module
            sys.modules["remote_archive"] = remote_module
            exec(compile(ast.Module(body=[function], type_ignores=[]), str(STAGED_CONTROLLER), "exec"), namespace)
            with tempfile.TemporaryDirectory() as td:
                root=Path(td)
                main_deployment={"function_name":"main-m1769","version":"1","package_sha256":"main-p"}
                role_deployment={"function_name":"role-m1769","version":"2","package_sha256":"role-p"}
                selection={"role":"auxiliary_t","deployment":role_deployment,
                           "role_manifest_sha256":"role-manifest"}
                with self.assertRaises(StopBeforeAppend):
                    namespace["execute_attempt"](root,{"campaign_id":"lambda-granular-v3-capture-r10"},
                        "auxiliary",{"cell_id":"cell","memory_mb":1769},State(),object(),object(),role_deployment,
                        worker_selection=selection,generation_bridge=bridge,
                        main_generation_deployment=main_deployment)
            self.assertEqual(len(calls),1)
            self.assertIs(calls[0][0][5],bridge)
            self.assertEqual(calls[0][0][6],"auxiliary")
            self.assertEqual(calls[0][1]["main_deployment"],main_deployment)
            self.assertEqual(calls[0][1]["worker_selection"],selection)
        finally:
            for name,module in old.items():
                if module is None: sys.modules.pop(name,None)
                else: sys.modules[name]=module

    def test_bridge_matches_unique_deployment_rows_at_all_campaign_memories(self):
        bridge=load_bridge()
        rows=[{"memory_mb":m,"function_name":f"f-{m}","version":"1","package_sha256":f"p-{m}"}
              for m in (1769,3072,6144,10240)]
        for row in rows:
            with self.subTest(memory=row["memory_mb"]):
                self.assertIs(bridge._matching_generation_row({"functions":rows},row,"TEST"),row)
        with self.assertRaisesRegex(bridge.Runtime99BridgeError,"DEPLOYMENT_NOT_UNIQUE"):
            bridge._matching_generation_row({"functions":rows+[dict(rows[0])]},rows[0],"TEST")
        with self.assertRaisesRegex(bridge.Runtime99BridgeError,"DEPLOYMENT_NOT_UNIQUE"):
            bridge._matching_generation_row({"functions":rows},dict(rows[0],package_sha256="wrong"),"TEST")

    def test_source_gate_normalizes_actual_full_gate_body(self):
        gate=load_transition()
        raw=TRANSITION_PATH.read_bytes()
        normalized=gate.normalized_runtime99_gate_sha256(raw)
        self.assertEqual(normalized,gate.RUNTIME99_SOURCE_AUTHORITY_SHA256)
        bound,count=__import__("re").subn(rb'(?m)^RUNTIME99_SOURCE_AUTHORITY_SHA256="[0-9a-f]{64}"$',b'RUNTIME99_SOURCE_AUTHORITY_SHA256=None',raw,count=1)
        self.assertEqual(count,1)
        self.assertEqual(gate.normalized_runtime99_gate_sha256(bound),normalized)

    def test_current_prefreeze_adapter_uses_installed_gate_epoch(self):
        path=CAP/"python/hosted_native_adoption/hosted_native_adoption_candidate.py"
        spec=importlib.util.spec_from_file_location("current_prefreeze_epoch_test",path)
        adapter=importlib.util.module_from_spec(spec);spec.loader.exec_module(adapter)
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);(root/"python").mkdir()
            (root/"python/current_native_qualification_transition.py").write_text(
                "RUNTIME99_SOURCE_REVIEW_PATH='evidence/epochs/current/source-review.json'\n")
            self.assertEqual(adapter._active_prefreeze_review_rel(root),
                "evidence/epochs/current/prefreeze-source-root-review-v1.json")

    def test_current_prefreeze_adapter_refuses_missing_or_unsafe_epoch_selector(self):
        path=CAP/"python/hosted_native_adoption/hosted_native_adoption_candidate.py"
        spec=importlib.util.spec_from_file_location("current_prefreeze_epoch_refusal_test",path)
        adapter=importlib.util.module_from_spec(spec);spec.loader.exec_module(adapter)
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);(root/"python").mkdir()
            gate=root/"python/current_native_qualification_transition.py"
            for body in ("missing_selector=True\n","RUNTIME99_SOURCE_REVIEW_PATH='../escape.json'\n"):
                gate.write_text(body)
                with self.assertRaisesRegex(adapter.Refused,"RUNTIME99_PREFREEZE_SELECTOR_MISSING_OR_UNSAFE"):
                    adapter._active_prefreeze_review_rel(root)

    def test_prefreeze_adapter_requires_exact_review_and_rechecks_live_patch_bytes(self):
        adapter_path=STAGE/"python/hosted_native_adoption/hosted_native_adoption_candidate.py"
        spec=importlib.util.spec_from_file_location("runtime99_adoption_test",adapter_path)
        adapter=importlib.util.module_from_spec(spec); spec.loader.exec_module(adapter)
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            (root/"config").mkdir(); (root/"config/telemetry-allocation-contract-v2.json").write_text("{}")
            runtime={"source_freeze_sha256":"f","build_manifest_sha256":"b",
                "deployment_index_sha256":"i","worker_package_sha256":"w",
                "telemetry_layer_sha256":"l","function_prefix":"p"}
            rel="python/controller.py"; live=root/rel; live.parent.mkdir(parents=True); live.write_bytes(b"new"); live.chmod(0o644)
            old={"bytes":3,"sha256":hashlib.sha256(b"old").hexdigest()}
            after={"bytes":3,"sha256":hashlib.sha256(b"new").hexdigest()}
            patch_map={rel:{"before":old,"after":after}}
            parent_freeze={"artifacts":[{"path":rel,**old,"mode":0o644}]}
            (root/"parent.json").write_text(json.dumps(parent_freeze))
            staged_ref={"path":"candidate/staged-manifest.json","bytes":1,"sha256":"x"}
            result={"status":"RUNTIME99_CONTROLLER_SUCCESSOR_PREFLIGHT_VALIDATED_PENDING_ROOT_REVIEW",
                "runtime_parent":runtime,"source_patch_paths":[rel],"source_patch_map":patch_map,
                "prior_native_proof_refs":[{"path":"proof.json","bytes":1,"sha256":"a"}],
                "staged_manifest_ref":staged_ref,
                "parent_refs":{"freeze":{"path":"parent.json","bytes":len(json.dumps(parent_freeze)),"sha256":hashlib.sha256(json.dumps(parent_freeze).encode()).hexdigest()}}}
            # Use exact serialized parent bytes for the pinned reference.
            parent_raw=json.dumps(parent_freeze).encode(); (root/"parent.json").write_bytes(parent_raw)
            result["parent_refs"]["freeze"]={"path":"parent.json","bytes":len(parent_raw),"sha256":hashlib.sha256(parent_raw).hexdigest()}
            gate_dir=root/"python"; gate_dir.mkdir(exist_ok=True)
            fake_gate = "import json\nfrom pathlib import Path\nRUNTIME99_SOURCE_PARENT={'source_freeze_sha256': 'f', 'build_manifest_sha256': 'b', 'deployment_index_sha256': 'i', 'worker_package_sha256': 'w', 'telemetry_layer_sha256': 'l', 'function_prefix': 'p'}\ndef preflight_runtime99_controller_successor(root,allocation,ref):\n return json.loads((Path(root)/'actual-preflight.json').read_text())"
            (gate_dir/"current_native_qualification_transition.py").write_text(fake_gate)
            (root/"actual-preflight.json").write_text(json.dumps(result))
            manifest={"files":[{"path":rel,"staged_bytes":3,"staged_sha256":after["sha256"],"staged_mode":0o644}]}
            manifest_raw=json.dumps(manifest).encode(); manifest_path=root/staged_ref["path"]; manifest_path.parent.mkdir(parents=True)
            manifest_path.write_bytes(manifest_raw); staged_ref.update(bytes=len(manifest_raw),sha256=hashlib.sha256(manifest_raw).hexdigest()); result["staged_manifest_ref"]=staged_ref
            (root/"actual-preflight.json").write_text(json.dumps(result))
            result_raw=json.dumps(result).encode(); result_path=root/"preflight-result.json"; result_path.write_bytes(result_raw)
            review={"schema":"runtime99-controller-prefreeze-source-plan-root-review-v1",
                "status":"ROOT_REVIEWED_RUNTIME99_CONTROLLER_PREFREEZE_SOURCE_PLAN","reviewed_by":"root",
                "staged_manifest_ref":staged_ref,"preflight_result_ref":{"path":"preflight-result.json","bytes":len(result_raw),"sha256":hashlib.sha256(result_raw).hexdigest()},
                "parent_runtime":runtime,"allowed_source_paths":[rel],"source_patch_map":patch_map,
                "native_parent_proof_refs":result["prior_native_proof_refs"],"campaign_admission":False,
                "deployment_authorized":False,"dispatch_authorized":False,"query_invoked":False}
            review_path=root/"prefreeze-review.json"; review_path.write_text(json.dumps(review))
            with patch.object(adapter,"CONTROLLER_GATE_PATH","python/current_native_qualification_transition.py"), \
                 patch.object(adapter,"RUNTIME99_PREFREEZE_REVIEW_PATH","prefreeze-review.json"):
                verified=adapter.runtime99_controller_source_bridge(root)
                self.assertEqual(verified["source_patch_paths"],[rel])
                live.write_bytes(b"bad")
                with self.assertRaisesRegex(adapter.Refused,"RUNTIME99_PREFREEZE_INSTALLED_BYTES"):
                    adapter.runtime99_controller_source_bridge(root)

    def test_controller_config_bridge_returns_after_runtime99_parent_config_check(self):
        adapter_path=STAGE/"python/hosted_native_adoption/hosted_native_adoption_candidate.py"
        spec=importlib.util.spec_from_file_location("runtime99_adoption_controller_config_test",adapter_path)
        adapter=importlib.util.module_from_spec(spec); spec.loader.exec_module(adapter)
        original_raw=b"native archive model protocol"; current_raw=b"runtime99 model protocol"
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); (root/"config").mkdir(); (root/"python").mkdir()
            (root/"evidence/source/objects").mkdir(parents=True)
            cfg=root/"config/model-protocol.json"; cfg.write_bytes(current_raw); cfg.chmod(0o644)
            archived=root/"evidence/source/objects"/hashlib.sha256(original_raw).hexdigest()
            archived.write_bytes(original_raw)
            (root/"python/current_native_qualification_transition.py").write_text("must not be imported by this branch\\n")
            prefreeze_rel="prefreeze-review.json"; (root/prefreeze_rel).write_text("review marker")
            current_row={"bytes":len(current_raw),"sha256":hashlib.sha256(current_raw).hexdigest()}
            full_parent_row={"path":adapter.CONTROLLER_CONFIG_PATH,
                "archived_path":"evidence/source/objects/"+current_row["sha256"],**current_row}
            bridge={"status":"ROOT_REVIEWED_RUNTIME99_PREFREEZE_SOURCE_PLAN_VERIFIED_NOT_ADMISSION",
                "source_patch_paths":["python/controller.py"],
                "parent_rows":{adapter.CONTROLLER_CONFIG_PATH:full_parent_row},
                "parent_freeze_sha256":"99-parent-freeze"}
            with patch.object(adapter,"RUNTIME99_PREFREEZE_REVIEW_PATH",prefreeze_rel), \
                 patch.object(adapter,"runtime99_controller_source_bridge",return_value=bridge):
                result=adapter.controller_config_bridge(root,{"path":adapter.CONTROLLER_CONFIG_PATH,
                    "bytes":len(original_raw),"sha256":hashlib.sha256(original_raw).hexdigest(),"mode":0o644})
            self.assertEqual(result["status"],"LOCAL_CONTROLLER_CONFIG_BYTES_NATIVE_PROOF_CHECKED_NOT_ADMISSION")
            self.assertEqual(result["runtime99_parent_freeze_sha256"],"99-parent-freeze")
            self.assertEqual(result["config_before"],{"bytes":len(original_raw),"sha256":hashlib.sha256(original_raw).hexdigest()})
            self.assertEqual(result["config_after"],current_row)
            cfg.write_bytes(b"not the runtime99 frozen config")
            with patch.object(adapter,"RUNTIME99_PREFREEZE_REVIEW_PATH",prefreeze_rel), \
                 patch.object(adapter,"runtime99_controller_source_bridge",return_value=bridge):
                with self.assertRaisesRegex(adapter.Refused,"RUNTIME99_CONTROLLER_CONFIG_PARENT_BYTES"):
                    adapter.controller_config_bridge(root,{"path":adapter.CONTROLLER_CONFIG_PATH,
                        "bytes":len(original_raw),"sha256":hashlib.sha256(original_raw).hexdigest(),"mode":0o644})

    def test_v23_predecessor_bridge_keeps_its_exact_twelve_path_transition(self):
        repo=next(p for p in Path(__file__).resolve().parents
                  if (p/"config/campaign.json").is_file() and (p/"evidence/source/freeze.json").is_file())
        bridge_path=repo/"Q/runtime99-controller-allowlist-v23/candidate-v1/staged/python/runtime99_controller_bridge.py"
        bridge_spec=importlib.util.spec_from_file_location("runtime99_v23_predecessor_bridge_test",bridge_path)
        bridge=importlib.util.module_from_spec(bridge_spec); bridge_spec.loader.exec_module(bridge)
        root_transition=repo/"evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1"
        source=json.loads((root_transition/"source-transition-candidate-v1.json").read_bytes())
        gate=json.loads((root_transition/"wip-v18/strict-source-transition-result-v1.json").read_bytes())
        paths=source["source_patch_paths"]
        self.assertEqual(len(paths),12)
        self.assertEqual(paths,gate["binding"]["changed_paths"])
        self.assertEqual(set(paths),set(bridge.ALLOWED_CONTROLLER_PATCHES))
        self.assertIn("python/hosted_native_adoption/hosted_native_adoption_candidate.py",paths)
        self.assertNotIn("python/readiness_budget_epoch_policy.py",paths)
        self.assertFalse(any(path.startswith("src/") for path in bridge.ALLOWED_CONTROLLER_PATCHES))

        cap_path=repo/"Q/runtime99-controller-allowlist-v23/candidate-v1/staged/python/readiness_cell_cap_extension.py"
        cap_spec=importlib.util.spec_from_file_location("runtime99_v23_cap_source_pin_test",cap_path)
        cap=importlib.util.module_from_spec(cap_spec); cap_spec.loader.exec_module(cap)
        bridge_raw=bridge_path.read_bytes()
        expected_pin={"bytes":len(bridge_raw),"sha256":hashlib.sha256(bridge_raw).hexdigest()}
        self.assertEqual(cap.TRI_EXPECTED_SOURCE_PINS["python/runtime99_controller_bridge.py"],expected_pin)
        proposal_path=repo/"Q/runtime99-controller-allowlist-v19/candidate-v4-source-pin-proposal.json"
        proposal=json.loads(proposal_path.read_bytes())
        self.assertEqual(proposal["source_pins"]["python/runtime99_controller_bridge.py"],expected_pin)

    def test_preserved_failed_v18_graph_accepts_its_original_twelve_path_allowlist(self):
        repo=next(p for p in Path(__file__).resolve().parents
                  if (p/"config/campaign.json").is_file() and (p/"evidence/source/freeze.json").is_file())
        bridge_path=repo/"Q/runtime99-controller-allowlist-v23/candidate-v1/staged/python/runtime99_controller_bridge.py"
        bridge_spec=importlib.util.spec_from_file_location("runtime99_v1_historical_bridge_test",bridge_path)
        bridge=importlib.util.module_from_spec(bridge_spec); bridge_spec.loader.exec_module(bridge)
        fixture_path=repo/"Q/runtime99-controller-allowlist-v21/retired-v18-graph-fixture-v4.json"
        fixture_raw=fixture_path.read_bytes()
        self.assertEqual(hashlib.sha256(fixture_raw).hexdigest(),"c57f657d756daa15055f24798e9e08959694f41ab9c34aa9ea09173b3c38731e")
        fixture=json.loads(fixture_raw)
        self.assertEqual(fixture["schema"],"runtime99-historical-v18-retired-graph-fixture-v1")
        self.assertEqual(fixture["status"],"REAL_RETIRED_V18_GRAPH_INPUTS_HASH_PINNED_TEST_FIXTURE")
        self.assertEqual(fixture["member_count"],57)
        self.assertLessEqual(fixture["logical_bytes"],50*1024*1024)
        self.assertFalse(fixture["network_or_reserve_access"])
        retired=repo/"Q/runtime99-bridge-cap-graph-issuer-v1/retired-allowlist-failure-v1"
        outcome=json.loads((retired/"outcome.json").read_bytes())
        self.assertEqual(outcome["status"],"FAILED_GRAPH_PRESERVED_AND_PENDING_CAP_RESTORED_NOT_ADMITTED")
        self.assertFalse(outcome["query_invoked"])
        self.assertEqual(outcome["cap_restored_sha256"],fixture["pending_cap_beforeimage"]["sha256"])

        with tempfile.TemporaryDirectory(prefix="runtime99-v18-retired-graph-") as td:
            root=Path(td)
            aliases={
                "evidence/source/freeze.json":fixture["source_freeze"]["sources"],
                "evidence/build/manifest.json":[fixture["source_build"]["source"]],
            }
            for row in fixture["members"]:
                candidates=[row["source_path"]]+aliases.get(row["root_path"],[])
                src=None
                for candidate in dict.fromkeys(candidates):
                    source=repo/candidate
                    if source.is_file() and not source.is_symlink():
                        body=source.read_bytes()
                        if len(body)==row["bytes"] and hashlib.sha256(body).hexdigest()==row["sha256"]:
                            src=source; break
                self.assertIsNotNone(src,"missing pinned fixture member: "+row["root_path"])
                dst=root/row["root_path"]
                dst.parent.mkdir(parents=True,exist_ok=True)
                if not dst.exists(): shutil.copyfile(src,dst)
                raw=dst.read_bytes()
                self.assertEqual(len(raw),row["bytes"])
                self.assertEqual(hashlib.sha256(raw).hexdigest(),row["sha256"])
            tri="evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1"
            bridge_rel=tri+"/controller-runtime99-bridge-candidate-v1"
            bridge_candidate=json.loads((root/(bridge_rel+"/bridge-candidate-v1.json")).read_bytes())
            for ref in (bridge_candidate["parent_freeze_ref"],bridge_candidate["parent_build_ref"],
                        bridge_candidate["parent_index_ref"],bridge_candidate["owner_consent_ref"],
                        *bridge_candidate["runtime_continuity"].values(),
                        bridge_candidate["source_transition_candidate_ref"],
                        bridge_candidate["source_transition_review_ref"],
                        bridge_candidate["successor_freeze_ref"],bridge_candidate["successor_build_ref"]):
                raw=(root/ref["path"]).read_bytes()
                self.assertEqual(len(raw),ref["bytes"])
                self.assertEqual(hashlib.sha256(raw).hexdigest(),ref["sha256"])
            owner=json.loads((root/(tri+"/owner-consent-v1.json")).read_bytes())
            proposal_ref=owner["proposal_ref"]
            raw=(root/proposal_ref["path"]).read_bytes()
            self.assertEqual(len(raw),proposal_ref["bytes"])
            self.assertEqual(hashlib.sha256(raw).hexdigest(),proposal_ref["sha256"])
            source_candidate=json.loads((root/(bridge_rel+"/source-transition-candidate-v1.json")).read_bytes())
            for ref in source_candidate["native_parent_proof_refs"]:
                raw=(root/ref["path"]).read_bytes()
                self.assertEqual(len(raw),ref["bytes"])
                self.assertEqual(hashlib.sha256(raw).hexdigest(),ref["sha256"])
            python_path=str(repo/"python")
            old_deployment=sys.modules.get("deployment_generation")
            sys.path.insert(0,python_path)
            try:
                provenance=bridge.validate_active_bridge_authority(root)
            finally:
                if sys.path and sys.path[0]==python_path:
                    sys.path.pop(0)
                if old_deployment is None:
                    sys.modules.pop("deployment_generation",None)
                else:
                    sys.modules["deployment_generation"]=old_deployment
            self.assertEqual(provenance["status"],"RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_VERIFIED")
            self.assertEqual(provenance["runtime_source_freeze_sha256"],"99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084")
            self.assertEqual(provenance["runtime_deployment_index_sha256"],"ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee")
            self.assertEqual(set(bridge_candidate["controller_patch_paths"]),set(bridge.ALLOWED_CONTROLLER_PATCHES))
            self.assertIn("python/hosted_native_adoption/hosted_native_adoption_candidate.py",
                          bridge_candidate["controller_patch_paths"])
            self.assertFalse(any(path.startswith("src/") for path in bridge_candidate["controller_patch_paths"]))

    def test_composite_source_contract_binds_exact_25_union_and_two_predecessors(self):
        contract_path=HERE.parent/"source-contract-v1.json"
        contract=json.loads(contract_path.read_bytes())
        bridge=load_bridge(); gate=load_transition()
        v8=json.loads((CAP/"Q/t7-w-output-role-operator-map-integration-v8/source-candidate-v1.json").read_bytes())
        v23_bridge=CAP/"Q/runtime99-controller-allowlist-v23/candidate-v1/staged/python/runtime99_controller_bridge.py"
        old_v23=ast.parse(v23_bridge.read_text())
        v23_allowed=set()
        for node in old_v23.body:
            if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="ALLOWED_CONTROLLER_PATCHES" for t in node.targets):
                value=node.value
                if isinstance(value,ast.Call): value=value.args[0]
                v23_allowed=set(ast.literal_eval(value));break
        v8_allowed={row["path"] for row in v8["files"]}
        expected=v23_allowed|v8_allowed
        self.assertEqual(len(v23_allowed),12)
        self.assertEqual(len(v8_allowed),14)
        self.assertEqual(len(expected),25)
        self.assertEqual(contract["allowed_source_paths"],sorted(expected))
        self.assertEqual(set(bridge.ALLOWED_CONTROLLER_PATCHES),expected)
        self.assertEqual(set(gate.RUNTIME99_PATCH_ALLOWLIST),expected)
        self.assertEqual(len(gate.RUNTIME99_CONTROLLER_PATCH_PATHS),15)
        self.assertEqual(len(gate.RUNTIME99_TEST_PATCH_PATHS),10)
        self.assertEqual(contract["controller_source_parent"],{
            "source_freeze_ref":{"path":"evidence/source/freeze.json","bytes":15145652,
                                  "sha256":"c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c"},
            "build_manifest_ref":{"path":"evidence/build/manifest.json","bytes":12278,
                                   "sha256":"38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a"}})
        rows={row["path"]:row for row in contract["files"]}
        self.assertEqual(set(rows),expected)
        parent={path:row["parent_runtime_before"] for path,row in rows.items()}
        after={path:{"bytes":row["after"]["bytes"],"sha256":row["after"]["sha256"]} for path,row in rows.items()}
        patch={path:{"before":row["parent_runtime_before"],"after":after[path]}
               for path,row in rows.items() if row["parent_runtime_before"]!=after[path]}
        self.assertEqual(patch,contract["source_patch_map"])
        self.assertEqual(sorted(patch),contract["source_patch_paths"])
        self.assertEqual(gate._controller_patch_rows(parent,after,patch),sorted(expected))
        c0delta=sorted(path for path,row in rows.items() if
            (None if row["current_controller_before"] is None else
             {"bytes":row["current_controller_before"]["bytes"],"sha256":row["current_controller_before"]["sha256"]}) != after[path])
        self.assertEqual(c0delta,contract["controller_preimage_delta_paths"])
        self.assertEqual(len(c0delta),18)
        cap_path=STAGE/"python/readiness_cell_cap_extension.py"
        cap_spec=importlib.util.spec_from_file_location("runtime99_v2_cap_composite_scope_test",cap_path)
        cap=importlib.util.module_from_spec(cap_spec); cap_spec.loader.exec_module(cap)
        bridge_raw=BRIDGE_PATH.read_bytes()
        self.assertEqual(cap.TRI_EXPECTED_SOURCE_PINS["python/runtime99_controller_bridge.py"],
                         {"bytes":len(bridge_raw),"sha256":hashlib.sha256(bridge_raw).hexdigest()})
        gate_raw=TRANSITION_PATH.read_bytes()
        self.assertEqual(gate.normalized_runtime99_gate_sha256(gate_raw),gate.RUNTIME99_SOURCE_AUTHORITY_SHA256)
        self.assertFalse(any(path.startswith(("src/","crates/",".cargo/")) for path in expected))
        for ref in contract["immutable_controller_source_parent_snapshots"].values():
            body=(CAP/ref["path"]).read_bytes()
            self.assertEqual(len(body),ref["bytes"])
            self.assertEqual(hashlib.sha256(body).hexdigest(),ref["sha256"])

    def test_composite_source_allowlist_rejects_unapproved_native_path(self):
        gate=load_transition()
        paths=sorted(gate.RUNTIME99_PATCH_ALLOWLIST)
        before={path:{"bytes":10,"sha256":"0"*64} for path in paths}
        after={path:{"bytes":11,"sha256":"1"*64} for path in paths}
        patch={path:{"before":before[path],"after":after[path]} for path in paths}
        self.assertEqual(gate._controller_patch_rows(before,after,patch),paths)
        native="src/remote_trace.rs"
        before[native]={"bytes":10,"sha256":"0"*64}
        after[native]={"bytes":11,"sha256":"1"*64}
        patch[native]={"before":before[native],"after":after[native]}
        with self.assertRaisesRegex(gate.TransitionError,"RUNTIME99_PATCH_ALLOWLIST"):
            gate._controller_patch_rows(before,after,patch)

if __name__ == "__main__":
    unittest.main()
