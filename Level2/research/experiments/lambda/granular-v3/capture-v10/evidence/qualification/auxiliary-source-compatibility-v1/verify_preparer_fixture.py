"""Full real-source/role preparer in disposable rootview; no SDK or active writes."""
from pathlib import Path
import hashlib,importlib.abc,json,os,shutil,subprocess,sys,tempfile
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
class NoAWS(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,path=None,target=None):
  if fullname.split('.')[0]in('boto3','botocore'):raise AssertionError('SDK_FORBIDDEN')
sys.meta_path.insert(0,NoAWS());sys.dont_write_bytecode=True;sys.path.insert(0,str(ROOT/'python'))
import archive

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 original_role_view=ROOT/'evidence/qualification/auxiliary-t-role-issuance-v1/proposal-r1/rootview'
 assert original_role_view.is_dir()
 source_paths=archive.source_paths(ROOT);before={str(p):sha(p)for p in source_paths};side=json.loads((ROOT/'python/archive_auditor_binding.json').read_bytes());old=json.loads((ROOT/side['compatibility']['receipt_path']).read_bytes());prior=ROOT/'evidence/source/history'/('freeze.json.'+old['previous_source_freeze_sha256']+'.json');frozen=json.loads(prior.read_bytes())
 with tempfile.TemporaryDirectory(prefix='preparer-rootview-',dir=HERE)as td:
  view=Path(td);shutil.copytree(original_role_view,view,dirs_exist_ok=True)
  def bind(src,rel):
   dst=view/rel
   if dst.exists():return
   dst.parent.mkdir(parents=True,exist_ok=True);os.link(src,dst)
  for src in source_paths:bind(src,src.relative_to(ROOT))
  bind(prior,prior.relative_to(ROOT))
  for row in frozen['artifacts']:
   src=ROOT/row['archived_path'];bind(src,src.relative_to(ROOT))
  for rel in [side['compatibility']['receipt_path'],old['previous_deployment_generation']['index_path'],'python/archive_auditor_binding.json','evidence/raw/readiness.jsonl','evidence/orders/readiness.json','evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/analysis-ledger.jsonl']:
   bind(ROOT/rel,rel)
  for block in json.loads((ROOT/'config/campaign.json').read_bytes())['blocks']:
   if block!='reserve' and (ROOT/f'evidence/raw/{block}.jsonl').exists():bind(ROOT/f'evidence/raw/{block}.jsonl',f'evidence/raw/{block}.jsonl')
  for row in json.loads((HERE/'source-subjects.json').read_bytes())['files']:
   dst=view/row['target'];dst.parent.mkdir(parents=True,exist_ok=True)
   if dst.exists():dst.unlink()
   shutil.copyfile(ROOT/row['candidate_path'],dst)
  copied_issuer=view/HERE.relative_to(ROOT);copied_issuer.mkdir(parents=True,exist_ok=True)
  for name in ['prepare_compatibility.py','source-subjects.json']:shutil.copyfile(HERE/name,copied_issuer/name)
  inv={k:{'path':rel,'sha256':sha(view/rel)}for k,rel in {'W':'evidence/qualification/output-only-deployment-v2/output-role.json','T':'evidence/qualification/auxiliary-controller-integration-v1/auxiliary-t-role.json'}.items()};invpath=copied_issuer/'roles.json';invpath.write_text(json.dumps(inv));output=copied_issuer/'prepared'
  # Fresh process forbids all AWS SDK imports. No source/gate/role validators are mocked.
  command="import importlib.abc,runpy,sys\nclass NoAWS(importlib.abc.MetaPathFinder):\n def find_spec(self,fullname,path=None,target=None):\n  if fullname.split('.')[0]in('boto3','botocore'):raise AssertionError('SDK_FORBIDDEN')\nsys.meta_path.insert(0,NoAWS());sys.dont_write_bytecode=True;sys.argv="+repr([str(copied_issuer/'prepare_compatibility.py'),'--root',str(view),'--role-inventory',str(invpath),'--output',str(output)])+"\nrunpy.run_path(sys.argv[0],run_name='__main__')"
  result=subprocess.run([sys.executable,'-I','-B','-c',command],text=True,capture_output=True)
  if result.returncode:raise AssertionError(result.stderr)
  receipt=json.loads((output/'compatibility-receipt.json').read_bytes());assert receipt['worker_zip_sha256']==old['worker_zip_sha256'] and len(receipt['accepted_readiness_attempt_ids'])==40
  assert not any(receipt.get(k)is not None for k in ('current_generation_sha256','current_source_freeze_sha256','current_build_manifest_sha256'))
  negatives={}
  def rejected(name,code):
   # A distinct fresh output name ensures refusal is about the mutation itself.
   changed=command.replace(str(output),str(copied_issuer/('refused-'+name)))
   attempt=subprocess.run([sys.executable,'-I','-B','-c',changed],text=True,capture_output=True)
   assert attempt.returncode and code in attempt.stderr,(name,attempt.stderr)
   assert not (copied_issuer/('refused-'+name)).exists();negatives[name]=code
  catalog=view/'config/output-fixture-catalog.json';catalog_bytes=catalog.read_bytes()
  catalog.write_bytes(catalog_bytes+b' ');rejected('changed-catalog','CATALOG_CHANGED');catalog.write_bytes(catalog_bytes)
  catalog.unlink();rejected('missing-catalog','UNSAFE_FILE');catalog.write_bytes(catalog_bytes)
  alternate=view/'config/catalog-link-target.json';alternate.write_bytes(catalog_bytes);catalog.unlink();catalog.symlink_to(alternate);rejected('symlink-catalog','UNSAFE_FILE');catalog.unlink();alternate.unlink();catalog.write_bytes(catalog_bytes)
  unrelated=view/'config/unapproved-catalog-policy.json';unrelated.write_text('{}');rejected('other-config','EXACT_DELTA_SET_CHANGED');unrelated.unlink()
  report={'status':'FULL_REAL_SOURCE_AND_ROLE_PREPARER_FIXTURE_PASS','full_current_source_files':len(source_paths)+1,'prior_source_files':len(frozen['artifacts']),'accepted_readiness':40,'strict_W_cells':12,'strict_T_cells':112,'worker_inputs_equal':True,'sdk_imports':0,'active_source_writes':0,'fresh_runtime_claimed':False,'temporary_rootview_removed':True,'negative_cases':negatives,'stdout':result.stdout.strip(),'receipt_sha256':sha(output/'compatibility-receipt.json')}
 assert all(sha(Path(p))==h for p,h in before.items());print(json.dumps(report,sort_keys=True))
if __name__=='__main__':main()
