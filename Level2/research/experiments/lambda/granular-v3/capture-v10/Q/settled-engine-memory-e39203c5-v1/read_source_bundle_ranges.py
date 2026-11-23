"""Read all bytes of the already-uploaded qualified source bundle; no mutations."""
from pathlib import Path
import json,io,hashlib,gzip,tarfile,time,boto3
from botocore.config import Config
P=Path(__file__).resolve().parent;ROOT=P.parents[1];local=json.loads((P/'qualified-source-local-bundle-v1.json').read_bytes());cfg=Config(connect_timeout=5,read_timeout=15,retries={'total_max_attempts':1},tcp_keepalive=True);session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
if session.client('sts',config=cfg).get_caller_identity()['Account']!='356764711652':raise ValueError('wrong account')
s3=session.client('s3',config=cfg);head=s3.head_object(Bucket=local['bucket'],Key=local['key'])
if head['ContentLength']!=local['bytes'] or head.get('Metadata',{}).get('sha256')!=local['sha256']:raise ValueError('remote identity mismatch')
chunks=[];ranges=[];deadline=time.monotonic()+180
for start in range(0,local['bytes'],65536):
 if time.monotonic()>deadline:raise TimeoutError('range readback deadline')
 end=min(local['bytes']-1,start+65535);response=s3.get_object(Bucket=local['bucket'],Key=local['key'],IfMatch=head['ETag'],Range=f'bytes={start}-{end}');body=response['Body']
 try:
  if response['ResponseMetadata']['HTTPStatusCode']!=206 or response['ContentRange']!=f"bytes {start}-{end}/{local['bytes']}" or response['ETag']!=head['ETag']:raise ValueError('range identity changed')
  raw=body.read(end-start+2)
 finally:body.close()
 if len(raw)!=end-start+1:raise ValueError('range truncated')
 chunks.append(raw);ranges.append({'start':start,'end':end,'sha256':hashlib.sha256(raw).hexdigest()})
 if len(ranges)%10==0:print('VERIFIED_RANGES',len(ranges),flush=True)
packed=b''.join(chunks)
if len(packed)!=local['bytes'] or hashlib.sha256(packed).hexdigest()!=local['sha256']:raise ValueError('assembled archive mismatch')
refs=[]
with tarfile.open(fileobj=io.BytesIO(gzip.decompress(packed)),mode='r:') as tar:
 for member in tar.getmembers():
  relative=Path(member.name);path=ROOT/relative
  if relative.is_absolute() or '..' in relative.parts or any('reserve' in x.lower() or 'sealed' in x.lower() for x in relative.parts) or not member.isfile() or path.resolve()!=path or not path.is_file():raise ValueError('unexpected member')
  raw=tar.extractfile(member).read();sha=hashlib.sha256(raw).hexdigest()
  if raw!=path.read_bytes():raise ValueError('member differs from qualified local bytes')
  refs.append({'path':member.name,'bytes':len(raw),'sha256':sha})
result={'status':'QUALIFIED_SOURCE_ALL_CONDITIONAL_RANGE_BYTES_AND_DECODE_VERIFIED','bucket':local['bucket'],'key':local['key'],'bytes':len(packed),'sha256':local['sha256'],'etag':head['ETag'],'ranges':ranges,'members':refs,'query_invoked':False,'reserve_accessed':False,'scope':'Complete hash-verified read of this source bundle using conditional ranges; not a single full-body GET, deployed admission or whole campaign closure'}
with (P/'qualified-source-range-preservation-v1.json').open('x') as f:json.dump(result,f,indent=2);f.write('\n')
print(json.dumps({'status':result['status'],'ranges':len(ranges),'members':len(refs),'bytes':len(packed),'sha256':local['sha256']}))
