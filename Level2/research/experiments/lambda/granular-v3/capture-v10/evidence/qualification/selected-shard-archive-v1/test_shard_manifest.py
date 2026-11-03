import sys,unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(HERE))
import shard_manifest as sm

class GlobalShardManifestTests(unittest.TestCase):
 def setUp(self):
  self.path=ROOT/sm.GLOBAL_MANIFEST_REL

 def test_global_v2_coverage_and_selected_external_shard_validate(self):
  ctx=sm.selected_global_shard(ROOT,self.path,0)
  self.assertEqual(ctx["authority"]["manifest_file_sha256"],
   "81312af0e1125bbed24a68fa46eb2a84f6d36ca57dd47e6a763e43dee82fe056")
  self.assertEqual(ctx["authority"]["manifest_sha256"],
   "248aba738eb7844d216a1925ac2033e90cab22d0076ad22a1067a0dd348a58cb")
  self.assertEqual(ctx["authority"]["source_mappings_sha256"],
   "bc6799414c06f74ba9abb1eca6c9fa738599d636e3297c7363adcf586772abb6")
  self.assertEqual(ctx["file_count"],600)
  self.assertLessEqual(ctx["source_bytes"],sm.MAX_RAW_BYTES)
  self.assertEqual(ctx["rows_sha256"],"232be6e0f4a228a27b91ea739a5bb43ab9adda0a50994fbb03202f1fa6d58d3e")

 def test_review_payload_binds_exact_manifest_shard_core_and_destination(self):
  ctx=sm.selected_global_shard(ROOT,self.path,0)
  payload=sm.review_payload(ctx,writer_sha256="a"*64,validator_sha256="b"*64,
   core_sha256="c"*64,base_core_sha256="d"*64,campaign_lock_sha256="e"*64,
   destination_bucket="bucket",destination_key="prefix/key")
  self.assertEqual(payload["status"],sm.REVIEW_STATUS)
  self.assertEqual(payload["manifest_file_sha256"],ctx["authority"]["manifest_file_sha256"])
  self.assertEqual(payload["shard_manifest_sha256"],ctx["shard"]["shard_manifest_sha256"])
  self.assertEqual(payload["source_root"],ctx["authority"]["source_root"])
  sm.validate_review(payload,payload)
  changed=dict(payload);changed["destination_key"]="prefix/other"
  with self.assertRaisesRegex(sm.ShardError,"ROOT_REVIEW_BINDING"):
   sm.validate_review(changed,payload)

 def test_unknown_shard_index_fails_closed(self):
  with self.assertRaisesRegex(sm.ShardError,"SHARD_INDEX_RANGE"):
   sm.selected_global_shard(ROOT,self.path,999)

 def test_reserved_paths_rejected_before_lookup(self):
  for rel in ["reserve/file","sealed-reserve/object","dir/Sealed-Reserve/file"]:
   with self.subTest(path=rel),self.assertRaisesRegex(sm.ShardError,"RESERVED_SOURCE_COMPONENT"):
    sm._safe_rel(rel)

if __name__=="__main__":unittest.main()


import hashlib,json,tempfile
from unittest.mock import patch

