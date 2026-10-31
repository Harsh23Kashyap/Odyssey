"""Actual writes/locks only in synthetic temporary roots."""
import ast,json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import tool as t
import test_tool
HERE=Path(__file__).resolve().parent
class Safety(unittest.TestCase):
 def setUp(self):
  floor=patch.object(t,'MIN',128*1024**2);floor.start();self.addCleanup(floor.stop)
 def test_metadata_exact_margin_and_budget_boundary(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();path=root/'meta.json';value={'x':'bounded'};size=len(t.encoded(value));initial=0
   def available():return t.MIN+t.MARGIN+size-sum(p.stat().st_size for p in root.iterdir()if p.is_file())
   t.meta(path,value,available);self.assertEqual(available(),t.MIN+t.MARGIN)
   with self.assertRaisesRegex(ValueError,'METADATA_HEADROOM'):t.meta(root/'next.json',{},available)
   with patch.object(t,'METADATA_CAP',size):
    with self.assertRaisesRegex(ValueError,'METADATA_BUDGET'):t.meta(root/'third.json',{},lambda:t.MIN+t.MARGIN+1000)
 def test_pack_intent_durable_before_interruption(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();plan=test_tool.Tool().fixture(root);out=root/'archive'
   with patch.object(t.BoundedWriter,'write',side_effect=KeyboardInterrupt('synthetic pack interruption')):
    with self.assertRaises(KeyboardInterrupt):t.pack(root,plan,out,test_tool.Tool().free,inspection=lambda *x:{'reference_hits':[],'compiler_or_linker_live':False,'selected_open_files':0,'git_tracked_selected_files':0})
   self.assertTrue((out/'pack-intent.json').exists());self.assertTrue((out/'archive-failure.json').exists());self.assertFalse((out/'archive-receipt.json').exists());self.assertTrue(all((root/r['path']).exists()for r in plan['files']))
 def test_changed_liveness_or_reference_before_later_unlink_stops(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();plan,out,rr,review=test_tool.Tool().prepare(root);calls=[]
   def inspection(*args):
    calls.append(1);return {}if len(calls)<3 else {'new_reference':'unknown'}
   with self.assertRaisesRegex(ValueError,'REFERENCE_OR_LIVENESS_CHANGED'):t.reclaim(root,plan,rr,review,root/'transaction',inspection=inspection,liveness=lambda *x:None)
   self.assertFalse((root/plan['files'][0]['path']).exists());self.assertTrue(all((root/r['path']).exists()for r in plan['files'][1:]))
 def test_fresh_reference_hit_change_and_plan_mutation_refused(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();plan=test_tool.Tool().fixture(root);scope=root/'scope';scope.mkdir();hit=scope/'known.json';hit.write_text(json.dumps({'sha256':plan['files'][0]['sha256']}));known=t.ref(root,hit);plan['reference_matches']=[{'metadata_ref':known}];plan['reference_scan_scopes']=['scope']
   def command(args,**kwargs):
    if args[0]=='rg':return type('Result',(),{'returncode':0,'stderr':'','stdout':str(hit)+'\n'})()
    return type('Result',(),{'returncode':1 if args[0].endswith('lsof')else 0,'stderr':'','stdout':''})()
   with patch.object(t.subprocess,'run',side_effect=command):
    self.assertEqual(len(t.fresh_inspection(root,plan,[])['reference_hits']),1);hit.write_text(json.dumps({'sha256':plan['files'][0]['sha256'],'changed':True}))
    with self.assertRaisesRegex(ValueError,'NEW_OR_CHANGED_REFERENCE_HIT'):t.fresh_inspection(root,plan,[])
   fake=root/'fake-plan';fake.mkdir();(fake/'inventory.json').write_text('{}')
   with patch.object(t,'PLAN',fake),patch.object(t,'PLAN_SHA','0'*64):
    with self.assertRaisesRegex(ValueError,'PINNED_PLAN_CHANGED'):t.load_plan()
 def test_absolute_relative_unknown_reference_detected_without_sha(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();plan=test_tool.Tool().fixture(root)
   # Use the same target/debug scope as the real source plan.
   for row in plan['files']:
    before=root/row['path'];after=root/'target/debug'/before.name;after.parent.mkdir(parents=True,exist_ok=True);before.rename(after);row['path']=str(after.relative_to(root));row['stat']=t.state(after)
   scope=root/'scope';scope.mkdir();hit=scope/'new.json';plan['reference_scan_scopes']=['scope']
   def command(args,**kwargs):
    if args[0]=='rg':return type('R',(),{'returncode':0,'stderr':'','stdout':str(hit)+'\n'})()
    return type('R',(),{'returncode':1 if args[0].endswith('lsof')else 0,'stderr':'','stdout':''})()
   for value in (str(root/plan['files'][0]['path']),plan['files'][0]['path']):
    hit.write_text(json.dumps({'absolute_or_relative_path_only':value}))
    with patch.object(t.subprocess,'run',side_effect=command):
     with self.assertRaisesRegex(ValueError,'NEW_OR_CHANGED_REFERENCE_HIT'):t.fresh_inspection(root,plan,[])
   selected={root/r['path']for r in plan['files']};self.assertFalse(t.matches_selected_reference(root,hit,'/outside/target/debug/bin0',selected));self.assertTrue(t.matches_selected_reference(root,hit,str(root/'target/debug/../debug/bin0'),selected))
 def test_original_capture_owner_relative_contexts_normalize_exactly(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();capture=root/'campaign/capture-v10';metadata=capture/'evidence/proof.json';selected={root/'campaign/cloudwatch-only-v1/target/debug/bin'}
   with patch.object(t,'REPO',root),patch.object(t,'CAPTURE',capture):
    for value in ('campaign/cloudwatch-only-v1/target/debug/bin','cloudwatch-only-v1/target/debug/bin','../cloudwatch-only-v1/target/debug/bin'):
     self.assertTrue(t.matches_selected_reference(root,metadata,value,selected),value)
    self.assertFalse(t.matches_selected_reference(root,metadata,'../../outside/target/debug/bin',selected))
 def test_declared_census_cap_covers_recorded_corpus_without_scope_exemption(self):
  plan=json.loads((t.PLAN/'files.json').read_bytes());self.assertEqual(plan['reference_matching_json_bytes_read'],276600655);self.assertEqual(plan['reference_matching_json_files'],768);self.assertGreater(t.CENSUS_BYTES_CAP,276600655);self.assertGreater(t.CENSUS_FILES_CAP,768);self.assertEqual(t.CENSUS_BYTES_CAP,512*1024**2);self.assertEqual(len(plan['reference_scan_scopes']),33)
 def test_actual_cli_pack_entry_uses_native_lock_under_temporary_write_guard(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();(root/'evidence/locks').mkdir(parents=True);source=HERE/'tool.py'
   code='''import ast,sys,os
from pathlib import Path
root=Path(ROOT_LITERAL);sys.path.insert(0,PYTHON_LITERAL)
def guard(event,args):
 if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
  p=Path(os.fsdecode(args[0])).absolute();mode=args[1];flags=args[2];writing=(isinstance(mode,str) and any(x in mode for x in 'wax+')) or bool(flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC))
  if writing and p.is_relative_to(root) and not(p==root/'evidence/locks/campaign.lock' or p.is_relative_to(root/'output')):raise RuntimeError('TEST_WRITE_DENIED')
sys.addaudithook(guard);source=Path(SOURCE_LITERAL);tree=ast.parse(source.read_text())
for node in tree.body:
 if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name) and node.targets[0].id in ('CAPTURE','REPO'):node.value=ast.parse('Path('+repr(str(root))+')',mode='eval').body
 if isinstance(node,ast.FunctionDef) and node.name=='load_plan':node.body=ast.parse('return {}').body
 if isinstance(node,ast.FunctionDef) and node.name=='_pack':node.body=ast.parse("assert (root/'evidence/locks/campaign.lock').is_file();out.mkdir();(out/'main-reached').write_text('yes');return {'test':'main seam'}").body
ast.fix_missing_locations(tree);sys.argv=[str(source),'archive','--output',str(root/'output')];exec(compile(tree,'<actual-cli-with-test-roots-and-inner-body>','exec'),{'__name__':'__main__','__file__':str(source)});assert (root/'output/main-reached').read_text()=='yes'
'''.replace('ROOT_LITERAL',repr(str(root))).replace('PYTHON_LITERAL',repr(str(t.CAPTURE/'python'))).replace('SOURCE_LITERAL',repr(str(source)))
   child=subprocess.run([sys.executable,'-B','-c',code],capture_output=True,text=True);self.assertEqual(child.returncode,0,child.stderr)
if __name__=='__main__':unittest.main()
