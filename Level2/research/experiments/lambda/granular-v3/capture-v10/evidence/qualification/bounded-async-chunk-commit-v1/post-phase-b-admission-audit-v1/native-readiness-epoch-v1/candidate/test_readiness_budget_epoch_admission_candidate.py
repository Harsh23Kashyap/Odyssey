import hashlib
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import readiness_budget_epoch_admission_candidate as admission_candidate
from readiness_budget_epoch_admission_candidate import (
    APPROVAL_REL, CONTRACT_REL, CONTRACT_SHA256, _read_regular,
    admit_readiness_dispatch, approved_absolute_cell_caps, ensure_prospective_allowance,
    _artifact_paths,
    load_epoch_inputs, overlay_readiness_allocation,
    validate_transition_document_graph, compact_transition_candidate,
    TRANSITION_REL, TRANSITION_REVIEW_REL,
    _verify_native_proof_refs, _check_locked_native_proof_refs,
    _verified_native_epoch_transition, NATIVE_EPOCH_ACTIVATION_REL,
    NATIVE_EPOCH_CANDIDATE_REL,
    _reviewed_native_epoch_postbaseline_charges,
)
from readiness_budget_epoch_policy_candidate import (
    PolicyError, MAX_LEDGER_BYTES, MAX_LEDGER_LINE_BYTES,
    create_validated_ledger_state, refresh_validated_ledger_state,
)

ROOT=next(p for p in Path(__file__).resolve().parents if (p / "python/readiness_budget_epoch_contract.json").is_file())
CONTRACT=json.loads((ROOT/CONTRACT_REL).read_bytes())

def pinned_baseline():
    ref=CONTRACT["baseline_ledger"]
    raw=(ROOT/ref["path"]).read_bytes()
    baseline=raw[:ref["bytes"]]
    if len(baseline)!=ref["bytes"] or hashlib.sha256(baseline).hexdigest()!=ref["sha256"]:
        raise AssertionError("pinned readiness baseline changed")
    return baseline

def _generation_dict_for_test(generation):
    return {key:generation[key] for key in ("source_freeze_sha256","build_manifest_sha256",
        "worker_package_sha256","telemetry_layer_sha256","function_prefix")}

