"""Bounded scenario coordinator for an isolated current-source warm protocol runner."""
from __future__ import annotations
import argparse,errno,hashlib,json,os,signal,subprocess,time,threading
from pathlib import Path
MAX_RESULT_BYTES=512*1024*1024; MAX_RECEIPT_BYTES=MAX_RESULT_BYTES+2*1024*1024; LOG_CAP=1024*1024; TERM_GRACE=5; KILL_GRACE=5; MAX_SCENARIO_SECONDS=1800
EXPECTED_FREEZE='7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d'
EXPECTED_BUILD='4dcfc75e032868568a72e37f04247dacb9c52db8e90602a9c08f9483e6725f17'
EXPECTED_HELPER='180feaee2d1a6281c99b9fc7b3c1fb70f69eba0ae54220e0c84d263548703430'
EXPECTED_LAUNCHER='171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b'
MAX_PROC_ENTRIES=4096; MAX_PROC_STAT_BYTES=16*1024; PROC_SCAN_SECONDS=2.0
def scenarios():
 out=[]
 for mode in ('on','off'):
  out.append({'id':f'{mode}-warm20','trace_mode':mode,'rounds':20,'fresh_process':False,'kind':'warm'})
  for n in (1,2):out.append({'id':f'{mode}-fresh{n}','trace_mode':mode,'rounds':1,'fresh_process':True,'kind':'fresh','fresh_index':n})
 for fault in ('trace_cap','collector_sink_failure'):
  out.append({'id':f'failure-{fault}','trace_mode':'on','rounds':1,'fresh_process':True,'kind':'failure','fault_case':fault})
 return out
def scenario_timeout(s):
 # Per-round allowance covers pressure hold, sampling, trace drain, plus startup/shutdown.
 return min(MAX_SCENARIO_SECONDS,180+13*s['rounds'])
def command_for(base,s,out):
 capture=Path(out)/'capture'
 cmd=list(base)+['--trace-mode',s['trace_mode'],'--rounds',str(s['rounds']),'--output',str(capture)]
 if s.get('fresh_process'):cmd+=['--fresh-process']
 if s.get('fault_case'):cmd+=['--fault-case',s['fault_case']]
 return cmd
def _drain(pipe,path):
 h=hashlib.sha256(); seen=0; saved=0
 with Path(path).open('xb') as out:
  while True:
   b=pipe.read(65536)
   if not b:break
   seen+=len(b);h.update(b)
   if saved<LOG_CAP:
    piece=b[:LOG_CAP-saved];out.write(piece);saved+=len(piece)
  out.flush();os.fsync(out.fileno())
 return {'bytes_seen':seen,'sha256':h.hexdigest(),'saved_bytes':saved,'truncated':seen>saved}
def _parse_proc_stat(raw,expected_pid=None):
 try:
  left=raw.index('(');right=raw.rindex(')')
  pid=int(raw[:left].strip())
  fields=raw[right+1:].split()
  if len(raw.encode('ascii'))>MAX_PROC_STAT_BYTES:
   raise ValueError('process stat exceeds size cap')
  if pid<=0 or (expected_pid is not None and pid!=expected_pid) or len(fields)<20:
   raise ValueError('invalid pid or truncated stat')
  state=fields[0]
  if len(state)!=1 or state not in 'RSDTtZXxKWPI':
   raise ValueError('unknown process state')
  pgrp=int(fields[2]);session=int(fields[3]);starttime=int(fields[19])
  if pgrp<0 or session<0 or starttime<0:raise ValueError('negative process identity')
  return {'pid':pid,'state':state,'pgrp':pgrp,'session':session,'starttime':starttime}
 except (ValueError,IndexError) as error:
  raise ValueError('invalid /proc process stat') from error

