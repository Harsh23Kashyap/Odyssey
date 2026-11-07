from __future__ import annotations
import hashlib, json
from pathlib import Path, PurePosixPath

class Refused(ValueError): pass

def need(value, code):
    if not value: raise Refused(code)

def output_key_for_case(case):
    req=case.get("request"); cell=case.get("cell")
    need(isinstance(req,dict) and isinstance(cell,dict),"OUTPUT_CASE_SHAPE")
    filename={"ipc":"fixture.arrow","parquet":"fixture.parquet"}.get(cell.get("format"))
    prefix=req.get("artifact_prefix"); bucket=req.get("artifact_bucket")
    need(filename is not None and isinstance(prefix,str) and prefix and not prefix.endswith("/") and isinstance(bucket,str) and bucket,"OUTPUT_CASE_DESTINATION")
    return bucket,prefix+"/output/"+filename

def validate_output_roundtrip(case,response_value,observation,events,body_root,observation_raw=None):
    req=case["request"]; bucket,key=output_key_for_case(case); rid=case["request_id"]
    expected_observation_key=req.get("artifact_prefix","")+"/"+req.get("attempt_id","")+"/observation.json"
    response_artifact=response_value.get("artifact")
    need(response_value.get("request_id")==rid and response_value.get("attempt_id")==req.get("attempt_id"),"OUTPUT_RUNTIME_IDENTITY")
    need(response_value.get("query_success") is True and response_value.get("correctness_success") is True
         and response_value.get("failure") in (None,{}),"OUTPUT_RUNTIME_NOT_VERIFIED")
    need(isinstance(response_artifact,dict) and response_artifact.get("bucket")==req.get("artifact_bucket")
         and response_artifact.get("key")==expected_observation_key and response_artifact.get("outcome")=="ACKNOWLEDGED",
         "OUTPUT_RUNTIME_ARTIFACT_BINDING")
    if observation_raw is not None:
        need(response_artifact.get("bytes")==len(observation_raw)
             and response_artifact.get("sha256")==hashlib.sha256(observation_raw).hexdigest(),
             "OUTPUT_RUNTIME_ARTIFACT_BYTES_HASH")
    need(observation.get("request_id")==rid and observation.get("attempt_id")==req.get("attempt_id"),"OUTPUT_OBSERVATION_IDENTITY")
    need(observation.get("query_success") is True and observation.get("correctness_success") is True and observation.get("output_success") is True and observation.get("failure") in (None,{}),"OUTPUT_OBSERVATION_NOT_SUCCESS")
    publication=observation.get("output_publication")
    need(isinstance(publication,dict) and publication.get("status")=="VERIFIED" and publication.get("failure") in (None,{}),"OUTPUT_PUBLICATION_NOT_VERIFIED")
    destination=publication.get("destination")
    need(isinstance(destination,dict) and destination.get("bucket")==bucket and destination.get("key")==key,"OUTPUT_PUBLICATION_DESTINATION")
    receipt=observation.get("output_artifact")
    need(isinstance(receipt,dict),"OUTPUT_RECEIPT_REQUIRED")
    need(receipt.get("outcome")=="VERIFIED" and receipt.get("verification")=="FULL_DOWNLOAD_SHA256_MATCH" and receipt.get("bucket")==bucket and receipt.get("key")==key,"OUTPUT_RECEIPT_DESTINATION")
    sha=receipt.get("sha256"); size=receipt.get("bytes")
    need(type(sha)is str and len(sha)==64 and set(sha)<=set("0123456789abcdef") and type(size)is int and not isinstance(size,bool) and 0<size<=64*1024**2 and receipt.get("verification_sha256")==sha and receipt.get("verification_bytes")==size,"OUTPUT_RECEIPT_HASH_SIZE")
    puts=[e for e in events if e.get("method")=="PUT" and e.get("bucket")==bucket and e.get("key")==key]
    gets=[e for e in events if e.get("method")=="GET" and e.get("bucket")==bucket and e.get("key")==key]
    need(len(puts)==1 and len(gets)==1,"OUTPUT_PUT_GET_CARDINALITY")
    put,got=puts[0],gets[0]
    need(put.get("status")==200 and put.get("bytes")==size and put.get("sha256")==sha,"OUTPUT_PUT_IDENTITY")
    need(got.get("status")==200 and got.get("output_roundtrip") is True and got.get("request_id")==rid and got.get("bytes")==size and got.get("sha256")==sha and got.get("advertised_sha256")==sha,"OUTPUT_GET_IDENTITY")
    body_path=resolve_saved_put_body(body_root,put.get("path"))
    body=body_path.read_bytes()
    need(len(body)==size and hashlib.sha256(body).hexdigest()==sha,"OUTPUT_PUT_BODY_HASH")

