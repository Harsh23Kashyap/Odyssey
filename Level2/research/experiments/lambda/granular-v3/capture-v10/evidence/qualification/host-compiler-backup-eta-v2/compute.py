#!/usr/bin/env python3
import datetime as dt, glob, hashlib, json, os, statistics
ROOT=os.path.abspath(os.path.join(os.path.dirname(__file__), '../../..'))
R=os.path.join(ROOT,'evidence/qualification/compiler-cache-gzip-s3-transactions/actual-preserve-v3-1')
B=os.path.join(ROOT,'evidence/qualification/main-compiler-gzip-transfer-benchmark-v1'); O=os.path.dirname(__file__)
def utc(): return dt.datetime.now(dt.timezone.utc).isoformat()
start=utc(); files=sorted(glob.glob(os.path.join(R,'*.DONE.json')),key=lambda p:int(os.path.basename(p).split('.')[0])); frozen=utc()
bench={}
for line in open(os.path.join(B,'files.jsonl')):
 if line.strip():
  x=json.loads(line); bench[x['path']]=x
summary=json.load(open(os.path.join(B,'summary.json'))); rows=[]; cycles=[]; skips=[]; matches=0
for f in files:
 name=os.path.basename(f)
 try:
  i=int(name.split('.')[0]); d=json.load(open(f)); e=d['encoding']; vals=[d['verified_encoded_bytes'],e['encode_elapsed_ns'],d['put_elapsed_ns'],d['get_decode_elapsed_ns']]
  if any(type(v)!=int or v<0 for v in vals): raise ValueError('invalid metrics')
  q=bench.get(d['path']); same=bool(q and q['encoded_bytes']==vals[0] and q['encoded_sha256']==d['verified_encoded_sha256'] and q['original_sha256']==d['verified_original_sha256']); matches+=same
  a=os.path.join(R,f'{i}.STARTED.json'); b=os.path.join(R,f'{i+1}.STARTED.json'); m0=os.path.getmtime(a) if os.path.isfile(a) else None; m1=os.path.getmtime(b) if os.path.isfile(b) else None
  sec=m1-m0 if m0 is not None and m1 is not None and m1>m0 else None
  row={'filename':name,'index':i,'path':d['path'],'verified_encoded_bytes':vals[0],'encode_elapsed_ns':vals[1],'put_elapsed_ns':vals[2],'get_decode_elapsed_ns':vals[3],'benchmark_path_identity_match':same,'started_mtime_utc_epoch':m0,'next_started_mtime_utc_epoch':m1,'eligible_cycle_seconds':sec}; rows.append(row)
  if sec is not None: cycles.append({'index':i,'encoded_bytes':vals[0],'seconds':sec,'started_mtime_utc_epoch':m0,'next_started_mtime_utc_epoch':m1})
 except Exception as ex: skips.append({'filename':name,'error':type(ex).__name__+': '+str(ex)})
end=utc(); xs=[c['encoded_bytes']/1e6 for c in cycles]; ys=[c['seconds'] for c in cycles]; models={}; residual=[]; chosen=None; fit=None
if ys:
 n=len(ys); xm=sum(xs)/n; ym=sum(ys)/n; den=sum((x-xm)**2 for x in xs); m=sum((x-xm)*(y-ym) for x,y in zip(xs,ys))/den if den else 0; a=ym-m*xm; candidates=[]
 if a>=0 and m>=0:candidates.append(('intercept_plus_size',a,m))
 candidates += [('intercept_only',max(0,ym),0),('size_only',0,max(0,sum(x*y for x,y in zip(xs,ys))/sum(x*x for x in xs)) if sum(x*x for x in xs) else 0)]
 for k,a0,m0 in candidates: models[k]={'intercept_seconds_per_object':a0,'slope_seconds_per_decimal_MB':m0,'sse_seconds_squared':sum((y-a0-m0*x)**2 for x,y in zip(xs,ys))}
 chosen=min(models,key=lambda k:models[k]['sse_seconds_squared']); fit=models[chosen]; residual=[y-fit['intercept_seconds_per_object']-fit['slope_seconds_per_decimal_MB']*x for x,y in zip(xs,ys)]
