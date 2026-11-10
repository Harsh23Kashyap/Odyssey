"""Independently stream exact bundle membership against the pinned source freeze."""
from pathlib import Path
import datetime,gzip,hashlib,json,tarfile
Q=Path(__file__).resolve().parent
CAP=Q.parents[1]
FREEZE='31016dbed7d5a8ae51f3a384861271a55f3be97cbf3d26b5b7946f8a51adc38b'
BUILD='5b5f180df38ce2dc1b493bedf9462dcdb608a8dac088b13dfe4d822096f81472'
ARCHIVE='7a156095680f0375ec3ba69c7706b4b50b70fb799b1ba5bf8fd3e38e1f843bbd'
def need(ok,message):
 if not ok:raise RuntimeError(message)
def sha_file(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  while b:=f.read(1024*1024):h.update(b)
 return h.hexdigest()
def create(n,d):
 with (Q/n).open('x') as f:json.dump(d,f,sort_keys=True,indent=2);f.write('\n')
create('readback.STARTED.json',{'started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'archive_sha256_expected':ARCHIVE,'scope':'No extraction, source/build/archive bytes only; no cloud or campaign mutation'})
try:
 fr=(CAP/'evidence/source/freeze.json').read_bytes();br=(CAP/'evidence/build/manifest.json').read_bytes()
 need(hashlib.sha256(fr).hexdigest()==FREEZE and hashlib.sha256(br).hexdigest()==BUILD,'SOURCE_BUILD_PIN_MISMATCH')
 freeze=json.loads(fr);expected={'freeze.json':(len(fr),FREEZE),'build.json':(len(br),BUILD)}
 for row in freeze['artifacts']:
  sha=row['sha256'];name='objects/'+sha;pair=(row['bytes'],sha)
  need(row['archived_path']=='evidence/source/objects/'+sha,'SOURCE_ARCHIVE_PATH')
  need(name not in expected or expected[name]==pair,'SOURCE_DUPLICATE_CONFLICT');expected[name]=pair
 archive=Q/'source-evidence.tar.gz';need(sha_file(archive)==ARCHIVE,'ARCHIVE_SHA_MISMATCH')
 seen=set();covered=0
 with gzip.open(archive,'rb') as decoded:
  with tarfile.open(fileobj=decoded,mode='r|') as tar:
   for item in tar:
    need(item.name in expected and item.name not in seen,'UNEXPECTED_OR_DUPLICATE_MEMBER')
    size,sha=expected[item.name]
    need(item.isfile() and item.size==size and item.mtime==0 and item.uid==0 and item.gid==0 and item.mode==0o644,'MEMBER_HEADER_MISMATCH')
    h=hashlib.sha256();count=0;stream=tar.extractfile(item);need(stream is not None,'MEMBER_STREAM_MISSING')
    with stream:
     while chunk:=stream.read(128*1024):h.update(chunk);count+=len(chunk)
    need(count==size and h.hexdigest()==sha,'MEMBER_BODY_MISMATCH:'+item.name)
    seen.add(item.name);covered+=count
  while decoded.read(1024*1024):pass  # Complete gzip footer/CRC validation.
 need(seen==set(expected),'MISSING_MEMBER')
 result={'status':'LOCAL_SOURCE_BUNDLE_FULL_READBACK_VERIFIED','finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'archive_sha256':ARCHIVE,'archive_bytes':archive.stat().st_size,'source_freeze_sha256':FREEZE,'build_manifest_sha256':BUILD,'source_artifact_rows':len(freeze['artifacts']),'unique_source_objects':len(expected)-2,'verified_members':len(seen),'verified_member_bytes':covered,'exact_membership_verified':True,'all_member_sha256_and_sizes_verified':True,'gzip_complete_decode_passed':True,'extraction_performed':False,'cloud_upload_performed':False,'campaign_admission':False,'query_invoked':False}
 create('readback.result.json',result);print(json.dumps(result))
except Exception as exc:
 create('readback.failure.json',{'status':'FAILED','error':repr(exc)});raise
