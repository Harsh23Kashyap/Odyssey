import hashlib,importlib.util,io,json,stat,tarfile,tempfile,unittest,zipfile
from pathlib import Path
from unittest import mock
H=Path(__file__).resolve().parent
S=importlib.util.spec_from_file_location("stage_phase_b_inputs",H/"stage_phase_b_inputs.py")
M=importlib.util.module_from_spec(S);S.loader.exec_module(M)

def ref(rel,data,mode=0o755):
 return {"path":rel,"sha256":hashlib.sha256(data).hexdigest(),"bytes":len(data),"mode":mode}

def elf64_x86():
 b=bytearray(64);b[:4]=bytes([127])+b"ELF";b[4]=2;b[5]=1;b[6]=1;b[18:20]=(62).to_bytes(2,"little")
 return bytes(b)

def native_fixture(root,extra_outer=False):
 helper=elf64_x86()+b"H";launcher=elf64_x86()+b"L"
 rows=[(M.HELPER_MEMBER,helper,0o755),(M.LAUNCHER_MEMBER,launcher,0o755)]
 rows.extend((f"native-output/aux/{i}.bin",bytes([i])*3,0o644) for i in range(10))
 tar_path=root/"nested.tar.gz";ledger=hashlib.sha256();expanded=0
 with tarfile.open(tar_path,"w:gz") as tf:
  for name,data,mode in rows:
   info=tarfile.TarInfo(name);info.size=len(data);info.mode=mode;tf.addfile(info,io.BytesIO(data))
   row={"path":name,"bytes":len(data),"sha256":hashlib.sha256(data).hexdigest(),"mode":mode}
   ledger.update((json.dumps(row,sort_keys=True,separators=(",",":"))+"\n").encode());expanded+=len(data)
 tar_bytes=tar_path.read_bytes();tar_sha=hashlib.sha256(tar_bytes).hexdigest()
 package=json.dumps({"status":"PACKAGED","lambda_invoked":False,"archive":{"sha256":tar_sha,"bytes":len(tar_bytes)}},sort_keys=True).encode()
 contents=[("hosted-native-result-package.json",package,0o644),("input-verification.json",b"receipt",0o644),
  ("hosted-native-result.tar.gz",tar_bytes,0o644),("driver-window.json",b"{}",0o644),
  ("native-disk-preflight.json",b"{}",0o644),("hosted-sdk-headroom.json",b"{}",0o644),
  ("source.tar.gz",b"source",0o644),("source-response.json",b"{}",0o644)]
 if extra_outer:contents.append(("unexpected.bin",b"x",0o644))
 zip_path=root/"native.zip"
 with zipfile.ZipFile(zip_path,"w",compression=zipfile.ZIP_STORED) as z:
  for name,data,mode in contents:
   info=zipfile.ZipInfo(name);info.create_system=3;info.external_attr=(stat.S_IFREG|mode)<<16;z.writestr(info,data)
 with zipfile.ZipFile(zip_path) as z:
  native_entries=[{"path":i.filename,"bytes":i.file_size,"compressed_bytes":i.compress_size,"mode":(i.external_attr>>16)&0xffff,"crc32":format(i.CRC,"08x")} for i in z.infolist() if i.filename!="unexpected.bin"]
 probe_names=("hosted-native-result.tar.gz","hosted-native-result-package.json","input-verification.json","driver-window.json","native-disk-preflight.json","hosted-sdk-headroom.json","source-response.json")
 layout={"scope":"ZIP_CENTRAL_DIRECTORY_ONLY_FULL_ARCHIVES_PREVIOUSLY_HASH_VERIFIED","archives":[
  {"role":"native","key":"test-native-key","entries":native_entries},
  {"role":"probe","key":"test-probe-key","entries":[{"path":n,"bytes":0,"compressed_bytes":0,"mode":stat.S_IFREG|0o644,"crc32":"00000000"} for n in probe_names]}]}
 layout_raw=json.dumps(layout,sort_keys=True).encode();layout_path=root/"layout.json";layout_path.write_bytes(layout_raw)
 return zip_path,layout_path,layout_raw,helper,launcher,tar_sha,len(tar_bytes),len(rows),expanded,ledger.hexdigest()