def _read_proc_stat(path,expected_pid=None,deadline=None):
 fd=None
 try:
  if deadline is not None and time.monotonic()>deadline:raise RuntimeError('PROCESS_GROUP_AUDIT_DEADLINE_EXCEEDED')
  fd=os.open(os.fspath(path),os.O_RDONLY|getattr(os,'O_CLOEXEC',0))
  raw=os.read(fd,MAX_PROC_STAT_BYTES+1)
  if len(raw)>MAX_PROC_STAT_BYTES:raise RuntimeError('PROCESS_GROUP_AUDIT_STAT_TOO_LARGE:'+str(path))
  text=raw.decode('ascii')
 except OSError as error:
  if error.errno==errno.ENOENT:return None
  raise RuntimeError('PROCESS_GROUP_AUDIT_READ_FAILED:'+str(path)) from error
 except UnicodeDecodeError as error:
  raise RuntimeError('PROCESS_GROUP_AUDIT_PARSE_FAILED:'+str(path)) from error
 finally:
  if fd is not None:os.close(fd)
 if deadline is not None and time.monotonic()>deadline:raise RuntimeError('PROCESS_GROUP_AUDIT_DEADLINE_EXCEEDED')
 try:return _parse_proc_stat(text,expected_pid)
 except ValueError as error:
  raise RuntimeError('PROCESS_GROUP_AUDIT_PARSE_FAILED:'+str(path)) from error

def _live_group(pgid,proc_root=Path('/proc')):
 if not isinstance(pgid,int) or pgid<=0:raise RuntimeError('PROCESS_GROUP_AUDIT_INVALID_PGID')
 root=Path(proc_root);deadline=time.monotonic()+PROC_SCAN_SECONDS
 try:
  if not root.is_dir():raise RuntimeError('PROCESS_GROUP_AUDIT_PROC_UNAVAILABLE')
  self_stat=_read_proc_stat(root/'self'/'stat',deadline=deadline)
  if self_stat is None:raise RuntimeError('PROCESS_GROUP_AUDIT_PROC_SELF_MISSING')
  entries=root.iterdir()
 except RuntimeError:raise
 except OSError as error:
  raise RuntimeError('PROCESS_GROUP_AUDIT_PROC_UNAVAILABLE') from error
 members=[];numeric_entries=0
 try:
  for entry in entries:
   if time.monotonic()>deadline:raise RuntimeError('PROCESS_GROUP_AUDIT_DEADLINE_EXCEEDED')
   if not entry.name.isdigit():continue
   numeric_entries+=1
   if numeric_entries>MAX_PROC_ENTRIES:raise RuntimeError('PROCESS_GROUP_AUDIT_ENTRY_LIMIT_EXCEEDED')
   try:pid=int(entry.name)
   except ValueError as error:raise RuntimeError('PROCESS_GROUP_AUDIT_PID_INVALID:'+entry.name) from error
   stat=_read_proc_stat(entry/'stat',pid,deadline)
   if stat is None:continue
   if stat['pgrp']==pgid and stat['session']==pgid and stat['state'] not in ('Z','X','x'):
    members.append(str(pid))
 except RuntimeError:raise
 except OSError as error:
  raise RuntimeError('PROCESS_GROUP_AUDIT_PROC_UNAVAILABLE') from error
 return sorted(members,key=int)

def terminate_group(proc,grace=TERM_GRACE):
 pgid=proc.pid
 try:os.killpg(pgid,signal.SIGTERM)
 except ProcessLookupError:pass
 deadline=time.monotonic()+grace
 while time.monotonic()<deadline:
  proc.poll()
  if not _live_group(pgid):break
  time.sleep(.05)
 live=_live_group(pgid)
 kill_sent=False
 if live:
  kill_sent=True
  try:os.killpg(pgid,signal.SIGKILL)
  except ProcessLookupError:pass
 deadline=time.monotonic()+KILL_GRACE
 while time.monotonic()<deadline:
  proc.poll()
  if not _live_group(pgid):break
  time.sleep(.05)
 try:proc.wait(timeout=max(.1,deadline-time.monotonic()))
 except subprocess.TimeoutExpired:pass
 remaining=_live_group(pgid)
 return {'term_sent':True,'kill_sent':kill_sent,'remaining_live_group_members':remaining,'group_stopped':not remaining}
def _read_result(path):
 p=Path(path)
 if not p.exists():p=p.with_name('report.json')
 if not p.is_file() or p.is_symlink():return None
 size=p.stat().st_size
 if size<=0 or size>MAX_RESULT_BYTES:return {'invalid_result_size':size}
 return json.loads(p.read_text())
