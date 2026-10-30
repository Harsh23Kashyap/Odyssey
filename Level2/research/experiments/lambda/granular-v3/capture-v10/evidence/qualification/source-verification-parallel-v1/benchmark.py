"""Root-only comparison recipe; default does not import/open the campaign."""
import sys
sys.dont_write_bytecode=True
import argparse,hashlib,json,os,time
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
FREEZE='8bf792cf019c0f6ef69cb3b11340da30e84771b37acf43e1ab9683db86ec800c'
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def need(v,c):
 if not v:raise ValueError(c)
def main():
 p=argparse.ArgumentParser();p.add_argument('--benchmark-readonly',action='store_true');p.add_argument('--workers',type=int,choices=[1,2,4],default=4);p.add_argument('--order',choices=['sequential-first','parallel-first'],default='sequential-first');p.add_argument('--output',type=Path);a=p.parse_args()
 if not a.benchmark_readonly:print(json.dumps({'status':'ROOT_ONLY_RECIPE_NOT_EXECUTED','campaign_inputs_opened':False,'sdk_calls':0}));return
 need(a.output is not None,'FRESH_OUTPUT_REQUIRED');out=a.output.absolute();need(out.parent==HERE and not out.exists()and not out.is_symlink(),'FRESH_PACKAGE_CHILD_REQUIRED');q=out
 while q!=q.parent:need(not q.is_symlink(),'OUTPUT_SYMLINK');q=q.parent
 sys.path[:0]=[str(HERE),str(ROOT/'python')];import parallel_verifier,archive,campaign,actions
 paths={**{name:ROOT/'python'/(name+'.py')for name in ['archive','campaign','actions']},'freeze':ROOT/'evidence/source/freeze.json','parallel_code':HERE/'parallel_verifier.py','sequential_code':HERE/'pinned_sequential.py','benchmark_code':Path(__file__)}
 before={name:sha(f)for name,f in paths.items()};need(before['freeze']==FREEZE,'FIXED_FREEZE_CHANGED');stats={};seq=parallel_verifier.pinned_sequential.build_verifier(ROOT,archive,campaign,actions);par=parallel_verifier.build_verifier(ROOT,archive,campaign,actions,workers=a.workers,stats=stats);out.mkdir(mode=0o700)
 report={'status':'RUNNING_LOCAL_READONLY_COMPARISON','before':before,'order':a.order,'workers':a.workers,'results':[],'sdk_calls':0,'active_hooks_installed':False};error=None
 try:
  order=[('sequential_dedup',seq),('parallel_digests',par)]
  if a.order=='parallel-first':order.reverse()
  for name,fn in order:
   start=time.perf_counter();value=fn(ROOT);report['results'].append({'name':name,'seconds':time.perf_counter()-start,'return_freeze_sha256':value})
  report['parallel_stats']=dict(stats);report['after']={name:sha(f)for name,f in paths.items()};need(report['before']==report['after'],'SOURCE_OR_FREEZE_CHANGED');need({r['return_freeze_sha256']for r in report['results']}=={FREEZE},'OUTCOMES_DIFFER');report['status']='BOTH_PASS_SAME_FREEZE_LOCAL_TIMINGS_ONLY'
 except BaseException as e:error=e;report.update(status='FAILED_PRESERVE_NO_AUTOMATIC_RETRY',error_class=type(e).__name__,error=str(e),parallel_stats=dict(stats));report['after']={name:sha(f)for name,f in paths.items()}
 finally:
  with(out/'comparison.json').open('x')as f:json.dump(report,f,sort_keys=True,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
  print(json.dumps(report,sort_keys=True))
 if error is not None:raise error
if __name__=='__main__':main()
