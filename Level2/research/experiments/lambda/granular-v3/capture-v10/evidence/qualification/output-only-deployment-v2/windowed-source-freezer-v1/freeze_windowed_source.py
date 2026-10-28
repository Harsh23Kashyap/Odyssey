"""Create-only deterministic source archive; default inspection does not hash source files."""
import argparse,gzip,hashlib,io,json,os,shutil,stat,tarfile
from pathlib import Path

MANIFEST_SHA='a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482'
SOURCE='evidence/qualification/output-only-deployment-v2/source-candidates/output-digest-windowed-r1'
OUTPUT='evidence/qualification/output-only-deployment-v2/source-freezes/output-digest-windowed-r1'

def need(ok,code):
 if not ok:raise ValueError(code)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def file_sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def safe(root,rel):
 rel=Path(rel);need(not rel.is_absolute() and '..' not in rel.parts,'PATH_SCOPE');p=Path(root)
 need(not p.is_symlink(),'ROOT_SYMLINK')
 for part in rel.parts:p/=part;need(not p.is_symlink(),'SYMLINK')
 return p
def create_json(p,value):
 with p.open('x') as f:json.dump(value,f,sort_keys=True,indent=2);f.flush();os.fsync(f.fileno())
def inspect(source,expected,count):
 p=safe(source,'SOURCE-CANDIDATE-MANIFEST.json');raw=p.read_bytes();need(sha(raw)==expected,'MANIFEST_CHANGED');m=json.loads(raw);rows=m['files'];names=[r['path'] for r in rows]
 need(len(rows)==count and len(set(names))==count,'SOURCE_FILE_COUNT')
 canonical=(json.dumps(rows,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)+'\n').encode()
 need(sha(canonical)==m['files_manifest_sha256'],'FILES_MANIFEST_CHANGED')
 actual=set()
 for q in source.rglob('*'):
  need(not q.is_symlink(),'SYMLINK');need(q.is_file() or q.is_dir(),'SPECIAL_FILE')
  if q.is_file():actual.add(str(q.relative_to(source)))
 need(actual==set(names)|{'SOURCE-CANDIDATE-MANIFEST.json'},'SOURCE_FILE_SET_CHANGED')
 ids={r['path']:r for r in rows};ids['SOURCE-CANDIDATE-MANIFEST.json']={'bytes':len(raw),'sha256':expected}
 return m,ids

def freeze(source,output,capture,expected=MANIFEST_SHA,count=24479,min_free=49*2**30):
 m,ids=inspect(source,expected,count);need(not output.exists() and not output.is_symlink(),'OUTPUT_EXISTS');need(shutil.disk_usage(capture).free>min_free,'DISK_HEADROOM')
 output.mkdir(parents=False,exist_ok=False);archive=output/'source.tar.gz'
 with archive.open('xb') as raw:
  with gzip.GzipFile(filename='',mode='wb',fileobj=raw,mtime=0,compresslevel=1) as gz:
   with tarfile.open(fileobj=gz,mode='w|',format=tarfile.PAX_FORMAT) as tar:
    for name in sorted(ids):
     p=safe(source,name);b=p.read_bytes();need(len(b)==ids[name]['bytes'] and sha(b)==ids[name]['sha256'],'SOURCE_BYTES_CHANGED:'+name)
     ti=tarfile.TarInfo(name);ti.size=len(b);ti.mode=stat.S_IMODE(p.stat().st_mode);ti.mtime=0;ti.uid=ti.gid=0;ti.uname=ti.gname='';tar.addfile(ti,io.BytesIO(b))
  raw.flush();os.fsync(raw.fileno())
 archive_sha=file_sha(archive);seen=set();total=0
 with tarfile.open(archive,'r:gz') as tar:
  for member in tar:
   need(member.name in ids and member.name not in seen and member.isfile(),'ARCHIVE_MEMBER_INVALID');seen.add(member.name)
   need(member.uid==member.gid==member.mtime==0 and member.uname==member.gname=='','ARCHIVE_METADATA_INVALID')
   f=tar.extractfile(member);b=f.read();f.close();need(len(b)==ids[member.name]['bytes'] and sha(b)==ids[member.name]['sha256'],'ARCHIVE_BYTES_CHANGED');total+=len(b)
 need(seen==set(ids),'ARCHIVE_MEMBER_SET_CHANGED');inspect(source,expected,count)
 # Rehash final live bytes after archive verification; source mutation cannot
 # produce an accepted closure merely by retaining the original manifest.
 for name,ref in ids.items():need(file_sha(safe(source,name))==ref['sha256'],'SOURCE_CHANGED_AFTER_ARCHIVE')
 proof={'status':'ALL_SOURCE_ARCHIVE_MEMBERS_FULL_SHA256_VERIFIED','members':len(seen),'uncompressed_bytes':total,'source_bundle_sha256':archive_sha,'source_manifest_sha256':expected};create_json(output/'archive-local-verification.json',proof)
 out={'status':'OUTPUT_SOURCE_BYTES_FROZEN_NOT_BUILD_OR_DEPLOYMENT','source_candidate_manifest_sha256':expected,'files_manifest_sha256':m['files_manifest_sha256'],'source_files':count,'source_bytes':sum(r['bytes'] for r in m['files']),'source_bundle':{'path':str(archive.relative_to(capture)),'sha256':archive_sha,'bytes':archive.stat().st_size,'encoding':'deterministic_tar_gzip_mtime0'},'catalog_sha256':m['catalog_sha256'],'main_role_identity':m['main_role_identity'],'build_status':'NOT_BUILT','linux_qualification_status':'NOT_QUALIFIED','deployment_status':'NOT_DEPLOYED','campaign_admission':False};create_json(output/'freeze.json',out);return out

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--prepare',action='store_true');a=p.parse_args();root=a.root.absolute();source=safe(root,SOURCE);output=safe(root,OUTPUT)
 need(output.parent.is_dir(),'OUTPUT_PARENT_MISSING')
 if a.prepare:result=freeze(source,output,root)
 else:
  m,ids=inspect(source,MANIFEST_SHA,24479);result={'status':'READ_ONLY_MANIFEST_FILESET_PREFLIGHT','source_files':len(ids)-1,'source_manifest_sha256':MANIFEST_SHA,'aws_calls':0,'builds':0,'large_archive_created':False}
 print(json.dumps(result,sort_keys=True))
if __name__=='__main__':main()
