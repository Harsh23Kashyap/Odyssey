import gzip,hashlib,importlib.util,os,tempfile
from pathlib import Path
import unittest
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("restore_metrics",HERE/"restore_historical_metrics.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class RestoreTests(unittest.TestCase):
 def test_decode_stream_preserves_bytes_and_mode_mtime(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);arc=root/"arc.gz";out=root/"out"
   data=b'{"small":true}\n'*100
   with gzip.open(arc,"wb") as f:f.write(data)
   sha=hashlib.sha256(data).hexdigest();mtime=1_700_000_000_000_000_000
   m.decode_verified(arc,out,sha,len(data),0o640,os.getuid(),os.getgid(),mtime)
   self.assertEqual(out.read_bytes(),data);self.assertEqual(out.stat().st_mtime_ns,mtime)
 def test_bad_sha_keeps_no_destination(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);arc=root/"arc.gz";out=root/"out"
   with gzip.open(arc,"wb") as f:f.write(b"abc")
   with self.assertRaisesRegex(RuntimeError,"DECODE_SHA_OR_SIZE"):
    m.decode_verified(arc,out,"0"*64,3,0o600,os.getuid(),os.getgid(),1)
if __name__=="__main__":unittest.main()
