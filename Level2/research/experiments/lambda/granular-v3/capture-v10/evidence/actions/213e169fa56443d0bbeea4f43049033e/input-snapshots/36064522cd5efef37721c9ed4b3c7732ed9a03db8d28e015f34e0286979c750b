"""Diagnostic comparison of original catalog and worker precollection plans.

No fields from this report replace preinvoke inputs or original predictions.
Node IDs are preorder identities, not an inferred optimal tree alignment.
"""
import copy
import difflib
import hashlib
import math
from workloads import digest
from rust_debug import NORMALIZATION_VERSION,DebugSyntaxError,normalize_debug,normalized_sha256

PARITY_CONTRACT='verified-canonical-nodes-features-v2'
PLAN_CANONICALIZATION='canonical-input-files-v2'
REQUIRED_INPUT_FEATURES=('input_bytes','input_rows','object_count','memory_mb','target_partitions')

NODE_FIELDS=('name','family','partition_count','parent_ids','schema','properties','static_features','estimates')

def _fingerprint(snapshot):
    original=copy.deepcopy(snapshot.get('plan_fingerprint'))
    canonical=snapshot.get('canonical_physical_plan')
    if not isinstance(original,dict) or not isinstance(original.get('version'),str) or not isinstance(original.get('sha256'),str):
        return {'original':original,'validation':'UNAVAILABLE'}
    if original['version'] != PLAN_CANONICALIZATION:
        return {'original':original,'validation':'UNSUPPORTED_VERSION'}
    sha=original['sha256']
    if len(sha)!=64 or any(c not in '0123456789abcdef' for c in sha):
        return {'original':original,'validation':'INVALID_FINGERPRINT'}
    if canonical is None:return {'original':original,'validation':'TEXT_NOT_AVAILABLE'}
    if not isinstance(canonical,str):return {'original':original,'validation':'INVALID_CANONICAL_TEXT'}
    actual=hashlib.sha256(canonical.encode()).hexdigest()
    return {'original':original,'validation':'VERIFIED' if actual==sha else 'CANONICAL_HASH_MISMATCH','computed_sha256':actual}

def _changes(before,after):
    return [{'field':key,'before_available':key in before,'after_available':key in after,
             'before':copy.deepcopy(before.get(key)),'after':copy.deepcopy(after.get(key))}
            for key in sorted(before.keys()|after.keys()) if (key in before)!=(key in after) or before.get(key)!=after.get(key)]

def _nodes(snapshot):
    raw=snapshot.get('nodes')
    if not isinstance(raw,list) or not raw:return None,'NODES_NOT_AVAILABLE'
    result={}
    for node in raw:
        if not isinstance(node,dict) or not isinstance(node.get('node_id'),int) or isinstance(node['node_id'],bool) or node['node_id'] in result:
            return None,'INVALID_OR_DUPLICATE_NODE_ID'
        result[node['node_id']]={key:copy.deepcopy(node[key]) for key in NODE_FIELDS if key in node}
    return result,'AVAILABLE'

def _normalized_nodes(nodes):
    if nodes is None:return None,[]
    normalized=copy.deepcopy(nodes)
    details=[]
    invalid=False
    for node_id,node in normalized.items():
        for field,root_type in (('properties','PlanProperties'),('schema','Schema')):
            try:
                value=normalize_debug(node.get(field),expected_root=root_type)
            except DebugSyntaxError as error:
                details.append({'node_id':node_id,'field':field,'status':'UNAVAILABLE','reason':str(error)})
                invalid=True
            else:
                node[field]=value
                details.append({'node_id':node_id,'field':field,'status':'NORMALIZED','normalized_sha256':normalized_sha256(value)})
    return (None if invalid else normalized),details


