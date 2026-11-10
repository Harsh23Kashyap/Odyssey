import datetime,hashlib,json,os,platform,shutil,subprocess,tempfile
from pathlib import Path
q=Path(__file__).resolve().parent
cap=q.parents[1]
manifest=json.loads((q/'manifest.json').read_text())
for row in manifest['files']:
 p=cap/row['path'];b=p.read_bytes()
 assert len(b)==row['bytes'] and hashlib.sha256(b).hexdigest()==row['sha256'],row['path']
result={'schema':'worker16-fixedheap-component-result-v1','started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'os':platform.system(),'arch':platform.machine(),'scope':'Standalone exact allocator library plus probe-only16MiB capacity; not actual worker ELF or Linux helper enforcement.','reserve_access':False,'production_changes':False}
with tempfile.TemporaryDirectory(prefix='edinburgh-worker16-component-') as temp:
 root=Path(temp);(root/'src/bin').mkdir(parents=True)
 shutil.copyfile(cap/'crates/telemetry-fixed-heap/Cargo.toml',root/'Cargo.toml')
 shutil.copyfile(cap/'crates/telemetry-fixed-heap/src/lib.rs',root/'src/lib.rs')
 shutil.copyfile(q/'heap_qualify_worker16.rs',root/'src/bin/heap_qualify.rs')
 env=os.environ.copy();env['CARGO_TARGET_DIR']=str(root/'target');env['CARGO_NET_OFFLINE']='true'
 version=subprocess.run(['rustc','--version','--verbose'],capture_output=True,text=True,check=True)
 result['rustc']=version.stdout
 cmd=['cargo','build','--offline','--manifest-path',str(root/'Cargo.toml'),'--bin','heap_qualify','-j','2']
 build=subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=120)
 (q/'build.stdout.log').write_text(build.stdout);(q/'build.stderr.log').write_text(build.stderr)
 result['build_exit_code']=build.returncode
 if build.returncode==0:
  binary=root/'target/debug/heap_qualify';result['component_elf_or_macho_sha256']=hashlib.sha256(binary.read_bytes()).hexdigest()
  run=subprocess.run([str(binary),'--run'],env=env,capture_output=True,text=True,timeout=30)
  (q/'run.stdout.log').write_text(run.stdout);(q/'run.stderr.log').write_text(run.stderr)
  result['run_exit_code']=run.returncode
  if run.returncode==0:
   report=json.loads(run.stdout);assert report['result']=='pass' and report['cap_bytes']==16777216 and report['denied_allocations']>0 and report['charged_live_final_bytes']==0 and report['charged_peak_bytes']<=16777216 and report['charged_saturation_permille']>=900 and report['exhaustion_returned_null'] is True
   result['report']=report;result['status']='COMPONENT_PASS_NOT_FULL_NATIVE_ADMISSION'
  else:result['status']='COMPONENT_RUN_FAILED'
 else:result['status']='COMPONENT_BUILD_FAILED'
result['temporary_build_directory_removed']=True
result['finished_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat()
with (q/'local-result-v1.json').open('x') as f:json.dump(result,f,indent=2);f.write('\n')
print(json.dumps(result,indent=2))
raise SystemExit(0 if result['status']=='COMPONENT_PASS_NOT_FULL_NATIVE_ADMISSION' else 1)
