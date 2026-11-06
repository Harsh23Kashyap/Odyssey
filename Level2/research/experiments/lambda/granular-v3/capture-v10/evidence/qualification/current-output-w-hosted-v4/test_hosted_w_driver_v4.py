import hashlib,importlib.util,io,json,os,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).parent;ROOT=HERE.parents[2]
s=importlib.util.spec_from_file_location('w_driver',HERE/'hosted_w_driver_v4.py');w=importlib.util.module_from_spec(s);s.loader.exec_module(w)
class Test(unittest.TestCase):
 def test_process_exit_after_deadline_is_refused(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td).resolve();process=type('Exited',(),{'poll':lambda self:0,'returncode':0})()
   with patch.object(w.subprocess,'Popen',return_value=process),patch.object(w.time,'monotonic',side_effect=[0,0,11]):
    with self.assertRaisesRegex(w.Refused,'EXCEEDED_BOUND_AFTER_EXIT'):w.checked(['synthetic'],root,root/'logs','late',10,30)
 def test_canonical_json_has_real_newline(self):self.assertEqual(json.loads(w.enc({'x':1})),{'x':1});self.assertTrue(w.enc({}).endswith(b'\n'))
 def test_paths_refuse_traversal_symlink_and_reserve(self):
  with tempfile.TemporaryDirectory()as td:
   r=Path(td);(r/'a').write_text('x');(r/'link').symlink_to(r/'a')
   for rel in ('../a','link','reserve/a'):
    with self.assertRaises(w.Refused):w.safe(r,rel)
 def test_zip_stream_checks_exact_bytes_and_refuses_wrong_hash(self):
  with tempfile.TemporaryDirectory()as td:
   r=Path(td);p=r/'a.zip'
   with zipfile.ZipFile(p,'w')as z:z.writestr('item',b'payload')
   with zipfile.ZipFile(p)as z:w.zip_member(z,'item',r/'out',hashlib.sha256(b'payload').hexdigest(),7)
   self.assertEqual((r/'out').read_bytes(),b'payload')
   with zipfile.ZipFile(p)as z:
    with self.assertRaises(w.Refused):w.zip_member(z,'item',r/'bad','0'*64,7)
   with zipfile.ZipFile(p)as z:
    with self.assertRaises(w.Refused):w.zip_member(z,'item',r/'oversize','0'*64,6)
 def test_private_gh_inner_hash_no_network(self):
  with tempfile.TemporaryDirectory()as td:
   r=Path(td);(r/'g').mkdir();(r/'g/item').write_bytes(b'exact');o={'filename':'item','bytes':5,'sha256':hashlib.sha256(b'exact').hexdigest(),'github_artifact':{'directory':'g','member':'item'}}
   with patch.dict(os.environ,OUTPUT_W_GITHUB_INPUTS=str(r)),patch.object(w.subprocess,'run',side_effect=AssertionError('NETWORK_FORBIDDEN')):w.download(o,r/'copy',1)
   o['sha256']='0'*64
   with patch.dict(os.environ,OUTPUT_W_GITHUB_INPUTS=str(r)):
    with self.assertRaises(w.Refused):w.download(o,r/'bad',1)
 def test_exact_contract_six_secrets_two_fixed_private_artifacts(self):
  c=json.loads((HERE/'inputs-v4.json').read_bytes());self.assertEqual(c['objects']['toolchain']['github_artifact']['run_id'],41995213269);self.assertEqual(c['objects']['native_package']['github_artifact']['run_id'],42070439729);self.assertEqual(len(c['required_secret_names']),6);self.assertEqual(len(c['fixture_source_refs']),47);self.assertEqual(c['layer_sha256'],w.LAYER);self.assertEqual(c['overlay_sha256'],w.OVERLAY)
 def test_derive_fixture_pins_new_elf_current_helper_and_all_11_cases(self):
  c=json.loads((HERE/'inputs-v4.json').read_bytes())
  with tempfile.TemporaryDirectory()as td:
   r=Path(td);(r/'results').mkdir();(r/'tools').mkdir();src=r/'source';(src/'python').mkdir(parents=True);(src/'python/exporter_memory_fixture.py').write_bytes((ROOT/c['fixture_source_body_refs']['python/exporter_memory_fixture.py']['path']).read_bytes());(r/'results/build-manifest.json').write_text('{}');w.prepare_fixture(ROOT,r,c,src,'a'*64,'b'*64,'c'*64);plan=json.loads((r/'tools/fixture-plan.json').read_bytes());text=(r/'tools/fixture_runner.py').read_text();compile(text,'derived','exec');self.assertEqual(len(plan['cases']),6);self.assertEqual(len(plan['negative_cases']),5);self.assertEqual(plan['canonical_helper_binary_sha256'],w.HELPER);self.assertEqual(plan['canonical_telemetry_layer_sha256'],w.LAYER);self.assertEqual(plan['al2023_loaded_image_id'],c['image_id']);self.assertIn(w.LAUNCHER,text);self.assertNotIn('197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219',text);self.assertIn('NOT_EXERCISED_EXACT_ELF_EMBEDDED_CATALOG_REQUIRES_FROZEN_SHA',text)
 def test_workflow_fixed_branch_bounded_jobs_retains_failures(self):
  text=(HERE/'output-w-native-candidate-v4.yml').read_text();self.assertIn('timeout-minutes: 120',text);self.assertIn('timeout-minutes: 30',text);self.assertEqual(text.count('if: always()'),2);self.assertIn('needs: build',text);self.assertEqual(text.count("github.ref == 'refs/heads/codex/lambda-granular-v3-r10'"),2);self.assertNotIn('aws-actions',text);self.assertNotIn('qemu',text);self.assertIn('contents: read',text);self.assertIn('actions: read',text)

