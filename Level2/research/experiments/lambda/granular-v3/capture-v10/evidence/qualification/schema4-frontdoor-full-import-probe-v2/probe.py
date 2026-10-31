"""Temporary full-module import probe, not admission or source promotion."""
import hashlib,json,os,pathlib,subprocess,sys,tempfile,time
ROOT=pathlib.Path(__file__).resolve().parents[3]
BASE=ROOT/'evidence/qualification'
OUT=pathlib.Path(__file__).resolve().parent

def checked(ref):
 p=ROOT/ref['path']; b=p.read_bytes()
 if len(b)!=ref['bytes'] or hashlib.sha256(b).hexdigest()!=ref['sha256']:raise ValueError('INPUT_CHANGED:'+str(p))
 return b

def main():
 source=json.loads((BASE/'granular-complete-controller-model-successor-v5/composition.json').read_bytes())
 overrides={'python/campaign.py','python/model_production_adapter/cli.py'}
 copied=[]
 with tempfile.TemporaryDirectory(prefix='schema4-full-import-') as temporary:
  tree=pathlib.Path(temporary)
  freeze_raw=(ROOT/'evidence/source/freeze.json').read_bytes()
  for row in json.loads(freeze_raw)['artifacts']:
   if not row['path'].startswith('python/'):continue
   b=checked({'path':row['archived_path'],'bytes':row['bytes'],'sha256':row['sha256']}); p=tree/row['path'];p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
  for row in source['source_files']:
   name=row['active_path']
   if row.get('controller_only_dependency') or not name.startswith('python/'):continue
   b=checked(row['candidate_ref']); p=tree/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b);copied.append({'path':name,'sha256':hashlib.sha256(b).hexdigest()})
  inv=json.loads((BASE/'schema4-runbook-frontdoor-candidate-v1/inventory.json').read_bytes())
  for name in overrides:
   relative='evidence/qualification/schema4-runbook-frontdoor-candidate-v1/candidate/'+name
   ref=next(r for r in inv['files'] if r['path']==relative)
   b=checked(ref);(tree/name).write_bytes(b)
  child='''import sys,runpy\ndef audit(event,args):\n if event.startswith("socket.") or event.startswith("subprocess.") or event in ("os.system","os.fork","os.posix_spawn"):raise RuntimeError("EXTERNAL_IO_FORBIDDEN:"+event)\nsys.addaudithook(audit)\nsys.argv=[sys.argv[1],"--help"]\nrunpy.run_path(sys.argv[0],run_name="__main__")\n'''
  argv=[sys.executable,'-B','-c',child,str(tree/'python/campaign.py')]
  env=dict(os.environ,PYTHONPATH=str(tree/'python'),PYTHONDONTWRITEBYTECODE='1',OPENBLAS_NUM_THREADS='1')
  started=time.time_ns();result=subprocess.run(argv,cwd=tree,env=env,capture_output=True,text=True,timeout=60)
  receipt={'scope':'FULL_STAGED_PACKAGE_IMPORT_AND_HELP_ONLY_NOT_NATIVE_ADMISSION','started_ns':started,'ended_ns':time.time_ns(),'baseline_freeze_sha256':hashlib.sha256(freeze_raw).hexdigest(),'copied_python_files':len(copied),'copied_sources':copied,'overrides':sorted(overrides),'interpreter':sys.executable,'exit_code':result.returncode,'stdout':result.stdout,'stderr':result.stderr,'child_network_and_subprocess_denied':True,'sdk_calls':False,'active_source_changed':False}
  (OUT/'result.json').write_text(json.dumps(receipt,indent=2)+'\n')
  print(json.dumps({k:v for k,v in receipt.items() if k not in ('copied_sources','stdout')},indent=2))
  return result.returncode
if __name__=='__main__':raise SystemExit(main())
