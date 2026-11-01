"""Finite3VM lossless preservation primitives. No implicit root approval or SDK creation."""
import hashlib,json,os,stat,tarfile,gzip,io,subprocess,importlib.util
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];HERE=Path(__file__).resolve().parent
PREFIX='evidence/qualification/memory-probe/full-system-x86-v1/'
PATHS=(PREFIX+'run-002/guest.qcow2',PREFIX+'run-003/guest.qcow2',PREFIX+'downloads-001/noble-server-cloudimg-amd64.img')
BUCKET='harsh-lambda-full-v1-356764711652';REMOTE='campaigns/lambda-granular-v3-capture-r10/qualification-host/full-system-x86-v1/vm-originals-preservation-v1'
WORKER_MIN=51539607552;SPOOL_CAP=2*1024**3;META_RESERVE=160*1024**2;JSON_CAP=4*1024**2
OLD='evidence/qualification/old-host-debug-lossless-reclaim-tool-v6/tool.py'
OLD_SHA='8337039acdf9fa3a524132ae470f735aa9348da052c222b10f411dedaddc4b03'
def need(ok,why):
 if not ok:raise ValueError(why)
def encoded(v):return(json.dumps(v,sort_keys=True,indent=2)+'\n').encode()
def digest(p):
 h=hashlib.sha256()
 with p.open('rb')as f:
  for b in iter(lambda:f.read(1024**2),b''):h.update(b)
 return h.hexdigest()
def safe(root,name):
 p=Path(name);need(not p.is_absolute()and '..'not in p.parts,'UNSAFE_PATH');q=root
 for part in p.parts:q/=part;need(not q.is_symlink(),'ANCESTOR_OR_LEAF_SYMLINK')
 return q
def identity(p):
 s=p.lstat();need(stat.S_ISREG(s.st_mode)and s.st_nlink==1,'REGULAR_SINGLE_LINK_REQUIRED');return {'dev':s.st_dev,'ino':s.st_ino,'bytes':s.st_size,'mtime_ns':s.st_mtime_ns,'ctime_ns':s.st_ctime_ns,'mode':s.st_mode,'uid':s.st_uid,'gid':s.st_gid,'allocated_bytes':s.st_blocks*512,'nlink':s.st_nlink}
def ref(root,p):return{'path':str(p.relative_to(root)),'bytes':p.stat().st_size,'sha256':digest(p)}
def checked(root,v):
 p=safe(root,v['path']);need(p.is_file()and p.stat().st_size==v['bytes']and digest(p)==v['sha256'],'REFERENCE_CHANGED');return p
def publish(p,value):
 raw=encoded(value);need(len(raw)<=JSON_CAP,'METADATA_CAP');p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('xb')as f:f.write(raw);f.flush();os.fsync(f.fileno())
 fd=os.open(p.parent,os.O_RDONLY)
 try:os.fsync(fd)
 finally:os.close(fd)
def rows(plan):
 values=plan['files'];need(len(values)==3 and tuple(x['path']for x in values)==PATHS,'EXACT_THREE_BODY_SCOPE');return values
def assert_sources(root,plan):
 for row in rows(plan):
  p=safe(root,row['path']);need(identity(p)==row['stat'],'SOURCE_STAT_CHANGED');need(digest(p)==row['sha256']and identity(p)==row['stat'],'SOURCE_BODY_CHANGED')
def protect(root,plan):
 for v in plan['protected_refs']:checked(root,v)
def live(root):
 p=subprocess.run(['/bin/ps','-axo','pid=,comm='],capture_output=True,text=True);need(p.returncode==0 and not p.stderr.strip()and not any('qemu-system' in x for x in p.stdout.splitlines()),'LIVE_QEMU_OR_PROCESS_CHECK_FAILED')
 p=subprocess.run(['/usr/sbin/lsof','-n','-P','-Fpn','--',*[str(safe(root,x))for x in PATHS if safe(root,x).exists()]],capture_output=True,text=True);need(p.returncode in(0,1)and not p.stdout.strip()and not p.stderr.strip(),'SELECTED_OPEN_OR_LSOF_FAILED')
