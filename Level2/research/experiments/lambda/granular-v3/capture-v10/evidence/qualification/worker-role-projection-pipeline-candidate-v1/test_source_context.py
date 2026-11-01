"""Native full body guard + exact 8fe core on tiny fixture; no real authority/proof."""
import hashlib,json,tempfile,unittest
from pathlib import Path
import install_context
REAL=Path(__file__).resolve().parents[3]
class SourceContext(unittest.TestCase):
 def fixture(self,root):
  protocol=install_context.protocol(REAL);core=protocol.core;artifacts=[];rows=[]
  for name in ['python/worker_roles.py','python/calibration_epoch_admission.py','python/calibration_epoch_auditor_contract.json','python/calibration_epoch_auditor_review.json','src/lib.rs']:
   file=root/name;file.parent.mkdir(parents=True,exist_ok=True);file.write_bytes(('original:'+name).encode());h=core.sha(file.read_bytes());archive=root/'evidence/source/objects'/h;archive.parent.mkdir(parents=True,exist_ok=True);archive.write_bytes(file.read_bytes());artifacts.append({'path':name,'bytes':file.stat().st_size,'sha256':h,'archived_path':str(archive.relative_to(root))})
   if name.startswith('python/'):
    candidate=root/'packet'/name;candidate.parent.mkdir(parents=True,exist_ok=True);candidate.write_bytes(('after:'+name).encode());rows.append({'operation':'REPLACE','target':name,'before_expected':core.reference(root,file),'after_candidate_ref':core.reference(root,candidate)})
  freeze=root/'evidence/source/freeze.json';freeze.write_bytes(json.dumps({'artifacts':artifacts}).encode());reference=core.reference(root,freeze);context={'original_freeze_ref':reference,'source_freeze_sha256':reference['sha256']};return protocol,context,rows,artifacts
 def test_partial_four_before_after_allowed_and_unknown_changes_refuse(self):
  for mutation in ('none','native','archive','namespace','foreign-target'):
   with self.subTest(mutation=mutation),tempfile.TemporaryDirectory()as t:
    root=Path(t).resolve();p,c,rows,items=self.fixture(root);p.core.atomic_replace(root,rows[0]['target'],p.core.checked(root,rows[0]['after_candidate_ref']),0o644)
    if mutation=='native':(root/'src/lib.rs').write_bytes(b'unreviewed native')
    elif mutation=='archive':(root/items[0]['archived_path']).write_bytes(b'changed archive')
    elif mutation=='namespace':(root/'src/new.rs').write_bytes(b'new native')
    elif mutation=='foreign-target':(root/rows[1]['target']).write_bytes(b'foreign')
    if mutation=='none':self.assertEqual(p.validate_original_source_transaction(root,c,rows)['transaction_targets'],4)
    else:
     with self.assertRaises(ValueError):p.validate_original_source_transaction(root,c,rows)
 def test_real_core_four_write_source_guard_before_terminal_and_rollback(self):
  from unittest.mock import patch
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();p,context,rows,_=self.fixture(root);original=p.core.snapshot;calls=[]
   def guarded(selected,paths):calls.append(True);p.validate_original_source_transaction(selected,context,rows);return original(selected,paths)
   with patch.object(p.core,'snapshot',side_effect=guarded):result=p.core.transaction(root,rows,{}, {'synthetic_authority_only':True})
   self.assertEqual(result['operations'],4);self.assertGreaterEqual(len(calls),2)
   with self.assertRaises(ValueError):p.core.transaction(root,rows,{}, {'synthetic_authority_only':True},resume=result['transaction'].split('/')[-1])
if __name__=='__main__':unittest.main()
