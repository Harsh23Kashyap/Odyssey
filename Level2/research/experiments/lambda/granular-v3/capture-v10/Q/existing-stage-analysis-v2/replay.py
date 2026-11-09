"""Reproduce the fixed 120-row stage table from its exact retained ledger prefixes.
This is a stage-table replay, not full campaign/model replay. Run under process
network denial; the probe below must receive EPERM/EACCES before analysis.
"""
from pathlib import Path
import csv,datetime,errno,hashlib,io,json,os,socket,uuid
OUT=Path(__file__).resolve().parent;CAP=OUT.parents[1];RUN=OUT/'replay-runs'/uuid.uuid4().hex
RUN.mkdir(parents=True);now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
def save(name,value):
 with (RUN/name).open('x') as f:json.dump(value,f,sort_keys=True,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
save('STARTED.json',{'schema_version':1,'campaign_id':'lambda-granular-v3-capture-r10','started_utc':now(),'scope':'Fixed stage-table reproduction only; no model fitting or reserve data'})
try:
 try:
  with socket.create_connection(('1.1.1.1',443),timeout=2):pass
 except OSError as e:
  if e.errno not in (errno.EPERM,errno.EACCES):raise RuntimeError('NETWORK_DENIAL_NOT_PROVEN:'+str(e)) from e
  denied={'errno':e.errno,'error_name':errno.errorcode[e.errno],'meaning':'Process network connection denied by OS sandbox'}
 else:raise RuntimeError('NETWORK_NOT_DENIED; refusing to call this offline replay')
 source=json.loads((OUT/'result.json').read_bytes());assert source['campaign_id']=='lambda-granular-v3-capture-r10' and source['status']=='PASS'
 selector=source['native_selector'];selected=[];prefixes={}
 for block in ['readiness','stress','overhead']:
  declared=source['sources'][block];relative='evidence/raw/'+block+'.jsonl';assert declared['path']==relative and type(declared['bytes']) is int and declared['bytes']>0
  path=CAP/relative;assert path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(CAP.resolve())
  with path.open('rb') as f:raw=f.read(declared['bytes'])
  assert len(raw)==declared['bytes'] and raw.endswith(b'\n') and hashlib.sha256(raw).hexdigest()==declared['sha256'],block
  prefixes[block]={'bytes':len(raw),'sha256':declared['sha256']};dispatch={}
  for line in raw.splitlines():
   r=json.loads(line);aid=r.get('attempt_id')
   if r.get('record_type')=='DISPATCH':dispatch[aid]=r;continue
   if r.get('record_type')!='OUTCOME':continue
   identity=dispatch.get(aid,{}).get('deployment_identity',{});o=r.get('observation') or r
   if not identity.get('function_name','').startswith(selector['deployment_function_prefix']) or identity.get('package_sha256')!=selector['worker_package_sha256']:continue
   if not all(o.get(k) is True for k in ['benchmark_eligible','query_correct','query_success','trace_complete','archive_complete','identity_complete','platform_join_complete','cleanup_success']) or o.get('qualification_errors')!=[]:continue
   counts=o.get('trace_identity_coverage',{}).get('checked_boundary_event_counts',{})
   if not all(counts.get(k,0)>0 for k in ['parquet.codec.bytes','parquet.values.decode','parquet.batch.decode_to_arrow']):continue
   stages=o.get('model_stages_ns',{});assert stages and 'handler_ns' in stages and all(type(v) is int and v>=0 for v in stages.values())
   difference=sum(v for k,v in stages.items() if k!='handler_ns')-stages['handler_ns'];assert difference==0
   selected.append({'attempt_id':aid,'block':block,'cell_id':o['cell_id'],'cohort':r.get('cohort'),'artifact_index_path':r.get('artifact_index_path'),'stage_sum_minus_handler_ns':difference,**stages})
 fixed=['attempt_id','block','cell_id','cohort','artifact_index_path','stage_sum_minus_handler_ns'];fields=fixed+sorted(set().union(*(set(x) for x in selected))-set(fixed));text=io.StringIO(newline='');writer=csv.DictWriter(text,fieldnames=fields,lineterminator='\n');writer.writeheader();writer.writerows(selected);raw=text.getvalue().encode()
 assert len(selected)==source['observations'] and hashlib.sha256(raw).hexdigest()==source['csv_sha256']
 with (RUN/'observations.csv').open('xb') as f:f.write(raw)
 save('terminal.json',{'schema_version':1,'campaign_id':'lambda-granular-v3-capture-r10','status':'STAGE_TABLE_REPRODUCED_WITH_OS_NETWORK_DENIED','finished_utc':now(),'observations':len(selected),'csv_sha256':hashlib.sha256(raw).hexdigest(),'prefixes':prefixes,'network_denial_probe':denied,'full_campaign_replay_claimed':False,'model_fit_performed':False,'reserve_access':False})
 print(json.dumps({'status':'STAGE_TABLE_REPRODUCED_WITH_OS_NETWORK_DENIED','observations':len(selected),'run_path':str(RUN.relative_to(CAP))}))
except BaseException as error:
 save('terminal.json',{'status':'FAILED','finished_utc':now(),'error_type':type(error).__name__,'error':str(error),'full_campaign_replay_claimed':False});raise