class HandoffTest(unittest.TestCase):
 def setup_build(self,root):
  for d in ('source/config','source/python','tools','binaries','results'):(root/d).mkdir(parents=True,exist_ok=True)
  for rel,data in {'source/SOURCE-CANDIDATE-MANIFEST.json':b'{}','source/config/test.json':b'{}','source/python/a.py':b'pass','tools/test.py':b'pass','binaries/bootstrap':b'worker','binaries/telemetry-extension':b'helper','binaries/telemetry-limit-launcher':b'launcher','results/build-manifest.json':b'{}','results/worker.zip':b'workerzip','results/telemetry-layer.zip':b'layer','results/fixture-derivation.json':b'{}','image.tar':b'image','overlay.tar.gz':b'overlay'}.items():(root/rel).write_bytes(data)
  return {'fixture_source_refs':[{'path':'python/a.py'}],'objects':{'image':{'filename':'image.tar'},'python_overlay':{'filename':'overlay.tar.gz'}},'_contract_sha256':'contract','_review_sha256':'review'}
 def env(self):return {'GITHUB_RUN_ID':'synthetic1','GITHUB_RUN_ATTEMPT':'1','GITHUB_SHA':'synthetichead'}
 def test_exact_handoff_roundtrip_and_wrong_run_refusal(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td).resolve();build=root/'build';build.mkdir();c=self.setup_build(build)
   with patch.dict(os.environ,self.env()),patch.object(w,'HELPER',hashlib.sha256(b'helper').hexdigest()),patch.object(w,'LAUNCHER',hashlib.sha256(b'launcher').hexdigest()),patch.object(w,'LAYER',hashlib.sha256(b'layer').hexdigest()):
    w.export_handoff(ROOT,build,c,build/'source');dest=root/'restored';dest.mkdir();w.restore_handoff(dest,build/'results',c);self.assertEqual((dest/'binaries/bootstrap').read_bytes(),b'worker');self.assertEqual((dest/'image.tar').read_bytes(),b'image')
    with patch.dict(os.environ,GITHUB_SHA='foreignhead'):
     fresh=root/'wrong';fresh.mkdir()
     with self.assertRaisesRegex(w.Refused,'SAME_RUN'):w.restore_handoff(fresh,build/'results',c)
     self.assertEqual(list(fresh.iterdir()),[])
 def test_archive_tamper_refused_before_extraction(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td).resolve();build=root/'build';build.mkdir();c=self.setup_build(build)
   with patch.dict(os.environ,self.env()):w.export_handoff(ROOT,build,c,build/'source')
   archive=build/'results/build-fixture-handoff.tar.gz';raw=bytearray(archive.read_bytes());raw[20]^=1;archive.write_bytes(raw);dest=root/'bad';dest.mkdir()
   with self.assertRaisesRegex(w.Refused,'ARCHIVE_IDENTITY'):w.restore_handoff(dest,build/'results',c)
   self.assertEqual(list(dest.iterdir()),[])
 def test_postbuild_source_changes_are_rejected(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td).resolve();p=root/'a';p.write_bytes(b'original');manifest={'files':[{'path':'a','bytes':8,'sha256':hashlib.sha256(b'original').hexdigest(),'mode':p.stat().st_mode&0o777}]};(root/'SOURCE-CANDIDATE-MANIFEST.json').write_bytes(w.enc(manifest));h=w.digest(root/'SOURCE-CANDIDATE-MANIFEST.json');w.verify_materialized_source(root,h);p.write_bytes(b'changed!')
   with self.assertRaisesRegex(w.Refused,'SOURCE_BYTES'):w.verify_materialized_source(root,h)
   p.write_bytes(b'original');(root/'extra').write_text('extra')
   with self.assertRaisesRegex(w.Refused,'PATHSET'):w.verify_materialized_source(root,h)