def backing(root,plan):
 for name in PATHS:
  run=subprocess.run(['/opt/homebrew/bin/qemu-img','info','--output=json',str(safe(root,name))],capture_output=True,text=True);need(run.returncode==0 and not run.stderr.strip(),'QEMU_HEADER_INSPECTION_FAILED');v=json.loads(run.stdout)
  if name==PATHS[2]:need(v.get('format')in ('raw','qcow2')and not v.get('backing-filename'),'BASE_MUST_BE_SELF_CONTAINED')
  else:need(v.get('format')=='qcow2'and v.get('backing-filename')==str(root/PATHS[2]),'EXACT_BACKING_CHAIN_REQUIRED')
  if v.get('format')=='qcow2':need(v.get('dirty-flag')is False and v.get('format-specific',{}).get('data',{}).get('corrupt')is False,'DIRTY_OR_CORRUPT_IMAGE')
  need(v==plan['qemu_headers'][name],'PINNED_HEADER_CHANGED')

def old_verifier(root):
 p=safe(root,OLD);need(digest(p)==OLD_SHA,'ORIGINAL_ARCHIVE_VERIFIER_CHANGED');s=importlib.util.spec_from_file_location('vm_original_archive_verifier',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m.verify_archive
def index(plan):return{'schema_version':1,'rows':[{'path':r['path'],'bytes':r['stat']['bytes'],'mode':stat.S_IMODE(r['stat']['mode']),'sha256':r['sha256'],'original_stat':r['stat']}for r in rows(plan)],'backing_chain':{name:PATHS[2]for name in PATHS[:2]},'encoding':'LOSSLESS_ORIGINAL_BYTES_HEADERS_UNCHANGED'}
class Spool:
 def __init__(self,f,free):self.f=f;self.free=free;self.total=0
 def write(self,b):
  need(self.total+len(b)<=SPOOL_CAP,'BOUNDED_COMPRESSED_SPOOL_EXCEEDED');need(self.free()>=META_RESERVE+len(b),'PHYSICAL_METADATA_RESERVE');n=self.f.write(b);self.total+=n;return n
 def flush(self):self.f.flush()
def pack(root,plan,out,free,*,inspect,authorization=None):
 need(not out.exists()and out.is_relative_to(root/'evidence/qualification'),'NEW_OWNED_OUTPUT_REQUIRED');safe(root,str(out.relative_to(root)));need(free()>=META_RESERVE+2*SPOOL_CAP,'BOUNDED_TWO_SPOOL_PHYSICAL_RESERVE');assert_sources(root,plan);protect(root,plan);before=inspect(root,plan);idx=index(plan);out.mkdir(parents=True);publish(out/'pack-intent.json',{'status':'PACK_STARTED_ORIGINALS_PRESERVED','plan':plan,'index':idx,'inspection':before,'authorization':authorization});partial=out/'archive.partial.tar.gz'
 try:
  with partial.open('xb')as f:
   writer=Spool(f,free)
   with gzip.GzipFile(fileobj=writer,mode='wb',mtime=0,filename='')as zipped:
    with tarfile.open(fileobj=zipped,mode='w|')as archive:
     raw=encoded(idx);member=tarfile.TarInfo('index.json');member.size=len(raw);member.mode=0o444;archive.addfile(member,io.BytesIO(raw))
     seen=set()
     for row in rows(plan):
      if row['sha256']in seen:continue
      member=tarfile.TarInfo('objects/'+row['sha256']);member.size=row['stat']['bytes'];member.mode=0o444
      with safe(root,row['path']).open('rb')as body:archive.addfile(member,body)
      seen.add(row['sha256'])
   f.flush();os.fsync(f.fileno())
  old_verifier(root)(partial,idx);assert_sources(root,plan);protect(root,plan);need(inspect(root,plan)==before,'PROTECTED_REFERENCE_OR_LIVENESS_CHANGED');final=out/'archive.tar.gz';os.link(partial,final);partial.unlink();publish(out/'index.json',idx);receipt={'status':'LOSSLESS_FULL_DECODE_VERIFIED_ORIGINALS_UNTOUCHED','authorization':authorization,'archive_ref':ref(root,final),'index_ref':ref(root,out/'index.json'),'pack_intent_ref':ref(root,out/'pack-intent.json'),'selected_paths':list(PATHS),'decoded_bytes':sum(x['stat']['bytes']for x in rows(plan)),'dispatch_admitted':False};publish(out/'archive-receipt.json',receipt);return receipt
 except BaseException as e:publish(out/'failure.json',{'status':'FAILED_NO_ORIGINAL_UNLINK','type':type(e).__name__,'message':str(e)[:2048]});raise
def get_verified(s3,bucket,key,version,destination,expected,free):
 args={'Bucket':bucket,'Key':key}
 if version is not None:args['VersionId']=version
 response=s3.get_object(**args);body=response['Body'];h=hashlib.sha256();count=0
 try:
  need(response.get('ContentLength')==expected['bytes'] and (version is None or response.get('VersionId')==version),'REMOTE_LENGTH_OR_VERSION_MISMATCH')
  with destination.open('xb')as f:
   for chunk in iter(lambda:body.read(1024**2),b''):
    count+=len(chunk);need(count<=expected['bytes']and count<=SPOOL_CAP and free()>=META_RESERVE+len(chunk),'GET_SPOOL_CAP_OR_RESERVE');f.write(chunk);h.update(chunk)
   f.flush();os.fsync(f.fileno())
 finally:body.close()
 need(count==expected['bytes']and h.hexdigest()==expected['sha256'],'FULL_GET_SHA_MISMATCH');return {'bucket':bucket,'key':key,'version_id':response.get('VersionId'),'bytes':count,'sha256':h.hexdigest(),'request_id':response.get('ResponseMetadata',{}).get('RequestId'),'verification':'DOWNLOADED_FULL_OBJECT_SHA256','local_spool_ref':ref(ROOT,destination) if destination.is_relative_to(ROOT) else {'path':str(destination),'bytes':count,'sha256':h.hexdigest()}}
def offload(root,plan,archive_receipt,out,s3,free,*,inspect,authorization=None):
 archive=checked(root,archive_receipt['archive_ref']);idx=json.loads(checked(root,archive_receipt['index_ref']).read_bytes());need(idx==index(plan),'ARCHIVE_INDEX_CHANGED');old_verifier(root)(archive,idx);assert_sources(root,plan);protect(root,plan);before=inspect(root,plan);need(not out.exists(),'NEW_OFFLOAD_OUTPUT_REQUIRED');safe(root,str(out.relative_to(root)));out.mkdir(parents=True);key=REMOTE+'/'+hashlib.sha256(encoded(plan)).hexdigest()+'/'+archive_receipt['archive_ref']['sha256']+'/archive.tar.gz';publish(out/'upload-intent.json',{'bucket':BUCKET,'key':key,'archive_ref':archive_receipt['archive_ref'],'plan_sha256':hashlib.sha256(encoded(plan)).hexdigest(),'originals_preserved':True,'authorization':authorization})
 # One conditional write only. Ambiguous/failed write is preserved; never retry,
 # overwrite, infer nonexecution or authorize unlink from HEAD alone.
 with archive.open('rb')as body:put=s3.put_object(Bucket=BUCKET,Key=key,Body=body,ContentLength=archive_receipt['archive_ref']['bytes'],IfNoneMatch='*',Metadata={'sha256':archive_receipt['archive_ref']['sha256']})
 downloaded=out/'remote-fullget.tar.gz';proof=get_verified(s3,BUCKET,key,put.get('VersionId'),downloaded,archive_receipt['archive_ref'],free);proof['local_spool_ref']=ref(root,downloaded);old_verifier(root)(downloaded,idx);assert_sources(root,plan);protect(root,plan);need(inspect(root,plan)==before,'OFFLOAD_CONTEXT_CHANGED');receipt={'status':'REMOTE_FULL_GET_AND_DECODE_RESTORE_PROOF_ORIGINALS_PRESERVED','authorization':authorization,'archive_receipt':archive_receipt,'upload_intent_ref':ref(root,out/'upload-intent.json'),'remote_full_get':proof,'decoded_exact_index':idx,'decoded_full_body_bytes':sum(r['bytes']for r in idx['rows']),'restoration_semantics':'Full decoded original path/mode/byte identities verified by inherited streaming verifier; no image headers rebased or altered; no destructive filesystem restore.','put_response':{k:put.get(k)for k in ('VersionId','ETag','ChecksumSHA256')},'put_request_id':put.get('ResponseMetadata',{}).get('RequestId'),'originals_preserved':True,'dispatch_admitted':False};publish(out/'remote-receipt.json',receipt);return receipt
