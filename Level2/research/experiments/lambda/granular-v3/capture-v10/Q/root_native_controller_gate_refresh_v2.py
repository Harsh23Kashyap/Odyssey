"""Root-reviewed three-file metadata correction; no source or cloud changes."""
import argparse
import hashlib
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path.cwd()
BASE = 'Q/readiness-native-controller-gate-refresh-v1'
DRAFT = BASE+'/proposal-v2'
ISSUED = BASE+'/root-issued-v1'
RUN = BASE+'/root-installation-v1'
PLAN_SHA = 'ea2732543c7390ce45421285e1240e968359c2dcf7948bee6b2ab7b287eb3a93'
def sha(raw): return hashlib.sha256(raw).hexdigest()
def encode(doc): return (json.dumps(doc,sort_keys=True,indent=2)+'\n').encode()
def ref(path,raw): return {'path':path,'bytes':len(raw),'sha256':sha(raw)}
def read_ref(r):
    path = ROOT/r['path']
    assert path.is_file() and not path.is_symlink()
    raw = path.read_bytes()
    assert len(raw)==r['bytes'] and sha(raw)==r['sha256'], 'REF_DRIFT:'+r['path']
    return raw
def durable(path,raw):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as f: f.write(raw);f.flush();os.fsync(f.fileno())
    fd=os.open(path.parent,os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)
def event(path,doc):
    with path.open('ab') as f: f.write(encode(doc));f.flush();os.fsync(f.fileno())
def plan():
    raw=(ROOT/DRAFT/'proposal.json').read_bytes()
    assert sha(raw)==PLAN_SHA
    doc=json.loads(raw)
    assert doc['schema']=='readiness-native-controller-gate-refresh-proposal-v2'
    assert doc['status']=='Q_ONLY_PROPOSAL_ROOT_REVIEW_REQUIRED_NOT_INSTALLED'
    for key in ('active_build_manifest_ref','active_source_freeze_ref','current_controller_gate_ref'):
        read_ref(doc[key])
    for group in ('active_bridge_v3_refs','active_cap_documents'):
        for row in doc[group].values():read_ref(row)
    assert doc['active_cap_documents']['candidate']['path']=='Q/runtime99-cohort-observer-transition-v1/cap-bootstrap-v1/candidate-v6.json'
    expected='evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/'
    assert doc['canonical_targets']=={'candidate':expected+'candidate.json','review':expected+'root-review-v1.json','activation':expected+'activation-v1.json'}
    assert doc['preserved_limits']=={'all_previous_dispatches_remain_charged':True,'global_attempt_limit':15584,'readiness_attempt_limit':231}
    for row in doc['beforeimage_refs'].values():read_ref(row)
    doc['beforeimages']=doc['beforeimage_refs'];doc['proposed_candidate_ref']=doc['proposed_document_refs']['candidate']
    return doc
def load_issued():
    p=ROOT/ISSUED/'root-decision.json';raw=p.read_bytes();decision=json.loads(raw)
    assert decision['issuer_ref']==ref(str(Path(__file__).resolve().relative_to(ROOT)),Path(__file__).read_bytes())
    docs={name:read_ref(r) for name,r in decision['issued_refs'].items()}
    return decision,docs,ref(str(p.relative_to(ROOT)),raw)
def validate(docs,targets,overlay):
    sys.path.insert(0,str(ROOT/'python'))
    import campaign
    from current_native_qualification_transition import verify
    from controller import resolve_operation_generation
    from deployment_generation import load_generation_index
    from readiness_budget_epoch_admission import prepare_readiness_context,_check_locked_context
    original=Path.read_bytes
    lookup={(ROOT/targets[name]).resolve():body for name,body in docs.items()}
    def read(path): return lookup[path.resolve()] if overlay and path.resolve() in lookup else original(path)
    with patch.object(Path,'read_bytes',read):
        config=campaign.configuration(ROOT)
        qualified=verify(ROOT,json.loads((ROOT/'config/telemetry-allocation-contract-v2.json').read_bytes()))
        assert qualified['status']=='QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION'
        worker=campaign.build_artifact_path(ROOT,'worker_package_path','worker.zip')
        layer=campaign.build_artifact_path(ROOT,'telemetry_layer_path','telemetry-layer.zip')
        generation,_=resolve_operation_generation(ROOT,config,worker,layer,purpose='readiness')
        index=load_generation_index(generation,config)
        target=next(r for r in index['functions'] if r['memory_mb']==10240)
        context=prepare_readiness_context(ROOT,config,generation,index,target)
        _check_locked_context(ROOT,context,generation,index,target)
        assert context.native_epoch_binding is not None
    return {'status':'FULL_PRODUCTION_NATIVE_AND_READINESS_CONTEXT_VALIDATED','overlay_used':overlay,
        'query_invoked':False,'cloud_calls':False,'source_changed':False}

