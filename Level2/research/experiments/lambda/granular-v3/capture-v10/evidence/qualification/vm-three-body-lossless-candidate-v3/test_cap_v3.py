import ast,hashlib,importlib.util,io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;OLD=H.with_name('vm-three-body-lossless-candidate-v2')
s=importlib.util.spec_from_file_location('vm_cap_v3_ops',H/'operations.py');o=importlib.util.module_from_spec(s);s.loader.exec_module(o)
class Cap(unittest.TestCase):
 def test_exact_cap_delta_and_boundary_without_large_allocation(self):
  self.assertEqual(o.p.SPOOL_CAP,2147483648);self.assertEqual(o.p.META_RESERVE,167772160);self.assertEqual(o.p.WORKER_MIN,51539607552)
  def normalized(path):
   t=ast.parse(path.read_bytes())
   for n in t.body:
    if isinstance(n,ast.Assign)and any(isinstance(x,ast.Name)and x.id=='SPOOL_CAP'for x in n.targets):n.value=ast.Constant('CAP')
   return ast.dump(t)
  self.assertEqual(normalized(H/'preserve.py'),normalized(OLD/'preserve.py'));self.assertEqual(hashlib.sha256((H/'preserve.py').read_bytes()).hexdigest(),o.PRESERVE_SHA)
  f=io.BytesIO();w=o.p.Spool(f,lambda:64*1024**3);w.total=o.p.SPOOL_CAP-1;self.assertEqual(w.write(b'x'),1)
  with self.assertRaisesRegex(ValueError,'BOUNDED_COMPRESSED_SPOOL_EXCEEDED'):w.write(b'y')
  self.assertEqual(f.getvalue(),b'x')
 def test_old_or_missing_storage_plan_refuses_before_review(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t);p=root/'plan.json';review=root/'review.json';review.write_text('{}')
   for plan in [{},{'compressed_spool_cap':1073741824,'metadata_reserve_bytes':167772160,'worker_floor_bytes':51539607552}]:
    p.write_text(json.dumps(plan))
    with patch.object(o,'ROOT',root),patch.object(o,'tools',return_value=()):
     with self.assertRaisesRegex(ValueError,'FRESH_PLAN_STORAGE_LIMITS_REQUIRED'):o.reviewed('plan.json',o.p.digest(p),'review.json','unused')
