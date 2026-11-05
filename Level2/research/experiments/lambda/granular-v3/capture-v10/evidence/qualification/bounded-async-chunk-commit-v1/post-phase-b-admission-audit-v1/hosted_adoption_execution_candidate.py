"""Candidate execution into a fresh isolated output; never publishes campaign gates."""
import hashlib,json,importlib.util,stat,shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent
def load(name):
 s=importlib.util.spec_from_file_location(name,HERE/(name+".py"));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
a=load("hosted_native_adoption_candidate")
pack=load("hosted_packaging_candidate")
def phase_b_authority(root,contract,review):
 proof=a.pinned(root,contract["phase_b_full_artifact_proof"])
 a.need(proof.get("full_get_verified") is True and proof.get("phase_b_complete") is True,"PHASE_B_INCOMPLETE")
 a.need(proof.get("source_manifest_sha256")==a.SOURCE_SHA,"PHASE_B_SOURCE")
 a.need(proof.get("helper_sha256")==contract["staged_elfs"]["telemetry-extension"]["sha256"],"PHASE_B_HELPER")
 a.need(review.get("status")=="ROOT_APPROVED_HOSTED_NATIVE_BUILD_PREPARATION"
        and review.get("scope")=="PREPARE_HOSTED_BUILD_NO_DEPLOYMENT"
        and review.get("phase_b_full_artifact_proof_sha256")==contract["phase_b_full_artifact_proof"]["sha256"]
        and review.get("source_manifest_sha256")==a.SOURCE_SHA
        and review.get("production_memory_scope_proven") is False
        and review.get("combined_scope_admitted") is False
        and review.get("deployment_allowed") is False,"ROOT_BUILD_ONLY_REVIEW")
 a.need(proof.get("helper_rlimit_as_bytes")==40*1024**2 and proof.get("healthy_rounds")==2
        and proof.get("healthy_events_each")==50000 and proof.get("trace_cap_complete") is True,"PHASE_B_COVERAGE")
 return proof
