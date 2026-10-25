#!/usr/bin/env python3
"""Record a single immutable component upload after root review and AWS login."""
from pathlib import Path
import hashlib,json,runpy,sys
BASE=Path(__file__).resolve().parent
ROOT=BASE.parents[4]
sys.path.insert(0,str(ROOT/'python'))
from actions import run_action
from campaign import campaign_lock
def execute(action_dir):
 prepared=BASE/'prepared-local-v2'
 for name in ('preservation-receipt.json','preservation-verification.json'):
  if (prepared/name).exists():raise RuntimeError('IMMUTABLE_UPLOAD_OUTPUT_ALREADY_EXISTS:'+name)
 auth=json.loads((BASE/'root-upload-authorization-v2.json').read_text())
 tool=BASE/'upload_after_review.py'
 if hashlib.sha256(tool.read_bytes()).hexdigest()!=auth['uploader_sha256']:raise RuntimeError('REVIEWED_UPLOADER_CHANGED')
 runpy.run_path(str(tool),run_name='__main__')
 return {'artifact_paths':[prepared/'preservation-receipt.json',prepared/'preservation-verification.json'],'lambda_invoked':False,'full_closure_claimed':False}
with campaign_lock(ROOT):
 receipt=run_action(ROOT,'preserve-reviewed-current-component-packet',[sys.executable,str(Path(__file__).resolve())],execute,inputs=[Path(__file__).resolve(),BASE/'root-upload-authorization-v2.json',BASE/'upload_after_review.py',BASE/'selection-manifest-review-v2.json',BASE/'packet-verification-v2.json'],why='Preserve root-reviewed current protocol/pressure selected evidence using conditional S3 writes/full GET verification; no query invocation.')
print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status']}))
