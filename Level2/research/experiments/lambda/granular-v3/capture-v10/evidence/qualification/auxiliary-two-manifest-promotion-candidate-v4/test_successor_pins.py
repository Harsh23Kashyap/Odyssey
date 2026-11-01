import ast,builtins,hashlib,importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;R=H.parents[2];OLD=H.with_name('auxiliary-two-manifest-promotion-candidate-v3')
s=importlib.util.spec_from_file_location('promotion_v3',H/'promote.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Successor(unittest.TestCase):
 def test_only_worker_pin_and_pins_digest_operational_delta(self):
  before=json.loads((OLD/'source-pins.json').read_bytes());after=json.loads((H/'source-pins.json').read_bytes());diff=[(a,b)for a,b in zip(before['references'],after['references'])if a!=b];self.assertEqual(len(diff),1);self.assertEqual(diff[0][1]['path'],'python/controller.py')
  for n in ['readback.py','transaction_core.py']:self.assertEqual((OLD/n).read_bytes(),(H/n).read_bytes())
  def normalized(p):
   t=ast.parse(p.read_bytes())
   for n in t.body:
    if isinstance(n,ast.Assign)and any(isinstance(x,ast.Name)and x.id=='PINS_SHA'for x in n.targets):n.value=ast.Constant('DIGEST')
   return ast.dump(t)
  self.assertEqual(normalized(OLD/'promote.py'),normalized(H/'promote.py'));self.assertEqual(m.sha((H/'source-pins.json').read_bytes()),m.PINS_SHA)
 def test_real_load_pair_rejects_old_worker_and_accepts_exact_new_pin_boundary(self):
  refs=json.loads((H/'source-pins.json').read_bytes())['references']
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve()
   for row in refs:
    target=root/row['path'];target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((R/row['path']).read_bytes())
   oldrow=next(x for x in json.loads((OLD/'source-pins.json').read_bytes())['references']if x['path']=='python/controller.py');self.assertEqual(m.ref(root,oldrow['path']),oldrow)
   with self.assertRaisesRegex(ValueError,'ROLE_REFERENCE_CHANGED'):m.load_pair(root)
   (root/'python/controller.py').write_bytes((H.with_name('worker-role-timing-composition-candidate-v1')/'candidate/python/controller.py').read_bytes());(root/'python/worker_roles.py').write_bytes((H.with_name('worker-role-fixture-pin-projection-candidate-v1')/'worker_roles.py').read_bytes())
   original=builtins.__import__
   def guarded(name,*args,**kwargs):
    if name=='campaign':raise RuntimeError('ALL_EXACT_PINS_VALIDATED_NO_NATIVE_LOADER_EXECUTED')
    return original(name,*args,**kwargs)
   with patch('builtins.__import__',side_effect=guarded):
    with self.assertRaisesRegex(RuntimeError,'ALL_EXACT_PINS_VALIDATED'):m.load_pair(root)
