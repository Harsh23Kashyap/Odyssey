"""Run source-only tests only after checking their exact packet inventory."""
import argparse,hashlib,json,os,subprocess,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
def sha(b):return hashlib.sha256(b).hexdigest()
def snapshot(packet):
 inventory=packet/'inventory.json';raw=inventory.read_bytes();doc=json.loads(raw)
 rows=doc.get('files');rows=doc.get('artifacts')if rows is None else rows
 if not isinstance(rows,list)or not 1<=len(rows)<=5000:raise ValueError('FINITE_MEMBER_LIST_REQUIRED')
 refs={}
 for row in rows:
  name=Path(row['path'])
  if name.is_absolute()or '..'in name.parts:raise ValueError('MEMBER_PATH_SCOPE')
  path=ROOT/name
  if not path.is_relative_to(packet):raise ValueError('INVENTORY_DESCRIBES_OTHER_PACKET:'+str(name))
  if any(p.is_symlink()for p in(path,*path.parents)):raise ValueError('MEMBER_SYMLINK')
  body=path.read_bytes()
  if len(body)!=row['bytes']or sha(body)!=row['sha256']:raise ValueError('MEMBER_CHANGED:'+str(name))
  if str(name)in refs:raise ValueError('DUPLICATE_MEMBER')
  refs[str(name)]={'bytes':len(body),'sha256':sha(body)}
 for p in packet.rglob('*.py'):
  if str(p.relative_to(ROOT))not in refs:raise ValueError('UNINVENTORIED_PYTHON_SOURCE:'+str(p))
 return {'inventory_sha256':sha(raw),'members':refs}
def main():
 a=argparse.ArgumentParser();a.add_argument('--packet',required=True);a.add_argument('--output',required=True);a.add_argument('--interpreter',default='/opt/homebrew/opt/python@3.14/bin/python3.14');args=a.parse_args()
 packet=(ROOT/args.packet).resolve();output=(ROOT/args.output).resolve()
 if not packet.is_relative_to(ROOT/'evidence/qualification')or not output.is_relative_to(ROOT/'evidence/qualification')or output.is_relative_to(packet):raise ValueError('QUALIFICATION_SCOPE')
 if output.exists():raise ValueError('OUTPUT_ALREADY_EXISTS')
 before=snapshot(packet)
 argv=[args.interpreter,'-B','-m','unittest','discover','-s',str(packet),'-p','test_*.py'];env=dict(os.environ,PYTHONPATH=str(packet)+os.pathsep+str(ROOT/'python'),PYTHONDONTWRITEBYTECODE='1')
 start=time.time_ns();r=subprocess.run(argv,cwd=ROOT,env=env,capture_output=True,text=True,timeout=120);end=time.time_ns()
 try:stable=snapshot(packet)==before;check_error=None
 except Exception as error:stable=False;check_error=type(error).__name__+':'+str(error)
 record={'scope':'SOURCE_ONLY_TEST_RERUN_NOT_NATIVE_ADMISSION','packet':str(packet.relative_to(ROOT)),'before':before,'argv':argv,'start_ns':start,'end_ns':end,'exit_code':r.returncode,'stdout':r.stdout,'stderr':r.stderr,'members_stable_after':stable,'postcheck_error':check_error}
 output.mkdir();(output/'receipt.json').write_text(json.dumps(record,indent=2)+'\n');print(json.dumps({'exit_code':r.returncode,'members_stable_after':stable,'stderr':r.stderr}))
 return 0 if r.returncode==0 and stable else 1
if __name__=='__main__':raise SystemExit(main())
