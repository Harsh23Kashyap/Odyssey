import json, os, subprocess, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
NS = Path(__file__).resolve().parent
SCRIPT = NS / "validate_candidate.py"

class CandidateRouteTests(unittest.TestCase):
    def run_candidate(self, manifest):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run([sys.executable, "-B", str(SCRIPT), str(manifest.relative_to(ROOT))],
                              cwd=ROOT, env=env, text=True, capture_output=True)

    def test_presence_inventory_is_not_candidate_schema_or_pass(self):
        manifest = ROOT / "evidence/qualification/repaired-instrument-linux-admission-v1/next-gate-route-audit-v1.json"
        result = self.run_candidate(manifest)
        self.assertEqual(result.returncode, 2)
        body = json.loads(result.stdout)
        self.assertEqual(body["candidate_status"], "PENDING_EVIDENCE_OR_VALIDATION")
        self.assertFalse(body["canonical_receipt_written"])
        self.assertFalse(body["main_campaign_admitted"])

    def test_existing_off20_diagnostic_semantics_are_readable_but_not_admission(self):
        script = """import sys
sys.dont_write_bytecode=True
from pathlib import Path
p=Path('evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/validate_candidate.py')
ns={'__file__':str(p)}
exec(compile(p.read_text(), str(p), 'exec'), ns)
from pathlib import Path
r=Path('evidence/qualification/repaired-instrument-warm-protocol-v2/off-warm20-run001-output/scenario/off-warm20/capture/report.json')
import hashlib
b=r.read_bytes()
pins={'source_freeze_sha256':'0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039','build_manifest_sha256':'0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715'}
ns['check_report']('warm_trace_off',[{'path':str(r),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}],pins)
assert ns['read_json'](str(r))['qualification_state']=='DIAGNOSTIC_ONLY_NOT_QUALIFICATION'
"""
        p = subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
                           text=True, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_q6_assessment_alone_cannot_satisfy_current_build_identity(self):
        script = """import sys
sys.dont_write_bytecode=True
from pathlib import Path
p=Path('evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/validate_candidate.py')
ns={'__file__':str(p)}
exec(compile(p.read_text(), str(p), 'exec'), ns)
r=Path('evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-output/actual-assessment.json')
import hashlib
b=r.read_bytes()
pins={'source_freeze_sha256':'0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039','build_manifest_sha256':'0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715'}
try: ns['check_report']('actual_bootstrap_full_trace',[{'path':str(r),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}],pins)
except ns['Pending'] as e: assert 'current_q6_identity_map_missing_or_stale' in str(e)
else: raise AssertionError('Q6 assessment alone must remain pending')
"""
        p = subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
                           text=True, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr)

if __name__ == "__main__":
    unittest.main()

class ActualOutputsTests(unittest.TestCase):
    def test_four_terminal_fresh_controls_bind_distinct_vms_and_processes(self):
        script = """import sys,hashlib
sys.dont_write_bytecode=True
from pathlib import Path
p=Path('evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/validate_candidate.py')
ns={'__file__':str(p)}
exec(compile(p.read_text(), str(p), 'exec'), ns)
root=Path('.')
def binding(rel):
 b=(root/rel).read_bytes()
 return {'path':rel,'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
pins={'source_freeze_sha256':'0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039','build_manifest_sha256':'0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715'}
names=('on-fresh1','on-fresh2','off-fresh1','off-fresh2')
reports=[]; runs=[]
base='evidence/qualification/repaired-instrument-warm-protocol-v2/'
for name in names:
 report=base+name+'-run001-output/scenario/'+name+'/capture/report.json'
 work=base+name+'-run001-work/'
 reports.append(binding(report))
 runs.append({'report_path':report,
  'runner_receipt':binding(base+name+'-run001-output/scenario/'+name+'/runner-receipt.json'),
  'preparation_receipt':binding(work+'preparation-receipt.json'),
  'host_guard_receipt':binding(work+'host-guard-repaired-instrument-warm-protocol.json'),
  'private_qcow':binding(work+'private-child.qcow2'),
  'qmp_path_file':binding(work+'qmp-path.txt')})
ns['check_report']('fresh_controls',reports,pins,{'run_bindings':runs})
"""
        p = subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
                           text=True, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_failed_tracecap_prefix_run_is_not_eligible(self):
        script = """import sys,hashlib
sys.dont_write_bytecode=True
from pathlib import Path
p=Path('evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/validate_candidate.py')
ns={'__file__':str(p)}
exec(compile(p.read_text(), str(p), 'exec'), ns)
r=Path('evidence/qualification/repaired-instrument-warm-protocol-v2/failure-trace_cap-run001-output/scenario/failure-trace_cap/capture/report.json')
b=r.read_bytes(); pins={'source_freeze_sha256':'0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039','build_manifest_sha256':'0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715'}
try: ns['validate_fault_run']({'path':str(r),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()},{},pins)
except ns['Pending'] as e: assert 'intentional_fault_or_teardown_incomplete' in str(e)
else: raise AssertionError('prefix failure must not qualify as trace-cap teardown evidence')
"""
        p = subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
                           text=True, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr)


