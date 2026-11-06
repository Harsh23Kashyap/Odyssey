"""Isolated S3-backed CreateFunction transport. No update/delete/invoke or canonical index writes."""
import argparse,base64,hashlib,json,os,sys,time
from pathlib import Path
SOURCE="8b657de7972352a2d2d25b40373e43a2dea1b68bba9b78d2c18e0875cfe76560"
BUILD="7f2ea73ce0a7a8d87f7c8cca5dd2294a2d6b703ed41a00f24210379c88f05eb5"
PACKAGE="abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad"
PREFIX="harsh-lambda-granular-v3-r10-g8b657de79723-7f2ea73c"
class Refused(ValueError):pass
def need(v,msg):
 if not v:raise Refused(msg)
def sha(path):
 h=hashlib.sha256()
 with path.open("rb") as f:
  for b in iter(lambda:f.read(1048576),b""):h.update(b)
 return h.hexdigest()
def immutable(path,doc):
 raw=(json.dumps(doc,sort_keys=True,indent=2,default=str)+"\n").encode();path.parent.mkdir(parents=True,exist_ok=True)
 if path.exists():need(path.read_bytes()==raw,"STEP_RECEIPT_CONFLICT");return
 fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 try:os.write(fd,raw);os.fsync(fd)
 finally:os.close(fd)
 d=os.open(path.parent,os.O_RDONLY);os.fsync(d);os.close(d)
def step(directory,name,request,operation):
 immutable(directory/(name+"-STARTED.json"),{"status":"STARTED","request":request})
 try:result=operation()
 except BaseException as e:
  immutable(directory/(name+"-AMBIGUOUS.json"),{"status":"FAILED_OR_AMBIGUOUS_NO_RETRY","error_class":type(e).__name__})
  raise
 immutable(directory/(name+"-RESPONSE.json"),result);return result
def existing_version(client,expected,package,validate,tags):
 try:current=client.get_function_configuration(FunctionName=expected["FunctionName"])
 except client.exceptions.ResourceNotFoundException:return None
 actualtags=client.list_tags(Resource=current["FunctionArn"]).get("Tags",{})
 need(all(actualtags.get(k)==v for k,v in tags.items()),"FUNCTION_OWNERSHIP_CONFLICT")
 validate(current,expected,package)
 versions=[];marker=None
 for _ in range(100):
  kwargs={"FunctionName":expected["FunctionName"]}
  if marker:kwargs["Marker"]=marker
  page=client.list_versions_by_function(**kwargs);versions.extend(page.get("Versions",[]));marker=page.get("NextMarker")
  if not marker:break
 else:raise Refused("VERSION_PAGINATION_CAP")
 matches=[v for v in versions if v["Version"]!="$LATEST" and v.get("CodeSha256")==current["CodeSha256"]]
 need(len(matches)==1,"AMBIGUOUS_PUBLISHED_VERSION")
 actual=client.get_function_configuration(FunctionName=expected["FunctionName"],Qualifier=matches[0]["Version"])
 validate(actual,expected,package);return actual
def preserve_package(s3,package,bucket,key,owner,directory):
 expected={"sha256":sha(package),"bytes":package.stat().st_size};need(expected["sha256"]==PACKAGE,"PACKAGE_DRIFT")
 try:head=s3.head_object(Bucket=bucket,Key=key,ExpectedBucketOwner=owner)
 except Exception as e:
  code=getattr(e,"response",{}).get("Error",{}).get("Code")
  if code not in ("404","NoSuchKey","NotFound"):raise
  need(not (directory/"s3-put-STARTED.json").exists(),"PREVIOUS_PUT_UNRESOLVED")
  def put():
   with package.open("rb") as body:
    return s3.put_object(Bucket=bucket,Key=key,ExpectedBucketOwner=owner,Body=body,ContentLength=expected["bytes"],ContentType="application/zip",IfNoneMatch="*",ChecksumSHA256=base64.b64encode(bytes.fromhex(PACKAGE)).decode())
  step(directory,"s3-put",dict(Bucket=bucket,Key=key,ExpectedBucketOwner=owner,IfNoneMatch="*",**expected),put)
  head=s3.head_object(Bucket=bucket,Key=key,ExpectedBucketOwner=owner)
 need(head["ContentLength"]==expected["bytes"] and head.get("ETag"),"S3_HEAD_CONFLICT")
 kwargs={"Bucket":bucket,"Key":key,"ExpectedBucketOwner":owner,"IfMatch":head["ETag"]}
 if head.get("VersionId"):kwargs["VersionId"]=head["VersionId"]
 response=s3.get_object(**kwargs);body=response["Body"];h=hashlib.sha256();count=0
 try:
  while True:
   b=body.read(1048576)
   if not b:break
   count+=len(b);need(count<=expected["bytes"],"S3_FULL_GET_OVERSIZE");h.update(b)
 finally:body.close()
 need(count==expected["bytes"] and h.hexdigest()==PACKAGE and response.get("ETag")==head["ETag"] and response.get("VersionId")==head.get("VersionId"),"S3_FULL_GET_MISMATCH")
 proof={"status":"EXACT_PACKAGE_FULL_S3_GET_VERIFIED","bucket":bucket,"key":key,"bytes":count,"sha256":h.hexdigest(),"etag":head["ETag"],"version_id":head.get("VersionId")}
 immutable(directory/"s3-package-proof.json",proof)
 code={"S3Bucket":bucket,"S3Key":key}
 if head.get("VersionId"):code["S3ObjectVersion"]=head["VersionId"]
 return code
