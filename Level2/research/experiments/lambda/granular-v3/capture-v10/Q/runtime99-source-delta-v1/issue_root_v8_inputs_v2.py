import json,hashlib,os,stat,argparse
from pathlib import Path
from datetime import datetime,timezone
root=Path.cwd(); base='Q/runtime99-source-delta-v1/'
def ref(path):
 p=root/path; assert not p.is_symlink() and p.is_file(); b=p.read_bytes(); return {'path':path,'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
p=argparse.ArgumentParser(); p.add_argument('--draft',required=True); p.add_argument('--draft-sha256',required=True); p.add_argument('--writer-sha256',required=True); args=p.parse_args()
draft=args.draft
assert ref(draft)['sha256']==args.draft_sha256
d=json.loads((root/draft).read_text()); assert d['status']=='DRAFT_NOT_ROOT_REVIEWED'
assert ref(base+'prepare_runtime99_source_delta_v10_controller_candidate.py')['sha256']==args.writer_sha256
assert len(d['source_body_refs'])==25 and len(d['native_artifact_refs'])==5 and len(d['graph_pack_document_refs'])==6
for k in ('campaign_admission','deployment_authorized','dispatch_authorized','scientific_qualification_reuse','full_qualification_claim','query_invoked','lambda_invoked','reserve_access','native_recompiled_by_archiver','cloud_calls_performed'): assert d[k] is False
extras=[('issue_root_v8_inputs_v2.py','proofs/recipes/root-v8-input-issuer.py'),('assemble_runtime99_source_delta_v8_input_draft_v2.py','proofs/recipes/actual-input-assembler.py'),('assemble_runtime99_source_delta_v8_input_draft_v1.py','proofs/historical/input-assembler-v1.py'),('issue_root_v8_inputs_v1.py','proofs/historical/root-input-issuer-v1.py'),('package-v8-preservation-candidate/prepare_bounded_cost_forecast_v1.py','proofs/recipes/cost-forecast-builder.py'),('root-actual-archive-interface-findings-v1.json','proofs/historical/actual-interface-findings-v1.json'),('package-v8-preservation-candidate/history/pre-32m-freeze-cap/preserve_runtime99_source_package_v8_candidate.py','proofs/historical/preserver-before-freeze-cap.py'),('package-v8-preservation-candidate/history/pre-32m-freeze-cap/test_preserve_runtime99_source_package_v8_candidate.py','proofs/historical/preserver-tests-before-freeze-cap.py')]
for path,member in extras: d['additional_evidence_refs'].append({'archive_member':member,'ref':ref(base+path),'kind':'root-reviewed-supporting-recipe-or-history'})
checked=[]
def walk(v):
 if isinstance(v,dict):
  if set(v)=={'path','bytes','sha256'}:
   p=Path(v['path']); assert not p.is_absolute() and '..' not in p.parts and not set(p.parts)&{'sealed-reserve','reserve'}; assert ref(v['path'])==v; checked.append(v)
  else:
   for key,item in v.items():
    if key!='controller_source_parent_snapshot': walk(item)
 elif isinstance(v,list):
  for item in v: walk(item)
walk(d)
for row in d['native_artifact_refs']: assert stat.S_IMODE((root/row['ref']['path']).stat().st_mode)==row['mode']
d['status']='ROOT_REVIEWED_RUNTIME99_SOURCE_DELTA_V8_INPUTS'; d['reviewed_by']='root'; d['reviewed_utc']=datetime.now(timezone.utc).isoformat(); d['reviewed_draft_ref']=ref(draft); d['review_scope']='Exact current local archive inputs; historical controller_source_parent_snapshot canonical descriptors are validated through explicit immutable snapshot refs and the V6 nested archive, not dereferenced as current files. No canonical activation, deployment, admission or query authority'
out=base+'package-v8-inputs/root-reviewed-input-manifest-v1.json'; p=root/out; p.parent.mkdir(parents=True,exist_ok=True)
with p.open('xb') as f: f.write((json.dumps(d,sort_keys=True,indent=2)+'\n').encode()); f.flush(); os.fsync(f.fileno())
print(json.dumps({'status':'ROOT_REVIEWED_V8_INPUTS_ISSUED_NOT_ARCHIVE_EMITTED','ref':ref(out),'checked_ref_count':len(checked),'additional_evidence_count':len(d['additional_evidence_refs']),'cloud_calls_performed':False}))
