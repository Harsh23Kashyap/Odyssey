"""Prepare pending archive/ownership metadata only; no AWS or deletion implementation."""
import argparse,base64,hashlib,json,os,re
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
MAIN='evidence/deployment/generations/8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f/223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8/index.json'
OUTPUT='evidence/qualification/output-only-deployment-v2/qualification-packet-windowed-v5-r1/output-deployment-index.json'
OUTPUT_QUAL='evidence/qualification/output-only-deployment-v2/qualification-packet-windowed-v5-r1/output-role-qualification.json'
BINDING='python/archive_auditor_binding.json'
ACCOUNT='356764711652';REGION='us-west-1';CAMPAIGN='lambda-granular-v3-capture-r10'
METADATA=['evidence/source/freeze.json','evidence/build/manifest.json','config/campaign.json','config/dataset-manifest.json','config/preinvoke-catalog.json','config/auxiliary-preinvoke-catalog.json','config/workloads.json','config/measurement-contract.json','config/worker-measurement-catalog.json','evidence/inputs/remote-full.json','evidence/inputs/remote-heads.json','evidence/historical/v2/index.json','evidence/validation/operator-mapping.json']
def need(v,c):
 if not v:raise ValueError(c)
def safe(root,rel):
 rel=Path(rel);need(not rel.is_absolute()and '..'not in rel.parts and not any('reserve'in x.lower()or'confirmation'in x.lower()for x in rel.parts),'PROTECTED_OR_OUTSIDE_PATH')
 p=Path(root)
 for part in rel.parts:p/=part;need(not p.is_symlink(),'PATH_SYMLINK')
 need(p.is_file(),'AUTHORITY_FILE_MISSING:'+str(rel));return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(root,rel):return json.loads(safe(root,rel).read_bytes())
def function(role,row):
 name=row['function_name'];version=str(row['version']);config=row['configuration'];arn=config['FunctionArn'];expected=f'arn:aws:lambda:{REGION}:{ACCOUNT}:function:{name}:{version}'
 need(name.startswith('harsh-')and re.fullmatch(r'[1-9][0-9]*',version)and arn==expected,'EXACT_PUBLISHED_FUNCTION_IDENTITY_REQUIRED')
 need(config.get('FunctionName')==name and str(config.get('Version'))==version and base64.b64decode(config['CodeSha256']).hex()==row['package_sha256'],'SAVED_FUNCTION_CODE_MISMATCH')
 return {'role':role,'function_name':name,'qualified_arn':arn,'published_version':version,'package_sha256':row['package_sha256'],'source_freeze_sha256':row['source_freeze_sha256'],'build_manifest_sha256':row['build_manifest_sha256'],'layer_arn':row.get('telemetry_layer_arn'),'saved_tags':row.get('tags'),'cleanup_authorized':False,'live_existence_verified':False,'must_verify_before_delete':['exact current account/region','fresh qualified/unqualified config versus saved code/source/build/version','current ownership tags and durable original creation/deployment receipt','no unowned aliases/versions/consumers','final archive and root cleanup review']}
def ownership(main,output,qualified,binding):
 need(str(main.get('account'))==str(output.get('account'))==ACCOUNT and output.get('region')==REGION,'ACCOUNT_REGION_MISMATCH')
 need(len(main['functions'])==4 and len(output['functions'])==2,'KNOWN_INDEX_CARDINALITY_CHANGED')
 need(qualified.get('qualification_scope')=='LOCAL_LINUX_X86_AND_DEPLOYMENT_METADATA'and qualified.get('deployed_execution')=='NOT_EXERCISED'and qualified.get('output_worker_invocation_count')==0,'OUTPUT_SCOPE_CHANGED_REVIEW_REQUIRED')
 need({r['function_name'] for r in main['functions']}=={f'harsh-lambda-granular-v3-r10-g8e9c080bdedb-223b10ea-m{m}' for m in [1769,3072,6144,10240]},'MAIN_KNOWN_NAME_SET_CHANGED')
 need({r['function_name'] for r in output['functions']}=={f'harsh-lambda-v3-output-bc925309-10f7ff0e-m{m}' for m in [1769,10240]},'OUTPUT_KNOWN_NAME_SET_CHANGED')
 resources=[function('main',r)for r in main['functions']]+[function('output',r)for r in output['functions']]
 b=binding['binding'];arn=b['function_arn'];need(arn=='arn:aws:lambda:us-west-1:356764711652:function:harsh-lambda-granular-v3-r10-analysis-d4565f00e98f:1' and b['code_sha256']=='d4565f00e98f95e80cab5c7cbe627030cdeaed3bf60ebbc579bfa2a0958c0639','KNOWN_AUDITOR_SUBJECT_CHANGED');m=re.fullmatch(r'arn:aws:lambda:us-west-1:356764711652:function:(harsh-[A-Za-z0-9_-]+):([1-9][0-9]*)',arn);need(m is not None and m[2]==str(b['version'])and b.get('campaign_id')==CAMPAIGN,'AUDITOR_IDENTITY_SCOPE')
 resources.append({'role':'auditor','function_name':m[1],'qualified_arn':arn,'published_version':m[2],'package_sha256':b['code_sha256'],'source_manifest_sha256':b['source_sha256'],'session_runtime_source_sha256':b['session_runtime_source_sha256'],'cleanup_authorized':False,'live_existence_verified':False,'saved_tags':None,'unresolved':['original auditor deployment/create/tag ownership proof must be selected and reviewed; binding is not deletion permission']})
 need(len({r['qualified_arn']for r in resources})==7 and len({r['function_name']for r in resources})==7,'DUPLICATE_RESOURCE')
 layer=main['telemetry_layer'];need(layer['arn']==output['telemetry_layer_arn'] and layer['package_sha256']==output['telemetry_layer_sha256'],'SHARED_LAYER_IDENTITY_MISMATCH')
 return {'status':'PENDING_FINAL_ARCHIVE_AND_ROOT_CLEANUP_REVIEW','account':ACCOUNT,'region':REGION,'campaign_id':CAMPAIGN,'known_functions':resources,'known_layer':{'arn':layer['arn'],'layer_name':layer['layer_name'],'version':layer['version'],'package_sha256':layer['package_sha256'],'known_saved_consumers':[r['qualified_arn']for r in resources if r.get('layer_arn')==layer['arn']],'cleanup_authorized':False,'unresolved':['fresh layer identity and all current consumers, including other historical generations, must be checked before deletion']},'not_an_aws_resource_inventory':True,'unresolved':['Other historical deployment/function/layer generations were not enumerated. Known seven is not proof that only seven resources exist.','Final close/archive-upload/remote raw audit/real analysis replay and exact root cleanup review are not complete.'],'delete_operations_implemented':False,'s3_or_input_deletion_allowed':False,'execution_order':['final scientific and platform gates','complete local analysis closure + separate remote raw durability audit','real offline replay and closure upload','fresh complete owned-resource/consumer reconciliation and root review','exact owned function cleanup before last shared layer consumer cleanup','verify absences and record retained storage costs; retain all inputs/evidence']}
