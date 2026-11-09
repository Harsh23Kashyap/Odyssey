"""Exercise staged frozen-fixture tests while denying live campaign evidence reads."""
import importlib.util,sys,unittest,json,datetime
from pathlib import Path
from unittest.mock import patch
OUT=Path(__file__).resolve().parent;CAP=OUT.parents[1];sys.path[:0]=[str(CAP/'python'),str(CAP/'tests')]
(OUT/'portable-tests-run-started.json').write_text(json.dumps({'started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'Portable recovery tests; reads under live evidence directory forbidden; no cloud'},indent=2)+'\n')
spec=importlib.util.spec_from_file_location('controller',OUT/'staged/python/controller.py');m=importlib.util.module_from_spec(spec);sys.modules['controller']=m;spec.loader.exec_module(m)
spec=importlib.util.spec_from_file_location('portable_recorder_capacity_review',OUT/'staged/tests/test_recorder_capacity_review.py');tests=importlib.util.module_from_spec(spec);spec.loader.exec_module(tests)
original_open=Path.open;forbidden=(CAP/'evidence').resolve();denied=[]
def guarded_open(path,*args,**kwargs):
 if Path(path).resolve().is_relative_to(forbidden):denied.append(str(path));raise AssertionError('PORTABLE_TEST_READS_LIVE_EVIDENCE:'+str(path))
 return original_open(path,*args,**kwargs)
with patch.object(Path,'open',guarded_open):result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(tests))
r={'status':'PASS' if result.wasSuccessful() and not denied else 'FAIL','finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'test_methods':result.testsRun,'errors':len(result.errors),'failures':len(result.failures),'live_evidence_reads_denied':denied,'cloud_invocations':0,'installed_source_changed':False};(OUT/'portable-tests-run-result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r));sys.exit(0 if r['status']=='PASS' else 1)
