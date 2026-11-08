"""Re-encode one closed ledger transparently, preserving every logical byte."""
from pathlib import Path
import hashlib,json,os,shutil,subprocess,sys,time,uuid
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'python'))
from actions import campaign_lock
source=root/'evidence/raw/calibration.jsonl';template=root/'Q/apfs-closed-ledger-compression-pilot-v2/calibration-copy.jsonl'
expected='4f8fd21a34545870d0076a4363ce3c523ab1e6a605d67692f7d7fb40ff95bcc4'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024**2),b''):h.update(b)
 return h.hexdigest()
def stat(p):
 s=p.stat();return {'bytes':s.st_size,'allocated_bytes':s.st_blocks*512,'inode':s.st_ino,'links':s.st_nlink,'mode':s.st_mode,'uid':s.st_uid,'gid':s.st_gid,'mtime_ns':s.st_mtime_ns,'flags':s.st_flags}
def write(p,v):
 with p.open('x') as f:json.dump(v,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
out=root/'Q/closed-calibration-transparent-compression-v1';out.mkdir(exist_ok=False)
with campaign_lock(root):
 before=stat(source);assert before['links']==1 and sha(source)==expected and sha(template)==expected
 assert stat(template)['flags']&32
 free_before=shutil.disk_usage(root).free;assert free_before>=48*1024**3+2*before['bytes']+64*1024**2
 temp=source.parent/('.calibration-compression-'+uuid.uuid4().hex+'.tmp')
 write(out/'intent.json',{'operation':'TRANSPARENT_STORAGE_REENCODING_LOGICAL_BYTES_UNCHANGED','source':str(source.relative_to(root)),'source_sha256':expected,'source_stat':before,'template':str(template.relative_to(root)),'temporary_path':str(temp.relative_to(root)),'free_before_bytes':free_before,'worker_invoked':False})
 subprocess.run(['/bin/cp','-c','-p',str(template),str(temp)],check=True,capture_output=True,text=True,timeout=30)
 assert sha(temp)==expected and sha(source)==expected
 candidate=stat(temp)
 for key in ('bytes','mode','uid','gid','mtime_ns'):assert candidate[key]==before[key],key
 assert candidate['links']==1 and candidate['flags']&32 and candidate['inode']!=stat(template)['inode']
 with temp.open('rb') as f:os.fsync(f.fileno())
 os.replace(temp,source)
 fd=os.open(source.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
 assert sha(source)==expected and not os.path.samefile(source,template)
 after=stat(source);free_after=shutil.disk_usage(root).free
 for key in ('bytes','mode','uid','gid','mtime_ns'):assert after[key]==before[key],key
 result={'status':'CLOSED_LEDGER_LOGICAL_IDENTITY_PRESERVED_TRANSPARENTLY_COMPRESSED','source':str(source.relative_to(root)),'sha256_before_and_after':expected,'source_stat_before':before,'source_stat_after':after,'free_before_bytes':free_before,'free_after_bytes':free_after,'observed_free_delta_bytes':free_after-free_before,'per_file_allocation_reduction_bytes':before['allocated_bytes']-after['allocated_bytes'],'pilot_template_retained':True,'independent_clone_inodes':True,'logical_data_deleted':False,'worker_or_cloud_calls':False,'source_config_build_or_gate_bytes_changed':False,'scope':'Storage encoding only; concurrent host activity may affect observed free-space delta'}
 write(out/'result.json',result);print(json.dumps(result))
