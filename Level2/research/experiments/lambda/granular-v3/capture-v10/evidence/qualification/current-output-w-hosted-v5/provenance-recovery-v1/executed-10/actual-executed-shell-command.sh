cat >/tmp/prepare_W_v5.py <<'PY'
from pathlib import Path
import sys,json,hashlib,ast
C=Path('Level2/research/experiments/lambda/granular-v3/capture-v10').resolve();sys.path.insert(0,str(C/'python'));import actions
old=C/'evidence/qualification/current-output-w-hosted-v4';new=C/'evidence/qualification/current-output-w-hosted-v5'
def enc(x):return(json.dumps(x,indent=2,sort_keys=True)+'\n').encode()
def ref(p):return {'path':str(p.relative_to(C)),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
def f(r):
 new.mkdir(exist_ok=False);(new/'fixture-json').mkdir();c=json.loads((old/'inputs-v4.json').read_bytes());oldsource=C/'evidence/qualification/output-only-deployment-v2/source-candidates/output-digest-windowed-r1/testdata/output-fixture';recovery=[]
 for name in ('W1000.json','W10000.json','W100000.json'):
  p=oldsource/name;dest=new/'fixture-json'/name;dest.write_bytes(p.read_bytes());row=ref(dest);c['source_additions']['testdata/output-fixture/'+name]=row;recovery.append({'original':ref(p),'packaged':row,'source_path':'testdata/output-fixture/'+name,'mode':420})
 desc={'schema':'complete-W-reference-fixture-source-repair-v1','status':'SOURCE_REPAIR_NOT_QUALIFICATION','parent_overlay_descriptor_ref':c['full_W_overlay_descriptor_ref'],'unchanged_native_override_shas':c['approved_native_override_shas'],'added_original_fixture_reference_files':recovery,'expected_source_members':24464,'main_source_mutated':False,'failure_artifact':{'id':13523712606,'bytes':5350070,'sha256':'7a038c1cdce0c676f6c1a508f637e50bd3689c05067bbc0b060cebe1a220c615'},'diagnostic_ref':ref(old/'run-42251752090-failure/diagnostic-v1.json')};(new/'source-repair-descriptor-v1.json').write_bytes(enc(desc));c['source_repair_descriptor_ref']=ref(new/'source-repair-descriptor-v1.json');c['expected_source_members']=24464
 s=(old/'hosted_w_driver_v4.py').read_text();s=s.replace("'config/w-output-event-catalog-v1.json'},'EXACT_COMPLETE_W_ADDITIONS'","'config/w-output-event-catalog-v1.json','testdata/output-fixture/W1000.json','testdata/output-fixture/W10000.json','testdata/output-fixture/W100000.json'},'EXACT_COMPLETE_W_ADDITIONS'")
 s=s.replace("'W_added_source_rows':3","'W_added_source_rows':6").replace('CURRENT_OUTPUT_W_V4_BUILD','CURRENT_OUTPUT_W_V5_BUILD').replace('edinburgh-granular-v3-output-w-native-v4.yml','edinburgh-granular-v3-output-w-native-v5.yml')
 helper='''def include_byte_targets(source_path,text):
 import posixpath
 for value in re.findall(r'include_bytes!\\s*\\(\\s*"([^"\\n]+)"\\s*\\)',text):
  target=posixpath.normpath(posixpath.join(str(Path(source_path).parent),value));need(not target.startswith('../')and not target.startswith('/'),'UNSAFE_COMPILE_TIME_INCLUDE');yield target

def verify_overlay_include_closure(root,c):
 base=json.loads(pin(root,c['base_manifest_ref']).read_bytes());paths={row['path']for row in base['members']}|set(c['source_additions'])|{row['path']for row in c['fixture_source_refs']}|{obj['fixture_local_path']for name,obj in c['objects'].items()if name.startswith('fixture_')};checked=[]
 for rel,row in c['source_overrides'].items():
  if rel.endswith('.rs'):
   for target in include_byte_targets(rel,pin(root,row).read_text()):need(target in paths,'MISSING_COMPILE_TIME_INPUT:'+target);checked.append({'source':rel,'target':target})
 return checked

def verify_materialized_include_closure(src):
 checked=[]
 for directory in ('src','crates'):
  for source in (src/directory).rglob('*.rs'):
   for target in include_byte_targets(str(source.relative_to(src)),source.read_text()):need((src/target).is_file()and not(src/target).is_symlink(),'MISSING_MATERIALIZED_COMPILE_TIME_INPUT:'+target);checked.append({'source':str(source.relative_to(src)),'target':target})
 return checked

'''
 s=s.replace('def materialize(root,stage,c):',helper+'def materialize(root,stage,c):');s=s.replace(' manifest=source_manifest(src);output('," verify_materialized_include_closure(src)\n manifest=source_manifest(src);need(len(manifest['files'])==c['expected_source_members'],'FULL_SOURCE_MEMBER_COUNT');output(")
 s=s.replace(" allrefs({k:v for k,v in c.items()if k!='fixture_source_refs'});need("," allrefs({k:v for k,v in c.items()if k!='fixture_source_refs'});verify_overlay_include_closure(root,c);need(")
 # Existing command1 is bootstrap, command2 is worker, command3 is lib tests. Reorder only.
 s=s.replace("},driver.build_commands(src,out,tool['tools'])[0],{'name':'focused-release-rust-tests'","},{'name':'focused-release-rust-tests'")
 s=s.replace("'auxiliary::tests::','-j','2']}]","'auxiliary::tests::','-j','2']},driver.build_commands(src,out,tool['tools'])[0]]")
 s=s.replace("worker_sha=digest(worker);workerzip=results/'worker.zip'","worker_sha=digest(worker);shutil.copyfile(worker,results/'compiled-bootstrap');os.chmod(results/'compiled-bootstrap',0o755);output(results/'compiled-bootstrap-receipt.json',{'status':'NATIVE_TESTS_PASSED_ELF_BUILT_PACKAGING_PENDING_NOT_QUALIFIED','worker_elf':elf,'worker_sha256':worker_sha,'source_manifest_sha256':initial_source_sha,'native_tests_precede_worker_build':True,'qualification_issued':False});workerzip=results/'worker.zip'")
 s=s.replace("size=96m','--tmpfs','/var/tmp","size=2g','--tmpfs','/var/tmp")
 ast.parse(s);(new/'hosted_w_driver_v5.py').write_text(s);(new/'inputs-v5.json').write_bytes(enc(c))
 wf=(C.parents[5]/'.github/workflows/edinburgh-granular-v3-output-w-native-v4.yml') if False else Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/.github/workflows/edinburgh-granular-v3-output-w-native-v4.yml')
 w=wf.read_text().replace('current-output-w-hosted-v4/hosted_w_driver_v4.py','current-output-w-hosted-v5/hosted_w_driver_v5.py').replace('current-output-w-hosted-v4/inputs-v4.json','current-output-w-hosted-v5/inputs-v5.json').replace('current-output-w-hosted-v4/root-execution-review-v5.json','current-output-w-hosted-v5/root-execution-review-v1.json').replace('OUTPUT_W_V4_REVIEW_SHA256','OUTPUT_W_V5_REVIEW_SHA256').replace('edinburgh-granular-v3-output-w-native-v4.yml','edinburgh-granular-v3-output-w-native-v5.yml')
 # Existing v4 directory remains necessary for exact immutable source bodies; add v5 alongside it.
 needle='            /Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/current-output-w-hosted-v4/'
 w=w.replace(needle, '            /Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/current-output-w-hosted-v5/\n'+needle)
 (new/'workflow-candidate-v1.yml').write_text(w)
 return {'driver':ref(new/'hosted_w_driver_v5.py'),'contract':ref(new/'inputs-v5.json'),'descriptor':ref(new/'source-repair-descriptor-v1.json'),'production_Rust_unchanged':True,'expected_source_members':24464}
print(actions.run_action(C,'prepare-W-v5-three-reference-fixture-source-repair',['prepare-W-v5'],f,inputs=[],why='Preserve failed v4; exact original JSON bytes, compile-time closure guards, tests before paid worker build, retain compiled ELF before packaging. No launch.'))
PY
python3 -B /tmp/prepare_W_v5.py