class PathSafetyTests(unittest.TestCase):
    def test_absolute_parent_traversal_and_reserved_components_refused(self):
        script = """import sys
sys.dont_write_bytecode=True
from pathlib import Path
p=Path('evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/validate_candidate.py')
ns={'__file__':str(p)}
exec(compile(p.read_text(),str(p),'exec'),ns)
for rel in ('/etc/hosts','../evidence/source/freeze.json','evidence/qualification/reserve/secret.json','evidence/sealed-reserve/file'):
 try: ns['safe_file'](rel)
 except ns['Pending']: pass
 else: raise AssertionError('unsafe path accepted: '+rel)
"""
        p = subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
                           text=True, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr)


    def test_symlink_and_hardlink_inputs_refused(self):
        script = """import sys,tempfile,os
sys.dont_write_bytecode=True
from pathlib import Path
p=Path('evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/validate_candidate.py')
ns={'__file__':str(p)}
exec(compile(p.read_text(),str(p),'exec'),ns)
with tempfile.TemporaryDirectory() as td:
 root=Path(td); ns['ROOT']=root
 (root/'real').mkdir(); (root/'real'/'body').write_text('x')
 (root/'alias').symlink_to(root/'real',target_is_directory=True)
 try: ns['safe_file']('alias/body')
 except ns['Pending']: pass
 else: raise AssertionError('symlink ancestor accepted')
 os.link(root/'real'/'body',root/'hard')
 try: ns['safe_file']('hard')
 except ns['Pending']: pass
 else: raise AssertionError('hardlinked input accepted')
"""
        p = subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
                           text=True, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_json_size_limit_refuses_before_parse(self):
        script = """import sys,tempfile
sys.dont_write_bytecode=True
from pathlib import Path
p=Path('evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/validate_candidate.py')
ns={'__file__':str(p)}
exec(compile(p.read_text(),str(p),'exec'),ns)
with tempfile.TemporaryDirectory() as td:
 root=Path(td); ns['ROOT']=root; ns['MAX_JSON_BYTES']=4
 (root/'too-large.json').write_text('12345')
 try: ns['read_json']('too-large.json')
 except ns['Pending'] as e: assert 'json_size_limit_exceeded' in str(e)
 else: raise AssertionError('oversized JSON parsed')
"""
        p = subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
                           text=True, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_partial_v1_remains_six_checked_two_pending(self):
        manifest=ROOT/"evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/candidate-input-partial-v1.json"
        p=subprocess.run([sys.executable,"-B",str(SCRIPT),str(manifest.relative_to(ROOT))],
                         cwd=ROOT,env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1"),
                         text=True,capture_output=True)
        self.assertEqual(p.returncode,2)
        body=json.loads(p.stdout)
        self.assertEqual(body["candidate_status"],"PENDING_EVIDENCE_OR_VALIDATION")
        self.assertEqual(set(body["categories_checked"]),{
            "actual_bootstrap_full_trace","warm_trace_on","warm_trace_off","fresh_controls",
            "whole_memory_scope","producer_wait"})
        self.assertEqual(body["pending_reasons"],[
            "failure_teardown:requires_corrected_trace_cap_and_sink_failure_reports",
            "missing_reports:archive_identity"])
        self.assertFalse(body["canonical_receipt_written"])
        self.assertFalse(body["main_campaign_admitted"])

