import io,json,tarfile,time,unittest,zipfile,hashlib,importlib.util
from pathlib import Path
spec=importlib.util.spec_from_file_location("audit",Path(__file__).with_name("stream_github_toolchain.py"));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Tests(unittest.TestCase):
 def test_unsafe_names(self):
  for name in ("../bad","/bad","edinburgh-granular-v3-toolchain/../bad","edinburgh-granular-v3-toolchain/a\\\\bad"):
   with self.assertRaises(m.AuditError):m.safe_name(name)
 def test_range_reader_exact_and_seek(self):
  data=b"abcdef"*500000
  class Resp:
   status=206
   def __init__(self,start,end):self.headers={"Content-Range":f"bytes {start}-{end}/{len(data)}"};self.b=io.BytesIO(data[start:end+1])
   def read(self,n):return self.b.read(n)
   def __enter__(self):return self
   def __exit__(self,*a):pass
  def op(req,timeout):
   start,end=map(int,req.headers["Range"][6:].split("-"));return Resp(start,end)
  r=m.RangeReader("https://invalid/",len(data),time.monotonic()+20,op)
  self.assertEqual(r.read(20),data[:20]);r.seek(-25,2);self.assertEqual(r.read(),data[-25:]);r.seek(1000000);self.assertEqual(r.read(100000),data[1000000:1100000])
 def test_reject_ignored_range(self):
  class R:
   status=200;headers={}
   def __enter__(self):return self
   def __exit__(self,*a):pass
  r=m.RangeReader("https://invalid/",10,time.monotonic()+2,lambda *a,**k:R())
  with self.assertRaises(m.AuditError):r.read(1)
 def test_fixture_zip_tar_tool_manifest(self):
  payload=b"tool";h=hashlib.sha256(payload).hexdigest();prefix=m.PREFIX
  want={"path":"/home/runner/work/_temp/"+prefix+"/bin/cargo","bytes":4,"sha256":h,"mode":493,"version":"1"}
  expected={"expected_tools":{"cargo":want},"provision_recipe_sha256":"recipe"}
  manifest={"status":"PROVISIONED_AWAITING_ROOT_TOOLCHAIN_REVIEW","provision_recipe_sha256":"recipe","tools":{"cargo":want},"archive_records":{name:{"bytes":4,"sha256":h} for name in ("rustc","cargo","rust-std","zig","cargo_lambda")}}
  buf=io.BytesIO()
  with tarfile.open(fileobj=buf,mode="w:gz") as t:
   archivefiles=[(prefix+"/archives/"+name+".archive",payload,420) for name in manifest["archive_records"]]
   for name,b,mode in [(prefix+"/bin/cargo",payload,493),(prefix+"/toolchain-manifest.json",json.dumps(manifest).encode(),420)]+archivefiles:
    ti=tarfile.TarInfo(name);ti.size=len(b);ti.mode=mode;t.addfile(ti,io.BytesIO(b))
  raw=buf.getvalue();pkg={"status":"PACKAGE_READY_FOR_ROOT_REVIEW","package_exit_code":0,"archive_bytes":len(raw),"archive_sha256":hashlib.sha256(raw).hexdigest()}
  zipbuf=io.BytesIO()
  with zipfile.ZipFile(zipbuf,"w") as z:z.writestr("hosted-native-toolchain.tar.gz",raw);z.writestr("hosted-toolchain-package.json",json.dumps(pkg))
  zipbuf.seek(0);result,saved=m.inspect_zip(zipbuf,expected,time.monotonic()+10)
  self.assertEqual(result["tools"]["cargo"]["sha256"],h);self.assertIn(prefix+"/toolchain-manifest.json",saved)
  official={name:{"bytes":4,"sha256":h} for name in manifest["archive_records"]};official["cargo"]["sha256"]="external-wrong";zipbuf.seek(0)
  with self.assertRaisesRegex(m.AuditError,"OFFICIAL_ARCHIVE_IDENTITY:cargo"):m.inspect_zip(zipbuf,expected,time.monotonic()+10,official)
  expected["expected_tools"]["cargo"]["sha256"]="bad";zipbuf.seek(0)
  with self.assertRaises(m.AuditError):m.inspect_zip(zipbuf,expected,time.monotonic()+10)
 def test_oversized_package_rejected_before_read(self):
  from unittest.mock import patch
  buf=io.BytesIO()
  with zipfile.ZipFile(buf,"w") as z:
   z.writestr("hosted-native-toolchain.tar.gz",b"notneeded");z.writestr("hosted-toolchain-package.json",b"x"*65537)
  buf.seek(0)
  with patch.object(zipfile.ZipFile,"read",side_effect=AssertionError("must not read")):
   with self.assertRaisesRegex(m.AuditError,"PACKAGE_JSON_SIZE_LIMIT"):m.inspect_zip(buf,{},time.monotonic()+10)
 def test_embedded_archive_mismatch(self):
  prefix=m.PREFIX; payload=b"tool";h=hashlib.sha256(payload).hexdigest()
  want={"path":"/home/runner/work/_temp/"+prefix+"/bin/cargo","bytes":4,"sha256":h,"mode":493,"version":"1"}
  expected={"expected_tools":{"cargo":want},"provision_recipe_sha256":"recipe"}
  manifest={"status":"PROVISIONED_AWAITING_ROOT_TOOLCHAIN_REVIEW","provision_recipe_sha256":"recipe","tools":{"cargo":want},"archive_records":{name:{"bytes":4,"sha256":h} for name in ("rustc","cargo","rust-std","zig","cargo_lambda")}}
  tarbuf=io.BytesIO()
  files=[(prefix+"/bin/cargo",payload,493),(prefix+"/toolchain-manifest.json",json.dumps(manifest).encode(),420)]+[(prefix+"/archives/"+name+".archive",b"evil" if name=="cargo" else payload,420) for name in manifest["archive_records"]]
  with tarfile.open(fileobj=tarbuf,mode="w:gz") as tar:
   for name,b,mode in files:
    ti=tarfile.TarInfo(name);ti.size=len(b);ti.mode=mode;tar.addfile(ti,io.BytesIO(b))
  raw=tarbuf.getvalue();pkg={"status":"PACKAGE_READY_FOR_ROOT_REVIEW","package_exit_code":0,"archive_bytes":len(raw),"archive_sha256":hashlib.sha256(raw).hexdigest()}
  buf=io.BytesIO()
  with zipfile.ZipFile(buf,"w") as z:z.writestr("hosted-native-toolchain.tar.gz",raw);z.writestr("hosted-toolchain-package.json",json.dumps(pkg))
  buf.seek(0)
  with self.assertRaisesRegex(m.AuditError,"EMBEDDED_ARCHIVE_IDENTITY:cargo"):m.inspect_zip(buf,expected,time.monotonic()+10)
 def test_transient_timeout_then_exact_success(self):
  from unittest.mock import patch
  calls=[]
  class R:
   status=206;headers={"Content-Range":"bytes 0-3/4"}
   def read(self,n):return b"data"
   def __enter__(self):return self
   def __exit__(self,*a):pass
  def op(*args,**kwargs):
   calls.append(1)
   if len(calls)==1:raise TimeoutError("secret URL must never appear")
   return R()
  r=m.RangeReader("https://invalid/",4,time.monotonic()+10,op)
  with patch.object(m.time,"sleep"):self.assertEqual(r.read(4),b"data")
  self.assertEqual(r.requests,2);self.assertEqual(r.network_bytes,8);self.assertEqual(r.observed_response_bytes,4)
 def test_bad_content_range_never_retries(self):
  class R:
   status=206;headers={"Content-Range":"bytes 1-4/4"}
   def __enter__(self):return self
   def __exit__(self,*a):pass
  r=m.RangeReader("https://invalid/",4,time.monotonic()+10,lambda *a,**k:R())
  with self.assertRaisesRegex(m.AuditError,"HTTP_RANGE_NOT_EXACT"):r.read(1)
  self.assertEqual(r.requests,1)
 def test_timeout_retry_cap(self):
  from unittest.mock import patch
  def op(*a,**k):raise TimeoutError("private")
  r=m.RangeReader("https://invalid/",4,time.monotonic()+10,op)
  with patch.object(m.time,"sleep"):
   with self.assertRaisesRegex(m.AuditError,"HTTP_RANGE_RETRY_EXHAUSTED_TimeoutError"):r.read(1)
  self.assertEqual(r.requests,3);self.assertEqual(r.network_bytes,12)
 def test_http_403_never_retries(self):
  from urllib.error import HTTPError
  def op(*a,**k):raise HTTPError("https://private/",403,"private",{},None)
  r=m.RangeReader("https://invalid/",4,time.monotonic()+10,op)
  with self.assertRaisesRegex(m.AuditError,"HTTP_RANGE_STATUS_403"):r.read(1)
  self.assertEqual(r.requests,1)
 def test_16mib_cache_two_ranges_exact_bytes(self):
  size=17*1024**2;data=(bytes(range(256))*(size//256));calls=[]
  class R:
   status=206
   def __init__(self,start,end):self.headers={"Content-Range":f"bytes {start}-{end}/{size}"};self.buf=io.BytesIO(data[start:end+1])
   def read(self,n):return self.buf.read(n)
   def __enter__(self):return self
   def __exit__(self,*a):pass
  def op(req,timeout):
   start,end=map(int,req.headers["Range"][6:].split("-"));calls.append((start,end));return R(start,end)
  r=m.RangeReader("https://invalid/",size,time.monotonic()+30,op);actual=hashlib.sha256()
  while True:
   b=r.read(1024**2)
   if not b:break
   actual.update(b)
  self.assertEqual(actual.hexdigest(),hashlib.sha256(data).hexdigest())
  self.assertEqual(calls,[(0,16*1024**2-1),(16*1024**2,size-1)])
  self.assertLessEqual(len(r.cache),16*1024**2);self.assertEqual(r.requests,2)
  r.seek(0)
  with self.assertRaisesRegex(m.AuditError,"ZIP_SINGLE_READ_LIMIT"):r.read(4*1024**2+1)
if __name__=="__main__":unittest.main()
