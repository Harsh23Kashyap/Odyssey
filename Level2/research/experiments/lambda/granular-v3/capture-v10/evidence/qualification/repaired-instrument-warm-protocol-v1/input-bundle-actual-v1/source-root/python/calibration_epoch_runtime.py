"""Pinned past calibration runtime with separately verified current controller."""
import hashlib,json
from pathlib import Path
from calibration_epoch_reference_map import OriginalReferenceMap,relative,need
BINDING='python/calibration_epoch_runtime_binding.json'
STATUS='BOUNDED_GO_FOR_PINNED_CALIBRATION_RUNTIME_NOT_CLOUD_ADMISSION'

def _read(root,ref):
    root=Path(root).resolve();rel=relative(root,ref['path']);path=root
    for part in Path(rel).parts:
        path/=part;need(not path.is_symlink(),'RUNTIME_BINDING_SYMLINK')
    raw=path.read_bytes()
    need(len(raw)==ref.get('bytes') and hashlib.sha256(raw).hexdigest()==ref.get('sha256'),'RUNTIME_BINDING_REFERENCE_CHANGED')
    return raw

class RuntimeContext:
    def __init__(self,root,document):
        self.root=Path(root).resolve(strict=True);self.document=document
        need(document.get('schema_version')==1 and document.get('block')=='calibration','RUNTIME_BINDING_SCOPE')
        need(set(document)=={'schema_version','block','runtime_identity','original_epoch_manifest_ref','reference_map','review_ref'},'RUNTIME_BINDING_FIELDS')
        subject={k:v for k,v in document.items() if k!='review_ref'}
        digest=hashlib.sha256((json.dumps(subject,sort_keys=True,separators=(',',':'))+'\n').encode()).hexdigest()
        review=json.loads(_read(self.root,document['review_ref']))
        need(review.get('status')==STATUS and review.get('runtime_binding_subject_sha256')==digest and review.get('cloud_admission') is False,'RUNTIME_BINDING_REVIEW_REQUIRED')
        self.mapper=OriginalReferenceMap(self.root,document['reference_map'])
        self.identity=document['runtime_identity']
        required={'source_freeze_sha256','build_manifest_sha256','worker_package_sha256','telemetry_layer_sha256','function_prefix'}
        need(set(self.identity)==required,'RUNTIME_IDENTITY_FIELDS')
        for key in required-{'function_prefix'}:
            value=self.identity[key];need(isinstance(value,str) and len(value)==64 and all(c in '0123456789abcdef' for c in value),'RUNTIME_IDENTITY_HASH')
        need(isinstance(self.identity['function_prefix'],str) and self.identity['function_prefix'],'RUNTIME_FUNCTION_PREFIX')
        self.manifest=json.loads(self.read(document['original_epoch_manifest_ref']))
        need(self.manifest.get('generation')==self.identity,'RUNTIME_MANIFEST_GENERATION')
        # Every original reference must be validated at context load; mapping is not authority.
        for row in document['reference_map']:self.mapper.read_original(row['original'])
    def read(self,reference):return self.mapper.read_original(reference)
    def mapped(self,reference):return self.mapper.mapped_ref(reference)
    def generation(self):
        from deployment_generation import DeploymentGeneration
        i=self.identity;directory=self.root/'evidence/deployment/generations'/i['source_freeze_sha256']/i['build_manifest_sha256']
        return DeploymentGeneration(i['source_freeze_sha256'],i['build_manifest_sha256'],i['worker_package_sha256'],i['telemetry_layer_sha256'],i['function_prefix'],directory)
    def verify_current(self,config):
        from archive import verify_sources
        from campaign import require_gate
        from controller import _source_map_from_freeze,_worker_input_map_from_source_map,build_artifact_path
        current_source=verify_sources(self.root)
        for name in ('verify-local','freeze-source','build'):require_gate(self.root,name)
        source_ref=self.manifest['source_freeze_ref'];build_ref=self.manifest['build_manifest_ref'];config_ref=self.manifest['config_ref']
        need(_read(self.root,{'path':'config/campaign.json','bytes':config_ref['bytes'],'sha256':config_ref['sha256']})==self.read(config_ref),'RUNTIME_CONFIG_CHANGED')
        old_freeze=self.mapped(source_ref)
        old_map=archived_source_map(self.root,json.loads(self.read(source_ref)))
        current_map,_=_source_map_from_freeze(self.root,self.root/'evidence/source/freeze.json',previous=False)
        old_inputs=_worker_input_map_from_source_map(self.root,old_map);new_inputs=_worker_input_map_from_source_map(self.root,current_map)
        require_equal_native_maps(old_inputs,new_inputs)
        old_build=json.loads(self.read(build_ref));new_build=json.loads((self.root/'evidence/build/manifest.json').read_bytes())
        need(old_build.get('source_freeze_sha256')==source_ref['sha256']==self.identity['source_freeze_sha256'],'RUNTIME_BUILD_SOURCE_JOIN')
        need(new_build.get('source_freeze_sha256')==current_source,'RUNTIME_CURRENT_BUILD_SOURCE_JOIN')
        for key in ('bootstrap_sha256','extension_sha256','launcher_sha256','package_sha256','telemetry_layer_sha256'):
            need(isinstance(old_build.get(key),str) and old_build[key]==new_build.get(key),'RUNTIME_NATIVE_ARTIFACT_CHANGED:'+key)
        for key,legacy,expected in (('worker_package_path','worker.zip',self.identity['worker_package_sha256']),('telemetry_layer_path','telemetry-layer.zip',self.identity['telemetry_layer_sha256'])):
            need(hashlib.sha256(build_artifact_path(self.root,key,legacy).read_bytes()).hexdigest()==expected,'RUNTIME_PACKAGE_BYTES_CHANGED')
        return {'runtime_identity':dict(self.identity),'controller_source_freeze_sha256':current_source,'controller_build_manifest_sha256':hashlib.sha256((self.root/'evidence/build/manifest.json').read_bytes()).hexdigest(),'identical_native_inputs':True,'native_input_files':len(old_inputs),'cloud_admission':False}