class CurrentFaultEvidenceTests(unittest.TestCase):
    def test_partial_v2_checks_seven_categories_and_only_archive_is_pending(self):
        manifest=ROOT/"evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/candidate-input-partial-v2.json"
        p=subprocess.run([sys.executable,"-B",str(SCRIPT),str(manifest.relative_to(ROOT))],
                         cwd=ROOT,env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1"),
                         text=True,capture_output=True)
        self.assertEqual(p.returncode,2)
        body=json.loads(p.stdout)
        self.assertEqual(body["candidate_status"],"PENDING_EVIDENCE_OR_VALIDATION")
        self.assertEqual(set(body["categories_checked"]),{
            "actual_bootstrap_full_trace","warm_trace_on","warm_trace_off","fresh_controls",
            "whole_memory_scope","producer_wait","failure_teardown"})
        self.assertEqual(body["pending_reasons"],["missing_reports:archive_identity"])
        self.assertFalse(body["canonical_receipt_written"])
        self.assertFalse(body["main_campaign_admitted"])

    def test_both_corrected_faults_bind_reports_fixture_and_assessor_actions(self):
        script = """import sys,hashlib
sys.dont_write_bytecode=True
from pathlib import Path
p=Path('evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/validate_candidate.py')
ns={'__file__':str(p)}
exec(compile(p.read_text(),str(p),'exec'),ns)
root=Path('.')
def bind(rel):
 b=(root/rel).read_bytes()
 return {'path':rel,'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
pins={'source_freeze_sha256':'0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039','build_manifest_sha256':'0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715'}
base='evidence/qualification/repaired-instrument-linux-admission-v1/fault-recovery-v1/'
reports=[]; runs=[]
for fault,dirname,action in [('trace_cap','failure-trace_cap-run002-output','75612cd5f08b428d91a2d4dc0ceccaf6'),('collector_sink_failure','failure-collector_sink_failure-run001-output','95722294817342069267c8fd8f5d85e3')]:
 out=base+dirname; report=out+'/scenario/failure-'+fault+'/capture/report.json'; reports.append(bind(report))
 runs.append({'report_path':report,'runner_receipt':bind(out+'/scenario/failure-'+fault+'/runner-receipt.json'),'matrix_receipt':bind(out+'/scenario/matrix-receipt.json'),'fixture_source':bind(base+'input-bundle-faultfix-v1/pressure_fixture.py'),'assessor_script':bind(base+'assess_warm_run_faultfix_v1.py'),'assessor_stdout':bind('evidence/actions/'+action+'/command.stdout.log'),'assessor_exit':bind('evidence/actions/'+action+'/command-exit.json'),'assessor_terminal':bind('evidence/actions/'+action+'/terminal.json')})
ns['check_report']('failure_teardown',reports,pins,{'run_bindings':runs})
"""
        p = subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
                           text=True, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_old_failed_tracecap_and_current_single_fault_remain_pending(self):
        old=ROOT/"evidence/qualification/repaired-instrument-warm-protocol-v2/failure-trace_cap-run001-output/scenario/failure-trace_cap/capture/report.json"
        p=subprocess.run([sys.executable,"-B",str(SCRIPT),str((ROOT/"evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/candidate-input-partial-v1.json").relative_to(ROOT))],
                         cwd=ROOT,env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1"),
                         text=True,capture_output=True)
        self.assertEqual(p.returncode,2)
        body=json.loads(p.stdout)
        self.assertEqual(body["candidate_status"],"PENDING_EVIDENCE_OR_VALIDATION")
        self.assertIn("missing_reports:archive_identity",body["pending_reasons"])
        self.assertFalse(body["canonical_receipt_written"])

