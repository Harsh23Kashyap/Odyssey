"""Actual audit hook + genuine native campaign_lock, isolated child only."""
import os,subprocess,sys,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
class Guard(unittest.TestCase):
 def child(self,body):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();out=root/'output';out.mkdir();(root/'evidence/locks').mkdir(parents=True)
   prefix=f"import sys;from pathlib import Path;sys.dont_write_bytecode=True;sys.path[:0]=[{str(HERE)!r},{str(ROOT/'python')!r}];from guard import install_guard,locked_entry;root=Path({str(root)!r});out=root/'output';install_guard(root,out)\n"
   result=subprocess.run([sys.executable,'-B','-c',prefix+body],capture_output=True,text=True);self.assertEqual(result.returncode,0,result.stderr)
 def test_native_lock_entry_reaches_main_and_closes_exception_window(self):
  self.child("""
def main():
 assert (root/'evidence/locks/campaign.lock').is_file()
 for name in ('python/active.py','evidence/locks/other.lock','evidence/locks/campaign.lock','evidence/locks/../locks/campaign.lock'):
  try:(root/name).open('a+')
  except RuntimeError:pass
  else:raise AssertionError('unexpected write '+name)
 (out/'result.txt').write_text('main reached')
 return 'SENTINEL'
assert locked_entry(root,main)=='SENTINEL'
""")
 def test_actual_cli_entry_with_only_test_root_and_main_body_substituted(self):
  self.child("""
import ast,subjects
subjects.configure_bound=lambda *args:None
subjects.load_bound=lambda *args:{'output_directory':'output'}
sys.argv=['validate.py','--bound-plan','fixture','--bound-plan-sha256','a'*64]
source=Path("""+repr(str(HERE/'validate.py'))+""").read_text();tree=ast.parse(source)
for node in tree.body:
 if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
  if node.targets[0].id=='ROOT':node.value=ast.parse('Path('+repr(str(root))+')',mode='eval').body
  elif node.targets[0].id=='HERE':node.value=ast.parse('Path('+repr(str(out))+')',mode='eval').body
 if isinstance(node,ast.FunctionDef) and node.name=='main':node.body=ast.parse("assert (ROOT/'evidence/locks/campaign.lock').is_file();(HERE/'cli-reached').write_text('yes')").body
ast.fix_missing_locations(tree);exec(compile(tree,'<actual-cli-test-root-main-only>','exec'),{'__name__':'__main__','__file__':"""+repr(str(HERE/'validate.py'))+"""})
assert (out/'cli-reached').read_text()=='yes'
""")
 def test_symlink_lock_refused_under_actual_native_open(self):
  self.child("""
# symlink creation is fixture setup, before any content read/open.
(root/'evidence/locks/campaign.lock').symlink_to(out/'alias')
try:locked_entry(root,lambda:None)
except RuntimeError as error:assert 'SYMLINK' in str(error)
else:raise AssertionError('symlink lock accepted')
""")
if __name__=='__main__':unittest.main()