class ControlManifestSyntheticTests(unittest.TestCase):
 def test_fixed_control_manifest_normalizes_to_review_payload(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve(); (root/"payload").mkdir()
   payload=root/"payload/member.bin";payload.write_bytes(b"tiny control archive member")
   row_stat=payload.lstat()
   row={"path":"payload/member.bin","bytes":row_stat.st_size,
    "sha256":hashlib.sha256(payload.read_bytes()).hexdigest(),"mode":row_stat.st_mode&0o777,
    "dev":row_stat.st_dev,"inode":row_stat.st_ino,"mtime_ns":row_stat.st_mtime_ns,
    "ctime_ns":row_stat.st_ctime_ns,"nlink":row_stat.st_nlink,"kind":"regular"}
   control_dir=root/sm.CONTROL_MANIFEST_DIR;control_dir.mkdir(parents=True)
   root_stat=root.lstat()
   source_root={"path":".","dev":root_stat.st_dev,"inode":root_stat.st_ino,
    "mode":root_stat.st_mode&0o777,"mtime_ns":root_stat.st_mtime_ns}
   global_auth={"manifest_path":sm.GLOBAL_MANIFEST_REL.as_posix(),
    "manifest_file_sha256":"1"*64,"manifest_sha256":"2"*64,
    "global_manifest_path":sm.GLOBAL_MANIFEST_REL.as_posix(),"global_manifest_sha256":"1"*64,
    "global_manifest_file_sha256":"1"*64,"global_manifest_canonical_sha256":"2"*64,
    "source_root":source_root,"source_identity_sha256":sm.canonical_sha(source_root),
    "source_freeze_sha256":"3"*64,"build_manifest_sha256":"4"*64,
    "artifacts_sha256":"5"*64,"artifacts_count":7,
    "source_mappings_sha256":"6"*64,"source_mapping_count":1}
   m={"schema":"selected-control-metadata-archive-manifest-v1",
    "status":"LOCAL_SELECTED_CONTROL_INVENTORY_ONLY_NOT_ARCHIVED",
    "source_rel":".","source_root":source_root,"source_identity":source_root,
    "source_identity_sha256":global_auth["source_identity_sha256"],
    "global_manifest_path":sm.GLOBAL_MANIFEST_REL.as_posix(),
    "global_manifest_file_sha256":"1"*64,"global_manifest_sha256":"2"*64,
    "source_freeze_sha256":"3"*64,"build_manifest_sha256":"4"*64,
    "artifacts_sha256":"5"*64,"artifacts_count":7,
    "source_mappings_sha256":"6"*64,"source_mapping_count":1,
    "shard_id":"candidate-v2-control-metadata","shard_index":None,
    "rows":[row],"row_count":1,"raw_bytes":row["bytes"],
    "rows_sha256":sm.canonical_sha([row]),"archive_proof_required":True,
    "canonical_receipt_written":False,"main_campaign_admitted":False,
    "unresolved_candidate_references":[],
    "candidate_reference_count":1,"candidate_reference_coverage":[
     {"path":row["path"],"bytes":row["bytes"],"sha256":row["sha256"]}]}
   manifest_path=root/sm.CONTROL_MANIFEST_DIR/"manifest-v999.json"
   manifest_path.write_text(json.dumps(m,sort_keys=True))
   fake={"authority":global_auth,"source":root,"source_identity":{
    "dev":source_root["dev"],"inode":source_root["inode"],
    "mode":source_root["mode"],"mtime_ns":source_root["mtime_ns"]}}
   with patch.object(sm,"_global_context",return_value=fake):
    context=sm.selected_control_shard(root,manifest_path)
   self.assertIsNone(context["shard_index"])
   self.assertEqual(context["file_count"],1)
   self.assertEqual(context["source_bytes"],row["bytes"])
   self.assertEqual(context["authority"]["global_manifest_file_sha256"],"1"*64)
   payload=sm.review_payload(context,writer_sha256="a"*64,
    validator_sha256="b"*64,core_sha256="c"*64,base_core_sha256="d"*64,
    campaign_lock_sha256="e"*64,destination_bucket="bucket",destination_key="prefix/key")
   self.assertEqual(payload["selected_manifest_path"],(sm.CONTROL_MANIFEST_DIR/"manifest-v999.json").as_posix())
   self.assertEqual(payload["global_manifest_canonical_sha256"],"2"*64)
   self.assertEqual(payload["shard_index"],None)
   m["rows"]=[dict(row,path="Sealed-Reserve/no-touch")]
   m["raw_bytes"]=row["bytes"]
   m["rows_sha256"]=sm.canonical_sha(m["rows"])
   m["candidate_reference_coverage"]=[{"path":m["rows"][0]["path"],
    "bytes":row["bytes"],"sha256":row["sha256"]}]
   manifest_path.write_text(json.dumps(m,sort_keys=True))
   with patch.object(sm,"_global_context",side_effect=AssertionError("global source read before selected path screen")):
    with self.assertRaisesRegex(sm.ShardError,"RESERVED_SOURCE_COMPONENT"):
     sm.selected_control_shard(root,manifest_path)

class FreezeAndBuildAuthorityTests(unittest.TestCase):
 def setUp(self):
  self.global_path=ROOT/sm.GLOBAL_MANIFEST_REL
  self.global_doc=json.loads(self.global_path.read_text())
  self.freeze_doc=json.loads((ROOT/"evidence/source/freeze.json").read_text())
  self.build_doc=json.loads((ROOT/"evidence/build/manifest.json").read_text())

 def _run_mutated_global(self,mutated):
  original=sm.read_json
  def fake_read_json(path,cap=sm.MAX_MANIFEST_BYTES):
   if Path(path)==self.global_path:return mutated
   return original(path,cap)
  with patch.object(sm,"read_json",side_effect=fake_read_json):
   return sm.selected_global_shard(ROOT,self.global_path,0)

 def test_removed_frozen_mapping_rejected_after_global_digests_and_shard_rows_recomputed(self):
  from collections import Counter
  m=json.loads(json.dumps(self.global_doc))
  counts=Counter(r["archived_path"] for r in m["source_mappings"])
  victim=next(r for r in m["source_mappings"] if counts[r["archived_path"]]==1)
  m["source_mappings"]=[r for r in m["source_mappings"] if r is not victim]
  m["source_mapping_count"]=len(m["source_mappings"])
  m["source_mapping_sha256"]=sm.canonical_sha(m["source_mappings"])
  m["source_mappings_sha256"]=m["source_mapping_sha256"]
  for shard in m["shards"]:
   removed=[r for r in shard["files"] if r["path"]==victim["archived_path"]]
   if removed:
    shard["files"]=[r for r in shard["files"] if r["path"]!=victim["archived_path"]]
    shard["file_count"]=len(shard["files"])
    shard["source_bytes"]=sum(r["bytes"] for r in shard["files"])
    shard["rows_sha256"]=sm.canonical_sha(shard["files"])
    m["selected_file_count"]-=len(removed)
    m["selected_source_bytes"]-=sum(r["bytes"] for r in removed)
    break
  m["content_sha256"]=sm.canonical_sha({k:v for k,v in m.items() if k!="content_sha256"})
  with self.assertRaisesRegex(sm.ShardError,"FREEZE_MAPPING_COVERAGE"):
   self._run_mutated_global(m)

 def test_swapped_worker_elf_raw_hash_rejected_against_build_manifest_role(self):
  m=json.loads(json.dumps(self.global_doc))
  worker=next(r for r in m["artifacts"] if r["role"]=="worker-elf")
  old_raw_hash=self.freeze_doc["artifacts"][0]["sha256"]
  worker["sha256"]=old_raw_hash
  for shard in m["shards"]:
   for row in shard["files"]:
    if row["path"]==worker["path"]:
     row["sha256"]=old_raw_hash
     shard["rows_sha256"]=sm.canonical_sha(shard["files"])
  m["artifacts_sha256"]=sm.canonical_sha(m["artifacts"])
  m["content_sha256"]=sm.canonical_sha({k:v for k,v in m.items() if k!="content_sha256"})
  with self.assertRaisesRegex(sm.ShardError,"GLOBAL_BUILD_ARTIFACT_ROLE_BINDING"):
   self._run_mutated_global(m)
