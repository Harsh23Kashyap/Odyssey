"""Read-only current worker inventory; never authorizes or performs deletion."""
from pathlib import Path
import datetime,json,hashlib,base64
import boto3
from botocore.config import Config
P=Path(__file__).resolve().parent
C=P.parents[1]
def now(): return datetime.datetime.now(datetime.timezone.utc).isoformat()
def save(name,v):
    with (P/name).open('x') as f: json.dump(v,f,indent=2,sort_keys=True);f.write('\n')
def selected(v):
    return {k:v[k] for k in ('FunctionName','FunctionArn','Version','CodeSha256','MemorySize','Timeout','Runtime','Architectures','Layers','RevisionId','State','LastUpdateStatus','LastModified') if k in v}
save('STARTED.json',{'status':'STARTED','started_utc':now(),'operation':'Read known worker configuration, tags, aliases and versions','resource_mutation':False,'query_invoked':False,'reserve_access':False})
try:
    p=C/'Q/final-cleanup-readiness-20261109-v2/cleanup-ownership.pending.v2.json'
    doc=json.loads(p.read_bytes()); s=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
    cfg=Config(connect_timeout=8,read_timeout=30,retries={'max_attempts':2})
    identity=s.client('sts',config=cfg).get_caller_identity(); assert identity['Account']=='356764711652'
    client=s.client('lambda',config=cfg); results=[]
    for binding in doc['known_current_function_bindings']:
        name=binding['function_name']; qualified=client.get_function_configuration(FunctionName=name,Qualifier=binding['version'])
        current=client.get_function_configuration(FunctionName=name)
        arn=current['FunctionArn']; tags=client.list_tags(Resource=arn)['Tags']
        aliases=[{k:a[k] for k in ('AliasArn','Name','FunctionVersion','RoutingConfig','RevisionId') if k in a} for page in client.get_paginator('list_aliases').paginate(FunctionName=name) for a in page['Aliases']]
        versions=[selected(v) for page in client.get_paginator('list_versions_by_function').paginate(FunctionName=name) for v in page['Versions']]
        expected=base64.b64encode(bytes.fromhex(binding['package_sha256'])).decode()
        row={'function_name':name,'qualified':selected(qualified),'latest':selected(current),'tags':tags,'aliases':aliases,'versions':versions,'package_sha_matches':qualified.get('CodeSha256')==expected,'memory_matches':qualified['MemorySize']==binding['memory_mb'],'layer_matches':binding['telemetry_layer_arn'] in [v['Arn'] for v in qualified.get('Layers',[])],'campaign_tag_matches':tags.get('campaign')==doc['campaign_id'],'cleanup_authorized':False}
        save(name+'.json',row);results.append(row)
    save('result.json',{'status':'KNOWN_CURRENT_WORKERS_READ_ONLY_INVENTORIED','finished_utc':now(),'source_binding_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'functions':results,'all_bindings_match':all(all(r[k] for k in ('package_sha_matches','memory_matches','layer_matches','campaign_tag_matches')) for r in results),'complete_historical_inventory':False,'all_layer_consumers_verified':False,'cleanup_authorized':False,'resource_mutation':False,'query_invoked':False,'reserve_access':False})
    print('Read-only inventory completed:',len(results),'workers; no deletion authorized.')
except BaseException as e:
    save('failed.json',{'status':'FAILED','finished_utc':now(),'error_type':type(e).__name__,'error':str(e),'resource_mutation':False});raise
