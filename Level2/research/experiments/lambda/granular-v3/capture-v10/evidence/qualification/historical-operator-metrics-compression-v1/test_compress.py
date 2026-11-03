import gzip
import importlib.util
import tempfile
from pathlib import Path
import unittest

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("historical_metrics_compress",HERE/"compress.py")
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)

class SidecarTests(unittest.TestCase):
 def test_stream_roundtrip_source_retained(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);src=root/"metrics.jsonl";dst=root/"archive.gz"
   src.write_bytes((b'{"x":1,"msg":"sample"}\n'*4000))
   expected_stat=module.source_stat(src);expected_sha,expected_bytes=module.digest(src)
   module.no_open_handles=lambda _p:None
   result=module.stream_gzip(src,dst,expected_stat,expected_sha,expected_bytes)
   self.assertEqual(result["status"],"SIDECAR_FULL_DECODE_SHA_VERIFIED_SOURCE_RETAINED")
   self.assertEqual(src.stat().st_size,expected_bytes)
   self.assertEqual(module.digest(src),(expected_sha,expected_bytes))
   self.assertEqual(gzip.open(dst,"rb").read(),src.read_bytes())
 def test_source_drift_refuses_before_sidecar(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);src=root/"metrics.jsonl";dst=root/"archive.gz";src.write_bytes(b"small")
   st=module.source_stat(src);module.no_open_handles=lambda _p:None
   with self.assertRaisesRegex(RuntimeError,"SOURCE_HASH_OR_SIZE_CHANGED"):
    module.stream_gzip(src,dst,st,"0"*64,5)
   self.assertFalse(dst.exists())
 def test_changed_stat_refuses(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);src=root/"metrics.jsonl";dst=root/"archive.gz";src.write_bytes(b"small")
   st=module.source_stat(src);module.no_open_handles=lambda _p:None
   with self.assertRaisesRegex(RuntimeError,"SOURCE_STAT_CHANGED_BEFORE"):
    module.stream_gzip(src,dst,{**st,"ino":st["ino"]+1},*module.digest(src))
   self.assertFalse(dst.exists())
 def test_existing_sidecar_refuses(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);src=root/"metrics.jsonl";dst=root/"archive.gz";src.write_bytes(b"small");dst.write_bytes(b"prior")
   st=module.source_stat(src);module.no_open_handles=lambda _p:None;sha,n=module.digest(src)
   with self.assertRaisesRegex(RuntimeError,"SIDECAR_EXISTS"):module.stream_gzip(src,dst,st,sha,n)
if __name__=="__main__":unittest.main()
