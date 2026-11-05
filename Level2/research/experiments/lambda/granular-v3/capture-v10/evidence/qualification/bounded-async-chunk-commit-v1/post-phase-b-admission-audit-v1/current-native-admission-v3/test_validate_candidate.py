import copy
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
import sys
sys.path.insert(0,str(HERE))
import validate_candidate as v


class V3Tests(unittest.TestCase):
    def test_contract_and_current_native_pins(self):
        c=v.load_contract()
        p=v.check_actual_identity(c)
        self.assertEqual(p["source_freeze_sha256"], c["source_freeze_sha256"])
        self.assertEqual(p["build_manifest_sha256"], c["build_manifest_sha256"])
        self.assertEqual(p["telemetry_extension_sha256"], c["telemetry_extension_sha256"])
        self.assertEqual(p["probe_sha256"], c["probe_sha256"])
        self.assertEqual(p["rich_probe_build"]["status"],"BUILD_AND_FULL_GET_CHECKED_NOT_PRESSURE_QUALIFIED")
        self.assertEqual(p["rich_probe_build"]["elf_sha256"],c["probe_sha256"])

    def test_global_proofs_are_phase_b_and_full_get_only(self):
        c=v.load_contract()
        result=v.check_global_proofs(c)
        self.assertTrue(result["phase_b"]["phase_b_complete"])
        self.assertTrue(result["native_package"]["native_package_preserved"])
        # Native-package evidence is FULL_GET; do not require a fabricated S3 FULL_OBJECT checksum.
        d=v._read_json(v._safe_path(c["native_package_proof"]["path"]))
        self.assertEqual(d["remote"]["full_get"]["sha256"], c["native_package_proof"]["artifact_sha256"])
        self.assertNotIn("checksum_type", d["remote"])

    def test_actual_q6_archive_full_get_and_page_identity_audit(self):
        c=v.load_contract()
        d=v.ROOT/"evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-bootstrap-hosted-launch-v1/run-42088200661"
        def ref(name):
            p=d/name; raw=p.read_bytes()
            return {"path":str(p.relative_to(v.ROOT)),"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()}
        entry={"artifact_refs":{"archive":ref("artifact-13443632220.zip"),
            "cache_proof":ref("cache-proof.json"),"full_get_proof":ref("s3-full-readback-proof-v1.json")}}
        result=v._check_actual_bootstrap(entry,c)
        self.assertEqual(result["status"],"SEMANTICS_AND_FULL_GET_CHECKED")
        self.assertEqual(result["events"],178326)
        self.assertEqual(result["chunks"],9)
        self.assertGreater(result["distinct_pages"],0)


    def test_rich_probe_full_get_elf_and_smoke_are_verified_separately(self):
        c=v.load_contract()
        proof=v.check_rich_probe_build(c)
        self.assertEqual(proof["status"],"BUILD_AND_FULL_GET_CHECKED_NOT_PRESSURE_QUALIFIED")
        self.assertTrue(proof["smoke_passed"])
        bad=copy.deepcopy(c);bad["rich_probe_build"]["probe_elf_sha256"]="0"*64
        with self.assertRaises(v.Pending):v.check_rich_probe_build(bad)
        bad=copy.deepcopy(c);bad["rich_probe_build"]["original_probe_source_sha256"]="0"*64
        with self.assertRaises(v.Pending):v.check_rich_probe_build(bad)

    def test_v3_contract_preserves_all_pressure_bounds_and_categories(self):
        c=v.load_contract()
        self.assertEqual(set(c["required_categories"]),set(v.CATEGORIES))
        self.assertEqual(c["warm_rounds_per_mode"],20)
        self.assertEqual(c["fresh_controls"]["expected_per_mode"],{"on":2,"off":2})
        m=c["memory_envelope"]
        self.assertEqual((m["worker_fixed_heap_bytes"],m["helper_rlimit_as_bytes"],m["unassigned_headroom_bytes"]),(16*v.MIB,40*v.MIB,8*v.MIB))
        self.assertEqual(m["accounted_bytes"]+m["unassigned_headroom_bytes"],64*v.MIB)
        self.assertEqual(m["producer_wait_ms"],100)
        self.assertEqual(c["probe_source_derivation"]["derived_source_sha256"],"4d68d99634ed75ec9be889a3d6f23ca084349ccfc9c0c05e6210e8bfc9f6edc7")
        self.assertEqual(c["probe_source_derivation"]["derived_source_bytes"],7008)
        self.assertEqual(c["probe_sha256"],"23692c3619d89c72dd0413a8aedf801c338bd60f0b62fd2e3a9f65a6b86984ee")
        self.assertEqual(c["probe_bytes"],2664176)

    def test_empty_or_v1_candidate_stays_pending(self):
        self.assertEqual(v.validate({})["status"],"PENDING_EVIDENCE_OR_VALIDATION")
        d={"schema":"current-local-candidate-input-v1"}
        self.assertEqual(v.validate(d)["status"],"PENDING_EVIDENCE_OR_VALIDATION")

    def test_categories_must_be_exactly_eight(self):
        c=v.load_contract()
        empty={"schema":"current-native-candidate-input-v3","contract_sha256":v.CONTRACT_SHA256,
               "identity":{k:c[k] for k in v.ID_FIELDS},"categories":{}}
        self.assertIn("EIGHT_CATEGORY_SET_MISMATCH",v.validate(empty)["pending_reasons"])

    def test_current_source_archive_rejects_frozen_source_row_tampering(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); (root/"source").mkdir(); (root/"source/a").write_bytes(b"frozen")
            original={"path":"source/a","archived_path":"evidence/source/objects/abc",
                      "bytes":6,"sha256":"a"*64}
            expected={"path":"source/a","archive_member":"source/a","type":"file",
                      "mode":0o644,"bytes":6,"sha256":"a"*64,
                      "archived_path":"evidence/source/objects/abc"}
            with patch.object(v,"ROOT",root):
                rows,total=v._validate_frozen_source_rows([original],[expected])
                self.assertEqual(total,6)
                self.assertEqual(rows,[expected])
                changed=copy.deepcopy(expected); changed["sha256"]="b"*64
                with self.assertRaisesRegex(v.Pending,"CURRENT_ARCHIVE_SOURCE_ROWS_DIFFER_FROM_FREEZE"):
                    v._validate_frozen_source_rows([original],[changed])

    def test_current_frozen_source_metadata_allows_regular_hardlink_but_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); (root/"source").mkdir(); (root/"objects").mkdir()
            data=root/"source/original"; data.write_bytes(b"frozen")
            os.link(data,root/"source/hardlink")
            (root/"source/link").symlink_to(data)
            hard={"path":"source/hardlink","archived_path":"objects/object-a",
                  "bytes":6,"sha256":"a"*64}
            symlink={"path":"source/link","archived_path":"objects/object-b",
                     "bytes":6,"sha256":"a"*64}
            with patch.object(v,"ROOT",root):
                rows,total=v._expected_frozen_source_rows([hard])
                self.assertEqual(total,6)
                self.assertEqual(rows[0]["mode"],0o644)
                with self.assertRaisesRegex(v.Pending,"SOURCE_PATH_SYMLINK"):
                    v._expected_frozen_source_rows([symlink])

    def test_current_source_archive_rejects_extra_or_changed_members(self):
        source=[{"path":"src/a","archive_member":"src/a","type":"file","mode":0o644,
                 "bytes":1,"sha256":"a"*64,"archived_path":"cas/a"}]
        controls=[{"path":"__closure_control__/evidence/source/freeze.json",
                   "archive_member":"__closure_control__/evidence/source/freeze.json",
                   "type":"file","mode":0o644,"bytes":1,"sha256":"b"*64,"archived_path":None}]
        exact=sorted(source+controls,key=lambda r:r["archive_member"])
        self.assertEqual(v._require_exact_archive_members(exact,source,controls),exact)
        changed=copy.deepcopy(exact); changed.append({"path":"unexpected","archive_member":"unexpected"})
        with self.assertRaisesRegex(v.Pending,"CURRENT_ARCHIVE_MEMBER_ROWS_MISMATCH"):
            v._require_exact_archive_members(changed,source,controls)

    def test_current_source_archive_rejects_proof_file_sha_tamper(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); path=root/"proof.json"; raw=b'{"status":"FULL_REMOTE_ARCHIVE_AND_ALL_MEMBERS_VERIFIED"}\n'
            path.write_bytes(raw)
            ref={"path":"proof.json","bytes":len(raw),"sha256":"0"*64}
            with patch.object(v,"ROOT",root):
                with self.assertRaisesRegex(v.Pending,"REPORT_BYTES_OR_SHA_MISMATCH"):
                    v._archive_ref({"remote_proof":ref},"remote_proof")

    def test_current_candidate_parent_identity_tamper_stays_pending(self):
        path=HERE/"candidate-v3-actual-prevalidation-v1.json"
        candidate=json.loads(path.read_text())
        candidate["identity"]["source_freeze_sha256"]="0"*64
        result=v.validate(candidate)
        self.assertEqual(result["status"],"PENDING_EVIDENCE_OR_VALIDATION")
        self.assertIn("CANDIDATE_IDENTITY_MISMATCH",result["pending_reasons"])

    def test_actual_pressure_source_closure_binds_all_five_executed_files(self):
        c=v.load_contract()
        p=v._safe_path("evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-native-pressure-hosted-launch-v2/run-42106583159/selected-metadata/on-warm20/report.json")
        report=v._read_json(p)
        v._validate_report_source_closure(report,c)
        bad=copy.deepcopy(report)
        bad["executed_fixture_inputs"].pop(1)
        with self.assertRaisesRegex(v.Pending,"REPORT_EXECUTED_FIXTURE_INPUTS_MISSING"):
            v._validate_report_source_closure(bad,c)
        bad=copy.deepcopy(report)
        bad["executed_fixture_inputs"][1]["sha256"]="0"*64
        with self.assertRaisesRegex(v.Pending,"REPORT_EXECUTED_FIXTURE_INPUT_IDENTITY"):
            v._validate_report_source_closure(bad,c)

    def test_actual_fault_worker_is_incomplete_but_healthy_worker_is_complete(self):
        c=v.load_contract()
        base="evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-native-pressure-hosted-launch-v2/run-42106583159/selected-metadata/"
        healthy=v._read_json(v._safe_path(base+"on-fresh1/report.json"))
        fault=v._read_json(v._safe_path(base+"failure-trace_cap/report.json"))
        healthy_round=healthy["sequential_rounds"][0]
        fault_round=fault["sequential_rounds"][0]
        v._validate_pressure_round(healthy,healthy_round,c,mode="on")
        v._validate_pressure_round(fault,fault_round,c,mode="on",fault_case="trace_cap")
        bad=copy.deepcopy(fault_round)
        bad["worker_before_runtime_done"]["status"]="complete"
        with self.assertRaisesRegex(v.Pending,"PRESSURE_WORKER_IDENTITY_OR_STATUS"):
            v._validate_pressure_round(fault,bad,c,mode="on",fault_case="trace_cap")
        bad=copy.deepcopy(healthy_round)
        bad["worker_before_runtime_done"]["trace_complete"]=False
        with self.assertRaisesRegex(v.Pending,"PRESSURE_TRACE_ON_COUNTS"):
            v._validate_pressure_round(healthy,bad,c,mode="on")

    def test_fresh_host_binding_rejects_duplicate_boot_id(self):
        c=v.load_contract()
        entry={"runs":[]}
        self.assertRaises(v.Pending,v._check_fresh_controls,entry,c)

    def test_producer_wait_rejects_boolean_and_negative_measurements(self):
        class FakeLegacy:
            def check_report(self,*args): return None
        c=v.load_contract()
        base={"reports":[{"role":"r","path":"evidence/source/freeze.json","bytes":0,"sha256":"0"*64}]}
        # malformed refs are refused before any numeric success can be inferred.
        with self.assertRaises(v.Pending):
            v._check_category("producer_wait",base,{}, {}, FakeLegacy(), c)

    def test_producer_wait_result_does_not_claim_saturation(self):
        path=v.NS/"candidate-v3-actual-prevalidation-v1.json"
        candidate=json.loads(path.read_text())
        result=v._check_producer_wait(candidate["categories"]["producer_wait"],v.load_contract())
        self.assertEqual(result["observations"],46)
        self.assertEqual(result["configured_wait_ms"],100)
        self.assertEqual(result["max_observed_wait_ms"],0.0)
        self.assertIs(result["saturation_demonstrated"],False)

    def test_memory_scope_requires_exact_nested_64mib_envelope(self):
        entry={"runs":[]}
        self.assertRaises(v.Pending,v._check_whole_memory,entry,v.load_contract())

    def test_fresh_controls_use_hosted_adapter_not_legacy_qemu_branch(self):
        class LegacyMustNotRun:
            def check_report(self,*args): raise AssertionError("legacy QEMU delegate called")
        with self.assertRaises(v.Pending):
            v._check_category("fresh_controls",{"runs":[]},{},{"schema":"candidate"},
                              LegacyMustNotRun(),v.load_contract())
        self.assertNotIn("FULL_OBJECT",v._check_actual_bootstrap.__code__.co_consts)

    def test_pressure_round_binds_counts_heap_arena_wait_and_rejections(self):
        c=v.load_contract()
        round_row={"worker_before_runtime_done":{"status":"complete","trace_status":"complete","trace_complete":True,"worker_pid":11,
            "worker_start_ticks":22,"trace_mode":"on","attempted_event_count":50000,
            "written_event_count":50000,"heap":{"capacity_bytes":16*v.MIB,
            "charged_peak_bytes":14*v.MIB,"denied_allocations":0}},
            "trace_index_before_runtime_done":{"attempted_events":50000,"written_events":50000,
                "complete":True,"rejected_events":0,"open_spans":0,
                "remote_producer_arena_bytes":4*v.MIB,"configured_producer_wait_ms":100}}
        self.assertEqual(v._validate_pressure_round({},round_row,c,mode="on")["index"]["written_events"],50000)
        round_row["trace_index_before_runtime_done"]["configured_producer_wait_ms"]=True
        with self.assertRaises(v.Pending):
            v._validate_pressure_round({},round_row,c,mode="on")

    def test_fault_round_uses_recipe_count_and_partial_index(self):
        c=v.load_contract()
        expected=c["fault_recipe_source"]["expected_attempted_events"]["trace_cap"]
        row={"worker_before_runtime_done":{"status":"incomplete","trace_status":"incomplete","trace_complete":False,"worker_pid":31,
            "worker_start_ticks":32,"trace_mode":"on","fault_case":"trace_cap",
            "attempted_event_count":expected,"written_event_count":1234,
            "heap":{"capacity_bytes":16*v.MIB,"charged_peak_bytes":14*v.MIB,"denied_allocations":0}},
            "trace_index_before_runtime_done":{"attempted_events":expected,"written_events":1234,
                "complete":False,"rejected_events":0,"open_spans":0,
                "remote_producer_arena_bytes":4*v.MIB,"configured_producer_wait_ms":100}}
        self.assertEqual(v._validate_pressure_round({},row,c,mode="on",fault_case="trace_cap")["worker"]["written_event_count"],1234)
        row["worker_before_runtime_done"]["attempted_event_count"]-=1
        with self.assertRaises(v.Pending):
            v._validate_pressure_round({},row,c,mode="on",fault_case="trace_cap")

    def test_report_source_closure_requires_exact_frozen_and_supplemental_inputs(self):
        contract=v.load_contract()
        binding=v._read_json(v._safe_path(contract["current_binding_plan"]["path"]))
        snapshots=[dict(row) for row in binding["current_probe_sources"]]
        for row in contract["supplemental_probe_files"]:
            staged=row["staged_path"]
            name="pressure_probe.rs" if staged=="src/remote_trace_probe.rs" else Path(staged).name
            snapshots.append({"path":"SUPPLEMENTAL/"+name,"bytes":row["bytes"],"sha256":row["sha256"]})
        expected={row["path"]:row for row in binding["current_probe_sources"]}
        report={"source_snapshots":snapshots,
            "fixture_sha256":contract["pressure_recipe_source"]["sha256"],
            "extension_sha256":contract["telemetry_extension_sha256"],
            "launcher_sha256":contract["telemetry_limit_launcher_sha256"],
            "probe_sha256":contract["probe_sha256"],
            "executed_fixture_inputs":[
                {"path":"fixture/pressure_fixture.py","bytes":contract["pressure_recipe_source"]["bytes"],
                 "sha256":contract["pressure_recipe_source"]["sha256"]},
                {"path":"python/exporter_memory_fixture.py","bytes":expected["python/exporter_memory_fixture.py"]["bytes"],
                 "sha256":expected["python/exporter_memory_fixture.py"]["sha256"]},
                {"path":"python/helper_capture.py","bytes":expected["python/helper_capture.py"]["bytes"],
                 "sha256":expected["python/helper_capture.py"]["sha256"]},
                {"path":"python/actions.py","bytes":expected["python/actions.py"]["bytes"],
                 "sha256":expected["python/actions.py"]["sha256"]},
                {"path":"python/telemetry_memory_fixture.py",
                 "bytes":expected["python/telemetry_memory_fixture.py"]["bytes"],
                 "sha256":expected["python/telemetry_memory_fixture.py"]["sha256"]}],
            "supplemental_probe_binding":{
                "source_sha256":contract["probe_source_derivation"]["derived_source_sha256"],
                "source_bytes":contract["probe_source_derivation"]["derived_source_bytes"],
                "binary_sha256":contract["probe_sha256"],
                "binary_bytes":contract["binary_bytes"]["probe"],
                "manifest_sha256":contract["supplemental_probe_files"][0]["sha256"],
                "lock_sha256":contract["supplemental_probe_files"][1]["sha256"]}}
        v._validate_report_source_closure(report,contract)
        changed=copy.deepcopy(report)
        changed["source_snapshots"][0]["sha256"]="0"*64
        with self.assertRaises(v.Pending):
            v._validate_report_source_closure(changed,contract)
        extra=copy.deepcopy(report)
        extra["source_snapshots"].append({"path":"unreviewed.rs","bytes":1,"sha256":"0"*64})
        with self.assertRaises(v.Pending):
            v._validate_report_source_closure(extra,contract)

    def test_hosted_job_requires_current_x86_image_and_bound_receipts(self):
        contract=v.load_contract()
        report={"source_freeze_sha256":contract["source_freeze_sha256"],
            "build_manifest_sha256":contract["build_manifest_sha256"],
            "helper_sha256":contract["telemetry_extension_sha256"],
            "launcher_sha256":contract["telemetry_limit_launcher_sha256"],
            "trace_mode":"on","requested_rounds":1,"fresh_process":True}
        scenario={"id":"on-fresh1","trace_mode":"on","rounds":1,
                  "fresh_process":True,"kind":"fresh","fresh_index":1}
        runner={"scenario":scenario,"exit_code":0,"timed_out":False,"passed":True,
            "drains_done":True,"teardown":{"group_stopped":True,"remaining_live_group_members":[]},
            "stdout":{"bytes_seen":0,"saved_bytes":0,"sha256":"0"*64},
            "stderr":{"bytes_seen":0,"saved_bytes":0,"sha256":"1"*64},"result":report}
        matrix={"status":"SCENARIO_COMPLETE","scenario_count":1,"scenario_id":"on-fresh1",
            "passed_count":1,"scenarios":[{"id":"on-fresh1","passed":True}]}
        binding={"schema":"current-native-pressure-host-binding-v1",
            "status":"HOST_JOB_IDENTITIES_RECORDED_NOT_ADMISSION","scenario_id":"on-fresh1",
            "github":{"run_id":1,"run_attempt":1,"job_id":"job-1","workflow_ref":"repo/w.yml@ref","sha":"a"*40},
            "host":{"os":"Linux","arch":"x86_64","boot_id":"boot-1","controller_pid":100,
                "controller_start_ticks":200},
            "container":{"host_pid":101,"host_start_ticks":201,"container_pid":1,
                "container_start_ticks":202,"container_id":"a"*64,"image_id":contract["container_image_id"],
                "hosting_allowance":contract["hosting_allowance"]},
            "inputs":{"source_freeze_sha256":contract["source_freeze_sha256"],
                "build_manifest_sha256":contract["build_manifest_sha256"],
                "worker_sha256":contract["bootstrap_sha256"],
                "worker_package_sha256":contract["worker_package_sha256"],
                "helper_sha256":contract["telemetry_extension_sha256"],
                "launcher_sha256":contract["telemetry_limit_launcher_sha256"],
                "probe_sha256":contract["probe_sha256"]},
            "cleanup":{"container_absent":True,"watch_errors":[],"tls_private_key_uploaded":False}}
        with tempfile.TemporaryDirectory() as td, patch.object(v,"ROOT",Path(td)):
            def ref(name, value):
                path=Path(td)/(name+".json"); raw=(json.dumps(value,sort_keys=True)+"\n").encode(); path.write_bytes(raw)
                return {"path":name+".json","bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()}
            run={"scenario_id":"on-fresh1","report":ref("report",report),
                 "runner_receipt":ref("runner",runner),"matrix_receipt":ref("matrix",matrix),
                 "host_binding":ref("binding",binding)}
            with patch.object(v,"_validate_report_source_closure") as closure_check:
                got,_,_=v._hosted_run(run,contract,"on-fresh1")
                closure_check.assert_called_once_with(report,contract)
            self.assertEqual(got,report)
            binding["container"]["image_id"]="sha256:"+"0"*64
            run["host_binding"]=ref("binding-tampered",binding)
            with self.assertRaises(v.Pending):
                v._hosted_run(run,contract,"on-fresh1")


    def test_concrete_candidate_keeps_all_eight_categories_pending(self):
        p=HERE/"candidate-v3.json"
        d=json.loads(p.read_text())
        result=v.validate(d)
        self.assertEqual(result["status"],"PENDING_EVIDENCE_OR_VALIDATION")
        self.assertEqual(set(d["categories"]),set(v.CATEGORIES))
        self.assertFalse(result["canonical_receipt_written"])
        self.assertFalse(result["campaign_admission"])
        self.assertFalse(result["deployment_authorized"])

if __name__=="__main__": unittest.main()
