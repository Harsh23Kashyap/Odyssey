import copy
import hashlib
import json
import unittest
import tempfile
from pathlib import Path
from readiness_budget_epoch_policy import (PolicyError, validate_compatibility, validate_epoch,
                                             create_validated_ledger_state, refresh_validated_ledger_state, CONTROLLER_PATHS)

HERE = Path(__file__).resolve().parents[1]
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
        self.assertEqual(len(CONTROLLER_PATHS), 30)
        self.assertIn("python/readiness_cell_cap_extension.py", CONTROLLER_PATHS)
        self.assertIn("python/hosted_native_adoption/hosted_native_adoption_candidate.py", CONTROLLER_PATHS)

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


# SOURCE17_BUDGET_POLICY_REGRESSIONS
import importlib.util
import os
import subprocess
import sys
import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BUDGET17_HERE = Path(__file__).resolve().parent
BUDGET17_STAGE = BUDGET17_HERE.parent
BUDGET17_ROOT = next(p for p in BUDGET17_HERE.parents if (p / "evidence/source/freeze.json").is_file())
sys.path.insert(0, str(BUDGET17_ROOT / "python"))
BUDGET17_SPEC = importlib.util.spec_from_file_location("source17_budget_policy", BUDGET17_STAGE / "python/budget_policy.py")
budget17 = importlib.util.module_from_spec(BUDGET17_SPEC)
BUDGET17_SPEC.loader.exec_module(budget17)


def campaigns_with_local_count(local_count):
    rows = []
    history_roots = list(budget17.HISTORICAL_ROOTS)
    for index, rel in enumerate(history_roots):
        rows.append({
            "root": str((BUDGET17_ROOT / rel).resolve()),
            "campaign_id": "historical-fixture",
            "dispatches_by_block": {"readiness": 60 if index == 0 else 0},
        })
    rows.append({
        "root": str((BUDGET17_ROOT / "../capture-v9").resolve()),
        "campaign_id": budget17.CONTINUATION_CAMPAIGN,
        "dispatches_by_block": {"readiness": 41},
    })
    rows.append({
        "root": str(BUDGET17_ROOT),
        "campaign_id": budget17.CONTINUATION_R10_CAMPAIGN,
        "dispatches_by_block": {"readiness": local_count},
    })
    return rows


def run_counted(local_count):
    config = json.loads((BUDGET17_ROOT / "config/campaign.json").read_bytes())
    with patch.object(budget17, "validate_phase_continuation"):
        return budget17.validate_phase_continuation_r10(BUDGET17_ROOT, config, campaigns_with_local_count(local_count))


def run_offline(local_count):
    config = json.loads((BUDGET17_ROOT / "config/campaign.json").read_bytes())
    current_ledger = BUDGET17_ROOT / "evidence/raw/readiness.jsonl"
    r9_ledger = (BUDGET17_ROOT / "../capture-v9/evidence/raw/readiness.jsonl").resolve()

    def count(path):
        path = Path(path).resolve()
        if path == r9_ledger:
            return 41
        if path == current_ledger.resolve():
            return local_count
        raise AssertionError(f"unexpected ledger path: {path}")

    with patch.object(budget17, "_readiness_count", side_effect=count), patch.object(budget17, "validate_phase_continuation"):
        return budget17.validate_phase_continuation_r10(BUDGET17_ROOT, config, None)


