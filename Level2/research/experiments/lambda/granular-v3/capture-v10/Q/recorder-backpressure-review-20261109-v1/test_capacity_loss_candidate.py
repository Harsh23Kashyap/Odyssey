"""Pure semantic tests using copied real records and synthetic byte-proof rows.

Synthetic proofs are fixtures only; actual S3 preservation is checked separately.
"""
import copy,json,unittest
from pathlib import Path
from capacity_loss_candidate import assess,digest,strict_json
import hashlib
HERE=Path(__file__).resolve().parent;CAP=HERE.parents[1];AID='2f495869-014d-4cc3-a224-35f142190820'
class CapacityReviewTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  rs=[json.loads(l) for l in (CAP/'evidence/raw/overhead.jsonl').read_text().splitlines()];d=next(r for r in rs if r['record_type']=='DISPATCH' and r['attempt_id']==AID);o=next(r for r in rs if r['record_type']=='OUTCOME' and r['attempt_id']==AID);b=(CAP/o['artifact_index_path']).parent;r=json.loads((b/'request.json').read_text());ix=json.loads((b/'artifact-index.json').read_text());h=json.loads((b/'helper-capture-join.json').read_text());a=json.loads((b/'trace-auditor-receipt.json').read_text());expected={}
  for obj in ix['artifacts']:expected[obj['source']['key']]=(obj['sha256'],obj['bytes'])
  for ch in o['observation']['trace_index']['chunks']:expected[r['artifact_prefix']+'/trace/'+ch['filename']]=(ch['sha256'],ch['bytes'])
  proof={'attempt_id':AID,'status':'DECLARED_PARTIAL_EVIDENCE_BYTES_VERIFIED_TRACE_STILL_INCOMPLETE','trace_complete':False,'benchmark_eligible':False,'objects':[{'key':k,'bucket':r['artifact_bucket'],'sha256':v[0],'bytes':v[1],'verification':'DOWNLOADED_FULL_OBJECT_SHA256'} for k,v in expected.items()],'test_fixture_only':True,'total_bytes':sum(v[1] for v in expected.values()),'trace_chunks':len(o['observation']['trace_index']['chunks'])};cls.args=[d,o,r,ix,h,a,proof];cls.bind(cls.args)
 @staticmethod
 def bind(args):
  encode=lambda obj:(json.dumps(obj,sort_keys=True,indent=2)+'\n').encode()
  args[1]['observation']['helper_capture']['evidence']['sha256']=hashlib.sha256(encode(args[4])).hexdigest()
  args[3]['trace_auditor_receipt']['sha256']=hashlib.sha256(encode(args[5])).hexdigest()
  args[6]['artifact_index_sha256']=hashlib.sha256(encode(args[3])).hexdigest()
  return {key:encode(obj) for key,obj in zip(['dispatch','outcome','request','artifact_index','helper','auditor','preservation'],args)}
 def test_valid_incomplete_shape_is_only_review_eligible(self):
  args=copy.deepcopy(self.args);old=digest(args[1]);r=assess(*args,self.bind(args));self.assertEqual(r['status'],'ELIGIBLE_FOR_EXPLICIT_REVIEW_ONLY');self.assertFalse(r['dispatch_authorized']);self.assertFalse(r['benchmark_eligible']);self.assertFalse(r['trace_complete']);self.assertEqual(old,digest(args[1]));self.assertEqual(args[1]['cohort'],'excluded')
 def test_negative_mutations_fail_closed(self):
  cases=[(1,['observation','query_success'],False),(1,['observation','query_correct'],False),(1,['observation','correctness_success'],False),(1,['observation','identity_complete'],False),(1,['observation','platform_join_complete'],False),(1,['observation','collector_s3_capture_complete'],False),(1,['observation','qualification_errors'],['TRACE_ARCHIVE_AUDIT_INCOMPLETE','OTHER']),(1,['observation','cleanup_errors'],['IO_ERROR']),(1,['observation','trace_index','configured_producer_wait_ms'],1000),(1,['observation','trace_index','rejected_events'],True),(1,['observation','trace_index','rejected_events'],0),(1,['observation','trace_index','attempted_events'],1),(1,['observation','trace_index','failure_reasons'],['UNKNOWN']),(1,['platform','join_complete'],False),(1,['platform','request_id'],'wrong'),(4,['resources_complete'],False),(4,['retention_integrity_audit','complete'],False),(4,['retention_integrity_audit','chunk_count'],0),(4,['final_workspace_cleanup'],True),(5,['trace_integrity_status'],'FAILED'),(6,['trace_complete'],True),(2,['attempt_id'],'wrong'),(0,['deployment_identity','package_sha256'],'wrong')]
  for num,path,value in cases:
   with self.subTest(path=path,value=value):
    args=copy.deepcopy(self.args);obj=args[num]
    for key in path[:-1]:obj=obj[key]
    obj[path[-1]]=value
    with self.assertRaises(ValueError):assess(*args,self.bind(args))
 def test_missing_extra_duplicate_or_corrupt_object_proof(self):
  for mode in ['missing','extra','duplicate','hash','size','bucket','verification']:
   with self.subTest(mode=mode):
    args=copy.deepcopy(self.args);objects=args[6]['objects']
    if mode=='missing':objects.pop()
    elif mode=='extra':x=copy.deepcopy(objects[0]);x['key']+='-extra';objects.append(x)
    elif mode=='duplicate':objects.append(copy.deepcopy(objects[0]))
    elif mode=='hash':objects[0]['sha256']='0'*64
    elif mode=='size':objects[0]['bytes']+=1
    elif mode=='bucket':objects[0]['bucket']='wrong'
    else:objects[0]['verification']='HEAD_ONLY'
    with self.assertRaises(ValueError):assess(*args,self.bind(args))
 def test_duplicate_json_keys_are_rejected(self):
  with self.assertRaisesRegex(ValueError,'DUPLICATE_JSON_KEY'):strict_json(b'{"same":1,"same":2}')
 def test_raw_and_canonical_hashes_have_distinct_names(self):
  args=copy.deepcopy(self.args);raw=self.bind(args);r=assess(*args,raw)
  self.assertEqual(r['raw_evidence_sha256']['artifact_index'],hashlib.sha256(raw['artifact_index']).hexdigest())
  self.assertNotEqual(r['raw_evidence_sha256']['artifact_index'],digest(args[3]))
 def test_duplicate_declaration_and_unsafe_chunk_paths(self):
  for mode in ['duplicate','unsafe','hash']:
   with self.subTest(mode=mode):
    args=copy.deepcopy(self.args)
    if mode=='duplicate':args[3]['artifacts'].append(copy.deepcopy(args[3]['artifacts'][0]))
    elif mode=='unsafe':args[1]['observation']['trace_index']['chunks'][0]['filename']='../chunk-00000000.gtrace'
    else:args[1]['observation']['trace_index']['chunks'][0]['sha256']='invalid'
    with self.assertRaises(ValueError):assess(*args,self.bind(args))
 def test_boolean_numeric_raw_alias_is_rejected(self):
  args=copy.deepcopy(self.args);raw=self.bind(args);encoded=json.loads(raw['outcome']);encoded['observation']['query_success']=1;raw['outcome']=json.dumps(encoded).encode()
  with self.assertRaisesRegex(ValueError,'RAW_BINDING:outcome'):assess(*args,raw)
 def test_numeric_integer_raw_alias_is_rejected(self):
  args=copy.deepcopy(self.args);raw=self.bind(args);encoded=json.loads(raw['outcome']);encoded['observation']['trace_index']['configured_producer_wait_ms']=100.0;raw['outcome']=json.dumps(encoded).encode()
  with self.assertRaisesRegex(ValueError,'RAW_BINDING:outcome'):assess(*args,raw)
 def test_invalid_prefixes_and_nonexcluded_cohort(self):
  for prefix in [None,1,'../bad','/absolute','campaigns//bad','campaigns/wrong']:
   args=copy.deepcopy(self.args);args[2]['artifact_prefix']=prefix
   with self.assertRaises(ValueError):assess(*args,self.bind(args))
  args=copy.deepcopy(self.args);args[1]['cohort']='retained'
  with self.assertRaises(ValueError):assess(*args,self.bind(args))
if __name__=='__main__':unittest.main(verbosity=2)
