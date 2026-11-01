from pathlib import Path
import hashlib,json,stat,time,zlib
R=Path(__file__).resolve().parents[3]
M=R/'evidence/qualification/historical-eight-intermediate-eligibility-v1/manifest.json'
assert hashlib.sha256(M.read_bytes()).hexdigest()=='a6468f13a3a0f6179549feeeacf6945deb4f5c51f813057a9a66c70c846088a1'
row=json.loads(M.read_bytes())['selection'][0];p=R/row['path'];done=R/'evidence/qualification/historical-eight-s3-transactions/actual-preserve-v2-1/0.DONE.json'
assert not done.exists(),'FILE_ZERO_ALREADY_DONE_NO_OPEN'
for a in [p,*p.parents]:assert not a.is_symlink()
def stable(s):return(s.st_dev,s.st_ino,s.st_size,s.st_mode,s.st_uid,s.st_gid,s.st_nlink,s.st_mtime_ns,s.st_ctime_ns,getattr(s,'st_flags',0))
before=p.lstat();assert stat.S_ISREG(before.st_mode)and before.st_nlink==1
old=row['stat'];assert all(getattr(before,{'dev':'st_dev','inode':'st_ino','bytes':'st_size','mode':'st_mode','uid':'st_uid','gid':'st_gid','nlink':'st_nlink','mtime_ns':'st_mtime_ns','ctime_ns':'st_ctime_ns'}.get(k,'st_flags'),0)==v for k,v in old.items()if k!='allocated_bytes')
assert not done.exists(),'FILE_ZERO_COMPLETED_BEFORE_OPEN'
h=hashlib.sha256();encoded=hashlib.sha256();decoded=hashlib.sha256();n=cn=dn=0;header=b'';c=zlib.compressobj(1,zlib.DEFLATED,31);d=zlib.decompressobj(31)
def consume(b):
 global cn,dn,header
 if not b:return
 header=(header+b)[:10];cn+=len(b);encoded.update(b)
 while b:
  out=d.decompress(b,1024**2);dn+=len(out);decoded.update(out);b=d.unconsumed_tail
start=time.monotonic_ns()
with p.open('rb')as f:
 assert stable(p.lstat())==stable(before)
 while b:=f.read(1024**2):h.update(b);n+=len(b);consume(c.compress(b))
 consume(c.flush())
elapsed=time.monotonic_ns()-start
assert stable(p.lstat())==stable(before);assert h.hexdigest()==row['sha256']and dn==n and decoded.hexdigest()==h.hexdigest()and d.eof and not d.unused_data
print(json.dumps({'status':'READ_ONLY_SINGLE_FILE_STREAMED_GZIP_LEVEL1_AND_ROUNDTRIP_VERIFIED','original_bytes':n,'encoded_bytes':cn,'encoded_sha256':encoded.hexdigest(),'original_sha_matches_bound_manifest':True,'decoded_bytes':dn,'decoded_sha_equals_original':True,'input_metadata_stable':True,'elapsed_ns':elapsed,'encoded_fraction':cn/n,'gzip_header_hex':header.hex(),'gzip_semantics':'zlib gzip wrapper level1, mtime zero; CRC32+ISIZE trailer validated by complete decompressor; no filename; concatenated members absent','buffer_bytes':1024**2,'disk_spool_bytes':0,'benchmark_scope':'Only eligibility row0; no extrapolated main1643 ratio or network speed claim'}))
