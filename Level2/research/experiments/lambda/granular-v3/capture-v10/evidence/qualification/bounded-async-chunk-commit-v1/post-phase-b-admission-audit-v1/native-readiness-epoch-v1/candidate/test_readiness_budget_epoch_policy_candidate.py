import copy
import hashlib
import json
import unittest
import tempfile
from pathlib import Path
from readiness_budget_epoch_policy_candidate import (PolicyError, validate_compatibility, validate_epoch,
                                             create_validated_ledger_state, refresh_validated_ledger_state, CONTROLLER_PATHS,
                                             _seal_validated_native_epoch_binding)
from readiness_budget_epoch_admission_candidate import ensure_prospective_allowance

HERE = next(p for p in Path(__file__).resolve().parents if (p / "python/readiness_budget_epoch_contract.json").is_file())
CONTRACT = json.loads((HERE / "python/readiness_budget_epoch_contract.json").read_bytes())
APPROVAL = json.loads((HERE / "python/readiness_budget_epoch_approval.json").read_bytes())

def jsonl(rows):
    return b"".join(json.dumps(row,sort_keys=True,separators=(",",":")).encode()+b"\n" for row in rows)

def fixture():
    contract = copy.deepcopy(CONTRACT)
    ref=contract["baseline_ledger"]
    raw=(HERE/ref["path"]).read_bytes()
    baseline=raw[:ref["bytes"]]
    if len(baseline)!=ref["bytes"] or hashlib.sha256(baseline).hexdigest()!=ref["sha256"]:
        raise AssertionError("pinned readiness baseline changed")
    generation = copy.deepcopy(contract["generation"])
    deployment = {"function_name":generation["function_prefix"]+"-m10240",
                  "version":"7","package_sha256":generation["worker_package_sha256"]}
    index = {"schema_version":1,"generation":copy.deepcopy(generation),
             "functions":[{"memory_mb":10240,**deployment,
                           "source_freeze_sha256":generation["source_freeze_sha256"],
                           "build_manifest_sha256":generation["build_manifest_sha256"],
                           "telemetry_layer_sha256":generation["telemetry_layer_sha256"]}]}
    budget = {"global_attempt_ceiling":15584,
              "effective_allocations":dict(contract["scope"]["other_allocations_after"],readiness=231)}
    return contract,copy.deepcopy(APPROVAL),baseline,generation,copy.deepcopy(contract["build_identity"]),index,deployment,budget


def append_two_each(contract, baseline, deployment):
    rows, n = [], 0
    for cell in sorted(contract["scope"]["baseline_current_campaign_dispatches"]):
        for _ in range(2):
            n += 1
            attempt = "new-" + str(n)
            rows.extend([
                {"record_type":"DISPATCH","block":"readiness","cell_id":cell,"attempt_id":attempt,
                 "deployment_identity":deployment},
                {"record_type":"OUTCOME","block":"readiness","cell_id":cell,"attempt_id":attempt},
            ])
    return baseline + jsonl(rows)

