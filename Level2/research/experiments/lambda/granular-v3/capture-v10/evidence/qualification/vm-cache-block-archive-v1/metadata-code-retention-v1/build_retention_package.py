"""Build bounded metadata/code packet only after successful full remote reconstruction."""
import argparse,gzip,hashlib,io,json,os,stat,tarfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
SOURCE=Path("evidence/qualification/vm-cache-block-archive-v1")
OUT=SOURCE/"metadata-code-retention-v1"/"package-v1"
CAP=64*1024*1024
ARCHIVE_SHA="0ca3ee5070131fb02185d9d13a828f05906a70da7057b26e310e7783ca3d1eb5"
ARCHIVE_BYTES=1106058838
PINS={
"source-inventory-v1.json":"a6cdcd4e90ff527e85cf0d20e38725a0d78c90a5cd478ee3bedc054fd2d58e66",
"build-reconstruction-receipt-v3.json":"02e8ff0d52ab36e869d9eb61c99ea0b00936c8d778ee03c4274eeddd276a69f8",
"decoder-v3.py":"ecc08379000435e78eee53ba08ecf193e14fd186c748b5392d5a63d880136a00",
"build_vm_block_archive_v3.py":"a9c51228f44d5ffca509f7e7b76575d47d21ee0f43bede4529b260fe589fed02",
"test_block_archive_v2.py":"6be5b4b7c86a58cd1451c081db80775aea5c2e859c304d0c4cc120d8f002fc33",
"preserve_vm_archive.py":"6402d3fe19ca47e6e86246815d820675791ba4fb4ca40e1f2000de879310f256",
"s3-full-readback-reconstruction-v1.json":"c27e828dc6e5c62b8f53e7fbddfbebffdcbf5672181dc27129c270aafc6556c6"}
EXTRA=("evidence/qualification/vm-cache-block-archive-v1/metadata-code-retention-v1/build_retention_package.py","evidence/qualification/vm-cache-block-archive-v1/metadata-code-retention-v1/test_retention_package.py","evidence/qualification/vm-cache-block-archive-v1/metadata-code-retention-v1/RESTORE.md","evidence/qualification/vm-cache-block-archive-v1/metadata-code-retention-v1/preserve_metadata.py")
def sha(b):return hashlib.sha256(b).hexdigest()
def file_sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1048576),b""):h.update(b)
 return h.hexdigest()
def safe_read(root,rel,cap):
 p=Path(rel)
 if p.is_absolute() or not p.parts or any(x in ("",".","..") for x in p.parts) or any(x.casefold() in ("reserve","sealed-reserve") for x in p.parts):raise ValueError("UNSAFE_PATH")
 q=root/p;cur=root
 for i,x in enumerate(p.parts):
  cur=cur/x;s=cur.lstat()
  if stat.S_ISLNK(s.st_mode) or (i<len(p.parts)-1 and not stat.S_ISDIR(s.st_mode)):raise ValueError("UNSAFE_ANCESTOR")
 s=q.lstat()
 if not stat.S_ISREG(s.st_mode) or s.st_size>cap:raise ValueError("FILE_TYPE_OR_SIZE")
 b=q.read_bytes()
 if len(b)!=s.st_size:raise ValueError("FILE_CHANGED")
 return b,stat.S_IMODE(s.st_mode)
