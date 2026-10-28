import sys
sys.dont_write_bytecode=True
import base64,hashlib,json,tempfile,unittest
from pathlib import Path
import archive_chunks as a
from botocore.exceptions import ClientError,ReadTimeoutError
class S3:
 def __init__(self,lost=False):self.objects={};self.puts=0;self.lost=lost;self.heads=0
 def head_object(self,**kw):
  if kw['Key'] not in self.objects:raise ClientError({'Error':{'Code':'404'}},'HeadObject')
  self.heads+=1
  data=self.objects[kw['Key']];return {'ContentLength':len(data),'ChecksumType':'FULL_OBJECT','ChecksumSHA256':base64.b64encode(hashlib.sha256(data).digest()).decode(),'ETag':'etag','ResponseMetadata':{'RequestId':str(self.heads),'HTTPStatusCode':200}}
 def put_object(self,**kw):
  self.puts+=1
  if kw['Key'] in self.objects:raise ClientError({'Error':{'Code':'412'}},'PutObject')
  self.objects[kw['Key']]=kw['Body']
  if self.lost:self.lost=False;raise ReadTimeoutError(endpoint_url='synthetic')
  return {}
class Test(unittest.TestCase):
 def test_lost_ack_resume_ordered_bytes_and_canonical_index(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve();p=root/'archive';p.write_bytes(b'abcdefghijk');s=S3(True);digest=a.sha(p);out=root/'parts';r=a.archive(s,p,11,digest,out,part=3);index=json.loads((out/'index.json').read_bytes())
   self.assertEqual(b''.join(s.objects[row['key']] for row in index['parts']),p.read_bytes());self.assertEqual(hashlib.sha256((out/'index.json').read_bytes()).hexdigest(),r['index_service_proof']['sha256']);self.assertFalse(r['whole_remote_archive_sha256_verified']);puts=s.puts;a.archive(s,p,11,digest,out,part=3);self.assertEqual(s.puts,puts)
 def test_wrong_service_sha_and_changed_local_refuse(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td).resolve()/'a';p.write_bytes(b'a');s=S3();s.objects[a.PREFIX+hashlib.sha256(b'a').hexdigest()]=b'wrong'
   with self.assertRaisesRegex(ValueError,'SERVICE_CHUNK'):a.archive(s,p,1,a.sha(p),Path(td).resolve()/'out',part=1)
   with self.assertRaisesRegex(ValueError,'LOCAL_ARCHIVE_CHANGED'):a.archive(s,p,2,a.sha(p),Path(td).resolve()/'out2')
if __name__=='__main__':unittest.main()
