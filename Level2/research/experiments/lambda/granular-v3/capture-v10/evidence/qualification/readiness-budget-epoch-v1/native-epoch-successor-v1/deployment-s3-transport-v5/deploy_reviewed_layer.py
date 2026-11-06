"""Root-reviewed source17 layer-only recorder. Default is local validation, never AWS."""
import argparse,hashlib,json,sys
from pathlib import Path
SOURCE='99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084'
BUILD='2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b'
PREFIX='harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75'
LAYER='eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a'
WORKER='abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad'
DESCRIPTOR='Q/source-seventeen-delta-v1/control-packet-v1/packet-descriptor-v9.json'
DESCRIPTOR_SHA='765c0a3864aa4bb5c0f120a9817d40a686806fda1bcf7acfcbc4c6b315575f9e'
ARCHIVE_SHA='acbc344fdbfd89bdc7e582c864f48f2595eb7577fc89d75b8ddf19f7d69a4efa'
ARCHIVE_BYTES=7270574
ROOT=Path(__file__).resolve().parents[6]
def need(v,c):
 if not v:raise ValueError(c)
def sha(p):
 h=hashlib.sha256()
 with p.open('rb')as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def safe(root,p):
 p=Path(p);p=p if p.is_absolute()else root/p;need(p.is_relative_to(root)and '..'not in p.parts and not any(x.is_symlink()for x in(p,*p.parents))and p.is_file(),'ROOT_REGULAR_PROOF_REQUIRED');need(not {'reserve','sealed-reserve'}.intersection(x.casefold()for x in p.relative_to(root).parts),'PROTECTED_SCOPE');return p

def validate(root,proof,proof_sha):
 import campaign
 p=safe(root,proof);need(sha(p)==proof_sha,'ROOT_PINNED_REMOTE_PROOF_DRIFT');d=json.loads(safe(root,DESCRIPTOR).read_bytes());need(sha(root/DESCRIPTOR)==DESCRIPTOR_SHA and d['source_freeze_sha256']==SOURCE and d['build_manifest_sha256']==BUILD,'EXACT_SOURCE17_DESCRIPTOR_REQUIRED')
 q=json.loads(p.read_bytes());need(q['schema']=='current-native-control-packet-full-s3-readback-v1'and q['status']=='FULL_REMOTE_CONTROL_PACKET_AND_ALL_MEMBERS_VERIFIED','FULL_REMOTE_PROOF_REQUIRED');need(q['descriptor_sha256']==DESCRIPTOR_SHA and q['manifest_sha256']==d['manifest']['sha256']and q['bytes']==ARCHIVE_BYTES and q['sha256']==ARCHIVE_SHA and q['full_get']=={'bytes':ARCHIVE_BYTES,'sha256':ARCHIVE_SHA},'FULL_REMOTE_ARCHIVE_IDENTITY');need(q['member_audit']['all_members_verified']is True and q['member_audit']['member_count']==19,'ALL_OUTER_MEMBERS_REQUIRED');need(q['bucket']=='harsh-lambda-full-v1-356764711652'and q['key'].startswith('campaigns/lambda-granular-v3-capture-r10/')and q.get('etag')and q.get('get_request_id'),'EXACT_REMOTE_LOCATION_REQUIRED')
 need(sha(safe(root,'evidence/source/freeze.json'))==SOURCE and sha(safe(root,'evidence/build/manifest.json'))==BUILD,'EXACT_CURRENT_GENERATION_REQUIRED');c=campaign.configuration(root);a=c['aws'];need((a['account'],a['profile'],a['region'],a['bucket'],a['role_name'])==('356764711652','edinburgh-shyam','us-west-1','harsh-lambda-full-v1-356764711652','LambdaBasicExecutionRole-harsh'),'FIXED_AWS_CONFIGURATION_REQUIRED');campaign.launch_preconditions(root);return c,p

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--proof',required=True);p.add_argument('--proof-sha256',required=True);p.add_argument('--execute',action='store_true');a=p.parse_args();root=a.root.resolve();sys.path.insert(0,str(root/'python'));import campaign,controller
 from actions import campaign_lock,run_action,atomic_create_json
 with campaign_lock(root):
  config,proof=validate(root,a.proof,a.proof_sha256)
  if not a.execute:print(json.dumps({'status':'SOURCE17_LAYER_LOCAL_PREFLIGHT_ONLY','aws_called':False,'lambda_invoked':False}));return
  def body(ad):
   config,_=validate(root,a.proof,a.proof_sha256);session,client,s3,identity=controller.session_clients(config);need(identity['Account']=='356764711652'and identity['Arn']=='arn:aws:iam::356764711652:user/harsh','FIXED_PRINCIPAL_REQUIRED')
   worker=controller.build_artifact_path(root,'worker_package_path','worker.zip');layer=controller.build_artifact_path(root,'telemetry_layer_path','telemetry-layer.zip');need(sha(worker)==WORKER and sha(layer)==LAYER,'EXACT_PACKAGE_IDENTITIES_REQUIRED');generation,bridge=controller.resolve_operation_generation(root,config,worker,layer,purpose=None);need(bridge is None and generation.function_prefix==PREFIX and generation.source_freeze_sha256==SOURCE and generation.build_manifest_sha256==BUILD,'EXACT_GENERATION_REQUIRED')
   record=controller.deploy_layer(root,config,client,SOURCE,generation)
   # Only the durable canonical receipt is retained; get_layer Content.Location is never persisted here.
   canonical=generation.directory/'telemetry-layer.json';saved=json.loads(safe(root,canonical).read_bytes());need(saved==record and saved['source_freeze_sha256']==SOURCE and saved['build_manifest_sha256']==BUILD and saved['package_sha256']==LAYER and saved['layer_name']==PREFIX+'-telemetry','CANONICAL_LAYER_RECEIPT_BINDING')
   allowed={'layer_name','version','arn','package_sha256','description','source_freeze_sha256','build_manifest_sha256'};sanitized={k:v for k,v in saved.items()if k in allowed};out=ad/'verified-layer.json';atomic_create_json(out,{'status':'SOURCE17_LAYER_PUBLISHED_OR_ADOPTED_AND_VERIFIED','record':sanitized,'canonical_receipt':{'path':str(canonical.relative_to(root)),'bytes':canonical.stat().st_size,'sha256':sha(canonical)},'source17_remote_proof_sha256':a.proof_sha256,'identity':{'Account':identity['Account'],'Arn':identity['Arn']},'functions_created':False,'lambda_invoked':False,'query_dispatched':False});return {'artifact_paths':[out,canonical],'status':'SOURCE17_LAYER_ONLY_VERIFIED'}
  receipt=run_action(root,'source17-reviewed-layer-only-deployment',[sys.executable,__file__,*sys.argv[1:]],body,inputs=[Path(__file__).resolve(),proof,root/DESCRIPTOR,root/'evidence/source/freeze.json',root/'evidence/build/manifest.json'],why='Exact reviewed source17 telemetry layer only after complete remote archive proof; no function creation or invocation.');print(receipt['action_id'],receipt['status'])
if __name__=='__main__':main()
