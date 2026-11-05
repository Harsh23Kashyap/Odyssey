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

class LoaderTests(unittest.TestCase):
 def test_safe_zip_extracts_only_reviewed_helper_and_launcher(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);zfpath=root/"native.zip";helper=b"helper";launcher=b"launcher"
   with zipfile.ZipFile(zfpath,"w") as z:
    for name,data in [(M.HELPER_MEMBER,helper),(M.LAUNCHER_MEMBER,launcher)]:
     info=zipfile.ZipInfo(name);info.create_system=3;info.external_attr=(stat.S_IFREG|0o755)<<16;z.writestr(info,data)
    for i in range(10):
     info=zipfile.ZipInfo(f"native-output/logs/{i}.txt");info.create_system=3;info.external_attr=(stat.S_IFREG|0o644)<<16;z.writestr(info,b"log")
   hr=ref(M.HELPER_REL,helper);lr=ref(M.LAUNCHER_REL,launcher)
   with zipfile.ZipFile(zfpath,"r") as zf:M.extract_reviewed_native_members(zf,root,hr,lr)
   self.assertEqual((root/M.HELPER_REL).read_bytes(),helper)
   self.assertEqual((root/M.LAUNCHER_REL).read_bytes(),launcher)
   self.assertEqual(stat.S_IMODE((root/M.HELPER_REL).stat().st_mode),0o755)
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
   with zipfile.ZipFile(archive,"w") as z:
    info=zipfile.ZipInfo("hosted-native-result.tar.gz");info.create_system=3;info.external_attr=(stat.S_IFREG|0o644)<<16;z.writestr(info,tar_path.read_bytes())
   expected=ref(M.PROBE_REL,elf)
   with mock.patch.object(M,"PROBE_ARTIFACT_SHA",hashlib.sha256(archive.read_bytes()).hexdigest()),mock.patch.object(M,"PROBE_ARTIFACT_BYTES",archive.stat().st_size):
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
 def test_loader_driver_path_matches_reviewed_orchestrator_import(self):
  expected=M.BASE/"helper-qualification-v3-runner-v1/phase_b_driver.py"
  orchestrator=(M.PHASE/"phase_b_orchestrator.py").read_text()
  self.assertIn('helper-qualification-v3-runner-v1',orchestrator)
  self.assertEqual(M.DRIVER,expected)
  self.assertTrue(M.DRIVER.is_file())
 def test_root_native_and_probe_receipts_bind_exact_elfs(self):
  M.verify_native_control()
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
