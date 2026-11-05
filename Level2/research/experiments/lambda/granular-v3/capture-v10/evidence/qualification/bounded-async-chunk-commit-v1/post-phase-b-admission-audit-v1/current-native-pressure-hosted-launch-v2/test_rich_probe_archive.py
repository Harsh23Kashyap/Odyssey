import hashlib,importlib.util,io,json,tarfile,tempfile,unittest,zipfile
from pathlib import Path
s=importlib.util.spec_from_file_location("archive",Path(__file__).with_name("rich_probe_archive.py"));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
H=lambda b:hashlib.sha256(b).hexdigest()
class RichArchiveTests(unittest.TestCase):
 def fixture(self,r):
  elf=bytearray(120);elf[:7]=b"\x7fELF\x02\x01\x01";elf[18:20]=(62).to_bytes(2,"little")
  smoke=json.dumps({"status":"PROBE_SMOKE_PASSED","exit_code":0,"timed_out":False,"observed_marker":True,"fallback_marker":True}).encode()
  rows=[("native-output/bin/remote-trace-probe",bytes(elf),0o755),("native-output/probe-smoke-receipt.json",smoke,0o644),("native-output/probe-smoke.stdout.log",b"observed=true IN_SCOPE_NULL_NO_SYSTEM_FALLBACK_SOURCE_BOUND",0o644)]
  buf=io.BytesIO();ledger=hashlib.sha256()
  with tarfile.open(fileobj=buf,mode="w:gz") as tar:
   for path,data,mode in rows:
    x=tarfile.TarInfo(path);x.size=len(data);x.mode=mode;tar.addfile(x,io.BytesIO(data))
    ledger.update((json.dumps({"path":path,"bytes":len(data),"sha256":H(data),"mode":mode},sort_keys=True,separators=(",",":"))+"\n").encode())
  nested=buf.getvalue();zpath=r/"artifact.zip"
  with zipfile.ZipFile(zpath,"w") as z:z.writestr("hosted-native-result.tar.gz",nested);z.writestr("additional-smoke.json",b"{}")
  with zipfile.ZipFile(zpath) as z:entries=[{"path":e.filename,"bytes":e.file_size,"compressed_bytes":e.compress_size,"mode":e.external_attr>>16,"crc32":format(e.CRC,"08x")} for e in z.infolist()]
  layout={"status":"ROOT_REVIEWED_RICH_PRESSURE_PROBE_ARCHIVE","run_id":42102905403,"artifact":{"bytes":zpath.stat().st_size,"sha256":H(zpath.read_bytes())},"zip_entries":entries,"nested_archive":{"path":"hosted-native-result.tar.gz","bytes":len(nested),"sha256":H(nested),"regular_members":3,"expanded_bytes":sum(len(x[1]) for x in rows),"ordered_member_ledger_sha256":ledger.hexdigest()},"probe":{"member":rows[0][0],"bytes":len(elf),"sha256":H(elf),"source_sha256":"4d68d99634ed75ec9be889a3d6f23ca084349ccfc9c0c05e6210e8bfc9f6edc7","source_bytes":7008,"mode":0o755},"smoke_receipt":{"path":rows[1][0],"bytes":len(smoke),"sha256":H(smoke)},"smoke_stdout":{"path":rows[2][0],"bytes":len(rows[2][1]),"sha256":H(rows[2][1])}}
  return zpath,layout
 def test_exact_new_layout_including_smoke_entries_succeeds(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d).resolve();archive,layout=self.fixture(r);out=r/"new-probe"
   result=m.extract_probe_archive(archive,out,layout)
   self.assertEqual(m.sha_file(out),(layout["probe"]["sha256"],120));self.assertFalse(result["campaign_admission"])
 def test_old_c407_or_unreviewed_layout_refused(self):
  for mode in ("old","draft"):
   with tempfile.TemporaryDirectory() as d:
    r=Path(d).resolve();archive,layout=self.fixture(r)
    if mode=="old":layout["probe"]["sha256"]="c40750c7df38ba754c546adc193fc9765d06abc211ae72ae2a8c45d6f63bb2cc"
    else:layout["status"]="DRAFT"
    with self.assertRaises(m.Refused):m.extract_probe_archive(archive,r/"new",layout)
    self.assertFalse((r/"new").exists())
 def test_changed_zip_layout_or_nestedledger_refused(self):
  for mode in ("layout","ledger","smoke"):
   with tempfile.TemporaryDirectory() as d:
    r=Path(d).resolve();archive,layout=self.fixture(r)
    if mode=="layout":layout["zip_entries"].pop()
    elif mode=="ledger":layout["nested_archive"]["ordered_member_ledger_sha256"]="0"*64
    else:layout["smoke_receipt"]["sha256"]="0"*64
    with self.assertRaises(m.Refused):m.extract_probe_archive(archive,r/"new",layout)
    self.assertFalse((r/"new").exists())
 def test_v2_wrapper_no_inferred_or_c407_extraction_fallback(self):
  here=Path(__file__).resolve().parent
  text=(here/"run_hosted_pressure.py").read_text();compile(text,"v2wrapper","exec")
  self.assertIn('extractor=load(HERE/"rich_probe_archive.py")',text)
  self.assertNotIn('extractor=load(BASE.parent/"hosted-phase-b-staging-v2',text)
  self.assertIn('NO_OLD_PROBE_FALLBACK',text)
  draft=json.loads((here/"rich-probe-archive-layout-draft.json").read_text())
  self.assertNotEqual(draft["status"],"ROOT_REVIEWED_RICH_PRESSURE_PROBE_ARCHIVE")
  self.assertIsNone(draft["artifact"])
 def test_no_overwrite(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d).resolve();archive,layout=self.fixture(r);out=r/"new";out.write_bytes(b"existing")
   with self.assertRaisesRegex(m.Refused,"DESTINATION_EXISTS"):m.extract_probe_archive(archive,out,layout)
   self.assertEqual(out.read_bytes(),b"existing")
if __name__=="__main__":unittest.main()
