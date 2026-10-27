"""Conditional content-addressed publication; no AWS until explicit reviewed apply."""
from pathlib import Path
import argparse,base64,hashlib,importlib.util,json,os
MANIFEST='evidence/qualification/output-fixture-preparation-v1/actual-fixtures-r3/manifest.json'
MANIFEST_SHA='f1794dfab98c34c5b246f3119e79d0b4636d544fad4d26238d4926d8d9903ea7'
VALIDATOR='evidence/qualification/output-fixture-preparation-v1/prepare_fixtures.py'
VALIDATOR_SHA='044db291ac3cf55debbbfdcde3469cc969b0604518e5422c74206144a28985dc'
EXPECTED={'W1000':(49970,'2278caf30d8d84a392aac46d52e40319c2a6a6a37e6c9c05c642ba30723d222d'),'W10000':(488074,'ae02f288d11bee2304c6c54632a3f381e0de49256401ef2bdf4923f1f1f984f2'),'W100000':(4868882,'654e93c5986d8c5f306a8d4a1192cdcd9bb59a9348c5319221f578bb3fd11e29')}
class PublicationError(ValueError):
 def __init__(self,evidence):
  self.evidence=evidence;super().__init__('PUT_DEFINITE_FAILURE:'+json.dumps(evidence,sort_keys=True))
def need(v,c):
 if not v:raise ValueError(c)
def raw(v):return (json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)+'\n').encode()
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def plain(root,rel,exists=True):
 rel=Path(rel);need(not rel.is_absolute() and '..' not in rel.parts and not any('reserve' in x.lower() for x in rel.parts),'PATH_SCOPE');p=Path(root)
 for x in rel.parts:p=p/x;need(not p.is_symlink(),'PATH_SYMLINK')
 if exists:need(p.is_file(),'FILE_MISSING')
 return p
def create(p,value):
 p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('xb') as f:f.write(raw(value));f.flush();os.fsync(f.fileno())
def prepare(root):
 root=Path(root).resolve();m=plain(root,MANIFEST);v=plain(root,VALIDATOR);need(sha(m)==MANIFEST_SHA and sha(v)==VALIDATOR_SHA,'R3_SOURCE_CHANGED')
 spec=importlib.util.spec_from_file_location('pinned_r3_validator',v);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);manifest=json.loads(m.read_bytes());module.validate_manifest(manifest,m.parent,root)
 need({f['identity']:(f['artifact_bytes'],f['artifact_sha256']) for f in manifest['fixtures']}==EXPECTED,'EXACT_R3_BYTES_REQUIRED')
 return manifest

def explicit_s3(config):
 import boto3
 from botocore.config import Config
 cfg=Config(connect_timeout=5,read_timeout=10,retries={'total_max_attempts':3,'mode':'standard'});session=boto3.Session(profile_name=config['aws']['profile'],region_name=config['aws']['region']);need(session.client('sts',config=cfg).get_caller_identity()['Account']==config['aws']['account'],'ACCOUNT_MISMATCH');return session.client('s3',config=Config(connect_timeout=5,read_timeout=10,retries={'total_max_attempts':1,'mode':'standard'}))

def verify(s3,bucket,key,entry):
 head=s3.head_object(Bucket=bucket,Key=key);version=head.get('VersionId');etag=head.get('ETag');need(isinstance(etag,str) and etag and head.get('ContentLength')==entry['artifact_bytes'],'HEAD_IDENTITY_MISMATCH');need(version is None or isinstance(version,str) and version,'VERSION_ID_INVALID')
 kwargs={'Bucket':bucket,'Key':key,'IfMatch':etag}
 if version is not None:kwargs['VersionId']=version
 response=s3.get_object(**kwargs);body=response['Body'];digest=hashlib.sha256();size=0
 try:
  need(response.get('ResponseMetadata',{}).get('HTTPStatusCode')==200 and 'ContentRange' not in response and 'content-range' not in response.get('ResponseMetadata',{}).get('HTTPHeaders',{}),'NOT_COMPLETE_GET')
  need(response.get('ETag')==etag and response.get('VersionId')==version and response.get('ContentLength')==entry['artifact_bytes'],'GET_IDENTITY_CHANGED')
  while data:=body.read(65536):
   size+=len(data);need(size<=entry['artifact_bytes'],'GET_TOO_LONG');digest.update(data)
  need(size==entry['artifact_bytes'] and digest.hexdigest()==entry['artifact_sha256'],'FULL_GET_BYTES_MISMATCH')
 finally:body.close()
 state='UNVERSIONED' if version is None else 'NULL_VERSION' if version=='null' else 'VERSIONED';mode='VERSION_PINNED' if state=='VERSIONED' else 'UNVERSIONED_CONTENT_ADDRESSED'
 return {'schema_version':1,'status':'FULL_OBJECT_GET_SHA256_MATCH','bucket':bucket,'key':key,'bytes':size,'sha256':digest.hexdigest(),'version_id':version,'etag':etag,'version_state':state,'storage_identity_mode':mode,'http_status':200,'complete_get':True,'mutation_limit':None if mode=='VERSION_PINNED' else 'Replacement remains technically possible; every fetch requires IfMatch and complete byte SHA256/length validation.'}