def execute(root,contract_ref,review_ref,output):
 root=Path(root).resolve();output=Path(output).resolve()
 # This candidate produces only isolated reviewable outputs. Publication remains
 # a separate operation; never accept campaign build or gate destinations.
 a.need(not output.exists() and not output.is_relative_to(root/"evidence") and output!=root,"ISOLATED_OUTPUT_REQUIRED")
 contract=a.pinned(root,contract_ref);review=a.pinned(root,review_ref)
 a.need(review.get("contract_sha256")==contract_ref["sha256"],"ROOT_CONTRACT_BINDING")
 a.need(contract.get("source_manifest_sha256")==a.SOURCE_SHA,"CONTRACT_SOURCE")
 report=a.inspect(root)
 a.need(report.get("source",{}).get("members")==24408,"SOURCE_PARITY_REQUIRED")
 phase_b_authority(root,contract,review)
 freeze=a.pinned(root,contract["fresh_freeze"])
 a.need(freeze.get("status") in ("ACTUAL_SOURCE_BYTES_FROZEN","FROZEN"),"FRESH_FREEZE_STATUS")
 # Every native managed member must remain bound into actual global freeze.
 source=a.pinned(root,contract["source_manifest"])
 frozen={r["path"]:r for r in freeze["artifacts"]}
 for row in source["members"]:
  f=frozen.get(row["path"],{})
  a.need((f.get("sha256"),f.get("bytes"))==(row["sha256"],row["bytes"]),"FREEZE_SOURCE_PARITY")
 pins=a.json_read(a.regular(root,a.BASE+"adoption-pins-v1.json"))
 expected={x["role"]:x for x in pins["native_artifacts"]}
 a.need(set(contract["staged_elfs"])==set(expected),"THREE_ELFS_REQUIRED")
 staged={}
 for role,row in contract["staged_elfs"].items():
  e=expected[role];a.need((row["sha256"],row["bytes"])==(e["sha256"],e["bytes"]),"ELF_TERMINAL_BINDING")
  a.elf(root,row,role);staged[role]=a.regular(root,row["path"])
 staged["license"]=a.regular(root,contract["license"]["path"])
 recipe=a.pinned(root,contract["packaging_recipe"])
 a.need(recipe["source_manifest_sha256"]==a.SOURCE_SHA,"PACKAGING_SOURCE")
 metadata=a.pinned(root,pins["references"]["build_metadata"])
 archive=None if contract.get("adoption_mode")=="hosted-prepackaged" else a.regular(root,contract["raw_zip_path"])
 # packager checks all actual ELF sizes/hashes/modes, license and outerZIP hash.
 freeze_sha=contract["fresh_freeze"]["sha256"]
 artifact_rel=Path("evidence/build/artifacts")/freeze_sha
 artifact_dir=output/artifact_rel
 artifact_dir.parent.mkdir(parents=True)
 if contract.get("adoption_mode")=="hosted-prepackaged":
  result=verify_hosted_packages(root,contract,review,staged,recipe,artifact_dir)
 else:
  a.need(contract.get("adoption_mode") in (None,"raw-native-archive"),"ADOPTION_MODE")
  result=pack.prepare_packages(staged,recipe,archive,metadata,artifact_dir)
 native_paths={"bootstrap":artifact_dir/"lambda/bootstrap/bootstrap",
               "telemetry-extension":artifact_dir/"lambda/telemetry-extension/bootstrap",
               "static-telemetry-launcher":artifact_dir/"telemetry-limit-launcher"}
 for role,destination in native_paths.items():
  destination.parent.mkdir(parents=True,exist_ok=True)
  with staged[role].open("rb") as src,destination.open("xb") as dst:
   shutil.copyfileobj(src,dst,1024**2)
  destination.chmod(0o755)
  a.need(a.digest(destination)==contract["staged_elfs"][role]["sha256"],"COPIED_ELF_IDENTITY")
 launcher_source=a.regular(root,contract["launcher_source"]["path"])
 a.need(a.digest(launcher_source)==contract["launcher_source"]["sha256"]
        and launcher_source.stat().st_size==contract["launcher_source"]["bytes"],"LAUNCHER_SOURCE_IDENTITY")
 a.need(contract["launcher_source"]["path"]=="src/bin/telemetry_limit_launcher.c"
        and contract["license"]["path"]=="src/bin/musl-COPYRIGHT.txt","LAUNCHER_SOURCE_PATH")
 for row in (contract["launcher_source"],contract["license"]):
  f=frozen.get(row["path"],{})
  a.need((f.get("sha256"),f.get("bytes"))==(row["sha256"],row["bytes"]),"FROZEN_LAUNCHER_SOURCE_LICENSE")

 a.need(result["packages"]==review["expected_packages"],"ROOT_PACKAGE_BINDING")
 terminal=a.pinned(root,pins["references"]["build_terminal"])
 tools=a.pinned(root,pins["references"]["toolchain_manifest"])
 cmds={x["name"]:x["argv"] for x in terminal["commands"]}
 byrole=contract["staged_elfs"]
 worker=next(x for x in result["packages"] if x["name"]=="worker.zip");layer=next(x for x in result["packages"] if x["name"]=="telemetry-layer.zip")
 manifest={"schema_version":5,"architecture":"x86_64","build_mode":"ADOPTED_VERIFIED_HOSTED_NATIVE_ARTIFACTS",
 "source_freeze_sha256":contract["fresh_freeze"]["sha256"],"verified_source_identity_sha256":contract["verified_source_identity_sha256"],
 "package_sha256":worker["sha256"],"telemetry_layer_sha256":layer["sha256"],
 "bootstrap_sha256":byrole["bootstrap"]["sha256"],"extension_sha256":byrole["telemetry-extension"]["sha256"],
 "launcher_sha256":byrole["static-telemetry-launcher"]["sha256"],
 "worker_package_path":(artifact_rel/"worker.zip").as_posix(),"telemetry_layer_path":(artifact_rel/"telemetry-layer.zip").as_posix(),
 "lambda_dir":(artifact_rel/"lambda").as_posix(),
 "launcher_source_sha256":contract["launcher_source"]["sha256"],"launcher_license_sha256":contract["license"]["sha256"],

 "command":cmds["bootstrap"],"extension_command":cmds["telemetry-extension"],"launcher_command":cmds["static-telemetry-launcher"],
 "build_toolchain":tools,"hosted_toolchain_manifest_ref":pins["references"]["toolchain_manifest"],
 "historical_mac_toolchain_provenance":contract["historical_mac_toolchain_provenance"],
 "bootstrap_build_profile":contract["bootstrap_build_profile"],"extension_build_profile":contract["extension_build_profile"],
 "extension_profile_override":'profile.release.package."edinburgh-granular-v3".opt-level="z"',
 "extension_payload_install_path":"/opt/granular-telemetry/telemetry-extension","extension_install_path":"/opt/extensions/granular-telemetry",
 "launcher_rlimit_as_bytes":40*1024**2,"remote_trace_memory_identity":contract["remote_trace_memory_identity"],
 "platform_capture_mode":"telemetry_api","extension_deployment_status":"PENDING_DEPLOYMENT",
 "reuse_identical_worker_requested":False,"reuse_reason":None,"pending_approval_references":[],
 "hosted_prepackaged_provenance":result.get("hosted_prepackaged_provenance"),
 "hosted_adoption_contract":contract_ref,"hosted_adoption_review":review_ref,"campaign_admission":False}
 # Profiles and memory identity are immutable reviewed facts, not arbitrary input.
 a.need(manifest["bootstrap_build_profile"]=={"package":"edinburgh-granular-v3","profile":"release","opt_level":3,"lto":"thin","codegen_units":1}
        and manifest["extension_build_profile"]=={"package":"edinburgh-granular-v3","profile":"release","opt_level":"z","lto":"thin","codegen_units":1},"PROFILE_BINDING")
 a.need(manifest["remote_trace_memory_identity"]=={"worker_fixed_heap_bytes":16777216,"worker_producer_arena_bytes":4194304,"helper_rlimit_as_bytes":41943040,"helper_rust_global_alloc_cap_bytes":32505856,"shared_ring_mapping_bytes":1052672,"ring_slots":4096,"ring_record_bytes":176,"trace_protocol_version":1,"producer_wait_ms":100},"MEMORY_BINDING")
 mpath=output/"evidence/build/manifest.json";mpath.write_text(json.dumps(manifest,indent=2,sort_keys=True)+"\n")
 receipt={"status":"ISOLATED_HOSTED_BUILD_ADOPTION_CANDIDATE","manifest_sha256":a.digest(mpath),
 "contract_sha256":contract_ref["sha256"],"root_review_sha256":review_ref["sha256"],
 "phase_b_full_artifact_proof_sha256":contract["phase_b_full_artifact_proof"]["sha256"],
 "source_freeze_sha256":contract["fresh_freeze"]["sha256"],"campaign_admission":False,"published_gate":False}
 (output/"candidate-build-receipt.json").write_text(json.dumps(receipt,indent=2,sort_keys=True)+"\n")
 return receipt

