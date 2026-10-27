import pathlib,tempfile,json,unittest,hashlib
from recover import snapshot,ATTEMPT,BASE,PROOF,ANALYSIS
from retry_verifier import RecoveryGuardError
class PreflightTests(unittest.TestCase):
 def fixture(self,root):
  def put(rel,v):
   p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(v if isinstance(v,bytes)else json.dumps(v).encode());return hashlib.sha256(p.read_bytes()).hexdigest()
  cfg={'campaign_id':'fixture','blocks':{'readiness':{},'stress':{},'confirmation':{},'reserve':{}}};put('config/campaign.json',cfg)
  req={'attempt_id':ATTEMPT,'block':'readiness','cell_id':'Q18-sf1-m10240-n1','campaign_id':'fixture'};requestsha=put(BASE+'/request.json',req);response=put(BASE+'/invoke-response.bin',b'original response');meta=put(BASE+'/invoke-metadata.json',b'original metadata');put(PROOF,{'attempt_id':ATTEMPT,'kind':'FINAL_INVOKE_RESPONSE','response_sha256':response,'metadata_sha256':meta})
  dispatch={'record_type':'DISPATCH','attempt_id':ATTEMPT,'request_path':BASE+'/request.json','request_sha256':requestsha};put('evidence/raw/readiness.jsonl',json.dumps(dispatch).encode()+b'\n');put(ANALYSIS,b'');return {'attempt_id':ATTEMPT,'proof_path':PROOF,'max_full_verifications':3,'files':{},'analysis_ledger_path':ANALYSIS,'readiness_ledger_sha256':hashlib.sha256((root/'evidence/raw/readiness.jsonl').read_bytes()).hexdigest(),'analysis_ledger_sha256':hashlib.sha256(b'').hexdigest()}
 def test_valid_original_pending_preflight_no_aws(self):
  with tempfile.TemporaryDirectory()as t:
   root=pathlib.Path(t);m=self.fixture(root);_,r=snapshot(root,m);self.assertEqual(r['attempt_id'],ATTEMPT)
 def test_existing_outcome_index_otherpending_or_response_drift_refused(self):
  for change in('outcome','index','other','analysis','response'):
   with self.subTest(change=change),tempfile.TemporaryDirectory()as t:
    root=pathlib.Path(t);m=self.fixture(root)
    if change=='outcome':
     p=root/'evidence/raw/readiness.jsonl';p.write_bytes(p.read_bytes()+json.dumps({'record_type':'OUTCOME','attempt_id':ATTEMPT}).encode()+b'\n')
    if change=='index':(root/BASE/'artifact-index.json').write_text('{}')
    if change=='other':(root/'evidence/raw/stress.jsonl').write_text(json.dumps({'record_type':'DISPATCH','attempt_id':'other'})+'\n')
    if change=='analysis':(root/ANALYSIS).write_text(json.dumps({'record_type':'DISPATCH','attempt_id':'auditor'})+'\n')
    if change=='response':(root/BASE/'invoke-response.bin').write_bytes(b'changed')
    with self.assertRaises(RecoveryGuardError):snapshot(root,m)
if __name__=='__main__':unittest.main()