def resolve_saved_put_body(fixture, container_path):
    need(isinstance(container_path,str),"OUTPUT_PUT_PATH_REQUIRED")
    parsed=PurePosixPath(container_path)
    need(parsed.is_absolute() and parsed.parts[:4]==("/","results","s3-objects","s3-objects")
         and len(parsed.parts)==5 and parsed.parts[4].startswith("object-")
         and parsed.parts[4].endswith(".bin") and len(parsed.parts[4])==15
         and parsed.parts[4][7:11].isdigit() and ".." not in parsed.parts,
         "OUTPUT_PUT_PATH_NAMESPACE")
    root=Path(fixture)
    need(root.is_dir() and not root.is_symlink(),"OUTPUT_FIXTURE_ROOT")
    artifact_dir=root/"s3-objects"
    need(artifact_dir.is_dir() and not artifact_dir.is_symlink(),"OUTPUT_OBJECTS_DIRECTORY")
    objects_dir=artifact_dir/"s3-objects"
    need(objects_dir.is_dir() and not objects_dir.is_symlink(),"OUTPUT_OBJECTS_DIRECTORY")
    body=objects_dir/parsed.parts[4]
    need(not body.is_symlink() and body.is_file(),"OUTPUT_PUT_BODY_PATH")
    try:
        body.resolve(strict=True).relative_to(root.resolve(strict=True))
    except (OSError,ValueError):
        raise Refused("OUTPUT_PUT_BODY_ESCAPE") from None
    return body

def validate_saved_output_roundtrips(fixture,plan):
    event_path=fixture/"s3-events.jsonl"
    need(event_path.is_file() and not event_path.is_symlink(),"OUTPUT_EVENT_LOG_REQUIRED")
    events=[json.loads(line) for line in event_path.read_text().splitlines() if line]
    cases=plan.get("cases")
    need(isinstance(cases,list) and len(cases)==6,"OUTPUT_POSITIVE_CASE_SET")
    for case in cases:
        rid=case["request_id"]; obs=fixture/(rid+".observation.json"); rsp=fixture/(rid+".response.json")
        need(obs.is_file() and rsp.is_file() and not obs.is_symlink() and not rsp.is_symlink(),"OUTPUT_CASE_RECORDS")
        response_raw=rsp.read_bytes(); observation_raw=obs.read_bytes()
        validate_output_roundtrip(case,json.loads(response_raw),json.loads(observation_raw),events,fixture,observation_raw)

