"""Materialize current-build offline bootstrap inputs without launching anything."""
from pathlib import Path
import ast,hashlib,importlib.util,json,os,shutil
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
FLOOR=51539607552
START=1024**3
STOP=512*1024**2
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def emit(p,v):
 with p.open('x') as f:
  json.dump(v,f,indent=2,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
def manifest(root,name,extra=None):
 rows=[{'path':p.relative_to(root).as_posix(),'bytes':p.stat().st_size,'sha256':sha(p)} for p in sorted(root.rglob('*')) if p.is_file() and not p.is_symlink() and p.name!=name and 'root-repair-originals-v1' not in p.parts and '__pycache__' not in p.parts]
 emit(root/name,{'schema_version':1,'files':rows,**(extra or {})})
 return sha(root/name)
def stage():
 import prepare
 build,freeze_raw,req=prepare.pinned_current()
 if (HERE/'input').exists() or (HERE/'preparation-manifest.json').exists():raise RuntimeError('STAGE_ALREADY_EXISTS_PRESERVE_PRIOR')
 bundle=ROOT/'evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-bundle'
 if bundle.exists():raise RuntimeError('BUNDLE_ALREADY_EXISTS_PRESERVE_PRIOR')
 freeze=json.loads(freeze_raw)
 sources=[]
 for row in freeze['artifacts']:
  rel=row['path']
  if rel.startswith(('python/','config/')):
   p=ROOT/row['archived_path']
   if p.is_symlink() or not p.is_file() or p.stat().st_size!=row['bytes'] or sha(p)!=row['sha256']:raise RuntimeError('FROZEN_SOURCE_MISMATCH:'+rel)
   sources.append((p,bundle/'source'/rel))
 binaries=ROOT/'evidence/build/artifacts'/prepare.FREEZE_SHA
 extra=[(ROOT/'evidence/build/manifest.json',bundle/'build-identities/canonical-build-manifest.json'),
        (ROOT/'evidence/source/freeze.json',bundle/'build-identities/source-freeze.json')]
 paths=[(Path('/Users/harshkashyap/data/tpch-sf1/lineitem.parquet'),HERE/'input/lineitem.parquet'),
        (ROOT/'evidence/references/Q6-SF1.json',HERE/'input/Q6-SF1.json')]
 for p,_ in paths:
  if p.is_symlink() or not p.is_file():raise RuntimeError('INPUT_SOURCE_MISSING:'+str(p))
 if paths[0][0].stat().st_size!=prepare.INPUT_BYTES or sha(paths[0][0])!=prepare.INPUT_SHA:raise RuntimeError('CANONICAL_INPUT_HASH_MISMATCH')
 # Packages are extracted by the pinned fixture after its hashes are checked.
 projected=sum(p.stat().st_size for p,_ in sources+extra+paths)+2*(86305192+14495640+23632)+64*1024**2
 free=shutil.disk_usage(ROOT).free
 if free<FLOOR+START+projected:raise RuntimeError('STAGING_HEADROOM_INSUFFICIENT')
 emit(HERE/'stage-started.json',{'status':'STARTED_NOT_EXECUTED','projected_bytes':projected,'free_before':free})
 remaining=projected
 def copy(p,d):
  nonlocal remaining
  d.parent.mkdir(parents=True,exist_ok=True)
  with p.open('rb') as src,d.open('xb') as dst:
   for b in iter(lambda:src.read(1024*1024),b''):
    if shutil.disk_usage(ROOT).free<FLOOR+remaining+STOP:raise RuntimeError('STAGING_DISK_GUARD')
    dst.write(b);remaining-=len(b)
   dst.flush();os.fsync(dst.fileno())
  if sha(p)!=sha(d):raise RuntimeError('STAGED_COPY_MISMATCH')
 for p,d in sources+extra+paths:copy(p,d)
 spec=importlib.util.spec_from_file_location('current_bootstrap_fixture',HERE/'full_bootstrap_fixture.py')
 fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
 config,request=fixture.make_plan()
 receipt={'source_lineitem_identity':fixture.identity(paths[0][0]),'reference_identity':fixture.identity(paths[1][0])}
 emit(HERE/'input-copy-receipt.json',receipt)
 packages=fixture.extract_canonical_packages()
 for name in ('bootstrap','telemetry-limit-launcher','telemetry-extension'):
  copy(HERE/'input'/name,bundle/'binaries'/name)
 plan={'schema_version':1,'scope':'HOST_ONLY_ACTUAL_BOOTSTRAP_FIXTURE','qualification_state':'PREPARED_NOT_EXECUTED','execution_status':'NOT_RUN',
       'container_image':fixture.IMAGE,'network':'none','container_memory_bytes':768*1024**2,'memory_is_lambda_prediction':False,
       'worker_fixed_heap_bytes':16*1024**2,'helper_address_space_limit_bytes':40*1024**2,
       'request':request,'request_id':'fixture-full-bootstrap-request-v1-001',
       'config_identity':config['_config_sha256'],'dataset_identity':config['_data_sha256'],
       'source_freeze_sha256':prepare.FREEZE_SHA,'build_manifest_identity':fixture.identity(ROOT/'evidence/build/manifest.json'),'packages':packages}
 emit(HERE/'fixture-plan.json',plan)
 bm=manifest(bundle,'selected-files.sha256.json')
 fm=manifest(HERE,'preparation-manifest.json',{'execution_status':'NOT_RUN'})
 emit(HERE/'stage-done.json',{'status':'STAGED_NOT_LAUNCHED','fixture_manifest_sha256':fm,'bundle_manifest_sha256':bm,'free_after':shutil.disk_usage(ROOT).free,'main_admission':False})
 print('STAGED_NOT_LAUNCHED',fm,bm)
if __name__=='__main__':stage()