def verified_native_prerequisites(root,contract_ref,review_ref):
 root=Path(root).resolve();contract=a.pinned(root,contract_ref);review=a.pinned(root,review_ref)
 a.need(review.get("contract_sha256")==contract_ref["sha256"],"ROOT_CONTRACT_BINDING")
 report=a.inspect(root)
 phase_b_authority(root,contract,review)
 pins=a.json_read(a.regular(root,a.BASE+"adoption-pins-v1.json"))
 expected={x["role"]:x for x in pins["native_artifacts"]}
 a.need(set(contract["staged_elfs"])==set(expected),"THREE_ELFS_REQUIRED")
 for role,row in contract["staged_elfs"].items():
  e=expected[role]
  a.need((row["sha256"],row["bytes"])==(e["sha256"],e["bytes"]),"ELF_TERMINAL_BINDING")
  a.elf(root,row,role)
 return {"status":"REVIEWED_HOSTED_NATIVE_PREREQUISITES_VERIFIED_NOT_ADMISSION",
         "artifact_paths":[contract_ref["path"],review_ref["path"],contract["phase_b_full_artifact_proof"]["path"]],
         "contract_sha256":contract_ref["sha256"],"review_sha256":review_ref["sha256"],
         "source_manifest_sha256":a.SOURCE_SHA,"inspection":report,"campaign_admission":False}

