import json,tempfile,unittest,importlib.util
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('vm_v2_ops',H/'operations.py');o=importlib.util.module_from_spec(s);s.loader.exec_module(o)
def strings(v):
 if isinstance(v,str):yield v
 elif isinstance(v,dict):
  for x in v.values():yield from strings(x)
 elif isinstance(v,list):
  for x in v:yield from strings(x)
def decoder():pass
decoder.__globals__['strings']=strings
class References(unittest.TestCase):
 def test_exact_lexical_paths_and_owner_contexts(self):
  root=Path('/fixture/project/capture');owner=root/'evidence/qualification/x/doc.json';name=o.p.PATHS[0];selected=root/name
  for value,doc in [(str(selected),{}),(name,{}),('capture/'+name,{}),('../memory-probe/full-system-x86-v1/run-002/guest.qcow2',{}),('guest.qcow2',{'cwd':str(selected.parent)}),('./guest.qcow2',{'working_directory':str(selected.parent)})]:
   self.assertTrue(o.matches_vm_reference(root,owner,value,doc),(value,doc))
  for value in [str(selected)+'.backup',name.replace('run-002','run-002-neighbor'),name.replace('guest.qcow2','guest-other.qcow2'),'guest.qcow2','https://example.com/'+name]:self.assertFalse(o.matches_vm_reference(root,owner,value,{}),value)
 def test_real_rg_path_only_census_and_drift(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();area=root/'evidence/qualification';area.mkdir(parents=True);(root/'evidence/source').mkdir();(root/'evidence/build').mkdir();plan={'files':[{'sha256':str(i)*64}for i in (1,2,3)]}
   docs={'absolute':{'path':str(root/o.p.PATHS[0])},'relative':{'path':o.p.PATHS[1]},'owner':{'cwd':str((root/o.p.PATHS[2]).parent),'path':'noble-server-cloudimg-amd64.img'},'neighbor':{'path':o.p.PATHS[0]+'.bak'},'hash':{'digest':'1'*64}}
   for n,d in docs.items():(area/(n+'.json')).write_text(json.dumps(d))
   with patch.object(o,'ROOT',root),patch.object(o.p,'old_verifier',return_value=decoder):
    hits=o.references(plan);self.assertEqual({Path(x['path']).stem for x in hits},{'absolute','relative','owner','hash'})
    self.assertEqual(o.references(plan,hits),[])
    (area/'absolute.json').write_text(json.dumps({'path':str(root/o.p.PATHS[0]),'changed':True}))
    with self.assertRaisesRegex(ValueError,'KNOWN_METADATA_CHANGED'):o.references(plan,hits)
 def test_new_path_only_proof_not_blanket_exempt(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve()
   for n in ['qualification','source','build']:(root/'evidence'/n).mkdir(parents=True,exist_ok=True)
   proof=root/'evidence/qualification/extra.json';proof.write_text(json.dumps({'path':o.p.PATHS[0]}));plan={'files':[{'sha256':'a'*64}]}
   with patch.object(o,'ROOT',root),patch.object(o.p,'old_verifier',return_value=decoder):self.assertEqual(o.references(plan)[0]['path'],str(proof.relative_to(root)))
if __name__=='__main__':unittest.main()
