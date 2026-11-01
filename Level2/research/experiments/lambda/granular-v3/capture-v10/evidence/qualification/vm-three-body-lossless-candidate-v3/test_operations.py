import importlib.util,tempfile,unittest,json,sys,subprocess
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('vm_operations',H/'operations.py');o=importlib.util.module_from_spec(s);s.loader.exec_module(o)
class Operations(unittest.TestCase):
 def test_exact_plan_review_ref_and_tamper(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();here=root/'tool';here.mkdir();(here/'preserve.py').write_bytes((H/'preserve.py').read_bytes());(here/'operations.py').write_bytes((H/'operations.py').read_bytes());plan=root/'plan.json';plan.write_text(json.dumps({'compressed_spool_cap':o.p.SPOOL_CAP,'metadata_reserve_bytes':o.p.META_RESERVE,'worker_floor_bytes':o.p.WORKER_MIN}));review={'status':'ROOT_APPROVED_EXACT_THREE_VM_ARCHIVE_ONLY','plan_ref':o.p.ref(root,plan),'preserve_tool_ref':o.p.ref(root,here/'preserve.py'),'operations_tool_ref':o.p.ref(root,here/'operations.py'),'temporary_spool_below_worker_floor':True,'compressed_spool_cap':o.p.SPOOL_CAP,'metadata_reserve_bytes':o.p.META_RESERVE,'worker_floor_bytes':o.p.WORKER_MIN};rp=root/'review.json'
   with patch.object(o,'ROOT',root),patch.object(o,'HERE',here),patch.object(o,'__file__',str(here/'operations.py')),patch.object(o,'tools',return_value=()):
    rp.write_text(json.dumps(review));self.assertEqual(o.reviewed('plan.json',o.p.digest(plan),'review.json',review['status'])[0],json.loads(plan.read_bytes()))
    for key in ['status','plan_ref','preserve_tool_ref','operations_tool_ref','temporary_spool_below_worker_floor','compressed_spool_cap','metadata_reserve_bytes','worker_floor_bytes']:
     bad=dict(review);bad[key]=None;rp.write_text(json.dumps(bad))
     with self.assertRaises(ValueError):o.reviewed('plan.json',o.p.digest(plan),'review.json',review['status'])
 def test_actual_cli_missing_review_fails_before_root_proof(self):
  for stage in ['archive','offload','reclaim']:
   with tempfile.TemporaryDirectory()as t:
    r=subprocess.run([sys.executable,'-B',str(H/'operations.py'),stage],cwd=t,capture_output=True,text=True);self.assertNotEqual(r.returncode,0);self.assertIn('EXACT_PLAN_REVIEW_REQUIRED',r.stderr);self.assertFalse(list(Path(t).iterdir()))
 def test_backing_chain_base_and_overlay_guards(self):
  from types import SimpleNamespace
  p=o.p
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();headers={}
   for name in p.PATHS:
    if name==p.PATHS[2]:v={'format':'raw'}
    else:v={'format':'qcow2','backing-filename':str(root/p.PATHS[2]),'dirty-flag':False,'format-specific':{'data':{'corrupt':False}}}
    headers[name]=v
   def run(args,**kw):name=str(Path(args[-1]).relative_to(root));return SimpleNamespace(returncode=0,stderr='',stdout=json.dumps(headers[name]))
   plan={'qemu_headers':json.loads(json.dumps(headers))}
   with patch.object(p.subprocess,'run',side_effect=run):
    p.backing(root,plan);headers[p.PATHS[2]]['backing-filename']='unknown'
    with self.assertRaises(ValueError):p.backing(root,plan)
 def test_source_destructive_order_and_no_fake_admission(self):
  source=(H/'operations.py').read_text();self.assertLess(source.index("'ACTUAL_INDEPENDENT_RESTORE_PROOF_REQUIRED'"),source.index('path.unlink()'));self.assertLess(source.index("'GENUINE_REMOTE_RECEIPT_STDOUT_JOIN'"),source.index('path.unlink()'));self.assertIn("'PARTIAL_RECLAIM_REQUIRES_MANUAL_REVIEW'",source);self.assertIn("'dispatch_admitted':False",source);self.assertNotIn('invoke(',source);self.assertNotIn('delete_object(',source)
if __name__=='__main__':unittest.main()
