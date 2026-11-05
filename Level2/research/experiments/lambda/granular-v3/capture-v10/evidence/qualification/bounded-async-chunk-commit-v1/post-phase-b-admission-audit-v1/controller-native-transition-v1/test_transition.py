import importlib.util,unittest,tempfile,json,hashlib
from unittest.mock import patch
from pathlib import Path
s=importlib.util.spec_from_file_location("transition",Path(__file__).with_name("current_native_qualification_transition.py"));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Test(unittest.TestCase):
 def setup_rows(self):
  a={"artifacts":[{"path":"Cargo.lock","bytes":1,"sha256":"a"},{"path":"python/campaign.py","bytes":2,"sha256":"b"}]}
  b={"artifacts":[{"path":"Cargo.lock","bytes":1,"sha256":"a"},{"path":"python/campaign.py","bytes":3,"sha256":"c"},{"path":"python/current_native_qualification_transition.py","bytes":4,"sha256":"d"}]}
  p={"python/campaign.py":{"before":(2,"b"),"after":(3,"c")},"python/current_native_qualification_transition.py":{"before":None,"after":(4,"d")}}
  return a,b,p
 def test_exact_controller_delta(self):
  self.assertTrue(m.verify_source_transition(*self.setup_rows()))
 def test_cargo_drift_refused(self):
  a,b,p=self.setup_rows();b["artifacts"][0]["sha256"]="changed"
  with self.assertRaisesRegex(m.TransitionError,"NON_CONTROLLER"):m.verify_source_transition(a,b,p)
 def test_undeclared_python_refused(self):
  a,b,p=self.setup_rows();b["artifacts"].append({"path":"python/extra.py","bytes":1,"sha256":"x"})
  with self.assertRaisesRegex(m.TransitionError,"PATHSET"):m.verify_source_transition(a,b,p)
 def test_unapproved_refuses_before_any_proof(self):
  with self.assertRaisesRegex(m.TransitionError,"NOT_BOUND"):m.verify(Path("."),{})
 def test_pin_normalization_exact_literal_only(self):
  a=b'AUTHORITY_SHA256=None\nVALUE=1\n';b=b'AUTHORITY_SHA256="'+b'a'*64+b'"\nVALUE=1\n'
  self.assertEqual(m.normalized_gate_sha256(a),m.normalized_gate_sha256(b))
  self.assertNotEqual(m.normalized_gate_sha256(a),m.normalized_gate_sha256(b.replace(b"VALUE=1",b"VALUE=2")))
 def test_duplicate_or_malformed_pin_refused(self):
  for source in (b"AUTHORITY_SHA256=None\nAUTHORITY_SHA256=None\n",b'AUTHORITY_SHA256="wrong"\n'):
   with self.assertRaises(m.TransitionError):m.normalized_gate_sha256(source)
 def test_declared_gate_after_drift_refused(self):
  a,b,p=self.setup_rows();p["python/current_native_qualification_transition.py"]["after"]=(4,"malicious")
  with self.assertRaisesRegex(m.TransitionError,"PATCH_DRIFT"):m.verify_source_transition(a,b,p)
 def authority_fixture(self,root,cyclic=False,drift=False):
  source=b'AUTHORITY_SHA256=None\nVALUE=1\n'
  authority={"status":"ROOT_APPROVED_NATIVE_V3_CONTROLLER_AUTHORITY","normalized_gate_sha256":m.normalized_gate_sha256(source),"parent_freeze":{"path":"evidence/source/objects/"+("a"*64),"sha256":"a"*64},"parent_build":{"path":"evidence/source/objects/"+("b"*64),"sha256":"b"*64}}
  if cyclic:authority["successor_freeze"]={"sha256":"forbidden"}
  raw=json.dumps(authority).encode();pin=hashlib.sha256(raw).hexdigest()
  p=root/m.AUTHORITY_PATH;p.parent.mkdir(parents=True);p.write_bytes(raw)
  g=root/"python/current_native_qualification_transition.py";g.parent.mkdir();g.write_bytes(source.replace(b"None",b'"'+pin.encode()+b'"').replace(b"VALUE=1",b"VALUE=2") if drift else source.replace(b"None",b'"'+pin.encode()+b'"'))
  return pin
 def test_pre_successor_authority_binds_without_cycle(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();pin=self.authority_fixture(root)
   with patch.object(m,"AUTHORITY_SHA256",pin):self.assertEqual(m.bind_authority(root)["status"],"ROOT_APPROVED_NATIVE_V3_CONTROLLER_AUTHORITY")
 def test_authority_cannot_bind_successor(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();pin=self.authority_fixture(root,cyclic=True)
   with patch.object(m,"AUTHORITY_SHA256",pin),self.assertRaisesRegex(m.TransitionError,"CYCLIC"):m.bind_authority(root)
 def test_mutable_parent_reference_refused(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();pin=self.authority_fixture(root)
   p=root/m.AUTHORITY_PATH;d=json.loads(p.read_text());d["parent_freeze"]["path"]="evidence/source/freeze.json";raw=json.dumps(d).encode();p.write_bytes(raw);pin=hashlib.sha256(raw).hexdigest()
   with patch.object(m,"AUTHORITY_SHA256",pin),self.assertRaisesRegex(m.TransitionError,"IMMUTABLE_PARENT"):m.bind_authority(root)
 def test_nonliteral_gate_change_refused(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();pin=self.authority_fixture(root,drift=True)
   with patch.object(m,"AUTHORITY_SHA256",pin),self.assertRaisesRegex(m.TransitionError,"GATE_SOURCE_DRIFT"):m.bind_authority(root)
 def test_default_old_route_preserved(self):
  root=Path(__file__).resolve().parents[5]
  candidate=Path(__file__).with_name("campaign.py.candidate").read_text()
  self.assertIn("digest(path) == compatibility.PARENT_RECEIPT_SHA256",candidate)
  self.assertIn("require_gate(root, 'forecast')",candidate)
if __name__=="__main__":unittest.main()

class FullVerify(unittest.TestCase):
 def fixture(self,root,case=None):
  def raw(path,data):
   p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
   return {"path":path,"bytes":len(data),"sha256":hashlib.sha256(data).hexdigest()}
  def doc(path,data):
   data=(json.dumps(data,sort_keys=True)+"\n").encode()
   if path.startswith("parent/"):path="evidence/source/objects/"+hashlib.sha256(data).hexdigest()
   return raw(path,data)
  def freeze(files):return {"artifacts":[dict(row) for row in files]}
  cargo=raw("Cargo.lock",b"locked");oldcampaign={"path":"python/campaign.py","bytes":3,"sha256":hashlib.sha256(b"old").hexdigest()}
  campaign=raw("python/campaign.py",b"new")
  parent=doc("parent/freeze.json",freeze([cargo,oldcampaign]))
  fields={"worker_package":"package_sha256","telemetry_layer":"telemetry_layer_sha256","worker":"bootstrap_sha256","helper":"extension_sha256","launcher":"launcher_sha256"}
  runtime={name:raw("runtime/"+name,name.encode()) for name in fields}
  oldbuild={field:runtime[name]["sha256"] for name,field in fields.items()}
  oldbuild.update(source_freeze_sha256=parent["sha256"],build_toolchain={"host":"linux","compiler":"pinned"},remote_trace_memory_identity={"worker":16777216,"helper":41943040})
  pb=doc("parent/build.json",oldbuild)
  result={"status":"READY_FOR_INDEPENDENT_REVIEW_NOT_ADMISSION","pending_categories":[],"category_results":{str(n):{"status":"SEMANTICS_CHECKED"} for n in range(8)}}
  if case=="missing_category":result["category_results"].pop("7")
  vr=doc("proof/verifier.json",result)
  closure={"status":"ALL_EIGHT_RAW_ARCHIVES_FULL_S3_READBACK_VERIFIED","artifact_count":8,"artifacts":[{"id":n} for n in range(8)],"successful_run_id":42106583159,"lambda_invoked":False,"campaign_admission":False}
  if case=="invalid_closure":closure["status"]="UPLOAD_ONLY_NOT_READBACK"
  ar=doc("proof/archive.json",closure)
  native={"status":"ROOT_REVIEWED_NATIVE_V3_QUALIFIED","source_freeze_sha256":parent["sha256"],"build_manifest_sha256":pb["sha256"],"verifier_result_sha256":vr["sha256"],"full_archive_closure_sha256":ar["sha256"],"contract_id":"fixed","covered_scope":["runtime"],"parent_build_identities":oldbuild}
  nr=doc("proof/native.json",native)
  gate_source=Path(m.__file__).read_bytes()
  authority={"status":"ROOT_APPROVED_NATIVE_V3_CONTROLLER_AUTHORITY","normalized_gate_sha256":m.normalized_gate_sha256(gate_source),"campaign_patch":{"before":[3,oldcampaign["sha256"]],"after":[campaign["bytes"],campaign["sha256"]]},"parent_freeze":parent,"parent_build":pb,"native_v3_qualification":nr,"native_v3_verifier_result":vr,"full_archive_closure":ar,"runtime_artifacts":runtime}
  au=doc(m.AUTHORITY_PATH,authority)
  gate=raw("python/current_native_qualification_transition.py",gate_source.replace(b"\nAUTHORITY_SHA256=None\n",b'\nAUTHORITY_SHA256="'+au["sha256"].encode()+b'"\n'))
  sf=doc("evidence/source/freeze.json",freeze([cargo,campaign,gate]))
  build=dict(oldbuild);build.update(source_freeze_sha256=sf["sha256"],previous_build_manifest_sha256=pb["sha256"],controller_transition={"authority_sha256":au["sha256"],"parent_build_sha256":pb["sha256"]})
  if case=="build_drift":build["build_toolchain"]={"host":"changed"}
  sb=doc("evidence/build/manifest.json",build)
  descriptor={k:authority[k] for k in ("parent_freeze","parent_build","native_v3_qualification","native_v3_verifier_result","full_archive_closure","runtime_artifacts")}
  descriptor.update(successor_freeze=sf,successor_build=sb,controller_patches={"python/campaign.py":{"before":[3,oldcampaign["sha256"]],"after":[campaign["bytes"],campaign["sha256"]]},"python/current_native_qualification_transition.py":{"before":None,"after":[gate["bytes"],gate["sha256"]]}})
  if case=="proof_swap":descriptor["native_v3_verifier_result"]=dict(vr,path="proof/swapped.json")
  doc(m.REVIEW_PATH,descriptor)
  if case=="runtime_drift":(root/"runtime/helper").write_bytes(b"altered")
  allocation={"contract_id":"fixed","requested_scope":["other" if case=="wrong_scope" else "runtime"]}
  return allocation,au["sha256"],parent["sha256"],pb["sha256"]
 def exercise(self,case=None,reason=None):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();allocation,authority,parent,build=self.fixture(root,case)
   with patch.object(m,"AUTHORITY_SHA256",authority),patch.object(m,"PARENT_FREEZE_SHA256",parent),patch.object(m,"PARENT_BUILD_SHA256",build):
    if reason:
     with self.assertRaisesRegex(m.TransitionError,reason):m.verify(root,allocation)
    else:
     result=m.verify(root,allocation);self.assertEqual(result["status"],"QUALIFIED_NATIVE_V3_CONTROLLER_ONLY_TRANSITION");self.assertFalse(result["campaign_admission"]);self.assertFalse(result["deployment_authorized"])
 def test_full_success_real_files(self):self.exercise()
 def test_build_runtime_drift(self):self.exercise("build_drift","RUNTIME_BUILD_DRIFT")
 def test_runtime_file_drift(self):self.exercise("runtime_drift","RUNTIME_ARTIFACT_DRIFT")
 def test_proof_reference_swap(self):self.exercise("proof_swap","AUTHORITY_BINDING_DRIFT")
 def test_missing_eighth_category(self):self.exercise("missing_category","EIGHT_CATEGORIES_REQUIRED")
 def test_invalid_full_get_closure(self):self.exercise("invalid_closure","FULL_ARCHIVE_CLOSURE_REQUIRED")
 def test_wrong_scope(self):self.exercise("wrong_scope","SCOPE_NOT_PROVEN")
