"""Run unchanged recorder fail-stop regressions against the staged controller."""
import importlib.util,sys,unittest,json,datetime
from pathlib import Path
OUT=Path(__file__).resolve().parent;CAP=OUT.parents[1];sys.path.insert(0,str(CAP/'python'))
(OUT/'staged-fullsuite-started-v1.json').write_text(json.dumps({'started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'Existing full local suite against staged controller; active root source/gates unchanged'},indent=2)+'\n')
spec=importlib.util.spec_from_file_location('controller',OUT/'staged/python/controller.py');m=importlib.util.module_from_spec(spec);sys.modules['controller']=m;spec.loader.exec_module(m)
suite=unittest.defaultTestLoader.discover(str(CAP/'tests'),pattern='test_*.py');result=unittest.TextTestRunner(verbosity=2).run(suite);r={'status':'PASS' if result.wasSuccessful() else 'FAIL','finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'tests_run':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'installed_source_changed':False,'cloud_invocations':0};(OUT/'staged-fullsuite-result-v1.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r));sys.exit(0 if result.wasSuccessful() else 1)
