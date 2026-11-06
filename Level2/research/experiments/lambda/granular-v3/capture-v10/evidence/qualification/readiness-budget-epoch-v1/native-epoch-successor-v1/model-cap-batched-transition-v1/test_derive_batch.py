import hashlib,importlib.util,json,unittest
from pathlib import Path
H=Path(__file__).resolve().parent;sp=importlib.util.spec_from_file_location('batch',H/'derive_batch.py');m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m)
class Batch(unittest.TestCase):
 def test_exact_generic_tables_preserve_all_unchanged_native(self):
  p={'src/lib.rs':m.row(b'native'),'python/old.py':m.row(b'old')};a=dict(p);current={**a,'python/previous.py':m.row(b'prev')};changes={'python/new.py':b'new'};delta,cumulative,after=m.tables(p,a,current,changes);self.assertEqual(set(delta),{'python/previous.py','python/new.py'});self.assertEqual(after['src/lib.rs'],p['src/lib.rs']);self.assertEqual(delta,cumulative)
 def test_gate_normalization_is_one_literal_and_breaks_hash_cycle(self):
  raw=b'AUTHORITY_SHA256=None\n';bound=b'AUTHORITY_SHA256="'+b'a'*64+b'"\n';self.assertEqual(m.normalize(raw),m.normalize(bound));d,c,a=m.tables({}, {}, {},{m.GATE:raw});self.assertEqual(a[m.GATE]['bytes'],len(bound));self.assertNotIn('sha256',a[m.GATE]);self.assertIn('normalized_sha256',a[m.GATE])
 def test_duplicate_gate_literal_refuses(self):
  with self.assertRaisesRegex(ValueError,'ONE_AUTHORITY_PIN'):m.normalize(b'AUTHORITY_SHA256=None\nAUTHORITY_SHA256=None\n')
 def test_actual_draft_retains_old_authority_and_no_consent(self):
  d=json.loads((H/'model-only-draft-v1/derivation.json').read_bytes());self.assertEqual(d['authority_draft']['status'],'DRAFT_NOT_APPROVED');self.assertIn('ACTUAL_USER_CAP_CONSENT',d['pending']);self.assertIsNone(d['cap_proposal']);self.assertFalse(d['native_rebuild_required']);self.assertEqual(d['preserved_old_authority']['sha256'],'2b368caa28c9845f283e77c4222f54b1ffc72c2846ffc436c02418d63ef870ca');self.assertEqual(set(d['exact_current_to_staged']),m.MODEL_PATHS|{m.GATE})
 def test_actual_staged_gate_changes_only_paths_and_pin(self):
  root=next(p for p in H.parents if(p/'python/record_command.py').is_file());old=(root/m.GATE).read_bytes();new=(H/'model-only-draft-v1/staged'/m.GATE).read_bytes();sp=importlib.util.spec_from_file_location('oldgate',root/m.GATE);g=importlib.util.module_from_spec(sp);sp.loader.exec_module(g);expected=m.normalize(old)
  for before,after in {m.OLD_AUTH:m.NEW_BASE+'/native-transition-authority-v2.json',g.CANDIDATE_PATH:m.NEW_BASE+'/source-transition-candidate-v2.json',g.REVIEW_PATH:m.NEW_BASE+'/source-transition-root-review-v2.json'}.items():expected=expected.replace(before.encode(),after.encode())
  self.assertEqual(new,expected);self.assertEqual(hashlib.sha256((root/m.OLD_AUTH).read_bytes()).hexdigest(),'2b368caa28c9845f283e77c4222f54b1ffc72c2846ffc436c02418d63ef870ca')
if __name__=='__main__':unittest.main()
