import hashlib,importlib.util,json,tempfile,unittest
from pathlib import Path
H=Path(__file__).resolve().parent
S=importlib.util.spec_from_file_location("probe_build_runner_v6",H/"probe_build_runner_v6.py")
M=importlib.util.module_from_spec(S);S.loader.exec_module(M)
VERIFIER=M.mod(M.W/"verify_bundle_v2.py","actual_verify_bundle_v2")

def inputs():
 return json.loads((M.W/"workflow-inputs-v2.json").read_text())

def valid_receipt(padding=0):
 src=inputs()["source"]
 return {
  "schema":"hosted-native-build-input-verification-v1",
  "status":"SOURCE_ARCHIVE_SAFE_EXTRACTED_NOT_BUILD_ADMITTED",
  "source_input_review_sha256":src["root_input_review_sha256"],
  "independent_remote_audit_sha256":src["independent_remote_audit_sha256"],
  "source_manifest_sha256":M.SOURCE,
  "source_archive":src["source_archive"],
  "source_extraction":{"destination":"/tmp/verified-source","member_count":M.SOURCE_MEMBERS,"raw_bytes":M.SOURCE_BYTES,"members":[]},
  "lambda_invoked":False,"campaign_admission":False,
  "test_padding":"x"*padding,
 }
def write_json(path,value):
 raw=json.dumps(value,sort_keys=True,separators=(",",":")).encode();path.write_bytes(raw)
 return hashlib.sha256(raw).hexdigest(),len(raw)

class T(unittest.TestCase):
 def test_probe_only_command(self):
  self.assertEqual(M.command("/cargo"),["/cargo","build","--offline","--locked","--target","x86_64-unknown-linux-gnu","--bin","remote-trace-probe","-j2"])
 def test_source_receipt_above_old_two_mib_limit_uses_actual_verifier_api(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"receipt.json";digest,size=write_json(p,valid_receipt(2*1024*1024))
   self.assertGreater(size,2*1024*1024);self.assertLess(size,M.SOURCE_RECEIPT_LIMIT)
   r=M.read_source_receipt(VERIFIER,p,digest,inputs())
   self.assertEqual(r["status"],"SOURCE_ARCHIVE_SAFE_EXTRACTED_NOT_BUILD_ADMITTED")
   self.assertEqual(r["source_manifest_sha256"],M.SOURCE)
 def test_source_receipt_over_sixteen_mib_refuses_before_parse(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"receipt.json";p.write_bytes(b"{" + b"x"*(M.SOURCE_RECEIPT_LIMIT))
   digest=hashlib.sha256(p.read_bytes()).hexdigest()
   with self.assertRaisesRegex(M.Refusal,"SOURCE_RECEIPT_READ:BundleError:JSON_FILE_TYPE_OR_SIZE"):
    M.read_source_receipt(VERIFIER,p,digest,inputs())
 def test_source_receipt_rejects_wrong_status_and_source(self):
  for field,value,code in (("status","SOURCE_AND_TEST_SUPPLEMENT_SAFE_EXTRACTED_NOT_BUILD_ADMITTED","SOURCE_RECEIPT_STATUS"),("source_manifest_sha256","0"*64,"SOURCE_RECEIPT_MANIFEST")):
   with self.subTest(field=field),tempfile.TemporaryDirectory() as d:
    p=Path(d)/"receipt.json";doc=valid_receipt();doc[field]=value;digest,_=write_json(p,doc)
    with self.assertRaisesRegex(M.Refusal,code):M.read_source_receipt(VERIFIER,p,digest,inputs())
 def test_source_receipt_rejects_archive_or_member_count_drift(self):
  for field,mutate,code in (
   ("source_archive",lambda x:x.update(sha256="0"*64),"SOURCE_RECEIPT_ARCHIVE"),
   ("source_extraction",lambda x:x.update(member_count=M.SOURCE_MEMBERS-1),"SOURCE_RECEIPT_EXTRACTION_COUNTS"),
  ):
   with self.subTest(field=field),tempfile.TemporaryDirectory() as d:
    p=Path(d)/"receipt.json";doc=valid_receipt();mutate(doc[field]);digest,_=write_json(p,doc)
    with self.assertRaisesRegex(M.Refusal,code):M.read_source_receipt(VERIFIER,p,digest,inputs())
 def test_preflight_source_receipt_pair_is_required_and_validated(self):
  with self.assertRaisesRegex(M.Refusal,"SOURCE_RECEIPT_OPTION_PAIR"):
   M.validate_preflight_receipt_options(VERIFIER,Path("missing"),None,inputs())
  self.assertIsNone(M.validate_preflight_receipt_options(VERIFIER,None,None,inputs()))
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"receipt.json";digest,_=write_json(p,valid_receipt(2*1024*1024))
   got=M.validate_preflight_receipt_options(VERIFIER,p,digest,inputs())
   self.assertEqual(got["source_manifest_sha256"],M.SOURCE)
if __name__=="__main__":unittest.main()