def publish(root,output,manifest,config,s3):
 publisher_path=Path(__file__);publisher_sha=sha(publisher_path)
 root=Path(root).resolve();output=plain(root,output,exists=False);need(not output.exists(),'OUTPUT_ALREADY_EXISTS');output.mkdir(parents=True,exist_ok=False);bucket=config['aws']['bucket'];prefix=config['aws']['artifact_prefix'].rstrip('/');need(prefix and not prefix.startswith('/') and '..' not in prefix.split('/') and not any('reserve' in x.lower() for x in prefix.split('/')),'PREFIX_SCOPE')
 need(prepare(root)==manifest,'MANIFEST_OR_SOURCE_CHANGED');configuration=plain(root,'config/campaign.json');config_sha=sha(configuration);need(json.loads(configuration.read_bytes())==config,'CONFIGURATION_IDENTITY_CHANGED');entries=[]
 for entry in manifest['fixtures']:
  data=plain(root,str(Path(MANIFEST).parent/entry['artifact_path'])).read_bytes();need(len(data)==entry['artifact_bytes'] and hashlib.sha256(data).hexdigest()==entry['artifact_sha256'],'LOCAL_ARTIFACT_CHANGED');key=prefix+'/output-fixtures/sha256/'+entry['artifact_sha256'];outcome='ACKNOWLEDGED';error_info=None
  try:s3.put_object(Bucket=bucket,Key=key,Body=data,ContentLength=len(data),IfNoneMatch='*',Metadata={'sha256':entry['artifact_sha256']},ChecksumSHA256=base64.b64encode(bytes.fromhex(entry['artifact_sha256'])).decode())
  except Exception as error:
   response=getattr(error,'response',None);code=response.get('Error',{}).get('Code') if isinstance(response,dict) else None
   status=response.get('ResponseMetadata',{}).get('HTTPStatusCode') if isinstance(response,dict) else None
   error_info={'error_class':type(error).__name__,'error_code':code,'http_status':status}
   from botocore.exceptions import ReadTimeoutError,ConnectTimeoutError,ConnectionClosedError,EndpointConnectionError
   if code not in ('PreconditionFailed','412') and not isinstance(error,(ReadTimeoutError,ConnectTimeoutError,ConnectionClosedError,EndpointConnectionError)):raise PublicationError(error_info) from None
   # An unknown/lost PUT acknowledgement is never classified as a successful PUT.
   # Exact fullGET below is the sole reconciliation evidence; no second PUT.
   outcome='PREEXISTING_CONDITIONAL_CONFLICT' if code in ('PreconditionFailed','412') else 'PUT_ACK_UNKNOWN_RECONCILED_BY_FULL_GET'
  receipt=verify(s3,bucket,key,entry);receipt.update(manifest_sha256=MANIFEST_SHA,publisher_sha256=publisher_sha,configuration_sha256=config_sha);receipt['conditional_put_outcome']=outcome;receipt['put_error']=error_info;receipt['publication_precondition']='IfNoneMatch:*';rp=output/(entry['identity']+'-archive-receipt.json');create(rp,receipt)
  fields=('identity','row_count','format','artifact_bytes','artifact_sha256','schema','native_types','logical_digest','logical_digest_sha256','sql_sha256','reference_sha256');row={k:entry[k] for k in fields};row.update({k:manifest['source_pins'][k] for k in ('dataset_manifest_sha256','workload_catalog_sha256')});row.update({k:receipt[k] for k in ('bucket','key','version_id','etag','version_state','storage_identity_mode')});row.update(archive_receipt_path=str(rp.relative_to(root)),archive_receipt_sha256=sha(rp));entries.append(row)
 need(prepare(root)==manifest and sha(configuration)==config_sha and sha(publisher_path)==publisher_sha,'SOURCE_CHANGED_DURING_PUBLICATION')
 catalog={'schema_version':1,'status':'ARCHIVED_FULL_OBJECT_GET_VERIFIED','manifest_path':MANIFEST,'manifest_sha256':MANIFEST_SHA,'source_pins':{k:manifest['source_pins'][k] for k in ('dataset_manifest_sha256','workload_catalog_sha256')},'fixtures':entries};create(output/'catalog.json',catalog);return catalog

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--review',required=True);p.add_argument('--review-sha',required=True);p.add_argument('--apply',action='store_true');a=p.parse_args();root=a.root.resolve();review=plain(root,a.review);need(sha(review)==a.review_sha,'REVIEW_CHANGED');v=json.loads(review.read_bytes());need(v.get('status')=='ROOT_REVIEWED_FIXTURE_PUBLICATION' and v.get('reviewer') and v.get('publisher_sha256')==sha(Path(__file__)) and v.get('manifest_sha256')==MANIFEST_SHA,'PUBLICATION_PENDING_REVIEW');config_path=plain(root,'config/campaign.json');need(sha(config_path)==v['configuration_sha256'],'CONFIGURATION_CHANGED');config=json.loads(config_path.read_bytes());need(config['campaign_id']==v['campaign_id'],'CAMPAIGN_CHANGED');manifest=prepare(root)
 if not a.apply:print(json.dumps({'status':'PREFLIGHT_NO_NETWORK','fixtures':3}));return
 catalog=publish(root,v['output_path'],manifest,config,explicit_s3(config));print(json.dumps({'status':catalog['status'],'fixtures':3,'catalog_sha256':sha(root/v['output_path']/'catalog.json')}))
if __name__=='__main__':main()
