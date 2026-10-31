"""Real CLI pack/reclaim engine; synthetic plan and host process probes only."""
import json,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import tool as t
import test_tool
HERE=Path(__file__).resolve().parent
class CLI(unittest.TestCase):
 def child(self,root,plan,args):
  source=HERE/'tool.py'
  code='''import ast,json,subprocess,sys
from pathlib import Path
root=Path(ROOT_VALUE);sys.path.insert(0,NATIVE_PYTHON);plan=json.loads(PLAN_VALUE);original=subprocess.run
def probes(args,**kwargs):
 if args[0] in ('/bin/ps','/usr/sbin/lsof','git'):return type('Probe',(),{'returncode':1 if args[0]=='/usr/sbin/lsof'else 0,'stderr':'','stdout':''})()
 return original(args,**kwargs)
subprocess.run=probes;source=Path(SOURCE_VALUE);tree=ast.parse(source.read_text())
for node in tree.body:
 if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
  if node.targets[0].id in ('CAPTURE','REPO'):node.value=ast.parse('Path('+repr(str(root))+')',mode='eval').body
  elif node.targets[0].id=='PLAN':node.value=ast.parse('Path('+repr(str(root/'plan'))+')',mode='eval').body
 if isinstance(node,ast.FunctionDef) and node.name=='load_plan':node.body=ast.parse('return plan').body
ast.fix_missing_locations(tree);sys.argv=[str(source),*ARGS_VALUE];exec(compile(tree,'<actual-cli-synthetic-plan-host-probes-only>','exec'),{'__name__':'__main__','__file__':str(source),'plan':plan})
'''.replace('ROOT_VALUE',repr(str(root))).replace('NATIVE_PYTHON',repr(str(t.CAPTURE/'python'))).replace('PLAN_VALUE',repr(json.dumps(plan))).replace('SOURCE_VALUE',repr(str(source))).replace('ARGS_VALUE',repr(args))
  result=subprocess.run([sys.executable,'-B','-c',code],capture_output=True,text=True);self.assertEqual(result.returncode,0,result.stderr)
 def test_cli_archive_then_reclaim_real_self_reference_census(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();plan=test_tool.Tool().fixture(root);scope=root/'scope';scope.mkdir();plan['reference_scan_scopes']=['scope'];(root/'plan').mkdir();(root/'plan/inventory.json').write_text('{"files":[]}');out=scope/'archive'
   self.child(root,plan,['archive','--output',str(out)])
   receipt_ref=t.ref(root,out/'archive-receipt.json');review={'status':'ROOT_APPROVED_EXACT_EIGHT_OLD_HOST_RECLAIM','archive_receipt_ref':receipt_ref,'selected_paths':[r['path']for r in plan['files']],'tool_sha256':t.sha(HERE/'tool.py')};t.create(scope/'review.json',review);t.create(scope/'receipt.ref.json',receipt_ref);t.create(scope/'review.ref.json',t.ref(root,scope/'review.json'))
   self.child(root,plan,['reclaim','--archive-receipt-ref',str(scope/'receipt.ref.json'),'--root-review-ref',str(scope/'review.ref.json'),'--transaction',str(scope/'transaction')])
   self.assertTrue(all(not(root/r['path']).exists()for r in plan['files']));self.assertTrue((out/'archive.tar.gz').exists());self.assertTrue((scope/'transaction/terminal.json').exists())
 def test_changed_pack_intent_or_sibling_index_refused(self):
  for mode in ('intent','index'):
   with self.subTest(mode=mode),tempfile.TemporaryDirectory()as tmp:
    root=Path(tmp).resolve();plan,out,rr,review=test_tool.Tool().prepare(root);receipt=json.loads((root/rr['path']).read_bytes());path=out/('pack-intent.json'if mode=='intent'else 'index.json');value=json.loads(path.read_bytes());value['unexpected']='tampered';path.write_text(json.dumps(value))
    with self.assertRaises(ValueError):t.reclaim(root,plan,rr,review,root/'tx',inspection=lambda *x:{},liveness=lambda *x:None)
    self.assertTrue(all((root/r['path']).exists()for r in plan['files']))
if __name__=='__main__':unittest.main()