def load_context(root):
    root=Path(root).resolve();path=root/BINDING
    if not path.exists():return None
    need(not path.is_symlink() and path.stat().st_size<=32*1024*1024,'RUNTIME_BINDING_METADATA')
    return RuntimeContext(root,json.loads(path.read_bytes()))

def source_refs(root):
    """Finite stored runtime bytes become actual source-closure dependencies."""
    ctx=load_context(root)
    if ctx is None:return []
    refs=[ctx.document['review_ref']]+[r['snapshot'] for r in ctx.document['reference_map']]+original_runtime_review_refs(ctx)
    # Native source snapshot bytes referenced by the original runtime freeze too.
    original=json.loads(ctx.read(ctx.manifest['source_freeze_ref']))
    for row in original['artifacts']:
        path=row.get('archived_path')
        need(isinstance(path,str) and Path(path).parent==Path('evidence/source/objects'),'RUNTIME_SOURCE_SNAPSHOT_NAMESPACE')
        ref={'path':path,'bytes':row['bytes'],'sha256':row['sha256']};_read(root,ref);refs.append(ref)
    unique={r['path']:r for r in refs}
    need(len(unique)<=100000 and all(unique[r['path']]==r for r in refs),'RUNTIME_SOURCE_REFERENCE_SET')
    return list(unique.values())


def archived_source_map(root,document):
    from controller import ARCHIVE_AUDITOR_POLICY_PATH
    rows=document.get('artifacts');need(isinstance(rows,list) and 0<len(rows)<=100000,'RUNTIME_SOURCE_ARTIFACTS')
    result={}
    for row in rows:
        name=relative(Path(root).resolve(),row['path']);need(name not in result,'RUNTIME_SOURCE_DUPLICATE')
        ref={'path':row['archived_path'],'bytes':row['bytes'],'sha256':row['sha256']}
        need(Path(ref['path']).parent==Path('evidence/source/objects'),'RUNTIME_SOURCE_SNAPSHOT_NAMESPACE')
        _read(root,ref)
        if name!=ARCHIVE_AUDITOR_POLICY_PATH:result[name]=row['sha256']
    return result


def require_equal_native_maps(old_inputs,new_inputs):
    need(bool(old_inputs) and old_inputs==new_inputs,'RUNTIME_NATIVE_INPUTS_CHANGED')


def original_runtime_review_refs(context):
    """Recover the exact original controller-only review from pinned source bytes.

    A later current review pointer cannot turn this original canonical review
    into a worker input. The original pointer, review and reviewed contract are
    all checked against the original runtime source freeze, not caller lists.
    """
    freeze=json.loads(context.read(context.manifest['source_freeze_ref']))
    by_name={}
    for row in freeze['artifacts']:
        name=relative(context.root,row['path'])
        need(name not in by_name,'RUNTIME_ORIGINAL_SOURCE_DUPLICATE')
        by_name[name]=row
    def archived(name):
        row=by_name.get(name);need(row is not None,'RUNTIME_ORIGINAL_CONTROLLER_METADATA_MISSING')
        ref={'path':row['archived_path'],'bytes':row['bytes'],'sha256':row['sha256']}
        need(Path(ref['path']).parent==Path('evidence/source/objects'),'RUNTIME_SOURCE_SNAPSHOT_NAMESPACE')
        return json.loads(_read(context.root,ref)),row
    pointer,_=archived('python/calibration_epoch_auditor_review.json')
    contract,contract_row=archived('python/calibration_epoch_auditor_contract.json')
    ref=pointer['review_ref'];name=relative(context.root,ref['path'])
    need(Path(name).is_relative_to('evidence/qualification'),'RUNTIME_ORIGINAL_REVIEW_NAMESPACE')
    need(set(ref)=={'path','bytes','sha256'},'RUNTIME_ORIGINAL_REVIEW_REFERENCE_FIELDS')
    row=by_name.get(name)
    need(row is not None and ref=={'path':name,'bytes':row['bytes'],'sha256':row['sha256']},'RUNTIME_ORIGINAL_REVIEW_NOT_FROZEN')
    tools,_=archived('config/build-toolchain.json')
    need(name not in {v.get('path') for v in tools.get('tools',{}).values()},'RUNTIME_ORIGINAL_REVIEW_IS_BUILD_TOOL')
    review=json.loads(_read(context.root,ref))
    expected_contract={'path':'python/calibration_epoch_auditor_contract.json','bytes':contract_row['bytes'],'sha256':contract_row['sha256']}
    need(review.get('status')=='BOUNDED_GO_FOR_CALIBRATION_EPOCH_AUDITOR_SOURCE_COMPATIBILITY_NOT_CLOUD_ADMISSION' and review.get('source_contract_ref')==expected_contract,'RUNTIME_ORIGINAL_REVIEW_NOT_BOUND')
    need(contract.get('kind')=='CALIBRATION_EPOCH_FINITE_AUDITOR_SOURCE_CONTRACT','RUNTIME_ORIGINAL_CONTRACT_KIND')
    return [dict(ref)]


def original_review_dependency_paths(root):
    context=load_context(root)
    if context is None:return frozenset()
    return frozenset(ref['path'] for ref in original_runtime_review_refs(context))
