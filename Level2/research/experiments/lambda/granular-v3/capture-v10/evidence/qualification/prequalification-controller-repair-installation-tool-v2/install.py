"""Exact-context auxiliary source installer; default is read-only, actual root review required."""
import argparse,json
from pathlib import Path
from protocol import *
def execute(root,path,context_sha,review_path,review_sha,resume=None):
 root=Path(root).resolve();need(free(root)>=MIN_FREE,'APPROVED_DISK_HEADROOM_REQUIRED')
 with core.campaign_lock(root):
  context,rows,paths,context_ref=validate_context(root,path,context_sha,resume)
  for field in ('builder_ref','installer_ref','transaction_core_ref','protocol_ref'):core.checked(root,context[field])
  review_path=core.safe(root,str(Path(review_path).relative_to(root)) if Path(review_path).is_absolute() else review_path);need(sha(review_path.read_bytes())==review_sha,'ROOT_INSTALL_REVIEW_CHANGED');review=json.loads(review_path.read_bytes());expected={'context_ref':context_ref,'installer_ref':core.reference(root,Path(__file__).resolve()),'builder_ref':context['builder_ref'],'transaction_core_ref':context['transaction_core_ref'],'protocol_ref':context['protocol_ref'],**context['source_authority']}
  need(review.get('status')=='ROOT_APPROVED_EXACT_PRE_QUALIFICATION_CONTROLLER_REPAIR_CONTEXT' and all(review.get(k)==v for k,v in expected.items()),'EXACT_FUTURE_ROOT_INSTALL_REVIEW_REQUIRED')
  if not resume:
   import archive
   need(archive.verify_sources(root)==context['source_freeze_sha256'],'ACTUAL_SOURCE_BEFORE_INSTALL_CHANGED')
  need(capture_state(root,paths)==context['captured_state'],'PROTECTED_STATE_CHANGED_BEFORE_TRANSACTION')
  authorization=dict(expected,actual_install_review_ref=core.reference(root,review_path))
  return core.transaction(root,rows,paths,authorization,resume=resume)
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--context',required=True);p.add_argument('--context-sha256',required=True);p.add_argument('--apply',action='store_true');p.add_argument('--review');p.add_argument('--review-sha256');p.add_argument('--resume');a=p.parse_args();deny_external_and_reserve(a.root)
 if a.apply:
  need(a.review and a.review_sha256,'ACTUAL_FUTURE_INSTALL_REVIEW_REQUIRED');result=execute(a.root,a.context,a.context_sha256,a.review,a.review_sha256,a.resume)
 else:
  context,rows,paths,ref=validate_context(a.root,a.context,a.context_sha256,a.resume);result={'status':'READ_ONLY_GRANULAR_INSTALL_CONTEXT_VERIFIED_NOT_INSTALLED','context_ref':ref,'operations':len(rows),'installation_approved':False,'roles_promoted':False}
 print(json.dumps(result,sort_keys=True,indent=2))
