import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from readiness_budget_epoch_admission import (
    APPROVAL_REL, CONTRACT_REL, CONTRACT_SHA256, _read_regular,
    admit_readiness_dispatch, approved_absolute_cell_caps, ensure_prospective_allowance,
    _artifact_paths,
    load_epoch_inputs, overlay_readiness_allocation,
    validate_transition_document_graph, compact_transition_candidate,
    TRANSITION_REL, TRANSITION_REVIEW_REL,
)
from readiness_budget_epoch_policy import (
    PolicyError, MAX_LEDGER_BYTES, MAX_LEDGER_LINE_BYTES,
    create_validated_ledger_state, refresh_validated_ledger_state,
)

ROOT=Path(__file__).resolve().parents[1]
CONTRACT=json.loads((ROOT/CONTRACT_REL).read_bytes())

def pinned_baseline():
    ref=CONTRACT["baseline_ledger"]
    raw=(ROOT/ref["path"]).read_bytes()
    baseline=raw[:ref["bytes"]]
    if len(baseline)!=ref["bytes"] or hashlib.sha256(baseline).hexdigest()!=ref["sha256"]:
        raise AssertionError("pinned readiness baseline changed")
    return baseline

class ReadinessEpochAdmissionTests(unittest.TestCase):
    def test_active_build_identity_uses_pinned_runtime_manifest_not_controller_manifest(self):
        import hashlib
        import json
        from types import SimpleNamespace
        from readiness_budget_epoch_admission import _active_build_identity

        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            payloads={
                "evidence/build/runtime99/bootstrap/bootstrap":b"runtime99-bootstrap",
                "evidence/build/runtime99/telemetry-extension/bootstrap":b"runtime99-helper",
                "evidence/build/telemetry-limit-launcher":b"runtime99-launcher",
                "artifacts/runtime99/worker.zip":b"runtime99-worker-package",
                "artifacts/runtime99/layer.zip":b"runtime99-layer-package",
            }
            for rel,body in payloads.items():
                path=root/rel
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(body)
            def digest(rel):
                return hashlib.sha256(payloads[rel]).hexdigest()
            manifest={
                "lambda_dir":"evidence/build/runtime99",
                "worker_package_path":"artifacts/runtime99/worker.zip",
                "telemetry_layer_path":"artifacts/runtime99/layer.zip",
                "bootstrap_sha256":digest("evidence/build/runtime99/bootstrap/bootstrap"),
                "extension_sha256":digest("evidence/build/runtime99/telemetry-extension/bootstrap"),
                "launcher_sha256":digest("evidence/build/telemetry-limit-launcher"),
                "package_sha256":digest("artifacts/runtime99/worker.zip"),
                "telemetry_layer_sha256":digest("artifacts/runtime99/layer.zip"),
                "architecture":"x86_64",
            }
            runtime_raw=json.dumps(manifest,sort_keys=True,separators=(",",":")).encode()
            runtime_path=root/"evidence/deployment/runtime99/build-manifest.json"
            runtime_path.parent.mkdir(parents=True,exist_ok=True)
            runtime_path.write_bytes(runtime_raw)
            # The controller manifest is deliberately different; both are read-only fixtures.
            controller_path=root/"evidence/build/manifest.json"
            controller_path.parent.mkdir(parents=True,exist_ok=True)
            controller_path.write_text("{}\n")
            source_freeze=root/"evidence/source/freeze.json"
            source_freeze.parent.mkdir(parents=True,exist_ok=True)
            source_freeze.write_text("{}\n")
            runtime_ref={"path":"evidence/deployment/runtime99/build-manifest.json",
                         "bytes":len(runtime_raw),"sha256":hashlib.sha256(runtime_raw).hexdigest()}
            generation=SimpleNamespace(source_freeze_sha256="a"*64,
                build_manifest_sha256=runtime_ref["sha256"])
            identity=_active_build_identity(root,generation,runtime_ref)
            self.assertEqual(identity["build_manifest_sha256"],runtime_ref["sha256"])
            self.assertEqual(identity["worker_package_sha256"],manifest["package_sha256"])
            self.assertEqual(identity["helper_sha256"],manifest["extension_sha256"])

    def test_real_readiness_admit_passes_runtime_manifest_ref_to_identity_resolver(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        import readiness_budget_epoch_policy

        config=json.loads((ROOT/"config/campaign.json").read_text())
        base=dict(CONTRACT["scope"]["other_allocations_after"],readiness=231)
        from fresh_qualification_budget_policy import overlay_allocations
        actual,_=overlay_allocations(ROOT,config,base,{})
        config["_shared_budget"]={name:{"allocation":value} for name,value in actual.items()}
        cell={"cell_id":next(iter(CONTRACT["scope"]["baseline_current_campaign_dispatches"]))}
        deployment={"function_name":"runtime99-m10240","version":"99","package_sha256":"d"*64}
        generation=SimpleNamespace(source_freeze_sha256="b"*64,build_manifest_sha256="c"*64,
            worker_package_sha256="d"*64,telemetry_layer_sha256="e"*64,function_prefix="runtime99")
        index={"schema_version":1}
        runtime_ref={"path":"evidence/deployment/runtime99/build-manifest.json",
                     "bytes":123,"sha256":"f"*64}
        context=SimpleNamespace(ledger_state=object(),historical_postbaseline_deployments=(),
            runtime_build_manifest_ref=runtime_ref)
        expected_identity={"source_freeze_sha256":"b"*64,"build_manifest_sha256":"f"*64}
        with patch("readiness_budget_epoch_admission._check_locked_context",return_value={"verified":True}), \
             patch("readiness_budget_epoch_policy.refresh_validated_ledger_state",
                   return_value=SimpleNamespace(counts=dict(CONTRACT["scope"]["baseline_current_campaign_dispatches"]))), \
             patch("readiness_budget_epoch_admission._active_build_identity",
                   return_value=expected_identity) as resolve_build, \
             patch.object(readiness_budget_epoch_policy,"validate_epoch",return_value={"new_dispatches":0}), \
             patch("readiness_budget_epoch_admission.ensure_prospective_allowance",
                   return_value={"new_dispatches_before":0,"new_cell_dispatches_before":0}):
            with __import__("controller").shared_budget_lock(ROOT,config):
                result=admit_readiness_dispatch(ROOT,config,cell,deployment,generation,index,context)
        self.assertEqual(result["status"],"READINESS_EPOCH_DISPATCH_ADMITTED")
        resolve_build.assert_called_once_with(ROOT,generation,runtime_ref)

    def test_streaming_ledger_state_supports_80_attempt_bounded_worst_case_and_refresh(self):
        baseline_bytes=CONTRACT["baseline_ledger"]["bytes"]
        self.assertGreater(MAX_LEDGER_BYTES,baseline_bytes+160*MAX_LEDGER_LINE_BYTES)
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"readiness.jsonl"
            path.write_bytes(pinned_baseline())
            state=create_validated_ledger_state(path,CONTRACT)
            cell=next(iter(CONTRACT["scope"]["baseline_current_campaign_dispatches"]))
            deployment={"function_name":"candidate-m10240","version":"1","package_sha256":"a"*64}
            rows=[
                {"record_type":"DISPATCH","block":"readiness","cell_id":cell,
                 "attempt_id":"stream-refresh-one","deployment_identity":deployment},
                {"record_type":"OUTCOME","block":"readiness","cell_id":cell,
                 "attempt_id":"stream-refresh-one"},
            ]
            with path.open("ab") as out:
                for row in rows:
                    out.write((json.dumps(row,separators=(",",":"))+"\n").encode())
            refresh_validated_ledger_state(path,state)
            self.assertEqual(state.counts[cell],CONTRACT["scope"]["baseline_current_campaign_dispatches"][cell]+1)
            self.assertEqual(state.offset,path.stat().st_size)
            self.assertEqual(len(state.dispatches),51)

    def test_streaming_ledger_rejects_same_length_suffix_rewrite(self):
        cell=next(iter(CONTRACT["scope"]["baseline_current_campaign_dispatches"]))
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"readiness.jsonl";path.write_bytes(pinned_baseline())
            state=create_validated_ledger_state(path,CONTRACT)
            row={"record_type":"DISPATCH","block":"readiness","cell_id":cell,"attempt_id":"rewrite-target",
                 "deployment_identity":{"function_name":"candidate","version":"1","package_sha256":"a"*64}}
            row_outcome={"record_type":"OUTCOME","block":"readiness","cell_id":cell,"attempt_id":"rewrite-target"}
            line=((json.dumps(row,separators=(",",":"))+"\n")
                  +(json.dumps(row_outcome,separators=(",",":"))+"\n")).encode()
            with path.open("ab") as out:out.write(line)
            refresh_validated_ledger_state(path,state)
            raw=path.read_bytes()
            pos=raw.rfind(b"candidate")
            changed=raw[:pos]+b"otherxxxx"+raw[pos+9:]
            self.assertEqual(len(raw),len(changed))
            path.write_bytes(changed)
            with self.assertRaisesRegex(PolicyError,"SAME_SIZE_METADATA_CHANGED|PREFIX_CHANGED"):
                refresh_validated_ledger_state(path,state)

    def test_streaming_ledger_rejects_rewrite_then_append(self):
        cell=next(iter(CONTRACT["scope"]["baseline_current_campaign_dispatches"]))
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"readiness.jsonl";path.write_bytes(pinned_baseline())
            state=create_validated_ledger_state(path,CONTRACT)
            dispatch={"record_type":"DISPATCH","block":"readiness","cell_id":cell,"attempt_id":"rewrite-append",
                      "deployment_identity":{"function_name":"candidate","version":"1","package_sha256":"a"*64}}
            outcome={"record_type":"OUTCOME","block":"readiness","cell_id":cell,"attempt_id":"rewrite-append"}
            suffix=(json.dumps(dispatch,separators=(",",":"))+"\n"+json.dumps(outcome,separators=(",",":"))+"\n").encode()
            with path.open("ab") as out:out.write(suffix)
            refresh_validated_ledger_state(path,state)
            raw=path.read_bytes();pos=raw.rfind(b"candidate")
            changed=raw[:pos]+b"otherxxxx"+raw[pos+9:]
            with path.open("wb") as out:out.write(changed)
            with path.open("ab") as out:out.write(suffix)
            with self.assertRaisesRegex(PolicyError,"PREFIX_CHANGED"):
                refresh_validated_ledger_state(path,state)

    def test_raw_contract_and_approval_bytes_are_checked(self):
        contract, approval, raw=load_epoch_inputs(ROOT)
        self.assertEqual(hashlib.sha256(raw).hexdigest(),contract["approval_record_ref"]["sha256"])
        with tempfile.TemporaryDirectory() as temp:
            target=Path(temp);(target/"python").mkdir()
            shutil.copyfile(ROOT/CONTRACT_REL,target/CONTRACT_REL)
            raw=bytearray((ROOT/APPROVAL_REL).read_bytes());raw[-2]=ord(" ")
            (target/APPROVAL_REL).write_bytes(raw)
            with self.assertRaisesRegex(ValueError,"APPROVAL_RAW_BYTES_MISMATCH"):
                load_epoch_inputs(target)

    def test_approved_overlay_is_limited_to_readiness(self):
        config=json.loads((ROOT/"config/campaign.json").read_text())
        allocations=dict(CONTRACT["scope"]["other_allocations_after"],readiness=181)
        result,policy=overlay_readiness_allocation(ROOT,config,allocations,{"status":"ENGINEERING_DECISION_WITHIN_GLOBAL_REALLOCATION"})
        self.assertEqual(result["readiness"],231)
        self.assertEqual({k:v for k,v in result.items() if k!="readiness"},CONTRACT["scope"]["other_allocations_after"])
        self.assertEqual(policy["status"],"ENGINEERING_DECISION_WITHIN_GLOBAL_REALLOCATION")
        self.assertTrue(policy["readiness_epoch_overlay"]["source_epoch_requalification_required"])

    def test_changed_manifest_paths_refuse_before_target_stat(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/"evidence/build").mkdir(parents=True)
            target=root/"outside-target"
            manifest={"lambda_dir":"evidence/build/artifacts/test/lambda",
                      "worker_package_path":"../outside-target",
                      "telemetry_layer_path":"evidence/build/artifacts/test/layer.zip"}
            manifest_path=root/"evidence/build/manifest.json"
            manifest_path.write_text(json.dumps(manifest))
            expected=hashlib.sha256(manifest_path.read_bytes()).hexdigest()
            original=Path.is_symlink
            def guarded_is_symlink(path):
                if path==target:
                    raise AssertionError("untrusted manifest target was inspected")
                return original(path)
            with patch.object(Path,"is_symlink",guarded_is_symlink):
                with self.assertRaisesRegex(ValueError,"BUILD_ARTIFACT_PATH_INVALID"):
                    _artifact_paths(root,expected)

    def test_manifest_hash_is_checked_before_manifest_targets_are_inspected(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/"evidence/build").mkdir(parents=True)
            target=root/"outside-target"
            (root/"evidence/build/manifest.json").write_text(json.dumps({
                "lambda_dir":"evidence/build/artifacts/test/lambda",
                "worker_package_path":"../outside-target",
                "telemetry_layer_path":"evidence/build/artifacts/test/layer.zip"}))
            original=Path.is_symlink
            def guarded_is_symlink(path):
                if path==target:
                    raise AssertionError("untrusted manifest target was inspected")
                return original(path)
            with patch.object(Path,"is_symlink",guarded_is_symlink):
                with self.assertRaisesRegex(ValueError,"BUILD_MANIFEST_IDENTITY_MISMATCH"):
                    _artifact_paths(root,"0"*64)

    def test_current_native_artifacts_match_pinned_build_manifest(self):
        from types import SimpleNamespace
        from readiness_budget_epoch_admission import _active_build_identity
        manifest_path=ROOT/"evidence/build/manifest.json"
        build=json.loads(manifest_path.read_bytes())
        gen=SimpleNamespace(build_manifest_sha256=hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
            source_freeze_sha256=build["source_freeze_sha256"],
            worker_package_sha256=build["package_sha256"],
            telemetry_layer_sha256=build["telemetry_layer_sha256"])
        identity=_active_build_identity(ROOT,gen)
        manifest_keys={"helper_sha256":"extension_sha256",
                       "worker_package_sha256":"package_sha256"}
        for key in ("bootstrap_sha256","helper_sha256","launcher_sha256",
                    "worker_package_sha256","telemetry_layer_sha256"):
            self.assertEqual(identity[key],build[manifest_keys.get(key,key)])

    def test_effective_caps_preserve_baseline_and_exact_approved_owner_amendment(self):
        config=json.loads((ROOT/"config/campaign.json").read_text())
        from budget_policy import approved_cell_caps as approved_legacy_cell_caps
        from allocation_runtime_continuity import replay_readiness_caps
        prior_caps = approved_legacy_cell_caps(ROOT, config)
        caps, consumed = replay_readiness_caps(ROOT, config, prior_caps)
        self.assertTrue(consumed)
        base=CONTRACT["scope"]["baseline_current_campaign_dispatches"]
        self.assertEqual(set(caps),set(base))
        expected={cell:count+2 for cell,count in base.items()}
        expected["Q3-sf2-m10240-n1"]=9
        from readiness_cell_cap_extension import TRI_ACTIVATION_REL
        if (ROOT/TRI_ACTIVATION_REL).is_file():
            expected.update({"Q6-sf2-m10240-n1":7,"Q1-sf5-m10240-n1":7,"Q6-sf5-m10240-n2":6})
        self.assertEqual(caps,expected)
        self.assertEqual(caps["Q3-sf2-m10240-n1"],9)

    def test_campaign_configuration_projects_all_40_approved_absolute_caps(self):
        from campaign import configuration
        config=configuration(ROOT)
        caps=config["blocks"]["readiness"]["approved_cell_caps"]
        baseline=CONTRACT["scope"]["baseline_current_campaign_dispatches"]
        self.assertEqual(set(caps),set(baseline))
        expected={cell:count+2 for cell,count in baseline.items()}
        expected["Q3-sf2-m10240-n1"]=9
        from readiness_cell_cap_extension import TRI_ACTIVATION_REL
        if (ROOT/TRI_ACTIVATION_REL).is_file():
            expected.update({"Q6-sf2-m10240-n1":7,"Q1-sf5-m10240-n1":7,"Q6-sf5-m10240-n2":6})
        self.assertEqual(caps,expected)

    def test_readiness_resolution_never_uses_archive_auditor_old_generation(self):
        from deployment_generation import DeploymentGeneration
        from unittest.mock import patch
        import controller
        current=DeploymentGeneration(source_freeze_sha256="a"*64,
            build_manifest_sha256="b"*64,worker_package_sha256="c"*64,
            telemetry_layer_sha256="d"*64,function_prefix="test-current",
            directory=ROOT)
        with patch("deployment_generation.resolve_generation",return_value=current) as resolve_current, \
             patch.object(controller,"resolve_controller_generation",side_effect=AssertionError("old bridge called")), \
             patch("runtime99_controller_bridge.runtime99_bridge_authority_selected",return_value=False):
            generation,bridge=controller.resolve_operation_generation(ROOT,{"campaign_id":"lambda-granular-v3-capture-r10"},Path("worker.zip"),Path("layer.zip"),purpose="readiness")
        self.assertIs(generation,current)
        self.assertIsNone(bridge)
        resolve_current.assert_called_once()

    def test_other_campaigns_keep_existing_reviewed_generation_resolution(self):
        from unittest.mock import patch
        import controller
        prior=object()
        with patch.object(controller,"resolve_controller_generation",return_value=(prior,{"bridge":"reviewed"})) as resolver, \
             patch("deployment_generation.resolve_generation",side_effect=AssertionError("forced current generation")):
            result=controller.resolve_operation_generation(ROOT,{"campaign_id":"lambda-granular-v3-capture-r9"},
                Path("worker.zip"),Path("layer.zip"),purpose="readiness")
        self.assertEqual(result,(prior,{"bridge":"reviewed"}))
        resolver.assert_called_once()

    def test_actual_dispatch_path_validates_fresh_overlay_then_projects_readiness_view(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from fresh_qualification_budget_policy import overlay_allocations
        import readiness_budget_epoch_policy

        config=json.loads((ROOT/"config/campaign.json").read_text())
        base=dict(CONTRACT["scope"]["other_allocations_after"],readiness=231)
        actual,_=overlay_allocations(ROOT,config,base,{})
        config["_shared_budget"]={name:{"allocation":value} for name,value in actual.items()}
        cell={"cell_id":next(iter(CONTRACT["scope"]["baseline_current_campaign_dispatches"]))}
        deployment={"function_name":"candidate-m10240","version":"1","package_sha256":"a"*64}
        generation=SimpleNamespace(source_freeze_sha256="b"*64,build_manifest_sha256="c"*64,
            worker_package_sha256="d"*64,telemetry_layer_sha256="e"*64,function_prefix="candidate")
        index={"schema_version":1}
        runtime_build_ref={"path":"evidence/deployment/runtime99/build-manifest.json",
                           "bytes":123,"sha256":"f"*64}
        context=SimpleNamespace(ledger_state=object(),historical_postbaseline_deployments=(),
                                runtime_build_manifest_ref=runtime_build_ref)
        policy_result={"new_dispatches":0}
        with patch("readiness_budget_epoch_admission._check_locked_context",return_value={"verified":True}), \
             patch("readiness_budget_epoch_policy.refresh_validated_ledger_state",
                   return_value=SimpleNamespace(counts=dict(CONTRACT["scope"]["baseline_current_campaign_dispatches"]))), \
             patch("readiness_budget_epoch_admission._active_build_identity",return_value={"build":"pinned"}) as active_build, \
             patch.object(readiness_budget_epoch_policy,"validate_epoch",return_value=policy_result) as validate, \
             patch("readiness_budget_epoch_admission.ensure_prospective_allowance",return_value={"new_dispatches_before":0,"new_cell_dispatches_before":0}):
            result=admit_readiness_dispatch(ROOT,config,cell,deployment,generation,index,context)
        self.assertEqual(result["status"],"READINESS_EPOCH_DISPATCH_ADMITTED")
        active_build.assert_called_once_with(ROOT,generation,runtime_build_ref)
        budget_state=validate.call_args.args[8]
        self.assertEqual(budget_state["global_attempt_ceiling"],15584)
        self.assertEqual(budget_state["effective_allocations"],
                         dict(CONTRACT["scope"]["other_allocations_after"],readiness=231))

        from readiness_budget_epoch_admission import _readiness_policy_budget_view
        with self.assertRaisesRegex(ValueError,"SHARED_BUDGET_STATE_INVALID"):
            _readiness_policy_budget_view(ROOT,config,CONTRACT,actual,True)
        with self.assertRaisesRegex(ValueError,"SHARED_BUDGET_STATE_INVALID"):
            _readiness_policy_budget_view(ROOT,config,CONTRACT,actual,15583)
        config["_shared_budget"]["stress"]["allocation"] += 1
        with patch("readiness_budget_epoch_admission._check_locked_context",return_value={"verified":True}), \
             patch("readiness_budget_epoch_policy.refresh_validated_ledger_state",
                   return_value=SimpleNamespace(counts=dict(CONTRACT["scope"]["baseline_current_campaign_dispatches"]))), \
             patch.object(readiness_budget_epoch_policy,"validate_epoch",side_effect=AssertionError("unapproved map reached readiness policy")):
            with self.assertRaisesRegex(ValueError,"FRESH_BUDGET_OVERLAY_MISMATCH"):
                admit_readiness_dispatch(ROOT,config,cell,deployment,generation,index,context)


    def test_readiness_dispatch_refuses_missing_real_generation_index(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as temp:
            generation=SimpleNamespace(directory=Path(temp)/"generations"/"source"/"build")
            with self.assertRaisesRegex(ValueError,"VERIFIED_CONTEXT_REQUIRED"):
                admit_readiness_dispatch(ROOT,{},{"cell_id":next(iter(CONTRACT["scope"]["baseline_current_campaign_dispatches"]))},
                    {"function_name":"candidate","version":"1","package_sha256":"a"*64},
                    generation,{"schema_version":1,"functions":[]})

    def test_reviewed_postbaseline_history_binds_cohort_review_and_exact_settled_rows(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from readiness_budget_epoch_admission import _reviewed_postbaseline_charges

        cell=next(iter(CONTRACT["scope"]["baseline_current_campaign_dispatches"]))
        prior={"function_name":"prior-f9-m10240","version":"4","package_sha256":"e"*64}
        state=SimpleNamespace(
            baseline_dispatches={"old-baseline":{}},
            dispatches={"old-baseline":{},
                        "f9-settled":{"cell_id":cell,"deployment_identity":prior}},
            outcomes={"old-baseline":{},"f9-settled":{}})
        generation=SimpleNamespace(function_prefix="current-g", source_freeze_sha256="a"*64,
                                   build_manifest_sha256="b"*64, worker_package_sha256="c"*64,
                                   telemetry_layer_sha256="d"*64)
        cohort={"identity":{
                    "source_freeze_sha256":generation.source_freeze_sha256,
                    "build_manifest_sha256":generation.build_manifest_sha256,
                    "worker_package_sha256":generation.worker_package_sha256,
                    "telemetry_layer_sha256":generation.telemetry_layer_sha256,
                    "function_prefix":generation.function_prefix},
                "current_attempt_ids":set(),
                "historical_attempt_ids":["old-baseline","f9-settled"],
                "restart_review_sha256":hashlib.sha256(
                    (ROOT/"evidence/reviews/deployment-generation-restarts/readiness.json").read_bytes()
                ).hexdigest()}
        order=Path(ROOT/"evidence/orders/readiness.json")
        with patch("controller.ledger_path",return_value=ROOT/"evidence/raw/readiness.jsonl"), \
             patch("controller.read_records",return_value=[]), \
             patch("controller.deployment_generation_cohort",return_value=cohort) as mocked:
            review_path, review_sha, ids, deployments=_reviewed_postbaseline_charges(
                ROOT,json.loads((ROOT/"config/campaign.json").read_text()),generation,state)
        mocked.assert_called_once()
        self.assertEqual(review_path,"evidence/reviews/deployment-generation-restarts/readiness.json")
        self.assertEqual(review_sha,hashlib.sha256(
            (ROOT/"evidence/reviews/deployment-generation-restarts/readiness.json").read_bytes()
        ).hexdigest())
        self.assertEqual(ids,("f9-settled",))
        self.assertEqual(deployments,{"f9-settled":prior})

    def test_postbaseline_historical_charge_requires_real_review_receipt(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from readiness_budget_epoch_admission import _reviewed_postbaseline_charges

        cell=next(iter(CONTRACT["scope"]["baseline_current_campaign_dispatches"]))
        state=SimpleNamespace(baseline_dispatches={},dispatches={
            "f9-pending":{"cell_id":cell,"deployment_identity":{"function_name":"old","version":"4","package_sha256":"e"*64}}},
            outcomes=set())
        generation=SimpleNamespace(function_prefix="current-g", source_freeze_sha256="a"*64,
                                   build_manifest_sha256="b"*64, worker_package_sha256="c"*64,
                                   telemetry_layer_sha256="d"*64)
        with patch("controller.ledger_path",return_value=ROOT/"evidence/raw/readiness.jsonl"), \
             patch("controller.read_records",return_value=[]), \
             patch("controller.deployment_generation_cohort",return_value={
                 "identity":{
                    "source_freeze_sha256":generation.source_freeze_sha256,
                    "build_manifest_sha256":generation.build_manifest_sha256,
                    "worker_package_sha256":generation.worker_package_sha256,
                    "telemetry_layer_sha256":generation.telemetry_layer_sha256,
                    "function_prefix":generation.function_prefix},
                 "current_attempt_ids":set(),"historical_attempt_ids":["f9-pending"],
                 "restart_review_sha256":hashlib.sha256(
                    (ROOT/"evidence/reviews/deployment-generation-restarts/readiness.json").read_bytes()
                 ).hexdigest()}):
            with self.assertRaisesRegex(ValueError,"POSTBASELINE_ATTEMPT_UNSETTLED"):
                _reviewed_postbaseline_charges(
                    ROOT,json.loads((ROOT/"config/campaign.json").read_text()),generation,state)

    def test_prospective_dispatch_stops_at_two_per_cell_or_eighty_total(self):
        scope=CONTRACT["scope"];cell=next(iter(scope["baseline_current_campaign_dispatches"]))
        counts=dict(scope["baseline_current_campaign_dispatches"])
        counts[cell]+=1
        self.assertEqual(ensure_prospective_allowance(scope,cell,counts,79)["new_dispatches_before"],79)
        counts[cell]+=1
        with self.assertRaisesRegex(RuntimeError,"PROSPECTIVE_CELL_CAP"):
            ensure_prospective_allowance(scope,cell,counts,79)
        counts=dict(scope["baseline_current_campaign_dispatches"])
        with self.assertRaisesRegex(RuntimeError,"PROSPECTIVE_SHARED_CAP"):
            ensure_prospective_allowance(scope,cell,counts,80)

    def test_large_transition_candidate_serializes_compactly_and_pins_path_delta(self):
        old={f"src/generated/{n:05d}.rs":hashlib.sha256(f"old{n}".encode()).hexdigest()
             for n in range(45971)}
        new=dict(old);new["python/controller.py"]="f"*64
        old_identity={"source_map":old,"worker_input_map":old,"function_base":"base",
                      "generation":{"source_freeze_sha256":"a"*64},
                      "bootstrap_sha256":"b"*64,"scientific_qualification_reuse":False}
        new_identity={"source_map":new,"worker_input_map":old,"function_base":"base",
                      "generation":{"source_freeze_sha256":"c"*64},
                      "bootstrap_sha256":"b"*64,"scientific_qualification_reuse":False,
                      "requalification_required":True}
        candidate=compact_transition_candidate(
            {"path":"evidence/source/objects/"+"a"*64,"bytes":15135346,"sha256":"a"*64},
            {"path":"evidence/source/freeze.json","bytes":15135346,"sha256":"c"*64},
            old_identity,new_identity,["python/controller.py"])
        raw=json.dumps(candidate,sort_keys=True,separators=(",",":")).encode()
        self.assertLess(len(raw),256*1024)
        self.assertEqual(candidate["old"]["source_map"]["count"],45971)
        self.assertEqual(candidate["old"]["worker_input_map"]["canonical_sha256"],
                         candidate["new"]["worker_input_map"]["canonical_sha256"])
        self.assertEqual(candidate["changed_paths"],[{"path":"python/controller.py",
                         "old_sha256":None,"new_sha256":"f"*64}])

    def test_real_json_transition_review_activation_graph_has_no_hash_cycle(self):
        deployment={"function_name":"f-m10240","version":"7","package_sha256":"a"*64}
        transition={"schema":"readiness-budget-controller-transition-v1",
                    "status":"CONTROLLER_ONLY_TRANSITION_CANDIDATE",
                    "old":{"source_map":{"python/controller.py":"1"*64}},
                    "new":{"source_map":{"python/controller.py":"2"*64}},
                    "changed_paths":["python/controller.py"],
                    "scientific_qualification_reuse":False}
        transition_raw=(json.dumps(transition,sort_keys=True,separators=(",",":"))+"\n").encode()
        transition_sha=hashlib.sha256(transition_raw).hexdigest()
        review={"schema":"readiness-budget-controller-transition-review-v1",
                "status":"ROOT_REVIEWED_CONTROLLER_ONLY_TRANSITION",
                "transition_path":TRANSITION_REL,"transition_sha256":transition_sha,
                "source_freeze_sha256":"b"*64,"build_manifest_sha256":"c"*64,
                "generation_index_sha256":"d"*64,"deployment_identity":deployment}
        review_raw=(json.dumps(review,sort_keys=True,separators=(",",":"))+"\n").encode()
        review_sha=hashlib.sha256(review_raw).hexdigest()
        activation={"schema":"readiness-budget-controller-transition-activation-v1",
                   "status":"ACTIVE_FOR_CONTROLLER_BUDGET_ONLY",
                   "transition_path":TRANSITION_REL,"transition_sha256":transition_sha,
                   "review_path":TRANSITION_REVIEW_REL,"review_sha256":review_sha,
                   "source_freeze_sha256":"b"*64,"build_manifest_sha256":"c"*64,
                   "generation_index_sha256":"d"*64,"deployment_identity":deployment,
                   "scientific_qualification_reuse":False}
        activation_raw=(json.dumps(activation,sort_keys=True,separators=(",",":"))+"\n").encode()
        result=validate_transition_document_graph(transition_raw,review_raw,activation_raw,
            "b"*64,"c"*64,"d"*64,deployment)
        self.assertEqual(result,transition)
        transition["review_sha256"]="e"*64
        cyclic=(json.dumps(transition,sort_keys=True,separators=(",",":"))+"\n").encode()
        with self.assertRaisesRegex(ValueError,"TRANSITION_DOCUMENT_INVALID"):
            validate_transition_document_graph(cyclic,review_raw,activation_raw,
                "b"*64,"c"*64,"d"*64,deployment)

    def test_missing_transition_and_generation_context_fail_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,"INPUT_MISSING"):
                _read_regular(temp,"evidence/qualification/readiness-budget-epoch-v1/controller-only-transition.json")
        self.assertEqual(CONTRACT["scientific_qualification_reuse"],False)

if __name__=="__main__":
    unittest.main()



import copy
import sys
from controller import CellState
class InactiveCapExtensionProductionPatchTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.root = Path(self._temp.name).resolve()
        self.code_root = Path(__file__).resolve().parent.parent
        self.workspace_root = (self.code_root if (self.code_root / "evidence/source/freeze.json").is_file()
                               else next(p for p in self.code_root.parents if (p / "evidence/source/freeze.json").is_file()))
        self.candidate_rel = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-q3-sf2-n1-v2/candidate.json"
        old_candidate_rel = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-q3-sf2-n1-v1/candidate.json"
        source = json.loads((self.workspace_root / old_candidate_rel).read_text())
        source["owner_consent_requirement"]["path"] = self.candidate_rel.rsplit("/",1)[0] + "/owner-consent.json"
        source["source_pins"]["python/budget_policy.py"] = {
            "bytes": 43754, "sha256": "77923fd09ec23eee183367b5d2184518a74c1cc774ddd89a11f66136f34a9f45"}
        for rel in source["source_pins"]:
            src = self.code_root / rel
            if not src.is_file():
                src = self.workspace_root / rel
            dst = self.root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if rel == "python/fresh_qualification_budget_policy.py":
                pin = source["source_pins"][rel]
                archived = self.workspace_root / "evidence/source/objects" / pin["sha256"]
                raw = archived.read_bytes()
                if len(raw) != pin["bytes"] or hashlib.sha256(raw).hexdigest() != pin["sha256"]:
                    raise AssertionError("historical budget policy source identity changed")
                dst.write_bytes(raw)
            else:
                shutil.copyfile(src, dst)
        for rel in (
            "python/readiness_budget_epoch_admission.py",
            "python/readiness_cell_cap_extension.py",
            "python/readiness_budget_epoch_policy.py",
            "python/local_native_qualification_compatibility.py",
            "tests/test_readiness_budget_epoch_admission.py",
        ):
            src = self.code_root / rel
            if not src.is_file():
                src = self.workspace_root / rel
            dst = self.root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
        candidate_dst = self.root / self.candidate_rel
        candidate_dst.parent.mkdir(parents=True, exist_ok=True)
        candidate_dst.write_text(json.dumps(source, sort_keys=True, indent=2) + "\n")
        self.config = json.loads((self.root / "config/campaign.json").read_text())
        self.prior = {"Q3-sf2-m10240-n1": 6, "Q6-sf2-m10240-n1": 4, "Q1-sf5-m10240-n1": 4}
        self._sys_path = list(sys.path)
        self._module_names = ("readiness_budget_epoch_admission", "readiness_budget_epoch_policy", "readiness_cell_cap_extension")
        self._prior_modules = {name: sys.modules.get(name) for name in self._module_names}
        sys.path.insert(0, str(self.root / "python"))
        for name in self._module_names:
            sys.modules.pop(name, None)
        from readiness_budget_epoch_admission import approved_absolute_cell_caps
        self.approved_absolute_cell_caps = approved_absolute_cell_caps
        self.candidate = json.loads(candidate_dst.read_text())
        self.owner_path = self.root / self.candidate["owner_consent_requirement"]["path"]
        cap_dir = self.candidate_rel.rsplit("/",1)[0]
        self.review_path = self.root / (cap_dir + "/root-review.json")
        self.activation_path = self.root / (cap_dir + "/activation.json")
        self.addCleanup(self._restore_modules)
    def _restore_modules(self):
        sys.path[:] = self._sys_path
        for name, module in self._prior_modules.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module
    def capmap(self):
        return self.approved_absolute_cell_caps(self.root, self.config, self.prior)
    @staticmethod
    def digest(raw):
        return hashlib.sha256(raw).hexdigest()
    @staticmethod
    def ref(rel, raw):
        return {"path": rel, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    def _write_json(self, path, doc):
        path.parent.mkdir(parents=True, exist_ok=True)
        raw=(json.dumps(doc,sort_keys=True,indent=2)+"\n").encode()
        path.write_bytes(raw)
        return raw
    def write_consent(self, *, scope=None, status="OWNER_APPROVED", approval_id="test-owner-consent-0001"):
        scope=copy.deepcopy(scope if scope is not None else self.candidate["owner_consent_requirement"]["exact_scope"])
        doc={"schema":"readiness-cell-cap-extension-owner-consent-v1","status":status,"approval_id":approval_id,"approval_source":{"call_id":"test-only-fixture","response_index":0,"approved_date":"2026-11-06"},"scope":scope}
        return self._write_json(self.owner_path,doc)
    def write_review(self, consent_raw):
        candidate_raw=(self.root/self.candidate_rel).read_bytes()
        patch_paths={
            "python/readiness_budget_epoch_admission.py",
            "python/readiness_cell_cap_extension.py",
            "python/readiness_budget_epoch_policy.py",
            "python/local_native_qualification_compatibility.py",
        }
        patch=[]
        for rel in sorted(patch_paths):
            data=(self.root/rel).read_bytes()
            patch.append({"path":rel,"bytes":len(data),"sha256":self.digest(data)})
        review={"schema":"readiness-cell-cap-extension-root-review-v1","status":"ROOT_REVIEWED_READINESS_CELL_CAP_EXTENSION","candidate_ref":self.ref(self.candidate_rel,candidate_raw),"owner_consent_ref":self.ref(self.owner_path.relative_to(self.root).as_posix(),consent_raw),"scope_sha256":self.digest(json.dumps(self.candidate["scope"],sort_keys=True,separators=(",",":")).encode()),"approval_id":"test-owner-consent-0001","source_pins":self.candidate["source_pins"],"production_patch":patch}
        return self._write_json(self.review_path,review)
    def write_activation(self,consent_raw,review_raw,approval_id="test-owner-consent-0001"):
        candidate_raw=(self.root/self.candidate_rel).read_bytes()
        review_rel=self.review_path.relative_to(self.root).as_posix()
        doc={"schema":"readiness-cell-cap-extension-activation-v1","status":"ACTIVE_FOR_READINESS_CELL_CAP_EXTENSION","candidate_ref":self.ref(self.candidate_rel,candidate_raw),"owner_consent_ref":self.ref(self.owner_path.relative_to(self.root).as_posix(),consent_raw),"root_review_ref":self.ref(review_rel,review_raw),"approval_id":approval_id,"scope_sha256":self.digest(json.dumps(self.candidate["scope"],sort_keys=True,separators=(",",":")).encode()),"production_patch":json.loads(review_raw)["production_patch"],"campaign_admission":False,"deployment_authorized":False,"dispatch_refunds":False}
        return self._write_json(self.activation_path,doc)
    def activate(self):
        consent_raw=self.write_consent()
        review_raw=self.write_review(consent_raw)
        self.write_activation(consent_raw,review_raw)
    def test_no_receipts_keeps_original_cap_seven(self):
        caps=self.capmap()
        self.assertEqual(caps["Q3-sf2-m10240-n1"],7)
    def test_owner_consent_alone_does_not_activate_cap(self):
        self.write_consent()
        self.assertEqual(self.capmap()["Q3-sf2-m10240-n1"],7)
    def test_review_without_activation_does_not_activate_cap(self):
        consent=self.write_consent()
        self.write_review(consent)
        self.assertEqual(self.capmap()["Q3-sf2-m10240-n1"],7)
    def test_complete_root_reviewed_chain_changes_only_target(self):
        self.activate()
        caps=self.capmap()
        self.assertEqual(caps["Q3-sf2-m10240-n1"],9)
        self.assertEqual(sum(caps[k]!=self.candidate["scope"]["current_absolute_cell_caps"][k] for k in caps),1)
        self.assertEqual(caps["Q3-sf2-m10240-n2"],3)
    def test_scope_drift_in_consent_refuses_activation(self):
        wrong=copy.deepcopy(self.candidate["owner_consent_requirement"]["exact_scope"])
        wrong["global_attempt_ceiling_after"]=15585
        consent=self.write_consent(scope=wrong)
        review=self.write_review(consent)
        self.write_activation(consent,review)
        with self.assertRaisesRegex(ValueError,"CAP_EXTENSION_CONSENT_SCOPE"):
            self.capmap()
    def test_shared_or_global_candidate_drift_refuses(self):
        self.activate()
        doc=copy.deepcopy(self.candidate);doc["scope"]["shared_readiness_ceiling_after"]=232
        self._write_json(self.root/self.candidate_rel,doc)
        with self.assertRaisesRegex(ValueError,"CAP_EXTENSION_SHARED_CAP|CAP_EXTENSION_REVIEW_REFERENCES"):
            self.capmap()
    def test_changed_other_cell_cap_input_refuses(self):
        self.activate()
        from readiness_cell_cap_extension import apply_readiness_cell_cap_extension,ReadinessCellCapExtensionError
        caps=self.candidate["scope"]["current_absolute_cell_caps"].copy();caps["Q3-sf2-m10240-n2"]+=1
        with self.assertRaisesRegex(ReadinessCellCapExtensionError,"CAP_EXTENSION_RUNTIME_CAP_MAP"):
            apply_readiness_cell_cap_extension(self.root,self.config,caps,self.prior)
    def test_activation_cannot_replay_for_another_approval_id(self):
        self.activate()
        doc=json.loads(self.activation_path.read_text());doc["approval_id"]="different-owner-consent"
        self._write_json(self.activation_path,doc)
        with self.assertRaisesRegex(ValueError,"CAP_EXTENSION_ACTIVATION_SCOPE"):
            self.capmap()
    def test_readiness_and_native_helper_closed_allowlists_match(self):
        from readiness_budget_epoch_policy import CONTROLLER_PATHS
        from local_native_qualification_compatibility import CONTROLLER_ALLOWLIST
        self.assertEqual(CONTROLLER_PATHS, CONTROLLER_ALLOWLIST)
        self.assertIn("python/readiness_cell_cap_extension.py", CONTROLLER_PATHS)
    def test_prior_dispatches_remain_charged_under_cap_nine(self):
        self.activate()
        caps=self.capmap()
        control=dict(self.config["blocks"]["readiness"],approved_cell_caps=caps)
        rows=[]
        for n in range(7):
            aid=f"prior-{n}"
            rows.append({"record_type":"DISPATCH","block":"readiness","cell_id":"Q3-sf2-m10240-n1","attempt_id":aid})
            rows.append({"record_type":"OUTCOME","block":"readiness","cell_id":"Q3-sf2-m10240-n1","attempt_id":aid,"qualification":{"benchmark_eligible":False},"observation":{"failure":{"category":"TIMEOUT"}}})
        state=CellState(control,rows,cell_id="Q3-sf2-m10240-n1")
        self.assertEqual(len(state.dispatches),7)
        self.assertEqual(state.definition["cap"],9)
        self.assertTrue(state.can_dispatch())


class NativeReadinessCohortFrontdoorTests(unittest.TestCase):
    """Synthetic proof boundary; real prepare, locked-context, cohort and run_block.

    These are controller flow regressions, not actual scientific qualification.
    Immutable native/source verification is supplied as a synthetic sealed result;
    artifact/stat/document locking and generic full-ledger review checks are real.
    """
    def exercise(self, variant="ok", standalone=False):
        import contextlib, socket
        from types import SimpleNamespace
        from unittest.mock import patch
        import controller as c
        import readiness_budget_epoch_admission as a
        import readiness_budget_epoch_policy as p
        from actions import digest
        class BeforeNetwork(Exception): pass
        with tempfile.TemporaryDirectory() as temp, contextlib.ExitStack() as stack:
            root=Path(temp)
            def put(rel,raw):
                path=root/rel;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw);return path
            config=json.loads((ROOT/"config/campaign.json").read_bytes())
            order=json.loads((ROOT/"evidence/orders/readiness.json").read_bytes())
            put("evidence/orders/readiness.json",json.dumps(order).encode())
            for rel in (a.CONTRACT_REL,a.APPROVAL_REL):put(rel,(ROOT/rel).read_bytes())
            ledger=put("evidence/raw/readiness.jsonl",pinned_baseline())
            records=c.read_records(ledger)
            manifest={"lambda_dir":"artifacts/lambda","worker_package_path":"artifacts/worker.zip","telemetry_layer_path":"artifacts/layer.zip"}
            put("evidence/build/manifest.json",json.dumps(manifest).encode());put("evidence/source/freeze.json",b"synthetic frozen source")
            for rel in ("artifacts/lambda/bootstrap/bootstrap","artifacts/lambda/telemetry-extension/bootstrap","artifacts/telemetry-limit-launcher","artifacts/worker.zip","artifacts/layer.zip"):put(rel,b"synthetic pinned artifact:"+rel.encode())
            generation=SimpleNamespace(directory=root/"evidence/deployment/synthetic",source_freeze_sha256=digest(root/"evidence/source/freeze.json"),build_manifest_sha256=digest(root/"evidence/build/manifest.json"),worker_package_sha256="a"*64,telemetry_layer_sha256="b"*64,function_prefix="synthetic-current")
            functions=[{"memory_mb":m,"function_name":"synthetic-current-m"+str(m),"version":"1","package_sha256":"a"*64}for m in config["matrix"]["memory_mb"]]
            index={"functions":functions};put(str((generation.directory/"index.json").relative_to(root)),json.dumps(index).encode());first=next(x for x in functions if x["memory_mb"]==10240)
            identity=a._generation_dict(generation);dep={k:first[k]for k in ("function_name","version","package_sha256")}
            hashes={};dispatches={};outcomes={}
            for line in ledger.read_bytes().splitlines(keepends=True):
                row=json.loads(line);kind=row.get("record_type");attempt=row.get("attempt_id")
                if kind=="DISPATCH":dispatches[attempt]=row
                if kind in ("OUTCOME","RESOLUTION"):outcomes[attempt]=row
                if kind in ("DISPATCH","OUTCOME","RESOLUTION"):hashes[(kind,attempt)]=hashlib.sha256(line).hexdigest()
            reviewed=[{"attempt_id":attempt,"dispatch_line_sha256":hashes[("DISPATCH",attempt)],"outcome_line_sha256":hashes[(row["record_type"],attempt)],"record_type":row["record_type"],"prior_deployment_identity":dispatches[attempt]["deployment_identity"]}for attempt,row in outcomes.items()]
            review={"schema_version":1,"status":"ENGINEERING_REVIEWED_RESTART_APPROVED","decision":"CONTINUE_WITH_CURRENT_DEPLOYMENT_GENERATION","block":"readiness","current_generation":identity,"reviewed_by":"synthetic-offline-fixture","reviewed_utc":"2026-11-06T00:00:00Z","rationale":"Synthetic flow-only fixture, all previous dispatches remain charged","baseline_ledger_prefix_bytes":ledger.stat().st_size,"baseline_ledger_prefix_sha256":digest(ledger),"reviewed_historical_attempts":reviewed}
            successor=put(a.NATIVE_EPOCH_RESTART_REVIEW_REL,json.dumps(review).encode())
            predecessor=put("evidence/reviews/deployment-generation-restarts/readiness.json",b"immutable predecessor must not be parsed as current review")
            oldbytes=predecessor.read_bytes()
            for rel in (a.NATIVE_EPOCH_CANDIDATE_REL,a.NATIVE_EPOCH_REVIEW_REL,a.NATIVE_EPOCH_ACTIVATION_REL):put(rel,b"{}")
            proof=put("evidence/synthetic-native-proof.json",b"synthetic native proof boundary")
            binding=p.ValidatedNativeEpochBinding(p.READINESS_CONTRACT_SHA256,p.READINESS_APPROVAL_SHA256,identity,{},digest(generation.directory/"index.json"),dep,"c"*64,"d"*64,"e"*64,"synthetic-fixture",p._VALIDATED_NATIVE_EPOCH_SEAL)
            transition={"native_binding":binding,"document_refs":tuple((rel,digest(root/rel))for rel in (a.NATIVE_EPOCH_CANDIDATE_REL,a.NATIVE_EPOCH_REVIEW_REL,a.NATIVE_EPOCH_ACTIVATION_REL,a.NATIVE_EPOCH_RESTART_REVIEW_REL)),"proof_stats":({"path":str(proof.relative_to(root)),"bytes":proof.stat().st_size,"sha256":digest(proof),"stat":a._stat_identity(proof)},)}
            stack.enter_context(patch.object(a,"_verified_native_epoch_transition",return_value=transition))
            stack.enter_context(patch.object(a,"_reviewed_native_epoch_postbaseline_charges",return_value=(a.NATIVE_EPOCH_RESTART_REVIEW_REL,digest(successor),(),{})))
            stack.enter_context(patch("deployment_generation.load_generation_index",return_value=index))
            # The real context constructor validates pinned contract, baseline ledger,
            # actual artifact paths/stats and captures exact document references.
            real_prepare=a.prepare_readiness_context
            calls=[]
            def prepare(*args):
                ctx=real_prepare(*args);calls.append(ctx)
                if variant=="fake":return SimpleNamespace(native_epoch_binding=binding)
                if variant=="stale":object.__setattr__(ctx,"generation_identity",dict(identity,function_prefix="other"))
                if variant=="drift":successor.write_bytes(successor.read_bytes()+b" ")
                return ctx
            stack.enter_context(patch.object(a,"prepare_readiness_context",side_effect=prepare))
            stack.enter_context(patch.object(c,"require_no_unresolved_query_dispatches"))
            stack.enter_context(patch.object(c,"verify_sources"))
            stack.enter_context(patch.object(c,"build_artifact_path",side_effect=lambda root,key,legacy:root/manifest[key]))
            stack.enter_context(patch.object(c,"resolve_operation_generation",return_value=(generation,None)))
            stack.enter_context(patch.object(c,"select_current_generation_auditor_mode",return_value=None))
            network=stack.enter_context(patch.object(socket.socket,"connect",side_effect=AssertionError("NETWORK_FORBIDDEN")))
            sentinel=stack.enter_context(patch.object(c,"session_clients",side_effect=BeforeNetwork("validated frontdoor reached pre-network boundary")))
            if standalone:
                cohort=c.deployment_generation_cohort(root,config,"readiness",order,records,require_restart_review=True,generation_override=generation)
                self.assertEqual(cohort["restart_review_sha256"],digest(successor));self.assertEqual(len(cohort["historical_attempt_ids"]),50);sentinel.assert_not_called()
            elif variant=="ok":
                with self.assertRaises(BeforeNetwork):c.run_block(root,config,"readiness",limit=0)
                sentinel.assert_called_once()
            else:
                with self.assertRaisesRegex(ValueError,"VERIFIED_CONTEXT_REQUIRED|LOCKED_GENERATION_CONTEXT_CHANGED|LOCKED_TRANSITION_DOCUMENT_CHANGED"):c.run_block(root,config,"readiness",limit=0)
                sentinel.assert_not_called()
            self.assertEqual(len(calls),1);self.assertEqual(predecessor.read_bytes(),oldbytes);network.assert_not_called()
    def test_frontdoor_native_prepare_and_generic_cohort_agree_before_network(self):self.exercise()
    def test_other_cohort_callers_require_real_context_validation(self):self.exercise(standalone=True)
    def test_frontdoor_rejects_fabricated_context_before_network(self):self.exercise("fake")
    def test_frontdoor_rejects_stale_context_before_network(self):self.exercise("stale")
    def test_frontdoor_rejects_restart_drift_before_network(self):self.exercise("drift")


# SOURCE17_NATIVE_TRANSITION_REGRESSIONS
import importlib.util as gate17_importlib
from unittest.mock import patch as gate17_patch
import hashlib
import importlib.util as gate17_importlib
import json
import unittest
from pathlib import Path
from unittest.mock import patch as gate17_patch

GATE17_HERE = Path(__file__).resolve().parent
GATE17_ROOT = next(p for p in GATE17_HERE.parents if (p / "evidence/source/freeze.json").is_file())
GATE17_PATH = GATE17_HERE.parent / "python/current_native_qualification_transition.py"
GATE17_BASE = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/model-cap-batched-transition-v1/"
GATE17_S16 = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/controller-config-native-bridge-v1/issued-source-sixteen-v5/"


def load_gate():
    spec = gate17_importlib.spec_from_file_location("native_transition_v6_test", GATE17_PATH)
    module = gate17_importlib.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ref(root, path):
    raw = (root / path).read_bytes()
    return {"path": path, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


class RuntimeNativeManifestBridgeTests(unittest.TestCase):
    def make_manifest(self, root):
        (root/"evidence/build").mkdir(parents=True)
        (root/"evidence/build/manifest.json").write_bytes(b'{"controller":"different"}\n')
        body=b'{"runtime":"retained-native-build"}\n'
        path=root/"history/native-build.json"
        path.parent.mkdir()
        path.write_bytes(body)
        return path, {"path":"history/native-build.json","bytes":len(body),
                      "sha256":hashlib.sha256(body).hexdigest()}

    def test_archived_native_manifest_is_distinct_from_controller_manifest(self):
        from readiness_budget_epoch_admission import _build_manifest_bytes
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);path,ref=self.make_manifest(root)
            raw,value=_build_manifest_bytes(root,ref["sha256"],ref)
            self.assertEqual(raw,path.read_bytes())
            self.assertEqual(value,{"runtime":"retained-native-build"})
            with self.assertRaisesRegex(ValueError,"BUILD_MANIFEST_IDENTITY_MISMATCH"):
                _build_manifest_bytes(root,ref["sha256"])

    def test_archived_manifest_drift_is_rejected(self):
        from readiness_budget_epoch_admission import _build_manifest_bytes
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);path,ref=self.make_manifest(root)
            path.write_bytes(b'{"runtime":"changed"}\n')
            with self.assertRaisesRegex(ValueError,"BUILD_MANIFEST_IDENTITY_MISMATCH"):
                _build_manifest_bytes(root,ref["sha256"],ref)

    def test_archived_manifest_symlink_ancestor_is_rejected(self):
        from readiness_budget_epoch_admission import _build_manifest_bytes
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);path,ref=self.make_manifest(root)
            (root/"alias").symlink_to(path.parent,target_is_directory=True)
            ref=dict(ref,path="alias/native-build.json")
            with self.assertRaisesRegex(ValueError,"MANIFEST_REF_ANCESTOR_INVALID"):
                _build_manifest_bytes(root,ref["sha256"],ref)

    def test_reserve_manifest_reference_is_rejected_before_access(self):
        from readiness_budget_epoch_admission import _build_manifest_bytes
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);_path,ref=self.make_manifest(root)
            ref=dict(ref,path="evidence/sealed-reserve/private.json")
            with patch.object(Path,"is_symlink",side_effect=AssertionError("reserved path inspected")):
                with self.assertRaisesRegex(ValueError,"MANIFEST_REF_PATH_INVALID"):
                    _build_manifest_bytes(root,ref["sha256"],ref)

    def test_proof_count_limit_is_raised_only_when_explicitly_requested(self):
        from readiness_budget_epoch_admission import _verify_native_proof_refs,_check_locked_native_proof_refs
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);rows=[]
            for index in range(49):
                raw=("proof-"+str(index)).encode();relative="proof-"+str(index)+".json"
                (root/relative).write_bytes(raw)
                rows.append({"path":relative,"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()})
            self.assertEqual(len(_verify_native_proof_refs(root,rows[:32])),32)
            with self.assertRaisesRegex(ValueError,"PROOF_REFS_INVALID"):
                _verify_native_proof_refs(root,rows[:33])
            locked=_verify_native_proof_refs(root,rows[:39],maximum_refs=48)
            self.assertEqual(len(locked),39)
            _check_locked_native_proof_refs(root,locked)
            with self.assertRaisesRegex(ValueError,"PROOF_REFS_INVALID"):
                _verify_native_proof_refs(root,rows,maximum_refs=48)
            with self.assertRaisesRegex(ValueError,"PROOF_REF_LIMIT_INVALID"):
                _verify_native_proof_refs(root,rows[:1],maximum_refs=64)
            (root/rows[0]["path"]).write_bytes(b"changed proof")
            with self.assertRaisesRegex(ValueError,"LOCKED_PROOF_CHANGED"):
                _check_locked_native_proof_refs(root,locked)


class Source17PredecessorChainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from allocation_runtime_continuity import archived_parent_view, PARENT_CLOSURE_REF
        from combined_allocation_qualification import read_ref
        closure = read_ref(GATE17_ROOT, PARENT_CLOSURE_REF)
        cls._parent_context = archived_parent_view(GATE17_ROOT, closure["refs"])
        cls.root, _ = cls._parent_context.__enter__()
        cls.addClassCleanup(cls._parent_context.__exit__, None, None, None)
        cls.gate = load_gate()
        cls.authority16 = json.loads((GATE17_ROOT / (GATE17_BASE + "native-transition-authority-v5.json")).read_text())
        cls.parent_authority = json.loads((GATE17_ROOT / cls.authority16["parent_native_authority"]["path"]).read_text())
        cls.native = json.loads((GATE17_ROOT / cls.parent_authority["native_v3_qualification"]["path"]).read_text())
        cls.native_result = json.loads((GATE17_ROOT / cls.parent_authority["native_v3_verifier_result"]["path"]).read_text())
        cls.archive = json.loads((GATE17_ROOT / cls.parent_authority["full_archive_closure"]["path"]).read_text())
        cls.allocation = {"contract_id": cls.native["contract_id"], "requested_scope": cls.native["covered_scope"]}
        cls.authority = dict(cls.authority16)
        cls.authority.update({
            "active_freeze": ref(GATE17_ROOT, "Q/source-seventeen-v1/immutable-predecessors/551bea9dfff1b32bdbfe7fe1531cb9009a4797bcb40563885949c106c588a4b0.json"),
            "active_build": ref(GATE17_ROOT, "Q/source-seventeen-v1/immutable-predecessors/e2a178a23c76b881cfd607a17c5a8d742ef9e7222ff8b79c5bbd5b83d15e0cfb.json"),
            "active_index": ref(GATE17_ROOT, "Q/source-seventeen-v1/immutable-predecessors/38551cf73f56fa5ca0079f0758e899ae5848d8bbfadd10ce49afccd0629677a0.json"),
            "active_build": ref(GATE17_ROOT, "Q/source-seventeen-v1/immutable-predecessors/e2a178a23c76b881cfd607a17c5a8d742ef9e7222ff8b79c5bbd5b83d15e0cfb.json"),
            "active_index": ref(GATE17_ROOT, "Q/source-seventeen-v1/immutable-predecessors/38551cf73f56fa5ca0079f0758e899ae5848d8bbfadd10ce49afccd0629677a0.json"),
            "source16_authority_ref": ref(GATE17_ROOT, GATE17_BASE + "native-transition-authority-v5.json"),
            "source16_candidate_ref": ref(GATE17_ROOT, GATE17_BASE + "source-transition-candidate-v5.json"),
            "source16_review_ref": ref(GATE17_ROOT, GATE17_BASE + "source-transition-root-review-v5.json"),
            "source16_manifest_ref": ref(GATE17_ROOT, GATE17_S16 + "manifest.json"),
            "source16_gate_ref": ref(GATE17_ROOT, GATE17_S16 + "staged/python/current_native_qualification_transition.py"),
            "owner_cap_chain": {
                "candidate_ref": ref(GATE17_ROOT, "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-q3-sf2-n1-v1/candidate.json"),
                "owner_consent_ref": ref(GATE17_ROOT, "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-q3-sf2-n1-v1/owner-consent.json"),
                "root_review_ref": ref(GATE17_ROOT, "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-q3-sf2-n1-v1/root-review.json"),
                "activation_ref": ref(GATE17_ROOT, "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-q3-sf2-n1-v1/activation.json"),
            },
            "owner_cap_scope": {"cell_id":"Q3-sf2-m10240-n1","old_absolute_cap":7,"new_absolute_cap":9,
                "additional_attempts":2,"shared_ceiling":231,"global_ceiling":15584,
                "all_prior_dispatches_remain_charged":True,"dispatch_refunds":False,"other_cells_unchanged":True},
        })
        index = json.loads((GATE17_ROOT / cls.authority["active_index"]["path"]).read_text())
        cls.authority["active_generation"] = index["generation"]
        row = next(item for item in index["functions"] if item.get("memory_mb") == 10240)
        cls.authority["deployment_identity"] = {
            "function_name": row["function_name"], "version": row["version"],
            "memory_mb": 10240, "package_sha256": row["package_sha256"],
            "source_freeze_sha256": index["generation"]["source_freeze_sha256"],
            "build_manifest_sha256": index["generation"]["build_manifest_sha256"],
        }
        current = json.loads((GATE17_ROOT / cls.authority["active_freeze"]["path"]).read_text())
        cls.authority["active_source_map_sha256"] = cls.gate.source_map_sha256(cls.gate.source_rows(current))

    def run_link(self, authority=None, read_json=None):
        if read_json is None:
            return self.gate._verify_source16_link(self.root, authority or self.authority,
                self.native, self.native_result, self.archive, self.allocation)
        with gate17_patch.object(self.gate, "read_json", side_effect=read_json):
            return self.gate._verify_source16_link(self.root, authority or self.authority,
                self.native, self.native_result, self.archive, self.allocation)

    def test_real_7b_to_34dd_to_551_chain_passes_with_all16_rows(self):
        result = self.run_link()
        self.assertEqual(len(result[10]), 16)
        self.assertEqual(len(result[11]), 16)
        self.assertEqual(self.authority["active_freeze"]["sha256"], "551bea9dfff1b32bdbfe7fe1531cb9009a4797bcb40563885949c106c588a4b0")

    def test_wrong_source16_authority_hash_rejected(self):
        bad = dict(self.authority); bad["source16_authority_ref"] = dict(bad["source16_authority_ref"])
        bad["source16_authority_ref"]["sha256"] = "0" * 64
        with self.assertRaises(self.gate.TransitionError): self.run_link(bad)

    def test_wrong_source16_review_hash_rejected(self):
        bad = dict(self.authority); bad["source16_review_ref"] = dict(bad["source16_review_ref"])
        bad["source16_review_ref"]["bytes"] += 1
        with self.assertRaises(self.gate.TransitionError): self.run_link(bad)

    def test_wrong_source16_manifest_hash_rejected(self):
        bad = dict(self.authority); bad["source16_manifest_ref"] = dict(bad["source16_manifest_ref"])
        bad["source16_manifest_ref"]["sha256"] = "0" * 64
        with self.assertRaises(self.gate.TransitionError): self.run_link(bad)

    def test_wrong_source16_gate_hash_rejected(self):
        bad = dict(self.authority); bad["source16_gate_ref"] = dict(bad["source16_gate_ref"])
        bad["source16_gate_ref"]["sha256"] = "0" * 64
        with self.assertRaises(self.gate.TransitionError): self.run_link(bad)

    def test_wrong_immutable_551_snapshot_rejected(self):
        bad = dict(self.authority); bad["active_freeze"] = dict(bad["active_freeze"])
        bad["active_freeze"]["sha256"] = "0" * 64
        with self.assertRaises(self.gate.TransitionError): self.run_link(bad)

    def test_wrong_immutable_551_build_rejected(self):
        bad = dict(self.authority); bad["active_build"] = dict(bad["active_build"])
        bad["active_build"]["sha256"] = "0" * 64
        with self.assertRaises(self.gate.TransitionError): self.run_link(bad)

    def test_wrong_immutable_551_index_rejected(self):
        bad = dict(self.authority); bad["active_index"] = dict(bad["active_index"])
        bad["active_index"]["sha256"] = "0" * 64
        with self.assertRaises(self.gate.TransitionError): self.run_link(bad)

    def test_mutated_original_7b_to_34dd_review_rejected(self):
        original = self.gate.read_json
        review_path = self.authority16["parent_transition_review"]["path"]
        def tampered(root, ref_value, cap=32 * 1024 * 1024):
            value = original(root, ref_value, cap)
            if ref_value.get("path") == review_path:
                value = dict(value); value["controller_patches"] = {}
            return value
        with self.assertRaises(ValueError): self.run_link(read_json=tampered)

    def test_source16_review_cannot_rebind_candidate(self):
        original = self.gate.read_json
        review_path = self.authority["source16_review_ref"]["path"]
        def tampered(root, ref_value, cap=32 * 1024 * 1024):
            value = original(root, ref_value, cap)
            if ref_value.get("path") == review_path:
                value = dict(value); value["authority_sha256"] = "0" * 64
            return value
        with self.assertRaises(ValueError): self.run_link(read_json=tampered)

    def test_changed_551_source_snapshot_rejected(self):
        original = self.gate.read_json
        freeze_path = self.authority["active_freeze"]["path"]
        def tampered(root, ref_value, cap=32 * 1024 * 1024):
            value = original(root, ref_value, cap)
            if ref_value.get("path") == freeze_path:
                value = dict(value); value["artifacts"] = list(value["artifacts"]); value["artifacts"].pop()
            return value
        with self.assertRaises(ValueError): self.run_link(read_json=tampered)


