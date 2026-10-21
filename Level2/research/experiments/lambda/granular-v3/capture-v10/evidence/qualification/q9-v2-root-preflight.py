"""Root preflight of the exact prepared Q9 guest; never starts a VM."""
import hashlib
import argparse
import importlib.util
import json
from pathlib import Path
import sys

ROOT = Path.cwd()
p=argparse.ArgumentParser()
p.add_argument('--fixture',type=Path,required=True)
p.add_argument('--bundle',type=Path,required=True)
p.add_argument('--work',type=Path,required=True)
p.add_argument('--fixture-manifest-sha256',required=True)
p.add_argument('--bundle-manifest-sha256',required=True)
p.add_argument('--attempt-id',required=True)
args=p.parse_args()
F=args.fixture.resolve(strict=True)
B=args.bundle.resolve(strict=True)
W=args.work.resolve(strict=True)
sys.path.insert(0, str(ROOT / 'python'))
from archive import verify_sources

def sha(p):
    h = hashlib.sha256()
    with p.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()

spec = importlib.util.spec_from_file_location('prepared_guest', F / 'prepare_second_boot.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
module.verify_manifest(F, 'preparation-manifest.json', args.fixture_manifest_sha256)
module.verify_manifest(B, 'selected-files.sha256.json', args.bundle_manifest_sha256)
verify_sources(ROOT)
plan = json.loads((F / 'fixture-plan.json').read_text())
build = json.loads((ROOT / 'evidence/build/manifest.json').read_text())
assert sha(ROOT / 'evidence/build/manifest.json') == 'aa591fec9af9082f813bf0d35f499d15d5a060e872332d36c1ee28cc3fc8cdf3'
assert sha(ROOT / 'evidence/source/freeze.json') == plan['source_freeze_sha256'] == build['source_freeze_sha256']
assert build['source_freeze_sha256']=='1f9c308dd76e21cac6206e57ce91d3a978158faa35f459c6c9ea84c127a7948f'
request = plan['request']
assert request['attempt_id']==args.attempt_id
assert args.attempt_id!='fixture-full-bootstrap-sf1-suite-v1-Q9-001'
assert request['mode'] == 'capture_only' and request['trace_enabled'] is True
assert request['spec'] == {'query':'Q9','scale_factor':1,'memory_mb':10240,'target_partitions':2}
reference = json.loads((F / 'input/Q9-SF1.json').read_text())
requested = {row['table']:row['sha256'] for row in request['inputs']}
oracle = {row['table']:row['sha256'] for row in reference['inputs']}
assert set(requested) == {'part','supplier','lineitem','partsupp','orders','nation'}
assert all(oracle.get(table) == digest for table,digest in requested.items())
assert len(reference['rows']) == 175
assert reference['sql_sha256'] == sha(ROOT / 'config/sql/Q9.sql')
assert sha(F / 'input/Q9-SF1.json') == request['expected_identities']['reference']
for member,key in [('bootstrap','bootstrap_sha256'),('telemetry-extension','extension_sha256'),('telemetry-limit-launcher','launcher_sha256')]:
    assert sha(F / 'input' / member) == sha(B / 'binaries' / member) == build[key]
assert plan['worker_fixed_heap_bytes'] == 16*1024**2
assert plan['helper_address_space_limit_bytes'] == 40*1024**2
assert plan['producer_wait_ms'] == 100
receipt = json.loads((W / 'preparation-receipt.json').read_text())
for key in ['qemu_wrapper','guarded_launch_command','host_guard','seed_iso','overlay']:
    row=receipt[key]
    assert sha(Path(row['path'])) == row['sha256']
guest=(W / 'tools/guest_second_run.sh').read_bytes()
assert guest == (F / 'guest_second_run.sh').read_bytes()
assert b'--plan /fixture/fixture-plan.json --input-dir /input --output /output' in guest
assert b'docker load' not in guest and b'docker image inspect' in guest
assert b'--network=none' in guest and b'--memory=2g' in guest
wrapper=(W / 'run-fresh-no-nic.sh').read_text()
assert '-nic none' in wrapper and '-smp 2 -m 2G' in wrapper
assert '--max-seconds 900' in (W / 'launch-through-guard.sh').read_text()
assert not receipt['qemu_started'] and not receipt['docker_started']
print(json.dumps({'status':'ROOT_PREFLIGHT_PASS','fixture':str(F),'work':str(W),'source_freeze_sha256':build['source_freeze_sha256'],'build_manifest_sha256':sha(ROOT/'evidence/build/manifest.json'),'vm_launched':False,'scope':'LOCAL_FUNCTIONAL_QUALIFICATION_ONLY'},sort_keys=True))
