"""Create one dedicated controller environment with the existing pinned packages."""
import hashlib
import json
import os
import subprocess
from pathlib import Path

root = Path.cwd()
out = root/'Q/controller-runtime-v1'
out.mkdir(exist_ok=False)
runtime = Path('/Users/harshkashyap/.cache/edinburgh-granular-v3/controller-runtime-v1')
assert not runtime.exists()
commands = [
    ['/opt/homebrew/bin/uv','venv','--system-site-packages','--python','/opt/homebrew/opt/python@3.14/bin/python3.14',str(runtime)],
    ['/opt/homebrew/bin/uv','pip','install','--offline','--no-deps','--python',str(runtime/'bin/python'),'awscrt==0.36.0'],
]
with (out/'STARTED.json').open('x') as f:
    json.dump({'status':'STARTED','commands':commands,'network_allowed':False,'query_invoked':False},f,indent=2)
    f.flush();os.fsync(f.fileno())
for index,command in enumerate(commands):
    result = subprocess.run(command,capture_output=True,text=True)
    (out/f'{index}-stdout.txt').write_text(result.stdout)
    (out/f'{index}-stderr.txt').write_text(result.stderr)
    if result.returncode:
        raise RuntimeError('RUNTIME_PREPARATION_FAILED_STEP_'+str(index))
probe = '''import sys,json,hashlib,pathlib,boto3,botocore,numpy,awscrt,_awscrt
assert sys.version_info[:3] == (3,14,7)
assert boto3.__version__ == botocore.__version__ == '1.43.103'
assert numpy.__version__ == '2.4.4' and awscrt.__version__ == '0.36.0'
sdk=pathlib.Path('/Users/harshkashyap/.cache/uv/archive-v0/ZQIPjiTqEbxmpGHs/lib/python3.14/site-packages')
crt=pathlib.Path(_awscrt.__file__)
original=sdk/crt.name
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert original.is_file() and digest(crt)==digest(original)
sys.path.insert(0,str(pathlib.Path.cwd()/'python'))
import model_production_adapter.cli,campaign
print(json.dumps({'status':'PINNED_COMPLETE_CONTROLLER_IMPORTS_VERIFIED','python':sys.executable,'version':sys.version.split()[0],
'packages':{m.__name__:{'version':m.__version__,'path':m.__file__} for m in (boto3,botocore,numpy,awscrt)},
'crt_binary':{'path':str(crt),'bytes':crt.stat().st_size,'sha256':digest(crt),'matches_existing_sdk_binary':True},
'query_invoked':False,'network_used':False},sort_keys=True))'''
result = subprocess.run([str(runtime/'bin/python'),'-B','-c',probe],capture_output=True,text=True)
(out/'probe-stderr.txt').write_text(result.stderr)
if result.returncode:
    raise RuntimeError('RUNTIME_IMPORT_PROBE_FAILED')
doc = json.loads(result.stdout)
with (out/'result-v1.json').open('x') as f:
    json.dump(doc,f,sort_keys=True,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
print(json.dumps(doc,sort_keys=True))
