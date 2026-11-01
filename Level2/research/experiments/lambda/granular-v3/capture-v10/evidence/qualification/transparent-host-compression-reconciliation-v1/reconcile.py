from pathlib import Path
import json,hashlib,stat
root=Path(__file__).resolve().parents[3];tx=root/'evidence/qualification/transparent-host-compression-transactions/actual-reviewed-v2-1'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb')as f:
  while b:=f.read(1048576):h.update(b)
 return h.hexdigest()
def common(p,row):
 s=p.lstat();assert stat.S_ISREG(s.st_mode) and not p.is_symlink()
 assert (s.st_size,stat.S_IMODE(s.st_mode),s.st_uid,s.st_gid,s.st_mtime_ns)==(row['bytes'],row['mode'],row['uid'],row['gid'],row['mtime_ns'])
 assert sha(p)==row['sha256'];return s
starts=list(tx.glob('*.STARTED.json'));done=list(tx.glob('*.DONE.json'));failed=list(tx.glob('*.FAILED.json'));assert(len(starts),len(done),len(failed))==(80,79,1)
for i in range(79):
 d=json.loads((tx/f'{i}.DONE.json').read_bytes());row=json.loads((tx/f'{i}.STARTED.json').read_bytes())['row'];assert d['before']==row
 s=common(root/row['path'],row);assert s.st_ino==d['after']['inode'] and s.st_ctime_ns==d['after']['ctime_ns'] and getattr(s,'st_flags',0)==32 and s.st_blocks*512==d['after']['allocated_bytes'];assert not(tx/f'{i}.compressed').exists()
f=json.loads((tx/'79.FAILED.json').read_bytes());assert f['error']=='NO_ALLOCATED_REDUCTION' and f['source_may_already_be_replaced']is False
row=json.loads((tx/'79.STARTED.json').read_bytes())['row'];s=common(root/row['path'],row);assert(s.st_ino,s.st_ctime_ns,getattr(s,'st_flags',0),s.st_blocks*512)==(row['inode'],row['ctime_ns'],row['flags'],row['allocated_bytes'])
stage=tx/'79.compressed';common(stage,row)
out={'status':'PARTIAL_TRANSACTION_FULLY_RECONCILED_NO_BLIND_RESUME','verified_replaced_files':79,'failed_unreplaced_file':row['path'],'failed_file_original_unchanged':True,'retained_staging_sha256':sha(stage),'allocated_bytes_saved':sum((d:=json.loads(p.read_bytes()))['before']['allocated_bytes']-d['after']['allocated_bytes']for p in done),'old_transaction_terminal_remains_failed':True,'query_admission':False}
p=Path(__file__).with_name('result.json');p.open('x').write(json.dumps(out,sort_keys=True,indent=2)+'\n');print(json.dumps(out,sort_keys=True))