verified=sum(r['verified_encoded_bytes'] for r in rows); remn=max(0,1643-len(rows)); remb=max(0,summary['encoded_bytes']-verified); eta=remn*fit['intercept_seconds_per_object']+remb/1e6*fit['slope_seconds_per_decimal_MB'] if fit else None
quant=lambda v:[min(v),statistics.median(v),sorted(v)[int(.9*(len(v)-1))],max(v)] if v else None
result={'capture_utc':{'start':start,'filename_list_frozen':frozen,'end':end},'scope':'conditional estimate for active MAIN HOST COMPILER GZIP BACKUP only','receipt_snapshot':{'frozen_filename_count':len(files),'valid_parsed_count':len(rows),'partial_or_invalid_skips':skips,'later_arrivals_ignored':True,'verified_encoded_bytes_sum':verified,'encode_ns_sum':sum(r['encode_elapsed_ns'] for r in rows),'put_ns_sum':sum(r['put_elapsed_ns'] for r in rows),'get_decode_ns_sum':sum(r['get_decode_elapsed_ns'] for r in rows),'benchmark_path_identity_matches':matches},'population':{'approved_count':1643,'benchmark_encoded_bytes':summary['encoded_bytes'],'remaining_count':remn,'remaining_encoded_bytes':remb},'cycle_model':{'eligible_sample_count':len(cycles),'excluded_missing_or_nonpositive_intervals':len(rows)-len(cycles),'clock':'filesystem UTC wall mtime, not monotonic','cycle_seconds_min_median_p90_max':quant(ys),'candidate_models':models,'selected_model':chosen,'coefficient_units':{'intercept':'seconds per object','slope':'seconds per decimal MB encoded'},'residual_seconds_min_median_p90_max':quant(residual),'estimated_remaining_seconds':eta,'cost_sensitivity_seconds':{'half_rate':eta*.5,'base':eta,'double_rate':eta*2} if eta is not None else None,'extrapolation':'prefix-only samples extrapolated to suffix; assumes similar per-object and size cost; no statistical confidence interval'},'benchmark':{'all_files':summary['files'],'original_bytes':summary['original_bytes'],'encoded_bytes':summary['encoded_bytes'],'local_pass_elapsed_ns':summary['elapsed_ns_whole_benchmark'],'scope_note':summary['measurement_limits']},'limitations':['filesystem wall-clock mtimes can jump and are not monotonic durations','prefix conditions may differ from suffix or future transfer conditions','backup only, no full research ETA','no archive completion or original-file deletion assertion']}
with open(os.path.join(O,'snapshot.jsonl'),'w') as f:
 for x in rows:f.write(json.dumps(x,sort_keys=True)+'\n')
 for x in cycles:f.write(json.dumps({'cycle_sample':x},sort_keys=True)+'\n')
 for x in skips:f.write(json.dumps({'skip':x},sort_keys=True)+'\n')
json.dump(result,open(os.path.join(O,'analysis.json'),'w'),indent=2);open(os.path.join(O,'analysis.json'),'a').write('\n')
open(os.path.join(O,'AUDIT.md'),'w').write(f"""# Host compiler backup ETA V2\n\nCapture start {start}; filename set frozen {frozen}; aggregation end {end}. Later arrivals are ignored.\n\n- Frozen DONE filenames {len(files)}; parsed {len(rows)}; partial/invalid skips {len(skips)}.\n- Verified encoded bytes {verified:,}; summed encode/PUT/GET-decode {result['receipt_snapshot']['encode_ns_sum']/1e9:.2f}s / {result['receipt_snapshot']['put_ns_sum']/1e9:.2f}s / {result['receipt_snapshot']['get_decode_ns_sum']/1e9:.2f}s.\n- Benchmark path and encoded/original SHA+bytes identity matches {matches}.\n- Eligible adjacent STARTED wall-mtime cycles {len(cycles)}; excluded missing/nonpositive {len(rows)-len(cycles)}.\n- Remaining prefix extrapolation: {remn} objects, {remb:,} encoded bytes.\n- Fit {chosen}: {eta:.1f}s ({eta/60:.1f}min); cost sensitivity x0.5/x2 = {eta*.5:.1f}/{eta*2:.1f}s.\n\nCoefficients, SSE, residuals, and sample min/median/p90/max are in analysis.json. Sensitivity is not statistical confidence. Prefix-only extrapolation assumes stable size and per-object cost. Filesystem UTC mtimes are wall-clock, not monotonic scientific durations. Conditional backup estimate only; no guarantee, overall research ETA, archive completion, or original-file deletion claim.\n""")
for n in ['compute.py','snapshot.jsonl','analysis.json','AUDIT.md']:
 d=open(os.path.join(O,n),'rb').read();print(n,len(d),hashlib.sha256(d).hexdigest())
print('CAPTURE',start,frozen,end,'COUNTS',len(files),len(rows),len(cycles),len(skips),'ETA',eta)
