"""Isolated archived schema4 acceptance. Python denial only, not an OS sandbox."""
import argparse,contextlib,hashlib,importlib,io,json,os,socket,subprocess,sys
from pathlib import Path
LIVE=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10')
CAP=192*1024**2
def need(v,c):
 if not v:raise ValueError(c)
def encoded(v):return(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def sha(raw):return hashlib.sha256(raw).hexdigest()
def safe(root,relative):
 p=Path(relative);need(not p.is_absolute()and p.parts and '..'not in p.parts,'RELATIVE_PATH')
 parts=tuple(x.lower()for x in p.parts)
 need('sealed-reserve'not in parts and not(parts[:2]==('evidence','raw')and parts[2:] ==('reserve.jsonl',)) and not(parts[:3]==('evidence','attempts','reserve')),'RESERVE_DATA_DENIED')
 q=root/p;need(not any(x.is_symlink()for x in(q,*q.parents)),'SYMLINK');return q
def read(root,ref):
 need(set(ref)=={'path','bytes','sha256'} and type(ref['bytes'])is int and 0<=ref['bytes']<=CAP,'REF_BOUND');p=safe(root,ref['path']);a=p.stat()
 with p.open('rb')as f:b=f.read(ref['bytes']+1)
 z=p.stat();ident=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_mode)
 need(ident(a)==ident(z)and len(b)==ref['bytes']and sha(b)==ref['sha256'],'REF_CHANGED');return b
def compare_provenance(old,new,rewrites):
 """Only declared output paths may differ; all other structure/hash fields exact."""
 import copy
 normalized=copy.deepcopy(new);need(len(old['outputs'])==len(new['outputs'])==len(rewrites),'PROVENANCE_OUTPUT_ARITY')
 for a,b in zip(old['outputs'],normalized['outputs']):
  need(b['path']in rewrites and rewrites[b['path']]==a['path'],'PROVENANCE_OUTPUT_PATH');b['path']=rewrites[b['path']]
 need(normalized==old,'PROVENANCE_CHANGED');return rewrites
@contextlib.contextmanager
def denied_external():
 from unittest.mock import patch
 def denied(*a,**k):raise RuntimeError('PYTHON_NETWORK_SUBPROCESS_DENIED')
 with patch.object(socket,'socket',denied),patch.object(socket,'create_connection',denied),patch.object(socket,'getaddrinfo',denied),patch.object(subprocess,'Popen',denied),patch.object(os,'system',denied),patch.object(os,'posix_spawn',denied),patch.object(os,'posix_spawnp',denied):yield

