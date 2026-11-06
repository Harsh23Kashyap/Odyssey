python3 -B - <<'PY'
from pathlib import Path
import sys,os,subprocess,selectors,time,hashlib,zipfile,io,json
C=Path('Level2/research/experiments/lambda/granular-v3/capture-v10').resolve();sys.path.insert(0,str(C/'python'));import actions
D=C/'evidence/qualification/current-output-w-hosted-v4/run-42251752090-failure'
def f(r):
 p=subprocess.Popen(['gh','api','repos/Harsh23Kashyap/Odyssey/actions/artifacts/13523712606/zip'],stdout=subprocess.PIPE,stderr=subprocess.PIPE);s=selectors.DefaultSelector();s.register(p.stdout,selectors.EVENT_READ,'out');s.register(p.stderr,selectors.EVENT_READ,'err');body=bytearray();err=bytearray();end=time.monotonic()+120
 try:
  while s.get_map():
   assert time.monotonic()<end
   for k,_ in s.select(.25):
    b=os.read(k.fileobj.fileno(),65536)
    if not b:s.unregister(k.fileobj);continue
    target=body if k.data=='out' else err;target.extend(b);assert len(target)<=(10*1024**2 if k.data=='out' else 65536)
  assert p.wait(timeout=5)==0
 finally:
  if p.poll()is None:p.kill();p.wait()
  s.close()
 assert len(body)==5350070 and hashlib.sha256(body).hexdigest()=='7a038c1cdce0c676f6c1a508f637e50bd3689c05067bbc0b060cebe1a220c615'
 rows=[]
 with zipfile.ZipFile(io.BytesIO(body))as z:
  for x in z.infolist():
   if x.is_dir():continue
   assert x.file_size<=6*1024**2;raw=z.read(x);p=D/Path(x.filename).name
   if p.exists():assert p.read_bytes()==raw
   else:p.write_bytes(raw)
   rows.append({'name':x.filename,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
 proof={'status':'FULL_OFFICIAL_FAILURE_ZIP_AND_ALL_12_MEMBERS_VERIFIED','artifact_id':13523712606,'bytes':len(body),'sha256':hashlib.sha256(body).hexdigest(),'members':rows,'ELF_archived':False,'full_local_ZIP_retained':False};(D/'all-members-diagnostic-v2.json').write_text(json.dumps(proof,indent=2)+'\n');return {'members':len(rows),'all_CRC_and_full_ZIP_SHA_verified':True,'diagnostic':str((D/'all-members-diagnostic-v2.json').relative_to(C))}
print(actions.run_action(C,'preserve-all-small-W-failure-provenance-members',['gh','api','artifact13523712606/zip'],f,inputs=[],why='Root-approved5.3MB diagnostic exception below disk floor; preserve actual completed-command/source evidence, no bulk build/download.'))
PY