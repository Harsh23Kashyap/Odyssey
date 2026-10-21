import hashlib,json
from pathlib import Path
root=Path.cwd();rows=[]
for query,label,run in [('Q9','q9-v2b','run-002'),('Q3','q3-v8b','run-001')]:
 f=Path('/tmp/edinburgh-qual/full-bootstrap-sf1-'+label).resolve();b=Path(str(f)+'-bundle');w=Path(str(f)+'-prepared')/run;o=Path(str(f)+'-output-share')
 wrapper=(w/'run-fresh-no-nic.sh').read_text();guest=(w/'tools/guest_second_run.sh').read_text()
 assert guest==(f/'guest_second_run.sh').read_text()
 for path,tag,readonly in [(f,'qual-input',True),(b,'qual-bundle',True),(w/'tools','qual-tools',True),(o,'qual-output',False)]:
  expected="path='"+str(path)+"',mount_tag="+tag+",security_model=none"+(',readonly=on' if readonly else '')
  assert expected in wrapper,(query,tag)
 for flag in ['--network=none','--read-only','--memory=2g','--memory-swap=2g','--cpus=2','--pids-limit=96','--cap-drop=ALL','--security-opt=no-new-privileges','--user 65534:65534']:
  assert flag in guest,(query,flag)
 assert '-nic none' in wrapper and '-smp 2 -m 2G' in wrapper
 rows.append({'query':query,'fixture':str(f),'work':str(w),'wrapper_sha256':hashlib.sha256(wrapper.encode()).hexdigest(),'guest_sha256':hashlib.sha256(guest.encode()).hexdigest(),'review_boundary':'AFTER_Q9_LAUNCH' if query=='Q9' else 'BEFORE_Q3_LAUNCH'})
report={'status':'STATIC_ARGV_SUPPLEMENT_PASS','scope':'Copied immutable scripts only; no mutable overlay or output inspection','checks':rows}
p=root/'evidence/qualification/compact-key-guest-argv-review-v1.json';p.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n');print(json.dumps(report))
