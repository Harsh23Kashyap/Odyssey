"""Offline complete-population assembly. Native validators are supplied explicitly."""
import hashlib,json
from pathlib import Path

def need(value,message):
 if not value:raise ValueError(message)
def canonical(value):return (json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def reference(root,path,allow_confirmation=False):
 root=Path(root).resolve();path=Path(path);path=path if path.is_absolute() else root/path
 need(path.is_relative_to(root),'REFERENCE_OUTSIDE_ROOT');rel=path.relative_to(root)
 need('..' not in rel.parts and not any('reserve' in x.lower() or 'sealed' in x.lower() or (not allow_confirmation and 'confirmation' in x.lower()) for x in rel.parts),'PROTECTED_REFERENCE')
 current=root
 for part in rel.parts:current/=part;need(not current.is_symlink(),'SYMLINK_REFERENCE')
 raw=path.read_bytes();return {'path':str(rel),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
def read(root,ref,allow_confirmation=False):
 need(reference(root,ref['path'],allow_confirmation)==ref,'BOUND_REFERENCE_CHANGED');return (Path(root)/ref['path']).read_bytes()
def rows(raw):return [json.loads(x) for x in raw.splitlines() if x.strip()]
def assemble(root,*,block,artifacts,catalog_sha256,campaign_id,target_boundary,repetitions,attempt_inputs,exporter,native_issuer,excluded_issuer,verify_authority,sign,output,auxiliary_manifest=None,allow_confirmation=False):
 """Seams must be the installed native APIs; fixtures do not establish native proof.
 exporter writes native records/cells/provenance. Issuers and verifier must raise
 on invalid originals. Final output is published only after complete validation.
 """
 root=Path(root).resolve();need(block in ('discovery','auxiliary','confirmation_current'),'BLOCK_SCOPE');need(allow_confirmation==(block=='confirmation_current'),'CONFIRMATION_SCOPE_OPT_IN');ledger_block='confirmation' if allow_confirmation else block;need(type(repetitions)is int and repetitions>0,'REPETITIONS')
 required={'ledger','mapping','admission','source_freeze','protocol'};need(set(artifacts)>=required,'ARTIFACT_ROLES')
 if allow_confirmation:need(artifacts['ledger']['path']=='evidence/raw/confirmation.jsonl','CONFIRMATION_CANONICAL_LEDGER')
 before={key:read(root,ref,allow_confirmation) for key,ref in artifacts.items()};admission=json.loads(before['admission']);need(admission.get('status')=='ADMITTED' and admission.get('campaign_id')==campaign_id and admission.get('source_freeze_sha256')==artifacts['source_freeze']['sha256'],'GENUINE_SUPPLIED_ADMISSION_REQUIRED')
 ledger=rows(before['ledger']);dispatch={};terminal={}
 for item in ledger:
  need(item.get('block')==ledger_block,'LEDGER_BLOCK');kind=item.get('record_type');need(kind in ('DISPATCH','OUTCOME','RESOLUTION'),'LEDGER_RECORD_KIND');target=dispatch if kind=='DISPATCH' else terminal;aid=item['attempt_id'];need(aid not in target,'DUPLICATE_DISPATCH_OR_TERMINAL');target[aid]=item
 need(dispatch and set(dispatch)==set(terminal),'PENDING_OR_ORPHAN_ATTEMPT');need(set(attempt_inputs)==set(dispatch),'EVERY_ATTEMPT_INPUT_REQUIRED')
 if block=='auxiliary':
  need(isinstance(auxiliary_manifest,dict) and set(auxiliary_manifest)=={'scope','parent_main_identity','related_query_ids','artifacts'},'AUXILIARY_MANIFEST_REQUIRED')
  need(auxiliary_manifest['scope']=='T_OPERATOR_TARGETS_ONLY','AUXILIARY_SCOPE')
  need(set(auxiliary_manifest['artifacts'])=={'T_role','T_parent_validation','T_catalog','T_descriptors','W_role'},'AUXILIARY_ROLE_ARTIFACTS')
  need(all(d['cell_id'].startswith(('W','T')) for d in dispatch.values()),'AUXILIARY_EXACT_ROLE_POPULATION')
  for name,ref in auxiliary_manifest['artifacts'].items():read(root,ref,allow_confirmation)
  artifacts=dict(artifacts,**auxiliary_manifest['artifacts'])
  before.update({name:read(root,ref,allow_confirmation) for name,ref in auxiliary_manifest['artifacts'].items()})
 output=Path(output);output=output if output.is_absolute() else root/output
 need(output.is_relative_to(root) and '..'not in output.relative_to(root).parts,'OUTPUT_CONTAINMENT')
 need(not any(any(word in part.lower() for word in ('reserve','sealed','confirmation')) for part in output.relative_to(root).parts),'PROTECTED_OUTPUT')
 need(not output.parent.exists(),'EXCLUSIVE_NEW_POPULATION_DIRECTORY_REQUIRED')
 # Validate output ancestors before any create. Never replace an existing result.
 current=root
 for part in output.relative_to(root).parts:current/=part;need(not current.is_symlink(),'OUTPUT_SYMLINK')
 exported=exporter(ledger_block,output.parent/'records.jsonl');refs=dict(artifacts,**exported);records=rows(read(root,refs['records'],allow_confirmation));need(len(records)==len(dispatch) and {r['attempt_id'] for r in records}==set(dispatch),'EVERY_NATIVE_ATTEMPT_RETAINED')
 feasibility=json.loads(read(root,refs['feasibility'],allow_confirmation));need(feasibility.get('source_sha256')==refs['ledger']['sha256'],'FEASIBILITY_LEDGER_BINDING');attempts={}
 for record in records:
  aid=record['attempt_id'];d=dispatch[aid];t=terminal[aid];inputs=attempt_inputs[aid];need(record['block']==ledger_block and record['campaign_id']==campaign_id and record['cell_id']==d['cell_id']==t['cell_id'],'RECORD_SUBJECT');need(record.get('source_sha256')==refs['ledger']['sha256'],'EXPORT_LEDGER_BINDING')
  if record.get('benchmark_eligible')is False and t.get('qualification',{}).get('benchmark_eligible')is True:raise ValueError('HISTORICAL_SUCCESS_PROJECTION_UNSUPPORTED')
  request_ref=inputs['request'];request=json.loads(read(root,request_ref,allow_confirmation));need(request_ref['sha256']==d['request_sha256'] and request_ref['path']==d['request_path'],'ORIGINAL_REQUEST_BINDING');need(all(request.get(k)==d.get(k) for k in ('attempt_id','cell_id','block')) and request['campaign_id']==campaign_id,'REQUEST_SUBJECT')
  if allow_confirmation:
   issuer_inputs=inputs['issuer_inputs'];ledger_subject=issuer_inputs.get('ledger_relative') or issuer_inputs.get('ledger_ref',{}).get('path')
   need(ledger_subject==refs['ledger']['path']=='evidence/raw/confirmation.jsonl','CONFIRMATION_ORIGINAL_LEDGER_BINDING')
   if 'ledger_relative' in issuer_inputs:need(issuer_inputs.get('block')=='confirmation','CONFIRMATION_NATIVE_ISSUER_BLOCK')
  identities=inputs['identity_artifacts'];roles=('build','config','sql','data','reference')+(() if request['expected_identities'].get('telemetry')is None else ('telemetry',))
  for role in roles:read(root,identities[role],allow_confirmation);need(identities[role]['sha256']==request['expected_identities'][role],'IDENTITY_ARTIFACT_BINDING')
  for ref in inputs.get('bound_evidence_refs',[]):read(root,ref,allow_confirmation)
  sidecar=(native_issuer if record.get('benchmark_eligible')is True else excluded_issuer)(record,inputs['issuer_inputs']);need(sidecar.get('native_issuer',{}).get('schema')==('NATIVE_QUALIFICATION_SIDECAR_V2' if record.get('benchmark_eligible')is True else 'EXCLUDED_NATIVE_RECORD_V2'),'NATIVE_SIDECAR_REQUIRED')
  sidepath=output.parent/('sidecar-'+hashlib.sha256(aid.encode()).hexdigest()+'.json');
  with sidepath.open('xb') as stream:stream.write(canonical(sidecar))
  attempts[aid]={'record_sha256':sidecar['record_sha256'],'request':request_ref,'qualification':reference(root,sidepath,allow_confirmation),'archive_index':inputs.get('archive_index'),'identity_artifacts':identities}
 manifest=sign({'schema':'STAGED_MODEL_INPUT_CLOSURE_V1','evidence_mode':'NATIVE_CAPTURE','block':block,'campaign_id':campaign_id,'catalog_sha256':catalog_sha256,'target_boundary':target_boundary,'repetitions':repetitions,'artifacts':refs,'attempts':attempts},'manifest_sha256')
 if block=='auxiliary':
  manifest=sign(dict({k:v for k,v in manifest.items() if k!='manifest_sha256'},**{k:auxiliary_manifest[k] for k in ('scope','parent_main_identity','related_query_ids')}),'manifest_sha256')
 verify_authority(manifest)
 for key,raw in before.items():need(read(root,artifacts[key],allow_confirmation)==raw,'INPUT_CHANGED_DURING_ASSEMBLY')
 with output.open('xb') as stream:stream.write(canonical(manifest))
 return manifest