class Source17BudgetPolicyTests(unittest.TestCase):
    def test_exact_frozen_epoch_raises_only_local_and_shared_readiness_limits(self):
        local, shared, refs = budget17._r10_effective_readiness_limits(BUDGET17_ROOT)
        self.assertEqual((local, shared), (130, 231))
        self.assertEqual(refs["contract_path"], "python/readiness_budget_epoch_contract.json")
        self.assertEqual(refs["approval_path"], "python/readiness_budget_epoch_approval.json")

    def test_both_validation_paths_accept_81_and_130_and_reject_131(self):
        for validator in (run_counted, run_offline):
            for count, expected_shared in ((81, 182), (130, 231)):
                with self.subTest(validator=validator.__name__, count=count):
                    result = validator(count)
                    self.assertEqual(101 + count, expected_shared)
                    self.assertEqual(result["effective_current_campaign_local_ceiling"], 130)
                    self.assertEqual(result["new_shared_readiness_ceiling"], 231)
            with self.subTest(validator=validator.__name__, count=131):
                with self.assertRaisesRegex(ValueError, "R10_LOCAL_REMAINING_LIMIT_EXCEEDED|R10_SHARED_READINESS_AMENDMENT_EXCEEDED"):
                    validator(131)

    def test_epoch_inputs_must_be_both_absent_or_exact_and_valid(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.assertEqual(budget17._r10_effective_readiness_limits(root)[:2], (80, 181))
            (root / "python").mkdir()
            contract = BUDGET17_ROOT / "python/readiness_budget_epoch_contract.json"
            approval = BUDGET17_ROOT / "python/readiness_budget_epoch_approval.json"
            shutil.copyfile(contract, root / "python/readiness_budget_epoch_contract.json")
            with self.assertRaisesRegex(ValueError, "CONTRACT_APPROVAL_PAIR_INCOMPLETE"):
                budget17._r10_effective_readiness_limits(root)
            shutil.copyfile(approval, root / "python/readiness_budget_epoch_approval.json")
            self.assertEqual(budget17._r10_effective_readiness_limits(root)[:2], (130, 231))
            (root / "python/readiness_budget_epoch_approval.json").write_bytes(b'{"owner_approved":true}\n')
            with self.assertRaisesRegex(ValueError, "CONTRACT_OR_APPROVAL_INVALID"):
                budget17._r10_effective_readiness_limits(root)

    def test_approved_epoch_preserves_global_cap_other_allocations_and_no_refunds(self):
        contract = json.loads((BUDGET17_ROOT / "python/readiness_budget_epoch_contract.json").read_bytes())
        scope = contract["scope"]
        self.assertEqual(scope["global_attempt_ceiling_before"], 15584)
        self.assertEqual(scope["global_attempt_ceiling_after"], 15584)
        self.assertEqual(scope["other_allocations_before"], scope["other_allocations_after"])
        self.assertIs(scope["dispatch_refunds"], False)
        result = run_counted(130)
        self.assertEqual(result["historical_readiness_dispatches"], 101)
        self.assertEqual(result["new_shared_readiness_ceiling"], 231)
        self.assertEqual(result["maximum_new_campaign_readiness_dispatches"], 80)

    def test_real_controller_guard_rejects_prospective_dispatch_131(self):
        from readiness_budget_epoch_admission import ensure_prospective_allowance

        contract = json.loads((BUDGET17_ROOT / "python/readiness_budget_epoch_contract.json").read_bytes())
        scope = contract["scope"]
        cell = "Q1-sf1-m10240-n1"
        observed = dict(scope["baseline_current_campaign_dispatches"])
        with self.assertRaisesRegex(RuntimeError, "READINESS_EPOCH_PROSPECTIVE_SHARED_CAP_REACHED"):
            ensure_prospective_allowance(scope, cell, observed, new_dispatches=80)
        # The cell exception remains exactly baseline + 2; the shared overlay
        # cannot let its first constrained cell advance from 7 to 8.
        q3 = "Q3-sf2-m10240-n1"
        observed[q3] = 7
        with self.assertRaisesRegex(RuntimeError, "READINESS_EPOCH_PROSPECTIVE_CELL_CAP_REACHED"):
            ensure_prospective_allowance(scope, q3, observed, new_dispatches=79)

    def test_isolated_real_controller_summary_and_combined_guards(self):
        child = r'''import importlib.util,json,sys,tempfile
from pathlib import Path
candidate=Path(sys.argv[1]); root=Path(sys.argv[2]).resolve()
sys.path.insert(0,str(root/"python"))
spec=importlib.util.spec_from_file_location("budget_policy",candidate)
policy=importlib.util.module_from_spec(spec);sys.modules["budget_policy"]=policy;spec.loader.exec_module(policy)
import controller
from campaign import configuration
config=configuration(root)
original_ledger_path=controller.ledger_path
original_dispatch_count=controller._dispatch_count
original_session_count=controller._auditor_session_dispatch_count
with tempfile.TemporaryDirectory() as temp:
    def no_reserve_path(directory,block):
        return Path(temp)/"reserve-not-read.jsonl" if block=="reserve" else original_ledger_path(directory,block)
    controller.ledger_path=no_reserve_path
    current_ledger=original_ledger_path(root,"readiness").resolve()
    if not current_ledger.is_file():
        raise AssertionError("CURRENT_READINESS_LEDGER_MISSING")
    observed={}
    results={}
    def raw_readiness_dispatch_count(campaign_root):
        ledger=Path(campaign_root)/"evidence/raw/readiness.jsonl"
        if not ledger.exists():
            return 0
        count=0
        with ledger.open("rb") as stream:
            for line in stream:
                if not line.strip():
                    continue
                row=json.loads(line)
                if row.get("record_type")=="DISPATCH" and row.get("block")=="readiness":
                    count+=1
        return count
    expected_local=raw_readiness_dispatch_count(root)
    historical_roots=[root/rel for rel in policy.HISTORICAL_ROOTS]
    historical_roots.append(root/"../capture-v9")
    expected_historical=sum(raw_readiness_dispatch_count(path) for path in historical_roots)
    expected_shared=expected_local+expected_historical
    real_summary=controller.shared_budget_summary(root,config)
    real_current=next(row for row in real_summary["campaigns"] if Path(row["root"]).resolve()==root)
    if (real_current["dispatches_by_block"]["readiness"]!=expected_local
            or real_summary["blocks"]["readiness"]["dispatches"]!=expected_shared
            or real_summary["blocks"]["readiness"]["allocation"]!=231):
        raise AssertionError("ACTUAL_CURRENT_READINESS_CENSUS_MISMATCH")
    real_auditor=controller.assert_combined_dispatch_budget(root,config)
    if real_auditor["total_dispatches"]>=real_auditor["attempt_ceiling"]:
        raise AssertionError("ACTUAL_AUDITOR_SETTLEMENT_NOT_WITHIN_GLOBAL_BUDGET")
    results["actual"]={"current_local":real_current["dispatches_by_block"]["readiness"],
        "shared_readiness":real_summary["blocks"]["readiness"]["dispatches"],
        "raw_current_local":expected_local,"raw_historical_total":expected_historical,
        "allocation":real_summary["blocks"]["readiness"]["allocation"],
        "auditor_allowed":True,"global_remaining":real_auditor["remaining_global"]}
    for local_count in (81,130):
        def counted(path, target=local_count):
            return target if Path(path).resolve()==current_ledger else original_dispatch_count(path)
        controller._dispatch_count=counted
        summary=controller.shared_budget_summary(root,config)
        current=next(row for row in summary["campaigns"] if Path(row["root"]).resolve()==root)
        readiness=summary["blocks"]["readiness"]
        expected_shared=101+local_count
        if (current["dispatches_by_block"]["readiness"]!=local_count
                or readiness["dispatches"]!=expected_shared
                or readiness["allocation"]!=231):
            raise AssertionError("COMBINED_READINESS_SUMMARY_MISMATCH")
        combined=controller.assert_combined_dispatch_budget(root,config)
        if combined["total_dispatches"]>=combined["attempt_ceiling"]:
            raise AssertionError("AUDITOR_NOT_WITHIN_GLOBAL_BUDGET")
        if local_count==81:
            controller.assert_dispatch_budget(root,config,"readiness")
        else:
            try: controller.assert_dispatch_budget(root,config,"readiness")
            except RuntimeError as exc:
                if str(exc)!="SHARED_BLOCK_ATTEMPT_CAP_REACHED:readiness": raise
            else: raise AssertionError("QUERY_ALLOWED_AT_SHARED_231")
        results[str(local_count)]={"readiness_dispatches":readiness["dispatches"],
            "readiness_allocation":readiness["allocation"],"auditor_allowed":True,
            "query_allowed":local_count==81,"combined_total":summary["total_dispatches"]}
    def overlocal(path):
        return 131 if Path(path).resolve()==current_ledger else original_dispatch_count(path)
    controller._dispatch_count=overlocal
    try: controller.assert_combined_dispatch_budget(root,config)
    except ValueError as exc:
        if str(exc)!="R10_LOCAL_REMAINING_LIMIT_EXCEEDED": raise
    else: raise AssertionError("LOCAL_131_NOT_REJECTED")
    # Drive the real global check to its boundary by substituting only the
    # analysis-session count; no ledger is written or reserve path read.
    controller._dispatch_count=lambda path: 81 if Path(path).resolve()==current_ledger else original_dispatch_count(path)
    base=controller.shared_budget_summary(root,config)
    controller._auditor_session_dispatch_count=lambda _path: base["attempt_ceiling"]-base["query_dispatches"]
    for guard in (controller.assert_dispatch_budget,controller.assert_combined_dispatch_budget):
        try:
            guard(root,config,"readiness") if guard is controller.assert_dispatch_budget else guard(root,config)
        except RuntimeError as exc:
            if str(exc)!="GLOBAL_ATTEMPT_CAP_REACHED": raise
        else: raise AssertionError("GLOBAL_CEILING_NOT_ENFORCED")
    results["global"]={"attempt_ceiling":base["attempt_ceiling"],"query_dispatches":base["query_dispatches"],
        "session_count_synthetic_to_boundary":True,"query_rejected":True,"auditor_rejected":True}
print(json.dumps(results,sort_keys=True))
'''
        result = subprocess.run(
            [sys.executable, "-B", "-c", child, str(BUDGET17_STAGE / "python/budget_policy.py"), str(BUDGET17_ROOT)],
            check=False, capture_output=True, text=True, timeout=90,
            env={**__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONOPTIMIZE": "0"},
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr or result.stdout)
        observed = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(observed["81"]["readiness_dispatches"], 182)
        self.assertEqual(observed["81"]["readiness_allocation"], 231)
        self.assertTrue(observed["81"]["auditor_allowed"] and observed["81"]["query_allowed"])
        self.assertEqual(observed["130"]["readiness_dispatches"], 231)
        self.assertTrue(observed["130"]["auditor_allowed"])
        self.assertFalse(observed["130"]["query_allowed"])
        self.assertEqual(observed["global"]["attempt_ceiling"], 15584)
        self.assertTrue(observed["global"]["query_rejected"] and observed["global"]["auditor_rejected"])
        self.assertEqual(observed["actual"]["current_local"], observed["actual"]["raw_current_local"])
        self.assertEqual(observed["actual"]["shared_readiness"],
                         observed["actual"]["raw_current_local"]+observed["actual"]["raw_historical_total"])
        self.assertEqual(observed["actual"]["raw_historical_total"], 101)
        self.assertEqual(observed["actual"]["allocation"], 231)
        self.assertTrue(observed["actual"]["auditor_allowed"])




# SOURCE17_CLOSE_RESERVE_REGRESSIONS
import ast
import copy
import os
import tempfile
import ast
import copy
import tempfile
import os
import unittest
from pathlib import Path

CLOSE17_HERE = Path(__file__).resolve().parent
CLOSE17_STAGE = CLOSE17_HERE.parent
CLOSE17_SOURCE = (CLOSE17_STAGE / "python/campaign.py").resolve().read_text()
CLOSE17_TREE = ast.parse(CLOSE17_SOURCE)
CLOSE17_DISPATCH = next(node for node in CLOSE17_TREE.body if isinstance(node, ast.FunctionDef) and node.name == "dispatch")
CLOSE17_CLOSE = next(node for node in CLOSE17_DISPATCH.body if isinstance(node, ast.If) and ast.unparse(node.test) == "command == 'close'")
CLOSE17_GATE_LOOP = next(node for node in CLOSE17_CLOSE.body if isinstance(node, ast.For) and ast.unparse(node.target) == "gate")
CLOSE17_PENDING_LOOP = next(node for node in CLOSE17_CLOSE.body if isinstance(node, ast.For) and ast.unparse(node.target) == "block")


def isolated_close_check17():
    args = ast.arguments(posonlyargs=[], args=[ast.arg(arg=name) for name in
        ("root", "config", "require_gate", "ledger_path", "read_records")],
        kwonlyargs=[], kw_defaults=[], defaults=[])
    fn = ast.FunctionDef(name="close_check", args=args,
        body=[copy.deepcopy(CLOSE17_GATE_LOOP), copy.deepcopy(CLOSE17_PENDING_LOOP)], decorator_list=[])
    module = ast.fix_missing_locations(ast.Module(body=[fn], type_ignores=[]))
    scope = {}
    exec(compile(module, "campaign_candidate_close_loop.py", "exec"), scope)
    return scope["close_check"]


class CloseReserveProtection17Tests(unittest.TestCase):
    def test_close_requires_current_platform_reserve_gate_before_settlement_loop(self):
        check = isolated_close_check17()
        with tempfile.TemporaryDirectory() as temp:
            calls = []
            reads = []
            def gate(_root, name):
                calls.append(name)
                return {"ledger_binding": {"block": "reserve", "terminal_full_block": True}}
            def reader(path):
                path = Path(path)
                if "sealed-reserve" in path.parts:
                    raise AssertionError("sealed reserve reader called")
                reads.append(str(path))
                return [{"record_type": "DISPATCH", "attempt_id": "a"},
                        {"record_type": "OUTCOME", "attempt_id": "a"}]
            check(Path(temp), {"blocks": {"readiness": {}, "reserve": {}}}, gate,
                lambda root, block: Path(root) / ("evidence/sealed-reserve" if block == "reserve" else "evidence/raw") / (block + ".jsonl"),
                reader)
            self.assertEqual(calls, ["report", "reserve", "platform-reserve", "platform-auxiliary"])
            self.assertEqual(len(reads), 1)
            self.assertTrue(reads[0].endswith("evidence/raw/readiness.jsonl"))

    def test_ordinary_pending_dispatch_still_prevents_close(self):
        check = isolated_close_check17()
        with tempfile.TemporaryDirectory() as temp:
            calls = []
            def gate(_root, name):
                calls.append(name)
                return {"ledger_binding": {"block": "reserve", "terminal_full_block": True}}
            with self.assertRaisesRegex(ValueError, "CANNOT_CLOSE_UNRESOLVED_ATTEMPTS"):
                check(Path(temp), {"blocks": {"readiness": {}, "reserve": {}}}, gate,
                    lambda root, block: Path(root) / ("evidence/sealed-reserve" if block == "reserve" else "evidence/raw") / (block + ".jsonl"),
                    lambda _path: [{"record_type": "DISPATCH", "attempt_id": "pending"}])
            self.assertEqual(calls, ["report", "reserve", "platform-reserve", "platform-auxiliary"])

    def test_missing_or_stale_platform_reserve_gate_fails_before_any_ledger_read(self):
        check = isolated_close_check17()
        for failure in ("missing", "stale", "nonterminal"):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as temp:
                calls = []
                def gate(_root, name):
                    calls.append(name)
                    if name == "platform-reserve":
                        raise RuntimeError("PLATFORM_RESERVE_GATE_" + failure.upper())
                    return {}
                def no_read(_path):
                    raise AssertionError("pending loop ran before platform reserve gate validation")
                with self.assertRaisesRegex(RuntimeError, "PLATFORM_RESERVE_GATE"):
                    check(Path(temp), {"blocks": {"readiness": {}, "reserve": {}}}, gate,
                        lambda root, block: Path(root) / ("evidence/sealed-reserve" if block == "reserve" else "evidence/raw") / (block + ".jsonl"),
                        no_read)
                self.assertEqual(calls[-1], "platform-reserve")




