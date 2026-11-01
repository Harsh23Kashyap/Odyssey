import importlib.util,json,tempfile,unittest
from pathlib import Path
s=importlib.util.spec_from_file_location('accept_candidate',Path(__file__).with_name('accept.py'));a=importlib.util.module_from_spec(s);s.loader.exec_module(a)
class Tests(unittest.TestCase):
 def test_provenance_only_declared_paths(self):
  old={'outputs':[{'path':'old','sha256':'x','bytes':1}],'source':'s'};new={'outputs':[{'path':'scratch','sha256':'x','bytes':1}],'source':'s'}
  a.compare_provenance(old,new,{'scratch':'old'});new['source']='changed'
  with self.assertRaisesRegex(ValueError,'PROVENANCE_CHANGED'):a.compare_provenance(old,new,{'scratch':'old'})
 def test_hash_not_normalized(self):
  with self.assertRaises(ValueError):a.compare_provenance({'outputs':[{'path':'a','sha256':'x'}]},{'outputs':[{'path':'b','sha256':'z'}]},{'b':'a'})
 def test_missing_or_altered_bytes(self):
  with tempfile.TemporaryDirectory()as d:
   root=Path(d).resolve();r={'path':'ledger','bytes':1,'sha256':a.sha(b'x')}
   with self.assertRaises(FileNotFoundError):a.read(root,r)
   (root/'ledger').write_bytes(b'y')
   with self.assertRaisesRegex(ValueError,'REF_CHANGED'):a.read(root,r)
 def test_full_core_labelled_fixture_and_replay_mismatch(self):
  with tempfile.TemporaryDirectory()as d:
   root=Path(d).resolve();refs=[]
   def put(path,value):
    p=root/path;p.parent.mkdir(parents=True,exist_ok=True);raw=a.encoded(value);p.write_bytes(raw);r={'path':path,'bytes':len(raw),'sha256':a.sha(raw)};refs.append(r);return r
   roles={k:put(k+'.json',{'schema_version':4}if k=='model'else({'files':[]}if k=='archive_manifest'else{}))for k in ('archive_manifest','model','evaluation_authority','report','bootstrap_source','remote_audit_receipt')};exports={}
   for block in ('discovery','auxiliary','confirmation'):
    record=put('derived/'+block+'.jsonl',{'block':block});cells=put('derived/'+block+'.cells.json',{'cells':{}});prov=put('derived/'+block+'.provenance.json',{'outputs':[record,cells],'inputs':['boundledger']});exports[block]={'records':record,'cells':cells,'provenance':prov}
   context={'schema':'SCHEMA4_OFFLINE_ACCEPTANCE_V1','closure':refs,**roles,'exports':exports};out=root/'scratch';out.mkdir()
   class Fixture:
    def archive(self,*x):return {'fixture':True}
    def export(self,r,block,target):
     pair=exports[block]
     for role,p in [('records',target),('cells',target.with_suffix('.cells.json'))]:p.write_bytes(a.read(root,pair[role]))
     doc=json.loads(a.read(root,pair['provenance']));doc['outputs']=[dict(pair[k],path=str(p.relative_to(root)))for k,p in [('records',target),('cells',target.with_suffix('.cells.json'))]];target.with_suffix('.provenance.json').write_bytes(a.encoded(doc))
    def refit(self,*x):return {'fixture_only':True}
    def replay(self,*x):return {'fixture_only':True}
   result=a.accept(root,context,out,Fixture());self.assertEqual(len(result['exports']),3)
   class Bad(Fixture):
    def replay(self,*x):raise ValueError('OFFLINE_REPORT_REPLAY_MISMATCH')
   with self.assertRaisesRegex(ValueError,'REPLAY_MISMATCH'):a.accept(root,context,out,Bad())
 def test_live_root_family_and_dotdot_refuse(self):
  for path in (a.LIVE,a.LIVE.parent,a.LIVE/'child',a.LIVE/'..'/a.LIVE.name):
   with self.assertRaises((ValueError,FileNotFoundError)):a.isolated_root(path)
  with tempfile.TemporaryDirectory()as d:
   root=Path(d).resolve();self.assertEqual(a.isolated_root(root),root)
 def test_network(self):
  import socket
  with a.denied_external():
   with self.assertRaises(RuntimeError):socket.socket()
 def test_reserve_and_alias(self):
  with tempfile.TemporaryDirectory()as d:
   root=Path(d).resolve()
   with self.assertRaises(ValueError):a.safe(root,'evidence/raw/reserve.jsonl')
   (root/'alias').symlink_to(root/'foreign')
   with self.assertRaises(ValueError):a.safe(root,'alias')
if __name__=='__main__':unittest.main()
