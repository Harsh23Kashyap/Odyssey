import importlib.util,io,stat,tempfile,unittest,zipfile
from pathlib import Path
s=importlib.util.spec_from_file_location("pack",Path(__file__).with_name("hosted_packaging_candidate.py"));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
def elf(static=True):
 b=bytearray(120);b[:7]=b"\x7fELF\x02\x01\x01";b[18:20]=(62).to_bytes(2,"little");b[32:40]=(64).to_bytes(8,"little");b[54:56]=(56).to_bytes(2,"little");b[56:58]=(1).to_bytes(2,"little");b[64:68]=(1 if static else 3).to_bytes(4,"little");return bytes(b)
class PackagingTests(unittest.TestCase):
 def test_exact_zip_members_modes_timestamp_determinism(self):
  bodies={"bootstrap":elf(),"telemetry-extension":elf(),"static-telemetry-launcher":elf(),"license":b"license"}
  a=m.package_bytes(bodies);self.assertEqual(a,m.package_bytes(bodies))
  for name,items in m.MEMBERS.items():
   with zipfile.ZipFile(io.BytesIO(a[name])) as z:
    self.assertEqual(z.namelist(),[x[0] for x in items])
    for entry,role,mode in items:
     i=z.getinfo(entry);self.assertEqual(i.date_time,m.STAMP);self.assertEqual(i.external_attr>>16,mode);self.assertEqual(i.compress_type,zipfile.ZIP_DEFLATED);self.assertEqual(z.read(entry),bodies[role])
 def test_elf_hash_mode_and_symlink_refusal(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"bootstrap";p.write_bytes(elf());p.chmod(0o755)
   e={"bootstrap":{"bytes":120,"sha256":m.file_sha(p),"mode":0o755}}
   self.assertEqual(m.read_staged({"bootstrap":p},e)["bootstrap"],elf())
   p.chmod(0o644)
   with self.assertRaisesRegex(m.Refused,"STAGED_MODE"):m.read_staged({"bootstrap":p},e)
   p.chmod(0o755);p.write_bytes(elf()+b"x")
   with self.assertRaisesRegex(m.Refused,"STAGED_IDENTITY"):m.read_staged({"bootstrap":p},e)
   link=Path(d)/"link";link.symlink_to(p)
   with self.assertRaisesRegex(m.Refused,"STAGED_REGULAR"):m.read_staged({"bootstrap":link},e)
 def test_dynamic_launcher_refusal(self):
  with self.assertRaisesRegex(m.Refused,"LAUNCHER_PT_INTERP"):m.validate_elf(elf(False),True)
 def test_wrong_machine_refusal(self):
  b=bytearray(elf());b[18:20]=(183).to_bytes(2,"little")
  with self.assertRaisesRegex(m.Refused,"ELF_ARCHITECTURE"):m.validate_elf(bytes(b))
 def test_output_and_raw_identity_refusal_before_writes(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);p=r/"raw";p.write_bytes(b"x");out=r/"out"
   with self.assertRaisesRegex(m.Refused,"RAW_ARCHIVE_IDENTITY"):m.prepare_packages({},{"raw_archive":{"bytes":1,"sha256":"0"*64}},p,{},out)
   self.assertFalse(out.exists());out.mkdir()
   with self.assertRaisesRegex(m.Refused,"OUTPUT_EXISTS"):m.prepare_packages({}, {},p,{},out)
if __name__=="__main__":unittest.main()