class ReadinessEpochAdmissionTests(unittest.TestCase):
    def test_successor_restart_review_extends_exact_history_and_refuses_unreviewed_or_torn_suffix(self):
        ledger=ROOT/CONTRACT["baseline_ledger"]["path"]
        state=create_validated_ledger_state(ledger,CONTRACT)
        gen_root=ROOT/"evidence/deployment/generations/34dd29747ac0b9a93fa31ea5a7075d32fb61881d6bfde5a4bbdf8a89d3deab4d/f834bf5bb8bafb006312251e60f827c6ed0d1289769b7c584b80cef862de125f"
        index=json.loads((gen_root/"index.json").read_bytes())
        generation=index["generation"]
        generation_obj=type("Generation",(),{
            "directory":str(gen_root),"source_freeze_sha256":generation["source_freeze_sha256"],
            "build_manifest_sha256":generation["build_manifest_sha256"],
            "worker_package_sha256":generation["worker_package_sha256"],
            "telemetry_layer_sha256":generation["telemetry_layer_sha256"],
            "function_prefix":generation["function_prefix"]})()
        deployment_row=next(row for row in index["functions"] if row["memory_mb"]==10240)
        deployment={key:deployment_row[key] for key in ("function_name","version","package_sha256")}
        index_sha=hashlib.sha256((gen_root/"index.json").read_bytes()).hexdigest()
        old_path=ROOT/"evidence/reviews/deployment-generation-restarts/readiness.json"
        old_raw=old_path.read_bytes();old=json.loads(old_raw)
        full_raw=ledger.read_bytes()
        self.assertEqual(len(full_raw),state.offset)
        self.assertEqual(len(state.dispatches),55)
        rows=[];line_hashes={}
        for line in full_raw.splitlines(keepends=True):
            row=json.loads(line);rows.append(row)
            if row.get("record_type") in ("DISPATCH","OUTCOME","RESOLUTION"):
                line_hashes[(row["record_type"],row.get("attempt_id"))]=hashlib.sha256(line).hexdigest()
        dispatches={row["attempt_id"]:row for row in rows if row.get("record_type")=="DISPATCH"}
        outcomes={row["attempt_id"]:row for row in rows if row.get("record_type") in ("OUTCOME","RESOLUTION")}
        reviewed=[]
        for attempt,outcome in outcomes.items():
            dispatch=dispatches[attempt]
            if dispatch.get("deployment_identity")!=deployment:
                reviewed.append({"attempt_id":attempt,
                    "dispatch_line_sha256":line_hashes[("DISPATCH",attempt)],
                    "outcome_line_sha256":line_hashes[(outcome["record_type"],attempt)],
                    "record_type":outcome["record_type"],
                    "prior_deployment_identity":dispatch.get("deployment_identity")})
        restart={"schema_version":1,"status":"ENGINEERING_REVIEWED_RESTART_APPROVED",
            "decision":"CONTINUE_WITH_CURRENT_DEPLOYMENT_GENERATION","block":"readiness",
            "current_generation":_generation_dict_for_test(generation),"deployment_index_sha256":index_sha,
            "reviewed_by":"root","reviewed_utc":"candidate-test","rationale":"candidate fixture",
            "baseline_ledger_prefix_bytes":len(full_raw),
            "baseline_ledger_prefix_sha256":hashlib.sha256(full_raw).hexdigest(),
            "predecessor_restart_review_ref":{"path":"evidence/reviews/deployment-generation-restarts/readiness.json",
                "bytes":len(old_raw),"sha256":hashlib.sha256(old_raw).hexdigest()},
            "predecessor_ledger_prefix_bytes":old["baseline_ledger_prefix_bytes"],
            "predecessor_ledger_prefix_sha256":old["baseline_ledger_prefix_sha256"],
            "reviewed_historical_attempts":reviewed}
        raw=json.dumps(restart,sort_keys=True,separators=(",",":" )).encode()+b"\n"
        result=_reviewed_native_epoch_postbaseline_charges(ROOT,{},generation_obj,index,deployment,state,raw)
        self.assertEqual(len(result[2]),5)
        self.assertEqual(set(result[2]),set(state.dispatches)-set(state.baseline_dispatches))
        self.assertEqual(len(reviewed),55)
        old_prefix=old["baseline_ledger_prefix_bytes"]
        unreviewed=dict(restart,baseline_ledger_prefix_bytes=old_prefix,
            baseline_ledger_prefix_sha256=old["baseline_ledger_prefix_sha256"],
            reviewed_historical_attempts=old["reviewed_historical_attempts"])
        with self.assertRaisesRegex(ValueError,"READINESS_NATIVE_EPOCH_UNREVIEWED_POSTBASELINE_ATTEMPT"):
            _reviewed_native_epoch_postbaseline_charges(ROOT,{},generation_obj,index,deployment,state,
                json.dumps(unreviewed,sort_keys=True,separators=(",",":" )).encode()+b"\n")
        torn=dict(restart,baseline_ledger_prefix_bytes=len(full_raw)-1,
            baseline_ledger_prefix_sha256=hashlib.sha256(full_raw[:-1]).hexdigest())
        with self.assertRaisesRegex(ValueError,"READINESS_NATIVE_EPOCH_RESTART_PREFIX_CHANGED"):
            _reviewed_native_epoch_postbaseline_charges(ROOT,{},generation_obj,index,deployment,state,
                json.dumps(torn,sort_keys=True,separators=(",",":" )).encode()+b"\n")

    def test_explicit_native_selector_never_falls_back_to_controller_transition(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            selector=root/NATIVE_EPOCH_ACTIVATION_REL
            selector.parent.mkdir(parents=True)
            selector.write_bytes(b'{}\n')
            generation=type("Generation",(),{"directory":str(root),"source_freeze_sha256":"a"*64,
                "build_manifest_sha256":"b"*64,"worker_package_sha256":"c"*64,
                "telemetry_layer_sha256":"d"*64,"function_prefix":"x"})()
            with patch.object(admission_candidate,"load_epoch_inputs",return_value=({}, {}, b"{}")), \
                 patch.object(admission_candidate,"_verified_controller_transition",
                              side_effect=AssertionError("controller fallback must not run")):
                with self.assertRaisesRegex(
                    ValueError,
                    "READINESS_EPOCH_INPUT_MISSING:.*" + re.escape(NATIVE_EPOCH_CANDIDATE_REL),
                ):
                    admission_candidate.prepare_readiness_context(
                        root, {}, generation, {}, {"function_name":"x-m10240","version":"1","package_sha256":"c"*64})

    def test_native_candidate_contract_mismatch_refuses_before_gate_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            gdir=root/"generation";gdir.mkdir()
            generation=type("Generation",(),{"directory":str(gdir),"source_freeze_sha256":"a"*64,
                "build_manifest_sha256":"b"*64,"worker_package_sha256":"c"*64,
                "telemetry_layer_sha256":"d"*64,"function_prefix":"x"})()
            index={"schema_version":1,"generation":{
                "source_freeze_sha256":generation.source_freeze_sha256,
                "build_manifest_sha256":generation.build_manifest_sha256,
                "worker_package_sha256":generation.worker_package_sha256,
                "telemetry_layer_sha256":generation.telemetry_layer_sha256,
                "function_prefix":generation.function_prefix},"functions":[]}
            (gdir/"index.json").write_text(json.dumps(index))
            (root/CONTRACT_REL).parent.mkdir(parents=True)
            (root/CONTRACT_REL).write_bytes(b'{"schema":"fixture"}\n')
            (root/NATIVE_EPOCH_CANDIDATE_REL).parent.mkdir(parents=True,exist_ok=True)
            (root/NATIVE_EPOCH_CANDIDATE_REL).write_text(json.dumps({
                "schema":"readiness-budget-native-epoch-transition-candidate-v1",
                "status":"NATIVE_READINESS_EPOCH_TRANSITION_CANDIDATE_NOT_ADMISSION",
                "contract_sha256":"0"*64}))
            (root/"evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/root-review-v1.json").write_text("{}")
            (root/"evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/readiness-restart-review-v1.json").write_text("{}")
            (root/NATIVE_EPOCH_ACTIVATION_REL).write_text("{}")
            with self.assertRaisesRegex(ValueError,"READINESS_NATIVE_EPOCH_CANDIDATE_BINDING_INVALID"):
                _verified_native_epoch_transition(root,{},b"{}",generation,index,
                    {"function_name":"x-m10240","version":"1","package_sha256":"c"*64})

    def test_native_proof_refs_are_hashed_once_then_stat_locked(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            receipt=root/"qualification.json"
            authority=root/"authority.json"
            receipt.write_bytes(b'{"status":"ROOT_REVIEWED_NATIVE_V3_QUALIFIED"}\n')
            authority.write_bytes(b'{"status":"ROOT_APPROVED_NATIVE_V3_CONTROLLER_AUTHORITY"}\n')
            refs=[{"path":p.name,"bytes":p.stat().st_size,"sha256":hashlib.sha256(p.read_bytes()).hexdigest()}
                  for p in (receipt,authority)]
            locked=_verify_native_proof_refs(root,refs)
            _check_locked_native_proof_refs(root,locked)
            receipt.write_bytes(b'{"status":"CHANGED"}\n')
            with self.assertRaisesRegex(ValueError,"READINESS_NATIVE_EPOCH_LOCKED_PROOF_CHANGED:qualification.json"):
                _check_locked_native_proof_refs(root,locked)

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
        from readiness_budget_epoch_admission_candidate import _active_build_identity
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

    def test_every_absolute_cap_is_baseline_plus_two(self):
        config=json.loads((ROOT/"config/campaign.json").read_text())
        caps=approved_absolute_cell_caps(ROOT,config,{"Q3-sf2-m10240-n1":6})
        base=CONTRACT["scope"]["baseline_current_campaign_dispatches"]
        self.assertEqual(set(caps),set(base))
        self.assertEqual(caps,{cell:count+2 for cell,count in base.items()})
        self.assertEqual(caps["Q3-sf2-m10240-n1"],7)

    def test_campaign_configuration_projects_all_40_approved_absolute_caps(self):
        from campaign import configuration
        config=configuration(ROOT)
        caps=config["blocks"]["readiness"]["approved_cell_caps"]
        baseline=CONTRACT["scope"]["baseline_current_campaign_dispatches"]
        self.assertEqual(set(caps),set(baseline))
        self.assertEqual(caps,{cell:count+2 for cell,count in baseline.items()})

    def test_readiness_resolution_never_uses_archive_auditor_old_generation(self):
        from unittest.mock import patch
        import controller
        current=object()
        with patch("deployment_generation.resolve_generation",return_value=current) as resolve_current, \
             patch.object(controller,"resolve_controller_generation",side_effect=AssertionError("old bridge called")):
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
        import readiness_budget_epoch_policy_candidate

        config=json.loads((ROOT/"config/campaign.json").read_text())
        base=dict(CONTRACT["scope"]["other_allocations_after"],readiness=231)
        actual,_=overlay_allocations(ROOT,config,base,{})
        config["_shared_budget"]={name:{"allocation":value} for name,value in actual.items()}
        cell={"cell_id":next(iter(CONTRACT["scope"]["baseline_current_campaign_dispatches"]))}
        deployment={"function_name":"candidate-m10240","version":"1","package_sha256":"a"*64}
        generation=SimpleNamespace(source_freeze_sha256="b"*64,build_manifest_sha256="c"*64,
            worker_package_sha256="d"*64,telemetry_layer_sha256="e"*64,function_prefix="candidate")
        index={"schema_version":1}
        context=SimpleNamespace(ledger_state=object(),historical_postbaseline_deployments=())
        policy_result={"new_dispatches":0}
        with patch("readiness_budget_epoch_admission_candidate._check_locked_context",return_value={"verified":True}), \
             patch("readiness_budget_epoch_policy_candidate.refresh_validated_ledger_state",
                   return_value=SimpleNamespace(counts=dict(CONTRACT["scope"]["baseline_current_campaign_dispatches"]))), \
             patch("readiness_budget_epoch_admission_candidate._active_build_identity",return_value={"build":"pinned"}), \
             patch.object(readiness_budget_epoch_policy_candidate,"validate_epoch",return_value=policy_result) as validate, \
             patch("readiness_budget_epoch_admission_candidate.ensure_prospective_allowance",return_value={"new_dispatches_before":0,"new_cell_dispatches_before":0}):
            result=admit_readiness_dispatch(ROOT,config,cell,deployment,generation,index,context)
        self.assertEqual(result["status"],"READINESS_EPOCH_DISPATCH_ADMITTED")
        budget_state=validate.call_args.args[8]
        self.assertEqual(budget_state["global_attempt_ceiling"],15584)
        self.assertEqual(budget_state["effective_allocations"],
                         dict(CONTRACT["scope"]["other_allocations_after"],readiness=231))

        from readiness_budget_epoch_admission_candidate import _readiness_policy_budget_view
        with self.assertRaisesRegex(ValueError,"SHARED_BUDGET_STATE_INVALID"):
            _readiness_policy_budget_view(ROOT,config,CONTRACT,actual,True)
        with self.assertRaisesRegex(ValueError,"SHARED_BUDGET_STATE_INVALID"):
            _readiness_policy_budget_view(ROOT,config,CONTRACT,actual,15583)
        config["_shared_budget"]["stress"]["allocation"] += 1
        with patch("readiness_budget_epoch_admission_candidate._check_locked_context",return_value={"verified":True}), \
             patch("readiness_budget_epoch_policy_candidate.refresh_validated_ledger_state",
                   return_value=SimpleNamespace(counts=dict(CONTRACT["scope"]["baseline_current_campaign_dispatches"]))), \
             patch.object(readiness_budget_epoch_policy_candidate,"validate_epoch",side_effect=AssertionError("unapproved map reached readiness policy")):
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
        from readiness_budget_epoch_admission_candidate import _reviewed_postbaseline_charges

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
        from readiness_budget_epoch_admission_candidate import _reviewed_postbaseline_charges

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
