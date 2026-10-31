"""Pure exact overrides; classifier proof is projected, not installed source closure."""
def need(value,message):
 if not value:raise ValueError(message)
def apply_overrides(current,rows,pointer_ref,review_ref,*,policy_path):
 projected=dict(current);need(len(rows)==78,'ALL_78_CANDIDATE_ROWS_REQUIRED');seen=set()
 for row in rows:
  name=row['expected_active_path'];need(name not in seen,'DUPLICATE_CANDIDATE_PATH');seen.add(name)
  if name!=policy_path:projected[name]=row['candidate_ref']['sha256']
 projected['python/calibration_epoch_auditor_review.json']=pointer_ref['sha256'];projected[review_ref['path']]=review_ref['sha256'];return projected

def native_map(root,source,classifier,*,future_review=None):
 # The only projected classifier exception is independently checked exact future
 # review bytes. Old443 must be handled by the actual candidate historical set.
 result={}
 for name,digest in source.items():
  if future_review is not None and name==future_review['path']:
   need(digest==future_review['sha256'],'FUTURE_REVIEW_SOURCE_HASH_CHANGED');continue
  if classifier(root,root/name):result[name]=digest
 return result
