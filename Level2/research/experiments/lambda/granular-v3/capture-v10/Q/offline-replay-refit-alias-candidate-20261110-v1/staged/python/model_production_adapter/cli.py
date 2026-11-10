"""Staged standalone CLI; existing models.py CLI remains the schema3 route."""
import argparse,json
from pathlib import Path
try:from . import pipeline as p
except ImportError:import pipeline as p
def main(argv=None,synthetic_context=None):
 a=argparse.ArgumentParser();a.add_argument('command',choices=('freeze4','evaluate4','replay4','issue-sidecar4'));a.add_argument('--root',type=Path,required=True);a.add_argument('--manifest',required=True);a.add_argument('--output',type=Path,required=True);a.add_argument('--model');a.add_argument('--report');a.add_argument('--aux-manifest');args=a.parse_args(argv);root=args.root.resolve();args.output=args.output if args.output.is_absolute()else root/args.output
 if args.command=='issue-sidecar4':
  authority=json.loads(p.scoped(root,args.manifest,True).read_bytes());p.m.verify(authority,'issuer_authority_sha256');block=authority['subject_block'];p.f.need(block in ('discovery','confirmation','confirmation_current','auxiliary','readiness','calibration'),'SIDECAR_SUBJECT_BLOCK')
  if block in ('confirmation','confirmation_current'):
   if not args.model:a.error('confirmation qualification requires frozen --model')
   old=p.scientific_legacy(root);bundle=p.m.load(p.scoped(root,args.model),old);p.validate_production(bundle,old);p.f.need(authority['campaign_id']==bundle['campaign_id'],'SIDECAR_FROZEN_CONFIRMATION_SCOPE')
  record=p.document(root,authority['record'],block in ('confirmation','confirmation_current'));p.f.need(record['block']==block and record['campaign_id']==authority['campaign_id'],'SIDECAR_RECORD_AUTHORITY');kind=authority['issuer_kind'];p.f.need((kind=='EXCLUDED_NATIVE_RECORD_V2')==(record.get('benchmark_eligible')is False),'SIDECAR_ELIGIBILITY_KIND');name='excluded.py'if kind=='EXCLUDED_NATIVE_RECORD_V2'else 'native_issuer.py';p.f.need(kind in ('EXCLUDED_NATIVE_RECORD_V2','NATIVE_QUALIFICATION_SIDECAR_V2'),'SIDECAR_ISSUER_KIND');spec=p.importlib.util.spec_from_file_location('authorized_native_sidecar_cli',p.H/name);issuer=p.importlib.util.module_from_spec(spec);spec.loader.exec_module(issuer);result=issuer.issue(root,record=record,**authority['inputs']);p.m.write_immutable(args.output,result,allow_confirmation=block in ('confirmation','confirmation_current'));return result
 if synthetic_context is None:old=p.scientific_legacy(root);store=p.c.verified_main_store(root);catalog=json.loads((root/'config/preinvoke-catalog.json').read_bytes())['cells']
 else:old,store,catalog=synthetic_context
 ref=json.loads(p.scoped(root,args.manifest,args.command!='freeze4').read_bytes())
 if args.command=='freeze4':
  auxiliary=json.loads(p.scoped(root,args.aux_manifest).read_bytes())if args.aux_manifest else None;bundle=p.freeze_discovery(root,ref,store,catalog,old,auxiliary_manifest=auxiliary);p.m.write_immutable(args.output,bundle);return bundle
 if not args.model:a.error('--model required')
 bundle=p.m.load(p.scoped(root,args.model),old)
 if args.command=='evaluate4':return p.evaluate_once(root,ref,bundle,store,catalog,old,args.output)
 if not args.report:a.error('--report bound-reference JSON required')
 return p.replay_archive(root,ref,bundle,store,catalog,old,json.loads(args.report),args.output)
if __name__=='__main__':main()


