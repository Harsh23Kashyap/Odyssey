"""Deterministic source-only Lambda ZIP; no install/deploy/invoke."""
import argparse,hashlib,importlib.util,io,json,os,zipfile
from pathlib import Path
HERE=Path(__file__).resolve().parent

def load():
 s=importlib.util.spec_from_file_location('finite_vm_handler_source',HERE/'verifier.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def config_for_job(job_id,index_key=None,restore_manifest_ref=None):
 h=load();h.canonical_id(job_id)
 if index_key is not None:h.need(index_key==h.INDEX_KEY,'FIXED_EXISTING_INDEX_KEY')
 v={'schema_version':1,'archive':{'bucket':h.BUCKET,'key':h.ARCHIVE_KEY,'bytes':h.ARCHIVE_BYTES,'sha256':h.ARCHIVE_SHA,'etag':h.ETAG,'version_id':None},'index':{'bucket':h.BUCKET,'key':h.INDEX_KEY,'bytes':h.INDEX_BYTES,'sha256':h.INDEX_SHA},'proof_prefix':h.BASE+'/jobs/'+job_id}
 if restore_manifest_ref is not None:h.location(restore_manifest_ref);v['restore_manifest_ref']=restore_manifest_ref
 return v
def bundle_bytes():
 source=(HERE/'verifier.py').read_bytes();compile(source,'handler.py','exec');out=io.BytesIO();member=zipfile.ZipInfo('handler.py',(1980,1,1,0,0,0));member.create_system=3;member.external_attr=(0o100644<<16);member.compress_type=zipfile.ZIP_DEFLATED
 with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9)as z:z.writestr(member,source,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
 return out.getvalue()
def build_bundle(output):
 path=Path(output);raw=bundle_bytes();assert raw==bundle_bytes();source=(HERE/'verifier.py').read_bytes()
 with path.open('xb')as f:f.write(raw);f.flush();os.fsync(f.fileno())
 return {'status':'SOURCE_ONLY_DETERMINISTIC_PACKAGE_NOT_DEPLOYMENT','zip_path':str(path),'zip_bytes':len(raw),'zip_sha256':hashlib.sha256(raw).hexdigest(),'handler':'handler.lambda_handler','member':'handler.py','source_sha256':hashlib.sha256(source).hexdigest(),'runtime':'python3.13','architecture':'x86_64','memory_mb':1024,'timeout_seconds':900,'ephemeral_storage_mb':3072,'reproducibility':'two independently assembled byte streams identical','sdk':'AWS runtime-provided boto3/botocore; versions captured in actual proof, not inferred from local import'}
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--output',required=True,type=Path);v=a.parse_args();print(json.dumps(build_bundle(v.output),sort_keys=True,indent=2))
