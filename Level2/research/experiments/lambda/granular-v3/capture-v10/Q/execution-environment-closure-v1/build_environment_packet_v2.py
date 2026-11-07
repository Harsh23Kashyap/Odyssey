"""Supplementary Mac controller and Linux buildtool byte packet, no execution/admission."""
import gzip,hashlib,io,json,os,shutil,stat,tarfile
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];MAX=512*1024**2;FLOOR=48*1024**3
ENV='evidence/qualification/controller-environment-closure-v2'
LINUX='evidence/qualification/linux-build-toolchain-byte-closure-v1'
FILES=[ENV+'/'+x for x in ('descriptor-v2.json','controller-environment-v2.tar.gz','member-manifest-v2.json','local-archive-audit-v2.json','collect_environment.py')]+[LINUX+'/closure-manifest.json','evidence/build/manifest.json','Q/source-delta-archive-v3/composite-remote-closure-v3.json','Q/execution-environment-closure-v1/build_environment_packet_v2.py','Q/execution-environment-closure-v1/preserve_environment_packet.py','Q/execution-environment-closure-v1/verifier-adaptation.json','Q/execution-environment-closure-v1/provenance-recovery-v2.json']
def need(v,c):
 if not v:raise ValueError(c)
def digest(p):
 h=hashlib.sha256()
 with p.open('rb')as f:
  for b in iter(lambda:f.read(1024**2),b''):h.update(b)
 return h.hexdigest()
def enc(x):return(json.dumps(x,indent=2,sort_keys=True)+'\n').encode()
def path(rel):
 p=Path(rel);need(not p.is_absolute()and '..'not in p.parts and not {'reserve','sealed-reserve'}.intersection(p.parts),'SAFE_SOURCE_PATH_REQUIRED');q=ROOT/p;need(not any(x.is_symlink()for x in(q,*q.parents))and q.is_file(),'REGULAR_SOURCE_REQUIRED:'+rel);return q

