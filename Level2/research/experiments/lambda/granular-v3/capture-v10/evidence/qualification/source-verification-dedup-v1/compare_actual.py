"""One authorized read-only closure comparison; no hooks or SDK calls."""
import sys
sys.dont_write_bytecode=True
import hashlib,json,time
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE));import verifier
sys.path.insert(0,str(ROOT/'python'));import archive,campaign,actions
FREEZE='8bf792cf019c0f6ef69cb3b11340da30e84771b37acf43e1ab9683db86ec800c'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def snapshot():
 pins={str(Path(m.__file__).resolve().relative_to(ROOT)):sha(Path(m.__file__))for m in [archive,campaign,actions]};pins['evidence/source/freeze.json']=sha(ROOT/'evidence/source/freeze.json');return pins
before=snapshot();report={'scope':'LOCAL_READ_ONLY_ORIGINAL_NEW_SOURCE_CLOSURE_COMPARISON','before':before,'sdk_calls':0,'global_patches':False,'results':[]};failure=None
try:
 if before['evidence/source/freeze.json']!=FREEZE:raise ValueError('PINNED_FREEZE_CHANGED')
 replacement=verifier.build_verifier(ROOT,archive,campaign,actions)
 for name,fn in [('original',archive.verify_sources),('deduplicated',replacement)]:
  started=time.perf_counter()
  try:
   value=fn(ROOT);report['results'].append({'name':name,'status':'PASS','return_freeze_sha256':value,'elapsed_seconds':time.perf_counter()-started})
  except BaseException as e:
   report['results'].append({'name':name,'status':'FAIL','error_class':type(e).__name__,'error':str(e),'elapsed_seconds':time.perf_counter()-started});raise
 report['after']=snapshot()
 if report['before']!=report['after']:raise ValueError('SOURCE_OR_FREEZE_CHANGED_DURING_COMPARISON')
 if {x['return_freeze_sha256'] for x in report['results']}!={FREEZE}:raise ValueError('VERIFIER_OUTCOMES_DIFFER')
 report['status']='BOTH_PASS_SAME_FREEZE_SOURCE_PINS_UNCHANGED'
except BaseException as e:
 failure=e;report['status']='FAILED_PRESERVE_NO_RETRY';report['error_class']=type(e).__name__;report['error']=str(e);report['after']=snapshot()
finally:
 p=HERE/'actual-comparison-r1.json'
 with p.open('x') as f:json.dump(report,f,sort_keys=True,indent=2);f.write('\n')
 print(json.dumps(report,sort_keys=True))
if failure is not None:raise failure
