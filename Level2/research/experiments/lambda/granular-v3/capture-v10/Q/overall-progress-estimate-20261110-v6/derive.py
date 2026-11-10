import pathlib,json,datetime,hashlib,math
Q=pathlib.Path(__file__).resolve().parent;CAP=Q.parents[1]
def ref(p):
 b=p.read_bytes();return {'path':str(p.relative_to(CAP)),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
prior=CAP/'Q/overall-progress-estimate-20261110-v5/estimate.json';p=json.loads(prior.read_text())
terminal=CAP/'evidence/actions/25e3db559cc444748db1387a99202290/terminal.json';t=json.loads(terminal.read_text())
coverage=CAP/'Q/overhead-coverage-635-20261110-v1/snapshot-v2.json';c=json.loads(coverage.read_text())['coverage']
assert t['status']=='SUCCEEDED' and t['result']['new_attempts']==75 and t['result']['state']=='PAUSED_LOCAL_ARCHIVE_CACHE'
assert c['complete_cells']==116 and c['incomplete_cells']==203 and c['cap_exhausted_cells']==1
rate=t['elapsed_ns']/1e9/75;slots=c['incomplete_cells']*5+124*5+3*160*12
nominal=slots*rate/86400;slower=nominal*1.5
result={'schema':'granular-v3-overall-milestone-and-runtime-estimate-v6','campaign_id':'lambda-granular-v3-capture-r10','recorded_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'CONDITIONAL_PLANNING_RANGE_NOT_DEADLINE_OR_ACCEPTANCE','basis':p['basis'],'milestones':p['milestones'],'overall_done_percent_approx':sum(x['earned_percent'] for x in p['milestones']),'overall_left_percent_approx':100-sum(x['earned_percent'] for x in p['milestones']),'remaining_time_days_range':[math.floor(nominal+1),math.ceil(slower+3)],'planning_arithmetic':{'latest_closed_action_ref':ref(terminal),'latest_action_new_attempts':75,'latest_action_elapsed_seconds':t['elapsed_ns']/1e9,'observed_seconds_per_attempt':rate,'closed_coverage_ref':ref(coverage),'incomplete_overhead_cells':c['incomplete_cells'],'complete_overhead_cells':116,'cap_exhausted_overhead_cells_excluded_from_future_slots':1,'nominal_remaining_design_slots':slots,'formula':'203*5 +124*5 +3*160*12','partial_cell_credits_taken':False,'newer_cell_completion_credits_taken':False,'nominal_capture_days':nominal,'slower_mix_factor':1.5,'slower_mix_capture_days':slower,'additional_engineering_analysis_archive_report_cleanup_days':[1,3],'unrounded_full_phase_days':[nominal+1,slower+3],'future_failed_attempts_or_reconditioning_included_in_slots':False},'assumptions':p['assumptions'],'limitations':p['limitations']+['Uses only the latest closed overhead batch as a cadence scenario; it is not representative sampling of future blocks.','Does not extrapolate from the in-flight action or inspect reserve outcomes.'],'prior_estimate_ref':ref(prior),'model_fit_performed':False,'model_selection_performed':False,'source_changed_by_estimate':False,'reserve_results_inspected':False}
assert result['remaining_time_days_range']==[7,14] and result['overall_done_percent_approx']==35
with (Q/'estimate.json').open('x') as f:json.dump(result,f,indent=2)
print(json.dumps({'done':35,'left':65,'days':result['remaining_time_days_range'],'cadence_seconds':rate,'remaining_slots':slots}))
