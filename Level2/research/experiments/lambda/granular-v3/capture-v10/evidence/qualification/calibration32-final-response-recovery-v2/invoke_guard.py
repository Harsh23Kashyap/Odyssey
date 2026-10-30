"""One charged, newly named auditor Invoke; no worker or existing session replay."""
import json,threading,uuid
OLD_SESSION='7346ad8c-becf-41c2-ba88-8ee266176464'
def need(ok,code):
 if not ok:raise ValueError(code)
class InvokeGuard:
 def __init__(self,binding,before_ids,rows,budget_check,journal):
  self.binding=binding;self.before_ids=set(before_ids);self.rows=rows;self.budget_check=budget_check;self.journal=journal;self.lock=threading.Lock();self.used=None
 def invoke(self,original,**kwargs):
  need(set(kwargs)=={'FunctionName','InvocationType','Payload'} and kwargs['FunctionName']==self.binding['function_arn'] and kwargs['FunctionName'].endswith(':'+str(self.binding['version'])) and kwargs['InvocationType']=='RequestResponse','ONLY_QUALIFIED_AUDITOR_INVOKE_ALLOWED')
  need(isinstance(kwargs['Payload'],(bytes,bytearray)),'AUDITOR_PAYLOAD_BYTES_REQUIRED');payload=json.loads(kwargs['Payload']);need(isinstance(payload,dict) and set(payload)=={'session_id'},'AUDITOR_SESSION_PAYLOAD_ONLY');sid=payload['session_id'];need(isinstance(sid,str) and str(uuid.UUID(sid))==sid and sid!=OLD_SESSION and sid not in self.before_ids,'FRESH_SESSION_ID_REQUIRED')
  with self.lock:
   need(self.used is None,'AUDITOR_INVOKE_ALREADY_ATTEMPTED_NO_RETRY');records=self.rows();new=[r for r in records if r.get('record_type')=='DISPATCH' and r.get('attempt_id') not in self.before_ids]
   need(len(new)==1 and new[0].get('attempt_id')==sid,'EXACT_ONE_CHARGED_AUDITOR_DISPATCH_REQUIRED');row=new[0]
   need(row.get('charge')=='CONSUMED_NO_REFUND' and row.get('function_arn')==self.binding['function_arn'] and row.get('published_function_version')==str(self.binding['version']) and row.get('package_sha256')==self.binding['code_sha256'] and row.get('source_manifest_sha256')==self.binding['source_sha256'],'CHARGED_AUDITOR_IDENTITY_CHANGED')
   need(not any(r.get('record_type') in ('OUTCOME','RESOLUTION') and (r.get('session_id') or r.get('attempt_id'))==sid for r in records),'AUDITOR_ALREADY_TERMINAL')
   need(original.meta.config.retries.get('total_max_attempts')==1,'SDK_INVOKE_RETRIES_MUST_BE_ONE');self.budget_check();self.used=sid;self.journal({'event':'EXACT_CHARGED_AUDITOR_INVOKE','session_id':sid,'function_arn':self.binding['function_arn'],'worker_invocations':0,'max_new_auditor_invokes':1})
  return original.invoke(**kwargs)
class LambdaProxy:
 def __init__(self,original,guard):self.original=original;self.guard=guard
 def invoke(self,**kw):return self.guard.invoke(self.original,**kw)
 def __getattr__(self,name):
  need(name in ('meta','get_function_configuration','get_function'),'LAMBDA_OPERATION_FORBIDDEN:'+name);return getattr(self.original,name)
class SessionProxy:
 def __init__(self,original,guard):self.original=original;self.guard=guard
 def client(self,name,*args,**kwargs):
  client=self.original.client(name,*args,**kwargs);return LambdaProxy(client,self.guard) if name=='lambda' else client
 def __getattr__(self,name):return getattr(self.original,name)
