import base64,copy,hashlib,importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
p=Path(__file__).with_name('evict_service_verified_archives.py');s=importlib.util.spec_from_file_location('evict_test',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Tests(unittest.TestCase):
 def fixture(self):
  row={'archive_sha256':'a'*64,'archive_bytes':12};v={'status':'S3_SERVICE_FULL_OBJECT_SHA256_VERIFIED','independent_download_verification':False,'bucket':m.BUCKET,'key':'campaigns/lambda-granular-v3-capture-r10/local-cache/objects/'+'a'*64,'sha256':'a'*64,'bytes':12,'checksum_type':'FULL_OBJECT','service_sha256_base64':base64.b64encode(bytes.fromhex('a'*64)).decode(),'source_manifest_sha256':m.MANIFEST_SHA,'original_image':row,'etag':'"e"','head_request_id':'req'};return row,v
 def test_full_object_service_contract(self):
  row,v=self.fixture();m.validate_service(v,row)
  for key,value in [('checksum_type','COMPOSITE'),('service_sha256_base64','bad'),('bytes',13),('independent_download_verification',True),('key','reserve/key')]:
   bad=copy.deepcopy(v);bad[key]=value
   with self.assertRaises(ValueError):m.validate_service(bad,row)
 def test_fresh_remote_pointer_durable_before_archive_unlink(self):
  with tempfile.TemporaryDirectory()as d:
   store=Path(d);archive=store/'data';archive.write_bytes(b'abc');receipt=store/'receipt';receipt.write_text('{}');pointer=store/'pointer';pointer.write_text('{}');remote=store/'remote';item={'archive':str(archive),'archive_sha256':m.sha(archive),'archive_bytes':3,'receipt':str(receipt),'receipt_sha256':m.sha(receipt),'local_pointer':str(pointer),'local_pointer_sha256':m.sha(pointer),'remote_pointer':str(remote),'service_reference':{'synthetic':True}};plan={'archives':[item]};original=Path.unlink
   def checked_unlink(p,*a,**k):
    self.assertTrue(remote.is_file());self.assertTrue(receipt.is_file());self.assertTrue(pointer.is_file());return original(p,*a,**k)
   with patch.object(m,'STORE',store),patch.object(m,'preflight',return_value=plan),patch.object(m,'safe',side_effect=lambda p:p),patch.object(Path,'unlink',checked_unlink):m.apply(plan)
   self.assertFalse(archive.exists());self.assertTrue(receipt.exists());self.assertTrue(pointer.exists());self.assertFalse(json.loads(remote.read_text())['independent_download_verification'])
 def test_changed_plan_refuses_before_intent(self):
  with tempfile.TemporaryDirectory()as d,patch.object(m,'STORE',Path(d)),patch.object(m,'preflight',return_value={'changed':True}):
   with self.assertRaisesRegex(ValueError,'PLAN_CHANGED'):m.apply({'original':True})
   self.assertFalse(list(Path(d).iterdir()))
if __name__=='__main__':unittest.main()
