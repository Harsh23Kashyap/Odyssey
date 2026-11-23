"""Preserve only this qualified controller revision; no Lambda or reserve access."""
from pathlib import Path
import io,json,hashlib,tarfile,gzip,boto3,time
from botocore.config import Config
from botocore.exceptions import ClientError
P=Path(__file__).resolve().parent;ROOT=P.parents[1]
binding=json.loads((ROOT/'Q/settled-engine-memory-e39203c5-v1/approved-working-source-binding-v2.json').read_bytes())
installation=json.loads((P/'installation-v1.json').read_bytes())
sys=__import__('sys');sys.path.insert(0,str(ROOT/'python'))
from combined_allocation_qualification import source_rows
frozen=source_rows(json.loads((ROOT/'evidence/source/freeze.json').read_bytes()))
for ref in binding['production_refs']:
 ref['sha256']=frozen[ref['path']]['sha256']
binding['production_refs'] += [{'path':path,'sha256':sha} for path,sha in installation['changed_sources'].items() if path not in {ref['path'] for ref in binding['production_refs']}]
paths=['evidence/source/freeze.json','evidence/build/manifest.json','evidence/actions/949e418eec1e4c368edb49ef5e0df563/terminal.json']
paths += [r['path'] for r in binding['production_refs']+binding['owner_approval_refs']]
paths += [str((P/n).relative_to(ROOT)) for n in ['installation-v1.json','combined-controller-review-v1.json','qualification-passed-v1.json','qualification-failure-assessment-v1.json','review-v2.json']]
for name in ['python-tests','rust-tests','telemetry-fixed-heap-tests','telemetry-shared-ring-tests','recorder-tests']:
 paths += ['evidence/actions/949e418eec1e4c368edb49ef5e0df563/'+name+suffix for suffix in ['-exit.json','.stdout.log','.stderr.log']]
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
s3=session.client('s3',config=cfg);bucket='harsh-lambda-full-v1-356764711652';key='campaigns/lambda-granular-v3-capture-r10/engineering/fresh-budget-ledger-cache-performance-v1/qualified-controller/'+sha+'/approved-source-v1.tar.gz'
local={'bucket':bucket,'key':key,'bytes':len(packed),'sha256':sha,'status':'LOCAL_BUNDLE_IDENTITY_NOT_REMOTE_VERIFICATION'}
(P/'qualified-source-local-bundle-v1.json').write_text(json.dumps(local,indent=2)+'\n')
try:
 head=s3.head_object(Bucket=bucket,Key=key)
 if head['ContentLength']!=len(packed) or head.get('Metadata',{}).get('sha256')!=sha:raise ValueError('existing remote bundle metadata changed')
except ClientError as error:
 if error.response.get('ResponseMetadata',{}).get('HTTPStatusCode')!=404:raise
 s3.put_object(Bucket=bucket,Key=key,Body=packed,IfNoneMatch='*',Metadata={'sha256':sha})
 head=s3.head_object(Bucket=bucket,Key=key)
result={**local,'status':'UPLOADED_HEAD_MATCHED_PENDING_FULL_BYTE_VERIFICATION','etag':head['ETag'],'members':refs,'query_invoked':False,'reserve_accessed':False}
with (P/'qualified-source-upload-v1.json').open('x') as f:json.dump(result,f,indent=2);f.write('\n')
print(json.dumps({'status':result['status'],'members':len(refs),'bytes':len(packed),'sha256':sha}))
