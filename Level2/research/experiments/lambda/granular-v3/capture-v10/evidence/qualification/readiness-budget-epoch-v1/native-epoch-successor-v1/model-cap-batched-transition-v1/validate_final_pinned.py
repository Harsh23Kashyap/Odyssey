"""Final pinned test overlay, reusing preserved supporters; no bulk copies or AWS."""
import argparse,hashlib,importlib.util,json,shutil,socket,sys,types,unittest
from pathlib import Path
H=Path(__file__).resolve().parent
def need(v,msg):
 if not v:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def bound(root,ref):
 p=root/ref['path'];need(not p.is_symlink()and p.is_file(),'TEST_REF_FILE');b=p.read_bytes();need(len(b)==ref['bytes']and sha(b)==ref['sha256'],'TEST_REF_DRIFT');return b
def run(root,manifest_ref,kind,out):
 need(shutil.disk_usage(root).free>=48*1024**3,'DISK_BELOW_48_GIB_FLOOR');manifest=json.loads(bound(root,manifest_ref));rows={x['path']:x for x in manifest['files']};need(len(rows)==13,'EXACT_THIRTEEN');before={name:bound(root,x['after'])for name,x in rows.items()};aliases=[]
 def same(name,p):
  b=p.read_bytes();need(b==before[name],'EXECUTED_ALIAS_DIFFERS_FROM_PINNED:'+name);aliases.append({'canonical_path':name,'loaded_path':str(p),'bytes':len(b),'sha256':sha(b)});return p
 def deny(*a,**k):raise RuntimeError('NETWORK_FORBIDDEN_FINAL_PINNED_TESTS')
 socket.create_connection=deny;socket.socket.connect=deny
 rawout=out.with_name(out.stem+'-raw.json');need(not out.exists()and not rawout.exists(),'TEST_OUTPUT_EXISTS');out.parent.mkdir(parents=True,exist_ok=True);counts=None
 if kind=='baseline':
  v=H/'combined-validation-v6';script=(v/'run_baseline.py').read_text();expected={}
  for name in ('readiness_cell_cap_extension','readiness_budget_epoch_policy','local_native_qualification_compatibility','current_native_qualification_transition','readiness_budget_epoch_admission','models'):
   canonical='python/'+name+'.py';p=(v/canonical)if name=='models'else root/rows[canonical]['after']['path'];same(canonical,p);expected[name]=p
  script=script.replace("p=V/'python'/str(name+'.py')","p=EXPECTED_MODULE_PATHS[name]")
  script=script.replace("Path(module.__file__)==V/'python'/str(name+'.py')","Path(module.__file__)==EXPECTED_MODULE_PATHS[name]")
  script=script.replace("(V/'baseline-result.json')","RAWOUT")
  env={'__name__':'__pinned_baseline__','__file__':str(v/'run_baseline.py'),'EXPECTED_MODULE_PATHS':expected,'RAWOUT':rawout}
  try:exec(compile(script,str(v/'run_baseline.py'),'exec'),env)
  except SystemExit as e:need(e.code in (None,0),'PINNED_BASELINE_FAILED')
  counts=json.loads(rawout.read_bytes())
 elif kind=='model':
  v=H/'combined-model-validation-v1';support=H/'combined-validation-v2'
  for name,p in [('python/models.py',v/'python/models.py'),('python/model_production_adapter/runtime/core.py',support/'python/model_production_adapter/runtime/core.py'),('python/model_production_adapter/runtime/schema4.py',support/'python/model_production_adapter/runtime/schema4.py'),('python/model_production_adapter/runtime/adapter-pins.json',support/'python/model_production_adapter/runtime/adapter-pins.json'),('python/model_production_adapter/analysis/model-protocol.json',support/'python/model_production_adapter/analysis/model-protocol.json'),('config/model-protocol.json',v/'config/model-protocol.json')]:same(name,p)
  script=(v/'run_broader.py').read_text().replace("(V/'result.json')","RAWOUT");env={'__name__':'__pinned_models__','__file__':str(v/'run_broader.py'),'RAWOUT':rawout}
  try:exec(compile(script,str(v/'run_broader.py'),'exec'),env)
  except SystemExit as e:need(e.code in (None,0),'PINNED_MODELS_FAILED')
  counts=json.loads(rawout.read_bytes())
 elif kind=='cap':
  v=H/'full-cap-flow-v1';same('python/readiness_budget_epoch_policy.py',v/'python/readiness_budget_epoch_policy.py');same('python/readiness_budget_epoch_admission.py',v/'python/readiness_budget_epoch_admission.py');same('tests/test_readiness_budget_epoch_admission.py',v/'tests/test_readiness_budget_epoch_admission.py')
  p=v/'test_full_cap_flow.py';m=types.ModuleType('final_pinned_cap_flow');m.__file__=str(p);sys.modules[m.__name__]=m;exec(compile(p.read_bytes(),str(p),'exec'),m.__dict__);result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(m));counts={'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'skipped':len(result.skipped)};rawout.write_text(json.dumps(counts,indent=2)+'\n');need(result.wasSuccessful(),'PINNED_CAP_FLOW_FAILED')
 else:raise ValueError('UNKNOWN_TEST_KIND')
 expected_count={'baseline':753,'model':72,'cap':19}[kind];need(counts['tests']==expected_count and counts['failures']==counts['errors']==counts['skipped']==0,'EXACT_PINNED_TEST_COUNT')
 for name,x in rows.items():need(bound(root,x['after'])==before[name],'PINNED_SOURCE_CHANGED_DURING_TESTS')
 for alias in aliases:need(sha(Path(alias['loaded_path']).read_bytes())==alias['sha256'],'EXECUTED_ALIAS_CHANGED_DURING_TESTS')
 receipt={'status':'BATCH_CONTROLLER_STAGED_TESTS_PASSED','manifest_sha256':manifest_ref['sha256'],'manifest_ref':manifest_ref,'kind':kind,'tests':expected_count,'failures':0,'errors':0,'skipped':0,'active_source_edited':False,'runtime_gate_patched':False,'lambda_invoked':False,'offline_test_overlay_only':True,'executed_source_aliases':aliases,'all_thirteen_pinned_rows_unchanged':True,'raw_receipt':{'path':str(rawout.relative_to(root)),'bytes':rawout.stat().st_size,'sha256':sha(rawout.read_bytes())}};out.write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps({'status':receipt['status'],'kind':kind,'tests':expected_count,'manifest_sha256':manifest_ref['sha256']}))
def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--manifest-ref',required=True);p.add_argument('--kind',choices=('baseline','model','cap'),required=True);p.add_argument('--output',required=True);a=p.parse_args();r=a.root.resolve();out=r/a.output;need(out.is_relative_to(H),'OUTPUT_EVIDENCE_SCOPE');run(r,json.loads(a.manifest_ref),a.kind,out)
if __name__=='__main__':main()