def verify_hosted_packages(root,contract,review,staged,recipe,artifact_dir):
 import zipfile
 hosted=contract["hosted_prepackaged"]
 proof=a.pinned(root,hosted["outer_artifact_full_get_proof"])
 env=a.pinned(root,hosted["environment"])
 receipt=a.pinned(root,hosted["packaging_receipt"])
 packaging_review=a.pinned(root,hosted["packaging_root_review"])
 a.need(review.get("hosted_packaging_proof_sha256")==hosted["outer_artifact_full_get_proof"]["sha256"],"HOSTED_PACKAGING_ROOT_BINDING")
 a.need(proof.get("run_id")==42070439729 and proof.get("head_sha")=="9aea357ce5c0067afe5a00aacfb66a1ccdcabd0c"
        and proof.get("artifact_id")==13435447109 and proof.get("artifact_bytes")==35681860
        and proof.get("artifact_sha256")=="9541a66c4544baf483ab425689e56c96723953ef8673e84b60a1d6a107b65821"
        and proof.get("status")=="PRESERVED_FULL_GET_VERIFIED"
        and proof.get("get",{}).get("sha256")==proof["artifact_sha256"]
        and proof.get("get",{}).get("bytes")==proof["artifact_bytes"],"HOSTED_PACKAGING_FULL_ARTIFACT_PROOF")
 a.need(packaging_review.get("status")=="ROOT_APPROVED_HOSTED_NATIVE_PACKAGING"
        and packaging_review.get("execution_authorized") is True,"HOSTED_PACKAGING_REVIEW")
 scripts=[x for x in packaging_review.get("files",[]) if x["path"].endswith("/hosted_packaging_job.py")]
 a.need(len(scripts)==1 and scripts[0]["sha256"]=="c67f9c3f49431573c095d5076be1f1f5c4a130d3ff2a5d20f14397626b3ff561","HOSTED_PACKAGING_SCRIPT")
 a.need(env.get("head_sha")==proof["head_sha"]
        and env.get("root_review_sha256")==hosted["packaging_root_review"]["sha256"]
        and env.get("source_manifest_sha256")==a.SOURCE_SHA
        and env.get("raw_zip_sha256")==recipe["raw_archive"]["sha256"]
        and env.get("nested_archive")==recipe["nested_archive"]
        and env.get("ordered_member_ledger_sha256")==recipe["ordered_member_ledger_sha256"]
        and all(isinstance(env.get(k),str) and env[k] for k in ("python","zlib_compile_version","zlib_runtime_version","ImageOS","ImageVersion")),"HOSTED_PACKAGING_ENVIRONMENT")
 a.need(receipt.get("status")=="PACKAGED_NOT_FROZEN_NOT_ADMITTED"
        and receipt.get("source_manifest_sha256")==a.SOURCE_SHA
        and receipt.get("raw_archive")==recipe["raw_archive"]
        and receipt.get("nested_archive")==recipe["nested_archive"]
        and receipt.get("ordered_member_ledger_sha256")==recipe["ordered_member_ledger_sha256"],"HOSTED_PACKAGING_RECEIPT")
 a.need(set(hosted["packages"])==set(pack.MEMBERS),"HOSTED_PACKAGE_SET")
 expectedrows={x["name"]:x for x in receipt["packages"]}
 a.need(len(expectedrows)==2,"HOSTED_PACKAGE_RECEIPT_ROWS")
 # All checks and streaming reads complete before any output creation.
 checked=[]
 for name,entries in pack.MEMBERS.items():
  ref=hosted["packages"][name];p=a.regular(root,ref["path"])
  a.need(p.stat().st_size==ref["bytes"] and a.digest(p)==ref["sha256"]
         and expectedrows[name]=={"name":name,"bytes":ref["bytes"],"sha256":ref["sha256"]},"HOSTED_PACKAGE_SHA")
  with zipfile.ZipFile(p) as z:
   a.need(z.namelist()==[x[0] for x in entries],"HOSTED_ZIP_MEMBERS")
   for member,role,mode in entries:
    info=z.getinfo(member)
    a.need(info.date_time==pack.STAMP and info.external_attr>>16==mode and info.compress_type==zipfile.ZIP_DEFLATED
           and info.flag_bits&1==0,"HOSTED_ZIP_MODE_TIMESTAMP")
    expected=recipe["staged_identities"][role];h=hashlib.sha256();count=0
    a.need(info.file_size==expected["bytes"],"HOSTED_ZIP_ELF_SIZE")
    with z.open(info) as f:
     for data in iter(lambda:f.read(1024**2),b""):
      count+=len(data);a.need(count<=expected["bytes"],"HOSTED_ZIP_EXPANSION");h.update(data)
    a.need(count==expected["bytes"] and h.hexdigest()==expected["sha256"],"HOSTED_ZIP_ELF_LICENSE_SHA")
    a.need(a.digest(staged[role])==expected["sha256"] and staged[role].stat().st_size==expected["bytes"],"HOSTED_STAGED_ELF_LICENSE")
  checked.append((name,p))
 artifact_dir.mkdir()
 for name,p in checked:
  with p.open("rb") as src,(artifact_dir/name).open("xb") as dst:shutil.copyfileobj(src,dst,1024**2)
  a.need(a.digest(artifact_dir/name)==hosted["packages"][name]["sha256"],"HOSTED_PACKAGE_COPY")
 result=dict(receipt)
 result["hosted_prepackaged_provenance"]={"outer_artifact_full_get_proof":hosted["outer_artifact_full_get_proof"],
   "packaging_root_review":hosted["packaging_root_review"],"environment":hosted["environment"],"packages_recompressed_locally":False}
 return result