def execute(*,base_command,output_root,scenario_id,timeout=None,popen=subprocess.Popen):
 if not base_command:raise ValueError('RUNNER_COMMAND_REQUIRED')
 selected=[s for s in scenarios() if s['id']==scenario_id]
 if len(selected)!=1:raise ValueError('ONE_KNOWN_SCENARIO_REQUIRED_PER_GUARDED_JOB')
 output_root=Path(output_root);output_root.mkdir(parents=True,exist_ok=False);receipts=[]
 for s in selected:
  out=output_root/s['id'];out.mkdir()
  cmd=command_for(base_command,s,out);budget=timeout or scenario_timeout(s)
  if budget<=0 or budget>MAX_SCENARIO_SECONDS:raise ValueError('SCENARIO_TIMEOUT_OUT_OF_RANGE')
  start=time.monotonic();proc=popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
  stdout_path=out/'stdout.log';stderr_path=out/'stderr.log';streams={}
  def consume(label,pipe,path):
   try:streams[label]=_drain(pipe,path)
   except BaseException as exc:streams[label]={'drain_error':f'{type(exc).__name__}:{exc}'}
  readers=[threading.Thread(target=consume,args=('stdout',proc.stdout,stdout_path),daemon=True),threading.Thread(target=consume,args=('stderr',proc.stderr,stderr_path),daemon=True)]
  for t in readers:t.start()
  timed_out=False;teardown={'group_stopped':True,'term_sent':False,'kill_sent':False,'remaining_live_group_members':[]}
  try:proc.wait(timeout=budget)
  except subprocess.TimeoutExpired:timed_out=True;teardown=terminate_group(proc)
  if not timed_out:
   try:
    live=_live_group(proc.pid)
    if live:teardown=terminate_group(proc)
   except BaseException as exc:teardown={'group_stopped':False,'audit_error':f'{type(exc).__name__}:{exc}','remaining_live_group_members':['unknown']}
  for t in readers:t.join(timeout=KILL_GRACE)
  drains_done=all(not t.is_alive() for t in readers)
  if drains_done:
   for pipe in (proc.stdout,proc.stderr):
    if pipe is not None:pipe.close()
  capture=out/'capture'
  result_path=capture/'result.json'
  try:parsed=_read_result(result_path)
  except BaseException as exc:parsed={'invalid_result':f'{type(exc).__name__}:{exc}'}
  identity=(isinstance(parsed,dict) and parsed.get('source_freeze_sha256')==EXPECTED_FREEZE
    and parsed.get('build_manifest_sha256')==EXPECTED_BUILD and parsed.get('helper_sha256')==EXPECTED_HELPER
    and parsed.get('launcher_sha256')==EXPECTED_LAUNCHER)
  drains_ok=all(isinstance(streams.get(k),dict) and 'sha256' in streams[k] for k in ('stdout','stderr'))
  if s['kind']=='failure':
   expected_failure='TRACE_CAP' if s['fault_case']=='trace_cap' else 'COLLECTOR_SINK_FAILURE'
   passed=(not timed_out and proc.returncode==0 and drains_done and drains_ok and teardown['group_stopped'] and parsed is not None
    and isinstance(parsed,dict) and parsed.get('trace_mode')=='on' and parsed.get('fresh_process') is True
    and parsed.get('failure_case')==s['fault_case'] and parsed.get('fault_triggered') is True
    and parsed.get('failure_type')==expected_failure
    and parsed.get('helper_teardown_complete') is True and parsed.get('worker_teardown_complete') is True
    and parsed.get('partial_evidence_retained') is True and identity)
  else:
   passed=(not timed_out and proc.returncode==0 and drains_done and drains_ok and teardown['group_stopped']
    and isinstance(parsed,dict) and parsed.get('complete') is True
    and parsed.get('trace_mode')==s['trace_mode'] and parsed.get('requested_rounds')==s['rounds']
    and parsed.get('fresh_process') is s['fresh_process'] and identity)
  receipt={'scenario':s,'command':cmd,'capture_path':str(capture),'timeout_seconds':budget,'exit_code':proc.returncode,'timed_out':timed_out,
   'teardown':teardown,'drains_done':drains_done,'stdout':streams.get('stdout'),'stderr':streams.get('stderr'),
   'result':parsed,'passed':passed,'elapsed_seconds':time.monotonic()-start}
  with (out/'runner-receipt.json').open('x') as f:json.dump(receipt,f,indent=2,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
  receipts.append(receipt)
  if not passed:break
 final={'status':'SCENARIO_COMPLETE' if len(receipts)==1 and all(r['passed'] for r in receipts) else 'SCENARIO_FAILED_FAIL_CLOSED',
  'scenario_count':len(receipts),'scenario_id':scenario_id,'passed_count':sum(r['passed'] for r in receipts),
  'scenarios':[{'id':r['scenario']['id'],'passed':r['passed']} for r in receipts]}
 with (output_root/'matrix-receipt.json').open('x') as f:json.dump(final,f,indent=2,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
 return final

def audit_scenario_receipts(paths, output_path=None):
 expected={s['id']:s for s in scenarios()}; seen={}; errors=[]; hashes={}
 for path in paths:
  p=Path(path)
  if p.is_symlink() or not p.is_file() or not 0<p.stat().st_size<=MAX_RECEIPT_BYTES:errors.append(f'receipt missing, unsafe, or over cap: {p}');continue
  raw=p.read_bytes();hashes[str(p)]=hashlib.sha256(raw).hexdigest()
  try:receipt=json.loads(raw)
  except Exception:errors.append(f'invalid receipt JSON: {p}');continue
  sid=receipt.get('scenario',{}).get('id')
  if sid not in expected:errors.append(f'unknown scenario receipt: {p}');continue
  if sid in seen:errors.append(f'duplicate scenario: {sid}');continue
  receipt['_receipt_path']=str(p);seen[sid]=receipt
  sc=expected[sid];result=receipt.get('result');stdout=receipt.get('stdout');stderr=receipt.get('stderr')
  identity=(isinstance(result,dict) and result.get('source_freeze_sha256')==EXPECTED_FREEZE
   and result.get('build_manifest_sha256')==EXPECTED_BUILD and result.get('helper_sha256')==EXPECTED_HELPER
   and result.get('launcher_sha256')==EXPECTED_LAUNCHER)
  logs=all(isinstance(x,dict) and isinstance(x.get('bytes_seen'),int) and x.get('bytes_seen',-1)>=x.get('saved_bytes',0)>=0 and x.get('saved_bytes',-1)<=LOG_CAP
   and isinstance(x.get('sha256'),str) and len(x['sha256'])==64 for x in (stdout,stderr))
  if sc['kind']=='failure':
   ftype='TRACE_CAP' if sc['fault_case']=='trace_cap' else 'COLLECTOR_SINK_FAILURE'
   treated=(isinstance(result,dict) and result.get('trace_mode')=='on' and result.get('fresh_process') is True
    and result.get('failure_case')==sc['fault_case'] and result.get('fault_triggered') is True
    and result.get('failure_type')==ftype and result.get('helper_teardown_complete') is True
    and result.get('worker_teardown_complete') is True and result.get('partial_evidence_retained') is True
    and receipt.get('exit_code')==0)
  else:
   treated=(isinstance(result,dict) and result.get('trace_mode')==sc['trace_mode']
    and result.get('requested_rounds')==sc['rounds'] and result.get('fresh_process') is sc['fresh_process']
    and result.get('complete') is True and receipt.get('exit_code')==0)
  if receipt.get('passed') is not True or not identity or not logs or not treated or receipt.get('timed_out'):
   errors.append(f'receipt validation failed: {sid}')
 missing=sorted(set(expected)-set(seen))
 if missing:errors.append('missing scenarios: '+','.join(missing))
 result={'status':'MATRIX_AUDIT_COMPLETE' if not errors else 'MATRIX_AUDIT_INCOMPLETE_FAIL_CLOSED','expected_count':len(expected),'observed_count':len(seen),'passed_count':sum(r.get('passed') is True for r in seen.values()),'errors':errors,'receipt_sha256':hashes,'scenarios':{k:{'passed':v.get('passed'),'receipt_path':v['_receipt_path']} for k,v in seen.items()}}
 if output_path:
  with Path(output_path).open('x') as f:json.dump(result,f,indent=2,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
 return result

def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--command-json',required=True,type=Path);ap.add_argument('--output-root',required=True,type=Path);ap.add_argument('--scenario-id',required=True,choices=[s['id'] for s in scenarios()]);args=ap.parse_args()
 command=json.loads(args.command_json.read_text())
 if not isinstance(command,list) or not command or not all(isinstance(x,str) for x in command):raise SystemExit('command JSON must be a nonempty argv string array')
 result=execute(base_command=command,output_root=args.output_root,scenario_id=args.scenario_id);print(json.dumps(result,sort_keys=True))
 return 0 if result['status']=='SCENARIO_COMPLETE' else 1
if __name__=='__main__':raise SystemExit(main())