def accept(root,context,output,native):
 """Core seam supports labelled synthetic fixtures; Native below supplies real APIs."""
 need(set(context)=={'schema','closure','archive_manifest','model','evaluation_authority','report','exports','bootstrap_source','remote_audit_receipt'},'CONTEXT_FIELDS');need(context['schema']=='SCHEMA4_OFFLINE_ACCEPTANCE_V1','SCHEMA')
 refs=context['closure'];need(isinstance(refs,list)and len(refs)<=100000 and len({r['path']for r in refs})==len(refs),'FINITE_CLOSURE');bound={r['path']:r for r in refs}
 for ref in refs:read(root,ref)
 for key in ('archive_manifest','model','evaluation_authority','report','bootstrap_source','remote_audit_receipt'):need(context[key]['path']in bound and bound[context[key]['path']]==context[key],'ROLE_IN_CLOSURE')
 need(set(context['exports'])=={'discovery','auxiliary','confirmation'},'EXACT_EXPORT_BLOCKS')
 for pair in context['exports'].values():
  need(set(pair)=={'records','cells','provenance'},'EXPORT_ROLES')
  for ref in pair.values():need(bound.get(ref['path'])==ref,'EXPORT_IN_CLOSURE')
 manifest=json.loads(read(root,context['archive_manifest']));need(manifest.get('storage_contract')!='complete-s3-raw-bounded-local-v1' and not any(x.get('remote_reference')for x in manifest['files']),'ANALYSIS_LOCAL_MANIFEST_ONLY')
 for row in manifest['files']:need(bound.get(row['path'])==row,'ANALYSIS_MANIFEST_EXACT_LOCAL_CLOSURE');safe(root,row['path'])
 with denied_external():
  integrity=native.archive(root,safe(root,context['archive_manifest']['path']))
  comparisons=[]
  for block,expected in context['exports'].items():
   target=output/(block+'.jsonl');native.export(root,block,target)
   paths={'records':target,'cells':target.with_suffix('.cells.json'),'provenance':target.with_suffix('.provenance.json')}
   for role in ('records','cells'):need(paths[role].read_bytes()==read(root,expected[role]),'EXPORT_BYTES_MISMATCH:'+block+':'+role)
   old=json.loads(read(root,expected['provenance']));new=json.loads(paths['provenance'].read_bytes());rewrites={str(paths[k].relative_to(root)):expected[k]['path']for k in ('records','cells')};compare_provenance(old,new,rewrites)
   (output/(block+'.original-provenance.json')).write_bytes(encoded(old));comparisons.append({'block':block,'expected_output_path_rewrites':rewrites,'all_other_provenance_fields_equal':True})
  bundle=json.loads(read(root,context['model']));need(bundle.get('schema_version')==4,'SCHEMA4_ONLY')
  fit=native.refit(root,bundle)
  replay=native.replay(root,json.loads(read(root,context['evaluation_authority'])),bundle,context['report'],output/'replay.json')
  for ref in refs:read(root,ref)
 return {'status':'OFFLINE_SCHEMA4_ACCEPTANCE_REPRODUCED','archive':integrity,'exports':comparisons,'refit':fit,'replay':replay,'network':'PYTHON_SOCKET_SUBPROCESS_DENIED_NOT_OS_SANDBOX','fit_scope':'DISCOVERY_PLUS_QUALIFIED_AUXILIARY_ONLY','reserve_read':False,'full_remote_archive_audit_opaque_ref':context['remote_audit_receipt'],'full_remote_archive_reverified':False}

class Native:
 def __init__(self,root):
  self.root=root
  for name in ('archive','controller','model_production_adapter.pipeline'):
   module=importlib.import_module(name);need(Path(module.__file__).resolve().is_relative_to(root/'python'),'AMBIENT_MODULE:'+name)
  self.a=sys.modules['archive'];self.c=sys.modules['controller'];self.p=sys.modules['model_production_adapter.pipeline'];self.old=self.p.scientific_legacy(root);self.store=self.p.c.verified_main_store(root);self.catalog=json.loads((root/'config/preinvoke-catalog.json').read_bytes())['cells']
 def archive(self,root,path):return self.a.verify_manifest(root,path,integrity_only=True,allow_remote=False)
 def export(self,root,block,target):return self.c.export_block(root,block,target)
 def refit(self,root,bundle):
  from model_production_adapter.refit import reproduce
  return reproduce(self.p,root,bundle,self.store,self.catalog,self.old)
 def replay(self,root,authority,bundle,report,output):return self.p.replay_archive(root,authority,bundle,self.store,self.catalog,self.old,report,output)

def isolated_root(value):
 original=Path(value).absolute()
 need(not any(x.is_symlink()for x in(original,*original.parents)),'ARCHIVE_ROOT_SYMLINK')
 root=original.resolve(strict=True);live=LIVE.resolve(strict=True)
 need(root!=live and not root.is_relative_to(live)and not live.is_relative_to(root),'ISOLATED_ARCHIVE_ROOT_REQUIRED')
 return root

