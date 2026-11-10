"""Run both modified test modules in a disposable root with all seven candidates."""
import pathlib,tempfile,shutil,json,subprocess,sys,datetime,hashlib,os
Q=pathlib.Path(__file__).resolve().parent;CAP=Q.parents[1]
with (Q/'baseline-historical-closure-test-STARTED.json').open('x') as f:json.dump({'schema_version':1,'started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'Complete test_campaign and test_auxiliary_schema modules in disposable CAP; no installed source edits'},f)
with tempfile.TemporaryDirectory(prefix='edinburgh-v12-combined-') as t:
 root=pathlib.Path(t)
 for name in ('python','config','src'):
  shutil.copytree(CAP/name,root/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
 (root/'tests').mkdir()
 for row in json.loads((Q/'result.json').read_text())['source_patch']:
  target=root/row['path'];target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(CAP/row['candidate']['path'],target)
 shutil.copyfile(CAP/'python/auxiliary_roles.py',root/'python/auxiliary_roles.py')
 fixture='Q/qualified-runtime99-controller-build-candidate-20261110-v3'
 shutil.copytree(CAP/fixture,root/fixture,ignore=shutil.ignore_patterns('__pycache__','preimages','staged'))
 (root/'tools').symlink_to(CAP/'tools',target_is_directory=True)
 reference=root/'evidence/references/Q3-SF2.json'
 reference.parent.mkdir(parents=True,exist_ok=True)
 shutil.copyfile(CAP/'evidence/references/Q3-SF2.json',reference)
 manifest=CAP/'evidence/build/manifest.json'
 build_doc=json.loads(manifest.read_text())
 (root/'evidence/build').mkdir(parents=True,exist_ok=True)
 shutil.copyfile(manifest,root/'evidence/build/manifest.json')
 worker_rel=pathlib.Path(build_doc['worker_package_path'])
 assert not worker_rel.is_absolute() and '..' not in worker_rel.parts
 worker=root/worker_rel;worker.parent.mkdir(parents=True,exist_ok=True)
 shutil.copyfile(CAP/worker_rel,worker)
 env=dict(os.environ,EDINBURGH_TEST_SOURCE_ROOT=str(CAP))
 run=subprocess.run([sys.executable,'-m','unittest','discover','-s','tests','-p','test_auxiliary_schema.py','-k','test_actual_root_audited_current_t01_and_legacy_257_paths_both_validate','-v'],cwd=root,text=True,capture_output=True,env=env)
 with (Q/'baseline-historical-closure-test.stdout.log').open('x') as f:f.write(run.stdout)
 with (Q/'baseline-historical-closure-test.stderr.log').open('x') as f:f.write(run.stderr)
 result={'schema_version':1,'campaign_id':'lambda-granular-v3-capture-r10','exit_code':run.returncode,'status':'PASS' if run.returncode==0 else 'FAILED','finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'One existing historical closure test against baseline auxiliary_roles, disposable root','stderr_sha256':hashlib.sha256(run.stderr.encode()).hexdigest(),'stdout_sha256':hashlib.sha256(run.stdout.encode()).hexdigest()}
 with (Q/'baseline-historical-closure-test-result.json').open('x') as f:json.dump(result,f,indent=2)
 print(json.dumps(result));print(run.stderr[-1800:])
 sys.exit(run.returncode)
