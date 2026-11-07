"""Root decision and explicit execution for the fixed six-file cache inventory."""
import argparse
import hashlib
import json
import os
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument('--tool-sha256',required=True)
parser.add_argument('--mode',choices=['issue-review','preflight','execute'],required=True)
args = parser.parse_args()
root = Path.cwd()
base = 'Q/readiness-input-cache-release-v1'
tool_path = base+'/release_input_cache_v1.py'
raw = (root/tool_path).read_bytes()
assert hashlib.sha256(raw).hexdigest() == args.tool_sha256
mod = types.ModuleType('root_reviewed_six_cache_release')
mod.__file__ = str(root/tool_path)
exec(compile(raw,mod.__file__,'exec'),mod.__dict__)
def ref(path):
    body = (root/path).read_bytes()
    return {'path':path,'bytes':len(body),'sha256':hashlib.sha256(body).hexdigest()}

review_path = base+'/root-release-review-v1.json'
if args.mode == 'issue-review':
    inventory,_,inventory_ref = mod.load_inventory(root)
    mod.validate_current_guards(root,inventory)
    for row in inventory['members']:
        mod.validate_receipt(root,row)
        actual = mod.member_identity(root/row['path'])
        assert all(actual[k] == row[k] for k in actual)
    review = {'schema':'readiness-input-cache-local-release-review-v1',
        'status':'ROOT_REVIEWED_READINESS_INPUT_CACHE_LOCAL_RELEASE_V1',
        'reviewed_by':'root','reviewed_utc':datetime.now(timezone.utc).isoformat(),
        'release_tool_ref':ref(tool_path),'root_issuer_ref':ref(str(Path(__file__).resolve().relative_to(root))),
        'inventory_ref':inventory_ref,'members':[{k:r[k] for k in ('path','bytes','sha256')} for r in inventory['members']],
        'local_removal_authorized':True,'preservation_basis':'PRIOR_FULL_GET_RECEIPTS_AND_T7_RAW_AUDIT',
        'fresh_full_get_ref':None,'cancelled_optional_refresh_ref':ref(base+'/fresh-full-get-v1/root-cancellation-intent.json'),
        'limitations':'Historical complete full-GET receipts and T7 raw audit establish preserved exact bytes; no fresh full-GET claim is made. The optional incomplete refresh is excluded. Only six duplicate cache copies may be removed; preserve all source controls, current native files, toolchains, W17-W19 and remote objects.',
        'campaign_admission':False,'deployment_authorized':False,'dispatch_authorized':False,'query_invoked':False,
        'remote_removal_authorized':False,'reserve_access':False}
    mod.write_durable(root/review_path,mod.canonical(review))
    print(json.dumps({'status':'ROOT_REVIEW_ISSUED_NO_UNLINK','review_ref':ref(review_path)}))
else:
    review = json.loads((root/review_path).read_bytes())
    assert review['release_tool_ref'] == ref(tool_path)
    sha = ref(review_path)['sha256']
    if args.mode == 'preflight':
        result = mod.preflight(root,sha)
    else:
        sys.path.insert(0,str(root/'python'))
        from actions import campaign_lock
        with campaign_lock(root):
            result = mod.release(root,sha,True)
    print(json.dumps({k:v for k,v in result.items() if k!='member_identity_rows'},sort_keys=True))
