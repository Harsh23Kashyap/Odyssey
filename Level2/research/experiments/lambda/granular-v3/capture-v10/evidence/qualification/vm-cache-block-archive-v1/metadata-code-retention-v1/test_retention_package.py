import hashlib,importlib.util,json,tarfile,tempfile,unittest,io
from pathlib import Path
sp=importlib.util.spec_from_file_location("retain",Path(__file__).with_name("build_retention_package.py"));m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m)
class RetentionTests(unittest.TestCase):
 def fixture(self,root,status="FULL_REMOTE_ARCHIVE_AND_ALL_35_ORIGINAL_STREAMS_VERIFIED"):
  sd=root/m.SOURCE;sd.mkdir(parents=True);pd=root/"evidence/qualification/vm-cache-block-archive-v1/metadata-code-retention-v1";pd.mkdir(parents=True)
  total=12023037952;rows=[{"path":f"evidence/qualification/synthetic-{i}.qcow2","bytes":1 if i<34 else total-34,"sha256":f"{i:064x}"} for i in range(35)]
  inv={"schema":"vm-cache-block-source-manifest-v1","status":"READ_ONLY_SOURCE_BLOCK_INVENTORY_COMPLETE","source_files":35,"logical_bytes":total,"sources":rows}
  rec={"status":"LOCAL_ARCHIVE_BUILT_AND_ALL_SOURCE_STREAMS_RECONSTRUCTED","source_paths_unchanged":True,"source_poststat_stable":True,"archive":{"sha256":m.ARCHIVE_SHA,"bytes":m.ARCHIVE_BYTES}}
  data={"source-inventory-v1.json":json.dumps(inv).encode(),"build-reconstruction-receipt-v3.json":json.dumps(rec).encode(),"decoder-v3.py":b"d","build_vm_block_archive_v3.py":b"b","test_block_archive_v2.py":b"t","preserve_vm_archive.py":b"p"}
  proof={"schema":"vm-cache-block-archive-full-s3-reconstruction-v1","status":status,"campaign_id":"lambda-granular-v3-capture-r10","bucket":"harsh-lambda-full-v1-356764711652","bucket_region":"us-west-1","key":"campaigns/lambda-granular-v3-capture-r10/qualification/vm-cache-block-archive-v1/"+m.ARCHIVE_SHA+"/vm-cache-blocks-v3.tar.gz","bytes":m.ARCHIVE_BYTES,"sha256":m.ARCHIVE_SHA,"full_get":{"bytes":m.ARCHIVE_BYTES,"sha256":m.ARCHIVE_SHA},"etag":"e","get_request_id":"id","source_eviction_performed":False,"lambda_invoked":False,"campaign_admission":False,"put_performed":True,"version_id":None,"remote_reconstruction":{"status":"ALL_SOURCE_STREAMS_RECONSTRUCTED_AND_HASHED","source_count":35,"source_bytes":total,"unique_block_count":63234,"unique_block_bytes":4144103424,"reconstructed":[{"path":r["path"],"bytes":r["bytes"],"sha256":r["sha256"]} for r in rows]}}
  proof.update(source_inventory_sha256=hashlib.sha256(data["source-inventory-v1.json"]).hexdigest(),local_reconstruction_receipt_sha256=hashlib.sha256(data["build-reconstruction-receipt-v3.json"]).hexdigest(),decoder_sha256=hashlib.sha256(data["decoder-v3.py"]).hexdigest(),auditor_sha256=hashlib.sha256(data["preserve_vm_archive.py"]).hexdigest())
  data["s3-full-readback-reconstruction-v1.json"]=json.dumps(proof).encode()
  for n,b in data.items():(sd/n).write_bytes(b)
  m.PINS={n:(None if n=="s3-full-readback-reconstruction-v1.json" else hashlib.sha256(b).hexdigest()) for n,b in data.items()}
  for rel in m.EXTRA:p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b"# fixture\n")
  return data
 def test_waits_for_complete_proof_before_output(self):
  with tempfile.TemporaryDirectory() as td:
   r=Path(td).resolve();self.fixture(r,"PENDING");(r/m.SOURCE/"s3-full-readback-reconstruction-v1.json").unlink()
   with self.assertRaises(FileNotFoundError):m.build(r)
   self.assertFalse((r/m.OUT).exists())
 def test_partial_proof_refused(self):
  with tempfile.TemporaryDirectory() as td:
   r=Path(td).resolve();self.fixture(r,"PENDING")
   with self.assertRaisesRegex(ValueError,"REMOTE_NOT_COMPLETE"):m.build(r)
   self.assertFalse((r/m.OUT).exists())
 def test_mismatched_reconstruction_rows_refused(self):
  with tempfile.TemporaryDirectory() as td:
   r=Path(td).resolve();self.fixture(r);p=r/m.SOURCE/"s3-full-readback-reconstruction-v1.json";d=json.loads(p.read_bytes());d["remote_reconstruction"]["reconstructed"].pop();p.write_text(json.dumps(d));m.PINS["s3-full-readback-reconstruction-v1.json"]=None
   with self.assertRaisesRegex(ValueError,"REMOTE_ROWS"):m.build(r)
 def test_bundle_is_deterministic_bounded_and_metadata_only(self):
  with tempfile.TemporaryDirectory() as td:
   r=Path(td).resolve();inputs=self.fixture(r);first=m.build(r);tar1=r/m.OUT/"metadata-code-retention-v1.tar.gz";body=tar1.read_bytes();self.assertLessEqual(len(body),m.CAP)
   with tarfile.open(fileobj=io.BytesIO(body),mode="r:gz") as tf:
    ms=tf.getmembers();self.assertEqual(ms[0].name,"manifest.json");self.assertEqual(len(ms),len(inputs)+len(m.EXTRA)+1);self.assertEqual(len({x.name for x in ms}),len(ms));self.assertTrue(all(x.isfile() for x in ms))
    got={x.name:tf.extractfile(x).read() for x in ms};self.assertFalse(json.loads(got["manifest.json"])["source_archive"]["included"])
    for n,b in inputs.items():self.assertEqual(got["payload/"+n],b)
   second=m.build(r,m.OUT.with_name("package-repeat"));self.assertEqual(body,(r/m.OUT.with_name("package-repeat")/"metadata-code-retention-v1.tar.gz").read_bytes())
 def test_symlink_and_reserve_paths_refused(self):
  with tempfile.TemporaryDirectory() as td:
   r=Path(td).resolve();(r/"real").mkdir();(r/"real/f").write_bytes(b"x");(r/"alias").symlink_to(r/"real",target_is_directory=True)
   with self.assertRaisesRegex(ValueError,"UNSAFE_ANCESTOR"):m.safe_read(r,"alias/f",3)
   with self.assertRaisesRegex(ValueError,"UNSAFE_PATH"):m.safe_read(r,"evidence/Sealed-Reserve/a",4)
if __name__=="__main__":unittest.main()
