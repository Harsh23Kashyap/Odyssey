import copy,hashlib,importlib.util,io,json,sys,tempfile,unittest,zlib
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;s=importlib.util.spec_from_file_location('continuation',HERE/'continue_cache.py');c=importlib.util.module_from_spec(s);s.loader.exec_module(c)
class S3:
 def __init__(self,error=None,body=None):self.error=error;self.body=body;self.calls=[]
 def put_object(self,**kwargs):
  self.calls.append(kwargs)
  if self.error:raise self.error
  return {'ResponseMetadata':{'HTTPStatusCode':200,'RetryAttempts':0,'RequestId':'put'},'ChecksumSHA256':kwargs['ChecksumSHA256']}
 def get_object(self,**kwargs):return {'Body':io.BytesIO(self.body),'ContentLength':len(self.body),'ResponseMetadata':{'HTTPStatusCode':200,'RetryAttempts':0,'RequestId':'get'}}
class Tests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.r=Path(self.t.name).resolve();self.m,self.g=c.deps(c.ROOT);self.raw=b'tiny-original'*100;self.body=self.r/'body';self.body.write_bytes(self.raw);self.row={'path':'body','bytes':len(self.raw),'sha256':c.digest(self.body),'stat':self.m.metadata(self.body)};self.stage=self.r/'stage.gz';self.e=self.g.compress_one(self.r,self.m,self.row,self.stage);self.remote={'bucket':self.m.BUCKET,'key':self.m.PREFIX+'gzip-v1/'+self.row['sha256']+'/'+self.e['sha256']+'.gz','bytes':self.e['bytes'],'sha256':self.e['sha256']};self.proof=self.g.decoded_get(S3(body=self.stage.read_bytes()),self.m,self.remote,self.row);self.proof.update(path='body',encoding=self.e,put={'status':'CONDITIONAL_PUT_HTTP200','request_id':'put'})
 def fixture_prefix(self):
  old=self.r/c.OLD;old.mkdir(parents=True);rows=[]
  for index in range(3):
   row=dict(self.row,path='body'+str(index));rows.append(row);(old/f'{index}.STARTED.json').write_bytes(c.encoded(row))
   if index<2:
    p=copy.deepcopy(self.proof);p['path']=row['path'];(old/f'{index}.DONE.json').write_bytes(c.encoded(p));(old/f'{index}.SPOOL_REMOVED.json').write_bytes(c.encoded({'status':'OWN_ENCODED_SPOOL_REMOVED_AFTER_FULL_GET_PROOF','encoded_sha256':self.e['sha256']}))
  (old/'2.gz').write_bytes(b'diagnostic');return old,{'rows':rows}
 def test_prefix_exact_triplets_and_provenance(self):
  old,source=self.fixture_prefix();carry,unresolved=c.prefix(self.r,self.m,source,2,3);self.assertEqual(len(carry),2);o=c.origin({'failed_action_ref':{'fixture':'FAILED'}},carry[0]);self.assertFalse(o['fresh_transfer_performed']);self.assertFalse(o['original_action_output_membership_claimed']);self.assertIn('ORIGINAL_FAILED_ACTION',o['timing_origin'])
 def test_prefix_tamper_omission_and_extra(self):
  old,source=self.fixture_prefix();(old/'1.DONE.json').unlink()
  with self.assertRaisesRegex(ValueError,'EXACT_COMPLETE_PREFIX'):c.prefix(self.r,self.m,source,2,3)
  (old/'1.DONE.json').write_bytes(c.encoded(self.proof))
  with self.assertRaisesRegex(ValueError,'RESTORATION_PROOF'):c.prefix(self.r,self.m,source,2,3)
 def test_future_started_and_terminal_refuse(self):
  old,source=self.fixture_prefix();(old/'3.STARTED.json').write_bytes(b'{}')
  with self.assertRaisesRegex(ValueError,'EXACT_STARTED'):c.prefix(self.r,self.m,source,2,3)
 def test_transport_response_none_retains_original_type(self):
  class OriginalTransportError(Exception):response=None
  error=OriginalTransportError('PRIVATE_SENTINEL')
  with self.assertRaises(OriginalTransportError)as caught:c.conditional_put(S3(error=error),self.m,self.stage,self.remote,self.row)
  self.assertIs(caught.exception,error);self.assertTrue(self.stage.exists());self.assertEqual(self.body.read_bytes(),self.raw)
 def test_412_is_not_a_full_get_proof(self):
  class Exists(Exception):response={'ResponseMetadata':{'HTTPStatusCode':412,'RetryAttempts':0,'RequestId':'existing'}}
  p=c.conditional_put(S3(error=Exists()),self.m,self.stage,self.remote,self.row);self.assertEqual(p['status'],'EXISTING_OBJECT_412_REQUIRES_FRESH_FULL_GET');self.assertNotIn('verified_original_sha256',p);actual=self.g.decoded_get(S3(body=self.stage.read_bytes()),self.m,self.remote,self.row);self.assertEqual(actual['verified_original_sha256'],self.row['sha256'])
 def test_trailing_and_partial_get_refuse(self):
  raw=self.stage.read_bytes()
  for body in (raw[:-1],raw+b'trailing'):
   remote=dict(self.remote,bytes=len(body),sha256=hashlib.sha256(body).hexdigest())
   with self.assertRaises(ValueError):self.g.decoded_get(S3(body=body),self.m,remote,self.row)
 def test_proof_encoded_field_conflict_refuse(self):
  p=copy.deepcopy(self.proof);p['encoding']['sha256']='0'*64
  with self.assertRaisesRegex(ValueError,'ENCODING_JOIN'):c.proof_valid(self.m,self.row,p)
 def test_wrong_failed_action_inputs_or_status_refuse(self):
  outerref={'path':c.OLD_OUTER,'bytes':1,'sha256':c.OLD_OUTER_SHA};base={'action_id':c.AID,'schema_version':3,'operation':'engineering-command','cwd':str(self.r),'status':'FAILED','exit_code':None,'error':{'type':'AttributeError'},'inputs':[{'path':str(self.r/c.CODEC),'sha256':c.CODEC_SHA},{'path':str(self.r/c.OLD_OUTER),'sha256':c.OLD_OUTER_SHA}],'started_utc_ns':1,'completed_utc_ns':2};base['argv']=['python',str(self.r/c.CODEC),'--root',str(self.r),'--plan-ref',c.encoded(outerref).decode().strip(),'--execute-preserve','--transaction-relative',c.OLD];d=self.r/'evidence/actions'/c.AID;d.mkdir(parents=True);started=dict(base,status='STARTED');(d/'started.json').write_bytes(c.encoded(started));(d/'terminal.json').write_bytes(c.encoded(base));tr=c.ref(self.r,self.m,str((d/'terminal.json').relative_to(self.r)));self.assertEqual(c.failed_action(self.r,self.m,tr,outerref)['status'],'FAILED');base['inputs'][0]['sha256']='0'*64;started['inputs']=base['inputs'];(d/'started.json').write_bytes(c.encoded(started));(d/'terminal.json').write_bytes(c.encoded(base));tr=c.ref(self.r,self.m,str((d/'terminal.json').relative_to(self.r)))
  with self.assertRaisesRegex(ValueError,'FAILED_EXACT_INPUTS'):c.failed_action(self.r,self.m,tr,outerref)
 def test_missing_reclaim_review_refuses_before_source(self):
  with self.assertRaisesRegex(ValueError,'DISTINCT_ROOT'):c.validate_complete(self.r,self.m,self.g,{}, {}, {})
 def test_all1643_consumer_vector_and_rehashed_carry_attribution_refusal(self):
  # In-memory actual-format native action/proof consumer; source/full-body check
  # explicitly seamed. No actual preserve/reclaim, root lease or SDK.
  class Base:
   BUCKET=self.m.BUCKET;PREFIX=self.m.PREFIX;MAX_OBJECT=self.m.MAX_OBJECT;ACCOUNT=self.m.ACCOUNT
   def __init__(me):me.docs={}
   def sha(me,raw):return hashlib.sha256(raw).hexdigest()
   def safe(me,root,rel):return root/rel
   def reference(me,root,path):
    try:key=str(path.relative_to(root))
    except ValueError:key='fixture-tool.py'
    raw=c.encoded(me.docs[key])if key in me.docs else Path(c.__file__).read_bytes();return {'path':key,'bytes':len(raw),'sha256':me.sha(raw)}
   def checked(me,root,ref):
    raw=c.encoded(me.docs[ref['path']]);c.need(len(raw)==ref['bytes']and me.sha(raw)==ref['sha256'],'FIXTURE_REFERENCE_CHANGED');return raw
  m=Base();tx=c.TX+'/synthetic-consumer';rows=[];entries=[];plan={'source_plan_ref':{'path':'source','sha256':'s','bytes':0},'failed_action_ref':{'path':'oldfailed','sha256':'f','bytes':0},'carry':[]};outputs=[]
  for index in range(1643):
   row=dict(self.row,path='body'+str(index));rows.append(row);proof=copy.deepcopy(self.proof);proof['path']=row['path'];entry={'index':index,'proof':proof}
   if index<928:
    key='historical/'+str(index);m.docs[key]=proof;item={'index':index,'started_ref':{'path':'old-start'+str(index)},'done_ref':m.reference(self.r,self.r/key),'spool_removed_ref':{'path':'old-removed'+str(index)}};plan['carry'].append(item);entry['proof_origin']=c.origin(plan,item);m.docs[tx+'/'+str(index)+'.CARRY.json']=entry;outputs.append(m.reference(self.r,self.r/(tx+'/'+str(index)+'.CARRY.json')))
   else:
    entry['proof_origin']={'kind':'FRESH_CURRENT_ACTION_TRANSFER','fresh_transfer_performed':True,'timing_origin':'CURRENT_ACTION_TRANSFER_ONLY'}
    for name,value in [(str(index)+'.STARTED.json',row),(str(index)+'.DONE.json',entry),(str(index)+'.SPOOL_REMOVED.json',{'encoded_sha256':proof['verified_encoded_sha256']})]:m.docs[tx+'/'+name]=value;outputs.append(m.reference(self.r,self.r/(tx+'/'+name)))
   entries.append(entry)
  m.docs['outer']=plan;pr=m.reference(self.r,self.r/'outer');tool=m.reference(self.r,Path(c.__file__).resolve());preserve_review={'status':'ROOT_APPROVED_EXACT_MAIN38CA_CONTINUATION_PRESERVE','outer_plan_sha256':m.sha(c.encoded(plan)),'tool_ref':tool};m.docs['preserve-review']=preserve_review;rr=m.reference(self.r,self.r/'preserve-review');m.docs[tx+'/INTENT.json']={'operation':'EXACT_MAIN38CA_CONTINUATION_ONLY','outer_plan':plan,'review':preserve_review};m.docs[tx+'/TERMINAL.json']={'status':c.SUCCESS,'total':1643,'historical_count':928,'fresh_count':715,'outer_plan_sha256':m.sha(c.encoded(plan)),'proofs':entries,'aws_identity':{'account':m.ACCOUNT}};pref=m.reference(self.r,self.r/(tx+'/TERMINAL.json'));outputs.append(pref);aid='a'*32;t={'action_id':aid,'status':'SUCCEEDED','exit_code':0,'schema_version':3,'operation':'engineering-command','cwd':str(self.r),'started_utc_ns':1,'completed_utc_ns':2,'argv':c.command(self.r,pr,rr,tx,'python'),'inputs':c.action_inputs(self.r,plan,pr,rr),'outputs':outputs};m.docs['evidence/actions/'+aid+'/terminal.json']=t;m.docs['evidence/actions/'+aid+'/started.json']=dict(t,status='STARTED');ar=m.reference(self.r,self.r/('evidence/actions/'+aid+'/terminal.json'));review={'status':'ROOT_APPROVED_EXACT_MAIN38CA_CONTINUATION_RECLAIM','tool_ref':tool,'outer_plan_sha256':m.sha(c.encoded(plan)),'plan_ref':pr,'preservation_terminal_ref':pref,'preservation_action_terminal_ref':ar,'preserve_review_ref':rr}
  with patch.object(c,'check',return_value={'rows':rows}):self.assertEqual(len(c.validate_complete(self.r,m,self.g,plan,pref,review)['rows']),1643)
  # Carry may never be relabelled a fresh transfer, even with new refs rehashed.
  entries[0]['proof_origin']['fresh_transfer_performed']=True;newpref=m.reference(self.r,self.r/(tx+'/TERMINAL.json'));t['outputs']=[newpref if r==pref else r for r in t['outputs']];review['preservation_terminal_ref']=newpref;review['preservation_action_terminal_ref']=m.reference(self.r,self.r/('evidence/actions/'+aid+'/terminal.json'))
  with patch.object(c,'check',return_value={'rows':rows}),self.assertRaisesRegex(ValueError,'HISTORICAL_ORIGIN_CHANGED'):c.validate_complete(self.r,m,self.g,plan,newpref,review)
if __name__=='__main__':unittest.main()