class ArchiveClosureBoundaryTests(unittest.TestCase):
    def _module(self):
        ns={"__file__":str(SCRIPT)}
        exec(compile(SCRIPT.read_text(),str(SCRIPT),"exec"),ns)
        return ns

    def synthetic(self, omit_path=None):
        import hashlib, tempfile
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            (root/"evidence/source").mkdir(parents=True)
            (root/"evidence/build/artifacts").mkdir(parents=True)
            freeze=root/"evidence/source/freeze.json"
            freeze.write_text("{}\n")
            build={"worker_package_path":"evidence/build/artifacts/worker.bin",
                   "telemetry_layer_path":"evidence/build/artifacts/layer.bin"}
            build_path=root/"evidence/build/manifest.json"
            build_path.write_text(json.dumps(build)+"\n")
            for rel in (build["worker_package_path"],build["telemetry_layer_path"]):
                (root/rel).write_bytes(b"artifact")
            ns={"__file__":str(SCRIPT),"__name__":"candidate_under_test"}
            exec(compile(SCRIPT.read_text(),str(SCRIPT),"exec"),ns)
            ns["ROOT"]=root
            categories={}; members=[]
            for cat in ns["LOCAL_CATEGORIES"]:
                if cat=="archive_identity":
                    continue
                rel="reports/"+cat+".json"; file=root/rel
                file.parent.mkdir(parents=True,exist_ok=True)
                file.write_text(json.dumps({"category":cat})+"\n")
                body=file.read_bytes()
                row={"path":rel,"bytes":len(body),"sha256":hashlib.sha256(body).hexdigest()}
                categories[cat]={"reports":[row]}
                members.append({"path":rel,"bytes":len(body),"sha256":row["sha256"]})
            for rel in ("evidence/source/freeze.json","evidence/build/manifest.json",
                        build["worker_package_path"],build["telemetry_layer_path"]):
                body=(root/rel).read_bytes()
                members.append({"path":rel,"bytes":len(body),"sha256":hashlib.sha256(body).hexdigest()})
            if omit_path:
                members=[m for m in members if m["path"]!=omit_path]
            freeze_sha=hashlib.sha256(freeze.read_bytes()).hexdigest()
            build_sha=hashlib.sha256(build_path.read_bytes()).hexdigest()
            closure={"source_freeze_sha256":freeze_sha,"build_manifest_sha256":build_sha,"members":members}
            rel="reports/archive_identity.json"; file=root/rel
            file.write_text(json.dumps(closure)+"\n"); body=file.read_bytes()
            categories["archive_identity"]={"reports":[{"path":rel,"bytes":len(body),
                "sha256":hashlib.sha256(body).hexdigest()}]}
            ns["check_identity"]=lambda _m: {"source_freeze_sha256":freeze_sha,
                "build_manifest_sha256":build_sha,"worker_package_sha256":"worker","telemetry_layer_sha256":"layer"}
            ns["check_report"]=lambda *_args,**_kwargs: None
            return ns["validate"]({"categories":categories})

    def test_complete_synthetic_closure_is_review_only_without_self_inclusion(self):
        result=self.synthetic()
        self.assertEqual(result["candidate_status"],"READY_FOR_INDEPENDENT_REVIEW_NOT_ISSUED")
        self.assertFalse(result["canonical_receipt_written"])
        self.assertFalse(result["main_campaign_admitted"])
        self.assertEqual(len(result["categories_checked"]),8)

    def test_legacy_single_members_closure_is_not_authoritative_archive_identity(self):
        ns=self._module()
        with self.assertRaises(ns["Pending"]):
            ns["_check_archive_closure_shape"]({"schema":"current-local-archive-identity-closure-v1",
              "status":"ARCHIVE_CLOSURE_EVIDENCE_ONLY_NOT_ADMISSION","members":[{"path":"source.json"}]})


