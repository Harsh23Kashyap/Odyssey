import importlib.util,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;s=importlib.util.spec_from_file_location('zero_v2',H/'renew_zero.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class ReserveGuard(unittest.TestCase):
 def config(self):return {'campaign_id':'ISOLATED_TEST_FIXTURE','related_campaign_roots':[],'attempt_ceiling':15584,'blocks':{'readiness':{'cells':1,'cap':2},'reserve':{'cells':1,'cap':2}}}
 def test_native_budget_counts_ordinary_and_absent_reserve_genuinely(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();ordinary=m.controller.ledger_path(root,'readiness');ordinary.parent.mkdir(parents=True);ordinary.write_text(json.dumps({'record_type':'DISPATCH','attempt_id':'fixture'})+'\n')
   with patch.object(m,'ROOT',root),m.reserve_guards(self.config()):
    result=m.controller.shared_budget_summary(root,self.config())
   self.assertEqual(result['query_dispatches'],1);self.assertEqual(result['blocks']['reserve']['dispatches'],0)
 def test_existing_reserve_refused_without_open(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();reserve=m.controller.ledger_path(root,'reserve');reserve.parent.mkdir(parents=True);reserve.write_text('synthetic fixture, never read')
   old_io=m.io.open;opened=[]
   def spy(file,*args,**kwargs):opened.append(os.fspath(file));return old_io(file,*args,**kwargs)
   with patch.object(m,'ROOT',root),patch.object(m.io,'open',side_effect=spy):
    with self.assertRaisesRegex(RuntimeError,'EXISTING_LEDGER_REFUSED'):
     with m.reserve_guards(self.config()):m.controller.shared_budget_summary(root,self.config())
   self.assertNotIn(str(reserve),opened)
 def test_related_reserve_symlink_refused_metadata_only(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();other=root/'other';other.mkdir();target=root/'target';target.write_text('fixture');reserve=m.controller.ledger_path(other,'reserve');reserve.parent.mkdir(parents=True);reserve.symlink_to(target)
   cfg=self.config();cfg['related_campaign_roots']=['other']
   with patch.object(m,'ROOT',root):
    with self.assertRaisesRegex(ValueError,'SYMLINK_REFUSED'):
     with m.reserve_guards(cfg):self.fail('guard must refuse before budget')
 def test_race_creation_cannot_be_opened_by_native_budget(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();reserve=m.controller.ledger_path(root,'reserve');reserve.parent.mkdir(parents=True);original_open=os.open
   with patch.object(m,'ROOT',root):
    with self.assertRaisesRegex(RuntimeError,'READABLE_REFUSED|EXISTING_LEDGER_REFUSED'):
     with m.reserve_guards(self.config()):
      # Simulate another process creating an empty ledger after preflight metadata.
      fd=original_open(reserve,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
      m.controller.shared_budget_summary(root,self.config())
 def test_direct_content_access_and_alias_count_are_refused(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();reserve=m.controller.ledger_path(root,'reserve')
   with patch.object(m,'ROOT',root),m.reserve_guards(self.config()):
    with self.assertRaisesRegex(RuntimeError,'CONTENT_OPEN_REFUSED'):reserve.open('rb')
    with self.assertRaisesRegex(RuntimeError,'CONTENT_OPEN_REFUSED'):open(reserve,'rb')
    with self.assertRaisesRegex(RuntimeError,'CONTENT_OPEN_REFUSED'):os.open(reserve,os.O_RDONLY)
if __name__=='__main__':unittest.main()
