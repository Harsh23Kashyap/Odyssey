import json,os,shutil,subprocess,sys,tempfile
from pathlib import Path
CAP=Path(__file__).resolve().parents[1]
V7=CAP/'Q/runtime99-cohort-observer-transition-v1/source-contract-candidate-v7/staged/tests'
V6=CAP/'Q/runtime99-cohort-observer-transition-v1/source-contract-candidate-v6/staged'
with tempfile.TemporaryDirectory(prefix='v7-test-fixtures-') as td:
 root=Path(td)
 for d in ('python','tests','config'):
  shutil.copytree(CAP/d,root/d,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
 for p in ('python/campaign.py',): shutil.copyfile(V6/p,root/p)
 for p in V7.glob('*.py'): shutil.copyfile(p,root/'tests'/p.name)
 (root/'Q').symlink_to(CAP/'Q',target_is_directory=True)
 (root/'evidence/source').mkdir(parents=True)
 (root/'evidence/build').mkdir(parents=True)
 shutil.copyfile(CAP/'evidence/source/freeze.json',root/'evidence/source/freeze.json')
 shutil.copyfile(CAP/'evidence/build/manifest.json',root/'evidence/build/manifest.json')
 (root/'evidence/qualification').mkdir(parents=True,exist_ok=True)
 names=[
 'test_auxiliary_schema.CurrentT01WitnessIntegrationTests.test_actual_root_audited_current_t01_and_legacy_257_paths_both_validate',
 'test_auxiliary_schema.CurrentT01WitnessIntegrationTests.test_current_t01_requires_exact_root_raw_audit_not_only_pre_run_approval',
 'test_auxiliary_schema.CurrentT01WitnessIntegrationTests.test_current_t01_worker_identity_must_match_role_worker',
 'test_campaign.CampaignTests.test_close_snapshots_canonical_parent_journal_inside_variant_archive',
 'test_runtime99_controller_bridge.Runtime99BridgeTests.test_source_gate_preflight_checks_exact_staged_patch_map_and_stays_pending',
 ]
 env={**os.environ,'PYTHONPATH':str(root/'python')+os.pathsep+str(root/'tests'),'EDINBURGH_TEST_SOURCE_ROOT':str(CAP)}
 proc=subprocess.run(['/Users/harshkashyap/.cache/edinburgh-granular-v3/controller-runtime-v1/bin/python','-B','-m','unittest',*names,'-v'],cwd=root,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
 print(proc.stdout,end=''); print('V7_FOCUSED_EXIT='+str(proc.returncode)); sys.exit(proc.returncode)
