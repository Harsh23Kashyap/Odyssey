"""Actual V5 predecessor predicate on tiny synthetic16-outcome documents only."""
from pathlib import Path
import tempfile,importlib.util,json
from unittest.mock import patch
H=Path.cwd()/'evidence/qualification/calibration-bounded-batch-resume-v5';s=importlib.util.spec_from_file_location('v5',H/'resume_batch.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
with tempfile.TemporaryDirectory()as t:
 root=Path(t).resolve()
 def put(name,v):
  p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(m.encoded(v));return {'path':name,'bytes':p.stat().st_size,'sha256':m.digest(p.read_bytes())}
 ids=['synthetic-'+str(i)for i in range(16)];tp='evidence/control/calibration-bounded-batch-v5/'+'a'*32+'/terminal.json';tr=put(tp,{'status':'COMPLETED','ack_removed':True,'stop_request_unchanged':True,'new_attempt_ids':ids,'completed_utc_ns':1});a={'terminal_path':tp,'terminal_sha256':tr['sha256'],'next_batch_authorized':False,'counts':{'dispatches':16},'cell_charged_attempts':{},'outcomes':[{'attempt_id':x,'qualification':{'benchmark_eligible':True,'query_correct':True,'qualification_errors':[]}}for x in ids]};ar=put('evidence/qualification/new-assessment.json',a);ir=put('evidence/qualification/new-independent.json',{'status':'INDEPENDENTLY_VERIFIED_BOUNDED_BATCH_SYNTHETIC','next_batch_authorized':False,'ack_removed':True,'original_stop_preserved':True,'counts':a['counts'],'cell_charged_attempts':{},'evidence_refs':[tr]});stub=put('evidence/qualification/historical.json',{});conditions=put('evidence/qualification/conditions.json',{'empty_cache_pause_predecessor':{},'recovered_predecessor':{},'batch4_assessment_ref':stub,'batch4_independent_ref':stub});subject={'previous_batch_assessment_ref':ar,'previous_batch_independent_ref':ir}
 with patch.object(m,'CONDITIONS',conditions['path']),patch.object(m,'CONDITIONS_SHA',conditions['sha256']):
  m.check_previous_batch(root,subject)
  a['outcomes'][0]['qualification']['benchmark_eligible']=False;subject['previous_batch_assessment_ref']=put(ar['path'],a)
  try:m.check_previous_batch(root,subject)
  except ValueError:pass
  else:raise AssertionError('ineligible accepted')
print(json.dumps({'actual_V5_predicate_accepts_synthetic16_eligible_completed_predecessor':True,'ineligible_outcome_refused':True,'actual_episode_assessment_or_subject_created':False}))
