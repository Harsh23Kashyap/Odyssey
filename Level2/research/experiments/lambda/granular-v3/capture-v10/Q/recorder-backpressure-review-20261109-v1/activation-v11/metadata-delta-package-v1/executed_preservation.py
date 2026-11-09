from pathlib import Path
import json,hashlib,datetime,sys,os
import boto3
from botocore.config import Config
from boto3.s3.transfer import TransferConfig
cap=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10');out=cap/'Q/recorder-backpressure-review-20261109-v1/activation-v11/metadata-delta-package-v1';now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat();cfg=json.loads((cap/'config/campaign.json').read_bytes())['aws'];pkg=json.loads((out/'result.json').read_bytes());start={'started_utc':now(),'purpose':'Preserve and fully GET/hash verify source/native package and member manifest; no query','bucket':cfg['bucket'],'query_invoked':False};(out/'remote-STARTED.json').write_text(json.dumps(start,indent=2)+'\n')
s=boto3.Session(profile_name=cfg['profile'],region_name=cfg['region']).client('s3',config=Config(connect_timeout=5,read_timeout=30,retries={'max_attempts':2}));results=[]
for item in [pkg['manifest_ref'],pkg['archive_ref']]:
 p=cap/item['path'];key=cfg['artifact_prefix']+'/source-closure-v11/'+item['sha256']+'/'+p.name
 s.upload_file(str(p),cfg['bucket'],key,ExtraArgs={'Metadata':{'sha256':item['sha256'],'campaign-id':'lambda-granular-v3-capture-r10'},'ContentType':'application/gzip' if p.suffix=='.gz' else 'application/json'},Config=TransferConfig(multipart_threshold=8*1024**2,multipart_chunksize=8*1024**2,max_concurrency=2))
 head=s.head_object(Bucket=cfg['bucket'],Key=key);assert head['ContentLength']==item['bytes'] and head['Metadata']['sha256']==item['sha256'];args={'Bucket':cfg['bucket'],'Key':key}
 if head.get('VersionId'):args['VersionId']=head['VersionId']
 response=s.get_object(**args);h=hashlib.sha256();n=0
 with response['Body'] as body:
  while b:=body.read(1024**2):h.update(b);n+=len(b)
 assert n==item['bytes'] and h.hexdigest()==item['sha256']
 results.append({'bucket':cfg['bucket'],'key':key,'version_id':head.get('VersionId'),'etag':head.get('ETag'),'bytes':n,'sha256':h.hexdigest(),'verification':'FULL_GET_SHA256','local_ref':item});(out/'remote-progress.json').write_text(json.dumps({'recorded_utc':now(),'verified_objects':results,'query_invoked':False},indent=2)+'\n')
(out/'remote-result.json').write_text(json.dumps({'status':'SOURCE_NATIVE_PACKAGE_S3_FULL_GET_VERIFIED','finished_utc':now(),'objects':results,'source_entries':pkg['source_entries'],'archive_members':pkg['members_verified'],'native_artifacts':pkg['native_artifacts'],'query_invoked':False,'reserve_access':False,'campaign_admission':False},indent=2)+'\n');print(json.dumps({'status':'SOURCE_NATIVE_PACKAGE_S3_FULL_GET_VERIFIED','objects':len(results),'bytes':sum(x['bytes'] for x in results)}))
