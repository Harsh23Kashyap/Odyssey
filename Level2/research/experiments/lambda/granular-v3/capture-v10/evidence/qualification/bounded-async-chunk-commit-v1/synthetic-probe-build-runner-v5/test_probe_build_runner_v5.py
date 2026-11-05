import hashlib,importlib.util,stat,tempfile,unittest
from pathlib import Path
H=Path(__file__).resolve().parent
S=importlib.util.spec_from_file_location("probe_build_runner_v5",H/"probe_build_runner_v5.py")
M=importlib.util.module_from_spec(S);S.loader.exec_module(M)

class Driver:
 MAX_SOURCE_BYTES=2*1024**3
 def source_pathset(self,root):
  return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
 def safe_relative(self,root,rel):
  p=Path(root)/rel
  if p.is_symlink() or not p.is_file():raise M.Refusal("TEST_UNSAFE")
  return p
 def hash_file(self,p,limit):
  st=p.stat();h=hashlib.sha256();n=0
  with p.open("rb") as f:
   for b in iter(lambda:f.read(65536),b""):h.update(b);n+=len(b)
  return h.hexdigest(),n,st

def info_for(root):
 probe=Path("src/bin/remote_trace_probe.rs")
 ordinary=Path("src/main.rs")
 for rel in (probe,ordinary):
  p=root/rel;p.parent.mkdir(parents=True,exist_ok=True)
  if rel==probe:p.write_bytes(M.PROBE.read_bytes())
  else:p.write_bytes(b"stable source")
 rows=[]
 for rel in (probe,ordinary):
  p=root/rel;h,n,st=Driver().hash_file(p,1024*1024)
  rows.append({"path":rel.as_posix(),"sha256":h,"bytes":n,"mode":stat.S_IMODE(st.st_mode)})
 rows.sort(key=lambda r:r["path"])
 st=root.stat()
 return {"root":root,"member_rows":rows,"root_identity":{"dev":st.st_dev,"inode":st.st_ino,"mode":stat.S_IMODE(st.st_mode)}}

class RunnerTests(unittest.TestCase):
 def test_actual_v5_headroom_review_binds_exact_helper_and_limits(self):
  review=M.verify_headroom_review()
  self.assertEqual(review["status"],"ROOT_APPROVED_PROBE_EPHEMERAL_HEADROOM_PREPARATION")
  self.assertEqual(review["helper_sha256"],M.HEADROOM_SHA)
  self.assertEqual(review["minimum_start_free_bytes"],M.START)
  self.assertEqual(review["stop_free_bytes"],M.STOP)
 def test_headroom_review_rejects_invented_historical_shape(self):
  import json
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"r.json";doc=json.loads(M.HEADROOM_REVIEW.read_text())
   doc["status"]="ROOT_APPROVED_TWO_NATIVE_RETRIES_WITH_SCOPED_HOST_PREPARATION"
   raw=(json.dumps(doc,sort_keys=True)+"\n").encode();p.write_bytes(raw)
   with self.assertRaisesRegex(M.Refusal,"HEADROOM_REVIEW_FIELD:status"):
    M.verify_headroom_review(p,M.sha(raw))
 def test_probe_only_command(self):
  self.assertEqual(M.command("/cargo"),["/cargo","build","--offline","--locked","--target","x86_64-unknown-linux-gnu","--bin","remote-trace-probe","-j2"])
 def test_postbuild_source_check_allows_only_pinned_probe_overlay(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);info=info_for(root)
   result=M.source_after_build(Driver(),info,expected_member_count=2)
   self.assertTrue(result["derived_source_unchanged_after_build"])
   self.assertEqual(result["member_count"],2)
 def test_postbuild_source_check_rejects_other_file_mutation(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);info=info_for(root);(root/"src/main.rs").write_bytes(b"changed")
   with self.assertRaisesRegex(M.Refusal,"POST_BUILD_SOURCE_CHANGED"):
    M.source_after_build(Driver(),info,expected_member_count=2)
 def test_postbuild_source_check_rejects_probe_mutation(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);info=info_for(root);(root/"src/bin/remote_trace_probe.rs").write_bytes(b"wrong")
   with self.assertRaisesRegex(M.Refusal,"POST_BUILD_SOURCE_CHANGED"):
    M.source_after_build(Driver(),info,expected_member_count=2)
 def test_postbuild_source_check_rejects_added_path(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);info=info_for(root);(root/"unexpected").write_bytes(b"x")
   with self.assertRaisesRegex(M.Refusal,"POST_BUILD_SOURCE_PATHSET"):
    M.source_after_build(Driver(),info,expected_member_count=2)
 def test_postbuild_source_check_requires_full_expected_count(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);info=info_for(root)
   with self.assertRaisesRegex(M.Refusal,"POST_BUILD_SOURCE_ROW_COUNT"):
    M.source_after_build(Driver(),info)
 def test_postbuild_source_check_rejects_mode_change(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);info=info_for(root);target=root/"src/main.rs";target.chmod(0o600)
   with self.assertRaisesRegex(M.Refusal,"POST_BUILD_SOURCE_CHANGED"):
    M.source_after_build(Driver(),info,expected_member_count=2)
 def test_build_environment_uses_reviewed_sanitizer(self):
  class D:
   def sanitized_build_env(self,base,tools,out):
    self.seen=(base,tools,out)
    return {"PATH":"/pinned"}
  driver=D();env=M.build_env(driver,{"tools":{"cargo":{"path":"/pinned/cargo"}}},Path("/tmp/out"))
  self.assertEqual(driver.seen[0],__import__("os").environ)
  self.assertEqual(env["PATH"],"/pinned")
  self.assertEqual(env["CARGO_NET_OFFLINE"],"true")
  self.assertEqual(env["CARGO_PROFILE_DEV_DEBUG"],"0")
  self.assertEqual(env["CARGO_INCREMENTAL"],"0")
  self.assertNotIn("CFLAGS",env)
if __name__=="__main__":unittest.main()
