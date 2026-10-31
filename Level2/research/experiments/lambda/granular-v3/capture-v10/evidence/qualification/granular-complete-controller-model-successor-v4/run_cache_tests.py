"""Run reviewed cache cases against exact final composed remote_archive bytes."""
import ast,importlib.util,json,sys,types,unittest
from pathlib import Path
H=Path(__file__).resolve().parent;R=H.parents[2];Q=H.parent/'same-total-original-proof-reservation-candidate-v2';TARGET=H/'candidate/python/remote_archive.py'
sys.path.insert(0,str(R/'python'));sys.path.insert(0,str(Q))
def module(name,path,source=None):
 m=types.ModuleType(name);m.__file__=str(path);sys.modules[name]=m;exec(compile(path.read_text() if source is None else source,str(path),'exec'),m.__dict__);return m
if __name__=='__main__':
 suite=unittest.TestSuite()
 allocation=module('final_composed_cache_allocation',Q/'test_allocation.py',(Q/'test_allocation.py').read_text().replace("HERE/'remote_archive.py'",'Path('+repr(str(TARGET))+')'))
 assert Path(allocation.m.__file__).resolve()==TARGET.resolve()
 for name in ('test_recover','test_metadata_guard'):
  m=module(name,Q/(name+'.py'));suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(m))
 suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(allocation))
 # Existing fixture explicitly asserts its selected module's physical origin.
 spec=importlib.util.spec_from_file_location('remote_archive',TARGET);cache=importlib.util.module_from_spec(spec);sys.modules['remote_archive']=cache;spec.loader.exec_module(cache)
 path=R/'tests/test_remote_archive_partial_not_run.py';tree=ast.parse(path.read_text())
 for n in tree.body:
  if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='STAGED_PYTHON' for t in n.targets):n.value=ast.parse('Path('+repr(str(TARGET.parent))+')',mode='eval').body
 ast.fix_missing_locations(tree);old=types.ModuleType('final_composed_existing_partial_cache');old.__file__=str(path);sys.modules[old.__name__]=old;exec(compile(tree,str(path),'exec'),old.__dict__);suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(old))
 result=unittest.TextTestRunner(verbosity=2).run(suite);raise SystemExit(not result.wasSuccessful())