class ExpiryBudgetTest(unittest.TestCase):
 def test_480second_session_uses_420aggregate_with_margin(self):self.assertEqual(w.bounded_download_deadline(1000,1480,100,1000),520)
 def test_job_deadline_is_still_stricter(self):self.assertEqual(w.bounded_download_deadline(200,1900,100,1000),200)
 def test_stale_queue_or_exhausted_job_refused(self):
  with self.assertRaisesRegex(w.Refused,'EXPIRY_TOO_SHORT'):w.bounded_download_deadline(1000,1479,100,1000)
  with self.assertRaisesRegex(w.Refused,'JOB_WINDOW_EXPIRED'):w.bounded_download_deadline(99,1900,100,1000)
 def test_all_downloads_have_final_deadline_recheck(self):
  text=(HERE/'hosted_w_driver_v4.py').read_text();self.assertIn('configured_read_expiry()-30',text);self.assertEqual(text.count("'DOWNLOAD_AGGREGATE_DEADLINE_EXCEEDED'"),2);self.assertNotIn('time.monotonic()+900',text)

class RestoreToolsFilesystemTest(unittest.TestCase):
 def test_actual_samepath_gh_archive_restores_and_validates(self):
  from types import SimpleNamespace
  from unittest.mock import Mock
  RealPath=Path
  with tempfile.TemporaryDirectory()as td:
   root=Path(td).resolve();stage=root/'stage';stage.mkdir();archive=stage/'toolchain.tar.gz';archive.write_bytes(b'actual-staged-archive');manifest=root/'manifest.json';manifest.write_bytes(b'{}');review=root/'review.json';review.write_bytes(b'{}');prefix=root/'installed/edinburgh-granular-v3-toolchain';prefix.parent.mkdir();c={'objects':{'toolchain':{'filename':'toolchain.tar.gz','github_artifact':{'member':'hosted-native-toolchain.tar.gz'}}},'toolchain_tar_sha256':w.digest(archive),'control_refs':{'provisioner':{'path':'provision.py'},'native_driver':{'path':'driver.py'}},'toolchain_manifest_ref':{'path':'manifest.json','bytes':2,'sha256':w.digest(manifest)},'toolchain_review_ref':{'path':'review.json','bytes':2,'sha256':w.digest(review)}};observed=[]
   def extract(a,dest,**limits):
    self.assertEqual(a,archive);self.assertEqual(a.read_bytes(),b'actual-staged-archive');self.assertEqual(limits['max_expanded'],8*1024**3);(dest/prefix.name).mkdir(parents=True);(dest/prefix.name/'installed').write_bytes(b'pinnedtool')
   def validate(*args):self.assertEqual((prefix/'installed').read_bytes(),b'pinnedtool');observed.append(args);return {'tools':{'synthetic':'validated'}}
   provision=SimpleNamespace(safe_extract=extract);driver=SimpleNamespace(validate_toolchain=validate)
   def path(value):return prefix if str(value)=='/home/runner/work/_temp/edinburgh-granular-v3-toolchain'else RealPath(value)
   with patch.object(w,'Path',side_effect=path),patch.object(w,'load',side_effect=[provision,driver]),patch.object(w.shutil,'copyfile',side_effect=AssertionError('NO_GH_SELF_COPY')):
    actual,tool=w.restore_tools(root,stage,c)
   self.assertIs(actual,driver);self.assertEqual(len(observed),1);self.assertEqual(tool['tools']['synthetic'],'validated');self.assertEqual(archive.read_bytes(),b'actual-staged-archive')
 def test_toolchain_archive_hash_mismatch_refused_before_extraction(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td).resolve();(root/'toolchain.tar.gz').write_bytes(b'tampered');c={'objects':{'toolchain':{'filename':'toolchain.tar.gz','github_artifact':{ 'member':'x'}}},'toolchain_tar_sha256':'0'*64}
   with patch.object(w,'load',side_effect=AssertionError('NO_EXTRACT_BEFORE_HASH')):
    with self.assertRaisesRegex(w.Refused,'TOOLCHAIN_TAR_HASH'):w.restore_tools(root,root,c)
 def test_native_layer_source_and_result_dest_are_distinct(self):
  c=json.loads((HERE/'inputs-v4.json').read_bytes());self.assertNotEqual(Path(c['objects']['native_package']['filename']),Path('results/telemetry-layer.zip'));self.assertEqual(c['objects']['toolchain']['filename'],'toolchain.tar.gz')
