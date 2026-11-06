"""Materialize exact Git sparse checkout and execute actual W preflight; no network/build."""
from __future__ import annotations
import argparse,contextlib,hashlib,importlib.util,io,json,os,runpy,shutil,subprocess,sys,tempfile
from pathlib import Path
from unittest.mock import patch
FLOOR=48*1024**3
CAP=Path('Level2/research/experiments/lambda/granular-v3/capture-v10')
WF=Path('.github/workflows/edinburgh-granular-v3-output-w-native-v5.yml')
REL=Path('evidence/qualification/current-output-w-hosted-v5')
def sha(raw):return hashlib.sha256(raw).hexdigest()
def require(v,c):
 if not v:raise ValueError(c)
def git(repo,*args,env=None):return subprocess.check_output(['git','-C',str(repo),*args],env=env,stderr=subprocess.PIPE)
def patterns(raw):
 blocks=[];current=None
 for line in raw.decode().splitlines():
  if line.strip()=='sparse-checkout: |':current=[];blocks.append(current);continue
  if current is not None:
   if line.startswith('            /'):current.append(line.strip())
   elif line.strip():current=None
 require(len(blocks)==2 and blocks[0]==blocks[1]and blocks[0],'BOTH_JOBS_SPARSE_PATTERNS_MUST_MATCH');return blocks[0]
def collect_refs(value,rows):
 if isinstance(value,dict):
  if {'path','bytes','sha256'}<=set(value):
   old=rows.get(value['path']);require(old is None or(old['bytes'],old['sha256'])==(value['bytes'],value['sha256']),'CONFLICTING_REFERENCE_IDENTITY');rows[value['path']]={k:value[k]for k in ('path','bytes','sha256')}
  else:
   for child in value.values():collect_refs(child,rows)
 elif isinstance(value,list):
  for child in value:collect_refs(child,rows)
