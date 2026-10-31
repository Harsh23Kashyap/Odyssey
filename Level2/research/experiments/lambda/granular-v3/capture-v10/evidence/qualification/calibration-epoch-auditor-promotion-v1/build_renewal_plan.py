"""Root-owned exact canonical-renewal plan builder. Default is read-only/pending."""
import argparse
import hashlib
import json
import os
from pathlib import Path

BASE='evidence/qualification/'
HERE=BASE+'calibration-epoch-auditor-promotion-v1/'
RENEWAL=BASE+'calibration-epoch-canonical-renewal-v1/'
RENEWAL_INVENTORY_SHA='2e6a087c122cf729095da0f7e24b3831cbdd29099d596e9a96b972939e4a313d'
COMPATIBILITY_SHA='978f850227c5371c8215a9bd602b176fe778a9d2ad6c8195222bcba59336a8e0'
PROMOTIONS=(
 ('ea9c70b31e64420f9b54482aa5755b14','de00647d63e52dda2acd68ab82d9b9579bd0d9e8cbcd662389262aee3dcd34f5',
  BASE+'calibration-epoch-promotion-v1/','56b7f1b333bb3aa52bff29cc41b1548da900de2aab108f83a8fabf89c3f245fb','promote.py'),
 ('45cdb0eff058469699ca170a6b26f6b0','1d2d6afcd9b90065c6a605f06f7db0155df79569492b2b36961cb73889e692f3',
  HERE,'8606d82ceb8ef5892761a759bc868bc3bf2bed4c1e5e1206ee0d2ffcc1d07ef1','promote_contract.py'))
CANDIDATES={
 'python/archive.py':BASE+'calibration-epoch-native-integration-v2/archive.py',
 'python/campaign.py':BASE+'calibration-epoch-native-integration-v2/campaign.py',
 'python/platform_logs.py':BASE+'calibration-epoch-native-integration-v2/platform_logs.py',
 'python/controller.py':BASE+'calibration-epoch-auditor-contract-v1/controller.py',
 'python/archive_auditor_session.py':BASE+'calibration-epoch-auditor-contract-v1/archive_auditor_session.py',
 'python/calibration_epoch_admission.py':BASE+'calibration-epoch-auditor-contract-v1/calibration_epoch_admission.py',
 'python/calibration_epoch_platform.py':BASE+'calibration-epoch-platform-candidate-v1/platform_epoch.py',
 'python/calibration_epoch_binding.json':BASE+'calibration-epoch-promotion-v1/static-policy.candidate.json',
 'python/calibration_epoch_auditor_contract.json':BASE+'calibration-epoch-auditor-contract-v1/source-contract.candidate.json',
 'python/calibration_epoch_auditor_review.json':HERE+'review-pointer.candidate.json'}
MODULES=('archive','campaign','controller','platform_logs','archive_auditor_session',
         'calibration_epoch_admission','calibration_epoch_platform','deployment_generation')

def need(ok,code):
    if not ok:raise ValueError(code)

def sha(raw):return hashlib.sha256(raw).hexdigest()

