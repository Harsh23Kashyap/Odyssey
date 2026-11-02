import json, tempfile, unittest
from pathlib import Path
from restore import head_identity, write_exclusive

class RestoreSourceTests(unittest.TestCase):
 def test_head_identity_rejects_changed_etag_and_retries(self):
  archive={'bytes':17,'etag':'"pinned"','version_id':None}
  valid={'ContentLength':17,'ETag':'"pinned"','VersionId':None,'LastModified':'now','ResponseMetadata':{'HTTPStatusCode':200,'RequestId':'head1','RetryAttempts':0}}
  self.assertEqual(head_identity(valid,archive)['etag'],'"pinned"')
  bad={**valid,'ETag':'"other"'}
  with self.assertRaisesRegex(RuntimeError,'ETag'):head_identity(bad,archive)
  bad={**valid,'ResponseMetadata':{**valid['ResponseMetadata'],'RetryAttempts':1}}
  with self.assertRaisesRegex(RuntimeError,'HEAD_RESPONSE_INVALID'):head_identity(bad,archive)

 def test_started_and_failure_ledgers_are_exclusive_durable_files(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'restore-started.json';write_exclusive(p,{'status':'STARTED'})
   self.assertEqual(json.loads(p.read_text())['status'],'STARTED')
   with self.assertRaises(FileExistsError):write_exclusive(p,{'status':'OVERWRITE'})

if __name__=='__main__':unittest.main(verbosity=2)