def check(repo,commit,review_name,expected_error):
 env=dict(os.environ)
 for key in ('GIT_DIR','GIT_WORK_TREE','GIT_INDEX_FILE','GIT_COMMON_DIR','GIT_OBJECT_DIRECTORY','GIT_ALTERNATE_OBJECT_DIRECTORIES'):env.pop(key,None)
 commit=git(repo,'rev-parse',commit+'^{commit}',env=env).decode().strip();wfbytes=git(repo,'show',commit+':'+str(WF),env=env);sparse=patterns(wfbytes);tracked=git(repo,'ls-tree','-rlz',commit,env=env).split(b'\0');estimate=0;expected_selected=[]
 for entry in tracked:
  if not entry:continue
  metadata,name=entry.split(b'\t',1);path=name.decode();included=any(path==item[1:]or(item.endswith('/')and path.startswith(item[1:]))for item in sparse)
  if included:estimate+=int(metadata.split()[-1]);expected_selected.append(path)
 before=shutil.disk_usage(repo).free;require(before>=FLOOR+estimate+20*1024**2,'48GIB_FLOOR_PLUS_MATERIALIZATION_HEADROOM_REQUIRED')
 objects=Path(git(repo,'rev-parse','--git-path','objects',env=env).decode().strip());objects=(repo/objects).resolve()if not objects.is_absolute()else objects.resolve()
 with tempfile.TemporaryDirectory(prefix='W-exact-sparse-preflight-')as td:
  mirror=Path(td).resolve();subprocess.run(['git','init','--quiet',str(mirror)],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env);git(mirror,'config','core.sparseCheckout','true',env=env);git(mirror,'config','core.sparseCheckoutCone','false',env=env);git(mirror,'config','core.autocrlf','false',env=env);git(mirror,'config','gc.auto','0',env=env);(mirror/'.git/info/sparse-checkout').write_text('\n'.join(sparse)+'\n');(mirror/'.git/objects/info/alternates').write_text(str(objects)+'\n');git(mirror,'read-tree','-mu',commit,env=env);require(shutil.disk_usage(repo).free>=FLOOR,'DISK_FLOOR_AFTER_MATERIALIZATION')
  root=mirror/CAP;driverpath=root/REL/'hosted_w_driver_v5.py';contract=root/REL/'inputs-v5.json';review=root/REL/review_name;raw=review.read_bytes();require(sha(raw)=='47688ec624861b303ee63423627f56c345d168cfe8bd0c773467e07486ba9c3a','EXACT_ISSUED_V5_ROOT_REVIEW_REQUIRED');r=json.loads(raw);c=json.loads(contract.read_bytes());rows={};collect_refs(r['files'],rows);collect_refs({k:v for k,v in c.items()if k!='fixture_source_refs'},rows);audited=[]
  for rel,row in sorted(rows.items()):
   path=root/rel;present=path.is_file();actual_sha=sha(path.read_bytes())if present else None;audited.append({'reference':row,'materialized':present,'actual_sha256':actual_sha,'identity_matches':present and path.stat().st_size==row['bytes']and actual_sha==row['sha256']})
  spec=importlib.util.spec_from_file_location('actual_materialized_W_preflight',driverpath);driver=importlib.util.module_from_spec(spec);sys.modules[spec.name]=driver;spec.loader.exec_module(driver);outcome='PASSED';failure=None
  try:
   with patch.object(driver.platform,'system',return_value='Linux'),patch.object(driver.platform,'machine',return_value='x86_64'),patch.dict(os.environ,{'GITHUB_REF':'refs/heads/codex/lambda-granular-v3-r10','GITHUB_WORKSPACE':str(mirror)}):driver.preflight(root,contract,review,sha(raw))
  except Exception as error:outcome='REFUSED';failure={'class':type(error).__name__,'message':str(error)}
  phase_cli_results=[]
  if expected_error is None:
   require(outcome=='PASSED','ACTUAL_PREFLIGHT_REFUSED:'+str(failure));require(all(x['identity_matches']for x in audited),'ALL_RECURSIVE_REFS_MUST_MATCH_ON_SUCCESS')
   saved_argv=list(sys.argv)
   try:
    for phase in ('build','qualify'):
     stream=io.StringIO();sys.argv=[str(driverpath),'--root',str(root),'--contract',str(contract),'--review',str(review),'--review-sha256',sha(raw),'--phase',phase,'--stage',str(mirror/('UNEXECUTED-'+phase))]
     with patch.object(driver.platform,'system',return_value='Linux'),patch.object(driver.platform,'machine',return_value='x86_64'),patch.dict(os.environ,{'GITHUB_REF':'refs/heads/codex/lambda-granular-v3-r10','GITHUB_WORKSPACE':str(mirror)}),contextlib.redirect_stdout(stream):runpy.run_path(str(driverpath),run_name='__main__')
     require(stream.getvalue().strip()=='ISOLATED_W_HOSTED_PREFLIGHT_ONLY','ACTUAL_CLI_PREFLIGHT_ONLY_REQUIRED');require(not(mirror/('UNEXECUTED-'+phase)).exists(),'NO_PHASE_EXECUTION_ALLOWED');phase_cli_results.append({'phase':phase,'actual_driver_main_entrypoint':True,'stdout':stream.getvalue().strip(),'stage_created':False})
   finally:sys.argv=saved_argv
  else:require(outcome=='REFUSED'and failure['message']==expected_error,'EXPECTED_BASELINE_REFUSAL_NOT_REPRODUCED:'+str(failure))
  result={'schema':'actual-Git-sparse-W-preflight-test-v1','status':'EXPECTED_OLD_FAILURE_REPRODUCED'if expected_error else'ACTUAL_CORRECTED_SPARSE_PREFLIGHT_PASSED','commit':commit,'workflow_sha256':sha(wfbytes),'driver_sha256':sha(driverpath.read_bytes()),'review_sha256':sha(raw),'contract_sha256':sha(contract.read_bytes()),'sparse_patterns':sparse,'tracked_sparse_files_estimated':len(expected_selected),'tracked_sparse_bytes_estimated':estimate,'recursive_ref_count':len(rows),'recursive_ref_audit':audited,'actual_phase_CLI_results':phase_cli_results,'actual_preflight_outcome':outcome,'actual_failure':failure,'mocks':['platform.system=Linux','platform.machine=x86_64'],'simulated_GitHub_environment':{'GITHUB_REF':'refs/heads/codex/lambda-granular-v3-r10','GITHUB_WORKSPACE':'ACTUAL_RESOLVED_MATERIALIZED_TREE'},'pin_or_allrefs_mocked':False,'workflow_review_or_source_bytes_rewritten':False,'native_or_network_execution':False,'free_before_bytes':before,'free_with_tree_bytes':shutil.disk_usage(repo).free}
 result['temporary_materialization_removed']=True;result['free_after_cleanup_bytes']=shutil.disk_usage(repo).free;return result
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--repository',type=Path,required=True);p.add_argument('--commit',required=True);p.add_argument('--review-name',required=True);p.add_argument('--expected-error');p.add_argument('--receipt',type=Path,required=True);a=p.parse_args();require(not a.receipt.exists(),'FRESH_TEST_RECEIPT_REQUIRED');result=check(a.repository.resolve(),a.commit,a.review_name,a.expected_error);a.receipt.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n');print(json.dumps({k:v for k,v in result.items()if k!='recursive_ref_audit'},indent=2,sort_keys=True))
