"""Prepare an uninstalled real-evidence T-role proposal in a fresh copied root view."""
import sys
sys.dont_write_bytecode=True
import argparse,contextlib,hashlib,json,os,types
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
INPUTS_SHA='5034bcbeb4b90b1f1603ef897ad273c53b69ef31ddb5dc67266f31f83ceb00d7'
FIXED_W='evidence/qualification/output-only-deployment-v2/output-role.json'
FIXED_T='evidence/qualification/auxiliary-controller-integration-v1/auxiliary-t-role.json'
W_ROOT='evidence/qualification/output-linux-renewal-safeids-v1/guest-output-r1'
SUMMARY=W_ROOT+'/result/summary.json'
BINDING=W_ROOT+'/result/run-plan-binding.json'
HASHLIST=W_ROOT+'/artifact-hashes.tsv'
W_REVIEW='evidence/qualification/output-only-deployment-v2/deployment-plan-windowed-v4/root-linux-review-r1.json'
W_QUAL='evidence/qualification/output-only-deployment-v2/qualification-packet-windowed-v5-r1/output-role-qualification.json'
def need(ok,code):
 if not ok:raise ValueError(code)
def sha(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def relative(value):
 p=Path(value);need(not p.is_absolute() and '..' not in p.parts and p.parts and not any('reserve' in x.lower() or 'confirmation' in x.lower() for x in p.parts),'ISSUER_PATH_SCOPE');return p
def rooted(root,rel,exists=True):
 root=Path(root);need(not root.is_symlink(),'ISSUER_ROOT_SYMLINK');p=root
 for part in relative(rel).parts:p/=part;need(not p.is_symlink(),'ISSUER_SYMLINK')
 if exists:need(p.is_file(),'ISSUER_INPUT_MISSING')
 return p
def stamp(p):
 s=p.stat();return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_mode,s.st_uid,s.st_gid,s.st_nlink)
def read(path):return json.loads(Path(path).read_bytes())
def write(path,value):
 path.parent.mkdir(parents=True,exist_ok=True);raw=(json.dumps(value,sort_keys=True,indent=2)+'\n').encode()
 with path.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
 return hashlib.sha256(raw).hexdigest()
def inputs(root):
 need(sha(HERE/'inputs.json')==INPUTS_SHA,'ISSUER_INPUT_INDEX_CHANGED');v=read(HERE/'inputs.json');need(v['files_count']==len(v['files'])<=600 and v['total_bytes']==sum(r['bytes'] for r in v['files'])<=512*1024**2,'ISSUER_INPUT_BOUNDS');logical=set();states={}
 for r in v['files']:
  relative(r['logical_path']);need(r['logical_path'] not in logical,'ISSUER_DUPLICATE_LOGICAL_PATH');logical.add(r['logical_path']);p=rooted(root,r['source_path']);before=stamp(p);need(p.stat().st_size==r['bytes'] and sha(p)==r['sha256'] and stamp(p)==before,'ISSUER_INPUT_CHANGED');states[r['source_path']]=before
 return v,states
def copy_exact(root,view,row,states):
 source=rooted(root,row['source_path']);need(stamp(source)==states[row['source_path']],'ISSUER_SOURCE_REPLACED');dest=rooted(view,row['logical_path'],exists=False);dest.parent.mkdir(parents=True,exist_ok=True);h=hashlib.sha256();n=0
 with source.open('rb') as f,dest.open('xb') as out:
  for b in iter(lambda:f.read(1048576),b''):out.write(b);h.update(b);n+=len(b)
  out.flush();os.fsync(out.fileno())
 need(n==row['bytes'] and h.hexdigest()==row['sha256'] and dest.stat().st_nlink==1 and stamp(source)==states[row['source_path']] and sha(source)==row['sha256'],'ISSUER_COPY_OR_SOURCE_CHANGED')