def collect(root):
 root=Path(root).resolve();paths=[MAIN,OUTPUT,OUTPUT_QUAL,BINDING,*METADATA];before={r:sha(safe(root,r))for r in paths}
 main,output,q,b=[read(root,r)for r in [MAIN,OUTPUT,OUTPUT_QUAL,BINDING]];need(before[OUTPUT]==q['index_sha256'],'OUTPUT_QUAL_INDEX_CHANGED');cfg=read(root,'config/campaign.json');need(cfg['campaign_id']==CAMPAIGN and str(cfg['aws']['account'])==ACCOUNT and cfg['aws']['region']==REGION,'CAMPAIGN_SCOPE_CHANGED')
 build=read(root,'evidence/build/manifest.json');need(build['source_freeze_sha256']==before['evidence/source/freeze.json'],'BUILD_FREEZE_BINDING_CHANGED')
 cleanup=ownership(main,output,q,b)
 archive={'status':'PENDING_FINAL_CAPTURE_AND_ARCHIVE_CLOSURE','campaign_id':CAMPAIGN,'authority_files':[{'path':r,'sha256':h,'bytes':safe(root,r).stat().st_size}for r,h in before.items()],'scope':'Hash-bound metadata authorities only, not payload presence/durability verification. No tree/prefix enumeration.','required_completion_sets':[{'subject':'actual current sources/dependencies/patches/build recipe/native binaries','authority':'current freeze/build plus actual archived bytes and source package receipts'},{'subject':'32 original inputs and20 main +31 auxiliary references/catalogs','authority':'remote-full/head manifests and fixed independent reference/export provenance'},{'subject':'all ordinary accepted/failed/ambiguous/reconciled attempts and raw traces/platform logs','authority':'native ledgers, per-attempt indexes, auditor fullGET proofs and immutable local/remote references; enumerate only under later reviewed scope'},{'subject':'actual model fit/prediction/evaluation/report and analysis code/dependency closure','authority':'future actual scientific freeze/receipts and local-analysis archive manifest; not present in this pending inventory'},{'subject':'protected-block integrity-only closure','authority':'future dedicated safe counts/hash/pass-fail receipt; no protected tree or payload enumeration by this builder'},{'subject':'final journal and actions, restoration pointers and retained-storage cost accounting','authority':'journal-at-close snapshot plus final terminal/upload/replay/cleanup receipts'}],'unresolved':['Final evidence/closure/index.json not produced by this builder.','Complete remote raw audit is separate from retained local-analysis replay; no partial cache is called a full offline raw archive.','Future controller/role/model source identities must be refreshed through a new exact pending inventory after scientific promotion.'],'sdk_calls':0,'protected_payloads_opened':False}
 after={r:sha(safe(root,r))for r in paths};need(before==after,'AUTHORITY_CHANGED_DURING_PREPARATION');return archive,cleanup

def output_path(output):
 output=Path(output).absolute();need(output.parent==HERE and output.name not in ('','..')and not output.exists()and not output.is_symlink(),'FRESH_DIRECT_CHILD_REQUIRED');p=output
 while p!=p.parent:need(not p.is_symlink(),'OUTPUT_ANCESTOR_SYMLINK');p=p.parent
 return output
def publish(output,archive,cleanup):
 output=output_path(output);output.mkdir(mode=0o700)
 for name,value in [('archive-inventory.pending.json',archive),('cleanup-ownership.pending.json',cleanup)]:
  with(output/name).open('x')as f:json.dump(value,f,indent=2,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
 return {'status':'PENDING_ONLY_NO_AWS_NO_DELETION','output':str(output),'known_function_count':len(cleanup['known_functions'])}
def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--output',type=Path);a=p.parse_args();need(a.root.resolve()==ROOT,'EXACT_CAPTURE_ROOT')
 if a.output is None:print(json.dumps({'status':'PENDING_METADATA_PREPARATION_NO_INPUTS_OPENED','aws_calls':0}));return
 output_path(a.output);archive,cleanup=collect(a.root);print(json.dumps(publish(a.output,archive,cleanup),sort_keys=True))
if __name__=='__main__':main()