# Finite frontdoor input capacity, not attempt allocation or admission authority.
MODEL_MANIFEST_CAP=192*1024**2
MODEL_RUNBOOK_CAP=32*1024
MODEL_ATTEMPT_ROWS=3840
MODEL_REFERENCE_COUNT=34592

def bounded_frontdoor_bytes(path, cap):
 import os,stat
 path=Path(path);before=path.stat(follow_symlinks=False)
 if not stat.S_ISREG(before.st_mode)or before.st_size>cap:raise ValueError('MODEL_DOCUMENT_BYTE_CAP_OR_TYPE')
 flags=os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)
 fd=os.open(path,flags)
 try:
  opened=os.fstat(fd)
  if (opened.st_dev,opened.st_ino)!=(before.st_dev,before.st_ino):raise ValueError('MODEL_DOCUMENT_CHANGED')
  with os.fdopen(fd,'rb',closefd=False)as stream:raw=stream.read(cap+1)
  after=os.fstat(fd)
 finally:os.close(fd)
 end=path.stat(follow_symlinks=False)
 identity=lambda st:(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_mode)
 if len(raw)>cap or len(raw)!=before.st_size or identity(before)!=identity(after)or identity(before)!=identity(end):raise ValueError('MODEL_DOCUMENT_CHANGED_OR_CAP')
 return raw

def model_document_capacity(doc):
 if not isinstance(doc,dict):raise ValueError('MODEL_DOCUMENT_OBJECT_REQUIRED')
 for key in ('attempts','receipts'):
  if key in doc and(not isinstance(doc[key],(dict,list))or len(doc[key])>MODEL_ATTEMPT_ROWS):raise ValueError('MODEL_DOCUMENT_ROW_CAP')
 if 'artifacts'in doc and(not isinstance(doc['artifacts'],dict)or len(doc['artifacts'])>32):raise ValueError('MODEL_DOCUMENT_ARTIFACT_CAP')
 stack=[(doc,0)];nodes=0;refs=0;metadata_bytes=0
 while stack:
  value,depth=stack.pop();nodes+=1
  if nodes>500000 or depth>64:raise ValueError('MODEL_DOCUMENT_STRUCTURE_CAP')
  if isinstance(value,dict):
   if {'path','bytes','sha256'}<=set(value):
    refs+=1
    if set(value)!={'path','bytes','sha256'}or refs>MODEL_REFERENCE_COUNT or not isinstance(value['path'],str)or len(value['path'].encode())>512 or type(value['bytes'])is not int or not 0<=value['bytes']<2**63 or not isinstance(value['sha256'],str)or len(value['sha256'])!=64 or any(c not in '0123456789abcdef'for c in value['sha256'])or len(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode())>4096:raise ValueError('MODEL_DOCUMENT_REFERENCE_CAP_OR_SHAPE')
   else:
    metadata_bytes+=2+max(0,len(value)-1)+sum(len(json.dumps(k,ensure_ascii=True).encode())+1 for k in value)
    stack.extend((v,depth+1)for v in value.values())
  elif isinstance(value,list):
   metadata_bytes+=2+max(0,len(value)-1);stack.extend((v,depth+1)for v in value)
  else:metadata_bytes+=len(json.dumps(value,ensure_ascii=True).encode())
  if metadata_bytes>16*1024**2:raise ValueError('MODEL_DOCUMENT_METADATA_CAP')
 return {'metadata_bytes':metadata_bytes,'attempt_row_cap':MODEL_ATTEMPT_ROWS,'reference_count':refs,'reference_cap':MODEL_REFERENCE_COUNT}

