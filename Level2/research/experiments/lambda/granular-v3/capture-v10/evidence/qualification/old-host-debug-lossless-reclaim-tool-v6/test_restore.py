"""Tiny synthetic8files, reduced test-only floors; no actualarchive/rootlock."""
import json,types,unittest,tempfile
from pathlib import Path
from unittest.mock import patch
import tool as t
import test_tool
class Restore(unittest.TestCase):
 def setup(self,root):
  with patch.object(t,'MIN',128*1024**2):plan,out,rr,review=test_tool.Tool().prepare(root)
  value=json.loads((root/review['path']).read_bytes());value['restore_headroom_policy_sha256']=t.RESTORE_POLICY_SHA;(root/review['path']).write_text(json.dumps(value));return plan,rr,t.ref(root,root/review['path'])
 def run_case(self,root,plan,rr,review,space,gain=8192,crash=False):
  def after(path):
   space[0]+=gain
   if crash:raise KeyboardInterrupt('syntheticafterunlink')
  with patch.object(t,'MIN',1024*1024),patch.object(t,'MARGIN',1024),patch.object(t,'METADATA_CAP',16384),patch.object(t.os,'statvfs',return_value=types.SimpleNamespace(f_bavail=0,f_frsize=1))as v:
   v.side_effect=lambda path:types.SimpleNamespace(f_bavail=space[0],f_frsize=1)
   return t.reclaim(root,plan,rr,review,root/'tx',restore_headroom_only=True,liveness=lambda*x:None,inspection=lambda*x:{'reference_hits':[],'compiler_or_linker_live':False,'selected_open_files':0,'git_tracked_selected_files':0},after_unlink=after)
 def test_below_floor_restore_success_and_no_dispatch_authority(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();plan,rr,rv=self.setup(root);space=[1024*1024-1024];r=self.run_case(root,plan,rr,rv,space);self.assertEqual(r['status'],'EXACT_EIGHT_ABSENT_HEADROOM_RESTORED');self.assertFalse(r['dispatch_authorized']);self.assertTrue(all(not(root/x['path']).exists()for x in plan['files']))
 def test_no_physical_gain_truthful_incomplete(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();plan,rr,rv=self.setup(root);r=self.run_case(root,plan,rr,rv,[1024*1024-1024],gain=0);self.assertEqual(r['status'],'EXACT_EIGHT_ABSENT_HEADROOM_RESTORE_INCOMPLETE');self.assertFalse(r['dispatch_authorized'])
 def test_metadata_exhaustion_and_projected_insufficiency_before_intent(self):
  for space in (100,20000):
   with self.subTest(space=space),tempfile.TemporaryDirectory()as tmp:
    root=Path(tmp).resolve();plan,rr,rv=self.setup(root)
    with self.assertRaises(ValueError):self.run_case(root,plan,rr,rv,[space])
    self.assertFalse((root/'tx/intent.json').exists());self.assertTrue(all((root/x['path']).exists()for x in plan['files']))
 def test_policy_flag_binding_required_and_failure_resume_preserves_archive(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();plan,rr,rv=self.setup(root);space=[1024*1024-1024]
   with self.assertRaises(KeyboardInterrupt):self.run_case(root,plan,rr,rv,space,crash=True)
   self.assertTrue((root/'tx/intent.json').exists());self.assertFalse((root/'tx/terminal.json').exists());r=self.run_case(root,plan,rr,rv,space);self.assertTrue((root/rr['path']).exists());self.assertEqual(r['status'],'EXACT_EIGHT_ABSENT_HEADROOM_RESTORED')
 def test_archive_policy_and_normal_reclaim_floor_unchanged(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();plan,rr,rv=self.setup(root)
   with self.assertRaisesRegex(ValueError,'RESTORE_FLAG_REQUIRED'):t._reclaim(root,plan,rr,rv,root/'tx',liveness=lambda*x:None,inspection=lambda*x:{})

 def test_restore_flag_cannot_change_archive_policy_real_parser(self):
  import subprocess,sys
  with tempfile.TemporaryDirectory()as tmp:
   c=subprocess.run([sys.executable,'-B',t.__file__,'archive','--restore-headroom-only','--output',str(Path(tmp)/'not-created')],capture_output=True,text=True);self.assertNotEqual(c.returncode,0);self.assertIn('RESTORE_RECLAIM_ONLY',c.stderr);self.assertFalse((Path(tmp)/'not-created').exists())
