"""Preserve only this qualified controller revision; no Lambda or reserve access."""
from pathlib import Path
import io,json,hashlib,tarfile,gzip,boto3,time
from botocore.config import Config
from botocore.exceptions import ClientError
P=Path(__file__).resolve().parent;ROOT=P.parents[1]
binding=json.loads((P/'approved-working-source-binding-v2.json').read_bytes())
paths=['evidence/source/freeze.json','evidence/build/manifest.json','evidence/actions/9e9b5c455c3c4c18821e6d68373c7626/terminal.json']
paths += [r['path'] for r in binding['production_refs']+binding['owner_approval_refs']]
paths += [str((P/n).relative_to(ROOT)) for n in ['approved-working-source-binding-v2.json','combined-controller-review-v1.json']]
for name in ['python-tests','rust-tests','telemetry-fixed-heap-tests','telemetry-shared-ring-tests','recorder-tests']:
 paths += ['evidence/actions/9e9b5c455c3c4c18821e6d68373c7626/'+name+suffix for suffix in ['-exit.json','.stdout.log','.stderr.log']]
for ref in binding['production_refs']+binding['owner_approval_refs']:
 if hashlib.sha256((ROOT/ref['path']).read_bytes()).hexdigest()!=ref['sha256']:raise ValueError('source or approval changed')
proof=json.loads((ROOT/paths[2]).read_bytes())
if proof['status']!='SUCCEEDED':raise ValueError('qualification did not pass')
rawtar=io.BytesIO();refs=[]
with tarfile.open(fileobj=rawtar,mode='w') as tar:
 for relative in sorted(set(paths)):
  part=Path(relative);path=ROOT/part
  if part.is_absolute() or '..' in part.parts or any('reserve' in x.lower() or 'sealed' in x.lower() for x in part.parts) or path.resolve()!=path or not path.is_file():raise ValueError('unsafe archive member')
  raw=path.read_bytes();refs.append({'path':relative,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()});info=tarfile.TarInfo(relative);info.size=len(raw);info.mtime=0;tar.addfile(info,io.BytesIO(raw))
packed=gzip.compress(rawtar.getvalue(),mtime=0);sha=hashlib.sha256(packed).hexdigest();cfg=Config(connect_timeout=5,read_timeout=60,tcp_keepalive=True,retries={'total_max_attempts':1});session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
if session.client('sts',config=cfg).get_caller_identity()['Account']!='356764711652':raise ValueError('AWS account mismatch')
s3=session.client('s3',config=cfg);bucket='harsh-lambda-full-v1-356764711652';key='campaigns/lambda-granular-v3-capture-r10/engineering/settled-engine-memory-e39203c5-v1/qualified-controller/'+sha+'/approved-source-v1.tar.gz'
local={'bucket':bucket,'key':key,'bytes':len(packed),'sha256':sha,'status':'LOCAL_BUNDLE_IDENTITY_NOT_REMOTE_VERIFICATION'}
(P/'qualified-source-local-bundle-v1.json').write_text(json.dumps(local,indent=2)+'\n')
try:
 head=s3.head_object(Bucket=bucket,Key=key)
 if head['ContentLength']!=len(packed) or head.get('Metadata',{}).get('sha256')!=sha:raise ValueError('existing remote bundle metadata changed')
except ClientError as error:
 if error.response.get('ResponseMetadata',{}).get('HTTPStatusCode')!=404:raise
 s3.put_object(Bucket=bucket,Key=key,Body=packed,IfNoneMatch='*',Metadata={'sha256':sha})
 head=s3.head_object(Bucket=bucket,Key=key)
print(json.dumps({'status':'READBACK_STARTING','sha256':sha,'bytes':len(packed)}),flush=True)
remote=None;read_failures=[]
for attempt in range(1,4):
 response=s3.get_object(Bucket=bucket,Key=key,IfMatch=head['ETag']);body=response['Body'];chunks=[];size=0;deadline=time.monotonic()+180
 try:
  while True:
   if time.monotonic()>deadline:raise TimeoutError('bounded readback deadline')
   chunk=body.read(min(65536,len(packed)+1-size))
   if not chunk:break
   size+=len(chunk);chunks.append(chunk)
   if size>len(packed):raise ValueError('remote bundle larger than expected')
  remote=b''.join(chunks)
  if len(remote)!=len(packed) or hashlib.sha256(remote).hexdigest()!=sha:raise ValueError('remote archive mismatch')
  break
 except (TimeoutError, __import__('botocore.exceptions',fromlist=['ReadTimeoutError']).ReadTimeoutError, __import__('botocore.exceptions',fromlist=['ResponseStreamingError']).ResponseStreamingError) as error:
  read_failures.append({'attempt':attempt,'exception':type(error).__name__,'bytes_received':size});print(json.dumps(read_failures[-1]),flush=True)
  if attempt==3:raise
 finally:body.close()
with tarfile.open(fileobj=io.BytesIO(gzip.decompress(remote)),mode='r:') as tar:
 members=tar.getmembers()
 if [m.name for m in members]!=[r['path'] for r in refs]:raise ValueError('member set changed')
 for member,ref in zip(members,refs):
  content=tar.extractfile(member).read()
  if len(content)!=ref['bytes'] or hashlib.sha256(content).hexdigest()!=ref['sha256']:raise ValueError('decoded member mismatch')
result={'status':'QUALIFIED_CONTROLLER_SOURCE_FULL_GET_AND_DECODE_SHA_VERIFIED','bucket':bucket,'key':key,'bytes':len(packed),'sha256':sha,'members':refs,'readback_transport_failures':read_failures,'query_invoked':False,'reserve_accessed':False,'scope':'Exact qualified controller revision, owner decisions and test proof only; not full campaign archive closure or deployed admission'}
with (P/'qualified-source-remote-preservation-v1.json').open('x') as f:json.dump(result,f,indent=2);f.write('\n')
print(json.dumps({'status':result['status'],'members':len(refs),'bytes':len(packed),'sha256':sha}))
