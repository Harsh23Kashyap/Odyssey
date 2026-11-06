cat > /tmp/prepare_complete_w_qual.py <<'PY'
from pathlib import Path
import sys,json,hashlib,ast
CAP=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10');sys.path.insert(0,str(CAP/'python'));import actions
Q=CAP/'evidence/qualification/current-output-w-complete-qualification-v1';T=CAP/'evidence/qualification/current-output-t-successor-preparer-v1'
def work(receipt):
 binder='''"""Bind actual successful complete-W build metadata; no approval or execution."""
import argparse,hashlib,importlib.util,json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
def enc(x):return(json.dumps(x,indent=2,sort_keys=True,allow_nan=False)+'\\n').encode()
def main(root,metadata,destination):
 root=root.resolve();template=json.loads((HERE/'qualification-inputs-UNBOUND-v1.json').read_bytes());row=template['full_W_binding_module_ref'];p=root/row['path'];assert p.stat().st_size==row['bytes']and hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256'],'BINDING_MODULE_DRIFT';s=importlib.util.spec_from_file_location('actual_full_W_inspector',p);m=importlib.util.module_from_spec(s);sys.modules[s.name]=m;s.loader.exec_module(m)
 observed=m.bind(root,metadata,m.HERE/'bindings'/'_read_only_qualification_inspection',validation_only=True);assert observed['all_provenance_checks_executed']is True;docs=observed['docs'];a,run,b,h,t=[docs[k]for k in ('artifact','run','build','handoff','terminal')];c=template;c.update(status='ACTUAL_SUCCESSFUL_FULL_W_BUILD_BOUND',artifact={'id':a['id'],'name':a['name'],'bytes':a['size_in_bytes'],'sha256':a['digest'].removeprefix('sha256:')},actual_W_build={'source_manifest_sha256':observed['source_manifest_sha256'],'worker_sha256':b['worker_sha256'],'worker_bytes':b['worker_elf']['bytes'],'worker_zip_sha256':b['worker_zip_sha256']},original_build_job_id=observed['native_job']['id'],original_parent_run_status=run['status'],original_parent_run_conclusion=run.get('conclusion'),handoff_bytes=h['archive_bytes'],handoff_sha256=h['archive_sha256'],handoff_manifest_sha256=h['manifest_sha256'],handoff_receipt_sha256=observed['metadata_refs']['handoff']['sha256'],build_manifest_sha256=observed['metadata_refs']['build']['sha256'],build_terminal_sha256=observed['metadata_refs']['terminal']['sha256'],actual_metadata_refs=observed['metadata_refs'],retirement_observation=observed['retirement']);c['original_parent']['run_attempt']=str(run['run_attempt']);c['archive_s3_key']='campaigns/lambda-granular-v3-capture-r10/qualification/current-complete-W-build-results/run-42251752090/artifact-'+str(a['id'])+'.zip';assert not destination.exists()and destination.resolve().is_relative_to(HERE),'FRESH_LOCAL_BINDING_ONLY';destination.mkdir();(destination/'qualification-inputs-v1.json').write_bytes(enc(c));draft={'schema':'current-complete-W-qualification-only-root-review-v1','status':'DRAFT_NOT_APPROVED','contract_sha256':hashlib.sha256(enc(c)).hexdigest(),'driver_sha256':hashlib.sha256((HERE/'qualify_complete_W_v1.py').read_bytes()).hexdigest(),'native_rebuild_authorized':False,'aws_invocations':0,'preservation_S3_calls_separate':True,'hosting_tmpfs_limit_bytes':2*1024**3,'hosting_RAM_and_swap_limit_bytes':2*1024**3,'qualification_scope':'LOCAL_FUNCTIONAL_ONLY_NOT_LAMBDA_MEMORY_OR_PERFORMANCE','files':[],'workflow_sha256':None,'reviewed_by':None,'reviewed_utc':None};(destination/'root-qualification-review-DRAFT.json').write_bytes(enc(draft));return c
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--metadata',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();main(a.root,a.metadata,a.output)
'''
 ast.parse(binder);(Q/'bind_actual_complete_W_v1.py').write_text(binder)
 old=CAP/'evidence/qualification/current-output-w-qualification-reuse-v1/qualification-reuse-candidate-v2.yml';w=old.read_text();w=w.replace('Existing native W build qualification only','Complete W native build qualification only, bounded 2 GiB hosting storage').replace('edinburgh-granular-v3-output-w-qualification-reuse.yml','edinburgh-granular-v3-output-w-complete-qualification.yml').replace('isolated-current-W-qualification-reuse','isolated-current-complete-W-qualification').replace('CURRENT_W_REUSE_START_MONOTONIC','CURRENT_COMPLETE_W_QUAL_START_MONOTONIC').replace('CURRENT_W_REUSE_REVIEW_SHA256','CURRENT_COMPLETE_W_QUAL_REVIEW_SHA256').replace('CURRENT_W_BUILD_ARCHIVE_','CURRENT_COMPLETE_W_ARCHIVE_').replace('current-output-w-qualification-reuse-v1','current-output-w-complete-qualification-v1').replace('qualify_existing_W_v2.py','qualify_complete_W_v1.py').replace('reuse-inputs-v2.json','bound/qualification-inputs-v1.json').replace('root-reuse-review-v2.json','root-qualification-review-v1.json').replace('current-W-qualification-reuse','current-complete-W-qualification')
 start=w.index('            /Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/current-output-w-hosted-v1/inputs-v1.json');end=w.index('      - name: Require separate',start)
 # Explicit finite control directories, never native source or private credentials.
 paths=['current-output-w-hosted-v4/','current-output-w-hosted-v1/fixture-source-inputs.json','current-output-w-rebuild-v1/','current-output-t-successor-preparer-v1/','bounded-async-chunk-commit-v1/hosted-native-build-v1/workflow-v1/source-closure-v2/','bounded-async-chunk-commit-v1/toolchain-hosted-archive-audit-v1/hosted_audit.py','bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-bootstrap-qualification-v1/stage_runtime_inputs.py','bounded-async-chunk-commit-v1/phase-b-runtime-overlay-v1/overlay-files.original.json']
 w=w[:start]+''.join('            /Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/'+p+'\n'for p in paths)+w[end:];(Q/'qualification-only-candidate-v1.yml').write_text(w)
 # Extend synthetic fixtures with an independently pinned retirement document.
 test=T/'test_full_W_T_binding_v2.py';raw=test.read_text();(T/'history/test-before-retirement-fixtures.py').parent.mkdir(exist_ok=True);(T/'history/test-before-retirement-fixtures.py').write_text(raw)
 raw=raw.replace("  b=docs['build-manifest.json'];", "  retirement=json.loads((ROOT/m.RETIREMENT_REF['path']).read_bytes());retirement['retired_review_sha256']=review;retirement['actual_run_state_before']['headSha']=head;retirement['actual_run_state_before']['jobs']=[{'name':'build','status':'in_progress','databaseId':2,'steps':[{'number':8,'status':'in_progress'}]}];rp=case/'synthetic-retirement.json';rp.write_bytes(m.enc(retirement));self.retirement=m.reference(ROOT,rp)\n  b=docs['build-manifest.json'];")
 raw=raw.replace("patch.object(m,'W_REVIEW',review)","patch.object(m,'W_REVIEW',review),patch.object(m,'RETIREMENT_REF',self.retirement)")
 extra='''
 def test_retired_parent_failure_preserved_and_executed_qualifier_or_failed_build_refused(self):
  for variant in ('retired','executed','build_failed'):
   with tempfile.TemporaryDirectory(prefix='_synthetic-retirement-',dir=HERE)as td:
    case=Path(td).resolve();data,run,head,review=self.fixture(case);r=json.loads((data/'run.json').read_bytes());r.update(status='completed',conclusion='failure');jobs=json.loads((data/'jobs.json').read_bytes());jobs['jobs'].append({'id':3,'name':'qualify','status':'completed','conclusion':'failure','steps':[{'name':'Require exact root-reviewed finite local recipe','conclusion':'failure'},{'name':'Qualify actual new W ELF with exact current helper and launcher','status':'completed','conclusion':'skipped'}]})
    if variant=='executed':jobs['jobs'][1]['steps'][1]['conclusion']='failure'
    if variant=='build_failed':jobs['jobs'][0]['conclusion']='failure'
    with patch.object(m,'W_RUN',run),patch.object(m,'W_HEAD',head),patch.object(m,'W_REVIEW',review),patch.object(m,'RETIREMENT_REF',self.retirement):
     if variant=='retired':
      observed=m.require_retired_parent(ROOT,r,jobs);self.assertEqual(observed['parent_conclusion_observed'],'failure');self.assertFalse(observed['combined_success_synthesized'])
     else:
      with self.assertRaises(ValueError):m.require_retired_parent(ROOT,r,jobs)
'''
 raw=raw.replace("if __name__=='__main__':",extra+"\nif __name__=='__main__':");ast.parse(raw);test.write_text(raw)
 return {'created':['bind_actual_complete_W_v1.py','qualification-only-candidate-v1.yml'],'qualification_executed':False,'native_rebuilt':False}
print(actions.run_action(CAP,'prepare-complete-W-2GiB-qualification-binder-workflow-and-retirement-regressions',['python','prepare_complete_w_qual.py'],work,inputs=[],why='Separate bounded qualification-only successor; preserve actual retired parent failure, no Rust rebuild or launch.'))
PY
python3 -B /tmp/prepare_complete_w_qual.py