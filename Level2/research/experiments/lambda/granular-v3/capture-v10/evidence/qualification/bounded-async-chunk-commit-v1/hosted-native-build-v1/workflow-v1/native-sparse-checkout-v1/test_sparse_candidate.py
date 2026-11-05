import ast,importlib.util,json,stat,unittest,yaml
from pathlib import Path
HERE=Path(__file__).resolve().parent
def module(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=module("sparse_candidate",HERE/"prepare_candidate.py")
h=module("headroom",HERE/"prepare_hosted_headroom.py")
class Tests(unittest.TestCase):
 def setUp(self):
  self.old=yaml.load((HERE/"workflow-before.yml").read_text(),Loader=yaml.BaseLoader);self.new=yaml.load((HERE/"native-sparse-candidate.yml").read_text(),Loader=yaml.BaseLoader)
 def test_only_two_control_directories(self):
  checkout=next(s for s in self.new["jobs"]["native"]["steps"] if s.get("uses","").startswith("actions/checkout@"))
  self.assertEqual(checkout["with"]["sparse-checkout-cone-mode"],"false")
  self.assertEqual(checkout["with"]["sparse-checkout"].splitlines(),["/"+m.CONTROL+"workflow-v1/","/"+m.CONTROL+"toolchain-provision-v1/"])
  self.assertNotIn("filter",checkout["with"]);self.assertEqual(checkout["with"]["persist-credentials"],"false")
 def test_existing_steps_and_bounds_unchanged(self):
  self.assertEqual({k:v for k,v in self.old.items() if k!="jobs"},{k:v for k,v in self.new.items() if k!="jobs"})
  a=self.old["jobs"]["native"];b=self.new["jobs"]["native"]
  self.assertEqual({k:v for k,v in a.items() if k!="steps"},{k:v for k,v in b.items() if k!="steps"})
  newsteps=[s for s in b["steps"] if s.get("name") not in ("Record actual disk capacity immediately before native driver","Prepare only unused ephemeral runner SDK headroom")]
  self.assertEqual(len(a["steps"]),len(newsteps))
  for x,y in zip(a["steps"],newsteps):
   y=dict(y)
   if y.get("uses","").startswith("actions/checkout@"):y["with"]={k:v for k,v in y["with"].items() if not k.startswith("sparse-checkout")}
   if y.get("uses","").startswith("actions/upload-artifact@"):
    y["with"]=dict(y["with"]);y["with"]["path"]="\n".join(line for line in y["with"]["path"].split("\n") if "native-disk-preflight.json" not in line and "hosted-sdk-headroom.json" not in line)
   self.assertEqual(x,y)
 def test_disk_receipt_commands_and_order(self):
  steps=self.new["jobs"]["native"]["steps"];i=next(i for i,s in enumerate(steps) if s.get("name")=="Record actual disk capacity immediately before native driver")
  self.assertEqual(steps[i+1]["name"],"Run the separately reviewed native driver")
  code=steps[i]["run"].split("python3 - <<'PY'\n",1)[1].rsplit("\nPY",1)[0];ast.parse(code)
  self.assertIn('["df","-Pk"',code);self.assertIn('["du","-sk"',code);self.assertIn("shutil.disk_usage",code);self.assertIn("10*1024**3",code)
 def test_required_active_control_dependencies(self):
  w=HERE.parent
  required=["workflow_gate.py","verify_bundle.py","build_native_driver_v2.py","http_get_receipt.py","install_supplement.py","job_window_guard.py","package_results.py","workflow-inputs.json","source-candidate-manifest.json","root-build-source-input-review-v1.json","independent-remote-member-audit-v1.json","official-linux-tool-pins-v1.json","official-rust-linux-pins-v1.json","channel-rust-1.96.0.toml","toolchain/root-reviewed-toolchain-manifest-v1.json","toolchain/root-toolchain-review-v1.json","native-test-supplement/test-supplement-manifest.json","native-test-supplement/root-test-supplement-review-v1.json","native-test-supplement/remote-proof-v1.json"]
  for rel in required:self.assertTrue((w/rel).is_file(),rel)
  self.assertTrue((w.parent/"toolchain-provision-v1/provision_linux_toolchain.py").is_file());self.assertTrue((w.parent/"toolchain-provision-v1/root-provision-recipe-approval-v1.json").is_file())
 def test_transform_deterministic(self):self.assertEqual(m.transform((HERE/"workflow-before.yml").read_text()),(HERE/"native-sparse-candidate.yml").read_text())
class FakePath:
 def __init__(self,name,link=False):self.name=name;self.link=link
 def is_symlink(self):return self.link
 def resolve(self):return self.name
 def exists(self):return True
 def lstat(self):return type("S",(),{"st_mode":stat.S_IFDIR|0o755})()
class HeadroomTests(unittest.TestCase):
 def test_skip_when_enough(self):
  calls=[];r=h.prepare(free=lambda:21*1024**3,remove=lambda a:calls.append(a),path_factory=FakePath)
  self.assertFalse(r["cleanup_performed"]);self.assertEqual(calls,[])
 def test_fixed_paths_only_no_local_deletion(self):
  calls=[];values=iter([5*1024**3,25*1024**3])
  def remove(argv):calls.append(argv);return 0
  r=h.prepare(free=lambda:next(values),remove=remove,path_factory=FakePath)
  self.assertTrue(r["cleanup_performed"]);self.assertEqual(calls,[["sudo","-n","rm","-rf","--",*h.FIXED]])
 def test_target_miss_above_original_floor_accepted(self):
  values=iter([12*1024**3,14*1024**3])
  row=h.prepare(free=lambda:next(values),remove=lambda a:0,path_factory=FakePath)
  self.assertFalse(row["target_met"]);self.assertEqual(row["after_free_bytes"],14*1024**3)
 def test_below_original_start_floor_refused(self):
  values=iter([5*1024**3,9*1024**3])
  with self.assertRaisesRegex(h.Refusal,"HOSTED_HEADROOM_BELOW_10_GIB"):h.prepare(free=lambda:next(values),remove=lambda a:0,path_factory=FakePath)
 def test_known_partial_timeout_above_floor_proceeds(self):
  values=iter([5*1024**3,14*1024**3]);receipts=[]
  def timeout(argv):raise h.Refusal("SDK_REMOVAL_TIMEOUT")
  row=h.prepare(free=lambda:next(values),remove=timeout,path_factory=FakePath,persist=lambda r:receipts.append(dict(r)))
  self.assertEqual(row["cleanup_status"],"PARTIAL_TIMEOUT");self.assertTrue(row["cleanup_performed"]);self.assertFalse(row["cleanup_complete"]);self.assertFalse(row["target_met"]);self.assertEqual(row["status"],"HEADROOM_READY")
  self.assertTrue(any(r.get("cleanup_status")=="PARTIAL_TIMEOUT" for r in receipts))
 def test_known_partial_timeout_below_floor_refused(self):
  values=iter([5*1024**3,9*1024**3]);receipts=[]
  def timeout(argv):raise h.Refusal("SDK_REMOVAL_TIMEOUT")
  with self.assertRaisesRegex(h.Refusal,"HOSTED_HEADROOM_BELOW_10_GIB"):h.prepare(free=lambda:next(values),remove=timeout,path_factory=FakePath,persist=lambda r:receipts.append(dict(r)))
  self.assertEqual(receipts[-1]["cleanup_status"],"PARTIAL_TIMEOUT");self.assertFalse(receipts[-1]["target_met"]);self.assertEqual(receipts[-1]["after_free_bytes"],9*1024**3)
 def test_wrong_or_symlink_paths_refused(self):
  with self.assertRaisesRegex(h.Refusal,"CLEANUP_PATH_NOT_FIXED"):h.prepare(paths=("/tmp/test",))
  with self.assertRaisesRegex(h.Refusal,"CLEANUP_PATH_NONCANONICAL"):h.prepare(path_factory=lambda n:FakePath(n,True))
if __name__=="__main__":unittest.main()
