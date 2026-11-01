"""Actual __main__ branches; only native prepare/execute bodies are synthetic seams."""
import json,subprocess,sys,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
class CLI(unittest.TestCase):
 def run_cli(self,root,args):
  code='''import ast,sys,json
from pathlib import Path
source=Path(SOURCE);root=Path(ROOT);tree=ast.parse(source.read_text())
for node in tree.body:
 if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name) and node.targets[0].id=='HERE':node.value=ast.parse('Path('+repr(str(root))+')',mode='eval').body
 if isinstance(node,ast.FunctionDef) and node.name=='prepare':node.body=ast.parse("return {'root':str(root),'block':block,'limit':limit,'synthetic':True}").body
 if isinstance(node,ast.FunctionDef) and node.name=='execute':node.body=ast.parse("return {'root':str(root),'subject':subject,'review':review,'synthetic':True}").body
ast.fix_missing_locations(tree);sys.argv=[str(source),*ARGS];exec(compile(tree,'<actual-cli-native-bodies-mocked>','exec'),{'__name__':'__main__','__file__':str(source)})
'''.replace('SOURCE',repr(str(HERE/'runner.py'))).replace('ROOT',repr(str(root))).replace('ARGS',repr(args))
  return subprocess.run([sys.executable,'-B','-c',code],capture_output=True,text=True)
 def test_prepare_main_writes_encoded_canonical_subject(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();result=self.run_cli(root,['prepare','--root',str(root),'--block','overhead','--limit','7','--output','subject.json']);self.assertEqual(result.returncode,0,result.stderr);value={'root':str(root),'block':'overhead','limit':7,'synthetic':True};self.assertEqual((root/'subject.json').read_bytes(),(json.dumps(value,sort_keys=True,indent=2)+'\n').encode())
   again=self.run_cli(root,['prepare','--root',str(root),'--block','overhead','--limit','7','--output','subject.json']);self.assertNotEqual(again.returncode,0);self.assertEqual(json.loads((root/'subject.json').read_bytes()),value)
 def test_execute_main_parses_root_subject_review_exactly(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();subject=root/'subject.json';review=root/'review.json';subject.write_text('{"synthetic_subject":"faults"}');review.write_text('{"synthetic_review":"only"}');result=self.run_cli(root,['execute','--root',str(root),'--subject',str(subject),'--review',str(review)]);self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(json.loads(result.stdout),{'root':str(root),'subject':{'synthetic_subject':'faults'},'review':{'synthetic_review':'only'},'synthetic':True})
 def test_namespace_parser_and_traversal_refuse(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();result=self.run_cli(root,['prepare','--root',str(root),'--block','calibration','--limit','1','--output','subject.json']);self.assertNotEqual(result.returncode,0);self.assertFalse((root/'subject.json').exists());result=self.run_cli(root,['prepare','--root',str(root),'--block','faults','--limit','1','--output','../escaped-subject.json']);self.assertNotEqual(result.returncode,0);self.assertFalse((root.parent/'escaped-subject.json').exists())
if __name__=='__main__':unittest.main()
