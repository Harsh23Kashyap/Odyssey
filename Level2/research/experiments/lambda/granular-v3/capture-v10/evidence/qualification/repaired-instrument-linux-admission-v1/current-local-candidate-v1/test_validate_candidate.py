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
