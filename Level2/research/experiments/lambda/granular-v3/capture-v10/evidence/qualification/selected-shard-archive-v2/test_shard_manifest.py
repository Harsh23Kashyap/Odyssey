import hashlib,unittest
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE))
import shard_manifest as sm

class V2AuthorityTests(unittest.TestCase):
 def test_fixed_global_transition_and_control_part_paths(self):
  self.assertEqual(sm.NAMESPACE,"selected-shard-archive-v2")
  self.assertEqual(sm.GLOBAL_MANIFEST_REL.as_posix(),
   "evidence/qualification/filesystem-device-rebind-v1/selected-source-build-manifest-v3/manifest.json")
  self.assertEqual(sm.DEVICE_TRANSITION_REL.as_posix(),
   "evidence/qualification/filesystem-device-rebind-v1/device-transition-receipt-v1.json")
  self.assertEqual(sm.CONTROL_MANIFEST_DIR.as_posix(),
   "evidence/qualification/filesystem-device-rebind-v1/control-closure-v4")
  self.assertEqual(set(sm.CONTROL_PARTS),{"a","b"})
  self.assertEqual(sm.CONTROL_PARTS["a"]["part_id"],"candidate-v2-control-metadata-part-a")
  self.assertEqual(sm.CONTROL_PARTS["b"]["part_id"],"candidate-v2-control-metadata-part-b")
  self.assertNotEqual(sm.CONTROL_PARTS["a"]["review_index_path"],sm.CONTROL_PARTS["b"]["review_index_path"])

 def test_original_archive_core_is_byte_identical(self):
  old=ROOT/"evidence/qualification/selected-shard-archive-v1/archive_core_shard.py"
  new=HERE/"archive_core_shard.py"
  self.assertEqual(hashlib.sha256(old.read_bytes()).digest(),hashlib.sha256(new.read_bytes()).digest())

 def test_fixed_rederivation_review_is_read_only_authority(self):
  path=ROOT/sm.ROOT_REDERIVATION_REVIEW_REL
  self.assertEqual(sm.file_sha(path),sm.ROOT_REDERIVATION_REVIEW_SHA256)
  doc=sm.read_json(path)
  self.assertEqual(doc["status"],"ROOT_APPROVED_CONTENT_VERIFIED_DEVICE_REDERIVATION")
  self.assertFalse(doc["upload_authorized"])
  self.assertFalse(doc["query_dispatch_authorized"])
  self.assertFalse(doc["gate_update_authorized"])

 def test_review_payload_binds_rederivation_receipt_and_writer(self):
  context={"authority":{
   "manifest_file_sha256":"1"*64,"manifest_sha256":"2"*64,"manifest_path":sm.GLOBAL_MANIFEST_REL.as_posix(),
   "global_manifest_path":sm.GLOBAL_MANIFEST_REL.as_posix(),"global_manifest_sha256":"1"*64,
   "global_manifest_file_sha256":"1"*64,"global_manifest_canonical_sha256":"2"*64,
   "source_root":{"path":".","dev":16777234,"inode":1,"mode":493,"mtime_ns":1},
   "source_identity_sha256":"3"*64,"source_freeze_sha256":"4"*64,"build_manifest_sha256":"5"*64,
   "artifacts_sha256":"6"*64,"artifacts_count":7,"source_mappings_sha256":"7"*64,
   "source_mapping_count":2,"device_transition":{"path":sm.DEVICE_TRANSITION_REL.as_posix(),
    "sha256":"8"*64,"root_rederivation_review_sha256":sm.ROOT_REDERIVATION_REVIEW_SHA256,
    "device_transition_review_path":sm.DEVICE_TRANSITION_REVIEW_REL.as_posix(),
    "device_transition_review_sha256":sm.DEVICE_TRANSITION_REVIEW_SHA256}},
   "shard_id":"source-build-shard-000","shard_index":0,
   "shard":{"shard_manifest_sha256":"9"*64,"shard_manifest_bytes":123},
   "rows_sha256":"f"*64,"file_count":1,"source_bytes":123}
  payload=sm.review_payload(context,writer_sha256="a"*64,validator_sha256="b"*64,
   core_sha256="c"*64,base_core_sha256="d"*64,campaign_lock_sha256="e"*64,
   destination_bucket="bucket",destination_key="prefix/v2/key")
  self.assertEqual(payload["status"],"ROOT_APPROVED_SELECTED_SHARD_ARCHIVE_V2")
  self.assertEqual(payload["device_transition_receipt_sha256"],"8"*64)
  self.assertEqual(payload["root_rederivation_review_sha256"],sm.ROOT_REDERIVATION_REVIEW_SHA256)
  self.assertEqual(payload["device_transition_review_sha256"],sm.DEVICE_TRANSITION_REVIEW_SHA256)
  self.assertIsNone(payload["control_index_sha256"])
  sm.validate_review(payload,payload)

 def test_reserved_paths_fail_before_lookup(self):
  for rel in ("reserve/file","sealed-reserve/object","dir/Sealed-Reserve/file"):
   with self.subTest(path=rel),self.assertRaisesRegex(sm.ShardError,"RESERVED_SOURCE_COMPONENT"):
    sm._safe_rel(rel)

 @unittest.skipUnless((ROOT/sm.GLOBAL_MANIFEST_REL).is_file(),"global v3 inventory not generated yet")
 def test_actual_v3_global_shard_when_present(self):
  ctx=sm.selected_global_shard(ROOT,ROOT/sm.GLOBAL_MANIFEST_REL,0)
  self.assertEqual(ctx["authority"]["source_root"]["dev"],16777234)
  self.assertEqual(ctx["authority"]["device_transition"]["path"],sm.DEVICE_TRANSITION_REL.as_posix())
  self.assertEqual(ctx["authority"]["device_transition"]["sha256"],
   "1a23fc11ecb1a606483e23e7494c7f73ac60a76f8c69dc8c73d0d946a2c4ec93")
  self.assertEqual(ctx["authority"]["device_transition"]["device_transition_review_sha256"],
   sm.DEVICE_TRANSITION_REVIEW_SHA256)
  self.assertEqual(ctx["shard"]["source_rel"],"shards/shard-000.json")
  self.assertLessEqual(ctx["file_count"],600)
  self.assertLessEqual(ctx["source_bytes"],sm.MAX_RAW_BYTES)

if __name__=="__main__":unittest.main()
