import importlib.util
from pathlib import Path
import unittest,json
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("restore_three",HERE/"restore_historical_metrics_v3.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
TX=m.ROOT/m.TX
class ReceiptTests(unittest.TestCase):
 def test_actual_capture_offload_receipts(self):
  c=m.MAPS["capture"]
  self.assertTrue(m.check_receipts("capture")[0] is c)
 def test_actual_historical_import_receipts(self):
  self.assertEqual(m.check_receipts("historical-import")[0]["map_sha"],"9c9a4a7d6785a0c67ed96c61d6a1d4794c44bcf4ece6f3902d49ddd93bf9c7c8")
 def test_actual_legacy_receipts(self):
  self.assertEqual(m.check_receipts("legacy-historical")[0]["map_sha"],"ff781dba809e563efc9e096e76966a2f0471cd162582047caf5cb2ce0af2b274")
 def test_unknown_copy_not_supported(self):
  with self.assertRaises(KeyError):m.check_receipts("other")
 def test_fixed_three_paths_only(self):
  self.assertEqual(set(m.MAPS),{"capture","historical-import","legacy-historical"})
 def test_all_index_hashes_and_full_sidecar_decode(self):
  for kind,c in m.MAPS.items():
   with self.subTest(copy=kind):
    self.assertEqual(m.digest(m.ROOT/Path(c["index"]))[0],c["index_sha"])
  self.assertEqual(m.verify_sidecar(),{"sidecar_sha256":m.ARCHIVE_SHA,"sidecar_bytes":m.ARCHIVE_BYTES,
   "decoded_sha256":m.SOURCE_SHA,"decoded_bytes":m.SOURCE_BYTES})
if __name__=="__main__":unittest.main()