def encoded(value):return (json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()

def regular(root,name,*,exists=True):
    root=Path(root).resolve();relative=Path(name)
    need(not relative.is_absolute() and '..' not in relative.parts and bool(relative.parts),'RELATIVE_PATH_REQUIRED')
    need(not any('reserve' in p.lower() or 'confirmation' in p.lower() for p in relative.parts),'PROTECTED_PATH')
    path=root
    for part in relative.parts:path/=part;need(not path.is_symlink(),'SYMLINK')
    if exists:need(path.is_file(),'FILE_MISSING:'+name)
    return path

def reference(root,name):
    raw=regular(root,name).read_bytes();return {'path':name,'bytes':len(raw),'sha256':sha(raw)}

def bound(root,ref):
    need(reference(root,ref['path'])==ref,'REFERENCE_CHANGED:'+ref['path'])
    return json.loads(regular(root,ref['path']).read_bytes())

def identity(ref):return ref['bytes'],ref['sha256']

def installed_chain(root):
    """Join actual successful commands -> complete -> intent -> source/before/after -> current bytes."""
    latest={};actions=[];evidence=[];last_end=0;superseded=[]
    for aid,terminal_sha,folder,complete_sha,script in PROMOTIONS:
        terminal_ref=reference(root,'evidence/actions/'+aid+'/terminal.json')
        need(terminal_ref['sha256']==terminal_sha,'INSTALL_ACTION_CHANGED')
        terminal=bound(root,terminal_ref)
        need(terminal.get('schema_version')==3 and terminal.get('action_id')==aid
             and terminal.get('status')=='SUCCEEDED' and terminal.get('exit_code')==0
             and terminal.get('cwd')==str(root)
             and terminal.get('argv')==['python3','-B',folder+script,'--root','.','--install'],
             'INSTALL_ACTION_NOT_EXACT_SUCCESS')
        need(type(terminal.get('started_utc_ns')) is int and terminal['started_utc_ns']>=last_end
             and terminal.get('completed_utc_ns',0)>=terminal['started_utc_ns'],'INSTALL_ACTION_ORDER')
        last_end=terminal['completed_utc_ns'];actions.append(terminal_ref)
        complete_ref=reference(root,folder+'promotion-complete.json')
        need(complete_ref['sha256']==complete_sha,'INSTALL_COMPLETE_CHANGED')
        complete=bound(root,complete_ref)
        need(complete.get('schema_version')==1
             and complete.get('status')=='EXACT_REVIEWED_LOCAL_SOURCES_INSTALLED_NOT_CLOUD_ADMISSION'
             and complete.get('invoke_allowed') is False,'INSTALL_COMPLETE_SCOPE')
        intent=bound(root,complete['intent_ref'])
        need(intent.get('cloud_admission') is False and intent.get('schema_version')==1,'INSTALL_INTENT_SCOPE')
        need(intent['review']['sha256']==complete['review_sha256'],'INSTALL_REVIEW_JOIN')
        bound(root,intent['review'])
        writes={row['destination']:row for row in intent['writes']}
        installed={row['path']:row for row in complete['installed']}
        need(len(writes)==len(intent['writes']) and len(installed)==len(complete['installed'])
             and set(writes)==set(installed),'INSTALL_SUBJECT_COVERAGE')
        for name,row in writes.items():
            need(name.startswith('python/'),'INSTALL_NATIVE_SUBJECT_FORBIDDEN')
            source=row['source'];bound_raw=regular(root,source['path']).read_bytes()
            need(reference(root,source['path'])==source and identity(source)==identity(row['after'])
                 and identity(installed[name])==identity(source),'INSTALL_SOURCE_AFTER_JOIN')
            before=row['before']
            if before is not None:
                before_ref=reference(root,folder+'beforeimages/'+before['sha256'])
                need(identity(before_ref)==identity(before),'INSTALL_BEFOREIMAGE_CHANGED')
            if name in latest:
                need(before is not None and identity(before)==identity(latest[name]),'INSTALL_SUPERSESSION_JOIN')
                superseded.append(name)
            latest[name]=installed[name]
        evidence.extend([complete_ref,complete['intent_ref'],intent['review']])
    need(set(latest)==set(CANDIDATES),'FINAL_TEN_SUBJECT_SET')
    rows=[]
    for name,candidate in sorted(CANDIDATES.items()):
        active=reference(root,name);source=reference(root,candidate)
        need(active==latest[name] and identity(active)==identity(source),'CURRENT_INSTALLED_CANDIDATE_JOIN:'+name)
        rows.append({'active_path':name,'candidate_path':candidate,'candidate_bytes':source['bytes'],
                     'candidate_sha256':source['sha256']})
    return rows,actions,evidence,sorted(superseded)

def build(root,*,root_reviewed=False):
    root=Path(root).resolve(strict=True)
    inventory_ref=reference(root,RENEWAL+'source-identities.json')
    need(inventory_ref['sha256']==RENEWAL_INVENTORY_SHA,'RENEWAL_INVENTORY_CHANGED')
    inventory=bound(root,inventory_ref)
    for name,item in inventory['files'].items():
        need(reference(root,RENEWAL+name)==dict(item,path=RENEWAL+name),'RENEWAL_SOURCE_CHANGED')
    rows,actions,evidence,superseded=installed_chain(root)
    compat_ref=reference(root,HERE+'compatibility-plan.json')
    need(compat_ref['sha256']==COMPATIBILITY_SHA,'COMPATIBILITY_PLAN_CHANGED')
    compat=bound(root,compat_ref)
    need(compat.get('schema_version')==1 and compat.get('status')=='PLANNED_EXACT_SOURCE_COMPATIBILITY_NOT_FROZEN_OR_ADMITTED'
         and compat.get('cloud_admission') is False,'COMPATIBILITY_PLAN_SCOPE')
    delta=compat['effective_controller_only_changed_paths']
    need(delta==sorted(set(delta)) and len(delta)==21143,'EFFECTIVE_DELTA_SET')
    delta_sha=sha((json.dumps(delta,sort_keys=True,separators=(',',':'))+'\n').encode())
    need(delta_sha==compat['effective_delta_sha256'],'EFFECTIVE_DELTA_HASH')
    source_contract=compat['calibration_epoch_source_contract']
    need(source_contract.get('cloud_admission') is False,'SOURCE_CONTRACT_SCOPE')
    contract_refs={key:source_contract[key] for key in ('contract_ref','review_pointer_ref','review_ref')}
    for ref in contract_refs.values():bound(root,ref)
    contract=bound(root,contract_refs['contract_ref']);pointer=bound(root,contract_refs['review_pointer_ref'])
    review=bound(root,contract_refs['review_ref'])
    need(pointer['review_ref']==contract_refs['review_ref']
         and review['source_contract_ref']==contract_refs['contract_ref']
         and review['status']=='BOUNDED_GO_FOR_CALIBRATION_EPOCH_AUDITOR_SOURCE_COMPATIBILITY_NOT_CLOUD_ADMISSION',
         'SOURCE_CONTRACT_REVIEW_JOIN')
    for name,expected in contract['managed_source_hashes'].items():
        need(reference(root,name)['sha256']==expected,'SOURCE_CONTRACT_MANAGED_CHANGED')
    tools={name:reference(root,RENEWAL+name) for name in
           ('prepare_epoch_renewal.py','issue_epoch_qualification.py','renewal_contract.py')}
    return {'schema_version':1,'status':'ROOT_REVIEWED_EPOCH_CANONICAL_RENEWAL_PLAN' if root_reviewed else 'PENDING_ROOT_REVIEW_EPOCH_CANONICAL_RENEWAL_PLAN',
       'source_files':rows,'exact_subject_paths':sorted(CANDIDATES),'installation_actions':actions,
       'installation_evidence':evidence,'installation_chain_summary':{'exact_command_actions':2,'final_installed_subjects':10,
          'superseded_subjects':superseded,'complete_intent_source_beforeimage_current_joins_verified':True},
       'active_module_sha256':{name:reference(root,'python/'+name+'.py')['sha256'] for name in MODULES},
       'tool_refs':tools,'expected_effective_delta_count':len(delta),'expected_effective_delta_sha256':delta_sha,
       'source_contract_references':contract_refs,'compatibility_plan_ref':compat_ref,
       'cloud_admission':False,'future_source_freeze_or_build_hash_embedded':False}

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True);parser.add_argument('--write',action='store_true')
    parser.add_argument('--root-reviewed',action='store_true',help='Root explicitly declares review of the exact generated plan; no approval is inferred.')
    parser.add_argument('--output');args=parser.parse_args(argv)
    root=args.root.resolve(strict=True);value=build(root,root_reviewed=args.root_reviewed);raw=encoded(value)
    if args.write:
        need(args.root_reviewed and args.output,'ROOT_REVIEW_AND_OUTPUT_REQUIRED')
        need(args.output.startswith(HERE),'OUTPUT_SCOPE')
        path=regular(root,args.output,exists=False);path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('xb') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
        fd=os.open(path.parent,os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)
    result={'status':'ROOT_REVIEWED_PLAN_WRITTEN' if args.write else 'READ_ONLY_EXACT_PLAN_PREFLIGHT',
       'plan_status':value['status'],'plan_sha256':sha(raw),'plan_bytes':len(raw),
       'subjects':len(value['source_files']),'effective_delta_count':value['expected_effective_delta_count'],
       'installation_chain':value['installation_chain_summary'],'actual_plan_written':args.write,'cloud_admission':False}
    if args.write:result['output_ref']=reference(root,args.output)
    print(json.dumps(result,sort_keys=True));return result

if __name__=='__main__':main()
