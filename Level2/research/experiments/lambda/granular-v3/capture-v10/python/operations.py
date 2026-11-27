"""Durable controller diagnostics and explicit offline operations; never invokes a query."""
from __future__ import annotations
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
import hashlib
import json
import os
from pathlib import Path
import shutil
import time
import uuid
import threading
from actions import append_jsonl, atomic_create, atomic_create_json, digest, json_bytes

_CURRENT_TIMING = ContextVar('controller_timing', default=None)


class ControllerTimings:
    """Controller-only monotonic intervals. Nested scopes must not be added together."""
    def __init__(self, base, attempt_id, operation='invoke'):
        self.directory = Path(base) / 'controller-timings' / uuid.uuid4().hex
        self.path = self.directory / 'events.jsonl'
        self.origin = time.monotonic_ns()
        self.clock_domain = 'controller-' + uuid.uuid4().hex
        self._scope_stack = ContextVar('controller_timing_stack_' + uuid.uuid4().hex, default=())
        self._active_lock = threading.Lock()
        self._active_scopes = 0
        atomic_create_json(self.directory / 'started.json', {
            'schema_version': 3, 'attempt_id': attempt_id, 'operation': operation,
            'clock_domain': self.clock_domain, 'clock': 'time.monotonic_ns', 'unit': 'ns',
            'utc_anchor_ns': time.time_ns(), 'pid': os.getpid(),
            'semantics': 'Controller process intervals only. Nested scopes overlap. Neither worker wall time nor AWS billing.'})

    @contextmanager
    def measure(self, name):
        ident = uuid.uuid4().hex
        stack = self._scope_stack.get()
        parent = stack[-1] if stack else None
        start = time.monotonic_ns()
        append_jsonl(self.path, {'event': 'STARTED', 'id': ident, 'parent_id': parent,
            'name': name, 'offset_ns': start - self.origin, 'clock_domain': self.clock_domain})
        token = self._scope_stack.set(stack + (ident,))
        with self._active_lock:
            self._active_scopes += 1
        status = 'SUCCEEDED'
        try:
            yield
        except BaseException:
            status = 'FAILED'
            raise
        finally:
            end = time.monotonic_ns()
            self._scope_stack.reset(token)
            with self._active_lock:
                self._active_scopes -= 1
            append_jsonl(self.path, {'event': 'TERMINAL', 'id': ident, 'name': name,
                'offset_ns': end-self.origin, 'duration_ns': end-start, 'status': status,
                'clock_domain': self.clock_domain})

    @contextmanager
    def activate(self):
        token = _CURRENT_TIMING.set(self)
        try:
            with self.measure('controller_operation_total'):
                yield self
        finally:
            _CURRENT_TIMING.reset(token)
            with self._active_lock:
                unfinished = self._active_scopes
            atomic_create_json(self.directory / 'sealed.json', {'clock_domain': self.clock_domain,
                'events_sha256': digest(self.path), 'events_bytes': self.path.stat().st_size,
                'status': 'TIMING_EVENTS_SEALED', 'unfinished_scopes': unfinished})


def timed_call(name, function, *args, **kwargs):
    timer = _CURRENT_TIMING.get()
    if timer is None:
        return function(*args, **kwargs)
    with timer.measure(name):
        return function(*args, **kwargs)


