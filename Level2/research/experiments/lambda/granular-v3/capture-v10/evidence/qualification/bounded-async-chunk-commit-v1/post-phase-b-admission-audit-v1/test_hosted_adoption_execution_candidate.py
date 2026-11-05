import importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
s=importlib.util.spec_from_file_location("execution",Path(__file__).with_name("hosted_adoption_execution_candidate.py"));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class ExecutionTests(unittest.TestCase):
 def ref(self,r,name,obj):
  p=r/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(obj));return {"path":name,"bytes":p.stat().st_size,"sha256":m.a.digest(p)}
 def fixture(self,r):
  def elf():
   b=bytearray(120);b[:7]=b"\x7fELF\x02\x01\x01";b[18:20]=(62).to_bytes(2,"little");b[32:40]=(64).to_bytes(8,"little");b[54:56]=(56).to_bytes(2,"little");b[56:58]=(1).to_bytes(2,"little");b[64:68]=(1).to_bytes(4,"little");return bytes(b)
  staged={};bodies={}
  for role in ("bootstrap","telemetry-extension","static-telemetry-launcher"):
   p=r/role;p.write_bytes(elf());p.chmod(0o755);staged[role]={"path":role,"bytes":120,"sha256":m.a.digest(p),"mode":0o755};bodies[role]=elf()
  (r/"src/bin").mkdir(parents=True);lp=r/"src/bin/musl-COPYRIGHT.txt";lp.write_bytes(b"L");lp.chmod(0o644);bodies["license"]=b"L";lic={"path":"src/bin/musl-COPYRIGHT.txt","bytes":1,"sha256":m.a.digest(lp),"mode":0o644}
  cp=r/"src/bin/telemetry_limit_launcher.c";cp.write_bytes(b"C");csource={"path":"src/bin/telemetry_limit_launcher.c","bytes":1,"sha256":m.a.digest(cp),"mode":0o644}
  (r/"raw").write_bytes(b"raw");raw={"artifact_id":1,"bytes":3,"sha256":m.a.digest(r/"raw")}
  nested={"bytes":1,"sha256":"a"*64};meta={"artifact_id":1,"artifact_sha256":raw["sha256"],"nested_archive":nested,"ordered_member_ledger_sha256":"b"*64,"terminal_artifact_bindings":[{"matching_archived_elf":True}]*3,"elf_identities":[dict(x) for x in staged.values()]}
  recipe={"source_manifest_sha256":m.a.SOURCE_SHA,"raw_archive":raw,"nested_archive":nested,"ordered_member_ledger_sha256":"b"*64,"staged_identities":{**staged,"license":lic},"build_profiles":{}}
  refs={"build_metadata":self.ref(r,"meta",meta),"build_terminal":self.ref(r,"terminal",{"commands":[{"name":n,"argv":[n]} for n in ("bootstrap","telemetry-extension","static-telemetry-launcher")]}),"toolchain_manifest":self.ref(r,"linux-toolchain",{"platform":"linux"})}
  self.ref(r,m.a.BASE+"adoption-pins-v1.json",{"native_artifacts":[dict(x,role=k) for k,x in staged.items()],"references":refs})
  rows=[{"path":k,"bytes":v["bytes"],"sha256":v["sha256"]} for k,v in staged.items()]
  rows.extend([lic,csource]);source=self.ref(r,"source",{"members":rows});freeze=self.ref(r,"freeze",{"status":"FROZEN","artifacts":rows})
  proof=self.ref(r,"phaseb",{"full_get_verified":True,"phase_b_complete":True,"source_manifest_sha256":m.a.SOURCE_SHA,"helper_sha256":staged["telemetry-extension"]["sha256"],"helper_rlimit_as_bytes":41943040,"healthy_rounds":2,"healthy_events_each":50000,"trace_cap_complete":True})
  profile={"package":"edinburgh-granular-v3","profile":"release","opt_level":3,"lto":"thin","codegen_units":1}
  memory={"worker_fixed_heap_bytes":16777216,"worker_producer_arena_bytes":4194304,"helper_rlimit_as_bytes":41943040,"helper_rust_global_alloc_cap_bytes":32505856,"shared_ring_mapping_bytes":1052672,"ring_slots":4096,"ring_record_bytes":176,"trace_protocol_version":1,"producer_wait_ms":100}
  c={"source_manifest_sha256":m.a.SOURCE_SHA,"phase_b_full_artifact_proof":proof,"fresh_freeze":freeze,"source_manifest":source,"staged_elfs":staged,"license":lic,"launcher_source":csource,"packaging_recipe":self.ref(r,"recipe",recipe),"raw_zip_path":"raw","verified_source_identity_sha256":"c"*64,"historical_mac_toolchain_provenance":[],"bootstrap_build_profile":profile,"extension_build_profile":dict(profile,opt_level="z"),"remote_trace_memory_identity":memory}
  cr=self.ref(r,"contract",c);packages=m.pack.package_bytes(bodies);expected=[{"name":n,"bytes":len(data),"sha256":m.pack.sha(data)} for n,data in packages.items()]
  review={"status":"ROOT_APPROVED_HOSTED_NATIVE_BUILD_PREPARATION","scope":"PREPARE_HOSTED_BUILD_NO_DEPLOYMENT","combined_scope_admitted":False,"deployment_allowed":False,"contract_sha256":cr["sha256"],"phase_b_full_artifact_proof_sha256":proof["sha256"],"source_manifest_sha256":m.a.SOURCE_SHA,"production_memory_scope_proven":False,"expected_packages":expected}
  return cr,self.ref(r,"review",review)
 def test_full_isolated_execution_packages_manifest_receipt(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d)/"root";r.mkdir();cr,rr=self.fixture(r);out=Path(d)/"output"
   with patch.object(m.a,"inspect",return_value={"source":{"members":24408}}):result=m.execute(r,cr,rr,out)
   self.assertFalse(result["published_gate"]);self.assertFalse(result["campaign_admission"]);self.assertTrue((out/"evidence/build/manifest.json").is_file())
   manifest=json.loads((out/"evidence/build/manifest.json").read_text());self.assertEqual(manifest["build_mode"],"ADOPTED_VERIFIED_HOSTED_NATIVE_ARTIFACTS");self.assertEqual(manifest["build_toolchain"],{"platform":"linux"});self.assertFalse((r/"evidence/build/manifest.json").exists());self.assertFalse((r/"evidence/gates").exists());self.assertFalse((out/"evidence/gates").exists());self.assertFalse((out/"evidence/qualification/telemetry-allocation-x86.json").exists())
   import sys
   sys.path.insert(0,str(Path(__file__).resolve().parents[4]/"python"))
   from controller import build_artifact_path
   import local_native_qualification_compatibility as compat
   self.assertEqual(build_artifact_path(out,"worker_package_path","worker.zip"),out.resolve()/manifest["worker_package_path"])
   self.assertEqual(build_artifact_path(out,"telemetry_layer_path","telemetry-layer.zip"),out.resolve()/manifest["telemetry_layer_path"])
   native=compat._native_identity(out,manifest,manifest["source_freeze_sha256"])
   self.assertEqual(native["architecture"],"x86_64")
   self.assertEqual(native["build_toolchain"],{"platform":"linux"})
   self.assertEqual(manifest["launcher_source_sha256"],m.a.digest(r/"src/bin/telemetry_limit_launcher.c"))
   self.assertEqual(manifest["launcher_license_sha256"],m.a.digest(r/"src/bin/musl-COPYRIGHT.txt"))

 def test_incomplete_phase_b_refusal(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);cr,rr=self.fixture(r);c=json.loads((r/"contract").read_text());proof=self.ref(r,"partial",{"full_get_verified":False,"phase_b_complete":False});c["phase_b_full_artifact_proof"]=proof
   with self.assertRaisesRegex(m.a.Refused,"PHASE_B_INCOMPLETE"):m.phase_b_authority(r,c,{})
 def test_deployment_or_memory_claim_review_refused(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);cr,rr=self.fixture(r);c=json.loads((r/"contract").read_text());review=json.loads((r/"review").read_text())
   for field,value in (("scope","DEPLOY"),("production_memory_scope_proven",True),("combined_scope_admitted",True),("deployment_allowed",True)):
    bad=dict(review);bad[field]=value
    with self.assertRaisesRegex(m.a.Refused,"ROOT_BUILD_ONLY_REVIEW"):m.phase_b_authority(r,c,bad)
 def test_campaign_output_and_wrong_review_refused(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);cr,rr=self.fixture(r)
   with self.assertRaisesRegex(m.a.Refused,"ISOLATED_OUTPUT_REQUIRED"):m.execute(r,cr,rr,r/"evidence/build/new")
   bad=self.ref(r,"badreview",{"contract_sha256":"0"*64})
   with self.assertRaisesRegex(m.a.Refused,"ROOT_CONTRACT_BINDING"):m.execute(r,cr,bad,r/"new")
