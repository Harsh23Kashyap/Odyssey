"""Only whole-object identity verification retries; no SDK/worker invocation retry."""
import copy,hashlib,json,os,pathlib,threading,time,uuid
from botocore.exceptions import ReadTimeoutError,ConnectTimeoutError,ConnectionClosedError,ResponseStreamingError,EndpointConnectionError
TRANSPORT=(ReadTimeoutError,ConnectTimeoutError,ConnectionClosedError,ResponseStreamingError,EndpointConnectionError)
DELAYS=(0.5,1.0)
class RecoveryGuardError(RuntimeError):pass
def need(ok,code):
 if not ok:raise RecoveryGuardError(code)
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
class Journal:
 def __init__(self,path):self.path=pathlib.Path(path);self.lock=threading.Lock()
 def __call__(self,event):
  raw=canonical({**event,'observed_utc_ns':time.time_ns()})+b'\n'
  with self.lock:
   with self.path.open('ab')as f:f.write(raw);f.flush();os.fsync(f.fileno())
def scoped_reference(reference,bucket,prefix,allow_confirmation=False):
 need(isinstance(reference,dict)and reference.get('bucket')==bucket,'RECOVERY_BUCKET_SCOPE')
 key=reference.get('key');need(isinstance(key,str)and key.startswith(prefix.rstrip('/')+'/')and not any('reserve'in p.lower()or('confirmation'in p.lower()and not allow_confirmation)for p in key.split('/'))and '..'not in key.split('/'),'RECOVERY_REFERENCE_PREFIX_SCOPE')
 return hashlib.sha256(canonical(reference)).hexdigest()
def wrap(original,backend,bucket,prefix,journal,sleep=time.sleep,*,allow_confirmation=False):
 need(not allow_confirmation or '/confirmation/' in prefix,'CONFIRMATION_EXACT_PREFIX_REQUIRED')
 def verified(_caller_s3,reference,destination=None):
  identity=scoped_reference(reference,bucket,prefix,allow_confirmation);call=uuid.uuid4().hex;frozen=copy.deepcopy(reference)
  for ordinal in range(1,4):
   need(reference==frozen,'RECOVERY_REFERENCE_MUTATED')
   journal({'event':'FULL_VERIFY_STARTED','call_id':call,'attempt':ordinal,'max_attempts':3,'reference_sha256':identity,'destination':str(destination)if destination is not None else None})
   try:
    result=original(backend,reference,destination)
   except BaseException as error:
    retry=isinstance(error,TRANSPORT)and ordinal<3
    journal({'event':'FULL_VERIFY_FAILED','call_id':call,'attempt':ordinal,'exception_type':type(error).__name__,'retry_allowed':retry,'reference_sha256':identity})
    if not retry:raise
    journal({'event':'FULL_VERIFY_RETRY','call_id':call,'attempt':ordinal+1,'delay_seconds':DELAYS[ordinal-1],'reference_sha256':identity});sleep(DELAYS[ordinal-1])
   else:
    need(result.get('verification')=='DOWNLOADED_FULL_OBJECT_SHA256','ORIGINAL_VERIFIER_DID_NOT_PROVE_BYTES')
    journal({'event':'FULL_VERIFY_SUCCEEDED','call_id':call,'attempt':ordinal,'reference_sha256':identity,'proof':result});return result
  raise AssertionError('unreachable')
 return verified

def explicit_backend(config,boto3_module=None):
 """Dedicated verifier S3 client; no changes to normal controller/auditor clients."""
 if boto3_module is None:import boto3 as boto3_module
 from botocore.config import Config
 aws=config['aws'];need(bool(aws.get('profile'))and bool(aws.get('region'))and isinstance(aws.get('account'),str),'RECOVERY_AWS_CONFIG')
 session=boto3_module.Session(profile_name=aws['profile'],region_name=aws['region'])
 cfg=Config(connect_timeout=10,read_timeout=30,retries={'total_max_attempts':1},s3={'addressing_style':'path'})
 sts=session.client('sts',config=cfg);need(sts.get_caller_identity().get('Account')==aws['account'],'RECOVERY_AWS_ACCOUNT_MISMATCH')
 return session.client('s3',config=cfg)