def patch_runner(source):
    from inspect import getsource
    helpers="\n"+getsource(_runner_output_key_for_case)+"\n"+getsource(_runner_validate_output_roundtrip)+"\n"
    marker="\ndef main():\n"
    if source.count(marker)!=1: raise Refused("OUTPUT_RUNNER_HELPER_ANCHOR")
    durable="""\nclass _DurableEvents(list):
    def __init__(self,path):
        super().__init__(); self.path=Path(path); self.path.write_bytes(b'')
    def append(self,event):
        super().append(event)
        with self.path.open('ab') as stream:
            stream.write(json.dumps(event,sort_keys=True,separators=(',',':')).encode()+b'\\n')
            stream.flush(); os.fsync(stream.fileno())
"""
    source=source.replace("from urllib.parse import urlsplit", "from urllib.parse import urlsplit, parse_qsl",1)
    source=source.replace(marker,durable+helpers+marker,1)
    anchor_events="    s3_events=[]; artifact_root=args.output/'s3-objects'; artifact_root.mkdir(exist_ok=False)"
    if source.count(anchor_events)!=1: raise Refused("OUTPUT_DURABLE_EVENT_ANCHOR")
    source=source.replace(anchor_events,"    s3_events=_DurableEvents(args.output/'s3-events.jsonl'); artifact_root=args.output/'s3-objects'; artifact_root.mkdir(exist_ok=False)",1)
    setup_anchor="    class S3Handler(parent):"
    setup="""    output_keys={}
    for output_case in cases:
        output_bucket,output_key=_runner_output_key_for_case(output_case)
        if (output_bucket,output_key) in output_keys: raise ValueError('OUTPUT_KEY_ALIAS')
        output_keys[(output_bucket,output_key)]={'request_id':output_case['request_id']}
"""
    if source.count(setup_anchor)!=1: raise Refused("OUTPUT_GET_CLASS_ANCHOR")
    source=source.replace(setup_anchor,setup+setup_anchor,1)
    cls=source.index("    class S3Handler(parent):"); start=source.index("        def do_GET(self):\n",cls); end=source.index("\n    s3,s3_thread=",start)
    new="""        def send_header(self,keyword,value):
            if keyword.lower()=='x-amz-version-id':
                b,k=self.identity_from_path()
                if self.command in ('GET','PUT') and (b,k) in output_keys and value=='fixture-object-v1':
                    return BaseHTTPRequestHandler.send_header(self,keyword,value)
                return
            return super().send_header(keyword,value)
        def do_GET(self):
            b,k=self.identity_from_path()
            output_case=output_keys.get((b,k))
            if output_case is not None:
                meta=type(self).object_metadata.get((b,k))
                if not meta:
                    s3_events.append({'method':'GET','bucket':b,'key':k,'status':404,'reason':'OUTPUT_OBJECT_NOT_UPLOADED'})
                    return response(self,404,b'output object not uploaded')
                query=parse_qsl(urlsplit(self.path).query,keep_blank_values=True)
                counts={}
                for name,value in query: counts[name]=counts.get(name,0)+1
                # The pinned smithy S3 client emits x-id=GetObject; the fixture
                # permits that one operation tag plus the exact returned version.
                allowed_query=(not any(count>1 for count in counts.values())
                    and set(counts).issubset({'versionId','x-id'})
                    and counts.get('versionId',0)<=1 and counts.get('x-id',0)<=1
                    and all((name=='versionId' and value=='fixture-object-v1') or
                            (name=='x-id' and value=='GetObject') for name,value in query))
                if not allowed_query:
                    s3_events.append({'method':'GET','bucket':b,'key':k,'status':400,'query':query,'reason':'OUTPUT_QUERY_REJECTED'})
                    return response(self,400,b'unsupported output query parameters')
                supplied_match=self.headers.get('If-Match')
                if supplied_match is not None and supplied_match!=meta.get('etag'):
                    s3_events.append({'method':'GET','bucket':b,'key':k,'status':412,'reason':'OUTPUT_IF_MATCH_MISMATCH'})
                    return response(self,412,b'output If-Match mismatch')
                put_events=[e for e in s3_events if e.get('method')=='PUT' and e.get('bucket')==b and e.get('key')==k]
                if len(put_events)!=1:
                    s3_events.append({'method':'GET','bucket':b,'key':k,'status':500,'reason':'OUTPUT_PUT_RECORD_MISSING_OR_DUPLICATED'})
                    return response(self,500,b'output PUT record missing or duplicated')
                put=put_events[0]; body_path=put.get('path')
                path_obj=Path(body_path) if isinstance(body_path,str) else None
                if path_obj is None: return response(self,500,b'output PUT body path missing')
                artifact_dir=Path(args.output)/'s3-objects'
                expected_dir_unresolved=artifact_dir/'s3-objects'
                if artifact_dir.is_symlink() or not artifact_dir.is_dir() or expected_dir_unresolved.is_symlink() or not expected_dir_unresolved.is_dir(): return response(self,500,b'output PUT objects directory missing or symlinked')
                expected_dir=expected_dir_unresolved.resolve()
                try: path_obj.resolve(strict=True).relative_to(expected_dir)
                except (OSError,ValueError): return response(self,500,b'output PUT body path escaped results mount')
                if path_obj.parent.resolve()!=expected_dir or not path_obj.name.startswith('object-') or not path_obj.name.endswith('.bin') or len(path_obj.name)!=15 or not path_obj.name[7:11].isdigit(): return response(self,500,b'output PUT body path outside results mount')
                if body_path!=meta.get('path') or path_obj.is_symlink() or not path_obj.is_file(): return response(self,500,b'output PUT body path missing or changed')
                body=path_obj.read_bytes(); actual_sha=hashlib.sha256(body).hexdigest()
                if len(body)!=put.get('bytes') or actual_sha!=put.get('sha256') or actual_sha!=meta.get('sha256'):
                    return response(self,500,b'output PUT body identity mismatch')
                self.send_response(200)
                self.send_header('Content-Length',str(len(body)))
                self.send_header('ETag',meta['etag'])
                self.send_header('x-amz-meta-sha256',actual_sha)
                self.send_header('X-Amz-Version-Id','fixture-object-v1')
                self.send_header('Connection','close')
                self.end_headers(); self.wfile.write(body); self.close_connection=True
                s3_events.append({'method':'GET','bucket':b,'key':k,'status':200,'bytes':len(body),
                                  'sha256':actual_sha,'advertised_sha256':actual_sha,
                                  'version_id':'fixture-object-v1','query':query,
                                  'request_id':output_case['request_id'],'output_roundtrip':True,
                                  'corrupted_fixture_body':False})
                return
            descriptor=next((x['request']['output_fixture'] for x in cases if x['request']['output_fixture']['key']==k),None)
            if 'versionId=' in urlsplit(self.path).query or 'version-id=' in urlsplit(self.path).query:
                s3_events.append({'method':'GET','bucket':b,'key':k,'status':400,'reason':'INPUT_VERSION_QUERY_REJECTED'})
                return response(self,400,b'input fixture must use unversioned contract')
            if b!=bucket or descriptor is None:
                s3_events.append({'method':'GET','bucket':b,'key':k,'status':403,'reason':'FIXTURE_GET_NOT_ALLOWLISTED'})
                return response(self,403,b'fixture GET not allowlisted')
            if self.headers.get('If-Match')!=descriptor['etag']:
                s3_events.append({'method':'GET','bucket':b,'key':k,'status':412,'reason':'INPUT_IF_MATCH_REQUIRED'})
                return response(self,412,b'input fixture If-Match required')
            path,size,expected_sha=allowed[k]; body=path.read_bytes(); corrupt=type(self).corrupt_next
            if corrupt:
                type(self).corrupt_next=False
                body=bytes([body[0]^1])+body[1:]
            if len(body)!=size: return response(self,500,b'fixture body length changed')
            self.send_response(200); self.send_header('Content-Length',str(size))
            self.send_header('ETag',descriptor['etag']); self.send_header('x-amz-meta-sha256',expected_sha)
            self.send_header('Connection','close'); self.end_headers(); self.wfile.write(body); self.close_connection=True
            s3_events.append({'method':'GET','bucket':b,'key':k,'status':200,'bytes':len(body),
                              'sha256':hashlib.sha256(body).hexdigest(),'advertised_sha256':expected_sha,
                              'corrupted_fixture_body':corrupt})
            return"""
    source=source[:start]+new+source[end:]
    old_observation_flow="""            decoded=json.loads(raw)
            if decoded.get('query_success') is not True or decoded.get('correctness_success') is not True:
                raise AssertionError('output runtime response not successful: '+rid)
            observation_key=(decoded.get('artifact') or {}).get('key')
            meta=api_s3_metadata(s3, req['artifact_bucket'], observation_key)
            observation_raw=Path(meta['path']).read_bytes(); obs=json.loads(observation_raw)
            if obs.get('request_id')!=rid or obs.get('attempt_id')!=req['attempt_id']:
                raise AssertionError('observation request binding mismatch: '+rid)
            if obs.get('query_success') is not True or obs.get('correctness_success') is not True:
                raise AssertionError('worker observation not eligible success: '+rid)
            Path(args.output/(rid+'.observation.json')).write_bytes(observation_raw)"""
    new_observation_flow="""            decoded=json.loads(raw)
            response_artifact=decoded.get('artifact')
            expected_observation_key=req['artifact_prefix']+'/'+req['attempt_id']+'/observation.json'
            if (not isinstance(response_artifact,dict) or response_artifact.get('bucket')!=req['artifact_bucket']
                    or response_artifact.get('key')!=expected_observation_key
                    or response_artifact.get('outcome')!='ACKNOWLEDGED'):
                raise AssertionError('runtime observation artifact pointer mismatch: '+rid)
            observation_key=response_artifact['key']
            meta=api_s3_metadata(s3, req['artifact_bucket'], observation_key)
            observation_raw=Path(meta['path']).read_bytes()
            Path(args.output/(rid+'.observation.json')).write_bytes(observation_raw)
            obs=json.loads(observation_raw)
            if obs.get('request_id')!=rid or obs.get('attempt_id')!=req['attempt_id']:
                raise AssertionError('observation request binding mismatch: '+rid)
            if decoded.get('request_id')!=rid or decoded.get('attempt_id')!=req['attempt_id']:
                raise AssertionError('runtime response identity mismatch: '+rid)
            if decoded.get('query_success') is not True or decoded.get('correctness_success') is not True:
                raise AssertionError('output runtime response not successful: '+rid)
            if obs.get('query_success') is not True or obs.get('correctness_success') is not True:
                raise AssertionError('worker observation not eligible success: '+rid)
            _runner_validate_output_roundtrip(case,decoded,obs,s3_events,args.output,observation_raw)"""
    if source.count(old_observation_flow)!=1: raise Refused("OUTPUT_OBSERVATION_PERSISTENCE_ANCHOR")
    source=source.replace(old_observation_flow,new_observation_flow,1)
    anchor="        # Keep the exact same worker/helper alive until the real runtime enters its final next-poll."
    if source.count(anchor)!=1: raise Refused("OUTPUT_EVENT_LOG_ANCHOR")
    source=source.replace("'negative_cases':len(negatives),","'negative_cases':len(negatives),'output_roundtrip_cases':sum(1 for e in s3_events if e.get('method')=='GET' and e.get('output_roundtrip') is True),",1)
    return source