class LoaderTests(unittest.TestCase):
 def test_native_outer_zip_nested_tar_extracts_only_reviewed_elfs(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);archive,layout,layout_raw,helper,launcher,tar_sha,tar_bytes,count,expanded,ledger=native_fixture(root)
   with mock.patch.multiple(M,NATIVE_ARCHIVE_LAYOUT=layout,NATIVE_ARCHIVE_LAYOUT_SHA=hashlib.sha256(layout_raw).hexdigest(),NATIVE_ZIP_KEY="test-native-key",PROBE_ARCHIVE_KEY="test-probe-key",NATIVE_TAR_SHA=tar_sha,NATIVE_TAR_BYTES=tar_bytes,NATIVE_TAR_FILE_COUNT=count,NATIVE_TAR_EXPANDED_BYTES=expanded,NATIVE_TAR_LEDGER_SHA=ledger):
    with zipfile.ZipFile(archive) as zf:
     got=M.extract_reviewed_native_members(zf,root,ref(M.HELPER_REL,helper),ref(M.LAUNCHER_REL,launcher))
   self.assertEqual(got["regular_members"],12)
   self.assertEqual((root/M.HELPER_REL).read_bytes(),helper)
   self.assertEqual((root/M.LAUNCHER_REL).read_bytes(),launcher)
   self.assertEqual(stat.S_IMODE((root/M.HELPER_REL).stat().st_mode),0o755)
 def test_native_outer_zip_rejects_unpinned_extra_member(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);archive,layout,layout_raw,helper,launcher,tar_sha,tar_bytes,count,expanded,ledger=native_fixture(root,extra_outer=True)
   with mock.patch.multiple(M,NATIVE_ARCHIVE_LAYOUT=layout,NATIVE_ARCHIVE_LAYOUT_SHA=hashlib.sha256(layout_raw).hexdigest(),NATIVE_ZIP_KEY="test-native-key",PROBE_ARCHIVE_KEY="test-probe-key",NATIVE_TAR_SHA=tar_sha,NATIVE_TAR_BYTES=tar_bytes,NATIVE_TAR_FILE_COUNT=count,NATIVE_TAR_EXPANDED_BYTES=expanded,NATIVE_TAR_LEDGER_SHA=ledger):
    with zipfile.ZipFile(archive) as zf:
     with self.assertRaisesRegex(M.Refusal,"ZIP_LAYOUT_ENTRY_COUNT:native"):
      M.extract_reviewed_native_members(zf,root,ref(M.HELPER_REL,helper),ref(M.LAUNCHER_REL,launcher))
   self.assertFalse((root/M.HELPER_REL).exists())
 def test_zip_path_traversal_refuses(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"evil.zip"
   with zipfile.ZipFile(p,"w") as z:z.writestr("../escape",b"x")
   with zipfile.ZipFile(p) as z:
    with self.assertRaisesRegex(M.Refusal,"PATH_COMPONENT"):M.safe_zip_names(z)
 def test_zip_symlink_refuses(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"symlink.zip"
   with zipfile.ZipFile(p,"w") as z:
    info=zipfile.ZipInfo("native-output/link");info.create_system=3;info.external_attr=(stat.S_IFLNK|0o777)<<16;z.writestr(info,b"target")
   with zipfile.ZipFile(p) as z:
    with self.assertRaisesRegex(M.Refusal,"ZIP_NONREGULAR"):M.safe_zip_names(z)
 def test_existing_destination_refuses_without_overwrite(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);p=root/"src";p.write_bytes(b"data");dest=root/"dest";dest.write_bytes(b"keep")
   with p.open("rb") as inp:
    with self.assertRaisesRegex(M.Refusal,"STAGE_DEST_EXISTS"):M._write_stream(inp,dest,hashlib.sha256(b"data").hexdigest(),4,0o644)
   self.assertEqual(dest.read_bytes(),b"keep")
 def test_probe_archive_extracts_only_pinned_elf(self):
  elf=elf64_x86()
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);tar_path=root/"hosted-native-result.tar.gz";archive=root/"probe.zip"
   with tarfile.open(tar_path,"w:gz") as tf:
    info=tarfile.TarInfo(M.PROBE_MEMBER);info.size=len(elf);info.mode=0o755;tf.addfile(info,io.BytesIO(elf))
    extra=tarfile.TarInfo("native-output/log.txt");extra.size=3;extra.mode=0o644;tf.addfile(extra,io.BytesIO(b"log"))
   probe_names=("hosted-native-result.tar.gz","hosted-native-result-package.json","input-verification.json","driver-window.json","native-disk-preflight.json","hosted-sdk-headroom.json","source-response.json")
   payload={"hosted-native-result.tar.gz":tar_path.read_bytes(),"hosted-native-result-package.json":b"{}","input-verification.json":b"receipt","driver-window.json":b"{}","native-disk-preflight.json":b"{}","hosted-sdk-headroom.json":b"{}","source-response.json":b"{}"}
   with zipfile.ZipFile(archive,"w",compression=zipfile.ZIP_STORED) as z:
    for name in probe_names:
     info=zipfile.ZipInfo(name);info.create_system=3;info.external_attr=(stat.S_IFREG|0o644)<<16;z.writestr(info,payload[name])
   with zipfile.ZipFile(archive) as z:
    probe_entries=[{"path":i.filename,"bytes":i.file_size,"compressed_bytes":i.compress_size,"mode":(i.external_attr>>16)&0xffff,"crc32":format(i.CRC,"08x")} for i in z.infolist()]
   native_names=("hosted-native-result-package.json","input-verification.json","hosted-native-result.tar.gz","driver-window.json","native-disk-preflight.json","hosted-sdk-headroom.json","source.tar.gz","source-response.json")
   native_entries=[{"path":name,"bytes":1,"compressed_bytes":1,"mode":stat.S_IFREG|0o644,"crc32":"00000000"} for name in native_names]
   layout={"scope":"ZIP_CENTRAL_DIRECTORY_ONLY_FULL_ARCHIVES_PREVIOUSLY_HASH_VERIFIED","archives":[{"role":"native","key":"test-native-key","entries":native_entries},{"role":"probe","key":"test-probe-key","entries":probe_entries}]}
   layout_raw=json.dumps(layout,sort_keys=True).encode();layout_path=root/"layout.json";layout_path.write_bytes(layout_raw)
   expected=ref(M.PROBE_REL,elf)
   with mock.patch.multiple(M,NATIVE_ARCHIVE_LAYOUT=layout_path,NATIVE_ARCHIVE_LAYOUT_SHA=hashlib.sha256(layout_raw).hexdigest(),NATIVE_ZIP_KEY="test-native-key",PROBE_ARCHIVE_KEY="test-probe-key",PROBE_ARTIFACT_SHA=hashlib.sha256(archive.read_bytes()).hexdigest(),PROBE_ARTIFACT_BYTES=archive.stat().st_size):
    got=M.extract_probe_archive(archive,root,expected)
   self.assertEqual(got,(expected["sha256"],len(elf),0o755))
   self.assertEqual((root/M.PROBE_REL).read_bytes(),elf)
 def test_probe_tar_path_traversal_refuses_before_staging(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);archive=root/"evil.tar.gz"
   with tarfile.open(archive,"w:gz") as tf:
    info=tarfile.TarInfo("../outside");info.size=1;tf.addfile(info,io.BytesIO(b"x"))
   with self.assertRaisesRegex(M.Refusal,"PATH_COMPONENT"):
    M.extract_probe_from_tar(archive,root,ref(M.PROBE_REL,elf64_x86()))
   self.assertFalse((root/M.PROBE_REL).exists())
 def test_overlay_archive_stages_exact_tree_and_original_manifest(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);archive=root/"overlay.tar.gz";payload=b"python-runtime";original=json.dumps({"entries":[{"path":"bin/python3.12","type":"file"}]},sort_keys=True).encode();original=original+b" "*(156215-len(original))
   normalized={"schema":"normalized-python-overlay-files-v1","archive_root_maps_to":"/var/lang","original_manifest_sha256":hashlib.sha256(original).hexdigest(),"original_manifest_bytes":len(original),"regular_file_count":1,"regular_file_bytes":len(payload),"files":[{"type":"file","path":"bin/python3.12","bytes":len(payload),"sha256":hashlib.sha256(payload).hexdigest(),"mode":0o755}],"directories":[{"type":"directory","path":"bin","mode":0o755}]}
   norm_raw=json.dumps(normalized,sort_keys=True).encode();norm_path=root/"normalized.json";norm_path.write_bytes(norm_raw);orig_path=root/"original.json";orig_path.write_bytes(original)
   with tarfile.open(archive,"w:gz") as tf:
    directory=tarfile.TarInfo("bin");directory.type=tarfile.DIRTYPE;directory.mode=0o755;tf.addfile(directory)
    item=tarfile.TarInfo("overlay-files.sha256.json");item.size=len(original);item.mode=0o644;tf.addfile(item,io.BytesIO(original))
    item=tarfile.TarInfo("bin/python3.12");item.size=len(payload);item.mode=0o755;tf.addfile(item,io.BytesIO(payload))
   with mock.patch.multiple(M,OVERLAY_ARCHIVE_SHA=hashlib.sha256(archive.read_bytes()).hexdigest(),OVERLAY_ARCHIVE_BYTES=archive.stat().st_size,OVERLAY_NORMALIZED=norm_path,OVERLAY_NORMALIZED_SHA=hashlib.sha256(norm_raw).hexdigest(),OVERLAY_ORIGINAL=orig_path,OVERLAY_SHA=hashlib.sha256(original).hexdigest(),OVERLAY_FILE_COUNT=1,OVERLAY_ARCHIVE_DIR_COUNT=1,OVERLAY_FULL_GET_BYTES=len(payload),OVERLAY_STAGE_ROOT_REL="stage/python-overlay-root",OVERLAY_MANIFEST_REL="stage/python-overlay-root/overlay-files.sha256.json"):
    result=M.extract_overlay_archive(archive,root)
   self.assertEqual(result["file_count"],1);self.assertEqual(result["directory_count"],1)
   staged=root/"stage/python-overlay-root"
   self.assertEqual((staged/"bin/python3.12").read_bytes(),payload)
   self.assertEqual((staged/"overlay-files.sha256.json").read_bytes(),original)
 def test_loaded_image_identity_requires_exact_id_and_platform(self):
  orchestrator=M.import_file(M.PHASE/"phase_b_orchestrator.py","phase_b_identity_test")
  expected="sha256:5f176494d138ca3d12cede890a65ea8f47fd6fcad536cb27ebb5378a588ac506"
  orchestrator.validate_loaded_image_identity(expected+"|linux|amd64\n",expected)
  for observed in ("sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa|linux|amd64\n",expected+"|linux|arm64\n",expected+"|linux|amd64|extra\n"):
   with self.assertRaisesRegex(orchestrator.Refusal,"PINNED_IMAGE_IDENTITY_MISMATCH"):
    orchestrator.validate_loaded_image_identity(observed,expected)
  with self.assertRaisesRegex(orchestrator.Refusal,"PINNED_IMAGE_INSPECT_OUTPUT"):
   orchestrator.validate_loaded_image_identity("x"*4097,expected)
 def test_loader_driver_path_matches_reviewed_orchestrator_import(self):
  expected=M.BASE/"helper-qualification-v3-runner-v1/phase_b_driver.py"
  orchestrator=(M.PHASE/"phase_b_orchestrator.py").read_text()
  self.assertIn('helper-qualification-v3-runner-v1',orchestrator)
  self.assertEqual(M.DRIVER,expected)
  self.assertTrue(M.DRIVER.is_file())
 def test_root_native_and_probe_receipts_bind_exact_elfs(self):
  M.verify_native_control()
  image_identity=json.loads((H/"image-archive-identity-v2.json").read_text())
  self.assertEqual(image_identity["image_config"],{"bytes":4197,"sha256":"5f176494d138ca3d12cede890a65ea8f47fd6fcad536cb27ebb5378a588ac506","image_id":"sha256:5f176494d138ca3d12cede890a65ea8f47fd6fcad536cb27ebb5378a588ac506","os":"linux","architecture":"amd64","rootfs_layer_count":4})
  self.assertEqual(image_identity["failed_run_docker_load"]["reported_image_id"],image_identity["image_config"]["image_id"])
  self.assertEqual(M.NATIVE_MANIFEST_SHA,"654a841d3de2062d03e9c51e80e2f05e2d6ee611d36bbdd3dd4fe6808603a8d8")
  self.assertEqual(M.HELPER_REL.rsplit("/",1)[-1],"telemetry-extension")
  self.assertEqual(M.LAUNCHER_REL.rsplit("/",1)[-1],"telemetry-limit-launcher")
  self.assertEqual((M.PROBE_SHA,M.PROBE_BYTES,M.PROBE_ARTIFACT_ID),("c40750c7df38ba754c546adc193fc9765d06abc211ae72ae2a8c45d6f63bb2cc",11416840,13424251208))
  self.assertEqual((M.OVERLAY_SHA,M.OVERLAY_MANIFEST_REL.rsplit("/",1)[-1]),("44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04","overlay-files.sha256.json"))
 def test_frozen_source_snapshot_is_copied_and_verified_without_touching_source(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);result=M.stage_frozen_source(root);self.assertEqual(result["count"],26)
   for row in result["files"]:
    path=root/row["path"];self.assertTrue(path.is_file());self.assertEqual(M.digest_file(path),(row["sha256"],row["bytes"],row["mode"]))
 def test_overlay_raw_manifest_stays_original_599_file_inventory(self):
  doc,_=M.read_json(M.BASE/"phase-b-runtime-overlay-v1/overlay-files.original.json",M.OVERLAY_SHA,4*1024*1024)
  files=[r for r in doc["entries"] if r["type"]=="file"];dirs=[r for r in doc["entries"] if r["type"]=="directory"]
  self.assertEqual((len(files),len(dirs),sum(r["bytes"] for r in files)),(599,37,61195800))
 def test_workflow_is_scoped_to_reviewed_branch_and_candidate_path(self):
  y=(H/"workflow-candidate.yml").read_text()
  self.assertIn("workflow_dispatch:",y)
  self.assertIn("branches:\n      - codex/lambda-granular-v3-r10",y)
  self.assertIn(".github/workflows/edinburgh-granular-v3-phase-b.yml",y)
  self.assertIn("working-directory: Level2/research/experiments/lambda/granular-v3/capture-v10",y)
  self.assertIn("if: github.ref == 'refs/heads/codex/lambda-granular-v3-r10'",y)
  self.assertNotIn("platform-group-allocation-v1/al2023-analysis/images/python312-overlay-run001",y)
  self.assertNotIn("download-artifact",y)
  for name in ("PHASE_B_NATIVE_ZIP_READ_URL","PHASE_B_IMAGE_READ_URL","PHASE_B_PROBE_ARCHIVE_READ_URL","PHASE_B_OVERLAY_ARCHIVE_READ_URL","PHASE_B_INPUT_REVIEW_SHA256","PHASE_B_EXECUTION_REVIEW_SHA256"):
   self.assertIn(name,y)
  self.assertNotIn("inputs.input_review_sha256",y);self.assertNotIn("inputs.execution_review_sha256",y)
  for size in ("111820620","120753664","7831008","22739791"):self.assertIn("--max-filesize "+size,y)
  for arg in ("--native-zip","--image-archive","--probe-archive","--overlay-archive"):self.assertIn(arg,y)
  self.assertIn("--candidate evidence/qualification/bounded-async-chunk-commit-v1/helper-qualification-v3-current-inputs-v1/candidate.json",y)
  self.assertIn("--preflight-only",y);self.assertIn("RUN_PARENT",y);self.assertIn('mkdir -m 0770 "$RUN_PARENT"',y)
  self.assertLess(y.index("--preflight-only"),y.index('mkdir -m 0770 "$RUN_PARENT"'))
  self.assertLess(y.index('mkdir -m 0770 "$RUN_PARENT"'),y.index("sudo -n env PYTHONDONTWRITEBYTECODE=1 PYTHONOPTIMIZE=0 python3 -B evidence/qualification/bounded-async-chunk-commit-v1/helper-qualification-v3-current-inputs-v1/phase_b_orchestrator.py"))
  self.assertIn('--output-dir "$RUN_PARENT/orchestrator-output"',y)
  self.assertIn("sudo -n",y);self.assertIn("sha256sum -c -",y)
  self.assertNotIn("docker build",y.lower());self.assertNotIn("aws lambda",y.lower())
  o=(M.PHASE/"phase_b_orchestrator.py").read_text()
  for cap in ("--pull=never","--network=none","--memory=192m","--cpus=2","--pids-limit=96","size=96m"):self.assertIn(cap,o)
 def test_plan_pins_probe_and_overlay_archive_without_execution(self):
  d=json.loads((H/"staging-plan-v2.json").read_text())
  self.assertFalse(d["execution_allowed"]);self.assertFalse(d["execution_performed"]);self.assertFalse(d["lambda_invoked"])
  self.assertEqual(d["probe_archive"]["archive_sha256"],M.PROBE_ARTIFACT_SHA)
  self.assertEqual(d["overlay_archive"]["original_raw_manifest_sha256"],M.OVERLAY_SHA)
  self.assertEqual(d["overlay_archive"]["archive_sha256"],M.OVERLAY_ARCHIVE_SHA)
  self.assertEqual(d["overlay_archive"]["archive_directories"],40)
if __name__=="__main__":unittest.main()
