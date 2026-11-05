"""Conditionally retain reviewed VM restoration metadata and audit its full S3 body."""
import argparse,base64,hashlib,io,json,tarfile
from pathlib import Path
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
ACCOUNT='356764711652';BUCKET='harsh-lambda-full-v1-356764711652';CAP=64*1024**2

def sha(b):return hashlib.sha256(b).hexdigest()
def read_ref(row):
 p=ROOT/row['path']
 if not p.resolve().is_relative_to(ROOT) or p.is_symlink() or not p.is_file() or p.stat().st_size>CAP:raise ValueError('UNSAFE_REF')
 b=p.read_bytes()
 if len(b)!=row['bytes'] or sha(b)!=row['sha256']:raise ValueError('REF_DRIFT')
 return b

def audit(body,expected):
 rows=[]
 with tarfile.open(fileobj=io.BytesIO(body),mode='r:gz') as tf:
  for m in tf.getmembers():
   if not m.isfile() or m.size>CAP:raise ValueError('MEMBER_TYPE_OR_SIZE')
   f=tf.extractfile(m);b=f.read(CAP+1)
   rows.append({'archive_member':m.name,'type':'file','mode':m.mode,'bytes':len(b),'sha256':sha(b)})
 if rows!=expected or sum(r['bytes'] for r in rows)>CAP:raise ValueError('MEMBER_MISMATCH')
 return rows

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--descriptor-sha256',required=True);ap.add_argument('--package-dir',choices=['package-v1','package-v2'],default='package-v1');a=ap.parse_args()
 package=HERE/a.package_dir
 dp=package/'descriptor-v1.json';raw=dp.read_bytes()
 if sha(raw)!=a.descriptor_sha256:raise ValueError('DESCRIPTOR_PIN')
 d=json.loads(raw)
 if d['schema']!='vm-cache-block-metadata-code-retention-descriptor-v1' or d['status']!='LOCAL_METADATA_CODE_RETENTION_PACKAGE_READY':raise ValueError('DESCRIPTOR_STATE')
 body=read_ref(d['archive']);manifest=read_ref(d['manifest']);local=json.loads(read_ref(d['local_member_audit']))
 if local['archive_sha256']!=sha(body) or local['archive_bytes']!=len(body):raise ValueError('LOCAL_BINDING')
 rows=audit(body,local['members'])
 if rows[0]['archive_member']!='manifest.json' or rows[0]['sha256']!=sha(manifest):raise ValueError('MANIFEST_BINDING')
 proof=package/'s3-full-readback-v1.json'
 if proof.exists():raise ValueError('EXISTING_PROOF_RECONCILE')
 cfg=Config(connect_timeout=5,read_timeout=60,retries={'total_max_attempts':1})
 session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
 who=session.client('sts',config=cfg).get_caller_identity()
 if who['Account']!=ACCOUNT or who['Arn']!='arn:aws:iam::356764711652:user/harsh':raise ValueError('IDENTITY')
 s3=session.client('s3',config=cfg,endpoint_url='https://s3.us-west-1.amazonaws.com')
 if s3.get_bucket_location(Bucket=BUCKET,ExpectedBucketOwner=ACCOUNT).get('LocationConstraint')!='us-west-1':raise ValueError('REGION')
 key='campaigns/lambda-granular-v3-capture-r10/qualification/vm-cache-block-metadata-code-retention-v1/'+sha(body)+'/metadata-code-retention-v1.tar.gz'
 args={'Bucket':BUCKET,'Key':key,'ExpectedBucketOwner':ACCOUNT};put=False
 try:head=s3.head_object(**args)
 except ClientError as exc:
  if exc.response['ResponseMetadata']['HTTPStatusCode']!=404:raise
  s3.put_object(**args,Body=body,ContentLength=len(body),IfNoneMatch='*',ChecksumSHA256=base64.b64encode(hashlib.sha256(body).digest()).decode());put=True
  head=s3.head_object(**args)
 if head['ContentLength']!=len(body):raise ValueError('REMOTE_LENGTH')
 if head.get('VersionId') is not None:args['VersionId']=head['VersionId']
 response=s3.get_object(**args)
 try:remote=response['Body'].read(CAP+1)
 finally:response['Body'].close()
 if len(remote)!=len(body) or sha(remote)!=sha(body) or response['ETag']!=head['ETag']:raise ValueError('REMOTE_FULL_GET')
 audit(remote,rows)
 if dp.read_bytes()!=raw:raise ValueError('DESCRIPTOR_DRIFT')
 result={'schema':'vm-cache-block-metadata-code-full-s3-readback-v1','status':'METADATA_CODE_FULL_S3_READBACK_VERIFIED','full_get_verified':True,'descriptor_sha256':sha(raw),'archive_sha256':sha(body),'archive_bytes':len(body),'bucket':BUCKET,'key':key,'etag':response['ETag'],'version_id':response.get('VersionId'),'get_request_id':response['ResponseMetadata']['RequestId'],'member_count':len(rows),'members':rows,'remote_archive_reconstruction_proof_sha256':d['remote_proof_sha256'],'put_performed':put,'lambda_invoked':False,'source_eviction_performed':False,'auditor_sha256':sha(Path(__file__).read_bytes())}
 with proof.open('x') as f:json.dump(result,f,indent=2,sort_keys=True);f.write('\n')
 print(result['status'],len(body),len(rows))
if __name__=='__main__':main()
