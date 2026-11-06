"""Adopt exact immutable CreateFunction responses after fresh qualified checks; no list/update/create/invoke."""
import argparse,base64,hashlib,importlib.util,json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("transport",HERE/"s3_create_transport.py");transport=importlib.util.module_from_spec(spec);spec.loader.exec_module(transport)
def need(v,msg):
 if not v:raise ValueError(msg)
def ref(root,path):return {"path":path.relative_to(root).as_posix(),"bytes":path.stat().st_size,"sha256":transport.sha(path)}
def validate_creation(response,expected,package):
 version=response.get("Version");need(isinstance(version,str) and version.isdecimal() and int(version)>0,"IMMUTABLE_CREATION_VERSION_REQUIRED")
 for key in ("FunctionName","Runtime","Role","Handler","Timeout","MemorySize","Architectures","EphemeralStorage","Environment"):
  need(response.get(key)==expected.get(key),"CREATE_RESPONSE_CONFIG_DRIFT:"+key)
 need([r["Arn"] for r in response.get("Layers",[])]==expected["Layers"],"CREATE_RESPONSE_LAYER_DRIFT")
 need(response["CodeSha256"]==base64.b64encode(bytes.fromhex(package)).decode(),"CREATE_RESPONSE_CODE_DRIFT")
 return version
def plan(root):
 root=root.resolve();config,package,layer,expected,key,controller=transport.plan(root);records=[]
 for row in expected:
  name=row["FunctionName"];create=HERE/"execution-v1"/(name+"-create-RESPONSE.json");verified=HERE/"execution-v1"/(name+"-verified.json")
  need(create.is_file() and verified.is_file() and not create.is_symlink() and not verified.is_symlink(),"CREATION_PROVENANCE_REQUIRED")
  response=json.loads(create.read_text());version=validate_creation(response,row,transport.PACKAGE)
  old=json.loads(verified.read_text());controller.validate_function(old,row,transport.PACKAGE);need(old["Version"]==version and old["FunctionArn"].endswith(":"+version),"QUALIFIED_PROVENANCE_VERSION")
  records.append({"expected":row,"version":version,"create_response":ref(root,create),"qualified_verification":ref(root,verified)})
 return {"status":"PUBLISHED_CREATION_RESPONSE_ADOPTION_PLAN_NO_AWS","source_freeze_sha256":transport.SOURCE,"build_manifest_sha256":transport.BUILD,"package_sha256":transport.PACKAGE,"functions":records,"layer":layer,"version_enumeration_performed":False,"canonical_index_written":False},config,controller
def verify_live(client,records,controller,tags):
 actuals=[]
 for record in records:
  row=record["expected"];actual=client.get_function_configuration(FunctionName=row["FunctionName"],Qualifier=record["version"])
  controller.validate_function(actual,row,transport.PACKAGE)
  need(actual["Version"]==record["version"] and actual["FunctionArn"].endswith(":"+record["version"]),"LIVE_QUALIFIED_VERSION_MISMATCH")
  # list_tags accepts the unqualified ARN, not a made-up version enumeration.
  arn=actual["FunctionArn"].rsplit(":",1)[0]
  live_tags=client.list_tags(Resource=arn).get("Tags",{})
  need(all(live_tags.get(k)==v for k,v in tags.items()),"LIVE_OWNERSHIP_MISMATCH")
  actuals.append(actual)
 return actuals
def row_for(actual,record,layer,mode):
 return {"function_name":record["expected"]["FunctionName"],"version":record["version"],"memory_mb":record["expected"]["MemorySize"],"telemetry_layer_arn":layer["arn"],"telemetry_layer_sha256":layer["package_sha256"],"platform_capture_mode":mode,"telemetry_extension_status":"DEPLOYED","package_sha256":transport.PACKAGE,"configuration":{k:v for k,v in actual.items() if k!="ResponseMetadata"},"source_freeze_sha256":transport.SOURCE,"build_manifest_sha256":transport.BUILD}