def publish_build_opt_in(root,directory,contract_ref,review_ref):
 """Explicit candidate publisher; not invoked by import or inspection."""
 import tempfile
 import campaign as campaign
 root=Path(root).resolve();directory=Path(directory)
 verified=campaign.require_verified_sources(root)
 contract=a.pinned(root,contract_ref)
 freeze=campaign.freeze_sources(root,allow_pending_approvals=True)
 a.need(a.digest(freeze)==contract["fresh_freeze"]["sha256"],"FRESH_FREEZE_CONTRACT_BINDING")
 with tempfile.TemporaryDirectory(prefix="native54-adoption-") as work:
  output=Path(work)/"candidate"
  result=execute(root,contract_ref,review_ref,output)
  manifest_path=output/"evidence/build/manifest.json";manifest=json.loads(manifest_path.read_text())
  a.need(campaign.source_identity(root,allow_pending_approvals=True)==verified,"SOURCE_CHANGED_DURING_ADOPTION")
  artifact_rel=Path("evidence/build/artifacts")/a.digest(freeze)
  staged=output/artifact_rel
  # Atomic immutable creation, never overwrite existing differing artifacts.
  destinations=[]
  for source in sorted(staged.rglob("*")):
   if not source.is_file():continue
   rel=artifact_rel/source.relative_to(staged);dest=root/rel
   a.need(not dest.is_symlink(),"PUBLICATION_SYMLINK")
   if dest.exists():a.need(dest.is_file() and a.digest(dest)==a.digest(source),"PUBLICATION_EXISTING_MISMATCH")
   else:
    dest.parent.mkdir(parents=True,exist_ok=True)
    campaign.atomic_create(dest,source.read_bytes())
    dest.chmod(source.stat().st_mode&0o777)
   destinations.append(dest)
  manifest["verified_source_identity_sha256"]=hashlib.sha256(campaign.json_bytes(verified)).hexdigest()
  manifest["pending_approval_references"]=json.loads(freeze.read_text()).get("pending_approval_references",[])
  a.need(campaign.source_identity(root,allow_pending_approvals=True)==verified,"SOURCE_CHANGED_DURING_PUBLICATION")
  target=root/"evidence/build/manifest.json"
  campaign.supersede_json(target,manifest,root/"evidence/build/history")
  proof=directory/"hosted-build-adoption.json"
  campaign.atomic_create_json(proof,result)
  return {"status":"ADOPTED_HOSTED_BUILD_NOT_MEMORY_QUALIFIED_NOT_DEPLOYED",
          "campaign_admission":False,"deployment_allowed":False,
          "artifact_paths":[target,freeze,proof,*destinations]}