# Pure planning plus exact small document validation; never dispatches work.
def frontdoor_document(root, path, expected_sha):
 import hashlib
 root=Path(root).resolve();relative=Path(path)
 if relative.is_absolute():relative=relative.relative_to(root)
 if '..'in relative.parts or not relative.is_relative_to('evidence/qualification'):raise ValueError('MODEL_RUNBOOK_SCOPE')
 def read(ref):
  name=Path(ref['path'])
  if name.is_absolute()or '..'in name.parts:raise ValueError('MODEL_RUNBOOK_REFERENCE_SCOPE')
  parts=tuple(x.casefold()for x in name.parts)
  if any(x in ('sealed-reserve','sealed-confirmation')for x in parts)or (len(parts)>2 and parts[:2]==('evidence','raw')and parts[2]in ('reserve.jsonl','confirmation.jsonl')):raise ValueError('MODEL_RUNBOOK_PROTECTED_DATA')
  target=root/name
  if any(x.is_symlink()for x in (target,*target.parents)):raise ValueError('MODEL_RUNBOOK_SYMLINK')
  raw=bounded_frontdoor_bytes(target,MODEL_MANIFEST_CAP)
  if len(raw)>MODEL_MANIFEST_CAP or type(ref['bytes'])is not int or len(raw)!=ref['bytes']or hashlib.sha256(raw).hexdigest()!=ref['sha256']:raise ValueError('MODEL_RUNBOOK_REFERENCE_CHANGED')
  return raw
 target=root/relative
 if any(x.is_symlink()for x in(target,*target.parents)):raise ValueError('MODEL_RUNBOOK_SYMLINK')
 raw=bounded_frontdoor_bytes(target,MODEL_RUNBOOK_CAP)
 if len(raw)>MODEL_RUNBOOK_CAP or hashlib.sha256(raw).hexdigest()!=expected_sha:raise ValueError('MODEL_RUNBOOK_CHANGED')
 doc=json.loads(raw);config_path=root/'config/campaign.json';contract=root/'python/calibration_epoch_auditor_contract.json'
 if any(x.is_symlink()for target in (config_path,contract)for x in(target,*target.parents)):raise ValueError('MODEL_RUNBOOK_SYMLINK')
 config=json.loads(bounded_frontdoor_bytes(config_path,2*1024**2))
 if doc.get('schema')!='EXPLICIT_SCHEMA4_RUNBOOK_V1'or doc.get('model_schema_version')!=4 or doc.get('campaign_id')!=config['campaign_id']or doc.get('source_contract_sha256')!=hashlib.sha256(bounded_frontdoor_bytes(contract,2*1024**2)).hexdigest():raise ValueError('MODEL_RUNBOOK_IDENTITY')
 roles=doc.get('manifests');allowed={'discovery','qualified_T','evaluation','replay'}
 if not isinstance(roles,dict)or not set(roles)<=allowed:raise ValueError('MODEL_RUNBOOK_ROLES')
 values={k:json.loads(read(v))for k,v in roles.items()}
 for value in values.values():model_document_capacity(value)
 for value in values.values():
  if value.get('campaign_id')!=doc['campaign_id']:raise ValueError('MODEL_RUNBOOK_CAMPAIGN_MISMATCH')
 if 'discovery'in values and(values['discovery'].get('schema')!='STAGED_MODEL_INPUT_CLOSURE_V1'or values['discovery'].get('block')!='discovery'):raise ValueError('MODEL_RUNBOOK_DISCOVERY_ROLE')
 if 'qualified_T'in values and(values['qualified_T'].get('block')!='auxiliary'or values['qualified_T'].get('scope')!='T_OPERATOR_TARGETS_ONLY'):raise ValueError('MODEL_RUNBOOK_T_ROLE')
 for role in ('evaluation','replay'):
  if role in values and(values[role].get('schema')!='STAGED_EVALUATION_AUTHORITY_V1'or values[role].get('operation')!='EVALUATE_FROZEN_ONCE_NO_TUNING'or values[role].get('block')!='confirmation_current'):raise ValueError('MODEL_RUNBOOK_EVALUATION_ROLE')
 return doc,{'path':str(relative),'bytes':len(raw),'sha256':expected_sha}