def controller_step(name):
    def decorate(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            return timed_call(name, function, *args, **kwargs)
        return wrapped
    return decorate


def derivation_provenance(root, outputs, inputs, modules, operation):
    """Bind derived bytes to exact source bytes without rewriting the raw ledger."""
    root = Path(root).resolve()
    def entry(path):
        path = Path(path).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError('DERIVATION_INPUT_OUTSIDE_PACKAGE_OR_MISSING')
        return {'path': str(path.relative_to(root)), 'sha256': digest(path), 'bytes': path.stat().st_size}
    config = root / 'config/campaign.json'
    freeze = root / 'evidence/source/freeze.json'
    return {'schema_version': 3, 'operation': operation, 'inputs': [entry(p) for p in inputs],
        'outputs': [entry(p) for p in outputs], 'transform_sources': [entry(root/'python'/name) for name in modules],
        'configuration': entry(config), 'source_freeze': entry(freeze) if freeze.exists() else None,
        'source_freeze_status': 'BOUND' if freeze.exists() else 'NOT_FROZEN',
        'semantics': 'Raw observations are unchanged; every derived output is reproducible from these explicit bytes.'}


def salvage_attempt_artifacts(root, config, s3, base, request, *, max_pages=32,
                              max_objects=8192, max_bytes=20*1024**3):
    """Fetch a failed attempt with two bounded transfers; never promote completeness."""
    from archive import contained
    from collections import deque
    from concurrent.futures import ThreadPoolExecutor
    root = Path(root).resolve(); base = contained(root, Path(base).resolve().relative_to(root))
    bucket = request['artifact_bucket']; prefix = request['artifact_prefix'].rstrip('/')+'/'
    allowed = config['aws']['artifact_prefix'].rstrip('/')+'/'
    expected_suffix = '/'.join(('sealed-reserve' if request['block']=='reserve' else request['block'],
                                request['cell_id'], request['attempt_id']))+'/'
    if bucket != config['aws']['bucket'] or prefix != allowed+expected_suffix:
        raise ValueError('SALVAGE_PREFIX_OUTSIDE_ORIGINAL_ATTEMPT')
    if not all(isinstance(n, int) and n > 0 for n in (max_pages,max_objects,max_bytes)):
        raise ValueError('SALVAGE_INVALID_LIMITS')
    folder = base / 'orphan-salvage' / uuid.uuid4().hex
    atomic_create_json(folder/'started.json', {'schema_version': 3, 'attempt_id': request['attempt_id'],
        'bucket': bucket, 'prefix': prefix, 'complete': False,
        'limits': {'pages': max_pages, 'objects': max_objects, 'bytes': max_bytes}})
    artifacts=[]; errors=[]; token=None; downloaded=0; listing_complete=False; examined=0
    pending=deque(); reserved=0

    def fetch(item):
        key=item['Key']; declared=item['Size']; response=None
        temporary=folder/('.download-'+uuid.uuid4().hex)
        record=None;error=None;committed=False;cleanup_errors=[]
        try:
            response=s3.get_object(Bucket=bucket,Key=key)
            size=0; sha=hashlib.sha256()
            with temporary.open('xb') as target:
                while data:=response['Body'].read(1024*1024):
                    size+=len(data)
                    if size>declared:
                        raise ValueError('SALVAGE_OBJECT_SIZE_OR_CAP_CHANGED')
                    target.write(data);sha.update(data)
                target.flush();os.fsync(target.fileno())
            if size!=declared:raise ValueError('SALVAGE_OBJECT_SIZE_MISMATCH')
            actual=sha.hexdigest(); claimed=response.get('Metadata',{}).get('sha256')
            if claimed and claimed!=actual:raise ValueError('SALVAGE_DECLARED_SHA_MISMATCH')
            stored=folder/'objects'/actual;stored.parent.mkdir(parents=True,exist_ok=True)
            record={'path':str(stored.relative_to(root)),'sha256':actual,'bytes':size,
                'source':{'bucket':bucket,'key':key,'version_id':response.get('VersionId'),
                    'etag':response.get('ETag'),'declared_sha256':claimed},
                'integrity':'MATCHING_DECLARED_SHA' if claimed else 'LOCALLY_HASHED_NO_PRODUCER_SHA',
                'trace_complete':False}
            if key.endswith('.gtrace') and size>=8:
                import struct
                from trace_reader import MAGIC,RECORD
                with temporary.open('rb') as stream:
                    if stream.read(8)==MAGIC and (size-8)%RECORD.size==0:
                        largest=None;count=0
                        while raw:=stream.read(RECORD.size):
                            seq=struct.unpack_from('<Q',raw)[0];largest=seq if largest is None else max(largest,seq);count+=1
                        record['partial_chunk']={'events':count,'largest_durable_sequence':largest,
                            'boundary_dictionary':'NOT_INFERRED','complete':False}
            try:os.link(temporary,stored)
            except FileExistsError:
                if digest(stored)!=actual:raise ValueError('SALVAGE_LOCAL_CONTENT_CONFLICT')
            committed=True
        except Exception as exception:
            error={'key':key,'error':type(exception).__name__,'message':str(exception)}
        finally:
            try:
                if response is not None and hasattr(response.get('Body'),'close'):response['Body'].close()
            except Exception as exception:
                cleanup_errors.append({'key':key,'error':type(exception).__name__,'message':str(exception)})
            try:temporary.unlink(missing_ok=True)
            except Exception as exception:
                cleanup_errors.append({'key':key,'error':type(exception).__name__,'message':str(exception)})
        if cleanup_errors:
            if error is None:error=cleanup_errors.pop(0)
            if cleanup_errors:error['cleanup_errors']=cleanup_errors
        return record if committed else None,error

    def admitted_fetch(item,admission):
        admission['ready'].wait()
        if admission['cancelled']:return None,None
        return fetch(item)

    def drain_one():
        nonlocal downloaded,reserved
        admission=pending.popleft()
        key,declared,future=admission['key'],admission['declared'],admission['future']
        try:record,error=future.result()
        except Exception as exception:
            record,error=None,{'key':key,'error':type(exception).__name__,'message':str(exception)}
        finally:reserved-=declared
        if record is not None:artifacts.append(record);downloaded+=record['bytes']
        if error is not None:errors.append(error)

    def drain():
        while pending:drain_one()

    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            for page_number in range(max_pages):
                args={'Bucket':bucket,'Prefix':prefix,'MaxKeys': min(1000, max_objects-examined)}
                if token:args['ContinuationToken']=token
                page=s3.list_objects_v2(**args)
                atomic_create_json(folder/f'list-{page_number:04d}.json',json.loads(json.dumps(page,default=str)))
                for item in page.get('Contents',[]):
                    examined+=1;key=item['Key'];declared=item.get('Size')
                    if not key.startswith(prefix) or key==prefix or not isinstance(declared,int) or declared<0:
                        drain();errors.append({'key':key,'error':'INVALID_LISTED_OBJECT'});continue
                    # Count each pending object's declared bytes before starting another GET.
                    # Drain before rejecting so a failed predecessor cannot consume its reservation.
                    while pending and (downloaded+reserved+declared>max_bytes or
                            shutil.disk_usage(root).free<declared+reserved+2*1024**3):
                        drain_one()
                    if examined>max_objects or downloaded+declared>max_bytes:
                        drain();errors.append({'key':key,'error':'SALVAGE_CAP_REACHED'});break
                    if shutil.disk_usage(root).free<declared+reserved+2*1024**3:
                        drain();errors.append({'key':key,'error':'SALVAGE_LOCAL_DISK_GUARD'});break
                    admission={'key':key,'declared':declared,'future':None,
                        'ready':threading.Event(),'cancelled':False}
                    reserved+=declared;pending.append(admission)
                    try:admission['future']=pool.submit(admitted_fetch,item,admission)
                    except BaseException:
                        admission['cancelled']=True;pending.pop();reserved-=declared
                        raise
                    finally:admission['ready'].set()
                    if len(pending)==2:drain_one()
                drain()
                if errors and errors[-1].get('error') in ('SALVAGE_CAP_REACHED','SALVAGE_LOCAL_DISK_GUARD'):break
                token=page.get('NextContinuationToken')
                if not page.get('IsTruncated'):
                    listing_complete=True;break
                if not token or examined>=max_objects:break
        except Exception as error:
            drain();errors.append({'error':type(error).__name__,'message':str(error)})
        finally:
            drain()
    result={'schema_version':3,'status':'INCOMPLETE_TERMINAL_ATTEMPT_SALVAGE','attempt_id':request['attempt_id'],
        'trace_complete':False,'archive_complete':False,'benchmark_eligible':False,
        'listing_complete':listing_complete,'artifacts':artifacts,'errors':errors,'downloaded_bytes':downloaded,
        'limitations':['Only objects durably present under the original attempt prefix were recovered.',
                       'Missing final worker record or trace index remains missing; no timings are manufactured.']}
    atomic_create_json(folder/'result.json',result)
    result['salvage_record_path']=str((folder/'result.json').relative_to(root))
    return result

COMMAND_ALIASES={'inspect':'status','freeze-model':'freeze','verify-archive':'verify-archive'}
RUN_UNTIL={
 'readiness': ['readiness','platform:readiness'],
 'qualification': ['stress','platform:stress','calibration','platform:calibration','overhead','platform:overhead',
                   'faults','platform:faults','operator-mapping','qualification'],
 'discovery': ['auxiliary','platform:auxiliary','discovery','platform:discovery'],
 'confirmation': ['freeze','confirmation','platform:confirmation','report'],
 'reserve': ['reserve','platform:reserve']}


def resolve_command_alias(argv):
    """Pure compatibility parser. Returns explicit commands; performs no work or retries."""
    argv=list(argv)
    if not argv:return []
    if argv[0]=='run':
        remaining=argv[1:];root_args=[]
        if '--root' in remaining:
            position=remaining.index('--root')
            if position+1>=len(remaining):raise ValueError('ROOT_REQUIRES_PATH')
            root_args=remaining[position:position+2]
            remaining=remaining[:position]+remaining[position+2:]
        if len(remaining)!=2 or remaining[0]!='--until' or remaining[1] not in RUN_UNTIL:
            raise ValueError('RUN_REQUIRES_SUPPORTED_UNTIL_BOUNDARY')
        commands=[]
        for boundary,steps in RUN_UNTIL.items():
            for step in steps:
                parts=step.split(':');commands.append([parts[0]]+(['--block',parts[1]] if len(parts)>1 else [])+root_args)
            if boundary==remaining[1]:return commands
    if argv[0]=='replay' and '--offline' in argv:
        return [[item for item in argv if item!='--offline']]
    return [[COMMAND_ALIASES.get(argv[0],argv[0]),*argv[1:]]]


def postclosure_receipt_snapshot(root, parent_manifest, output_directory, journal):
    """Immutable supplement to an existing closure, not a mutation of that closure."""
    from archive import create_manifest,verify_manifest
    root=Path(root).resolve();folder=Path(output_directory).resolve()
    if folder.exists():raise ValueError('SUPPLEMENT_DIRECTORY_MUST_BE_NEW')
    parent_spec=json.loads(Path(parent_manifest).read_text())
    remote_parent=parent_spec.get('storage_contract')=='complete-s3-raw-bounded-local-v1'
    verified=verify_manifest(root,parent_manifest,integrity_only=True,allow_remote=remote_parent)
    folder.mkdir(parents=True)
    sources=[]
    for terminal in sorted((root/'evidence/actions').glob('*/terminal.json')):
        sources.extend(p for p in terminal.parent.rglob('*') if p.is_file() and not p.is_symlink())
    for name in ('gates','access-audit','cleanup','deployment','receipts','control'):
        directory=root/'evidence'/name
        if directory.exists():sources.extend(p for p in directory.rglob('*') if p.is_file() and not p.is_symlink())
    mappings=[]
    for path in sorted(set(sources)):
        relative=path.relative_to(root);target=folder/'snapshot'/relative
        before=digest(path);size=path.stat().st_size;target.parent.mkdir(parents=True,exist_ok=True)
        with path.open('rb') as inp,target.open('xb') as out:
            shutil.copyfileobj(inp,out,1024*1024);out.flush();os.fsync(out.fileno())
        if digest(target)!=before or target.stat().st_size!=size:raise ValueError('SUPPLEMENT_SOURCE_CHANGED_DURING_COPY')
        mappings.append({'original_path':str(relative),'snapshot_path':str(target.relative_to(root)),
            'sha256':before,'bytes':size})
    journal=Path(journal);atomic_create(folder/'ENGINEERING-JOURNAL.md',journal.read_bytes())
    atomic_create_json(folder/'parent.json',{'parent_manifest_path':str(Path(parent_manifest).resolve().relative_to(root)),
        'parent_manifest_sha256':verified['manifest_sha256'],'parent_integrity_scope':verified,'snapshot_inputs':mappings,
        'boundary':'Completed action directories and current immutable snapshots at supplement creation. Its own creation/upload receipts belong to the next link, never falsely claimed included.'})
    manifest=folder/'index.json'
    create_manifest(root,[folder/'snapshot',folder/'ENGINEERING-JOURNAL.md',folder/'parent.json'],manifest,integrity_only=True)
    return {'manifest':str(manifest.relative_to(root)),'manifest_sha256':digest(manifest),
        'parent_manifest_sha256':verified['manifest_sha256'],'artifact_paths':[manifest,folder/'parent.json',folder/'ENGINEERING-JOURNAL.md']}


def composite_archive(root, members, output_directory, prefer_hardlink=True):
    """Copy verified member closures to a portable content-addressed union, offline only."""
    from archive import contained,verify_manifest
    root=Path(root).resolve();folder=contained(root,Path(output_directory).resolve().relative_to(root))
    if folder.exists():raise ValueError('COMPOSITE_DIRECTORY_MUST_BE_NEW')
    folder.mkdir(parents=True);rows=[];seen={};member_rows=[]
    for member in members:
        namespace=member['namespace']
        if not namespace or '/' in namespace or namespace in ('.','..'):
            raise ValueError('INVALID_COMPOSITE_NAMESPACE')
        if namespace in {m['namespace'] for m in member_rows}:raise ValueError('DUPLICATE_COMPOSITE_NAMESPACE')
        origin=Path(member['root']).resolve();manifest=contained(origin,member['manifest'])
        spec=json.loads(manifest.read_text())
        if spec.get('storage_contract')=='complete-s3-raw-bounded-local-v1' and any(not contained(origin,item['path']).is_file() for item in spec['files']):
            raise ValueError('COMPOSITE_FULL_LOCAL_COPY_REQUIRES_RAW_REHYDRATION; remote-aware cross-variant union must be declared separately')
        verify_manifest(origin,manifest,integrity_only=True,audit_root=root)
        member_rows.append({'namespace':namespace,'original_root':str(origin),
            'manifest_sha256':digest(manifest),'file_count':len(spec['files'])})
        for item in [*spec['files'],{'path':member['manifest'],'sha256':digest(manifest),'bytes':manifest.stat().st_size}]:
            source=contained(origin,item['path'])
            sealed=bool({'sealed-reserve','reserve'}.intersection(Path(item['path']).parts))
            target=(folder/'sealed-reserve/objects' if sealed else folder/'objects')/item['sha256']
            key=('sealed' if sealed else 'ordinary',item['sha256'])
            if key not in seen:
                required_free=(1024**3 if prefer_hardlink and source.stat().st_dev==folder.stat().st_dev else item['bytes']+1024**3)
                if shutil.disk_usage(root).free<required_free:raise RuntimeError('COMPOSITE_DISK_GUARD')
                target.parent.mkdir(parents=True,exist_ok=True)
                storage='COPY'
                if prefer_hardlink:
                    try:
                        os.link(source,target);storage='HARDLINK_TO_VERIFIED_IMMUTABLE_CLOSURE'
                    except OSError:
                        pass
                if not target.exists():
                    with source.open('rb') as inp,target.open('xb') as out:
                        shutil.copyfileobj(inp,out,1024*1024);out.flush();os.fsync(out.fileno())
                if digest(target)!=item['sha256'] or digest(source)!=item['sha256'] or target.stat().st_size!=item['bytes']:
                    raise ValueError('COMPOSITE_SOURCE_CHANGED_DURING_COPY')
                seen[key]=item['bytes']
            elif seen[key]!=item['bytes']:raise ValueError('COMPOSITE_HASH_SIZE_CONFLICT')
            rows.append({'namespace':namespace,'original_path':item['path'],'path':str(target.relative_to(root)),
                'sha256':item['sha256'],'bytes':item['bytes'],'decoded':item.get('decoded')})
    result={'schema_version':3,'members':member_rows,'files':rows,'unique_objects':len(seen),
        'unique_bytes':sum(seen.values()),'local_storage_policy':'Verified immutable closure objects may be hardlinked; independently rehash every replay. Do not edit any linked member.', 'limitation':'Content closure only; reserve bytes remain procedurally sealed and no reserve outcomes were interpreted.'}
    atomic_create_json(folder/'composite.json',result)
    from archive import create_manifest
    create_manifest(root,[p for p in (folder/'objects',folder/'sealed-reserve',folder/'composite.json') if p.exists()],folder/'index.json',integrity_only=True)
    return {'manifest':str((folder/'index.json').relative_to(root)), 'artifact_paths':[folder/'index.json',folder/'composite.json']}



def usage_summary(root, config):
    """Offline observed usage, never an account bill; reserve outcomes stay unopened."""
    from decimal import Decimal
    from collections import Counter
    from archive import contained
    from controller import ledger_path,shared_budget_summary
    root=Path(root).resolve();roots={root,*((root/item).resolve() for item in config.get('related_campaign_roots',[]))}
    requests={};objects={};blocks={};missing=[];sources=[]
    for origin in sorted(roots):
        cfg=config if origin==root else json.loads((origin/'config/campaign.json').read_text())
        for block in cfg['blocks']:
            if block=='reserve':continue
            path=ledger_path(origin,block)
            if not path.exists():continue
            key=cfg.get('campaign_id',str(origin))+':'+block
            counts=Counter();failures=Counter();bill_ms=Decimal(0);gb_seconds=Decimal(0)
            sources.append({'root':str(origin),'path':str(path.relative_to(origin)),'sha256':digest(path)})
            with path.open() as stream:
                for line in stream:
                    row=json.loads(line);counts[row['record_type']]+=1
                    if row['record_type']!='OUTCOME':continue
                    obs=row.get('observation',{});failure=(obs.get('failure') or {}).get('category')
                    if failure:failures[failure]+=1
                    platform=row.get('platform') or {};rid=platform.get('request_id')
                    if (platform.get('join_complete') is True and rid and rid==obs.get('request_id')
                            and platform.get('billed_duration_ms') is not None and platform.get('memory_mb') is not None):
                        billing=(str(platform['billed_duration_ms']),str(platform['memory_mb']))
                        if rid in requests and requests[rid]!=billing:raise ValueError('REQUEST_BILLING_IDENTITY_CONFLICT')
                        if rid not in requests:
                            duration,memory=map(Decimal,billing)
                            if duration<0 or memory<=0:raise ValueError('INVALID_PLATFORM_BILLING_VALUE')
                            requests[rid]=billing;bill_ms+=duration;gb_seconds+=(duration/Decimal(1000))*(memory/Decimal(1024))
                    else:missing.append({'campaign_id':cfg.get('campaign_id'),'block':block,'attempt_id':row['attempt_id'],'status':'NO_COMPLETE_CORRELATED_REPORT'})
                    index_name=row.get('artifact_index_path')
                    if index_name:
                        index=contained(origin,index_name)
                        if not index.is_file():raise ValueError('USAGE_REFERENCED_ARTIFACT_INDEX_MISSING')
                        for artifact in json.loads(index.read_text()).get('artifacts',[]):
                            source=artifact.get('source',{});remote_key=source.get('key',source.get('s3_key'))
                            if not remote_key:continue
                            identity=(source.get('bucket',cfg['aws']['bucket']),remote_key,source.get('version_id'))
                            value={'bytes':artifact.get('decoded_bytes',artifact.get('bytes')),'sha256':artifact.get('decoded_sha256',artifact.get('sha256'))}
                            if not isinstance(value['bytes'],int) or value['bytes']<0:raise ValueError('USAGE_OBJECT_SIZE_MISSING')
                            if identity in objects and objects[identity]!=value:raise ValueError('IMMUTABLE_REMOTE_OBJECT_IDENTITY_CONFLICT')
                            objects[identity]=value
            blocks[key]={'record_counts':dict(counts),'failure_counts':dict(failures),
                'observed_billed_duration_ms':str(bill_ms),'observed_lambda_gib_seconds':str(gb_seconds)}
    return {'schema_version':3,'status':'OBSERVED_NONRESERVE_USAGE_ONLY','budget':shared_budget_summary(root,config),
        'blocks':blocks,'joined_unique_request_count':len(requests),'missing_platform_observations':missing,
        'observed_billed_duration_ms':str(sum((Decimal(v['observed_billed_duration_ms']) for v in blocks.values()),Decimal(0))),
        'observed_lambda_gib_seconds':str(sum((Decimal(v['observed_lambda_gib_seconds']) for v in blocks.values()),Decimal(0))),
        'mirrored_unique_remote_objects':len(objects),'mirrored_remote_uncompressed_bytes':sum(v['bytes'] for v in objects.values()),
        'sources':sources,'reserve_outcomes':'SEALED_EXCLUDED_FROM_ACTUAL_USAGE_TIMING_ROLLUP',
        'not_an_account_bill':True,'cost_status':'NOT_ESTIMATED_WITHOUT_EXPLICIT_ARCHIVED_TARIFF_APPLICATION',
        'limitations':['Includes measured nonreserve invocations from explicitly related campaigns; pending or unjoined attempts are not assigned zero usage.',
            'Mirrored object sizes are a lower bound on stored remote evidence, not total bucket size or request/transfer charges.',
            'Free tiers, taxes, provisioned resources, request retries and unrelated account services are not inferred.']}


def write_usage_report(root, config, output):
    result=usage_summary(root,config);atomic_create_json(output,result)
    provenance=Path(output).with_suffix('.provenance.json')
    # Cross-revision source paths remain explicit in the report; local code/config are bound here.
    atomic_create_json(provenance,derivation_provenance(root,[output],[],['operations.py','controller.py'],'observed_nonreserve_usage'))
    return {'status':result['status'],'artifact_paths':[output,provenance]}