def build():
 need(shutil.disk_usage(ROOT).free>=FLOOR+MAX,'48GIB_FLOOR_PLUS_MAX_PACKET_HEADROOM_REQUIRED')
 descriptor=json.loads(path(ENV+'/descriptor-v2.json').read_bytes());audit=json.loads(path(ENV+'/local-archive-audit-v2.json').read_bytes());envmanifest=json.loads(path(ENV+'/member-manifest-v2.json').read_bytes())
 need(descriptor['archive']['bytes']==64953825 and descriptor['archive']['sha256']=='54fb7c3b44cdd4959d20b87fb60ca4d8c47a36ad5ad40366f7456fdd956d09d0','SDK_ARCHIVE_PIN')
 for key in ('archive','manifest','local_audit'):
  row=descriptor[key];p=path(row['path']);need(p.stat().st_size==row['bytes']and digest(p)==row['sha256'],'SDK_DESCRIPTOR_REF_DRIFT:'+key)
 need(audit['status']=='ALL_LOCAL_CONTROLLER_ENVIRONMENT_MEMBERS_STREAM_VERIFIED'and audit['full_contents_verified']is True and audit['archive_bytes']==descriptor['archive']['bytes']and audit['archive_sha256']==descriptor['archive']['sha256']and audit['manifest_sha256']==descriptor['manifest']['sha256'],'EXISTING_SDK_FULL_LOCAL_AUDIT_REQUIRED')
 linux=json.loads(path(LINUX+'/closure-manifest.json').read_bytes());need(len(linux['archives'])==5 and {x['archive']for x in linux['archives']}=={'cargo','cargo_lambda','rust-std','rustc','zig'},'FIVE_PINNED_LINUX_ARCHIVES_REQUIRED')
 buildraw=path('evidence/build/manifest.json').read_bytes();need(hashlib.sha256(buildraw).hexdigest()=='e2a178a23c76b881cfd607a17c5a8d742ef9e7222ff8b79c5bbd5b83d15e0cfb','CURRENT_BUILD_IDENTITY_REQUIRED');buildmanifest=json.loads(buildraw);official=buildmanifest['build_toolchain']['archive_records']
 files=list(FILES)
 for row in linux['archives']:
  pin=official[row['archive']];need(row['bytes']==pin['bytes']and row['sha256']==pin['sha256']and row['source_url']==pin['url'],'CURRENT_BUILD_LINUX_ARCHIVE_BINDING')
  p=Path(row['path']);need(p.is_relative_to(ROOT),'ROOT_LOCAL_ARCHIVE_REQUIRED');rel=str(p.relative_to(ROOT));p=path(rel);need(p.stat().st_size==row['bytes']==row['expected_bytes']and digest(p)==row['sha256']==row['expected_sha256'],'LINUX_ARCHIVE_PIN_DRIFT');files.append(rel)
 extras=json.loads((HERE/'additional-code-refs-v2.json').read_bytes())
 for row in extras:
  p=path(row['path']);need(p.stat().st_size==row['bytes']and digest(p)==row['sha256'],'ACTUAL_DOWNLOADER_CODE_REF_DRIFT');files.append(row['path'])
 files.append('Q/execution-environment-closure-v1/additional-code-refs-v2.json');need(len(files)==len(set(files))and len(files)<=500,'FIXED_MEMBER_SET')
 rows=[]
 for rel in files:
  p=path(rel);st=p.stat();need(stat.S_ISREG(st.st_mode),'REGULAR_FILE');rows.append({'path':rel,'bytes':st.st_size,'mode':stat.S_IMODE(st.st_mode),'sha256':digest(p)})
 total=sum(x['bytes']for x in rows);need(total<=MAX,'RAW_512MIB_BOUND')
 osrefs=[d for binary in envmanifest['runtime']['binary_load_dependencies']for d in binary['dependencies']if d.get('class')=='macOS_OS_LIBRARY_EXCLUDED']
 scope={'purpose':'SUPPLEMENTARY_EXECUTION_DEPENDENCY_BYTES_NOT_SOURCE_CONTROL_OR_ADMISSION','controller_environment_architecture':'macOS ARM64','build_tool_architecture':'Linux x86_64','linux_archive_count':5,'controller_archive_member_count':descriptor['member_count'],'controller_environment_existing_full_member_audit_reused':True,'controller_environment_members_reparsed':False,'external_os_dependency_boundary':descriptor['external_os_dependency_boundary'],'excluded_macos_os_load_references':len(osrefs),'excluded_macos_unique_os_load_names':len({d['load_name']for d in osrefs}),'os_byte_closure':False,'portable_cross_os_replay':False,'new_compilation_performed':False,'campaign_admission':False,'deployment_authorized':False,'retrieval_inline_orchestrator_durably_saved':True,'retrieval_provenance':'Actual executed inline orchestrator/tool input/shell command recovered later from original execution record48; exact bytes and recovery provenance preserved without reexecution. Actual five recorded curl command/start/exit and terminal receipts retained. Archive bytes independently match original build pins.','original_hosted_provisioner_source_retained':True}
 manifest={'schema':'current-native-control-packet-manifest-v10','status':'FROZEN_LOCAL_CONTROL_MEMBERS','root_relative':True,'files':rows,'member_count':len(rows),'raw_bytes':total,'supplementary_scope':scope};mr=enc(manifest);out=HERE/'packet-v2';need(not out.exists(),'OUTPUT_ALREADY_EXISTS');out.mkdir();archive=out/'execution-environment-packet-v10.tar.gz'
 with archive.open('xb')as f,gzip.GzipFile(fileobj=f,mode='wb',mtime=0,filename='')as gz,tarfile.open(fileobj=gz,mode='w|')as tar:
  info=tarfile.TarInfo('manifest-v10.json');info.size=len(mr);info.mode=0o644;info.uid=info.gid=0;info.mtime=0;tar.addfile(info,io.BytesIO(mr))
  for row in rows:
   p=path(row['path']);need(p.stat().st_size==row['bytes']and digest(p)==row['sha256'],'PRE_TAR_DRIFT');info=tarfile.TarInfo('payload/'+row['path']);info.size=row['bytes'];info.mode=row['mode'];info.uid=info.gid=0;info.mtime=0
   with p.open('rb')as source:tar.addfile(info,source)
   need(digest(p)==row['sha256'],'POST_TAR_DRIFT');need(f.tell()<=MAX and shutil.disk_usage(ROOT).free>=FLOOR,'COMPRESSED_BOUND_OR_DISK_FLOOR')
 need(archive.stat().st_size<=MAX,'ARCHIVE_512MIB_BOUND');archive_sha=digest(archive);expected={'manifest-v10.json':{'bytes':len(mr),'mode':0o644,'sha256':hashlib.sha256(mr).hexdigest()},**{'payload/'+row['path']:row for row in rows}};seen=set();audits=[]
 with tarfile.open(archive,'r|gz')as tar:
  for info in tar:
   need(info.name in expected and info.name not in seen,'OUTER_EXACT_PATHSET');row=expected[info.name];need(info.isfile()and not info.issym()and not info.islnk()and info.size==row['bytes']and info.mode==row['mode'],'OUTER_MEMBER_METADATA');count=0;hasher=hashlib.sha256()
   with tar.extractfile(info)as source:
    for chunk in iter(lambda:source.read(1024**2),b''):count+=len(chunk);hasher.update(chunk)
   need(count==row['bytes']and hasher.hexdigest()==row['sha256'],'OUTER_FULL_MEMBER_HASH');seen.add(info.name);audits.append({'path':info.name,'bytes':count,'mode':info.mode,'sha256':hasher.hexdigest()})
 need(seen==set(expected),'MISSING_OUTER_MEMBER');mp=out/'manifest-v10.json';mp.write_bytes(mr);audit={'schema':'current-native-control-packet-local-audit-v10','status':'ALL_MEMBERS_VERIFIED','member_count':len(audits),'raw_bytes':sum(x['bytes']for x in audits),'archive_bytes':archive.stat().st_size,'archive_sha256':archive_sha,'manifest_sha256':hashlib.sha256(mr).hexdigest(),'members':audits};ap=out/'local-member-audit-v10.json';ap.write_bytes(enc(audit))
 def ref(p):return {'path':str(p.relative_to(ROOT)),'bytes':p.stat().st_size,'sha256':digest(p)}
 desc={'schema':'current-native-control-packet-descriptor-v10','status':'FROZEN_LOCAL_PACKET_PENDING_ROOT_REVIEW','archive':ref(archive),'manifest':ref(mp),'local_member_audit':ref(ap),'member_count':len(rows),'raw_bytes':total,'supplementary_scope':scope};dp=out/'packet-descriptor-v10.json';dp.write_bytes(enc(desc));need(shutil.disk_usage(ROOT).free>=FLOOR,'FINAL_DISK_FLOOR');return {'descriptor':ref(dp),'archive':desc['archive'],'members':len(audits),'raw_bytes':total,'scope':scope,'network_used':False}
if __name__=='__main__':print(json.dumps(build(),sort_keys=True))