def create_all(client,expected_rows,code,package,validate,tags,directory,preconditions=lambda:None):
 records=[]
 for expected in expected_rows:
  name=expected["FunctionName"];actual=existing_version(client,expected,package,validate,tags)
  if actual is None:
   need(not (directory/(name+"-create-STARTED.json")).exists(),"PREVIOUS_CREATE_UNRESOLVED")
   preconditions()
   request=dict(expected,Code=code,Publish=True,Tags=tags)
   response=step(directory,name+"-create",request,lambda:client.create_function(**request))
   # One bounded waiter only polls readiness, never retries CreateFunction.
   client.get_waiter("function_active_v2").wait(FunctionName=name,WaiterConfig={"Delay":2,"MaxAttempts":60})
   version=response["Version"];need(version!="$LATEST" and str(version).isdigit() and int(version)>0,"PUBLISHED_VERSION_REQUIRED")
   actual=client.get_function_configuration(FunctionName=name,Qualifier=version);validate(actual,expected,package)
  immutable(directory/(name+"-verified.json"),{k:v for k,v in actual.items() if k!="ResponseMetadata"});records.append({"function_name":name,"version":actual["Version"],"code_sha256":actual["CodeSha256"]})
 return records
def plan(root):
 root=root.resolve();sys.path.insert(0,str(root/"python"));import campaign,controller
 campaign.launch_preconditions(root)
 need(sha(root/"evidence/source/freeze.json")==SOURCE and sha(root/"evidence/build/manifest.json")==BUILD,"CURRENT_GENERATION_DRIFT")
 config=campaign.configuration(root);package=controller.build_artifact_path(root,"worker_package_path","worker.zip")
 need(sha(package)==PACKAGE,"PACKAGE_DRIFT")
 layerpackage=controller.build_artifact_path(root,"telemetry_layer_path","telemetry-layer.zip")
 generation,bridge=controller.resolve_operation_generation(root,config,package,layerpackage,purpose=None)
 need(bridge is None and generation.function_prefix==PREFIX,"GENERATION_BRIDGE_OR_PREFIX_INVALID")
 layerpath=generation.directory/"telemetry-layer.json";need(layerpath.is_file(),"EXISTING_EXACT_LAYER_REQUIRED");layer=json.loads(layerpath.read_text())
 need(layer["source_freeze_sha256"]==SOURCE and layer["build_manifest_sha256"]==BUILD and layer["package_sha256"]==sha(layerpackage),"LAYER_RECEIPT_DRIFT")
 expected=[controller.function_config(config,m,PACKAGE,layer["arn"],layer["package_sha256"],PREFIX) for m in config["matrix"]["memory_mb"]]
 need(len(expected)==4,"FOUR_MEMORY_CONFIGS_REQUIRED")
 key="campaigns/"+config["campaign_id"]+"/qualification/deployment-s3-transport-v2/"+SOURCE+"/"+BUILD+"/"+PACKAGE+"/worker.zip"
 return config,package,layer,expected,key,controller
