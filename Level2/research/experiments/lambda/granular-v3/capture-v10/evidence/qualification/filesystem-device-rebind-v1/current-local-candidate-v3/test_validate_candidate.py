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

    def test_unarchived_legacy_single_control_shape_is_rejected(self):
        ns=self._module()
        with self.assertRaises(ns["Pending"]):
            ns["_check_archive_closure_shape"]({"schema":"current-local-archive-identity-closure-v1",
              "status":"ARCHIVE_CLOSURE_EVIDENCE_ONLY_NOT_ADMISSION","members":[{"path":"source.json"}]})

    def test_closure_metadata_does_not_claim_canonical_or_campaign_admission(self):
        ns=self._module()
        result=ns["validate"]({"schema":"current-local-candidate-input-v1","categories":{}},fixture_mode=False)
        self.assertEqual(result["candidate_status"],"PENDING_EVIDENCE_OR_VALIDATION")
        self.assertFalse(result["canonical_receipt_written"])
        self.assertFalse(result["main_campaign_admitted"])
        self.assertIn("archive_identity",result["local_categories_required"])

class AggregateArchiveIdentityTests(unittest.TestCase):
    def _module(self):
        ns={"__file__":str(SCRIPT)}
        exec(compile(SCRIPT.read_text(),str(SCRIPT),"exec"),ns)
        return ns

    def _shape(self):
        ns=self._module()
        return ns,{"schema":"current-local-archive-identity-closure-v2",
          "status":"ARCHIVE_CLOSURE_EVIDENCE_ONLY_NOT_ADMISSION",
          "source_build":{"shard_archives":[{"shard_index":i} for i in range(36)]},
          "control_index":{"path":ns["CONTROL_MANIFEST_V2_PATH"]},
          "control_metadata_archives":[{"control_part_id":"candidate-v2-control-metadata-part-a"},
             {"control_part_id":"candidate-v2-control-metadata-part-b"}],
          "raw_archives":[{"archive_id":x} for x in sorted(ns["REQUIRED_RAW_ARCHIVE_IDS"])]}

    def test_exact_36_2_10_closure_shape(self):
        ns,closure=self._shape()
        shards,controls,raw=ns["_check_archive_closure_shape"](closure)
        self.assertEqual(len(shards),36);self.assertEqual(len(controls),2);self.assertEqual(len(raw),10)

    def test_shape_refuses_missing_or_duplicate_source_shards_control_parts_and_raw_archives(self):
        ns,closure=self._shape()
        for mutate in (
          lambda x:x["source_build"]["shard_archives"].pop(),
          lambda x:x["control_metadata_archives"].pop(),
          lambda x:x["control_metadata_archives"].__setitem__(1,dict(x["control_metadata_archives"][0])),
          lambda x:x["raw_archives"].pop(),
          lambda x:x.update(schema="current-local-archive-identity-closure-v1")):
            bad=json.loads(json.dumps(closure));mutate(bad)
            with self.assertRaises(ns["Pending"]):ns["_check_archive_closure_shape"](bad)

    def test_control_manifest_binds_exact_frozen_candidate_base_and_seven_categories(self):
        ns=self._module()
        control=json.loads((ROOT/ns["DEVICE_OLD_CONTROL_PATH"]).read_text())
        base=json.loads((ROOT/"evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/candidate-input-partial-v2.json").read_text())
        ns["_check_control_candidate_binding"](control,base)
        stale=json.loads(json.dumps(control));stale["candidate_input_sha256"]="0"*64
        with self.assertRaises(ns["Pending"]):ns["_check_control_candidate_binding"](stale,base)
        stale_count=json.loads(json.dumps(control));stale_count["candidate_reference_count"]-=1
        with self.assertRaises(ns["Pending"]):ns["_check_control_candidate_binding"](stale_count,base)
        changed=json.loads(json.dumps(base));changed["categories"]["warm_trace_on"]["reports"][0]["sha256"]="0"*64
        with self.assertRaises(ns["Pending"]):ns["_check_control_candidate_binding"](control,changed)

    def test_root_issued_control_review_index_binds_manifest_review_index_and_destination(self):
        ns=self._module()
        manifest={"path":"control/manifest.json","sha256":"a"*64}
        review={"path":"reviews/root-review.json","sha256":"b"*64}
        control={"path":"control/index.json","sha256":"c"*64}
        part={"destination_bucket":"harsh-lambda-full-v1-356764711652",
              "destination_key":"campaigns/lambda-granular-v3-capture-r10/qualification/selected-shard-archive-v2/v2/control/a",
              "file_count":3,"source_bytes":9}
        doc={"schema":"filesystem-device-rebind-control-v4-part-review-index-v1",
          "status":"ROOT_REVIEWED_CONTROL_V4_PART_NOT_UPLOADED","part_id":"candidate-v2-control-metadata-part-a",
          "manifest_path":manifest["path"],"manifest_sha256":manifest["sha256"],
          "root_review_path":review["path"],"root_review_sha256":review["sha256"],
          "control_index_path":control["path"],"control_index_sha256":control["sha256"],
          **part,"cloud_called":False,"main_campaign_admitted":False}
        ns["_check_control_review_index"](doc,part_id=doc["part_id"],manifest_row=manifest,
          review_row=review,control_index_row=control,index_part=part)
        for field,value in (("root_review_sha256","0"*64),("destination_key","different"),
                            ("status","ROOT_APPROVED")):
            bad=dict(doc);bad[field]=value
            with self.assertRaises(ns["Pending"]):
                ns["_check_control_review_index"](bad,part_id=doc["part_id"],manifest_row=manifest,
                  review_row=review,control_index_row=control,index_part=part)

    def test_parent_gzip_action_rows_must_match_pinned_receipt_hashes(self):
        import hashlib
        ns=self._module()
        verification={"action_id":"f51a74bf9292457893e618b0ac7b9717",
          "status":"PARENT_GZIP_CURRENT_CONTENT_AND_NONDEVICE_IDENTITY_VERIFIED",
          "terminal_path":"evidence/actions/f51a74bf9292457893e618b0ac7b9717/terminal.json",
          "terminal_sha256":"e9dfaadeb104e093b7fb0671cff3b7d373986f4d8e66140d3c66f1ce1ab424d1",
          "stdout_path":"evidence/actions/f51a74bf9292457893e618b0ac7b9717/command.stdout.log",
          "stdout_sha256":"f3b38a90036cca64cdd7b33db730aa750135363b6fa11bd40779763c6960a0e6",
          "current_source_stat":{"dev":16777234,"gid":20,"ino":115580096,"mode":384,"mtime_ns":1792524190932595595,"nlink":1,"size":473563136,"uid":501}}
        rows={}
        for rel,key in ((verification["terminal_path"],"terminal_sha256"),(verification["stdout_path"],"stdout_sha256")):
            path=ROOT/rel
            rows[rel]={"path":rel,"bytes":path.stat().st_size,"sha256":ns["digest"](path)}
        ns["_validate_parent_action_receipts"](verification,rows)
        bad={k:dict(v) for k,v in rows.items()}
        altered=ROOT/verification["terminal_path"]
        bad[verification["terminal_path"]]["sha256"]=hashlib.sha256(altered.read_bytes()+b"\n").hexdigest()
        with self.assertRaises(ns["Pending"]):ns["_validate_parent_action_receipts"](verification,bad)
        wrong=dict(verification,stdout_sha256="1"*64)
        with self.assertRaises(ns["Pending"]):ns["_validate_parent_action_receipts"](wrong,rows)

    def test_control_part_union_is_exact_disjoint_and_index_hash_bound(self):
        import hashlib
        ns=self._module()
        rows=[{"path":"a.json","bytes":2,"sha256":"a"*64},{"path":"b.json","bytes":3,"sha256":"b"*64}]
        canon=sorted(rows,key=lambda x:x["path"])
        digest=hashlib.sha256(json.dumps(canon,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
        parts={"candidate-v2-control-metadata-part-a":{"rows":[rows[0]]},
          "candidate-v2-control-metadata-part-b":{"rows":[rows[1]]}}
        index={"total_rows_sha256":digest,"total_file_count":2,"total_source_bytes":5}
        got,by=ns["_control_rows_union"](parts,index)
        self.assertEqual(len(got),2);self.assertEqual(set(by),{"a.json","b.json"})
        with self.assertRaises(ns["Pending"]):
            ns["_control_rows_union"]({"candidate-v2-control-metadata-part-a":{"rows":[rows[0]]},
              "candidate-v2-control-metadata-part-b":{"rows":[rows[0]]}},index)
        bad=dict(index,total_rows_sha256="0"*64)
        with self.assertRaises(ns["Pending"]):ns["_control_rows_union"](parts,bad)
        bad=dict(index,total_file_count=3)
        with self.assertRaises(ns["Pending"]):ns["_control_rows_union"](parts,bad)

    def test_actual_global_source_build_authority_is_bound_to_device_transition(self):
        ns=self._module()
        manifest=json.loads((ROOT/"evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/candidate-input-partial-v2.json").read_text())
        pins=ns["check_identity"](manifest)
        path=ROOT/ns["SOURCE_BUILD_GLOBAL_PATH"]
        row={"path":ns["SOURCE_BUILD_GLOBAL_PATH"],"bytes":path.stat().st_size,"sha256":ns["digest"](path)}
        global_doc,shards=ns["_check_current_build_archive_authority"](row,pins)
        self.assertEqual(len(shards),36);self.assertEqual(global_doc["selected_file_count"],21220)
        self.assertEqual(global_doc["source_root"]["dev"],ns["DEVICE_NEW_DEV"])
        old=json.loads((ROOT/ns["DEVICE_OLD_GLOBAL_PATH"]).read_text())
        self.assertEqual(ns["verify_device_rebind_rows"](old["shards"][0]["files"],shards[0]["files"],
          old_device=ns["DEVICE_OLD_DEV"],new_device=ns["DEVICE_NEW_DEV"],
          expected_count=shards[0]["file_count"],expected_bytes=shards[0]["source_bytes"])["only_changed_field"],"dev")

class SelectedShardProofTests(unittest.TestCase):
    def _module(self):
        ns={"__file__":str(SCRIPT)}
        exec(compile(SCRIPT.read_text(),str(SCRIPT),"exec"),ns)
        return ns

    def _valid(self,ns):
        import hashlib,json
        rows=[{"path":"member.bin","bytes":3,"sha256":"a"*64}]
        manifest={"files":rows,"file_count":1,"source_bytes":3,
          "rows_sha256":hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()}
        msha="b"*64;canonical="c"*64;review_sha="d"*64;bucket="harsh-lambda-full-v1-356764711652";key="reviewed/key"
        metadata={"namespace":"selected-shard-archive-v2","shard_manifest_sha256":msha,
          "manifest_file_sha256":"e"*64,"manifest_sha256":canonical,"rows_sha256":manifest["rows_sha256"],
          "file_count":1,"source_bytes":3,
          "base_archive_core_sha256":"76bc393495a24ff64cbeadf1d9977de4508672be316937d47d82dd2854cefa6f",
          "writer_sha256":ns["digest"](ns["ROOT"]/"evidence/qualification/selected-shard-archive-v2/preserve_shard.py"),
          "validator_sha256":ns["digest"](ns["ROOT"]/"evidence/qualification/selected-shard-archive-v2/shard_manifest.py"),
          "archive_core_sha256":ns["digest"](ns["ROOT"]/"evidence/qualification/selected-shard-archive-v2/archive_core_shard.py"),
          "campaign_lock_sha256":ns["digest"](ns["ROOT"]/"python/actions.py"),
          "destination_bucket":bucket,"destination_key":key}
        review={"status":"ROOT_APPROVED_SELECTED_SHARD_ARCHIVE_V2"}
        pairs=("namespace","manifest_file_sha256","manifest_sha256","global_manifest_path",
          "global_manifest_file_sha256","global_manifest_sha256","global_manifest_canonical_sha256",
          "source_root","source_identity_sha256","source_freeze_sha256","build_manifest_sha256",
          "artifacts_sha256","artifacts_count","source_mappings_sha256","source_mapping_count",
          "shard_id","shard_index","shard_manifest_sha256","shard_manifest_bytes","rows_sha256","file_count",
          "source_bytes","archive_core_sha256","base_archive_core_sha256","campaign_lock_sha256","validator_sha256",
          "writer_sha256","destination_bucket","destination_key","device_transition_receipt_path",
          "device_transition_receipt_sha256","root_rederivation_review_sha256","device_transition_review_path",
          "device_transition_review_sha256","control_index_path","control_index_sha256","control_part_id",
          "control_review_index_path")
        for k in pairs:
            v=metadata.get(k)
            if k=="manifest_file_sha256":v="e"*64
            if k=="manifest_sha256":v=canonical
            review[k]=v
        proof={"status":"REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED","range":"FULL_GET",
          "single_full_get":True,"bucket":bucket,"key":key,"expected_destination_bucket":bucket,
          "expected_destination_key":key,"manifest_file_sha256":"e"*64,"manifest_sha256":canonical,
          "root_review_sha256":review_sha,"file_count":1,"source_bytes":3,"bytes":19,"sha256":"f"*64,
          "etag":"etag","request_id":"req","member_count":1,"members":rows,
          "member_rows_sha256":hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(",",":")).encode()).hexdigest(),
          "proof_metadata":metadata}
        return manifest,proof,review,msha,review_sha,bucket,key

    def test_selected_shard_full_get_proof_is_distinct_from_native_checksum(self):
        ns=self._module();m,p,r,msha,rsha,bucket,key=self._valid(ns)
        result=ns["validate_stream_archive_documents"](m,p,r,manifest_file_sha256=msha,
          proof_sha256="1"*64,review_sha256=rsha,expected_bucket=bucket,expected_key=key)
        self.assertEqual(result,m["files"])
        bad=dict(p,range="RANGE_GET")
        with self.assertRaises(ns["Pending"]):
            ns["validate_stream_archive_documents"](m,bad,r,manifest_file_sha256=msha,
              proof_sha256="1"*64,review_sha256=rsha,expected_bucket=bucket,expected_key=key)
        bad=dict(p,members=[])
        with self.assertRaises(ns["Pending"]):
            ns["validate_stream_archive_documents"](m,bad,r,manifest_file_sha256=msha,
              proof_sha256="1"*64,review_sha256=rsha,expected_bucket=bucket,expected_key=key)
        badreview=dict(r,status="ROOT_APPROVED_SELECTED_SHARD_ARCHIVE")
        with self.assertRaises(ns["Pending"]):
            ns["validate_stream_archive_documents"](m,p,badreview,manifest_file_sha256=msha,
              proof_sha256="1"*64,review_sha256=rsha,expected_bucket=bucket,expected_key=key)


    def test_selected_shard_proof_accepts_actual_bucket_key_without_duplicate_aliases(self):
        ns=self._module()
        manifest,proof,review,msha,rsha,bucket,key=self._valid(ns)
        proof_without_aliases=dict(proof)
        proof_without_aliases.pop("expected_destination_bucket")
        proof_without_aliases.pop("expected_destination_key")
        result=ns["validate_stream_archive_documents"](manifest,proof_without_aliases,review,
            manifest_file_sha256=msha,proof_sha256="1"*64,review_sha256=rsha,
            expected_bucket=bucket,expected_key=key)
        self.assertEqual(result,manifest["files"])
        for mismatch in ({"expected_destination_bucket":"wrong-bucket"},
                         {"expected_destination_key":"wrong/key"}):
            bad={**proof,**mismatch}
            with self.assertRaisesRegex(ns["Pending"],"archive_key_or_bucket_mismatch"):
                ns["validate_stream_archive_documents"](manifest,bad,review,
                    manifest_file_sha256=msha,proof_sha256="1"*64,review_sha256=rsha,
                    expected_bucket=bucket,expected_key=key)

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

