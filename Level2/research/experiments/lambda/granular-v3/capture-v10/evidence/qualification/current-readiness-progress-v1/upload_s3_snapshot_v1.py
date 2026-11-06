"""Put one bounded readiness snapshot and stream-verify the complete S3 bytes."""
from pathlib import Path
import json,hashlib,base64,sys,datetime
import boto3
from botocore.config import Config
root=Path(__file__).resolve().parents[3];sys.path.insert(0,str(root/'python'))
from actions import atomic_create_json,digest
here=Path(__file__).parent/'s3-snapshot-v1';d=json.loads((here/'descriptor.json').read_bytes());archive=root/d['archive_path'];proof=here/'s3-full-readback-v1.json';assert not proof.exists()
assert d['archive_sha256']==digest(archive)=='e5765a11e36e25b24216a08f04f8b2613958ff81ddaeee79386c896f16e93df7'and archive.stat().st_size==d['archive_bytes']==7457685
assert d['bucket']=='harsh-lambda-full-v1-356764711652'and d['expected_bucket_owner']=='356764711652'and d['key']=='campaigns/lambda-granular-v3-capture-r10/qualification/current-runtime99-readiness-snapshot-v1/'+d['archive_sha256']+'/snapshot.tar.gz'
cfg=Config(connect_timeout=5,read_timeout=30,retries={'total_max_attempts':1});session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1');caller=session.client('sts',config=cfg).get_caller_identity();assert caller['Account']=='356764711652'and caller['Arn']=='arn:aws:iam::356764711652:user/harsh'
s3=session.client('s3',config=cfg);checksum=base64.b64encode(bytes.fromhex(d['archive_sha256'])).decode()
with archive.open('rb')as body:
 put=s3.put_object(Bucket=d['bucket'],Key=d['key'],Body=body,ContentLength=d['archive_bytes'],ExpectedBucketOwner=d['expected_bucket_owner'],IfNoneMatch='*',ChecksumAlgorithm='SHA256',ChecksumSHA256=checksum,ContentType='application/gzip',Metadata={'campaign-id':'lambda-granular-v3-capture-r10','schema-version':'bounded-runtime99-readiness-snapshot-v1','manifest-sha256':d['manifest_sha256']})
get=s3.get_object(Bucket=d['bucket'],Key=d['key'],ExpectedBucketOwner=d['expected_bucket_owner'],IfMatch=put['ETag'],ChecksumMode='ENABLED');assert get['ContentLength']==d['archive_bytes']and get.get('ChecksumSHA256')==checksum
h=hashlib.sha256();n=0
try:
 for b in iter(lambda:get['Body'].read(1024**2),b''):
  n+=len(b);assert n<=d['archive_bytes'];h.update(b)
finally:get['Body'].close()
assert n==d['archive_bytes']and h.hexdigest()==d['archive_sha256']
result={'schema':'bounded-runtime99-readiness-snapshot-full-readback-v1','status':'S3_PUT_AND_COMPLETE_STREAMING_GET_SHA256_VERIFIED','verified_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'bucket':d['bucket'],'key':d['key'],'bytes':n,'sha256':h.hexdigest(),'server_checksum_sha256':get['ChecksumSHA256'],'etag':get['ETag'],'put_request_id':put['ResponseMetadata']['RequestId'],'get_request_id':get['ResponseMetadata']['RequestId'],'version_id':get.get('VersionId'),'files':79,'maximum_puts':1,'maximum_gets':1,'scientific_queries_invoked':0,'reserve_opened':False,'whole_project_archive_claimed':False}
atomic_create_json(proof,result);print(json.dumps(result,sort_keys=True))
