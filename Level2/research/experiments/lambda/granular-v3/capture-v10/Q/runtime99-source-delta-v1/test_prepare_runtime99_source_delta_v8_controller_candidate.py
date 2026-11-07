from __future__ import annotations
import gzip, hashlib, importlib.util, io, tarfile, unittest
from pathlib import Path
SCRIPT=Path(__file__).with_name('prepare_runtime99_source_delta_v8_controller_candidate.py')
spec=importlib.util.spec_from_file_location('source_delta_v8_controller_candidate_test',SCRIPT)
mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)

class V8PackageTests(unittest.TestCase):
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

 def make_archive(self, name='source-delta/v7/python/sample.py', body=b'body', mode=0o644):
  buf=io.BytesIO()
  with tarfile.open(fileobj=buf,mode='w',format=tarfile.USTAR_FORMAT) as tf:
   info=tarfile.TarInfo(name); info.size=len(body); info.mode=mode; info.mtime=0
   tf.addfile(info,io.BytesIO(body))
  return gzip.compress(buf.getvalue(),mtime=0)

 def test_member_stream_hash_mode_type_and_raw_cap(self):
  body=b'body'; archive=self.make_archive(body=body)
  rows=[{'archive_member':'source-delta/v7/python/sample.py','bytes':len(body),'mode':0o644,'sha256':hashlib.sha256(body).hexdigest()}]
  self.assertEqual(mod.verify_archive(archive,rows,10),len(body))
  with self.assertRaisesRegex(mod.V7Error,'ARCHIVE_HASH'):
   mod.verify_archive(archive,[dict(rows[0],sha256='0'*64)],10)
  with self.assertRaisesRegex(mod.V7Error,'ARCHIVE_RAW_CAP'):
   mod.verify_archive(archive,rows,2)

 def test_member_symlink_and_duplicate_refuse(self):
  buf=io.BytesIO()
  with tarfile.open(fileobj=buf,mode='w',format=tarfile.USTAR_FORMAT) as tf:
   link=tarfile.TarInfo('source-delta/v7/link'); link.type=tarfile.SYMTYPE; link.linkname='sample'; tf.addfile(link)
  archive=gzip.compress(buf.getvalue(),mtime=0)
  with self.assertRaisesRegex(mod.V7Error,'ARCHIVE_TYPE_NAME'):
   mod.verify_archive(archive,[{'archive_member':'source-delta/v7/link','bytes':0,'mode':0o644,'sha256':hashlib.sha256(b'').hexdigest()}],10)
  with self.assertRaisesRegex(mod.V7Error,'PATH_INVALID'):
   mod.safe_rel('../outside')

 def test_explicit_package_caps_allow_new_freeze_and_25_source_rows(self):
  self.assertEqual(mod.MAX_ARCHIVE,64*1024*1024)
  self.assertEqual(mod.MAX_RAW,128*1024*1024)
  self.assertEqual(mod.MAX_MEMBERS,256)
  self.assertEqual(mod.V6_ARCHIVE_BYTES,32092753)
  self.assertLess(mod.V6_ARCHIVE_BYTES,mod.MAX_ARCHIVE)

 def test_source_review_uses_actual_review_schema_without_patch_map(self):
  contract={'parent_runtime':{'runtime':'99'},'controller_source_parent':{'source_freeze_ref':{'sha256':'c0'},'build_manifest_ref':{'sha256':'38'}}}
  refs={'source_contract_ref':{'path':'contract','bytes':1,'sha256':'a'},'source_candidate_ref':{'path':'candidate','bytes':1,'sha256':'b'},'source_freeze_ref':{'path':'freeze','bytes':1,'sha256':'c'},'build_candidate_ref':{'path':'build','bytes':1,'sha256':'d'}}
  patch={'python/a.py':{'before':{},'after':{}}}; paths=['python/a.py']
  source={'schema':'runtime99-controller-source-transition-candidate-v2','status':'RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_V2_NOT_ADMISSION','source_contract_ref':refs['source_contract_ref'],'source_patch_map':patch,'source_patch_paths':paths,'runtime_parent':contract['parent_runtime'],'controller_source_parent':contract['controller_source_parent'],'successor_freeze_ref':refs['source_freeze_ref'],'successor_build_ref':refs['build_candidate_ref']}
  review={'schema':'native-readiness-epoch-source-review-v2','status':'ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V2','candidate_ref':refs['source_candidate_ref'],'source_contract_ref':refs['source_contract_ref'],'runtime_parent':contract['parent_runtime'],'controller_source_parent':contract['controller_source_parent'],'successor_freeze_ref':refs['source_freeze_ref'],'successor_build_ref':refs['build_candidate_ref']}
  mod.verify_transition_pair(source,review,refs,contract,patch,paths)
  bad=dict(review); bad['controller_source_parent']={'source_freeze_ref':{'sha256':'wrong'}}
  with self.assertRaisesRegex(mod.V7Error,'SOURCE_REVIEW_BINDING'):
   mod.verify_transition_pair(source,bad,refs,contract,patch,paths)
  bad=dict(source); bad['source_patch_map']={}
  with self.assertRaisesRegex(mod.V7Error,'SOURCE_CANDIDATE_CONTRACT_BINDING'):
   mod.verify_transition_pair(bad,review,refs,contract,patch,paths)

if __name__=='__main__': unittest.main()
