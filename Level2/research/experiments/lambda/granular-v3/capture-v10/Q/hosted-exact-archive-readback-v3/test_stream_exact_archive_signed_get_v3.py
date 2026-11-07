import hashlib, importlib.util, json, tempfile, unittest
from pathlib import Path
SCRIPT=Path(__file__).with_name('stream_exact_archive_signed_get_v3.py')
spec=importlib.util.spec_from_file_location('hosted_reader_v3_test',SCRIPT); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
class ReviewPathV3Tests(unittest.TestCase):
 def test_exact_review_prefix_accepts_versioned_root_review(self):
  path='Q/hosted-exact-archive-readback-v3/reviews/root-review-v5-inactive-archives.json'
  self.assertEqual(mod.validate_review_path(path),path)
 def test_review_outside_v3_prefix_refused(self):
  for path in ('Q/hosted-exact-archive-readback-v2/root-review-v2.json','Q/other/review.json','/tmp/review.json','Q/hosted-exact-archive-readback-v3/reviews/../review.json'):
   with self.subTest(path=path), self.assertRaises(mod.Refusal): mod.validate_review_path(path)
 def test_exact_target_manifest_hash_and_object_identity(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td); target_path='Q/hosted-exact-archive-readback-v3/targets/historical-cache-v5.json'; evidence_path='Q/inactive-v5/evidence.json'; member_path='Q/inactive-v5/members.json'
   payload=b'x'; row={'path':'cache/item.bin','bytes':1,'sha256':hashlib.sha256(payload).hexdigest(),'mode':0o640,'uid':1,'gid':1,'mtime_ns':1}
   member={'schema':'archive-member-manifest-v1','members':[row],'member_count':1,'logical_bytes':1}
   for path,body in ((evidence_path,b'{}'),(member_path,json.dumps(member).encode())):
    p=root/path; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(body)
   mraw=(root/member_path).read_bytes(); mref={'path':member_path,'bytes':len(mraw),'sha256':hashlib.sha256(mraw).hexdigest()}
   eraw=(root/evidence_path).read_bytes(); eref={'path':evidence_path,'bytes':len(eraw),'sha256':hashlib.sha256(eraw).hexdigest()}
   target={'schema':'hosted-exact-archive-target-v1','status':'TARGET_BYTES_PINNED_PENDING_ROOT_REVIEW','campaign_id':'lambda-granular-v3-capture-r10',
    'object':{'bucket':mod.BUCKET,'region':mod.REGION,'expected_bucket_owner':mod.ACCOUNT,'key':'campaigns/lambda-granular-v3-capture-r10/x.tar.gz','bytes':1,'sha256':'a'*64,'etag':'"etag"','version_id':None,'presigned_host':mod.BUCKET+'.s3.'+mod.REGION+'.amazonaws.com'},
    'member_manifest_ref':mref,'member_count':1,'logical_bytes':1,'upload_evidence_refs':[eref]}
   raw=json.dumps(target).encode(); p=root/target_path; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(raw)
   policy={'target_manifest_prefix':mod.TARGET_PREFIX,'fixed_scope':{'bucket':mod.BUCKET,'region':mod.REGION,'expected_bucket_owner':mod.ACCOUNT,'campaign_key_prefix':mod.KEY_PREFIX,'presigned_host_suffix':'.s3.us-west-1.amazonaws.com'},'limits':{'logical_bytes_max':8*1024*1024*1024}}
   got=mod.validate_target(root,policy,target_path,hashlib.sha256(raw).hexdigest())
   self.assertEqual(got['target']['object'],target['object'])
   self.assertEqual(got['target_ref']['sha256'],hashlib.sha256(raw).hexdigest())
   with self.assertRaisesRegex(mod.Refusal,'TARGET_MANIFEST_SHA'):
    mod.validate_target(root,policy,target_path,'0'*64)
 def test_workflow_passes_versioned_review_path_and_is_manual_only(self):
  body=(SCRIPT.parent/'workflow_hosted_exact_archive_candidate_v3.yml').read_text()
  self.assertIn('root_review_path:',body)
  self.assertIn('--review-path "$ROOT_REVIEW_PATH"',body)
  self.assertIn('workflow_dispatch:',body)
  self.assertIn('/Q/hosted-exact-archive-readback-v2/registered-workflow-beforeimage-v1.yml',body)
  self.assertNotIn('push:',body)
 def test_policy_does_not_expand_authority_or_network_count(self):
  policy=json.loads((SCRIPT.parent/'candidate-policy-v3.json').read_bytes())
  self.assertEqual(policy['limits']['get_attempts_max'],1)
  self.assertFalse(policy['limits']['head']); self.assertFalse(policy['limits']['put'])
  self.assertFalse(policy['limits']['delete']); self.assertFalse(policy['limits']['reserve_access'])
  self.assertEqual(policy['root_review_path_prefix'],'Q/hosted-exact-archive-readback-v3/reviews/')
  self.assertEqual(policy['target_manifest_prefix'],'Q/hosted-exact-archive-readback-v3/targets/')
if __name__=='__main__': unittest.main(verbosity=2)
