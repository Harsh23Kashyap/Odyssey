python3 -B - <<'PY'
from pathlib import Path
import sys,os,subprocess,selectors,time,hashlib,zipfile,io,json
C=Path('Level2/research/experiments/lambda/granular-v3/capture-v10').resolve();sys.path.insert(0,str(C/'python'));import actions
D=C/'evidence/qualification/current-output-w-hosted-v4/run-42251752090-failure'
def f(r):
 p=subprocess.Popen(['gh','api','repos/Harsh23Kashyap/Odyssey/actions/artifacts/13523712606/zip'],stdout=subprocess.PIPE,stderr=subprocess.PIPE);s=selectors.DefaultSelector();s.register(p.stdout,selectors.EVENT_READ,'out');s.register(p.stderr,selectors.EVENT_READ,'err');body=bytearray();err=bytearray();end=time.monotonic()+120
 try:
  while s.get_map():
   assert time.monotonic()<end,'DEADLINE'
   for k,_ in s.select(.25):
    b=os.read(k.fileobj.fileno(),65536)
    if not b:s.unregister(k.fileobj);continue
    target=body if k.data=='out' else err;target.extend(b);assert len(target)<=(10*1024**2 if k.data=='out' else 65536),'CAP'
  assert p.wait(timeout=5)==0,'GH_FAILED'
 finally:
  if p.poll()is None:p.kill();p.wait()
  s.close()
 assert len(body)==5350070 and hashlib.sha256(body).hexdigest()=='7a038c1cdce0c676f6c1a508f637e50bd3689c05067bbc0b060cebe1a220c615','OFFICIAL_FULL_ZIP_SHA'
 D.mkdir(exist_ok=True);selected=[];listing=[]
 with zipfile.ZipFile(io.BytesIO(body))as z:
  assert len(z.infolist())<1000
  for x in z.infolist():
   listing.append({'name':x.filename,'bytes':x.file_size})
   if not x.is_dir()and x.filename.endswith(('focused-release-rust-tests.stdout','focused-release-rust-tests.stderr','failure.json','terminal.json')):
    assert x.file_size<=2*1024**2;data=z.read(x);dest=D/Path(x.filename).name;dest.write_bytes(data);selected.append({'name':x.filename,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()});print(x.filename+'\n'+data.decode(errors='replace')[-20000:])
 proof={'status':'FULL_OFFICIAL_FAILURE_ZIP_VERIFIED_IN_RAM','artifact_id':13523712606,'bytes':len(body),'sha256':hashlib.sha256(body).hexdigest(),'members':listing,'selected':selected,'local_archive_retained':False};(D/'diagnostic-v1.json').write_text(json.dumps(proof,indent=2)+'\n');return {'diagnostic':str((D/'diagnostic-v1.json').relative_to(C)),'selected_count':len(selected),'full_zip_verified':True,'body_retained':False}
print(actions.run_action(C,'inspect-failed-W-official-artifact-bounded-in-RAM',['gh','api','artifact13523712606/zip'],f,inputs=[],why='Root-authorized bounded10MiB RAM failure preservation; only small selected diagnostics retained below disk floor.'))
PY