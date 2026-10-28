import sys
sys.dont_write_bytecode=True
import json,tempfile,unittest
from pathlib import Path
import freeze_windowed_source as f

class Freeze(unittest.TestCase):
 def fixture(self,root):
  s=root/'source';s.mkdir();(s/'a').write_bytes(b'actual source');(s/'a').chmod(0o755);rows=[{'path':'a','bytes':13,'sha256':f.sha(b'actual source')}]
  canonical=(json.dumps(rows,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)+'\n').encode();m={'files':rows,'files_manifest_sha256':f.sha(canonical),'catalog_sha256':'catalog','main_role_identity':{'worker':'unchanged'}};raw=json.dumps(m).encode();(s/'SOURCE-CANDIDATE-MANIFEST.json').write_bytes(raw);return s,f.sha(raw)
 def test_deterministic_roundtrip_modes_schema_createonly(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);s,h=self.fixture(root);one=f.freeze(s,root/'one',root,h,1,0);two=f.freeze(s,root/'two',root,h,1,0)
   self.assertEqual((root/'one/source.tar.gz').read_bytes(),(root/'two/source.tar.gz').read_bytes());self.assertFalse(one['campaign_admission']);self.assertEqual(one['source_files'],1)
   import tarfile
   with tarfile.open(root/'one/source.tar.gz') as t:self.assertEqual(t.getmember('a').mode,0o755)
   with self.assertRaisesRegex(ValueError,'OUTPUT_EXISTS'):f.freeze(s,root/'one',root,h,1,0)
 def test_changed_extra_symlink_and_manifest_reject(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);s,h=self.fixture(root);(s/'a').write_bytes(b'changed')
   with self.assertRaisesRegex(ValueError,'SOURCE_BYTES_CHANGED'):f.freeze(s,root/'bad',root,h,1,0)
   self.assertFalse((root/'bad/freeze.json').exists());(s/'extra').write_bytes(b'x')
   with self.assertRaisesRegex(ValueError,'FILE_SET'):f.inspect(s,h,1)
   (s/'extra').unlink();(s/'link').symlink_to(s/'a')
   with self.assertRaisesRegex(ValueError,'SYMLINK'):f.inspect(s,h,1)
if __name__=='__main__':unittest.main()
