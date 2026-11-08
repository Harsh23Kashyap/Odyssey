"""Measure normal cache enforcement locally; never dispatch a research query."""
from pathlib import Path
import cProfile,pstats,json,time,sys,hashlib,shutil
r=Path(__file__).resolve().parents[1];sys.path.insert(0,str(r/'python'))
from actions import campaign_lock,atomic_create_json
from campaign import configuration
from remote_archive import enforce_cache,CacheHoldError
q=r/'Q/cache-enforcement-profile-v1';q.mkdir();config=configuration(r)
refs=[]
for name in ['remote_archive.py','campaign.py','current_native_qualification_transition.py']:
 p=r/'python'/name;refs.append({'path':str(p.relative_to(r)),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
atomic_create_json(q/'started.json',{'status':'STARTED','source_refs':refs,'query_invoked':False,'reserve_access':False,'timing_scope':'Instrumented local cache maintenance only; not Lambda performance','free_bytes':shutil.disk_usage(r).free})
prof=cProfile.Profile();start=time.monotonic_ns();result=None;error=None
with campaign_lock(r):
 prof.enable()
 try:result=enforce_cache(r,config)
 except CacheHoldError as e:error={'type':type(e).__name__,'message':str(e)}
 finally:prof.disable()
prof.dump_stats(str(q/'profile.pstats'));stats=pstats.Stats(prof);top=[]
for (file,line,name),(primitive,total,selftime,cumulative,callers) in sorted(stats.stats.items(),key=lambda item:item[1][3],reverse=True)[:30]:top.append({'file':file,'line':line,'function':name,'primitive_calls':primitive,'total_calls':total,'self_seconds':selftime,'cumulative_seconds':cumulative})
x={'status':'PROFILE_CAPTURED_CACHE_HOLD' if error else 'PROFILE_CAPTURED_CACHE_WITHIN_POLICY','elapsed_ns':time.monotonic_ns()-start,'result':result,'cache_error':error,'top_cumulative_functions':top,'query_invoked':False,'reserve_access':False,'source_changed':False,'free_bytes_after':shutil.disk_usage(r).free};atomic_create_json(q/'result.json',x)
print(json.dumps({'status':x['status'],'elapsed_ns':x['elapsed_ns'],'cache_error':error,'top_functions':top[:8],'free_bytes_after':x['free_bytes_after']}))
