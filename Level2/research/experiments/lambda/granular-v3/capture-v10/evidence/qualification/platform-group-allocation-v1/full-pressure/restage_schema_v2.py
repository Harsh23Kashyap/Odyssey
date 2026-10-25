from pathlib import Path
import json,hashlib,shutil,tempfile,subprocess,sys
H=Path(__file__).resolve().parent;old=H/'candidate-run001';new=H/'candidate-run002'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
m=json.loads((old/'candidate-manifest.json').read_text());assert sha(old/'candidate-manifest.json')=='18a554640612c4a5f16773de4b58d811d2f5ae3a8ed384a387ce7406b49ee7b9';assert not new.exists()
for row in m['files']:
 p=old/row['path'];assert p.is_file() and not p.is_symlink() and p.stat().st_size==row['bytes'] and sha(p)==row['sha256']
shutil.copytree(old,new)
fixed={}
for name,digest in m['probe_binaries'].items():
 p=new/'binaries'/name;assert p.is_file() and sha(p)==digest
 fixed[name]={'sha256':digest,'bytes':p.stat().st_size}
m['probe_binaries']=fixed;m['candidate_id']='current-platform-group-full-pressure-v2';m['schema_correction']={'previous_candidate_sha256':sha(old/'candidate-manifest.json'),'change':'Convert probe_binaries hash-string values to the byte/hash records required by the unchanged guest preflight. Binary/source/limit bytes are unchanged.'}
(new/'candidate-manifest.json').write_text(json.dumps(m,indent=2,sort_keys=True)+'\n')
# Execute the exact guest's bounded input check on a throwaway copy before VM launch.
script=(new/'supplemental/guest_full_truststore_v1.sh').read_text();marker='python3 - "$WORK/candidate" <<\'PY\'\n';body=script.split(marker,1)[1].split('\nPY\n',1)[0]
with tempfile.TemporaryDirectory(prefix='pressure-input-preflight-') as temp:
 clone=Path(temp)/'candidate';shutil.copytree(new,clone)
 subprocess.run([sys.executable,'-c',body,str(clone)],check=True)
print(json.dumps({'candidate_sha256':sha(new/'candidate-manifest.json'),'candidate_bytes':(new/'candidate-manifest.json').stat().st_size,'exact_guest_input_preflight':'PASS','runtime_executed':False}))
