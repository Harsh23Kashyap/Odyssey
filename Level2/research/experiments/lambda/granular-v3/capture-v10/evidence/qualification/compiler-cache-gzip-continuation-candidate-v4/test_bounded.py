import copy,fnmatch,hashlib,importlib.util,io,json,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('bounded',HERE/'operations.py');ops=importlib.util.module_from_spec(s);s.loader.exec_module(ops)
s=importlib.util.spec_from_file_location('successor',HERE/'continue_cache.py');v=importlib.util.module_from_spec(s);s.loader.exec_module(v)
s=importlib.util.spec_from_file_location('legacy',v.ROOT/v.LEGACY);old=importlib.util.module_from_spec(s);s.loader.exec_module(old)
class ConnectionClosedError(Exception):response=None
Transport=ConnectionClosedError
class Missing(Exception):response={'ResponseMetadata':{'HTTPStatusCode':404,'RequestId':'missing','RetryAttempts':0}}
class Client:
 def __init__(self,bodies,puts=()):self.bodies=list(bodies);self.puts=list(puts);self.put_count=0;self.get_count=0;self.streams=[]
 def put_object(self,**kwargs):
  self.put_count+=1;decision=self.puts.pop(0)if self.puts else None
  if decision:raise decision
  return {'ResponseMetadata':{'HTTPStatusCode':200,'RequestId':'put'+str(self.put_count),'RetryAttempts':0},'ChecksumSHA256':kwargs['ChecksumSHA256']}
 def get_object(self,**kwargs):
  self.get_count+=1;value=self.bodies.pop(0)
  if isinstance(value,Exception):raise value
  body=io.BytesIO(value);self.streams.append(body);return {'Body':body,'ContentLength':self.expected_length,'ResponseMetadata':{'HTTPStatusCode':200,'RequestId':'get'+str(self.get_count),'RetryAttempts':0}}