class LocalVerificationCandidateTests(unittest.TestCase):
 def test_existing_python_reference_and_source_checks_preserved(self):
  p=Path(__file__).with_name("verify_local_hosted_candidate.py")
  text=p.read_text();compile(text,str(p),"exec")
  for token in ("verified_native_prerequisites(root, contract_ref, review_ref)",
                "subprocess_checked([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-v']",
                "require_compatible(root, auxiliary_schema_path)",
                "TWENTY_INDEPENDENT_REFERENCES_REQUIRED",
                "INVALID_INDEPENDENT_REFERENCE",
                "SOURCE_CHANGED_DURING_LOCAL_VERIFICATION",
                "FRESH_HOSTED_NATIVE_TESTS_ADOPTED_NOT_LOCAL_EXECUTION"):
   self.assertIn(token,text)
 def test_staged_elf_mutation_refused_before_package(self):
  helper=ExecutionTests()
  with tempfile.TemporaryDirectory() as d:
   r=Path(d)/"root";r.mkdir();cr,rr=helper.fixture(r);(r/"bootstrap").write_bytes(b"broken")
   with patch.object(m.a,"inspect",return_value={"source":{"members":24408}}):
    with self.assertRaisesRegex(m.a.Refused,"ELF_IDENTITY"):m.execute(r,cr,rr,Path(d)/"output")
   self.assertFalse((Path(d)/"output").exists())
if __name__=="__main__":unittest.main()
