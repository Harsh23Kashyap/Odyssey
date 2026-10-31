"""Root-executed local source promotion; no gate or cloud operations."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import uuid

BASE='evidence/qualification/'
HERE=BASE+'calibration-epoch-promotion-v1/'
REVIEW=BASE+'calibration-epoch-controller-review-v1/review-native-integration-v2.json'
REVIEW_SHA='b167aec1e2bc09f965355773baf1e8b458c0fa6fa14819685daa0bb9b1e20eba'
PLATFORM_INVENTORY_SHA='603424c73dcf9c4d2d0a3c53f010ebd7bb0c2b825ab359b0e7f41b9aca2518d5'
ISSUER_SHA='6924929a224b0a45af6aac0285e7f61d3d67f5c06691b42f8c7336c72694d9dc'

def need(ok,code):
    if not ok:raise ValueError(code)

def sha(raw):return hashlib.sha256(raw).hexdigest()

def path(root,relative):
    root=Path(root).resolve();r=Path(relative)
    need(not r.is_absolute() and '..' not in r.parts,'RELATIVE_PATH_REQUIRED')
    need(not any('reserve' in p.lower() or 'confirmation' in p.lower() for p in r.parts),'PROTECTED_PATH')
    p=root
    for part in r.parts:p=p/part;need(not p.is_symlink(),'SYMLINK')
    return p

def reference(root,relative):
    raw=path(root,relative).read_bytes();return {'path':relative,'bytes':len(raw),'sha256':sha(raw)}

def encoded(value):return (json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()

def sync_directory(directory):
    fd=os.open(directory,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)

def exclusive(root,relative,raw):
    target=path(root,relative);target.parent.mkdir(parents=True,exist_ok=True)
    with target.open('xb') as out:out.write(raw);out.flush();os.fsync(out.fileno())
    sync_directory(target.parent)

def checked_inventory(root,folder,expected):
    inventory=BASE+folder+'/source-identities.json';raw=path(root,inventory).read_bytes();need(sha(raw)==expected,'INVENTORY_CHANGED:'+folder)
    value=json.loads(raw);files=value['files']
    refs=[dict(v,path=BASE+folder+'/'+k) for k,v in files.items()] if isinstance(files,dict) else files
    for ref in refs:need(reference(root,ref['path'])==ref,'INVENTORIED_SOURCE_CHANGED:'+ref['path'])
    return {'inventory':reference(root,inventory),'files':refs}

def review_sources(root):
    raw=path(root,REVIEW).read_bytes();need(sha(raw)==REVIEW_SHA,'REVIEW_CHANGED')
    review=json.loads(raw);need(review['status']=='BOUNDED_GO_FOR_REVIEWED_SOURCE_AND_STATIC_POLICY_PROMOTION_NOT_CLOUD_ADMISSION','PROMOTION_REVIEW_NOT_GO')
    verified={folder:checked_inventory(root,folder,value['sha256']) for folder,value in review['inventories'].items()}
    verified['calibration-epoch-platform-candidate-v1']=checked_inventory(root,'calibration-epoch-platform-candidate-v1',PLATFORM_INVENTORY_SHA)
    return verified

def issuer(root):
    p=path(root,BASE+'calibration-epoch-issuer-v1/issue_epoch.py');need(sha(p.read_bytes())==ISSUER_SHA,'ISSUER_CHANGED')
    spec=importlib.util.spec_from_file_location('frozen_promotion_issuer',p);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def recompute_policy(root):
    # Previous identities come from the already frozen compatibility source and its receipt.
    active=path(root,'python/archive_auditor_binding.json');value=json.loads(active.read_bytes())
    receipt=path(root,value['compatibility']['receipt_path']);need(sha(receipt.read_bytes())==value['compatibility']['receipt_sha256'],'COMPATIBILITY_RECEIPT_CHANGED')
    previous=json.loads(receipt.read_bytes())['previous_deployment_generation']
    for role in ('index','source_freeze','build_manifest'):
        need(sha(path(root,previous[role+'_path']).read_bytes())==previous[role+'_sha256'],'PREVIOUS_IDENTITY_CHANGED')
    return issuer(root).make_policy(root,previous['index_path'],previous['source_freeze_path'],previous['build_manifest_path'])

def prepare(root):
    review_sources(root);raw=encoded(recompute_policy(root));destination=HERE+'static-policy.candidate.json'
    if path(root,destination).exists():need(path(root,destination).read_bytes()==raw,'CANDIDATE_POLICY_CHANGED')
    else:exclusive(root,destination,raw)
    return {'status':'STATIC_POLICY_PREPARED_NOT_INSTALLED','candidate':reference(root,destination),'invoke_allowed':False}

def plan(root):
    verified=review_sources(root);candidate=HERE+'static-policy.candidate.json'
    need(path(root,candidate).read_bytes()==encoded(recompute_policy(root)),'CANDIDATE_POLICY_NOT_REPRODUCIBLE')
    folder=BASE+'calibration-epoch-native-integration-v2/'
    # Module first, activation policy last. No partially installed source set enables the epoch flag.
    copies=[(folder+'calibration_epoch_admission.py','python/calibration_epoch_admission.py',None),
      (BASE+'calibration-epoch-platform-candidate-v1/platform_epoch.py','python/calibration_epoch_platform.py',None)]
    for name in ('archive.py','campaign.py','controller.py','platform_logs.py'):
        copies.append((folder+name,'python/'+name,folder+'original-'+name))
    copies.append((candidate,'python/calibration_epoch_binding.json',None))
    rows=[]
    for source,destination,before in copies:
        rows.append({'source':reference(root,source),'destination':destination,
          'before':reference(root,before) if before else None,'after':reference(root,source)})
    return {'schema_version':1,'review':reference(root,REVIEW),'inventories':{k:v['inventory'] for k,v in verified.items()},
       'policy':reference(root,candidate),'writes':rows,'cloud_admission':False}

def current_state(root,row):
    p=path(root,row['destination'])
    if not p.exists():return 'BEFORE' if row['before'] is None else 'INVALID'
    raw=p.read_bytes()
    if sha(raw)==row['after']['sha256'] and len(raw)==row['after']['bytes']:return 'AFTER'
    before=row['before']
    if before and sha(raw)==before['sha256'] and len(raw)==before['bytes']:return 'BEFORE'
    return 'INVALID'

def dry_run(root):
    value=plan(root)
    need(not path(root,HERE+'promotion-intent.json').exists(),'PROMOTION_ALREADY_STARTED_USE_INSTALL_TO_RECONCILE')
    states={row['destination']:current_state(root,row) for row in value['writes']}
    need(all(s=='BEFORE' for s in states.values()),'ACTIVE_FILES_NOT_EXACT_ORIGINALS_OR_NEW_MODULE_PRESENT')
    return {'status':'DRY_RUN_EXACT_SOURCE_PROMOTION_READY','review_sha256':REVIEW_SHA,'files':states,'invoke_allowed':False}

def install(root):
    # Root must call this explicitly after independent tool review. Holding the native campaign lock
    # prevents cooperating campaign commands during the finite local replacement transaction.
    sys.path.insert(0,str(root/'python'))
    from actions import campaign_lock
    with campaign_lock(root):
        value=plan(root);intent_path=HERE+'promotion-intent.json';intent=path(root,intent_path)
        states={r['destination']:current_state(root,r) for r in value['writes']}
        need(all(s in ('BEFORE','AFTER') for s in states.values()),'UNREVIEWED_ACTIVE_BYTES')
        if intent.exists():need(json.loads(intent.read_bytes())==value,'PROMOTION_INTENT_CHANGED')
        else:
            need(all(s=='BEFORE' for s in states.values()),'UNEXPLAINED_PARTIAL_PROMOTION')
            # Preserve exact originals before the durable intent and before every active write.
            for row in value['writes']:
                if row['before']:
                    before=path(root,row['destination']).read_bytes();need(sha(before)==row['before']['sha256'],'BEFOREIMAGE_CHANGED')
                    target=HERE+'beforeimages/'+row['before']['sha256']
                    if path(root,target).exists():need(path(root,target).read_bytes()==before,'BEFOREIMAGE_CONFLICT')
                    else:exclusive(root,target,before)
            exclusive(root,intent_path,encoded(value))
        for row in value['writes']:
            before=row['before']
            if before:need(reference(root,HERE+'beforeimages/'+before['sha256'])['sha256']==before['sha256'],'BEFOREIMAGE_MISSING_OR_CHANGED')
            state=current_state(root,row);need(state in ('BEFORE','AFTER'),'RESUME_BYTES_CHANGED')
            if state=='AFTER':continue
            data=path(root,row['source']['path']).read_bytes();need(sha(data)==row['after']['sha256'],'SOURCE_CHANGED_DURING_INSTALL')
            destination=path(root,row['destination']);destination.parent.mkdir(parents=True,exist_ok=True)
            temporary=destination.with_name('.'+destination.name+'.epoch-'+sha(encoded(value))[:16]+'.tmp')
            need(not temporary.is_symlink(),'PROMOTION_TEMP_SYMLINK')
            if temporary.exists():
                need(temporary.read_bytes()==data,'PROMOTION_TEMP_CONFLICT')
            else:
                with temporary.open('xb') as stream:stream.write(data);stream.flush();os.fsync(stream.fileno())
            need(current_state(root,row)=='BEFORE','ACTIVE_CHANGED_DURING_INSTALL')
            os.replace(temporary,destination);sync_directory(destination.parent)
            need(current_state(root,row)=='AFTER','ACTIVE_WRITE_VERIFICATION_FAILED')
        complete={'schema_version':1,'status':'EXACT_REVIEWED_LOCAL_SOURCES_INSTALLED_NOT_CLOUD_ADMISSION',
           'intent_ref':reference(root,intent_path),'review_sha256':REVIEW_SHA,
           'installed':[reference(root,r['destination']) for r in value['writes']],'invoke_allowed':False}
        output=HERE+'promotion-complete.json'
        if path(root,output).exists():need(json.loads(path(root,output).read_bytes())==complete,'COMPLETION_CONFLICT')
        else:exclusive(root,output,encoded(complete))
        return complete

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--root',type=Path,required=True)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--prepare',action='store_true');mode.add_argument('--dry-run',action='store_true');mode.add_argument('--install',action='store_true',help='Root executor only, after exact tool review; no cloud admission.')
    args=parser.parse_args(argv);root=args.root.resolve(strict=True)
    result=prepare(root) if args.prepare else dry_run(root) if args.dry_run else install(root)
    print(json.dumps(result,sort_keys=True));return result
if __name__=='__main__':main()