def rows_sha(rows):return sha(json.dumps(rows,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode())
def validate(proof,inv,receipt,preserver_sha):
 if proof.get("schema")!="vm-cache-block-archive-full-s3-reconstruction-v1" or proof.get("status")!="FULL_REMOTE_ARCHIVE_AND_ALL_35_ORIGINAL_STREAMS_VERIFIED":raise ValueError("REMOTE_NOT_COMPLETE")
 key="campaigns/lambda-granular-v3-capture-r10/qualification/vm-cache-block-archive-v1/"+ARCHIVE_SHA+"/vm-cache-blocks-v3.tar.gz"
 if (proof.get("campaign_id")!="lambda-granular-v3-capture-r10" or proof.get("bucket")!="harsh-lambda-full-v1-356764711652" or proof.get("bucket_region")!="us-west-1" or proof.get("key")!=key):raise ValueError("REMOTE_LOCATION")
 if type(proof.get("bytes")) is not int or proof["bytes"]!=ARCHIVE_BYTES or proof.get("sha256")!=ARCHIVE_SHA:raise ValueError("REMOTE_ARCHIVE_ID")
 full=proof.get("full_get")
 if not isinstance(full,dict) or type(full.get("bytes")) is not int or full.get("bytes")!=ARCHIVE_BYTES or full.get("sha256")!=ARCHIVE_SHA:raise ValueError("REMOTE_FULL_GET")
 if not proof.get("etag") or not proof.get("get_request_id") or type(proof.get("put_performed")) is not bool:raise ValueError("REMOTE_RESPONSE_ID")
 if proof.get("source_inventory_sha256")!=PINS["source-inventory-v1.json"] or proof.get("local_reconstruction_receipt_sha256")!=PINS["build-reconstruction-receipt-v3.json"] or proof.get("decoder_sha256")!=PINS["decoder-v3.py"] or proof.get("auditor_sha256")!=preserver_sha:raise ValueError("REMOTE_CODE_BINDING")
 if proof.get("source_eviction_performed") is not False or proof.get("lambda_invoked") is not False or proof.get("campaign_admission") is not False:raise ValueError("REMOTE_SCOPE")
 vid=proof.get("version_id")
 if vid is not None and not isinstance(vid,str):raise ValueError("REMOTE_VERSION")
 if inv.get("schema")!="vm-cache-block-source-manifest-v1" or inv.get("status")!="READ_ONLY_SOURCE_BLOCK_INVENTORY_COMPLETE" or inv.get("source_files")!=35 or inv.get("logical_bytes")!=12023037952:raise ValueError("INVENTORY_STATE")
 src=inv.get("sources");rr=proof.get("remote_reconstruction")
 if not isinstance(src,list) or len(src)!=35 or not isinstance(rr,dict) or rr.get("status")!="ALL_SOURCE_STREAMS_RECONSTRUCTED_AND_HASHED":raise ValueError("REMOTE_STREAM_STATE")
 if (rr.get("source_count"),rr.get("source_bytes"),rr.get("unique_block_count"),rr.get("unique_block_bytes"))!=(35,12023037952,63234,4144103424):raise ValueError("REMOTE_TOTALS")
 if type(rr.get("source_count")) is not int or type(rr.get("source_bytes")) is not int or type(rr.get("unique_block_count")) is not int or type(rr.get("unique_block_bytes")) is not int:raise ValueError("REMOTE_TOTAL_TYPES")
 exp={}
 for r in src:
  if not isinstance(r,dict) or not isinstance(r.get("path"),str) or type(r.get("bytes")) is not int or not isinstance(r.get("sha256"),str):raise ValueError("INVENTORY_ROW")
  p=Path(r["path"])
  if p.is_absolute() or any(x in ("",".","..") for x in p.parts) or any(x.casefold() in ("reserve","sealed-reserve") for x in p.parts) or r["path"] in exp:raise ValueError("INVENTORY_PATH_OR_DUP")
  exp[r["path"]]=(r["bytes"],r["sha256"])
 got=rr.get("reconstructed")
 if not isinstance(got,list) or len(got)!=35:raise ValueError("REMOTE_ROWS")
 act={}
 for r in got:
  if not isinstance(r,dict) or not isinstance(r.get("path"),str) or type(r.get("bytes")) is not int or not isinstance(r.get("sha256"),str) or r["path"] in act:raise ValueError("REMOTE_ROW")
  act[r["path"]]=(r["bytes"],r["sha256"])
 if exp!=act or sum(x[0] for x in exp.values())!=12023037952:raise ValueError("REMOTE_ROW_MISMATCH")
 if receipt.get("status")!="LOCAL_ARCHIVE_BUILT_AND_ALL_SOURCE_STREAMS_RECONSTRUCTED" or receipt.get("source_paths_unchanged") is not True or receipt.get("source_poststat_stable") is not True:raise ValueError("LOCAL_RECEIPT_STATE")
 if receipt.get("archive",{}).get("sha256")!=ARCHIVE_SHA or receipt.get("archive",{}).get("bytes")!=ARCHIVE_BYTES:raise ValueError("LOCAL_RECEIPT_ARCHIVE")
def audit_tar(p,expected):
 got=[]
 with tarfile.open(p,"r:gz") as tf:
  ms=tf.getmembers()
  if len(ms)!=len(expected):raise ValueError("TAR_COUNT")
  names=set()
  for m in ms:
   if m.name in names or not m.isfile() or m.issym() or m.islnk():raise ValueError("TAR_TYPE")
   names.add(m.name);f=tf.extractfile(m)
   if f is None:raise ValueError("TAR_READ")
   h=hashlib.sha256();n=0
   for b in iter(lambda:f.read(1048576),b""):n+=len(b);h.update(b)
   got.append({"archive_member":m.name,"type":"file","mode":m.mode,"bytes":n,"sha256":h.hexdigest()})
 if got!=expected:raise ValueError("TAR_MISMATCH")
 return got
def build(root=ROOT,outrel=OUT):
 root=Path(root).resolve();data={};origins={}
 for name,pin in PINS.items():
  b,mode=safe_read(root,(SOURCE/name).as_posix(),16*1024*1024)
  if pin is not None and sha(b)!=pin:raise ValueError("INPUT_HASH:"+name)
  data[name]=(b,mode);origins[name]=(SOURCE/name).as_posix()
 try:proof=json.loads(data["s3-full-readback-reconstruction-v1.json"][0]);inv=json.loads(data["source-inventory-v1.json"][0]);receipt=json.loads(data["build-reconstruction-receipt-v3.json"][0])
 except (UnicodeDecodeError,json.JSONDecodeError) as e:raise ValueError("INPUT_JSON") from e
 validate(proof,inv,receipt,sha(data["preserve_vm_archive.py"][0]))
 for rel in EXTRA:
  b,mode=safe_read(root,rel,2*1024*1024);name=Path(rel).name;data[name]=(b,mode);origins[name]=rel
 payload=[]
 for name,(b,mode) in sorted(data.items()):payload.append({"archive_member":"payload/"+name,"source_path":origins[name],"bytes":len(b),"mode":mode,"sha256":sha(b)})
 raw=sum(r["bytes"] for r in payload)
 if raw>CAP:raise ValueError("PACKAGE_RAW_CAP")
 proofrow={"path":(SOURCE/"s3-full-readback-reconstruction-v1.json").as_posix(),"bytes":len(data["s3-full-readback-reconstruction-v1.json"][0]),"sha256":sha(data["s3-full-readback-reconstruction-v1.json"][0])}
 manifest={"schema":"vm-cache-block-metadata-code-retention-manifest-v1","status":"LOCAL_METADATA_CODE_PACKAGE_BUILT","remote_proof":proofrow,"source_archive":{"bytes":ARCHIVE_BYTES,"sha256":ARCHIVE_SHA,"included":False},"payload_count":len(payload),"payload_bytes":raw,"payload_rows_sha256":rows_sha(payload),"payload_members":payload,"lambda_invoked":False,"campaign_admission":False,"source_eviction_performed":False}
 mb=(json.dumps(manifest,indent=2,sort_keys=True)+"\n").encode()
 if len(mb)+raw>CAP:raise ValueError("PACKAGE_RAW_CAP")
 members=[("manifest.json",mb,0o644)]+[("payload/"+n,b,m) for n,(b,m) in sorted(data.items())]
 expected=[{"archive_member":n,"type":"file","mode":m,"bytes":len(b),"sha256":sha(b)} for n,b,m in members]
 out=root/outrel
 if out.is_symlink() or out.exists() or not out.resolve(strict=False).is_relative_to(root):raise ValueError("OUTPUT_EXISTS_OR_ESCAPE")
 out.mkdir(parents=True,mode=0o700,exist_ok=False)
 part=out/"metadata-code-retention-v1.tar.gz.part";archive=out/"metadata-code-retention-v1.tar.gz"
 with part.open("xb") as rawfile:
  with gzip.GzipFile(filename="",mode="wb",fileobj=rawfile,mtime=0,compresslevel=9) as gz:
   with tarfile.open(fileobj=gz,mode="w|",format=tarfile.USTAR_FORMAT) as tf:
    for n,b,m in members:
     ti=tarfile.TarInfo(n);ti.size=len(b);ti.mode=m;ti.uid=ti.gid=0;ti.uname=ti.gname="";ti.mtime=0;ti.type=tarfile.REGTYPE;tf.addfile(ti,io.BytesIO(b))
  rawfile.flush();os.fsync(rawfile.fileno())
 if part.stat().st_size>CAP:raise ValueError("PACKAGE_COMPRESSED_CAP")
 os.replace(part,archive);audit=audit_tar(archive,expected);ab=archive.stat().st_size;ash=file_sha(archive)
 man=out/"manifest-v1.json";aud=out/"local-member-audit-v1.json";desc=out/"descriptor-v1.json";man.write_bytes(mb)
 ad={"schema":"vm-cache-block-metadata-code-retention-local-audit-v1","status":"ALL_PACKAGE_MEMBERS_VERIFIED","archive_bytes":ab,"archive_sha256":ash,"member_count":len(audit),"raw_member_bytes":sum(r["bytes"] for r in audit),"rows_sha256":rows_sha(audit),"members":audit}
 audb=(json.dumps(ad,indent=2,sort_keys=True)+"\n").encode();aud.write_bytes(audb)
 d={"schema":"vm-cache-block-metadata-code-retention-descriptor-v1","status":"LOCAL_METADATA_CODE_RETENTION_PACKAGE_READY","archive":{"path":archive.relative_to(root).as_posix(),"bytes":ab,"sha256":ash},"manifest":{"path":man.relative_to(root).as_posix(),"bytes":len(mb),"sha256":sha(mb)},"local_member_audit":{"path":aud.relative_to(root).as_posix(),"bytes":len(audb),"sha256":sha(audb)},"member_count":len(audit),"raw_member_bytes":sum(r["bytes"] for r in audit),"rows_sha256":rows_sha(audit),"remote_proof_sha256":proofrow["sha256"],"lambda_invoked":False,"campaign_admission":False,"source_eviction_performed":False}
 desc.write_text(json.dumps(d,indent=2,sort_keys=True)+"\n")
 return {"status":d["status"],"descriptor":d}
def main():
 ap=argparse.ArgumentParser();ap.add_argument("--root",type=Path,default=ROOT);ap.add_argument("--output-dir",type=Path,default=OUT);a=ap.parse_args();print(json.dumps(build(a.root,a.output_dir),sort_keys=True))
if __name__=="__main__":main()