def main():
    ap=argparse.ArgumentParser();ap.add_argument('mode',choices=['issue','verify','install']);ap.add_argument('--decision-sha256');args=ap.parse_args()
    if args.mode=='issue':
        p=plan();before={name:read_ref(r) for name,r in p['beforeimages'].items()}
        candidate=json.loads((ROOT/DRAFT/'proposed/candidate.json').read_bytes())
        old=json.loads(before['candidate']);expected=dict(old);expected['native_transition_gate_ref']=p['current_controller_gate_ref']
        assert candidate==expected
        body=encode(candidate);candidate_ref=ref(p['canonical_targets']['candidate'],body)
        assert candidate_ref==p['proposed_candidate_ref']
        review=json.loads(before['review']);review['candidate_ref']=candidate_ref
        review['reviewed_utc']=datetime.now(timezone.utc).isoformat(timespec='microseconds')
        review_raw=encode(review)
        activation=json.loads(before['activation']);activation['candidate_ref']=candidate_ref;activation['root_review_sha256']=sha(review_raw)
        docs={'candidate':body,'review':review_raw,'activation':encode(activation)}
        for doc in (candidate,review,activation):
            assert doc.get('campaign_admission',False) is False
        result=validate(docs,p['canonical_targets'],True)
        decision={'schema':'root-readiness-native-controller-gate-metadata-refresh-v1','status':'ROOT_REVIEWED_THREE_FILE_METADATA_REFRESH_ONLY',
            'reviewed_utc':review['reviewed_utc'],'reviewed_by':'root','plan_ref':ref(DRAFT+'/proposal.json',(ROOT/DRAFT/'proposal.json').read_bytes()),
            'issuer_ref':ref(str(Path(__file__).resolve().relative_to(ROOT)),Path(__file__).read_bytes()),
            'targets':p['canonical_targets'],'beforeimages':p['beforeimages'],'issued_refs':{},
            'limits_unchanged':True,'global_attempt_limit':15584,'readiness_attempt_limit':231,
            'source_freeze_ref':p['active_source_freeze_ref'],'build_ref':p['active_build_manifest_ref'],
            'authority':{'local_metadata_install':True,'campaign_admission':False,'deployment_authorized':False,'cloud_calls':False,'query_invoked':False,'reserve_access':False}}
        for name,raw in docs.items():
            rel=ISSUED+'/'+name+'.json';durable(ROOT/rel,raw);decision['issued_refs'][name]=ref(rel,raw)
        raw=encode(decision);durable(ROOT/ISSUED/'root-decision.json',raw)
        print(json.dumps({'status':'ROOT_REVIEW_ISSUED_NOT_INSTALLED','decision_ref':ref(ISSUED+'/root-decision.json',raw),'validation':result}));return
    decision,docs,decision_ref=load_issued()
    assert decision['targets']==plan()['canonical_targets']
    assert decision['authority']=={'local_metadata_install':True,'campaign_admission':False,'deployment_authorized':False,'cloud_calls':False,'query_invoked':False,'reserve_access':False}
    if args.mode=='verify':
        for r in decision['beforeimages'].values():read_ref(r)
        print(json.dumps(validate(docs,decision['targets'],True)));return
    assert args.decision_sha256==decision_ref['sha256'],'DECISION_SHA_REQUIRED'
    sys.path.insert(0,str(ROOT/'python'))
    from actions import campaign_lock
    with campaign_lock(ROOT):
        before={name:read_ref(r) for name,r in decision['beforeimages'].items()}
        validate(docs,decision['targets'],True)
        folder=ROOT/RUN;folder.mkdir(exist_ok=False)
        for name,raw in before.items():durable(folder/(name+'-before.json'),raw)
        durable(folder/'STARTED.json',encode({'status':'STARTED_NO_CANONICAL_WRITE_YET','decision_ref':decision_ref}))
        try:
            for name in ('candidate','review','activation'):
                read_ref(decision['beforeimages'][name]);target=ROOT/decision['targets'][name]
                event(folder/'operations.jsonl',{'status':'WRITE_INTENT','name':name,'target':str(target.relative_to(ROOT)),'sha256':sha(docs[name])})
                temp=target.with_name('.metadata-'+uuid.uuid4().hex+'.tmp');durable(temp,docs[name]);os.replace(temp,target)
                fd=os.open(target.parent,os.O_RDONLY)
                try:os.fsync(fd)
                finally:os.close(fd)
                event(folder/'operations.jsonl',{'status':'WRITE_COMPLETED','name':name,'sha256':sha(target.read_bytes())})
            result=validate(docs,decision['targets'],False)
            durable(folder/'terminal.json',encode({'status':'THREE_METADATA_FILES_INSTALLED_AND_PRODUCTION_CONTEXT_VERIFIED','validation':result,'query_invoked':False}))
            print(json.dumps({'status':'THREE_METADATA_FILES_INSTALLED_AND_PRODUCTION_CONTEXT_VERIFIED','decision_ref':decision_ref}))
        except Exception as exc:
            durable(folder/'terminal.json',encode({'status':'PARTIAL_INSTALL_REQUIRES_MANUAL_RECONCILIATION','error':type(exc).__name__+':'+str(exc),'query_invoked':False}))
            raise
if __name__=='__main__':main()
