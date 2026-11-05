import hashlib,importlib.util,json,os,tempfile,unittest,datetime
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
spec=importlib.util.spec_from_file_location("downloader",Path(__file__).with_name("download_inputs.py"))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class DownloadTests(unittest.TestCase):
 def fixture(self,root):
  rows=[{"filename":n,"bytes":1,"sha256":hashlib.sha256(b"x").hexdigest(),"secret":"URL"+str(i),"key":"key"+str(i),"etag":"expected-etag"+str(i)} for i,n in enumerate(sorted(m.NAMES))]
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
   with patch.dict(os.environ,{**{r["secret"]:"https://example.test/private" for r in rows},"CURRENT_BOOTSTRAP_CREDENTIAL_EXPIRY_UTC":(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(hours=1)).isoformat()}),patch.object(m.shutil,"disk_usage",return_value=SimpleNamespace(free=4*1024**3)),patch.object(m.subprocess,"run",side_effect=self.fake):
    out=m.download(root/"stage",p)
   self.assertEqual(len(out["objects"]),5);self.assertEqual([x["expected_etag"] for x in out["objects"]],[x["etag"] for x in rows]);self.assertTrue(all("etag" not in x for x in out["objects"]));self.assertNotIn("private",(root/"stage/download-proof.json").read_text())
 def test_missing_url_fails_before_destination(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);p,rows=self.fixture(root)
   with patch.dict(os.environ,{},clear=True),self.assertRaisesRegex(ValueError,"MISSING"):
    m.download(root/"stage",p)
   self.assertFalse((root/"stage").exists())
 def test_bad_hash_retains_partial_without_success_proof(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);p,rows=self.fixture(root);doc=json.loads(p.read_text());doc["objects"][0]["sha256"]="0"*64;p.write_text(json.dumps(doc))
   with patch.dict(os.environ,{**{r["secret"]:"https://example.test/private" for r in rows},"CURRENT_BOOTSTRAP_CREDENTIAL_EXPIRY_UTC":(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(hours=1)).isoformat()}),patch.object(m.shutil,"disk_usage",return_value=SimpleNamespace(free=4*1024**3)),patch.object(m.subprocess,"run",side_effect=self.fake),self.assertRaisesRegex(ValueError,"FULL_SHA"):
    m.download(root/"stage",p)
   self.assertFalse((root/"stage/download-proof.json").exists())
 def test_budget_exhausted_before_second_file(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);p,rows=self.fixture(root)
   env={**{r["secret"]:"https://example.test/private" for r in rows},"CURRENT_BOOTSTRAP_CREDENTIAL_EXPIRY_UTC":(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(hours=1)).isoformat()}
   with patch.dict(os.environ,env),patch.object(m.shutil,"disk_usage",return_value=SimpleNamespace(free=4*1024**3)),patch.object(m.time,"monotonic",side_effect=[0,1,301]),patch.object(m.subprocess,"run",side_effect=self.fake) as run:
    with self.assertRaisesRegex(ValueError,"AGGREGATE_DOWNLOAD_DEADLINE_EXHAUSTED"):m.download(root/"stage",p)
   self.assertEqual(run.call_count,1)
   self.assertEqual(float(run.call_args.args[0][run.call_args.args[0].index("--max-time")+1]),299)
   self.assertEqual(run.call_args.kwargs["timeout"],304)
   self.assertFalse((root/"stage/download-proof.json").exists())
 def test_stale_expiry_refuses_before_creating_stage(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);p,rows=self.fixture(root)
   with patch.dict(os.environ,{"CURRENT_BOOTSTRAP_CREDENTIAL_EXPIRY_UTC":(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(seconds=359)).isoformat()}):
    with self.assertRaisesRegex(ValueError,"CREDENTIAL_LIFETIME_UNDER_360"):m.download(root/"stage",p)
   self.assertFalse((root/"stage").exists())
 def test_extra_or_duplicate_objects_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   p,rows=self.fixture(Path(d));doc=json.loads(p.read_text());doc["objects"].append(rows[0])
   with self.assertRaisesRegex(ValueError,"EXACT_FIVE"):m.validate(doc)
if __name__=="__main__":unittest.main()