def main():
 p=argparse.ArgumentParser();p.add_argument('--archive-root',type=Path,required=True);p.add_argument('--context-ref',required=True);p.add_argument('--output',required=True);args=p.parse_args();root=isolated_root(args.archive_root);ref=json.loads(args.context_ref);context=json.loads(read(root,ref));bootstrap=read(root,context['bootstrap_source']);need(bootstrap==Path(__file__).read_bytes(),'EXACT_ARCHIVED_BOOTSTRAP_SOURCE');need(context['bootstrap_source']in context['closure'],'BOOTSTRAP_IN_CLOSURE');out=safe(root,args.output);need(Path(args.output).is_relative_to('evidence/qualification/offline-acceptance')and not out.exists(),'EXCLUSIVE_OUTPUT_NAMESPACE')
 bound={safe(root,r['path']).resolve()for r in context['closure']};bound.add(safe(root,ref['path']).resolve());bound.add(Path(__file__).resolve())
 # Preload numerical runtime before denial, never project modules.
 import numpy
 libraries={Path(sys.base_prefix).resolve(),Path(sys.prefix).resolve(),Path(numpy.__file__).resolve().parents[1]}
 for name,module in list(sys.modules.items()):
  f=getattr(module,'__file__',None)
  if f and Path(f).resolve().is_relative_to(LIVE/'python'):raise ValueError('AMBIENT_PROJECT_MODULE:'+name)
 project_names={p.stem for p in (root/'python').glob('*.py')}|{p.name for p in (root/'python').iterdir()if p.is_dir()and(p/'__init__.py').exists()}
 for name in project_names:need(name not in sys.modules,'PRELOADED_PROJECT_MODULE:'+name)
 oldpath=list(sys.path);sys.path[:]=[str(root/'python'),*[x for x in oldpath if x and any(Path(x).resolve().is_relative_to(lib)for lib in libraries)]];sys.dont_write_bytecode=True
 # Exact closure-only reads; generated output/action files are explicit write scopes.
 active={'on':True,'writes':[]}
 def audit(event,values):
  if not active['on']:return
  if event.startswith(('socket.','subprocess.'))or event in ('os.system','os.posix_spawn','os.fork','pty.spawn'):raise RuntimeError('OFFLINE_NETWORK_PROCESS_DENIED')
  if event=='open':
   file,mode,flags=values
   if not isinstance(file,int)and Path(file).suffix=='.pyc'and Path(file).is_relative_to(root)and not Path(file).exists():raise FileNotFoundError(file)
   if isinstance(file,int):return
   path=Path(os.path.abspath(file));safe(root,str(path.relative_to(root)))if path.is_relative_to(root)else None
   write=(isinstance(mode,str)and any(c in mode for c in 'wax+'))or(isinstance(flags,int)and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
   if write:need(any(path.is_relative_to(w)for w in active['writes']),'WRITE_OUTSIDE_OUTPUT')
   else:need(path in bound or any(path.is_relative_to(w)for w in active['writes'])or any(path.is_relative_to(lib)for lib in libraries),'READ_NOT_ARCHIVED_CLOSURE:'+str(path))
 sys.addaudithook(audit)
 try:
  # Bootstrap real run_action metadata has its own bounded archive-local namespace.
  active['writes']=[root/'evidence/actions',out]
  from actions import run_action
  need(Path(sys.modules['actions'].__file__).resolve()==root/'python/actions.py','ACTION_MODULE_ORIGIN')
  def callback(directory):
   active['writes']=[Path(directory),out];out.mkdir(parents=True,exist_ok=False)
   with denied_external():result=accept(root,context,out,Native(root))
   (out/'acceptance.json').write_bytes(encoded(result));return {'artifact_paths':[x for x in out.iterdir()if x.is_file()],'acceptance':result}
  result=run_action(root,'offline-schema4-analysis-acceptance',[sys.executable,str(Path(__file__).resolve()),*sys.argv[1:]],callback,inputs=[Path(__file__).resolve(),safe(root,ref['path']),*[safe(root,x['path'])for x in context['closure']]],why='Isolated archive-only discovery refit and confirmation frozen replay; no SDK or query.')
  print(json.dumps(result,sort_keys=True))
 finally:active['on']=False;sys.path[:]=oldpath
if __name__=='__main__':main()
