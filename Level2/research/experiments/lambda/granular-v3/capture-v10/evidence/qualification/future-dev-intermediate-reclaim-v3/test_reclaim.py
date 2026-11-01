import importlib.util,tempfile,unittest,os
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;s=importlib.util.spec_from_file_location('reclaim',H/'reclaim.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Files(unittest.TestCase):
 def fixture(self,r):
  p=r/'Level2/research/experiments/lambda/granular-v3'/m.ROOTS[0]/'deps/x.rmeta';p.parent.mkdir(parents=True);p.write_bytes(b'compiler');p.chmod(0o644);return p,{'path':str(p.relative_to(r)),'stat':m.identity(p),'sha256':m.sha(p)}
 def test_exact_identity_and_mutation(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d).resolve();p,row=self.fixture(r);self.assertEqual(m.validate_row(r,row,set()),p);p.write_bytes(b'changed!')
   with self.assertRaisesRegex(ValueError,'METADATA_CHANGED'):m.validate_row(r,row,set())
 def test_tracked_executable_and_symlink_refuse(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d).resolve();p,row=self.fixture(r)
   with self.assertRaisesRegex(ValueError,'TRACKED'):m.validate_row(r,row,{row['path']})
   p.chmod(0o755)
   with self.assertRaisesRegex(ValueError,'NOT_ELIGIBLE'):m.validate_row(r,row,set())
   p.unlink();p.symlink_to(r/'outside')
   with self.assertRaisesRegex(ValueError,'SYMLINK'):m.validate_row(r,row,set())
 def test_outside_release_or_other_types_refuse(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d).resolve();p,row=self.fixture(r);other=p.parents[1]/'x.dylib';other.write_bytes(b'keep')
   with self.assertRaisesRegex(ValueError,'NOT_ELIGIBLE'):m.identity(other)
   row['path']='target/release/x.rmeta'
   with self.assertRaisesRegex(ValueError,'OUTSIDE'):m.validate_row(r,row,set())
 def test_live_and_low_disk_fail_before_reads(self):
  with patch.object(m.subprocess,'run',return_value=type('R',(),{'returncode':0,'stdout':'rustc actual'})()):
   with self.assertRaisesRegex(ValueError,'LIVE_COMPILER'):m.live_compile()
  with patch.object(m,'live_compile'),patch.object(m.shutil,'disk_usage',return_value=type('D',(),{'free':0})()),patch.object(m,'tracked') as tracked:
   with self.assertRaisesRegex(ValueError,'MIN_FREE'):m.inspect(Path('/unused'),{'eligible_files':[]})
   tracked.assert_not_called()
 def test_fresh_hash_bound_reference_refuses_candidate(self):
  import json
  with tempfile.TemporaryDirectory() as d:
   repo=Path(d).resolve();file,row=self.fixture(repo);scope=repo/'Level2/research/experiments/lambda/granular-v3/evidence/qualification';scope.mkdir(parents=True);proof=scope/'proof.json';proof.write_text(json.dumps({'artifact':{'path':row['path'],'sha256':row['sha256']}}))
   inventory={'eligible_files':[row],'proof_scan_scopes':[str(scope.relative_to(repo))]}
   with self.assertRaisesRegex(ValueError,'HASH_BOUND_PROOF'):m.refuse_current_proof_references(repo,inventory)
 def test_future_protection_records_actual_ledger_and_source(self):
  import json
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve()
   def put(name,value):
    p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value) if isinstance(value,dict) else value)
   for name in ('evidence/source/freeze.json','evidence/qualification/telemetry-allocation-x86.json','config/campaign.json','python/calibration_epoch_auditor_review.json','python/calibration_epoch_runtime_binding.json','evidence/control/stop-request.json','evidence/build/worker.zip','evidence/build/telemetry-layer.zip','python/managed.py'):put(name,'actual-fixture')
   put('evidence/build/manifest.json',{});put('python/calibration_epoch_auditor_contract.json',{'managed_source_hashes':{'python/managed.py':'not-used-as-authority'}})
   put('python/archive_auditor_binding.json',{k:'evidence/test/'+k for k in ('session_ledger_path','job_ledger_path','job_registry_path','job_status_path')});put('evidence/raw/calibration.jsonl','CURRENT_NOT_206')
   before=m.current_protected(root);self.assertEqual(before['evidence/raw/calibration.jsonl']['sha256'],m.sha(root/'evidence/raw/calibration.jsonl'));put('evidence/raw/calibration.jsonl','NEXT');self.assertNotEqual(m.current_protected(root),before)
if __name__=='__main__':unittest.main()
