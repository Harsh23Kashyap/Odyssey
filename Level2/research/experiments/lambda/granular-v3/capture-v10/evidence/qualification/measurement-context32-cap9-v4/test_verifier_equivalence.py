import hashlib,importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];sys.path.insert(0,str(HERE));import source_dedup_verifier as verifier
# Read exact function text without importing a production campaign or SDK.
import ast

def function(path,name):
 text=path.read_text();node=next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name==name);return ast.get_source_segment(text,node)+'\n'
IDENTITY=function(ROOT/'python/campaign.py','source_identity');VERIFY=function(ROOT/'python/archive.py','verify_sources')
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve();self.calls=[];self.paths_calls=0;self.tool_error=False
  for rel,data in [('src/a',b'abcd'),('src/b',b'efgh'),('objects/a',b'abcd'),('objects/b',b'efgh'),('config/campaign.json',b'{}')]:
   p=self.root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
  self.freeze=self.root/'evidence/source/freeze.json';self.freeze.parent.mkdir(parents=True)
  self.record={'artifacts':[{'path':'src/'+n,'archived_path':'objects/'+n,'bytes':4,'sha256':hashlib.sha256(d).hexdigest()} for n,d in [('a',b'abcd'),('b',b'efgh')]]};self.write()
  def digest(p):self.calls.append(str(Path(p).relative_to(self.root)));return hashlib.sha256(Path(p).read_bytes()).hexdigest()
  def paths(root,allow_pending_approvals=False):
   self.paths_calls+=1
   if self.tool_error:raise ValueError('TOOLCHAIN_CHANGED')
   return sorted((Path(root)/'src').iterdir())
  actual={'Path':Path};exec(function(ROOT/'python/archive.py','contained'),actual);contained=actual['contained']
  c={'Path':Path,'json':json,'digest':digest,'source_paths':paths};exec(IDENTITY,c);a={'Path':Path,'json':json,'digest':digest,'source_paths':paths,'contained':contained};exec(VERIFY.replace('from campaign import source_identity','source_identity = _identity'),dict(a,_identity=c['source_identity']))
  original_ns=dict(a,_identity=c['source_identity']);exec(VERIFY.replace('from campaign import source_identity','source_identity = _identity'),original_ns);self.old=original_ns['verify_sources'];self.new=verifier._specialize(IDENTITY,VERIFY,c,a)
 def write(self):self.freeze.write_text(json.dumps(self.record))
 def outcome(self,fn):
  try:return ('OK',fn(self.root))
  except Exception as e:return(type(e).__name__,str(e))
 def same(self):self.assertEqual(self.outcome(self.old),self.outcome(self.new))
 def test_valid_reads_two_not_three_and_inventory_twice(self):
  self.same();self.calls=[];self.paths_calls=0;self.old(self.root);self.assertEqual(self.calls.count('src/a'),2);self.assertEqual(self.calls.count('objects/a'),1);self.calls=[];self.paths_calls=0;self.new(self.root);self.assertEqual(self.calls,['src/a','objects/a','src/b','objects/b','evidence/source/freeze.json']);self.assertEqual(self.paths_calls,2)
 def test_same_size_current_and_archive_mutations(self):
  for rel in ['src/a','objects/a']:
   p=self.root/rel;old=p.read_bytes();p.write_bytes(b'XXXX');self.same();self.assertNotEqual(self.outcome(self.new)[0],'OK');p.write_bytes(old)
 def test_add_delete_symlink_escape(self):
  p=self.root/'src/c';p.write_bytes(b'x');self.same();p.unlink();p=self.root/'src/b';p.unlink();self.same();p.symlink_to(self.root/'objects/b');self.same()
 def test_pending_approval_states(self):
  cfg={'shared_budget_amendment':{'approval_path':'missing.json','approval_sha256':'abc'}};(self.root/'config/campaign.json').write_text(json.dumps(cfg));self.record['pending_approval_references']=[{'name':'shared_budget_amendment','path':'missing.json','expected_sha256':'abc','status':'APPROVAL_BYTES_MISSING_LOCAL_VERIFICATION_ONLY'}];self.write();self.same();self.assertEqual(self.outcome(self.new)[0],'OK');(self.root/'missing.json').write_text('{}');self.same();self.assertNotEqual(self.outcome(self.new)[0],'OK')
 def test_toolchain_freeze_and_repeated_mutation(self):
  self.tool_error=True;self.same();self.tool_error=False;self.freeze.write_text('invalid');self.same();self.write();self.assertEqual(self.outcome(self.new)[0],'OK');(self.root/'objects/a').write_bytes(b'xxxx');self.assertNotEqual(self.outcome(self.new)[0],'OK')
 def test_archive_missing_size_and_freeze_reference_errors(self):
  p=self.root/'objects/a';p.unlink();self.same();p.write_bytes(b'abc');self.same();p.write_bytes(b'abcd');self.record['artifacts'][0]['archived_path']='../outside';self.write();self.same()
 def test_no_cross_call_trust(self):
  self.assertEqual(self.outcome(self.new)[0],'OK');p=self.root/'src/a';p.write_bytes(b'xxxx');self.assertNotEqual(self.outcome(self.new)[0],'OK');p.write_bytes(b'abcd');self.assertEqual(self.outcome(self.new)[0],'OK')
 def test_real_pinned_constructor_no_closure_execution(self):
  old=sys.path[:]
  try:
   sys.path.insert(0,str(ROOT/'python'));import archive,campaign,actions
   result=verifier.build_verifier(ROOT,archive,campaign,actions);self.assertTrue(callable(result))
   foreign=types.SimpleNamespace(__file__=str(ROOT/'other.py'),__name__='archive')
   with self.assertRaisesRegex(ValueError,'MODULE_ORIGIN_CHANGED'):verifier.build_verifier(ROOT,foreign,campaign,actions)
  finally:sys.path[:]=old
 def test_seam_refuses_changed_source(self):
  with self.assertRaises(ValueError):verifier._specialize(IDENTITY.replace(verifier.DISCARDED,'identity={}'),VERIFY,{}, {})
if __name__=='__main__':unittest.main()