def compare_plan_snapshots(preinvoke, postplan):
    """Return a complete JSON-safe diagnostic; missing snapshots stay explicit."""
    if not isinstance(preinvoke,dict) or not isinstance(postplan,dict):
        return {'schema_version':1,'status':'UNAVAILABLE','reason':'MISSING_SNAPSHOT',
                'prediction_inputs_replaced':False,'worker_precollection_prediction':{'status':'NOT_ENABLED_CAPTURE_ONLY'}}
    before_fp,after_fp=_fingerprint(preinvoke),_fingerprint(postplan)
    if any(x['validation'] != 'VERIFIED' for x in (before_fp,after_fp)):
        parity='UNAVAILABLE_OR_INVALID'
    elif before_fp['original']['version']!=after_fp['original']['version']:parity='VERSION_MISMATCH'
    else:parity='MATCH' if before_fp['original']==after_fp['original'] else 'MISMATCH'
    raw_before,bstatus=_nodes(preinvoke);raw_after,astatus=_nodes(postplan)
    raw_changed=[{'node_id':i,'changes':_changes(raw_before[i],raw_after[i])} for i in sorted(raw_before.keys()&raw_after.keys()) if raw_before[i]!=raw_after[i]] if raw_before is not None and raw_after is not None else None
    before,bnorm=_normalized_nodes(raw_before);after,anorm=_normalized_nodes(raw_after)
    normalization_status='COMPLETE' if before is not None and after is not None else 'UNAVAILABLE'
    changed=[];added=[];removed=[];edges={};structure='UNAVAILABLE'
    if before is not None and after is not None:
        added=[{'node_id':i,'node':after[i]} for i in sorted(after.keys()-before.keys())]
        removed=[{'node_id':i,'node':before[i]} for i in sorted(before.keys()-after.keys())]
        changed=[{'node_id':i,'changes':_changes(before[i],after[i])} for i in sorted(before.keys()&after.keys()) if before[i]!=after[i]]
        bedges={(parent,node) for node,v in before.items() for parent in v.get('parent_ids',[])}
        aedges={(parent,node) for node,v in after.items() for parent in v.get('parent_ids',[])}
        edges={'added':[list(x) for x in sorted(aedges-bedges)],'removed':[list(x) for x in sorted(bedges-aedges)]}
        structure='MATCH' if not added and not removed and not changed else 'MISMATCH'
    raw_before=_feature_values(preinvoke);raw_after=_feature_values(postplan)
    feature_changes=_changes(raw_before,raw_after) if isinstance(raw_before,dict) and isinstance(raw_after,dict) else None
    bc,ac=preinvoke.get('canonical_physical_plan'),postplan.get('canonical_physical_plan')
    text_diff=list(difflib.unified_diff(bc.splitlines(),ac.splitlines(),fromfile='original-catalog',tofile='worker-precollection',lineterm='')) if isinstance(bc,str) and isinstance(ac,str) else None
    status='UNAVAILABLE' if normalization_status!='COMPLETE' else 'MISMATCH' if feature_changes or parity in ('MISMATCH','VERSION_MISMATCH') or structure=='MISMATCH' else 'MATCH' if parity=='MATCH' and structure=='MATCH' and feature_changes == [] else 'UNAVAILABLE'
    return {'schema_version':2,'status':status,'fingerprint_comparison':parity,'structure_comparison':structure,
        'catalog_fingerprint':before_fp,'worker_fingerprint':after_fp,
        'catalog_snapshot':copy.deepcopy(preinvoke),'catalog_snapshot_sha256':digest(preinvoke),'worker_snapshot_sha256':digest(postplan),
        'normalization':{'version':NORMALIZATION_VERSION,'status':normalization_status,'catalog':bnorm,'worker':anorm},
        'raw_changed_nodes':raw_changed,
        'catalog_nodes_status':bstatus,'worker_nodes_status':astatus,'added_nodes':added,'removed_nodes':removed,'changed_nodes':changed,'edges':edges,
        'feature_comparison':{'status':'UNAVAILABLE' if feature_changes is None else 'CHANGED' if feature_changes else 'MATCH','changes':feature_changes},
        'canonical_text_diff':text_diff,'node_comparison_semantics':'Same preorder node IDs; insertion may shift later IDs. Debug comparison normalizes only the five pinned hash collections, preserving every other order. No semantic rematching is inferred.',
        'observed_operator_probe_status':copy.deepcopy(postplan.get('operator_probe_status')),
        'prediction_inputs_replaced':False,'worker_precollection_prediction':{'status':'NOT_ENABLED_CAPTURE_ONLY'},
        'limitation':'Postplan diagnostic only. Does not create a predispatch prediction or retroactively repair plan parity.'}


def _feature_values(snapshot):
    raw=snapshot.get('values',snapshot.get('features'))
    if (not isinstance(raw,dict) or not all(k in raw for k in REQUIRED_INPUT_FEATURES)
        or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in raw.values())):
        return None
    return raw


def parity_evidence(comparison):
    """Compact evidence retained alongside the immutable complete comparison."""
    return {'contract':PARITY_CONTRACT,'status':comparison.get('status'),
        'fingerprint_comparison':comparison.get('fingerprint_comparison'),
        'catalog_fingerprint_validation':comparison.get('catalog_fingerprint',{}).get('validation'),
        'worker_fingerprint_validation':comparison.get('worker_fingerprint',{}).get('validation'),
        'canonicalization_version':(comparison.get('catalog_fingerprint',{}).get('original') or {}).get('version'),
        'node_debug_normalization_version':comparison.get('normalization',{}).get('version'),
        'node_debug_normalization_status':comparison.get('normalization',{}).get('status'),
        'structure_comparison':comparison.get('structure_comparison'),
        'feature_comparison':comparison.get('feature_comparison',{}).get('status'),
        'catalog_snapshot_sha256':comparison.get('catalog_snapshot_sha256'),
        'worker_snapshot_sha256':comparison.get('worker_snapshot_sha256')}


def qualified_plan_parity(record):
    """A bare MATCH or a fingerprint-only report cannot qualify model inputs."""
    comparison=record.get('plan_comparison') or {}
    evidence=comparison.get('parity_evidence') or {}
    required={'contract':PARITY_CONTRACT,'status':'MATCH','fingerprint_comparison':'MATCH',
        'catalog_fingerprint_validation':'VERIFIED','worker_fingerprint_validation':'VERIFIED',
        'canonicalization_version':PLAN_CANONICALIZATION,'structure_comparison':'MATCH','feature_comparison':'MATCH',
        'node_debug_normalization_version':NORMALIZATION_VERSION,'node_debug_normalization_status':'COMPLETE'}
    hashes=[evidence.get(k) for k in ('catalog_snapshot_sha256','worker_snapshot_sha256')]
    return (record.get('plan_parity_status') == 'MATCH' and comparison.get('status') == 'MATCH'
        and all(evidence.get(k) == value for k,value in required.items())
        and all(isinstance(h,str) and len(h)==64 and all(c in '0123456789abcdef' for c in h) for h in hashes))