class Tests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.r=Path(self.t.name).resolve();self.m,self.g=old.deps(old.ROOT);self.raw=b'original'*100;self.p=self.r/'body';self.p.write_bytes(self.raw);self.row={'path':'body','bytes':len(self.raw),'sha256':old.digest(self.p),'stat':self.m.metadata(self.p)};self.spool=self.r/'stage.gz';self.encoding=self.g.compress_one(self.r,self.m,self.row,self.spool);self.gz=self.spool.read_bytes();self.remote={'bucket':self.m.BUCKET,'key':self.m.PREFIX+'gzip-v1/'+self.row['sha256']+'/'+self.encoding['sha256']+'.gz','bytes':len(self.gz),'sha256':self.encoding['sha256']};self.tx=self.r/'new';self.tx.mkdir()
 def transfer(self,client,budget=None):
  client.expected_length=len(self.gz);p=ops.transfer(client,self.m,self.g,old,self.row,self.spool,self.remote,1049,self.tx,self.r,budget or ops.Budget(6));p.update(path='body',encoding=self.encoding);return p
 def outputs(self):return[self.m.reference(self.r,p)for p in self.tx.glob('*.json')]
 def test_unknown_put_then_full_get_success_no_fake_putid(self):
  client=Client([self.gz],[Transport('secret transport text')]);p=self.transfer(client);self.assertEqual(p['status'],'PUT_UNKNOWN_OBJECT_FULL_GET_VERIFIED');self.assertIsNone(p['put']['request_id']);self.assertEqual(p['restore']['request_id'],'get1');self.assertEqual((p['put_attempts'],p['get_attempts']),(1,1));v.fresh_valid(self.m,self.row,p);ids=v.validate_operations(self.r,self.m,{'index':1049,'proof':p},self.outputs(),'new');self.assertEqual(ids,[1,2]);self.assertTrue(all(s.closed for s in client.streams));self.assertNotIn('secret transport text',''.join(p.read_text()for p in self.tx.glob('*.json')))
 def test_partial_get_restarts_zero_and_records_failed_bytes(self):
  client=Client([self.gz[:5],self.gz]);p=self.transfer(client);self.assertEqual((client.put_count,client.get_count),(1,2));failed=json.loads((self.tx/'1049.GET.1.OUTCOME.json').read_bytes());self.assertEqual(failed['status'],'FAILED');self.assertEqual(failed['get_observation']['bytes_returned'],5);self.assertTrue(failed['get_observation']['close_completed']);v.validate_operations(self.r,self.m,{'index':1049,'proof':p},self.outputs(),'new')
 def test_notfound_causes_new_conditional_put_without_get_reset(self):
  client=Client([Missing(),self.gz],[Transport(),None]);p=self.transfer(client);self.assertEqual((p['put_attempts'],p['get_attempts']),(2,2));self.assertEqual(p['put']['request_id'],'put2');v.validate_operations(self.r,self.m,{'index':1049,'proof':p},self.outputs(),'new')
 def test_exhausted_leaves_prefix_spool_and_all_failures(self):
  client=Client([Transport(),Transport(),Transport()],[Transport()])
  with self.assertRaisesRegex(RuntimeError,'BOUNDED_OBJECT'):self.transfer(client)
  self.assertEqual((client.put_count,client.get_count),(1,3));self.assertEqual(len(list(self.tx.glob('*.STARTED.json'))),4);self.assertEqual(len(list(self.tx.glob('*.OUTCOME.json'))),4);self.assertTrue(self.spool.exists());self.assertEqual(self.p.read_bytes(),self.raw)
 def test_global_cap_before_next_sdk_call(self):
  client=Client([self.gz]);client.expected_length=len(self.gz)
  with self.assertRaisesRegex(RuntimeError,'BUDGET'):self.transfer(client,ops.Budget(1))
  self.assertEqual((client.put_count,client.get_count),(1,0))
 def test_corrupt_body_does_not_retry_integrity_error(self):
  client=Client([b'x'*len(self.gz)])
  with self.assertRaises(Exception):self.transfer(client)
  self.assertEqual(client.get_count,1);self.assertTrue(client.streams[0].closed)
 def test_unknown_put_fabricated_id_rejected(self):
  p=self.transfer(Client([self.gz],[Transport()]));p['put']['request_id']='fabricated'
  with self.assertRaisesRegex(ValueError,'FABRICATED'):v.fresh_valid(self.m,self.row,p)
 def test_operation_ref_or_observation_tamper_refused(self):
  p=self.transfer(Client([self.gz]));outputs=self.outputs();q=self.tx/'1049.GET.1.OUTCOME.json';data=json.loads(q.read_bytes());data['get_observation']['bytes_returned']=0;q.write_bytes(v.enc(data))
  with self.assertRaises(ValueError):v.validate_operations(self.r,self.m,{'index':1049,'proof':p},outputs,'new')
 def test_three404_caps_total_threeputs_threegets(self):
  client=Client([Missing(),Missing(),Missing()])
  with self.assertRaisesRegex(RuntimeError,'BOUNDED_OBJECT'):self.transfer(client)
  self.assertEqual((client.put_count,client.get_count),(3,3))
 def test_nontransient_put_get_and_decoder_runtime_abort_after_receipt(self):
  class Denied(Exception):response={'ResponseMetadata':{'HTTPStatusCode':403,'RequestId':'denied','RetryAttempts':0}}
  client=Client([self.gz],[Denied()])
  with self.assertRaises(Denied):self.transfer(client)
  self.assertEqual((client.put_count,client.get_count),(1,0));self.assertTrue((self.tx/'1049.PUT.1.OUTCOME.json').exists())
  # New object namespace avoids receipt overwrite; independent fatal GET case.
  self.tx=self.r/'denied-get';self.tx.mkdir();client=Client([Denied()])
  with self.assertRaises(Denied):self.transfer(client)
  self.assertEqual(client.get_count,1);self.assertTrue((self.tx/'1049.GET.1.OUTCOME.json').exists())
  self.tx=self.r/'decoder-fatal';self.tx.mkdir();client=Client([self.gz])
  from unittest.mock import patch
  with patch.object(self.g,'decoded_get',side_effect=RuntimeError('DECODER_FATAL_FIXTURE')),self.assertRaisesRegex(RuntimeError,'DECODER_FATAL'):self.transfer(client)
  self.assertTrue((self.tx/'1049.GET.1.OUTCOME.json').exists())
 def test_success_get_retains_actual_response_metadata(self):
  p=self.transfer(Client([self.gz]));o=json.loads((self.tx/'1049.GET.1.OUTCOME.json').read_bytes());self.assertEqual(o['http_status'],200);self.assertEqual(o['sdk_retry_attempts'],o['get_observation']['sdk_retry_attempts']);self.assertEqual(o['request_id'],p['restore']['request_id'])
 def test_put_metadata_is_observed_and_missing_retry_is_fatal(self):
  client=Client([self.gz]);p=self.transfer(client);o=json.loads((self.tx/'1049.PUT.1.OUTCOME.json').read_bytes());self.assertEqual(o['http_status'],o['put_observation']['http_status']);self.assertEqual(o['sdk_retry_attempts'],o['put_observation']['sdk_retry_attempts']);self.assertEqual(o['request_id'],o['put_observation']['request_id'])
  class MissingRetry(Client):
   def put_object(self,**kw):
    r=super().put_object(**kw);r['ResponseMetadata'].pop('RetryAttempts');return r
  self.tx=self.r/'missing-retry';self.tx.mkdir();client=MissingRetry([self.gz])
  with self.assertRaisesRegex(RuntimeError,'PUT_METADATA'):self.transfer(client)
  o=json.loads((self.tx/'1049.PUT.1.OUTCOME.json').read_bytes());self.assertEqual(o['status'],'FAILED');self.assertIsNone(o['sdk_retry_attempts']);self.assertEqual(o['http_status'],200);self.assertEqual(client.get_count,0)
 def test_put_observed_retry_nonzero_aborts_no_get(self):
  class Retried(Client):
   def put_object(self,**kw):
    r=super().put_object(**kw);r['ResponseMetadata']['RetryAttempts']=1;return r
  client=Retried([self.gz])
  with self.assertRaises(RuntimeError):self.transfer(client)
  self.assertEqual(client.get_count,0);o=json.loads((self.tx/'1049.PUT.1.OUTCOME.json').read_bytes());self.assertEqual(o['sdk_retry_attempts'],1)
 def test_get_missing_retry_metadata_is_failed_not_success(self):
  class MissingRetry(Client):
   def get_object(self,**kw):
    r=super().get_object(**kw);r['ResponseMetadata'].pop('RetryAttempts');return r
  client=MissingRetry([self.gz])
  with self.assertRaisesRegex(RuntimeError,'GET_METADATA'):self.transfer(client)
  o=json.loads((self.tx/'1049.GET.1.OUTCOME.json').read_bytes());self.assertEqual(o['status'],'FAILED');self.assertIsNone(o['sdk_retry_attempts']);self.assertEqual(o['http_status'],200);self.assertEqual(o['request_id'],'get1');self.assertEqual(client.get_count,1);self.assertTrue(client.streams[0].closed)
 def test_get_nonzero_retry_metadata_aborts(self):
  class Retried(Client):
   def get_object(self,**kw):
    r=super().get_object(**kw);r['ResponseMetadata']['RetryAttempts']=1;return r
  client=Retried([self.gz])
  with self.assertRaises(RuntimeError):self.transfer(client)
  o=json.loads((self.tx/'1049.GET.1.OUTCOME.json').read_bytes());self.assertEqual(o['status'],'FAILED');self.assertEqual(o['sdk_retry_attempts'],1);self.assertEqual(client.get_count,1);self.assertTrue(client.streams[0].closed)
 def test_all1049_mixed_historical_origins_and_tamper(self):
  # Metadata-only in-memory prefix fixture; no real failed transaction is read.
  class Node:
   def __init__(me,key,base):me.key=key;me.base=base
   def glob(me,pattern):return[Path(k)for k in me.base.docs if str(Path(k).parent)==me.key and fnmatch.fnmatch(Path(k).name,pattern)]
   def __truediv__(me,name):return Node(me.key+'/'+name,me.base)
   def exists(me):return me.key in me.base.docs
  class Base:
   BUCKET=self.m.BUCKET;PREFIX=self.m.PREFIX;MAX_OBJECT=self.m.MAX_OBJECT
   def __init__(me):me.docs={}
   def safe(me,root,path):return Node(path,me)if path==v.ED_TX else root/path
   def reference(me,root,path):
    key=str(path.relative_to(root));raw=v.enc(me.docs[key]);return {'path':key,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
   def checked(me,root,ref):
    raw=v.enc(me.docs[ref['path']]);v.need(len(raw)==ref['bytes']and hashlib.sha256(raw).hexdigest()==ref['sha256'],'FIXTURE_REF');return raw
  m=Base();legacy={'failed_action_ref':{'path':'old38-failed'},'carry':[]};rows=[];m.docs['evidence/actions/'+v.ED+'/terminal.json']={'status':'FAILED'}
  proto=self.g.decoded_get(ClientForGet(self.gz),self.m,self.remote,self.row);proto.update(path='body',encoding=self.encoding,put={'status':'CONDITIONAL_PUT_HTTP200','request_id':'put'})
  for index in range(1643):
   row=dict(self.row,path='body'+str(index));rows.append(row)
   if index>=1050:continue
   if index>=928:m.docs[v.ED_TX+'/'+str(index)+'.STARTED.json']=row
   if index==1049:continue
   proof=copy.deepcopy(proto);proof['path']=row['path']
   if index<928:
    key='original/'+str(index);m.docs[key]=proof;item={'index':index,'started_ref':{'path':'old-start'+str(index)},'done_ref':m.reference(self.r,self.r/key),'spool_removed_ref':{'path':'old-remove'+str(index)}};legacy['carry'].append(item);entry={'index':index,'proof':proof,'proof_origin':old.origin(legacy,item)};m.docs[v.ED_TX+'/'+str(index)+'.CARRY.json']=entry
   else:
    m.docs[v.ED_TX+'/'+str(index)+'.DONE.json']={'index':index,'proof':proof,'proof_origin':{'kind':'FRESH_CURRENT_ACTION_TRANSFER','fresh_transfer_performed':True,'timing_origin':'CURRENT_ACTION_TRANSFER_ONLY'}};m.docs[v.ED_TX+'/'+str(index)+'.SPOOL_REMOVED.json']={'encoded_sha256':proof['verified_encoded_sha256']}
  m.docs[v.ED_TX+'/1049.gz']='retained-unverified-spool';items=v.historical(self.r,m,old,legacy,{'rows':rows});self.assertEqual(len(items),1049);self.assertTrue(all(not x['origin']['fresh_transfer_performed']for x in items));self.assertEqual(sum(x['origin']['timing_origin'].startswith('38CA')for x in items),928);self.assertEqual(sum(x['origin']['timing_origin'].startswith('ED318')for x in items),121)
  m.docs[v.ED_TX+'/928.DONE.json']['proof_origin']['fresh_transfer_performed']=False
  with self.assertRaisesRegex(ValueError,'ED_FRESH_HISTORY_JOIN'):v.historical(self.r,m,old,legacy,{'rows':rows})
class ClientForGet:
 def __init__(self,body):self.body=body
 def get_object(self,**kw):return {'Body':io.BytesIO(self.body),'ContentLength':len(self.body),'ResponseMetadata':{'HTTPStatusCode':200,'RequestId':'fixture-get','RetryAttempts':0}}
if __name__=='__main__':unittest.main()
