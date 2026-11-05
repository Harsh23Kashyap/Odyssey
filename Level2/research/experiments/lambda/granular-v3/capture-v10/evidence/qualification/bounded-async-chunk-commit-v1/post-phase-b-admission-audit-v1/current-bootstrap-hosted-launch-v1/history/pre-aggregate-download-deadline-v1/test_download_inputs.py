import hashlib,importlib.util,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
spec=importlib.util.spec_from_file_location("downloader",Path(__file__).with_name("download_inputs.py"))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class DownloadTests(unittest.TestCase):
 def fixture(self,root):
  rows=[{"filename":n,"bytes":1,"sha256":hashlib.sha256(b"x").hexdigest(),"secret":"URL"+str(i),"key":"key"+str(i)} for i,n in enumerate(sorted(m.NAMES))]
  doc={"objects":rows,"total_bytes":5};p=root/"inputs.json";p.write_text(json.dumps(doc))
  return p,rows
 def fake(self,args,**kwargs):
  Path(args[args.index("--output")+1]).write_bytes(b"x")
  self.assertIn("--retry",args);self.assertEqual(args[args.index("--retry")+1],"0")
  self.assertNotIn("https://",str(args));self.assertIn(b"https://",kwargs["input"])
  return SimpleNamespace(returncode=0)
 def test_all_five_full_hashes_and_no_url_receipt(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);p,rows=self.fixture(root)
   with patch.dict(os.environ,{r["secret"]:"https://example.test/private" for r in rows}),patch.object(m.shutil,"disk_usage",return_value=SimpleNamespace(free=4*1024**3)),patch.object(m.subprocess,"run",side_effect=self.fake):
    out=m.download(root/"stage",p)
   self.assertEqual(len(out["objects"]),5);self.assertNotIn("private",(root/"stage/download-proof.json").read_text())
 def test_missing_url_fails_before_destination(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);p,rows=self.fixture(root)
   with patch.dict(os.environ,{},clear=True),self.assertRaisesRegex(ValueError,"MISSING"):
    m.download(root/"stage",p)
   self.assertFalse((root/"stage").exists())
 def test_bad_hash_retains_partial_without_success_proof(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);p,rows=self.fixture(root);doc=json.loads(p.read_text());doc["objects"][0]["sha256"]="0"*64;p.write_text(json.dumps(doc))
   with patch.dict(os.environ,{r["secret"]:"https://example.test/private" for r in rows}),patch.object(m.shutil,"disk_usage",return_value=SimpleNamespace(free=4*1024**3)),patch.object(m.subprocess,"run",side_effect=self.fake),self.assertRaisesRegex(ValueError,"FULL_SHA"):
    m.download(root/"stage",p)
   self.assertFalse((root/"stage/download-proof.json").exists())
 def test_extra_or_duplicate_objects_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   p,rows=self.fixture(Path(d));doc=json.loads(p.read_text());doc["objects"].append(rows[0])
   with self.assertRaisesRegex(ValueError,"EXACT_FIVE"):m.validate(doc)
if __name__=="__main__":unittest.main()