def execute(root,document,config,controller,client,directory):
 from actions import atomic_create_json
 package=controller.build_artifact_path(root,"worker_package_path","worker.zip");layerpackage=controller.build_artifact_path(root,"telemetry_layer_path","telemetry-layer.zip")
 generation,bridge=controller.resolve_operation_generation(root,config,package,layerpackage,purpose=None);need(bridge is None and generation.function_prefix==transport.PREFIX,"GENERATION_DRIFT")
 layer=document["layer"];live=client.get_layer_version(LayerName=layer["layer_name"],VersionNumber=layer["version"])
 need(live["LayerVersionArn"]==layer["arn"] and live["Version"]==layer["version"] and live["Description"]==layer["description"] and live["CompatibleArchitectures"]==["x86_64"] and live["CompatibleRuntimes"]==["provided.al2023"] and live["Content"]["CodeSha256"]==base64.b64encode(bytes.fromhex(layer["package_sha256"])).decode(),"LIVE_LAYER_DRIFT")
 for record in document["functions"]:
  for key in ("create_response","qualified_verification"):
   row=record[key];p=root/row["path"];need(p.stat().st_size==row["bytes"] and transport.sha(p)==row["sha256"],"PROVENANCE_CHANGED")
 actuals=verify_live(client,document["functions"],controller,{"campaign":config["campaign_id"],"source_freeze":transport.SOURCE})
 need(transport.sha(root/"evidence/source/freeze.json")==transport.SOURCE and transport.sha(root/"evidence/build/manifest.json")==transport.BUILD and transport.sha(package)==transport.PACKAGE,"IDENTITY_CHANGED")
 rows=[row_for(actual,record,layer,controller.platform_capture_mode(config)) for actual,record in zip(actuals,document["functions"])]
 # Validate every existing destination before first write. Never overwrite differing records.
 for row in rows:
  dest=generation.directory/(str(row["memory_mb"])+".json")
  if dest.exists():need(json.loads(dest.read_text())==row,"CANONICAL_RECEIPT_CONFLICT")
 outputs=[]
 for row,record in zip(rows,document["functions"]):
  dest=generation.directory/(str(row["memory_mb"])+".json")
  if not dest.exists():atomic_create_json(dest,row)
  outputs.append(dest)
  proof=directory/(str(row["memory_mb"])+"-creation-response-adoption.json")
  atomic_create_json(proof,{"status":"EXACT_PUBLISHED_CREATION_RESPONSE_AND_LIVE_QUALIFIED_CONFIG","canonical_path":str(dest.relative_to(root)),"create_response":record["create_response"],"qualified_verification":record["qualified_verification"],"published_version":record["version"],"version_enumeration_performed":False,"permission_bypass_claim":False,"lambda_invoked":False});outputs.append(proof)
 return {"status":"FOUR_EXACT_CANONICAL_FUNCTION_RECEIPTS_RECOVERED_INDEX_PENDING","artifact_paths":outputs,"canonical_generation_index_written":False,"deployment_gate_written":False,"lambda_invoked":False}
def main():
 p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--execute",action="store_true");p.add_argument("--review",type=Path);p.add_argument("--review-sha256");a=p.parse_args();root=a.root.resolve()
 sys.path.insert(0,str(root/"python"));from actions import campaign_lock,run_action
 with campaign_lock(root):
  document,config,controller=plan(root)
  if not a.execute:print(json.dumps(document,indent=2,sort_keys=True));return
  need(a.review and a.review_sha256 and transport.sha(a.review)==a.review_sha256,"EXACT_ROOT_REVIEW_REQUIRED");r=json.loads(a.review.read_text())
  need(r["status"]=="ROOT_APPROVED_PUBLISHED_CREATE_RESPONSE_ADOPTION" and r["script_sha256"]==transport.sha(Path(__file__)) and r["plan_sha256"]==hashlib.sha256(json.dumps(document,sort_keys=True,separators=(",",":")).encode()).hexdigest(),"ROOT_REVIEW_BINDING")
  import boto3
  from botocore.config import Config
  session=boto3.Session(profile_name=config["aws"]["profile"],region_name="us-west-1");sdk=Config(retries={"total_max_attempts":1},connect_timeout=10,read_timeout=120)
  identity=session.client("sts",config=sdk).get_caller_identity();need(identity["Account"]=="356764711652" and identity["Arn"]=="arn:aws:iam::356764711652:user/harsh","PRINCIPAL_MISMATCH")
  client=session.client("lambda",config=sdk)
  receipt=run_action(root,"published-response-canonical-function-recovery",[sys.executable,__file__,*sys.argv[1:]],lambda directory:execute(root,document,config,controller,client,directory),inputs=[a.review,Path(__file__),*[root/row[k]["path"] for row in document["functions"] for k in ("create_response","qualified_verification")]],why="Recover exact immutable published-version receipts after live qualified config/tags validation; no ListVersions permission assumed.")
  print(json.dumps({"action_id":receipt["action_id"],"status":receipt["status"],"result":receipt["result"]}))
if __name__=="__main__":main()
