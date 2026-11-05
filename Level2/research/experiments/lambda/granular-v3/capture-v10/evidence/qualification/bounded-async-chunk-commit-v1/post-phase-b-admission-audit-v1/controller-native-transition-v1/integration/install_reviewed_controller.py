"""Install exactly the authority-bound campaign patch and single pinned gate module."""
import hashlib, importlib.util, json, os, sys, tempfile
from pathlib import Path

ROOT = Path.cwd()
BASE = Path(__file__).resolve().parent.parent
AUTHORITY_SHA = 'b10cbb863a52be6191048f1ea09a5ff2bd9b074d17fe7c74cbf9ea8a05c1f291'

def digest(data): return hashlib.sha256(data).hexdigest()

def main():
    authority_raw = (BASE/'parent-native-authority.json').read_bytes()
    if digest(authority_raw) != AUTHORITY_SHA: raise ValueError('AUTHORITY_DRIFT')
    authority = json.loads(authority_raw)
    if authority['status'] != 'ROOT_APPROVED_NATIVE_V3_CONTROLLER_AUTHORITY': raise ValueError('AUTHORITY_NOT_APPROVED')
    old = ROOT/'python/campaign.py'; new = ROOT/'python/current_native_qualification_transition.py'
    before = old.read_bytes(); after = (BASE/'campaign.py.candidate').read_bytes()
    if [len(before),digest(before)] != authority['campaign_patch']['before']: raise ValueError('PARENT_CAMPAIGN_DRIFT')
    if [len(after),digest(after)] != authority['campaign_patch']['after']: raise ValueError('PATCH_DRIFT')
    if new.exists() or new.is_symlink(): raise ValueError('NEW_GATE_ALREADY_EXISTS_RECONCILE')
    source = (BASE/'current_native_qualification_transition.py').read_bytes()
    spec = importlib.util.spec_from_file_location('candidate_gate',BASE/'current_native_qualification_transition.py')
    gate = importlib.util.module_from_spec(spec); spec.loader.exec_module(gate)
    if gate.normalized_gate_sha256(source) != authority['normalized_gate_sha256'] or source.count(b'AUTHORITY_SHA256=None\n') != 1:
        raise ValueError('NORMALIZED_GATE_DRIFT')
    pinned = source.replace(b'AUTHORITY_SHA256=None\n',b'AUTHORITY_SHA256="'+AUTHORITY_SHA.encode()+b'"\n',1)
    if gate.normalized_gate_sha256(pinned) != authority['normalized_gate_sha256']: raise ValueError('PIN_INSERTION_DRIFT')
    sys.path.insert(0,str(ROOT/'python'))
    from actions import atomic_create
    atomic_create(ROOT/'evidence/source/objects'/digest(before),before)
    atomic_create(new,pinned)
    fd, name = tempfile.mkstemp(prefix='.campaign-native-transition-',dir=old.parent)
    try:
        with os.fdopen(fd,'wb') as output:
            output.write(after); output.flush(); os.fsync(output.fileno())
        os.chmod(name,old.stat().st_mode & 0o777)
        os.replace(name,old)
    finally:
        if os.path.exists(name): os.unlink(name)
    print(json.dumps({'status':'TWO_REVIEWED_CONTROLLER_FILES_INSTALLED_NOT_FROZEN',
        'campaign_sha256':digest(after),'gate_sha256':digest(pinned),'authority_sha256':AUTHORITY_SHA,
        'deployment_authorized':False,'campaign_admission':False}))

if __name__ == '__main__': main()
