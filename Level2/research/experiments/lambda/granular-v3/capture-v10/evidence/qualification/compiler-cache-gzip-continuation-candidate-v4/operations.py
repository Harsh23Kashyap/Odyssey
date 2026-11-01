"""Bounded deliberate S3 host-maintenance attempts, never SDK/query retries."""
import time

def metadata(value):
 response=getattr(value,'response',None)if isinstance(value,BaseException)else value
 md=response.get('ResponseMetadata',{})if isinstance(response,dict)else{};md=md if isinstance(md,dict)else{}
 return {'http_status':md.get('HTTPStatusCode'),'request_id':md.get('RequestId'),'request_id_available':bool(md.get('RequestId')),'sdk_retry_attempts':md.get('RetryAttempts')}
TRANSIENT_NAMES={'ConnectionClosedError','ReadTimeoutError','ConnectTimeoutError','EndpointConnectionError','ResponseStreamingError','IncompleteRead','IncompleteReadError','ConnectionResetError','ConnectionAbortedError','BrokenPipeError','TimeoutError','ReadError','ProtocolError'}
RETRYABLE_STATUS={429,500,502,503,504}
def retryable(error,outcome,observer=None,remote=None):
 if outcome.get('http_status')in RETRYABLE_STATUS:return True
 if type(error).__name__ in TRANSIENT_NAMES:return True
 return bool(observer is not None and remote is not None and isinstance(error,ValueError)and error.args==('ENCODED_GET_SHA_OR_LENGTH',)and observer.observation['bytes_returned']<remote['bytes'])

class Body:
 def __init__(self,body,observation):self.body=body;self.o=observation
 def read(self,n):
  try:b=self.body.read(n)
  except Exception as e:
   partial=getattr(e,'partial',None)
   if isinstance(partial,bytes):self.o['partial_bytes_reported']=len(partial)
   raise
  self.o['bytes_returned']+=len(b);return b
 def close(self):
  self.o['close_attempted']=True
  try:self.body.close();self.o['close_completed']=True
  except Exception as e:self.o['close_error_type']=type(e).__name__
class Observer:
 def __init__(self,client):self.client=client;self.observation={'bytes_returned':0,'close_attempted':False,'close_completed':False,'close_error_type':None}
 def get_object(self,**request):
  try:r=self.client.get_object(**request)
  except Exception as e:self.observation.update(metadata(e));raise
  self.observation.update(metadata(r));r=dict(r)
  if r.get('Body')is not None:r['Body']=Body(r['Body'],self.observation)
  return r
class PutObserver:
 def __init__(self,client):self.client=client;self.observation={}
 def put_object(self,**request):
  try:r=self.client.put_object(**request)
  except Exception as e:self.observation.update(metadata(e));raise
  self.observation.update(metadata(r));return r

class Budget:
 def __init__(self,maximum):self.maximum=maximum;self.used=0
 def consume(self):
  if self.used>=self.maximum:raise RuntimeError('FINITE_S3_OPERATION_BUDGET_EXHAUSTED')
  self.used+=1

