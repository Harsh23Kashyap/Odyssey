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
