import importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
P=Path(__file__).with_name('resume_archive.py');S=importlib.util.spec_from_file_location('resume_under_test',P);M=importlib.util.module_from_spec(S);S.loader.exec_module(M)
class ResumeTests(unittest.TestCase):
 def test_actual_original_two_receipts_validate_without_network(self):
  old,plan,cfg,refs,proofs=M.validate(M.ROOT)
  self.assertEqual([x['artifact_name']for x in proofs],list(M.DONE));self.assertEqual(len(refs),2)
  self.assertEqual(set(plan['artifacts']),set(M.DONE+M.REMAINING))
 def test_old_receipt_hash_drift_rejected(self):
  real=M.sha
  def altered(path):return '0'*64 if Path(path).name=='worker.zip.receipt.json'else real(path)
  with patch.object(M,'sha',side_effect=altered):
   with self.assertRaisesRegex(ValueError,'PRIOR_RECEIPT_CHANGED:worker'):M.validate(M.ROOT)
 def test_wrong_remote_scope_rejected(self):
  old,plan,cfg,refs,proofs=M.validate(M.ROOT)
  proof=dict(proofs[0]['remote_verification']);proof['key']='foreign/key'
  with self.assertRaisesRegex(ValueError,'REMOTE_IDENTITY_SCOPE_CHANGED'):M.validate_proof(proof,plan['artifacts'][M.DONE[0]],cfg)
 def run_fake(self,fail=False):
  old,plan,cfg,refs,prior=M.validate(M.ROOT);calls=[]
  def upload(s3,c,path,h,size,sealed=False):
   calls.append(Path(path).name)
   if fail and len(calls)==2:raise ConnectionError('fixture only')
   return {'verification':'DOWNLOADED_FULL_OBJECT_SHA256','bytes':size,'sha256':h,'bucket':c['aws']['bucket'],'key':c['aws']['artifact_prefix'].rstrip('/')+'/local-cache/objects/'+h,'etag':'"fixture"','version_state':'UNVERSIONED','version_id':None,'mutation_limit':'Mutable unversioned object reverified on restore.'}
  with tempfile.TemporaryDirectory()as temp:
   root=Path(temp);snapshot=(old,plan,cfg,refs,list(prior))
   with patch.object(M,'validate',return_value=snapshot),patch.object(old,'load_remote',return_value=SimpleNamespace(_upload_representation=upload)),patch.object(old,'explicit_s3',return_value=object()):
    if fail:
     with self.assertRaises(ConnectionError):M.apply(root)
     report=json.loads((root/M.OUT/'failure.json').read_bytes());self.assertEqual(report['new_verified_artifact_count'],1);self.assertEqual(report['error_chain'][0]['class'],'ConnectionError');self.assertFalse((root/M.OUT/'archive-proof.json').exists())
    else:
     report=M.apply(root);self.assertEqual(report['newly_verified_artifacts'],list(M.REMAINING));self.assertEqual(len(report['artifacts']),4);self.assertEqual(report['prior_receipt_references'],refs)
     with self.assertRaisesRegex(ValueError,'RESUME_OUTPUT_EXISTS'):M.apply(root)
   self.assertEqual(calls,list(M.REMAINING))
 def test_only_unfinished_two_uploaded_and_four_proofs_aggregated(self):self.run_fake()
 def test_partial_failure_retains_first_new_receipt_and_error_chain(self):self.run_fake(True)
 def test_underlying_exception_class_preserved(self):
  try:
   try:raise ConnectionError('transport')
   except ConnectionError:raise AttributeError('masked')
  except AttributeError as error:self.assertEqual([x['class']for x in M.safe_error(error)],['AttributeError','ConnectionError'])
if __name__=='__main__':unittest.main()
