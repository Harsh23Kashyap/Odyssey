"""Real CLI pack/reclaim engine; synthetic plan and host process probes only."""
import json,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import tool as t
import test_tool
HERE=Path(__file__).resolve().parent
class CLI(unittest.TestCase):
 def setUp(self):
  floor=patch.object(t,'MIN',128*1024**2);floor.start();self.addCleanup(floor.stop)
 def child(self,root,plan,args):
  source=HERE/'tool.py'
  for version in ('v3','v4','v5'):
   target=root/'evidence/qualification'/('old-host-debug-lossless-reclaim-tool-'+version)/'tool.py';target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((t.CAPTURE/'evidence/qualification'/('old-host-debug-lossless-reclaim-tool-'+version)/'tool.py').read_bytes())
  code='''import ast,json,subprocess,sys
from pathlib import Path
root=Path(ROOT_VALUE);sys.path.insert(0,NATIVE_PYTHON);plan=json.loads(PLAN_VALUE);original=subprocess.run
def probes(args,**kwargs):
 if args[0] in ('/bin/ps','/usr/sbin/lsof','git'):return type('Probe',(),{'returncode':1 if args[0]=='/usr/sbin/lsof'else 0,'stderr':'','stdout':''})()
 return original(args,**kwargs)
subprocess.run=probes;source=Path(SOURCE_VALUE);tree=ast.parse(source.read_text())
for node in tree.body:
 if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
  if node.targets[0].id=='MIN':node.value=ast.Constant(128*1024**2)
  elif node.targets[0].id in ('CAPTURE','REPO'):node.value=ast.parse('Path('+repr(str(root))+')',mode='eval').body
  elif node.targets[0].id=='PLAN':node.value=ast.parse('Path('+repr(str(root/'plan'))+')',mode='eval').body
 if isinstance(node,ast.FunctionDef) and node.name=='load_plan':node.body=ast.parse('return plan').body
ast.fix_missing_locations(tree);sys.argv=[str(source),*ARGS_VALUE];exec(compile(tree,'<actual-cli-synthetic-plan-host-probes-only>','exec'),{'__name__':'__main__','__file__':str(source),'plan':plan})
'''.replace('ROOT_VALUE',repr(str(root))).replace('NATIVE_PYTHON',repr(str(t.CAPTURE/'python'))).replace('PLAN_VALUE',repr(json.dumps(plan))).replace('SOURCE_VALUE',repr(str(source))).replace('ARGS_VALUE',repr(args))
  result=subprocess.run([sys.executable,'-B','-c',code],capture_output=True,text=True);self.assertEqual(result.returncode,0,result.stderr)
 def test_cli_archive_then_reclaim_real_self_reference_census(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();plan=test_tool.Tool().fixture(root);scope=root/'scope';scope.mkdir();plan['reference_scan_scopes']=['scope'];(root/'plan').mkdir();(root/'plan/inventory.json').write_text('{"files":[]}');out=scope/'archive'
   self.child(root,plan,['archive','--output',str(out)])
   receipt_ref=t.ref(root,out/'archive-receipt.json');review={'independent_assessment_ref':test_tool.assessment(root,plan,out,receipt_ref),'status':'ROOT_APPROVED_EXACT_EIGHT_OLD_HOST_RECLAIM','archive_receipt_ref':receipt_ref,'selected_paths':[r['path']for r in plan['files']],'tool_sha256':t.sha(HERE/'tool.py')};t.create(scope/'review.json',review);t.create(scope/'receipt.ref.json',receipt_ref);t.create(scope/'review.ref.json',t.ref(root,scope/'review.json'))
   self.child(root,plan,['reclaim','--archive-receipt-ref',str(scope/'receipt.ref.json'),'--root-review-ref',str(scope/'review.ref.json'),'--transaction',str(scope/'transaction')])
   self.assertTrue(all(not(root/r['path']).exists()for r in plan['files']));self.assertTrue((out/'archive.tar.gz').exists());self.assertTrue((scope/'transaction/terminal.json').exists())
 def test_cli_second_review_binds_both_historical_reviews_failed_action_and_assessment(self):
  import sys,subprocess
  sys.path.insert(0,str(t.CAPTURE/'python'));import actions
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();plan=test_tool.Tool().fixture(root)
   for row in plan['files']:
    source=root/row['path'];target=root/'target/debug'/source.name;target.parent.mkdir(parents=True,exist_ok=True);source.rename(target);row['path']=str(target.relative_to(root));row['stat']=t.state(target)
   scope=root/'scope';scope.mkdir();plan['reference_scan_scopes']=['scope'];(root/'plan').mkdir();(root/'plan/inventory.json').write_text('{"files":[]}');out=scope/'archive';self.child(root,plan,['archive','--output',str(out)])
   rr=t.ref(root,out/'archive-receipt.json');ar=test_tool.assessment(root,plan,out,rr);independent=scope/'independent-assessment.json';independent.write_bytes((root/ar['path']).read_bytes());ar=t.ref(root,independent);paths=[r['path']for r in plan['files']];reviews=[]
   for version in ('v3','v4','v5'):
    old={'status':'ROOT_APPROVED_EXACT_EIGHT_OLD_HOST_RECLAIM','archive_receipt_ref':rr,'independent_assessment_ref':ar,'selected_paths':paths,'tool_sha256':t.sha(root/'evidence/qualification'/('old-host-debug-lossless-reclaim-tool-'+version)/'tool.py')};path=scope/('old-review-'+version+'.json');t.create(path,old);reviews.append(t.ref(root,path))
   t.create(scope/'receipt.ref.json',rr);t.create(scope/'old-review.ref.json',reviews[0]);argv=['python3','-B',str(root/'evidence/qualification/old-host-debug-lossless-reclaim-tool-v3/tool.py'),'reclaim','--archive-receipt-ref',str(scope/'receipt.ref.json'),'--root-review-ref',str(scope/'old-review.ref.json'),'--transaction',str(root/'failed-transaction')]
   def fail(directory):
    from unittest.mock import patch
    with patch.object(actions.subprocess,'run',return_value=type('Done',(),{'returncode':1})()):actions.subprocess_checked(argv,root,directory)
   try:actions.run_action(root,'engineering-command',argv,fail,why='SYNTHETIC failed historical review provenance fixture')
   except subprocess.CalledProcessError:pass
   terminal=next((root/'evidence/actions').glob('*/terminal.json'));review={'status':'ROOT_APPROVED_EXACT_EIGHT_OLD_HOST_RECLAIM','archive_receipt_ref':rr,'independent_assessment_ref':ar,'selected_paths':paths,'tool_sha256':t.sha(HERE/'tool.py'),'superseded_review_refs':reviews,'failed_action_terminal_ref':t.ref(root,terminal)};t.create(scope/'current-review.json',review);t.create(scope/'current-review.ref.json',t.ref(root,scope/'current-review.json'))
   self.child(root,plan,['reclaim','--archive-receipt-ref',str(scope/'receipt.ref.json'),'--root-review-ref',str(scope/'current-review.ref.json'),'--transaction',str(scope/'transaction')]);self.assertTrue(all(not(root/r['path']).exists()for r in plan['files']))
 def test_independent_assessment_semantic_tamper_refused_before_unlink(self):
  for field in ('archive_ref','pack_intent_ref','decoded','selected_paths'):
   with self.subTest(field=field),tempfile.TemporaryDirectory()as tmp:
    root=Path(tmp).resolve();plan,out,rr,review_ref=test_tool.Tool().prepare(root);review=json.loads((root/review_ref['path']).read_bytes());ar=review['independent_assessment_ref'];assessment=json.loads((root/ar['path']).read_bytes())
    if field=='decoded':assessment[field]['unique_payloads']=7
    elif field=='selected_paths':assessment[field]=assessment[field][:-1]
    else:assessment[field]['sha256']='0'*64
    (root/ar['path']).write_text(json.dumps(assessment));review['independent_assessment_ref']=t.ref(root,root/ar['path']);(root/review_ref['path']).write_text(json.dumps(review));review_ref=t.ref(root,root/review_ref['path'])
    with self.assertRaises(ValueError):t.reclaim(root,plan,rr,review_ref,root/'transaction',inspection=lambda *x:{},liveness=lambda *x:None)
    self.assertTrue(all((root/row['path']).exists()for row in plan['files']))
 def test_changed_pack_intent_or_sibling_index_refused(self):
  for mode in ('intent','index'):
   with self.subTest(mode=mode),tempfile.TemporaryDirectory()as tmp:
    root=Path(tmp).resolve();plan,out,rr,review=test_tool.Tool().prepare(root);receipt=json.loads((root/rr['path']).read_bytes());path=out/('pack-intent.json'if mode=='intent'else 'index.json');value=json.loads(path.read_bytes());value['unexpected']='tampered';path.write_text(json.dumps(value))
    with self.assertRaises(ValueError):t.reclaim(root,plan,rr,review,root/'tx',inspection=lambda *x:{},liveness=lambda *x:None)
    self.assertTrue(all((root/r['path']).exists()for r in plan['files']))
if __name__=='__main__':unittest.main()
