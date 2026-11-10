"""Restore only the missing indexed historical derivative, with exact byte proof."""
from pathlib import Path
import datetime,gzip,hashlib,json,os,shutil,stat,sys,uuid
Q=Path(__file__).resolve().parent
CAP=Q.parents[1]
sys.path.insert(0,str(CAP/'python'))
import actions
SHA='2f8c8f6acac027dc644d8426fd84fdd5d0e9f7623d0e5baacf9a7f33cc5f7965'
GZSHA='e3a7f5e3759e1e5f897d4cbba73dd811ba5f4e0941b343898669df3b1d2d42e9'
SIZE=764802755
MIN=51539607552
SOURCE=Q/'operator-metrics.jsonl.gz'
INDEX=CAP/'evidence/historical/v2/index.json'
TARGET=CAP/'evidence/historical/v2/operator-metrics.jsonl'
def need(ok,message):
 if not ok:raise RuntimeError(message)
def body(directory):
 index_raw=INDEX.read_bytes();index=json.loads(index_raw)
 need(index['operator_metrics']=={'path':str(TARGET.relative_to(CAP)),'sha256':SHA},'INDEX_BINDING')
 need(not TARGET.exists() and not TARGET.is_symlink(),'TARGET_ALREADY_EXISTS')
 need(stat.S_ISREG(SOURCE.lstat().st_mode),'SOURCE_NOT_REGULAR')
 need(actions.digest(SOURCE)==GZSHA,'COMPRESSED_SOURCE_SHA')
 before=shutil.disk_usage(TARGET.parent).free
 need(before>=MIN+SIZE+256*1024**2,'INSUFFICIENT_PREDICTED_HEADROOM')
 temp=TARGET.with_name('.historical-restore-'+uuid.uuid4().hex+'.tmp')
 count=lines=0;h=hashlib.sha256()
 try:
  with gzip.open(SOURCE,'rb') as inp, temp.open('xb') as out:
   while chunk:=inp.read(1024*1024):
    need(shutil.disk_usage(TARGET.parent).free>=MIN+len(chunk),'FREE_SPACE_GUARD')
    need(count+len(chunk)<=SIZE,'DECODED_SIZE_EXCEEDED')
    out.write(chunk);h.update(chunk);count+=len(chunk);lines+=chunk.count(b'\n')
   out.flush();os.fsync(out.fileno())
  need(count==SIZE and h.hexdigest()==SHA and lines==1251536,'FULL_DECODE_BODY_MISMATCH')
  need(INDEX.read_bytes()==index_raw,'INDEX_CHANGED')
  os.link(temp,TARGET);temp.unlink()
  result={'status':'INDEXED_HISTORICAL_NORMALIZED_FILE_RESTORED_EXACTLY','completed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'target_path':str(TARGET.relative_to(CAP)),'bytes':count,'sha256':h.hexdigest(),'metric_rows':lines,'compressed_source_sha256':GZSHA,'gzip_full_readback_passed':True,'index_bytes_unchanged':True,'raw_ledgers_changed':False,'historical_timers_inferred':False,'source_reproducibility_status':index['source_reproducibility'],'free_bytes_before':before,'free_bytes_after':shutil.disk_usage(TARGET.parent).free,'query_invoked':False,'cloud_calls':False}
  p=Q/'restoration.result.json';actions.atomic_create_json(p,result)
  return {**result,'artifact_paths':[p,TARGET]}
 except Exception as exc:
  actions.atomic_create_json(Q/'restoration.failure.json',{'status':'FAILED','error':repr(exc),'temporary_path':str(temp.relative_to(CAP)),'temporary_bytes':temp.stat().st_size if temp.exists() else None});raise
receipt=actions.run_action(CAP,'restore-exact-historical-normalized-metrics',[sys.executable,str(Path(__file__).resolve())],body,inputs=[Path(__file__).resolve(),SOURCE,INDEX,Q/'regeneration.result.json'],why='Restore a missing derived historical table only after regenerating its exact indexed SHA from hash-verified copied raw ledgers; no source/index/timer/query changes')
print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status'],'result':receipt['result']}))
