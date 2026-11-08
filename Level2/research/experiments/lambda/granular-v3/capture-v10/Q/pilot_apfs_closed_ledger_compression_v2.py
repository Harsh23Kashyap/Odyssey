"""Test transparent compression on a new Q copy; canonical bytes stay untouched."""
from pathlib import Path
import hashlib,json,os,shutil,subprocess,sys,time
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'python'))
from actions import campaign_lock
source=root/'evidence/raw/calibration.jsonl';expected='4f8fd21a34545870d0076a4363ce3c523ab1e6a605d67692f7d7fb40ff95bcc4'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024**2),b''):h.update(b)
 return h.hexdigest()
def info(p):
 s=p.stat();return {'bytes':s.st_size,'allocated_bytes':s.st_blocks*512,'inode':s.st_ino,'links':s.st_nlink,'mode':s.st_mode,'uid':s.st_uid,'gid':s.st_gid,'mtime_ns':s.st_mtime_ns,'flags':getattr(s,'st_flags',None),'xattr_names':sorted(subprocess.check_output(['/usr/bin/xattr',str(p)],text=True).splitlines())}
out=root/'Q/apfs-closed-ledger-compression-pilot-v2';out.mkdir(exist_ok=False)
with campaign_lock(root):
 before=info(source);assert sha(source)==expected
 assert shutil.disk_usage(root).free>=48*1024**3+2*before['bytes']+64*1024**2
 target=out/'calibration-copy.jsonl';start=time.monotonic_ns()
 p=subprocess.run(['/usr/bin/ditto','--hfsCompression',str(source),str(target)],capture_output=True,text=True,timeout=120)
 (out/'ditto.stdout.log').write_text(p.stdout);(out/'ditto.stderr.log').write_text(p.stderr);assert p.returncode==0
 assert sha(target)==expected and sha(source)==expected and info(source)==before
 after=info(target);assert after['bytes']==before['bytes']
 r={'status':'Q_COPY_LOGICAL_BYTES_VERIFIED_CANONICAL_UNCHANGED','source_ref':{'path':str(source.relative_to(root)),'bytes':before['bytes'],'sha256':expected},'source_stat':before,'copy_stat':after,'copy_path':str(target.relative_to(root)),'copy_sha256':expected,'allocated_byte_difference_source_minus_copy':before['allocated_bytes']-after['allocated_bytes'],'elapsed_ns':time.monotonic_ns()-start,'canonical_mutation':False,'files_deleted':0,'source_or_gate_changes':False,'cloud_calls':0,'scope':'Filesystem compression capability pilot only; no headroom reclamation claimed because original retained'}
 (out/'result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
