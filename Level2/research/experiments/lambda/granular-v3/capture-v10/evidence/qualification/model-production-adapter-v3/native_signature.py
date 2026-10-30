"""Read-only native source-input equality proof; not a build/qualification receipt."""
import ast,hashlib,json
from pathlib import Path
def sha(path):
 h=hashlib.sha256()
 with Path(path).open('rb')as stream:
  for chunk in iter(lambda:stream.read(1024*1024),b''):h.update(chunk)
 return h.hexdigest()
def prove(root,proposal,output):
 root=Path(root).resolve();proposal=Path(proposal);candidate=proposal/'candidate';manifest=json.loads((root/'evidence/source/freeze.json').read_bytes());scope={row['path']:row for row in manifest['artifacts']};namespace={'Path':Path,'digest':sha};tree=ast.parse((candidate/'python/campaign.py').read_text());fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='requires_worker_rebuild');exec(compile(ast.Module(body=[fn],type_ignores=[]),'exact-existing-aux-policy','exec'),namespace);predicate=namespace['requires_worker_rebuild'];before={};byte_count=0
 for relative,row in scope.items():
  path=root/relative
  if not predicate(root,path):continue
  if not path.is_file()or sha(path)!=row['sha256']:raise ValueError('CURRENT_NATIVE_INPUT_DIFFERS_FROM_FREEZE:'+relative)
  before[relative]=row['sha256'];byte_count+=path.stat().st_size
 changes=json.loads((proposal/'combined-source.pending.json').read_bytes())['subjects'];after=dict(before)
 for row in changes:
  path=candidate/row['path']
  if predicate(candidate,path):after[row['path']]=sha(path)
 if before!=after:raise ValueError('PROPOSAL_CHANGES_NATIVE_INPUTS')
 canonical=lambda value:hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest();result={'status':'NATIVE_SOURCE_INPUT_MAPS_IDENTICAL_NOT_BUILD_ADMISSION','source_freeze_sha256':sha(root/'evidence/source/freeze.json'),'combined_proposal_sha256':sha(proposal/'combined-source.pending.json'),'policy':'Existing exact auxiliary output-catalog exemption; no new model config exemption','native_input_count':len(before),'native_input_bytes_verified':byte_count,'native_before_signature_sha256':canonical(before),'native_after_signature_sha256':canonical(after),'maps_equal':True,'model_protocol_active_config_added':False,'build_toolchain_profile_launcher_binary_reuse_validated':False,'source_compatibility_or_gate_issued':False};out=Path(output)
 if out.exists()or out.is_symlink():raise ValueError('FRESH_NATIVE_PROOF_REQUIRED')
 out.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n');return result
