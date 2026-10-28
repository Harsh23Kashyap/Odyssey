import sys
sys.dont_write_bytecode=True
import tempfile,unittest
from pathlib import Path
import prepare_wrapper as w
class Test(unittest.TestCase):
 def test_lock_subset_original_plus_wrapper_only(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td);a=p/'old';b=p/'new';a.write_text('version=4\n[[package]]\nname="dep"\nversion="1.0.0"\nchecksum="fixed"\n');b.write_text(a.read_text()+'[[package]]\nname="synthetic-local-t-stream-witness"\nversion="0.0.0"\n')
   self.assertEqual(w.lock_subset(a,b)['status'],'DEPENDENCIES_SUBSET_ORIGINAL_PLUS_WRAPPER');b.write_text(b.read_text().replace('checksum="fixed"','checksum="bad"'))
   with self.assertRaisesRegex(ValueError,'ADDED_OR_CHANGED'):w.lock_subset(a,b)
 def test_append_only_lock_preserves_original_records(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'lock';raw='version=4\n'+''.join('[[package]]\nname="'+n+'"\nversion="1.0.0"\n' for n in ['anyhow','datafusion','edinburgh-granular-v3','granular-trace','parquet','serde_json','tokio']);p.write_text(raw);new=w.wrapper_lock(p);self.assertTrue(new.startswith(raw.encode()));q=Path(td)/'new';q.write_bytes(new);self.assertEqual(w.lock_subset(p,q)['packages'],8)
 def test_actual_frozen_lock_append_has_no_changed_original_packages(self):
  original=Path(__file__).resolve().parents[1]/'output-only-deployment-v2/source-candidates/output-digest-windowed-r1/Cargo.lock'
  with tempfile.TemporaryDirectory() as td:
   candidate=Path(td)/'Cargo.lock';candidate.write_bytes(w.wrapper_lock(original));result=w.lock_subset(original,candidate);self.assertEqual(result['status'],'DEPENDENCIES_SUBSET_ORIGINAL_PLUS_WRAPPER')
 def test_public_api_wrapper_no_catalog_or_private_test_patch(self):
  s=(Path(__file__).parent/'main.rs').read_text();self.assertIn('auxiliary::{frozen_cell, run}',s);self.assertIn('granular_instrumentation::install()',s);self.assertIn('verify_declared_inputs(&witness_root',s);self.assertNotIn('include!',s);self.assertIn('benchmark_cell_executed',s);self.assertIn('SYNTHETIC_LOCAL_OPERATOR_CODEPATH_WITNESS',s)
if __name__=='__main__':unittest.main()
