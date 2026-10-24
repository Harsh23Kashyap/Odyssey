"""Run the normal gated deploy, substituting verified S3 delivery for inline ZIP."""
from pathlib import Path
import hashlib, json, runpy, sys
import boto3
from botocore.config import Config
root=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/'python'))
from actions import atomic_create_json
cfg=json.loads((root/'config/campaign.json').read_text())
original=boto3.session.Session.client

def client(self, service_name, *args, **kwargs):
    result=original(self,service_name,*args,**kwargs)
    if service_name != 'lambda':return result
    create=result.create_function
    def create_function(**params):
        code=params.get('Code',{})
        if 'ZipFile' in code:
            data=code['ZipFile']; sha=hashlib.sha256(data).hexdigest()
            s3=original(self,'s3',config=Config(connect_timeout=30,read_timeout=300,retries={'total_max_attempts':1},s3={'addressing_style':'path'}))
            bucket=cfg['aws']['bucket'];key=cfg['aws']['artifact_prefix']+'/deployment/packages/'+sha+'.zip'
            try:s3.put_object(Bucket=bucket,Key=key,Body=data,IfNoneMatch='*',Metadata={'sha256':sha})
            except s3.exceptions.ClientError as exc:
                if exc.response['Error']['Code'] not in ('PreconditionFailed','412'):raise
            response=s3.get_object(Bucket=bucket,Key=key)
            digest=hashlib.sha256();size=0
            for chunk in response['Body'].iter_chunks(chunk_size=1024*1024):digest.update(chunk);size+=len(chunk)
            if digest.hexdigest()!=sha or size!=len(data):raise ValueError('S3_DEPLOYMENT_PACKAGE_MISMATCH')
            atomic_create_json(root/'evidence/deployment/s3-package-delivery-v1/package.json',{'bucket':bucket,'key':key,'sha256':sha,'bytes':size,'full_get_verified':True,'worker_changed':False})
            params['Code']={'S3Bucket':bucket,'S3Key':key}
            if response.get('VersionId'):params['Code']['S3ObjectVersion']=response['VersionId']
        return create(**params)
    result.create_function=create_function
    return result
boto3.session.Session.client=client
sys.argv=[str(root/'python/campaign.py'),'deploy']
runpy.run_path(str(root/'python/campaign.py'),run_name='__main__')