def _main_impl():
 p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--execute",action="store_true");p.add_argument("--review",type=Path);p.add_argument("--review-sha256");p.add_argument("--output",type=Path);a=p.parse_args()
 config,package,layer,expected,key,controller=plan(a.root)
 doc={"status":"S3_CREATE_FUNCTION_TRANSPORT_PLAN_NO_AWS","source_freeze_sha256":SOURCE,"build_manifest_sha256":BUILD,"package_sha256":PACKAGE,"s3_bucket":config["aws"]["bucket"],"s3_key":key,"expected_owner":config["aws"]["account"],"region":config["aws"]["region"],"layer":layer,"functions":expected,"source_mutated":False,"benchmark_queries":False}
 if not a.execute:print(json.dumps(doc,indent=2,sort_keys=True));return
 need(a.review and a.review_sha256 and a.output and sha(a.review)==a.review_sha256,"EXACT_ROOT_REVIEW_REQUIRED")
 review=json.loads(a.review.read_text());need(review["status"]=="ROOT_APPROVED_S3_CREATE_TRANSPORT_ONLY" and review["script_sha256"]==sha(Path(__file__)) and review["plan_sha256"]==hashlib.sha256(json.dumps(doc,sort_keys=True,separators=(",",":")).encode()).hexdigest(),"ROOT_REVIEW_BINDING")
 need(review["lambda_invocation_authorized"] is False and review["create_exact_functions_authorized"] is True,"TRANSPORT_SCOPE_INVALID")
 need(config["aws"]["region"]=="us-west-1" and str(config["aws"]["account"])=="356764711652","OWNER_REGION_REQUIRED")
 import boto3
 from botocore.config import Config
 sdk=Config(retries={"total_max_attempts":1},connect_timeout=10,read_timeout=120)
 session=boto3.Session(profile_name=config["aws"]["profile"],region_name="us-west-1")
 client=session.client("lambda",config=sdk);s3=session.client("s3",config=sdk)
 location=s3.get_bucket_location(Bucket=config["aws"]["bucket"],ExpectedBucketOwner=str(config["aws"]["account"])).get("LocationConstraint")
 need(location=="us-west-1","BUCKET_REGION_MISMATCH")
 identity=session.client("sts",config=sdk).get_caller_identity();need(identity["Account"]==str(config["aws"]["account"]) and identity.get("Arn")=="arn:aws:iam::356764711652:user/harsh","STS_OWNER_OR_PRINCIPAL_MISMATCH")
 actual_layer=client.get_layer_version(LayerName=layer["layer_name"],VersionNumber=layer["version"])
 need(actual_layer["LayerVersionArn"]==layer["arn"] and actual_layer["Content"]["CodeSha256"]==base64.b64encode(bytes.fromhex(layer["package_sha256"])).decode() and actual_layer["Description"]==layer["description"] and actual_layer["CompatibleArchitectures"]==["x86_64"] and actual_layer["CompatibleRuntimes"]==["provided.al2023"],"LIVE_LAYER_DRIFT")
 # Reconcile all four names before first mutating S3/Lambda request.
 tags={"campaign":config["campaign_id"],"source_freeze":SOURCE}
 for row in expected:existing_version(client,row,PACKAGE,controller.validate_function,tags)
 code=preserve_package(s3,package,config["aws"]["bucket"],key,str(config["aws"]["account"]),a.output)
 def unchanged():
  need(sha(a.root/"evidence/source/freeze.json")==SOURCE and sha(a.root/"evidence/build/manifest.json")==BUILD and sha(package)==PACKAGE,"PER_CREATE_IDENTITY_DRIFT")
 records=create_all(client,expected,code,PACKAGE,controller.validate_function,tags,a.output,unchanged)
 immutable(a.output/"terminal.json",{"status":"EXACT_FUNCTIONS_CREATED_OR_RECONCILED_CANONICAL_DEPLOY_PENDING","functions":records,"lambda_invoked":False,"canonical_generation_index_written":False})
 print(json.dumps({"functions":records,"canonical_deploy_required":True}))
def main():
 preliminary=argparse.ArgumentParser(add_help=False);preliminary.add_argument("--root",type=Path,required=True)
 selected,_=preliminary.parse_known_args()
 sys.path.insert(0,str(selected.root.resolve()/"python"))
 from actions import campaign_lock
 with campaign_lock(selected.root.resolve()):
  _main_impl()
if __name__=="__main__":main()