def transfer(client,m,g,legacy,row,spool,remote,index,tx,root,budget):
 puts=gets=0;do_put=True;put=None;refs=[];attempts=[]
 def event(op,n,call,observer=None,put_observer=None):
  budget.consume();started={'index':index,'operation':op,'attempt':n,'global_operation':budget.used,'remote':remote,'started_utc_ns':time.time_ns(),'sdk_automatic_retries_allowed':0};base=f'{index}.{op}.{n}';m.create(tx/(base+'.STARTED.json'),started);start=time.monotonic_ns()
  try:
   value=call()
   if put_observer is not None and(put_observer.observation.get('http_status')not in(200,412)or put_observer.observation.get('sdk_retry_attempts')!=0):raise RuntimeError('PUT_METADATA_MISSING_OR_RETRY')
   if observer is not None and(observer.observation.get('http_status')!=200 or observer.observation.get('sdk_retry_attempts')!=0 or not observer.observation.get('request_id')):raise RuntimeError('GET_METADATA_MISSING_OR_RETRY')
   if observer is not None and observer.observation['close_error_type']:raise RuntimeError('GET_BODY_CLOSE_FAILED')
  except Exception as e:
   outcome={'status':'FAILED','index':index,'operation':op,'attempt':n,'global_operation':budget.used,'error_type':type(e).__name__,'elapsed_ns':time.monotonic_ns()-start,**metadata(e)}
   if observer is not None:
    outcome['get_observation']=dict(observer.observation)
    for key in ('http_status','request_id','request_id_available','sdk_retry_attempts'):
     if observer.observation.get(key)is not None:outcome[key]=observer.observation[key]
   if put_observer is not None:
    outcome['put_observation']=dict(put_observer.observation)
    for key in ('http_status','request_id','request_id_available','sdk_retry_attempts'):outcome[key]=put_observer.observation.get(key)
   m.create(tx/(base+'.OUTCOME.json'),outcome);record={'started_ref':m.reference(root,tx/(base+'.STARTED.json')),'outcome_ref':m.reference(root,tx/(base+'.OUTCOME.json'))};refs.append(record);attempts.append(outcome)
   if outcome.get('sdk_retry_attempts')not in (None,0)or(observer is not None and observer.observation.get('sdk_retry_attempts')not in(None,0)):raise RuntimeError('SDK_AUTOMATIC_RETRY_OBSERVED')
   return None,e,outcome
  outcome={'status':'SUCCEEDED','index':index,'operation':op,'attempt':n,'global_operation':budget.used,'error_type':None,'elapsed_ns':time.monotonic_ns()-start,'request_id':value.get('request_id'),'request_id_available':bool(value.get('request_id'))}
  if observer is not None:
   outcome['get_observation']=dict(observer.observation)
   for key in ('http_status','request_id','request_id_available','sdk_retry_attempts'):outcome[key]=observer.observation.get(key)
  else:
   outcome['put_result']=value;outcome['put_observation']=dict(put_observer.observation)
   for key in ('http_status','request_id','request_id_available','sdk_retry_attempts'):outcome[key]=put_observer.observation.get(key)
  m.create(tx/(base+'.OUTCOME.json'),outcome);record={'started_ref':m.reference(root,tx/(base+'.STARTED.json')),'outcome_ref':m.reference(root,tx/(base+'.OUTCOME.json'))};refs.append(record);attempts.append(outcome);return value,None,outcome
 while gets<3:
  if do_put:
   if puts>=3:break
   puts+=1;put_observer=PutObserver(client);put_result,error,outcome=event('PUT',puts,lambda:legacy.conditional_put(put_observer,m,spool,remote,row),put_observer=put_observer);
   if error is not None and not retryable(error,outcome):raise error
   put=put_result if error is None else {'status':'PUT_EXECUTION_UNKNOWN','request_id':None,'error_type':type(error).__name__};do_put=False
  gets+=1;observer=Observer(client);restore,error,outcome=event('GET',gets,lambda:g.decoded_get(observer,m,remote,row),observer)
  if error is None:
   return {'status':'PUT_UNKNOWN_OBJECT_FULL_GET_VERIFIED'if put['status']=='PUT_EXECUTION_UNKNOWN'else'CONDITIONAL_PUT_OR_EXISTING_OBJECT_FULL_GET_VERIFIED','restore':restore,'put':put,'operation_refs':refs,'put_attempts':puts,'get_attempts':gets,'sdk_retry_policy':'DISABLED_DELIBERATE_HOST_RECOVERY_ONLY'}
  # A definitive404 allows another conditional PUT; partial/transport GET simply
  # restarts a complete GET from zero. The GET counter NEVER resets per PUT.
  if outcome['http_status']==404:do_put=True
  elif not retryable(error,outcome,observer,remote):raise error
 raise RuntimeError('BOUNDED_OBJECT_RECOVERY_EXHAUSTED')
