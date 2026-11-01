"""Actual child CLI and real copied actions.py; scientific adapters explicitly synthetic."""
import hashlib,json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
class Bootstrap(unittest.TestCase):
 def test_child_real_action_and_finalization(self):
  with tempfile.TemporaryDirectory()as d:
   root=Path(d).resolve();refs=[]
   def put(path,raw):
    p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw);r={'path':path,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()};refs.append(r);return r
   def doc(path,v):return put(path,(json.dumps(v,sort_keys=True,separators=(',',':'))+'\n').encode())
   bootstrap=put('tools/accept.py',(HERE/'accept.py').read_bytes());put('python/actions.py',(HERE.parents[2]/'python/actions.py').read_bytes())
   put('python/archive.py',b'def verify_manifest(*a,**k):\n return {"fixture_only":True}\n')
   put('python/controller.py',b'''import json
from pathlib import Path
def export_block(root,block,target):
 source=root/'derived'/(block+'.jsonl')
 target.write_bytes(source.read_bytes());target.with_suffix('.cells.json').write_bytes(source.with_suffix('.cells.json').read_bytes())
 value=json.loads(source.with_suffix('.provenance.json').read_bytes())
 for row,path in zip(value['outputs'],(target,target.with_suffix('.cells.json'))):row['path']=str(path.relative_to(root))
 target.with_suffix('.provenance.json').write_text(json.dumps(value))
''')
   put('python/model_production_adapter/__init__.py',b'')
   put('python/model_production_adapter/pipeline.py',b'''class C:
 def verified_main_store(self,root):return None
c=C()
def scientific_legacy(root):return None
def replay_archive(root,authority,bundle,store,catalog,old,report,output):
 output.write_text('{"synthetic_only":true}');return {'fixture_only':True}
''')
   put('python/model_production_adapter/refit.py',b"def reproduce(*a):return {'fixture_only':True}\n")
   doc('config/preinvoke-catalog.json',{'cells':{}})
   roles={k:doc(k+'.json',{'schema_version':4}if k=='model'else{})for k in ('model','evaluation_authority','report','remote_audit_receipt')};exports={}
   for block in ('discovery','auxiliary','confirmation'):
    record=doc('derived/'+block+'.jsonl',{'block':block});cells=doc('derived/'+block+'.cells.json',{'cells':{}});provenance=doc('derived/'+block+'.provenance.json',{'outputs':[dict(record),dict(cells)],'inputs':['exact']});exports[block]={'records':record,'cells':cells,'provenance':provenance}
   archive=doc('analysis-manifest.json',{'files':list(refs)})
   context={'schema':'SCHEMA4_OFFLINE_ACCEPTANCE_V1','closure':list(refs),'archive_manifest':archive,'bootstrap_source':bootstrap,**roles,'exports':exports};contextref=doc('context.json',context)
   result=subprocess.run([sys.executable,'-B',str(root/'tools/accept.py'),'--archive-root',str(root),'--context-ref',json.dumps(contextref),'--output','evidence/qualification/offline-acceptance/one'],capture_output=True,text=True,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
   self.assertEqual(result.returncode,0,result.stderr)
   terminals=list((root/'evidence/actions').glob('*/terminal.json'));self.assertEqual(len(terminals),1);terminal=json.loads(terminals[0].read_bytes());self.assertEqual(terminal['status'],'SUCCEEDED');self.assertTrue(terminal['outputs']);self.assertTrue((terminals[0].parent/'started.json').exists())