def frontdoor_plan(raw, default_root, resolve_alias):
 raw=list(raw);remaining=[];options={};legacy=False;sealed=False;i=0
 while i<len(raw):
  arg=raw[i]
  if arg in ('--model-runbook','--model-runbook-sha256'):
   if arg in options or i+1==len(raw):raise ValueError('MODEL_RUNBOOK_ARGUMENT')
   options[arg]=raw[i+1];i+=2;continue
  if arg=='--legacy-model-schema3':
   if legacy:raise ValueError('DUPLICATE_LEGACY_MODE')
   legacy=True;i+=1;continue
  if arg=='--sealed-reserve':sealed=True;i+=1;continue
  remaining.append(arg);i+=1
 if not remaining:return raw
 high=remaining[0]in ('freeze-model','freeze','report')or(remaining[0]=='replay'and '--offline'in remaining)or(remaining[0]=='run'and any(x in remaining for x in ('confirmation','reserve')))
 if not high:
  if remaining[0] in ('model-freeze4','model-report4','model-replay4') and set(options)!={'--model-runbook','--model-runbook-sha256'}:raise ValueError('EXPLICIT_SCHEMA4_RUNBOOK_REQUIRED')
  if options and not remaining[0].startswith('model-'):raise ValueError('MODEL_RUNBOOK_OPERATION_REQUIRED')
  suffix=[item for pair in options.items()for item in pair]+(['--legacy-model-schema3']if legacy else[])+(['--sealed-reserve']if sealed else[])
  return [[*command,*suffix]for command in resolve_alias(remaining)]
 if legacy and options:raise ValueError('MODEL_GENERATION_MODES_CONFLICT')
 reserve=remaining[0]=='run'and 'reserve'in remaining
 if reserve and not sealed:raise ValueError('RESERVE_REQUIRES_EXPLICIT_OUTER_SEALED_SCOPE')
 root=Path(remaining[remaining.index('--root')+1]).resolve()if '--root'in remaining else Path(default_root).resolve()
 document=None
 if not legacy:
  if set(options)!={'--model-runbook','--model-runbook-sha256'}:raise ValueError('EXPLICIT_SCHEMA4_RUNBOOK_REQUIRED')
  document,_=frontdoor_document(root,options['--model-runbook'],options['--model-runbook-sha256'])
 commands=resolve_alias(remaining);planned=[]
 for command in commands:
  name=command[0];tail=command[1:]
  if not legacy and name in ('freeze','report','replay'):
   if any(flag in tail for flag in ('--manifest','--aux-model-input-manifest')):raise ValueError('MODEL_RUNBOOK_MANIFEST_OVERRIDE_FORBIDDEN')
   roles=('discovery','qualified_T')if name=='freeze'else(('evaluation',)if name=='report'else('replay',))
   if not set(roles)<=set(document['manifests']):raise ValueError('MODEL_RUNBOOK_REQUIRED_ROLE_MISSING')
   name={'freeze':'model-freeze4','report':'model-report4','replay':'model-replay4'}[name]
   tail=[*tail,'--manifest',document['manifests'][roles[0]]['path']]
   if len(roles)==2:tail+=['--aux-model-input-manifest',document['manifests']['qualified_T']['path']]
   tail+=['--model-runbook',options['--model-runbook'],'--model-runbook-sha256',options['--model-runbook-sha256']]
  elif legacy and name in ('freeze','report','replay'):tail+=['--legacy-model-schema3']
  if sealed:tail+=['--sealed-reserve']
  planned.append([name,*tail])
 # The documented offline command reproduces predictions/report and the fit.
 # Both children retain ordinary campaign actions, gates and source validation.
 if not legacy and remaining[0]=='replay' and '--offline'in remaining:
  refit=['model-refit4']
  if '--root'in remaining:
   refit+=['--root',str(root)]
  refit+=['--model-runbook',options['--model-runbook'],'--model-runbook-sha256',options['--model-runbook-sha256']]
  planned.append(refit)
 return planned
