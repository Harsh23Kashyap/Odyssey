from __future__ import annotations
import gzip, hashlib, importlib.util, inspect, io, json, os, subprocess, sys, tarfile, tempfile, unittest
from pathlib import Path
SCRIPT=Path(__file__).with_name('prepare_runtime99_source_delta_v10_controller_candidate.py')
spec=importlib.util.spec_from_file_location('source_delta_v10_controller_candidate_test',SCRIPT)
mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)

class V10PackageTests(unittest.TestCase):
 def test_existing_v6_parent_fullclosure_and_archived_c0_control_bodies(self):
  parent=mod.v6_parent()
  self.assertEqual(parent['archive_ref']['sha256'],mod.V6_ARCHIVE_SHA)
  self.assertEqual(len(parent['members']),153)
  self.assertEqual(parent['raw_bytes'],mod.V6_RAW_BYTES)
  self.assertEqual(len(parent['objects']),6)
  self.assertEqual(len(parent['sidecars']),5)
  self.assertEqual(mod.sha(parent['parent_freeze_body']),'c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c')
  self.assertEqual(mod.sha(parent['parent_build_body']),'38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a')
  self.assertFalse((mod.CAP/mod.OUTPUT_REL).exists())

 def make_archive(self, name='source-delta/v8/python/sample.py', body=b'body', mode=0o644):
  buf=io.BytesIO()
  with tarfile.open(fileobj=buf,mode='w',format=tarfile.USTAR_FORMAT) as tf:
   info=tarfile.TarInfo(name); info.size=len(body); info.mode=mode; info.mtime=0
   tf.addfile(info,io.BytesIO(body))
  return gzip.compress(buf.getvalue(),mtime=0)

 def test_member_stream_hash_mode_type_and_raw_cap(self):
  body=b'body'; archive=self.make_archive(body=body)
  rows=[{'archive_member':'source-delta/v8/python/sample.py','bytes':len(body),'mode':0o644,'sha256':hashlib.sha256(body).hexdigest()}]
  self.assertEqual(mod.verify_archive(archive,rows,10),len(body))
  with self.assertRaisesRegex(mod.V8Error,'ARCHIVE_HASH'):
   mod.verify_archive(archive,[dict(rows[0],sha256='0'*64)],10)
  with self.assertRaisesRegex(mod.V8Error,'ARCHIVE_RAW_CAP'):
   mod.verify_archive(archive,rows,2)

 def test_member_symlink_and_duplicate_refuse(self):
  buf=io.BytesIO()
  with tarfile.open(fileobj=buf,mode='w',format=tarfile.USTAR_FORMAT) as tf:
   link=tarfile.TarInfo('source-delta/v8/link'); link.type=tarfile.SYMTYPE; link.linkname='sample'; tf.addfile(link)
  archive=gzip.compress(buf.getvalue(),mtime=0)
  with self.assertRaisesRegex(mod.V8Error,'ARCHIVE_TYPE_NAME'):
   mod.verify_archive(archive,[{'archive_member':'source-delta/v8/link','bytes':0,'mode':0o644,'sha256':hashlib.sha256(b'').hexdigest()}],10)
  with self.assertRaisesRegex(mod.V8Error,'PATH_INVALID'):
   mod.safe_rel('../outside')

 def test_explicit_package_caps_allow_new_freeze_and_25_source_rows(self):
  self.assertEqual(mod.MAX_ARCHIVE,128*1024*1024)
  self.assertEqual(mod.MAX_RAW,256*1024*1024)
  self.assertEqual(mod.MAX_MEMBERS,256)
  self.assertEqual(mod.V6_ARCHIVE_BYTES,32092753)
  self.assertLess(mod.V6_ARCHIVE_BYTES,mod.MAX_ARCHIVE)
  mod.check_package_caps(256,256*1024*1024,128*1024*1024)
  with self.assertRaisesRegex(mod.V8Error,'PACKAGE_RAW_CAP'):
   mod.check_package_caps(1,256*1024*1024+1,1)
  with self.assertRaisesRegex(mod.V8Error,'PACKAGE_COMPRESSED_CAP'):
   mod.check_package_caps(1,1,128*1024*1024+1)

 def make_native_fixture(self,root):
  lambda_dir='evidence/build/artifacts/fixture/lambda'
  build={'lambda_dir':lambda_dir,
   'worker_package_path':'evidence/build/artifacts/fixture/worker.zip',
   'telemetry_layer_path':'evidence/build/artifacts/fixture/telemetry-layer.zip'}
  bodies={
   'worker_package':b'PK\x03\x04fixture-worker',
   'telemetry_layer':b'PK\x03\x04fixture-layer',
   'worker_elf':b'\x7fELF\x02\x01'+bytes(12)+(62).to_bytes(2,'little')+b'fixture-worker-elf',
   'helper_elf':b'\x7fELF\x02\x01'+bytes(12)+(62).to_bytes(2,'little')+b'fixture-helper-elf',
   'launcher_elf':b'\x7fELF\x02\x01'+bytes(12)+(62).to_bytes(2,'little')+b'fixture-launcher-elf',
  }
  paths=mod.expected_native_paths(build); rows=[]; expected={}
  for role,body in bodies.items():
   path=root/paths[role]; path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(body); path.chmod(0o755 if role.endswith('_elf') else 0o644)
   ref={'path':paths[role],'bytes':len(body),'sha256':hashlib.sha256(body).hexdigest()}
   field=mod.NATIVE_ARTIFACTS[role][1]; build[field]=ref['sha256']; expected[field]=ref['sha256']
   rows.append({'role':role,'archive_member':mod.NATIVE_ARTIFACTS[role][2],'ref':ref,'mode':path.stat().st_mode&0o777})
  return build,rows,expected

 def test_all_five_native_bodies_join_published_build_and_archive_member_plan(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td); build,rows,expected=self.make_native_fixture(root)
   verified=mod.verify_native_artifact_refs(root,build,rows,expected)
   self.assertEqual([x['role'] for x in verified],list(mod.NATIVE_ARTIFACT_ROLES))
   self.assertEqual([x['archive_member'] for x in verified],[mod.NATIVE_ARTIFACTS[x][2] for x in mod.NATIVE_ARTIFACT_ROLES])
   self.assertEqual(sum(len(x['body']) for x in verified),sum(r['ref']['bytes'] for r in rows))

 def test_native_identity_rejects_missing_duplicate_path_hash_mode_and_corrupt_elf(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td); build,rows,expected=self.make_native_fixture(root)
   for bad,code in (
    (rows[:-1],'NATIVE_ARTIFACT_ROW_COUNT'),
    ([rows[0],rows[0],*rows[2:]],'NATIVE_ARTIFACT_ROLE:'),
    ([dict(rows[0],mode=0),*rows[1:]],'NATIVE_ARTIFACT_PATH_MODE:'),
    ([dict(rows[0],ref=dict(rows[0]['ref'],sha256='0'*64)),*rows[1:]],'REF_IDENTITY:'),
   ):
    with self.subTest(code=code),self.assertRaisesRegex(mod.V8Error,code):
     mod.verify_native_artifact_refs(root,build,bad,expected)
   elf=root/mod.expected_native_paths(build)['worker_elf']; elf.write_bytes(b'not-elf')
   bad_rows=[dict(x) for x in rows]
   bad_rows[2]=dict(bad_rows[2],ref={'path':bad_rows[2]['ref']['path'],'bytes':len(b'not-elf'),'sha256':hashlib.sha256(b'not-elf').hexdigest()})
   bad_expected=dict(expected); bad_expected['bootstrap_sha256']=bad_rows[2]['ref']['sha256']; build['bootstrap_sha256']=bad_expected['bootstrap_sha256']
   with self.assertRaisesRegex(mod.V8Error,'NATIVE_ARTIFACT_ELF_ID:worker_elf'):
    mod.verify_native_artifact_refs(root,build,bad_rows,bad_expected)

 def test_new_namespace_and_preserves_old_writer_and_collision_record(self):
  self.assertEqual(mod.OUTPUT_REL,'Q/runtime99-source-delta-v1/package-v8-candidate')
  self.assertEqual(mod.INPUT_PREFIX,'Q/runtime99-source-delta-v1/package-v8-inputs/')
  self.assertFalse((mod.CAP/mod.OUTPUT_REL).exists())
  old=mod.CAP/'Q/runtime99-source-delta-v1/prepare_runtime99_source_delta_v8_controller_candidate.py'
  prior_v9=mod.CAP/'Q/runtime99-source-delta-v1/prepare_runtime99_source_delta_v9_controller_candidate.py'
  collision=mod.CAP/'Q/runtime99-source-delta-v1/v7-path-collision-reconciliation-v1.json'
  self.assertEqual(hashlib.sha256(old.read_bytes()).hexdigest(),'adfe1bc2c2361511d7db87f067a543448a40bdaac2427f60770b5f4b612b9fbf')
  self.assertEqual(hashlib.sha256(prior_v9.read_bytes()).hexdigest(),'cd3024cfdeb1f41d907c59231a4d975f95568216e94183e2f3d021a1ac4b902b')
  self.assertTrue(collision.is_file())
  self.assertIn('UNKNOWN_NOT_RECOVERED',collision.read_text())

 def test_active_parent_and_deployment_index_use_separate_exact_identity(self):
  parent=dict(mod.EXPECTED_ACTIVE_RUNTIME_PARENT)
  index={'path':'evidence/deployments/current/index.json','bytes':10,'sha256':parent['deployment_index_sha256']}
  generation={k:v for k,v in parent.items() if k!='deployment_index_sha256'}
  mod.verify_active_runtime_identity(parent,index,generation)
  self.assertNotIn('deployment_index_ref',parent)
  with self.assertRaisesRegex(mod.V8Error,'ACTIVE_RUNTIME_PARENT_IDENTITY'):
   mod.verify_active_runtime_identity(dict(parent,deployment_index_ref=index),index,generation)
  with self.assertRaisesRegex(mod.V8Error,'ACTIVE_RUNTIME_INDEX_REF'):
   mod.verify_active_runtime_identity(parent,dict(index,sha256='0'*64),generation)

 def test_bridge_graph_namespace_and_current_v2_emitter_recipe_pins(self):
  self.assertEqual(mod.BRIDGE,'evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v2')
  self.assertEqual(mod.REQUIRED_RECIPE_REFS['graph_pack_preflight_v4'],'Q/runtime99-v8-controller-transition-v1/graph-issuer/preflight_v4.py')
  self.assertEqual(mod.REQUIRED_RECIPE_REFS['graph_pack_emitter_v5'],'Q/runtime99-v8-controller-transition-v1/graph-issuer/emit_graph_pack_v5.py')
  self.assertEqual(mod.REQUIRED_RECIPE_REFS['graph_pack_issuer_v3'],'Q/runtime99-v8-controller-transition-v1/graph-issuer/issue_graph_input_manifest_v3.py')
  self.assertEqual(mod.REQUIRED_RECIPE_REFS['v5_rekey_publisher'],'Q/runtime99-v8-controller-transition-v1/metadata-publisher/publish_runtime99_build_rekey_v5_candidate.py')
  self.assertEqual(mod.REQUIRED_RECIPE_REFS['v8_preserver'],'Q/runtime99-source-delta-v1/package-v8-preservation-candidate/preserve_runtime99_source_package_v8_candidate.py')

 def test_recipe_closure_requires_old_and_current_writers_tests_and_rekey_helpers(self):
  rows=[]
  for role,path in mod.REQUIRED_RECIPE_REFS.items():
   ref,body,mode=mod.actual_ref(path)
   member='proofs/v8-preservation/preserve_runtime99_source_package_v8_candidate.py' if role=='v8_preserver' else 'recipes/'+role+'.bin'
   rows.append({'archive_member':member,'ref':ref,'kind':'recipe:'+role})
  self.assertEqual(set(mod.validate_required_recipe_refs(rows)),set(mod.REQUIRED_RECIPE_REFS))
  with self.assertRaisesRegex(mod.V8Error,'RECIPE_REF_SET'):
   mod.validate_required_recipe_refs(rows[:-1])

 def test_main_entrypoint_plumbs_plan_and_prepare_modes_without_output(self):
  self.assertEqual(len(inspect.signature(mod.plan_future).parameters),3)
  for mode in ('--plan-only','--prepare'):
   with self.subTest(mode=mode):
    completed=subprocess.run([sys.executable,'-B',str(SCRIPT),mode,'--input-manifest','not-a-reviewed-v8-input.json','--input-manifest-sha256','0'*64],cwd=mod.CAP,text=True,capture_output=True,check=False)
    self.assertEqual(completed.returncode,2,completed.stderr)
    result=json.loads(completed.stdout)
    self.assertEqual(result['status'],'REFUSED')
    self.assertEqual(result['reason'],'INPUT_PATH')
    self.assertFalse(result['files_written'])
  self.assertFalse((mod.CAP/mod.OUTPUT_REL).exists())
  self.assertFalse((mod.CAP/mod.WRITE_JOURNAL_REL).exists())

 def test_headroom_refusal_precedes_journal_or_output(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td); root.joinpath('Q/runtime99-source-delta-v1').mkdir(parents=True)
   with self.assertRaisesRegex(mod.V8Error,'PREPARE_HEADROOM'):
    mod.write_package_outputs(root,[('one.bin',b'1')],{'path':'input','bytes':1,'sha256':'a'*64},{'bytes':10,'sha256':'b'*64},free_bytes=mod.MIN_FREE_BYTES-1)
   self.assertFalse((root/mod.OUTPUT_REL).exists())
   self.assertFalse((root/mod.WRITE_JOURNAL_REL).exists())

 def test_write_failure_after_first_output_keeps_durable_partial_state(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td); root.joinpath('Q/runtime99-source-delta-v1').mkdir(parents=True)
   outputs=[('one.bin',b'first-complete'),('two.bin',b'second-partial')]
   def fail_second(out,name,body):
    if name=='two.bin':
     with (out/name).open('xb') as stream:
      stream.write(body[:3]); stream.flush(); os.fsync(stream.fileno())
     raise OSError('synthetic failure after first output')
    return mod._write_one_output(out,name,body)
   result=mod.write_package_outputs(root,outputs,{'path':'input','bytes':1,'sha256':'a'*64},{'bytes':10,'sha256':'b'*64},write_one=fail_second,free_bytes=mod.MIN_FREE_BYTES+10+mod.FREE_MARGIN_BYTES)
   self.assertEqual(result['write_status'],'FAILED_PARTIAL_OUTPUT_STATE')
   self.assertIsNone(result['files_written'])
   self.assertTrue(result['partial_output_state'])
   self.assertEqual([row['state'] for row in result['outputs']],['COMPLETE','PARTIAL_OR_MISMATCH'])
   events=[json.loads(line) for line in (root/mod.WRITE_JOURNAL_REL).read_text().splitlines()]
   self.assertEqual(events[0]['status'],'STARTED')
   self.assertEqual([x['status'] for x in events if x['status'] in ('OUTPUT_INTENT','OUTPUT_WRITTEN')],['OUTPUT_INTENT','OUTPUT_WRITTEN','OUTPUT_INTENT'])
   self.assertEqual(events[-1]['status'],'FAILED_PARTIAL_OUTPUT_STATE')
   self.assertFalse(events[-1]['automatic_cleanup_performed'])
   self.assertFalse(events[-1]['automatic_retry_performed'])

 def test_source_review_uses_actual_review_schema_without_patch_map(self):
  contract={'parent_runtime':{'runtime':'99'},'controller_source_parent':{'source_freeze_ref':{'sha256':'c0'},'build_manifest_ref':{'sha256':'38'}}}
  refs={'source_contract_ref':{'path':'contract','bytes':1,'sha256':'a'},'source_candidate_ref':{'path':'candidate','bytes':1,'sha256':'b'},'source_freeze_ref':{'path':'freeze','bytes':1,'sha256':'c'},'build_candidate_ref':{'path':'build','bytes':1,'sha256':'d'}}
  patch={'python/a.py':{'before':{},'after':{}}}; paths=['python/a.py']
  source={'schema':'runtime99-controller-source-transition-candidate-v2','status':'RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_V2_NOT_ADMISSION','source_contract_ref':refs['source_contract_ref'],'source_patch_map':patch,'source_patch_paths':paths,'runtime_parent':contract['parent_runtime'],'controller_source_parent':contract['controller_source_parent'],'successor_freeze_ref':refs['source_freeze_ref'],'successor_build_ref':refs['build_candidate_ref']}
  review={'schema':'native-readiness-epoch-source-review-v2','status':'ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V2','candidate_ref':refs['source_candidate_ref'],'source_contract_ref':refs['source_contract_ref'],'runtime_parent':contract['parent_runtime'],'controller_source_parent':contract['controller_source_parent'],'successor_freeze_ref':refs['source_freeze_ref'],'successor_build_ref':refs['build_candidate_ref']}
  mod.verify_transition_pair(source,review,refs,contract,patch,paths)
  bad=dict(review); bad['controller_source_parent']={'source_freeze_ref':{'sha256':'wrong'}}
  with self.assertRaisesRegex(mod.V8Error,'SOURCE_REVIEW_BINDING'):
   mod.verify_transition_pair(source,bad,refs,contract,patch,paths)
  bad=dict(source); bad['source_patch_map']={}
  with self.assertRaisesRegex(mod.V8Error,'SOURCE_CANDIDATE_CONTRACT_BINDING'):
   mod.verify_transition_pair(bad,review,refs,contract,patch,paths)

if __name__=='__main__': unittest.main()
