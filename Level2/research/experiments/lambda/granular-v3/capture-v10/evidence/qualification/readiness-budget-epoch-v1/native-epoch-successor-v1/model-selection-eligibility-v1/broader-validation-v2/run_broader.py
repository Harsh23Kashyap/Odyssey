import hashlib,importlib.util,json,sys,types,unittest,socket
from pathlib import Path
V=Path(__file__).resolve().parent;O=V.parent;R=next(p for p in O.parents if(p/'python/record_command.py').is_file());sys.path.insert(0,str(R/'python'));sys.path.insert(0,str(R/'tests'))
def load(name,path):
 sp=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(sp);sys.modules[name]=m;sp.loader.exec_module(m);return m
def deny(*a,**kw):raise RuntimeError('NETWORK_FORBIDDEN_SOURCE_ONLY_TESTS')
socket.create_connection=deny;socket.socket.connect=deny
models=load('models',V/'python/models.py');runtime=load('candidate_runtime',O/'complete-staged-v1/python/model_production_adapter/runtime/core.py');science=load('candidate_science_loader',O/'complete-staged-v1/python/model_production_adapter/scientific_loader.py')
rows=json.loads((V/'preserved-test-manifest.json').read_bytes());suite=unittest.TestSuite()
for i,row in enumerate(rows):
 p=R/row['path'];raw=(V/'preserved-tests'/row['path']).read_bytes();assert hashlib.sha256(raw).hexdigest()==row['sha256']and raw==p.read_bytes();m=types.ModuleType('test_models'if i==0 else 'preserved_model_test_'+str(i));m.__file__=str(p);sys.modules[m.__name__]=m;exec(compile(raw,str(p),'exec'),m.__dict__)
 if i==3:
  m.c=runtime
  m.Core.setUpClass=classmethod(lambda cls:setattr(cls,'old',science.load(R)))
 if i==4:m.m=runtime.f
 suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(m))
result=unittest.TextTestRunner(verbosity=2).run(suite)
assert models is sys.modules['models'];assert Path(models.__file__)==V/'python/models.py'
for row in rows:assert hashlib.sha256((R/row['path']).read_bytes()).hexdigest()==row['sha256']
(V/'result.json').write_text(json.dumps({'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'skipped':len(result.skipped),'network_forbidden':True,'synthetic_only':True,'test_original_filenames_preserved':True,'overlay':{'models':str(models.__file__),'schema4_core':str(runtime.__file__)},'test_adaptations':['test_core c global bound to staged production runtime','test_core setUpClass uses production closed-science loader instead of obsolete evidence c.legacy root pins','test_foundation module global bound to staged unchanged foundation'],'expectation_changes':[]},indent=2)+'\n');sys.exit(not result.wasSuccessful())