@contextlib.contextmanager
def loaders(view,expected):
 names=('layer_boundary','worker_roles','t_witness','auxiliary_roles');prior={n:sys.modules.get(n) for n in names};present={n:n in sys.modules for n in names};old_path=sys.path[:];modules={}
 try:
  for name in names:
   p=rooted(view,'python/'+name+'.py');need(sha(p)==expected[name+'.py'],'ISSUER_LOADER_SOURCE_CHANGED');m=types.ModuleType(name);m.__file__=str(p);m.__package__='';sys.modules[name]=m;exec(compile(p.read_bytes(),str(p),'exec'),m.__dict__);need(Path(m.__file__).resolve()==p.resolve(),'ISSUER_MODULE_ORIGIN');modules[name]=m
  yield modules
 finally:
  sys.path[:]=old_path
  for name in names:
   if present[name]:sys.modules[name]=prior[name]
   else:sys.modules.pop(name,None)
def verify_w_local(view):
 s=read(rooted(view,SUMMARY));q=read(rooted(view,W_QUAL));need(s.get('status')=='SUCCESS' and s.get('positive_cases')==6 and s.get('negative_cases')==5 and s.get('invocations')==11 and s.get('same_worker_process') is True and s.get('same_helper_process') is True and s.get('lambda_memory_qualification') is False and s.get('performance_claim') is False and s.get('deployed_execution')=='NOT_EXERCISED','W_LOCAL_SCOPE_CHANGED')
 need(q.get('local_linux_summary_sha256')==sha(rooted(view,SUMMARY)) and q.get('local_linux_run_plan_binding_sha256')==sha(rooted(view,BINDING)) and q.get('local_linux_artifact_hash_list_sha256')==sha(rooted(view,HASHLIST)) and q.get('deployed_execution')=='NOT_EXERCISED' and q.get('output_worker_invocation_count')==0,'W_LOCAL_QUALIFICATION_BINDING_CHANGED')
 count=0;seen=set()
 for line in rooted(view,HASHLIST).read_text().splitlines():
  digest,rel=line.split(None,1);rel=rel.strip();need(rel.startswith('./'),'W_HASHLIST_PATH');path=Path(W_ROOT)/relative(rel[2:]);need(str(path) not in seen and sha(rooted(view,path))==digest,'W_LOCAL_ARTIFACT_CHANGED');seen.add(str(path));count+=1
 need(count==246,'W_LOCAL_ARTIFACT_COUNT_CHANGED');return s