def _runner_output_key_for_case(case):
    req=case.get("request"); cell=case.get("cell")
    if not isinstance(req,dict) or not isinstance(cell,dict): raise AssertionError("OUTPUT_CASE_SHAPE")
    filename={"ipc":"fixture.arrow","parquet":"fixture.parquet"}.get(cell.get("format"))
    prefix=req.get("artifact_prefix"); bucket=req.get("artifact_bucket")
    if filename is None or not isinstance(prefix,str) or not prefix or prefix.endswith("/") or not isinstance(bucket,str) or not bucket:
        raise AssertionError("OUTPUT_CASE_DESTINATION")
    return bucket,prefix+"/output/"+filename

def _runner_validate_output_roundtrip(case,response_value,observation,events,body_root,observation_raw):
    def require(value,code):
        if not value: raise AssertionError(code)
    req=case['request']; rid=case['request_id']; bucket=req['artifact_bucket']
    fmt=case['cell']['format']; filename={'ipc':'fixture.arrow','parquet':'fixture.parquet'}.get(fmt)
    key=req['artifact_prefix']+'/output/'+filename
    expected_observation_key=req.get('artifact_prefix','')+'/'+req.get('attempt_id','')+'/observation.json'
    runtime_artifact=response_value.get('artifact')
    require(response_value.get('request_id')==rid and response_value.get('attempt_id')==req.get('attempt_id'),'OUTPUT_RUNTIME_IDENTITY')
    require(response_value.get('query_success') is True and response_value.get('correctness_success') is True
            and response_value.get('failure') in (None,{}),'OUTPUT_RUNTIME_NOT_VERIFIED')
    require(isinstance(runtime_artifact,dict) and runtime_artifact.get('bucket')==bucket
            and runtime_artifact.get('key')==expected_observation_key and runtime_artifact.get('outcome')=='ACKNOWLEDGED',
            'OUTPUT_RUNTIME_ARTIFACT_BINDING')
    require(runtime_artifact.get('bytes')==len(observation_raw)
            and runtime_artifact.get('sha256')==hashlib.sha256(observation_raw).hexdigest(),
            'OUTPUT_RUNTIME_ARTIFACT_BYTES_HASH')
    require(observation.get('request_id')==rid and observation.get('attempt_id')==req.get('attempt_id'),'OUTPUT_OBSERVATION_IDENTITY')
    require(observation.get('query_success') is True and observation.get('correctness_success') is True and observation.get('output_success') is True and observation.get('failure') in (None,{}),'OUTPUT_OBSERVATION_NOT_SUCCESS')
    pub=observation.get('output_publication')
    require(isinstance(pub,dict) and pub.get('status')=='VERIFIED' and pub.get('failure') in (None,{}),'OUTPUT_PUBLICATION_NOT_VERIFIED')
    destination=pub.get('destination')
    require(isinstance(destination,dict) and destination.get('bucket')==bucket and destination.get('key')==key,
            'OUTPUT_PUBLICATION_DESTINATION')
    receipt=observation.get('output_artifact')
    require(isinstance(receipt,dict) and receipt.get('outcome')=='VERIFIED' and receipt.get('verification')=='FULL_DOWNLOAD_SHA256_MATCH' and receipt.get('bucket')==bucket and receipt.get('key')==key,'OUTPUT_RECEIPT')
    sha=receipt.get('sha256'); size=receipt.get('bytes')
    require(isinstance(sha,str) and len(sha)==64 and all(ch in '0123456789abcdef' for ch in sha) and isinstance(size,int) and not isinstance(size,bool) and size>0 and receipt.get('verification_sha256')==sha and receipt.get('verification_bytes')==size,'OUTPUT_RECEIPT_IDENTITY')
    puts=[e for e in events if e.get('method')=='PUT' and e.get('bucket')==bucket and e.get('key')==key]
    gets=[e for e in events if e.get('method')=='GET' and e.get('bucket')==bucket and e.get('key')==key]
    require(len(puts)==1 and len(gets)==1,'OUTPUT_PUT_GET_COUNT')
    put,got=puts[0],gets[0]
    require(put.get('status')==200 and put.get('bytes')==size and put.get('sha256')==sha,'OUTPUT_PUT')
    require(got.get('status')==200 and got.get('output_roundtrip') is True and got.get('request_id')==rid and got.get('bytes')==size and got.get('sha256')==sha and got.get('advertised_sha256')==sha,'OUTPUT_GET')
    path=put.get('path'); body_path=Path(path) if isinstance(path,str) else None
    artifact_dir=Path(body_root)/'s3-objects'
    require(not artifact_dir.is_symlink() and artifact_dir.is_dir(),'OUTPUT_ARTIFACT_DIRECTORY')
    expected_dir=artifact_dir/'s3-objects'
    require(body_path is not None and body_path.parent==expected_dir and body_path.name.startswith('object-')
            and body_path.name.endswith('.bin') and len(body_path.name)==15 and body_path.name[7:11].isdigit()
            and not body_path.is_symlink() and body_path.is_file(),'OUTPUT_BODY_PATH')
    body=body_path.read_bytes()
    require(len(body)==size and hashlib.sha256(body).hexdigest()==sha,'OUTPUT_BODY_HASH')