class ReadinessEpochTests(unittest.TestCase):
    def native_fixture(self):
        c,a,b,g,bi,_i,_d,budget=fixture()
        freeze="a"*64
        build="b"*64
        package="c"*64
        layer="d"*64
        newg={"source_freeze_sha256":freeze,"build_manifest_sha256":build,
              "worker_package_sha256":package,"telemetry_layer_sha256":layer,
              "function_prefix":c["function_base"]+"-g"+freeze[:12]+"-"+build[:8]}
        newbi=copy.deepcopy(bi)
        newbi.update({"source_freeze_sha256":freeze,"build_manifest_sha256":build,
                      "worker_package_sha256":package,"telemetry_layer_sha256":layer,
                      "bootstrap_sha256":"e"*64,"helper_sha256":"f"*64})
        deployment={"function_name":newg["function_prefix"]+"-m10240","version":"1","package_sha256":package}
        index={"schema_version":1,"generation":newg,"functions":[{"memory_mb":10240,**deployment,
                "source_freeze_sha256":freeze,"build_manifest_sha256":build,"telemetry_layer_sha256":layer}]}
        index_sha="9"*64
        verifier={"status":"NATIVE_QUALIFIED_READINESS_EPOCH_TRANSITION_VERIFIED_NOT_ADMISSION",
                  "qualified_parent":{"source_freeze_sha256":"7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d",
                                      "build_manifest_sha256":"4dcfc75e032868568a72e37f04247dacb9c52db8e90602a9c08f9483e6725f17"},
                  "active_current":{"source_freeze_sha256":freeze,"build_manifest_sha256":build,
                                    "deployment_index_sha256":index_sha},
                  "successor":{"source_freeze_sha256":freeze,"build_manifest_sha256":build,
                               "deployment_index_sha256":index_sha},
                  "changed_paths":["python/controller.py"],
                  "native_artifacts":{"worker_package_sha256":package,"telemetry_layer_sha256":layer},
                  "proof_refs":[{"path":"native-proof.json","bytes":1,"sha256":"a"*64}],
                  "scientific_qualification_reuse":False,"campaign_admission":False,
                  "deployment_authorized":False}
        binding=_seal_validated_native_epoch_binding(
            contract_sha256="66b474bd05d52410ee378eda697ac2c3d242b494305d4efccb6677936ec3db6d",
            approval_sha256="ac1ab33417af56d37c4aacec2ce025bcb5e09aac07240c4f5111ba86aa9c5cd5",
            generation=newg,build_identity=newbi,generation_index_sha256=index_sha,
            deployment_identity=deployment,transition_sha256="a"*64,review_sha256="b"*64,
            activation_sha256="c"*64,verifier_result=verifier)
        return c,a,b,newg,newbi,index,deployment,budget,index_sha,binding

    def test_native_epoch_seal_preserves_approved_eighty_231_two_per_cell_and_global_cap(self):
        c,a,b,g,bi,index,deployment,budget,index_sha,binding=self.native_fixture()
        result=validate_epoch(c,a,b,append_two_each(c,b,deployment),g,bi,index,deployment,budget,
                              native_epoch_binding=binding,generation_index_sha256=index_sha)
        self.assertEqual(result["new_dispatches"],80)
        self.assertEqual(result["total_shared_charges"],231)
        self.assertEqual(result["readiness_epoch_bridge"],"NATIVE_REQUALIFICATION")
        self.assertFalse(result["scientific_qualification_reuse"])

    def test_native_epoch_rejects_unsanctioned_or_changed_index_and_generation(self):
        c,a,b,g,bi,index,deployment,budget,index_sha,binding=self.native_fixture()
        with self.assertRaisesRegex(PolicyError,"ACTIVE_GENERATION_MISMATCH"):
            validate_epoch(c,a,b,b,g,bi,index,deployment,budget)
        with self.assertRaisesRegex(PolicyError,"NATIVE_EPOCH_GENERATION_INDEX_MISMATCH"):
            validate_epoch(c,a,b,b,g,bi,index,deployment,budget,native_epoch_binding=binding,
                           generation_index_sha256="8"*64)
        changed=copy.deepcopy(g);changed["source_freeze_sha256"]="7"*64
        with self.assertRaisesRegex(PolicyError,"NATIVE_EPOCH_ACTIVE_IDENTITY_MISMATCH"):
            validate_epoch(c,a,b,b,changed,bi,index,deployment,budget,native_epoch_binding=binding,
                           generation_index_sha256=index_sha)

    def test_native_epoch_keeps_existing_q3_cell_charge_exhausted(self):
        c,a,b,g,bi,index,deployment,budget,index_sha,binding=self.native_fixture()
        q3="Q3-sf2-m10240-n1"
        rows=[]
        for n in range(3):
            attempt="existing-q3-"+str(n)
            rows.extend([
                {"record_type":"DISPATCH","block":"readiness","cell_id":q3,"attempt_id":attempt,
                 "deployment_identity":deployment},
                {"record_type":"OUTCOME","block":"readiness","cell_id":q3,"attempt_id":attempt,
                 "outcome":"SUCCESS","deployment_identity":deployment},
            ])
        with self.assertRaisesRegex(PolicyError,"PER_CELL_CAP:"+q3):
            validate_epoch(c,a,b,b+jsonl(rows),g,bi,index,deployment,budget,
                           native_epoch_binding=binding,generation_index_sha256=index_sha)

    def test_current_q3_absolute_cap_seven_still_blocks_next_native_epoch_dispatch(self):
        c=copy.deepcopy(CONTRACT)
        q3="Q3-sf2-m10240-n1"
        self.assertEqual(c["scope"]["baseline_current_campaign_dispatches"][q3],5)
        observed=dict(c["scope"]["baseline_current_campaign_dispatches"])
        observed[q3]=7
        with self.assertRaisesRegex(RuntimeError,"READINESS_EPOCH_PROSPECTIVE_CELL_CAP_REACHED"):
            ensure_prospective_allowance(c["scope"],q3,observed,0)

    def test_approved_80_capacity_preserves_151_prior_charges(self):
        c,a,b,g,bi,i,d,budget=fixture()
        result=validate_epoch(c,a,b,append_two_each(c,b,d),g,bi,i,d,budget)
        self.assertEqual(result["new_dispatches"],80)
        self.assertEqual(result["total_shared_charges"],231)
        self.assertEqual(result["historical_charges_preserved"],101)
        self.assertEqual(result["status"],"POLICY_VALID_NOT_DISPATCH_AUTHORITY")

    def test_third_new_attempt_for_any_cell_refused(self):
        c,a,b,g,bi,i,d,budget=fixture()
        cell=sorted(c["scope"]["baseline_current_campaign_dispatches"])[0]
        rows=[]
        for n in range(3):
            attempt="too-many-"+str(n)
            rows.extend([
                {"record_type":"DISPATCH","block":"readiness","cell_id":cell,"attempt_id":attempt,"deployment_identity":d},
                {"record_type":"OUTCOME","block":"readiness","cell_id":cell,"attempt_id":attempt},
            ])
        with self.assertRaisesRegex(PolicyError,"PER_CELL_CAP"):
            validate_epoch(c,a,b,b+jsonl(rows),g,bi,i,d,budget)

    def test_baseline_hash_or_prefix_tamper_refused(self):
        c,a,b,g,bi,i,d,budget=fixture()
        with self.assertRaisesRegex(PolicyError,"BASELINE_(HASH|LENGTH)"):
            validate_epoch(c,a,b+b" ",b+b" ",g,bi,i,d,budget)
        changed=b.replace(b'"version":"1"',b'"version":"2"',1)
        with self.assertRaisesRegex(PolicyError,"LEDGER_PREFIX_CHANGED"):
            validate_epoch(c,a,b,changed,g,bi,i,d,budget)

    def test_wrong_generation_index_and_dispatch_package_refused(self):
        c,a,b,g,bi,i,d,budget=fixture()
        other=copy.deepcopy(g);other["build_manifest_sha256"]="f"*64
        with self.assertRaisesRegex(PolicyError,"ACTIVE_GENERATION_MISMATCH"):
            validate_epoch(c,a,b,b,other,bi,i,d,budget)
        with self.assertRaisesRegex(PolicyError,"GENERATION_INDEX_MISMATCH"):
            validate_epoch(c,a,b,b,g,bi,{"schema_version":1,"generation":other,"functions":i["functions"]},d,budget)
        bad=copy.deepcopy(d);bad["package_sha256"]="e"*64
        cell=sorted(c["scope"]["baseline_current_campaign_dispatches"])[0]
        row={"record_type":"DISPATCH","block":"readiness",
             "cell_id":cell,"attempt_id":"wrong-package","deployment_identity":bad}
        rows=[row,{"record_type":"OUTCOME","block":"readiness","cell_id":cell,"attempt_id":"wrong-package"}]
        with self.assertRaisesRegex(PolicyError,"NEW_DISPATCH_GENERATION_MISMATCH"):
            validate_epoch(c,a,b,b+jsonl(rows),g,bi,i,d,budget)

    def test_global_and_nonreadiness_allocations_are_immutable(self):
        c,a,b,g,bi,i,d,budget=fixture()
        changed=copy.deepcopy(budget);changed["global_attempt_ceiling"]=15585
        with self.assertRaisesRegex(PolicyError,"GLOBAL_CEILING"):
            validate_epoch(c,a,b,b,g,bi,i,d,changed)
        changed=copy.deepcopy(budget);changed["effective_allocations"]["stress"]+=1
        with self.assertRaisesRegex(PolicyError,"OTHER_ALLOCATIONS"):
            validate_epoch(c,a,b,b,g,bi,i,d,changed)

    def test_approval_scope_tamper_and_old_gate_reuse_refused(self):
        c,a,b,g,bi,i,d,budget=fixture()
        forged=copy.deepcopy(a);forged["scope"]["global_attempt_ceiling"]=15585
        with self.assertRaisesRegex(PolicyError,"APPROVAL_RECORD_CANONICAL_HASH"):
            validate_epoch(c,forged,b,b,g,bi,i,d,budget)
        c["scientific_qualification_reuse"]=True
        with self.assertRaisesRegex(PolicyError,"SCIENTIFIC_REUSE_FORBIDDEN"):
            validate_epoch(c,a,b,b,g,bi,i,d,budget)

    def test_readiness_and_native_compatibility_allowlists_match_exactly(self):
        from local_native_qualification_compatibility import CONTROLLER_ALLOWLIST
        self.assertEqual(CONTROLLER_PATHS, CONTROLLER_ALLOWLIST)
        self.assertEqual(len(CONTROLLER_PATHS), 28)

    def test_controller_only_compatibility_passes_but_keeps_gates_stale(self):
        h="a"*64;base="harsh-lambda-granular-v3-r10"
        oldf,newf="1"*64,"2"*64;oldb,newb="3"*64,"4"*64
        native={"bootstrap_sha256":h,"helper_sha256":"b"*64,"launcher_sha256":"c"*64,
                "worker_package_sha256":"d"*64,"telemetry_layer_sha256":"e"*64,
                "architecture":"x86_64","bootstrap_build_profile":{"profile":"release"},
                "extension_build_profile":{"profile":"release"},"extension_profile_override":"z",
                "launcher_rlimit_as_bytes":41943040,"extension_payload_install_path":"/opt/granular-telemetry/telemetry-extension",
                "remote_trace_memory_identity":{"worker_fixed_heap_bytes":16777216}}
        def gen(f,b):
            return {"source_freeze_sha256":f,"build_manifest_sha256":b,"worker_package_sha256":"d"*64,
                    "telemetry_layer_sha256":"e"*64,"function_prefix":base+"-g"+f[:12]+"-"+b[:8]}
        old={**native,"function_base":base,"source_map":{"python/controller.py":"1"*64},
             "worker_input_map":{"config/campaign.json":h},"generation":gen(oldf,oldb),
             "scientific_qualification_reuse":False}
        new={**native,"function_base":base,"source_map":{"python/controller.py":"2"*64},
             "worker_input_map":{"config/campaign.json":h},"generation":gen(newf,newb),
             "scientific_qualification_reuse":False,"requalification_required":True}
        result=validate_compatibility(old,new,["python/controller.py"])
        self.assertEqual(result["status"],"CONTROLLER_ONLY_NATIVE_BYTES_EQUAL_SCIENTIFIC_GATES_STALE")
        self.assertFalse(result["scientific_qualification_reuse"])

    def test_config_rust_input_and_native_artifact_deltas_refused(self):
        h="a"*64
        base={"source_map":{"config/campaign.json":h},"worker_input_map":{"config/campaign.json":h},
              "bootstrap_sha256":h,"helper_sha256":h,"launcher_sha256":h,"worker_package_sha256":h,
              "telemetry_layer_sha256":h,"architecture":"x86_64","bootstrap_build_profile":{},
              "extension_build_profile":{},"extension_profile_override":"z","launcher_rlimit_as_bytes":41943040,
              "extension_payload_install_path":"/x","remote_trace_memory_identity":{},"function_base":"base",
              "generation":{"source_freeze_sha256":h,"build_manifest_sha256":h,"worker_package_sha256":h,
              "telemetry_layer_sha256":h,"function_prefix":"base-gaaaaaaaaaaaa-aaaaaaaa",
              "generation_index_sha256":h},"scientific_qualification_reuse":False}
        config=copy.deepcopy(base);config["source_map"]={"config/campaign.json":"b"*64}
        with self.assertRaisesRegex(PolicyError,"COMPAT_NONCONTROLLER_PATH_CHANGED"):
            validate_compatibility(base,config,["config/campaign.json"])
        native=copy.deepcopy(base);native["source_map"]={"python/controller.py":"b"*64}
        native["worker_input_map"]={"config/campaign.json":"b"*64}
        with self.assertRaisesRegex(PolicyError,"COMPAT_NATIVE_INPUTS_CHANGED"):
            validate_compatibility(base,native,["python/controller.py"])
        artifact=copy.deepcopy(base);artifact["source_map"]={"config/campaign.json":h,"python/controller.py":"b"*64}
        artifact["helper_sha256"]="c"*64
        with self.assertRaisesRegex(PolicyError,"COMPAT_ARTIFACT_OR_PROFILE_CHANGED"):
            validate_compatibility(base,artifact,["python/controller.py"])



    def test_controller_epoch_transition_keeps_native_bytes_and_requires_new_generation(self):
        c,a,b,oldgen,oldbuild,index,olddeploy,budget=fixture()
        base="harsh-lambda-granular-v3-r10"
        old={"source_map":{"python/controller.py":"1"*64},
             "worker_input_map":{"src/lib.rs":"a"*64},
             "function_base":base,
             "generation":oldgen,
             "scientific_qualification_reuse":False,
             **oldbuild}
        newgen={**oldgen,
                "source_freeze_sha256":"1"*64,
                "build_manifest_sha256":"2"*64,
                "function_prefix":base+"-g111111111111-22222222"}
        newbuild={**oldbuild,"source_freeze_sha256":"1"*64,"build_manifest_sha256":"2"*64}
        new={"source_map":{"python/controller.py":"3"*64},
             "worker_input_map":{"src/lib.rs":"a"*64},
             "function_base":base,"generation":newgen,
             "scientific_qualification_reuse":False,"requalification_required":True,**newbuild}
        newdeploy={"function_name":newgen["function_prefix"]+"-m10240",
                   "version":"9","package_sha256":newgen["worker_package_sha256"]}
        newindex={"schema_version":1,"generation":newgen,"functions":[{"memory_mb":10240,**newdeploy,
                   "source_freeze_sha256":newgen["source_freeze_sha256"],
                   "build_manifest_sha256":newgen["build_manifest_sha256"],
                   "telemetry_layer_sha256":newgen["telemetry_layer_sha256"]}]}
        transition={"old":old,"new":new,"changed_paths":["python/controller.py"]}
        result=validate_epoch(c,a,b,b, newgen,newbuild,newindex,newdeploy,budget,transition)
        self.assertEqual(result["generation"],newgen)
        self.assertFalse(result["scientific_qualification_reuse"])

    def test_empty_function_rows_are_rejected(self):
        c,a,b,g,bi,i,d,budget=fixture()
        i["functions"]=[]
        with self.assertRaisesRegex(PolicyError,"GENERATION_10G_FUNCTION_ROW_MISSING_OR_DUPLICATED"):
            validate_epoch(c,a,b,b,g,bi,i,d,budget)

    def test_boolean_schema_and_cell_counts_are_rejected(self):
        c,a,b,g,bi,i,d,budget=fixture()
        i["schema_version"]=True
        with self.assertRaisesRegex(PolicyError,"GENERATION_INDEX_MISMATCH"):
            validate_epoch(c,a,b,b,g,bi,i,d,budget)
        c,a,b,g,bi,i,d,budget=fixture()
        first=next(iter(c["scope"]["baseline_current_campaign_dispatches"]))
        c["scope"]["baseline_current_campaign_dispatches"][first]=True
        with self.assertRaisesRegex(PolicyError,"CELL_COUNT_TYPES"):
            validate_epoch(c,a,b,b,g,bi,i,d,budget)

    def test_actual_10240_row_must_bind_deployment_version_and_all_build_hashes(self):
        c,a,b,g,bi,i,d,budget=fixture()
        i["functions"]=[]
        with self.assertRaisesRegex(PolicyError,"GENERATION_10G_FUNCTION_ROW_MISSING_OR_DUPLICATED"):
            validate_epoch(c,a,b,b,g,bi,i,d,budget)
        c,a,b,g,bi,i,d,budget=fixture()
        i["functions"][0]["version"]="8"
        with self.assertRaisesRegex(PolicyError,"DEPLOYMENT_INDEX_ROW_IDENTITY_MISMATCH"):
            validate_epoch(c,a,b,b,g,bi,i,d,budget)

    def test_resolutions_count_as_settled_without_refunding(self):
        c,a,b,g,bi,i,d,budget=fixture()
        cell=sorted(c["scope"]["baseline_current_campaign_dispatches"])[0]
        dispatch={"record_type":"DISPATCH","block":"readiness","cell_id":cell,"attempt_id":"rejected-once",
                  "deployment_identity":d}
        resolution={"record_type":"RESOLUTION","block":"readiness","cell_id":cell,"attempt_id":"rejected-once",
                    "outcome":"DEFINITE_REJECTION_NO_EXECUTION","cohort":"excluded",
                    "qualification":{"benchmark_eligible":False},"proof_path":"evidence/attempts/readiness/x/proof.json",
                    "proof_sha256":"a"*64,"attempt_cap_refunded":False}
        result=validate_epoch(c,a,b,b+jsonl([dispatch,resolution]),g,bi,i,d,budget)
        self.assertEqual(result["new_dispatches"],1)
        self.assertFalse(result["scientific_qualification_reuse"])
        resolution["attempt_cap_refunded"]=True
        with self.assertRaisesRegex(PolicyError,"RESOLUTION_NOT_CONTROLLER_VERIFIED"):
            validate_epoch(c,a,b,b+jsonl([dispatch,resolution]),g,bi,i,d,budget)

    def test_resume_prepared_ledger_with_completed_attempt_then_accept_next(self):
        c,a,baseline,g,bi,i,deployment,budget=fixture()
        cell=sorted(c["scope"]["baseline_current_campaign_dispatches"])[0]
        def pair(attempt):
            return jsonl([
                {"record_type":"DISPATCH","block":"readiness","cell_id":cell,"attempt_id":attempt,
                 "deployment_identity":deployment},
                {"record_type":"OUTCOME","block":"readiness","cell_id":cell,"attempt_id":attempt},
            ])
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"attempts.jsonl"
            path.write_bytes(baseline+pair("completed-before-resume"))
            state=create_validated_ledger_state(path,c)
            self.assertEqual(state.baseline_bytes,len(baseline))
            self.assertEqual(state.total_bytes,len(baseline)+len(pair("completed-before-resume")))
            self.assertEqual(state.prefix_sha256,hashlib.sha256(path.read_bytes()).hexdigest())
            with path.open("ab") as stream:
                stream.write(pair("next-attempt"))
            refresh_validated_ledger_state(path,state)
            self.assertEqual(state.counts[cell],c["scope"]["baseline_current_campaign_dispatches"][cell]+2)
            self.assertEqual(len(state.dispatches),52)
            self.assertEqual(state.dispatches.keys(),state.outcomes)

    def test_reviewed_settled_f9_suffix_is_preserved_and_charged_after_new_generation(self):
        c,a,b,oldgen,oldbuild,_oldindex,_olddeploy,budget=fixture()
        base="harsh-lambda-granular-v3-r10"
        newgen={**oldgen,"source_freeze_sha256":"1"*64,
                "build_manifest_sha256":"2"*64,
                "function_prefix":base+"-g111111111111-22222222"}
        newbuild={**oldbuild,"source_freeze_sha256":"1"*64,
                  "build_manifest_sha256":"2"*64}
        def side(gen, build, source_digest):
            source_map={"python/controller.py":source_digest}
            return {"function_base":base,"generation":gen,"source_map":source_map,
                    "worker_input_map":{"src/lib.rs":"a"*64},
                    "scientific_qualification_reuse":False,**build}
        transition={"old":side(oldgen,oldbuild,"3"*64),
                    "new":{**side(newgen,newbuild,"4"*64),"requalification_required":True},
                    "changed_paths":["python/controller.py"],
                    "scientific_qualification_reuse":False}
        deployment={"function_name":newgen["function_prefix"]+"-m10240",
                    "version":"9","package_sha256":newgen["worker_package_sha256"]}
        index={"schema_version":1,"generation":newgen,"functions":[
            {"memory_mb":10240,**deployment,
             "source_freeze_sha256":newgen["source_freeze_sha256"],
             "build_manifest_sha256":newgen["build_manifest_sha256"],
             "telemetry_layer_sha256":newgen["telemetry_layer_sha256"]}]}
        cell=sorted(c["scope"]["baseline_current_campaign_dispatches"])[0]
        prior={"function_name":"harsh-lambda-granular-v3-r10-gf9c018f64144-d5add5c0-m10240",
               "version":"4","package_sha256":"e"*64}
        attempt="settled-f9-postbaseline"
        rows=[
            {"record_type":"DISPATCH","block":"readiness","cell_id":cell,
             "attempt_id":attempt,"deployment_identity":prior},
            {"record_type":"OUTCOME","block":"readiness","cell_id":cell,"attempt_id":attempt},
        ]
        raw=b+jsonl(rows)
        result=validate_epoch(c,a,b,raw,newgen,newbuild,index,deployment,budget,
                              compatibility_transition=transition,
                              reviewed_historical_postbaseline={attempt:prior})
        self.assertEqual(result["new_dispatches"],1)
        self.assertEqual(result["reviewed_historical_postbaseline_dispatches"],1)
        self.assertEqual(result["total_shared_charges"],152)
        self.assertFalse(result["scientific_qualification_reuse"])

    def test_historical_f9_suffix_without_exact_reviewed_identity_is_rejected(self):
        c,a,b,oldgen,oldbuild,_oldindex,_olddeploy,budget=fixture()
        base="harsh-lambda-granular-v3-r10"
        newgen={**oldgen,"source_freeze_sha256":"1"*64,"build_manifest_sha256":"2"*64,
                "function_prefix":base+"-g111111111111-22222222"}
        newbuild={**oldbuild,"source_freeze_sha256":"1"*64,"build_manifest_sha256":"2"*64}
        old={"source_map":{"python/controller.py":"3"*64},"worker_input_map":{"src/lib.rs":"a"*64},
             "function_base":base,"generation":oldgen,"scientific_qualification_reuse":False,**oldbuild}
        new={"source_map":{"python/controller.py":"4"*64},"worker_input_map":{"src/lib.rs":"a"*64},
             "function_base":base,"generation":newgen,"scientific_qualification_reuse":False,
             "requalification_required":True,**newbuild}
        transition={"old":old,"new":new,"changed_paths":["python/controller.py"],
                    "scientific_qualification_reuse":False}
        deployment={"function_name":newgen["function_prefix"]+"-m10240","version":"9",
                    "package_sha256":newgen["worker_package_sha256"]}
        index={"schema_version":1,"generation":newgen,"functions":[
            {"memory_mb":10240,**deployment,"source_freeze_sha256":newgen["source_freeze_sha256"],
             "build_manifest_sha256":newgen["build_manifest_sha256"],
             "telemetry_layer_sha256":newgen["telemetry_layer_sha256"]}]}
        cell=sorted(c["scope"]["baseline_current_campaign_dispatches"])[0]
        prior={"function_name":"prior-f9-m10240","version":"4","package_sha256":"e"*64}
        attempt="unreviewed-f9"
        rows=[{"record_type":"DISPATCH","block":"readiness","cell_id":cell,
               "attempt_id":attempt,"deployment_identity":prior},
              {"record_type":"OUTCOME","block":"readiness","cell_id":cell,"attempt_id":attempt}]
        with self.assertRaisesRegex(PolicyError,"HISTORICAL_POSTBASELINE_REQUIRES_CONTROLLER_TRANSITION"):
            validate_epoch(c,a,b,b+jsonl(rows),oldgen,oldbuild,_oldindex,_olddeploy,budget,
                           reviewed_historical_postbaseline={attempt:prior})
        with self.assertRaisesRegex(PolicyError,"NEW_DISPATCH_GENERATION_MISMATCH"):
            validate_epoch(c,a,b,b+jsonl(rows),newgen,newbuild,index,deployment,budget,
                           compatibility_transition=transition)
        with self.assertRaisesRegex(PolicyError,"HISTORICAL_RESTART_DEPLOYMENT_MISMATCH"):
            validate_epoch(c,a,b,b+jsonl(rows),newgen,newbuild,index,deployment,budget,
                           compatibility_transition=transition,
                           reviewed_historical_postbaseline={attempt:{**prior,"version":"5"}})
        with self.assertRaisesRegex(PolicyError,"HISTORICAL_RESTART_ID_NOT_IN_LEDGER"):
            validate_epoch(c,a,b,b,newgen,newbuild,index,deployment,budget,
                           compatibility_transition=transition,
                           reviewed_historical_postbaseline={"not-in-ledger":prior})

    def test_actual_pinned_baseline_and_settled_f9_suffix_are_distinct(self):
        root=HERE
        actual=(root/CONTRACT["baseline_ledger"]["path"]).read_bytes()
        ref=CONTRACT["baseline_ledger"]
        baseline=actual[:ref["bytes"]]
        suffix=actual[ref["bytes"]:]
        self.assertEqual(len(baseline),ref["bytes"])
        self.assertEqual(hashlib.sha256(baseline).hexdigest(),ref["sha256"])
        suffix_rows=[json.loads(line) for line in suffix.splitlines()]
        self.assertGreaterEqual(len(suffix_rows), 2)
        self.assertEqual([row.get("record_type") for row in suffix_rows[:2]],["DISPATCH","OUTCOME"])
        self.assertEqual(suffix_rows[0].get("attempt_id"),suffix_rows[1].get("attempt_id"))
        self.assertEqual(suffix_rows[0].get("deployment_identity",{}).get("package_sha256"),
                         CONTRACT["build_identity"]["worker_package_sha256"])
        c=copy.deepcopy(CONTRACT)
        generation=copy.deepcopy(c["generation"])
        deployment={"function_name":generation["function_prefix"]+"-m10240",
                    "version":"7","package_sha256":generation["worker_package_sha256"]}
        index={"schema_version":1,"generation":generation,"functions":[{"memory_mb":10240,**deployment,
               "source_freeze_sha256":generation["source_freeze_sha256"],
               "build_manifest_sha256":generation["build_manifest_sha256"],
               "telemetry_layer_sha256":generation["telemetry_layer_sha256"]}]}
        budget={"global_attempt_ceiling":15584,
                "effective_allocations":dict(c["scope"]["other_allocations_after"],readiness=231)}
        result=validate_epoch(c,APPROVAL,baseline,baseline,generation,c["build_identity"],index,deployment,budget)
        self.assertEqual(result["baseline_dispatches"],50)
        self.assertEqual(result["total_shared_charges"],151)

if __name__ == "__main__":
    unittest.main()