def prepare(root,destination):
 root=Path(root).absolute();need(root.resolve()==ROOT,'ISSUER_EXACT_ROOT_REQUIRED');v,states=inputs(root);destination=Path(destination);destination=destination if destination.is_absolute() else root/destination;need(destination.parent==HERE and destination.name not in ('sources','history') and not destination.exists() and not destination.is_symlink(),'ISSUER_FRESH_DESTINATION_REQUIRED');rooted(root,destination.relative_to(root),exists=False);destination.mkdir(exist_ok=False);view=destination/'rootview';view.mkdir()
 for row in v['files']:copy_exact(root,view,row,states)
 manifest=read(rooted(view,v['w_manifest']['path']));need(sha(rooted(view,v['w_manifest']['path']))==v['w_manifest']['sha256']=='6004d9229e5bb80ad5d7668835d61a8bf49b9ab2ae0477a71f4c4236584abf95','W_CANONICAL_MANIFEST_CHANGED')
 canonical_bytes=rooted(view,v['w_manifest']['path']).read_bytes();wp=rooted(view,FIXED_W,exists=False);wp.parent.mkdir(parents=True,exist_ok=True)
 with wp.open('xb') as f:f.write(canonical_bytes);f.flush();os.fsync(f.fileno())
 summary=verify_w_local(view);binding=read(rooted(view,v['bindings']['path']));workloads=read(rooted(view,'config/workloads.json'));templates={r['template_id']:r for r in workloads['operator_templates']};cells={r['cell_id']:r for r in workloads['operator_cells']};need(len(cells)==112 and len(binding['references'])==28,'T_COVERAGE_CHANGED');cfg=read(rooted(view,'config/campaign.json'))
 with loaders(view,v['source_modules']) as modules:
  wrole=modules['worker_roles'].load_output_role(view,cfg,FIXED_W,main_identity=manifest['main_identity']);need(len(wrole['catalog'])==12 and sorted(wrole['functions'])==[1769,10240],'W_ROLE_SCOPE_CHANGED');identity={key:manifest[key] for key in ('source_freeze_sha256','build_manifest_sha256','package_sha256','telemetry_layer_sha256')};witness=modules['t_witness'].FIXED_WITNESS_REFS
  refs=list(witness.values())+[{'path':rel,'sha256':sha(rooted(view,rel))} for rel in (W_QUAL,SUMMARY,BINDING,HASHLIST,W_REVIEW)]
  qual={'status':'PASSED_LOCAL_AUXILIARY_PREQUALIFICATION','proposal_only':True,'shared_worker_identity':identity,'claims':{'bounded_digest_witness':True,'local_t_fixture_witness':True,'aws_t_tested':False,'aws_w_tested':False},'scope':'LOCAL_FUNCTIONAL_W_AND_SYNTHETIC_T01_SHARED_SOURCE_ONLY','bootstrap_helper_memory_qualified':False,'local_t_witness_chain':witness,'evidence':refs,'w_local_cases':{'positive':summary['positive_cases'],'negative':summary['negative_cases'],'deployed_execution':'NOT_EXERCISED'},'controller_source_closure':'PENDING_RENEWAL','ordinary_campaign_qualification':'NOT_ISSUED','main_campaign_admitted':False}
  qrel=str((destination/'local-prequalification-proposal.json').relative_to(root));qh=write(destination/'local-prequalification-proposal.json',qual);write(rooted(view,qrel,exists=False),qual)
  tm={'schema_version':1,'status':'QUALIFIED_AUXILIARY_T_ROLE','proposal_only':True,'main_identity':manifest['main_identity'],'output_role_manifest_sha256':sha(wp),'shared_worker_identity':identity,'scope':{'kind':'exact_operator_cells','cells':sorted(cells)},'workloads_sha256':sha(rooted(view,'config/workloads.json')),'qualification':{'path':qrel,'sha256':qh},'cells':[dict(row,cell=cells[row['cell_id']],template=templates[cells[row['cell_id']]['template_id']]) for row in binding['cells']]}
  mh=write(destination/'auxiliary-t-role-candidate.json',tm);write(rooted(view,FIXED_T,exists=False),tm);role=modules['auxiliary_roles'].load_t_role(view,{'path':FIXED_T,'sha256':mh},workloads,manifest['main_identity'],wrole);need(len(role['cells'])==112,'REAL_T_LOADER_INCOMPLETE')
 for row in v['files']:need(stamp(rooted(root,row['source_path']))==states[row['source_path']] and sha(rooted(root,row['source_path']))==row['sha256'],'ISSUER_INPUT_CHANGED_AFTER_VALIDATION')
 result={'status':'STAGED_REAL_T_ROLE_PROPOSAL_VALIDATED_NOT_INSTALLED','rootview':str(view.relative_to(root)),'proposal_manifest_sha256':mh,'proposal_qualification_sha256':qh,'w_manifest_sha256':sha(wp),'t_plan_bindings':112,'independent_t_reference_bindings':28,'t_witness_documents':5,'w_local_positive_cases':6,'w_local_negative_cases':5,'copied_input_files':len(v['files']),'copied_input_bytes':v['total_bytes'],'hardlinks_created':0,'aws_calls':0,'worker_invocations':0,'memory_qualification':False,'active_mutations':False,'source_closure':'PENDING_CONTROLLER_RENEWAL_AND_CATALOG_NATIVE_INPUT_POLICY_REVIEW','ordinary_campaign_qualification':'NOT_ISSUED'}
 write(destination/'proposal-validation.json',result);return result

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--destination',type=Path);a=p.parse_args()
 if a.destination is None:
  v,_=inputs(a.root);print(json.dumps({'status':'OFFLINE_INPUT_PREFLIGHT_ONLY','files':v['files_count'],'bytes':v['total_bytes'],'aws_calls':0}));return
 print(json.dumps(prepare(a.root,a.destination),sort_keys=True))
if __name__=='__main__':main()