class AggregateArchiveIdentityTests(unittest.TestCase):
    def _module(self):
        ns={"__file__":str(SCRIPT)}
        exec(compile(SCRIPT.read_text(),str(SCRIPT),"exec"),ns)
        return ns

    def test_control_manifest_binds_exact_frozen_candidate_base_and_seven_categories(self):
        ns=self._module()
        control=json.loads((NS/"control-closure-v1/manifest-v3.json").read_text())
        base=json.loads((NS/"candidate-input-partial-v2.json").read_text())
        ns["_check_control_candidate_binding"](control,base)
        stale=json.loads(json.dumps(control)); stale["candidate_input_sha256"]="0"*64
        with self.assertRaises(ns["Pending"]):
            ns["_check_control_candidate_binding"](stale,base)
        stale_path=json.loads(json.dumps(control)); stale_path["candidate_input_path"]="evidence/other-candidate.json"
        with self.assertRaises(ns["Pending"]):
            ns["_check_control_candidate_binding"](stale_path,base)
        stale_count=json.loads(json.dumps(control)); stale_count["candidate_reference_count"]-=1
        with self.assertRaises(ns["Pending"]):
            ns["_check_control_candidate_binding"](stale_count,base)
        bad_refs=json.loads(json.dumps(control)); bad_refs["candidate_reference_coverage"][0]["sha256"]="0"*64
        with self.assertRaises(ns["Pending"]):
            ns["_check_control_candidate_binding"](bad_refs,base)
        changed=json.loads(json.dumps(base)); changed["categories"]["warm_trace_on"]["reports"][0]["sha256"]="0"*64
        with self.assertRaises(ns["Pending"]):
            ns["_check_control_candidate_binding"](control,changed)
        changed_identity=json.loads(json.dumps(base)); changed_identity["identity"]["build_manifest_sha256"]="0"*64
        with self.assertRaises(ns["Pending"]):
            ns["_check_control_candidate_binding"](control,changed_identity)

    def test_q6_archive_key_must_match_identity_map_not_only_descriptor(self):
        ns=self._module()
        q6_map=json.loads((ROOT/"evidence/qualification/repaired-instrument-linux-admission-v1/evidence-collector-v1/q6-current-build-identity-map-v1.json").read_text())
        evidence=q6_map["trace_archive_evidence"]
        def row(rel):
            path=ROOT/rel
            return {"path":rel,"bytes":path.stat().st_size,"sha256":ns["digest"](path)}
        desc={"archive_id":"q6-actual-bootstrap-run003","method":"native_full_object",
          "archive_file":row(evidence["archive_path"]),
          "remote_proof":row(evidence["s3_proof_path"]),
          "receipt":row(evidence["archive_receipt_path"]),
          "expected_bucket":evidence["s3_proof_bucket"],"expected_key":evidence["s3_proof_key"]}
        self.assertEqual(ns["_verify_native_q6_archive"](desc,q6_map)["sha256"],evidence["archive_sha256"])
        wrong=dict(desc); wrong["expected_key"]="different/key/same-bytes"
        with self.assertRaises(ns["Pending"]):
            ns["_verify_native_q6_archive"](wrong,q6_map)

    def test_actual_global_source_build_authority_and_executable_roles_match(self):
        ns=self._module()
        manifest=json.loads((NS/"candidate-input-partial-v2.json").read_text())
        pins=ns["check_identity"](manifest)
        path=ROOT/ns["SOURCE_BUILD_GLOBAL_PATH"]
        row={"path":ns["SOURCE_BUILD_GLOBAL_PATH"],"bytes":path.stat().st_size,"sha256":ns["digest"](path)}
        global_doc,shards=ns["_check_current_build_archive_authority"](row,pins)
        self.assertEqual(len(shards),36)
        self.assertEqual(global_doc["selected_file_count"],21220)
        self.assertEqual(pins["binary_roles"]["bootstrap"]["sha256"],"6d958f2a5d10b19ae850653b6e1381c52d714dfeadbddd5b3ac63d20a71f4bc3")

    def test_complete_shard_control_and_ten_archive_shape_reaches_review_only_summary(self):
        import hashlib
        ns=self._module()
        manifest=json.loads((NS/"candidate-input-partial-v2.json").read_text())
        pins=ns["check_identity"](manifest)
        global_path=ROOT/ns["SOURCE_BUILD_GLOBAL_PATH"]
        global_doc=json.loads(global_path.read_text())
        g_row={"path":ns["SOURCE_BUILD_GLOBAL_PATH"],"bytes":global_path.stat().st_size,"sha256":ns["digest"](global_path)}
        def row(rel):
            f=ROOT/rel
            return {"path":rel,"bytes":f.stat().st_size,"sha256":ns["digest"](f)}
        proof_docs={}
        descriptors=[]
        for sh in global_doc["shards"]:
            rel=ns["SOURCE_BUILD_GLOBAL_PATH"].rsplit("/",1)[0]+"/"+sh["source_rel"]
            pr=f"synthetic/source-shard-{sh['shard_index']}.proof.json"
            meta={"namespace":"selected-shard-archive-v1","global_manifest_path":ns["SOURCE_BUILD_GLOBAL_PATH"],
              "global_manifest_file_sha256":g_row["sha256"],"global_manifest_canonical_sha256":global_doc["content_sha256"],
              "global_manifest_sha256":g_row["sha256"],"source_root":global_doc["source_root"],
              "source_identity_sha256":ns["_canonical_digest"](global_doc["source_root"]),
              "shard_index":sh["shard_index"],"shard_manifest_sha256":sh["shard_manifest_sha256"],
              "rows_sha256":sh["rows_sha256"],"file_count":sh["file_count"],"source_bytes":sh["source_bytes"],
              "source_freeze_sha256":pins["source_freeze_sha256"],"build_manifest_sha256":pins["build_manifest_sha256"],
              "artifacts_sha256":global_doc["artifacts_sha256"],"artifacts_count":global_doc["artifacts_count"],
              "source_mappings_sha256":global_doc["source_mappings_sha256"],"source_mapping_count":global_doc["source_mapping_count"]}
            proof_docs[pr]={"proof_metadata":meta}
            descriptors.append({"shard_index":sh["shard_index"],"source_rel":".","source_inventory":row(rel),
              "remote_proof":{"path":pr,"bytes":1,"sha256":"a"*64},"root_review":{"path":"synthetic/review.json","bytes":1,"sha256":"b"*64},
              "expected_bucket":"b","expected_key":f"source/shard-{sh['shard_index']}"})
        control_path=ROOT/ns["CONTROL_MANIFEST_V2_PATH"]
        control_doc=json.loads(control_path.read_text())
        control_doc["status"]="LOCAL_SELECTED_CONTROL_INVENTORY_ONLY_NOT_ARCHIVED"
        control_doc["transitive_reference_coverage"]["protected_unarchived_dependencies"]=[]
        c_row={"path":ns["CONTROL_MANIFEST_V2_PATH"],"bytes":control_path.stat().st_size,"sha256":ns["digest"](control_path)}
        control={"source_inventory":c_row,"remote_proof":{"path":"synthetic/control-proof.json","bytes":1,"sha256":"c"*64},
          "root_review":{"path":"synthetic/control-review.json","bytes":1,"sha256":"d"*64},"expected_bucket":"b","expected_key":"control/key"}
        proof_docs["synthetic/control-proof.json"]={}
        raw=[{"archive_id":"q6-actual-bootstrap-run003","method":"native_full_object",
              "archive_file":{"path":ns["Q6_ARCHIVE_PATH"]},"remote_proof":{"path":ns["Q6_PROOF_PATH"]},"receipt":{"path":ns["Q6_RECEIPT_PATH"]},
              "expected_bucket":"b","expected_key":"q6/key"}]
        raw.append({"archive_id":"on-warm20-run007","method":"stream_full_get","source_inventory":{"path":ns["ON_WARM_INTENT_PATH"]},
          "remote_proof":{"path":ns["ON_WARM_PROOF_PATH"],"bytes":1,"sha256":"e"*64},
          "root_review":{"path":ns["ON_WARM_REVIEW_PATH"]},"expected_bucket":"b","expected_key":"onwarm/key"})
        proof_docs[ns["ON_WARM_PROOF_PATH"]]={"range":"FULL_GET","single_full_get":True,"source_retained":True}
        plan=json.loads((ROOT/ns["ARCHIVE_PLAN_PATH"]).read_text())
        for job in plan["jobs"]:
            aid=job["job"];pr="synthetic/raw-"+aid+".proof.json"
            raw.append({"archive_id":aid,"method":"stream_full_get",
              "source_inventory":{"path":job["manifest"],"sha256":job["manifest_sha256"]},
              "root_review":{"path":job["review"],"sha256":job["review_sha256"],
                "bytes":(ROOT/job["review"]).stat().st_size},
              "remote_proof":{"path":pr,"bytes":1,"sha256":"f"*64},"expected_bucket":"b","expected_key":"output/"+aid})
            proof_docs[pr]={"range":"FULL_GET","single_full_get":True,"source_retained":True}
        closure={"schema":"current-local-archive-identity-closure-v1","status":"ARCHIVE_CLOSURE_EVIDENCE_ONLY_NOT_ADMISSION",
          "source_build":{"global_manifest":g_row,"shard_archives":descriptors},"control_metadata_archive":control,"raw_archives":raw}
        ns["read_bound_json"]=lambda r: closure if r.get("path")=="synthetic/closure.json" else control_doc if r.get("path")==c_row["path"] else proof_docs[r["path"]] if r.get("path") in proof_docs else json.loads((ROOT/r["path"]).read_text())
        ns["check_stream_archive_descriptor"]=lambda d: (d["expected_key"],[])
        ns["check_control_transitive_asset_aliases"]=lambda d: {"parent_gzip_decode":"VERIFIED_LOCAL_NOT_REMOTE","overlay":"BYTE_IDENTICAL_NEW_CANDIDATE_NOT_ORIGINAL"}
        ns["_verify_native_q6_archive"]=lambda *a: {"archive_id":"q6-actual-bootstrap-run003","method":"native_full_object"}
        base_candidate=json.loads((NS/"candidate-input-partial-v2.json").read_text())
        summary=ns["check_archive_identity_closure"]({"path":"synthetic/closure.json","bytes":1,"sha256":"0"*64},pins,base_candidate)
        self.assertEqual(summary["source_shards"],36)
        self.assertEqual(len(summary["raw_archives"]),10)
        self.assertIn("transitive_assets",summary)

    def test_parent_gzip_and_overlay_aliases_are_verified_not_promoted_to_s3_proof(self):
        ns=self._module()
        control=json.loads((NS/"control-closure-v1/manifest-v2.json").read_text())
        result=ns["check_control_transitive_asset_aliases"](control)
        self.assertEqual(result["parent_gzip_decode"],"VERIFIED_LOCAL_NOT_REMOTE")
        self.assertEqual(result["overlay"],"BYTE_IDENTICAL_NEW_CANDIDATE_NOT_ORIGINAL")
        bad=json.loads(json.dumps(control))
        bad["transitive_reference_coverage"]["asset_restoration_aliases"][0]["logical_sha256"]="0"*64
        with self.assertRaises(ns["Pending"]):
            ns["check_control_transitive_asset_aliases"](bad)

    def test_archive_closure_rejects_missing_any_required_shard_or_raw_archive(self):
        ns=self._module()
        base={"schema":"current-local-archive-identity-closure-v1","status":"ARCHIVE_CLOSURE_EVIDENCE_ONLY_NOT_ADMISSION",
              "source_build":{"shard_archives":[{"shard_index":i} for i in range(36)]},
              "raw_archives":[{"archive_id":x} for x in sorted(ns["REQUIRED_RAW_ARCHIVE_IDS"])]}
        with self.assertRaises(ns["Pending"]):
            ns["_check_archive_closure_shape"]({**base,"source_build":{"shard_archives":base["source_build"]["shard_archives"][:-1]}})
        with self.assertRaises(ns["Pending"]):
            ns["_check_archive_closure_shape"]({**base,"raw_archives":base["raw_archives"][:-1]})
        self.assertEqual(len(ns["_check_archive_closure_shape"](base)[0]),36)

    def test_selected_shard_requires_full_get_all_members_review_and_current_code_pins(self):
        import hashlib
        ns=self._module()
        rows=[{"path":"member.bin","bytes":3,"sha256":hashlib.sha256(b"abc").hexdigest()}]
        rows_sha=hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        manifest={"schema":"selected-source-build-archive-shard-v2","files":rows,"file_count":1,
                  "source_bytes":3,"rows_sha256":rows_sha}
        mraw=hashlib.sha256(b"inventory").hexdigest()
        metadata={
          "namespace":"selected-shard-archive-v1","shard_manifest_sha256":mraw,
          "manifest_file_sha256":"1"*64,"manifest_sha256":"2"*64,
          "rows_sha256":rows_sha,"file_count":1,"source_bytes":3,
          "global_manifest_file_sha256":"3"*64,"global_manifest_sha256":"3"*64,
          "global_manifest_canonical_sha256":"4"*64,"shard_id":"source-build-000","shard_index":0,
          "base_archive_core_sha256":"76bc393495a24ff64cbeadf1d9977de4508672be316937d47d82dd2854cefa6f",
          "source_root":{},"source_identity_sha256":"5"*64,"source_freeze_sha256":"6"*64,"build_manifest_sha256":"7"*64,
          "artifacts_sha256":"8"*64,"artifacts_count":7,"source_mappings_sha256":"9"*64,"source_mapping_count":45971,
          "shard_manifest_bytes":100,
        }
        directory=ROOT/"evidence/qualification/selected-shard-archive-v1"
        metadata.update({"writer_sha256":ns["digest"](directory/"preserve_shard.py"),
          "validator_sha256":ns["digest"](directory/"shard_manifest.py"),
          "archive_core_sha256":ns["digest"](directory/"archive_core_shard.py"),
          "campaign_lock_sha256":ns["digest"](ROOT/"python/actions.py")})
        metadata.update({"destination_bucket":"b","destination_key":"k"})
        review=dict(metadata,status="ROOT_APPROVED_SELECTED_SHARD_ARCHIVE")
        review_sha=hashlib.sha256(json.dumps(review,sort_keys=True).encode()).hexdigest()
        remote=[dict(rows[0])]
        member_sha=hashlib.sha256(json.dumps(remote,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        proof={"status":"REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED","range":"FULL_GET","single_full_get":True,
          "bucket":"b","key":"k","expected_destination_bucket":"b","expected_destination_key":"k",
          "bytes":12,"sha256":"a"*64,"etag":"e","request_id":"req","file_count":1,"source_bytes":3,
          "member_count":1,"members":remote,"member_rows_sha256":member_sha,"proof_metadata":metadata,
          "manifest_file_sha256":metadata["manifest_file_sha256"],"manifest_sha256":metadata["manifest_sha256"],
          "root_review_sha256":review_sha}
        review_pairs={k:v for k,v in review.items() if k!="status"}
        review_pairs.update({"status":"ROOT_APPROVED_SELECTED_SHARD_ARCHIVE"})
        ns["validate_stream_archive_documents"](manifest,proof,review_pairs,manifest_file_sha256=mraw,
          proof_sha256="0"*64,review_sha256=review_sha,expected_bucket="b",expected_key="k")
        bad=dict(proof,single_full_get=False)
        with self.assertRaises(ns["Pending"]):
            ns["validate_stream_archive_documents"](manifest,bad,review_pairs,manifest_file_sha256=mraw,
              proof_sha256="0"*64,review_sha256=review_sha,expected_bucket="b",expected_key="k")
        bad=dict(proof);bad["members"]=[]
        with self.assertRaises(ns["Pending"]):
            ns["validate_stream_archive_documents"](manifest,bad,review_pairs,manifest_file_sha256=mraw,
              proof_sha256="0"*64,review_sha256=review_sha,expected_bucket="b",expected_key="k")
        badmeta=dict(metadata,writer_sha256="f"*64);bad=dict(proof,proof_metadata=badmeta)
        with self.assertRaises(ns["Pending"]):
            ns["validate_stream_archive_documents"](manifest,bad,review_pairs,manifest_file_sha256=mraw,
              proof_sha256="0"*64,review_sha256=review_sha,expected_bucket="b",expected_key="k")

class ActualArchiveProofTests(unittest.TestCase):
    def test_existing_onwarm_full_get_inventory_and_exact_reclaim_mapping(self):
        script=r'''import sys,hashlib
sys.dont_write_bytecode=True
from pathlib import Path
p=Path("evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/validate_candidate.py")
ns={"__file__":str(p)};exec(compile(p.read_text(),str(p),"exec"),ns)
root=Path(".")
def bind(rel):
 b=(root/rel).read_bytes()
 return {"path":rel,"bytes":len(b),"sha256":hashlib.sha256(b).hexdigest()}
intent="evidence/qualification/warm-output-preservation-template-v1/intents/on-warm20-run007/e1b185e8c8aa45b58d4bb581ff4b34fe/"
run="evidence/qualification/warm-output-preservation-template-v1/runs/on-warm20-run007/53038f75ef974044a20d6557db166305/"
reclaim="evidence/qualification/warm-output-preservation-template-v1/reclaim-runs/7ff963932bc74135896bf7da5c837b54/"
entry={"expected_bucket":"harsh-lambda-full-v1-356764711652",
 "expected_key":"campaigns/lambda-granular-v3-capture-r10/qualification/warm-output-preservation-template-v1/v1/on-warm20/on-warm20-run007/53038f75ef974044a20d6557db166305/fa5025ad16e15645715289b647e6f1e745a927a8a0ca1f8fbc17dab41bc9029f/output.tar.gz",
 "source_inventory":bind(intent+"manifest.json"),"root_review":bind(intent+"root-review.json"),
 "remote_proof":bind(run+"remote-proof.json"),"offload_receipt":bind(reclaim+"reclaim-done.json"),
 "offload_intent":bind(reclaim+"reclaim-intent.json"),"offload_review":bind(intent+"reclaim-review.json"),
 "restore_map":bind(reclaim+"restore-map.json")}
key,missing=ns["check_stream_archive_descriptor"](entry)
assert key==entry["expected_key"] and len(missing)>0
'''
        p=subprocess.run([sys.executable,"-B","-c",script],cwd=ROOT,
                         env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1"),text=True,capture_output=True)
        self.assertEqual(p.returncode,0,p.stderr)

    def test_stream_proof_rejects_key_manifest_member_and_incomplete_get_mismatch(self):
        script=r'''import sys,json
sys.dont_write_bytecode=True
from pathlib import Path
p=Path("evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/validate_candidate.py")
ns={"__file__":str(p)};exec(compile(p.read_text(),str(p),"exec"),ns)
intent=Path("evidence/qualification/warm-output-preservation-template-v1/intents/on-warm20-run007/e1b185e8c8aa45b58d4bb581ff4b34fe/manifest.json")
proofp=Path("evidence/qualification/warm-output-preservation-template-v1/runs/on-warm20-run007/53038f75ef974044a20d6557db166305/remote-proof.json")
reviewp=Path("evidence/qualification/warm-output-preservation-template-v1/intents/on-warm20-run007/e1b185e8c8aa45b58d4bb581ff4b34fe/root-review.json")
m=json.loads(intent.read_text());q=json.loads(proofp.read_text());r=json.loads(reviewp.read_text())
import hashlib
msha=hashlib.sha256(intent.read_bytes()).hexdigest();qsha=hashlib.sha256(proofp.read_bytes()).hexdigest();rsha=hashlib.sha256(reviewp.read_bytes()).hexdigest()
kwargs={"manifest_file_sha256":msha,"proof_sha256":qsha,"review_sha256":rsha,
 "expected_bucket":q["bucket"],"expected_key":q["key"]}
def rejected(mm=m,qq=q,rr=r,**kw):
 try: ns["validate_stream_archive_documents"](mm,qq,rr,**(kwargs|kw))
 except ns["Pending"]: return
 raise AssertionError("invalid archive proof accepted")
rejected(expected_key="wrong/key")
rejected(manifest_file_sha256="0"*64)
bad=dict(q);bad["single_full_get"]=False;rejected(qq=bad)
bad=dict(q);bad["members"]=[{"path":x["path"],"bytes":x["bytes"],"sha256":x["sha256"]} for x in m["files"][:-1]];bad["member_count"]=len(bad["members"]);rejected(qq=bad)
'''
        p=subprocess.run([sys.executable,"-B","-c",script],cwd=ROOT,
                         env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1"),text=True,capture_output=True)
        self.assertEqual(p.returncode,0,p.stderr)

