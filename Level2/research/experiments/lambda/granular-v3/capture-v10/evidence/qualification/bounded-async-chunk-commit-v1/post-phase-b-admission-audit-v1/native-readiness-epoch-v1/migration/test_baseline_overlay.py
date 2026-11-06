import importlib.util,unittest,tempfile,sys
from pathlib import Path
spec=importlib.util.spec_from_file_location("overlay",Path(__file__).with_name("baseline_staged_tests.py"));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Test(unittest.TestCase):
 def test_canonical_module_remains_staged_after_root_path_prepend(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);stage=root/"stage";active=root/"active";stage.mkdir();active.mkdir();name="offline_test_canonical_stage"
   staged=stage/(name+".py");staged.write_text('from dataclasses import dataclass\n@dataclass\nclass Evidence:\n value:int=7\n')
   (active/(name+".py")).write_text("raise RuntimeError('active shadow must not execute')\n")
   old=list(sys.path)
   try:
    loaded=m.load_module(name,staged);sys.path.insert(0,str(active));again=__import__(name)
    self.assertIs(loaded,again);self.assertEqual(Path(again.__file__).resolve(),staged.resolve());self.assertEqual(again.Evidence().value,7)
   finally:sys.path[:]=old;sys.modules.pop(name,None)
 def test_replaced_module_refused(self):
  with tempfile.TemporaryDirectory() as t:
   path=Path(t)/"sample.py";path.write_text("VALUE=1\n");name="offline_test_replacement"
   try:
    mod=m.load_module(name,path);record={"canonical_name":name,"loaded_file":str(path.resolve()),"sha256":m.digest(path)}
    mod.__file__=str(path.with_name("wrong.py"))
    with self.assertRaisesRegex(ValueError,"OVERLAY_REPLACED"):m.verify_loaded([record])
   finally:sys.modules.pop(name,None)
