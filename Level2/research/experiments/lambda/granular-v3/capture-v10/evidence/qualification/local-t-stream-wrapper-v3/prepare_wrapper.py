"""Create an isolated wrapper; production source stays immutable/read-only."""
import argparse,hashlib,json,os,tomllib
from pathlib import Path
SOURCE='evidence/qualification/output-only-deployment-v2/source-candidates/output-digest-windowed-r1'
SOURCE_SHA='a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482'
HERE=Path(__file__).resolve().parent
NAME='synthetic-local-t-stream-witness'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def need(ok,code):
 if not ok:raise ValueError(code)
def safe(root,p):
 p=Path(p);p=p if p.is_absolute() else root/p;need('..' not in p.parts and p.is_relative_to(root/'evidence/qualification'),'PATH_SCOPE');q=Path(p.anchor)
 for part in p.parts[1:]:q/=part;need(not q.is_symlink(),'SYMLINK')
 return p
def create(p,b):
 with p.open('xb') as f:f.write(b);f.flush();os.fsync(f.fileno())
def wrapper_lock(original):
 raw=Path(original).read_bytes()
 parsed=tomllib.loads(raw.decode())
 names={p['name'] for p in parsed['package']}
 need(NAME not in names,'WRAPPER_ALREADY_PRESENT')
 dependencies=['anyhow','datafusion','edinburgh-granular-v3','granular-trace','parquet','serde_json','tokio']
 need(all(name in names for name in dependencies),'WRAPPER_DEPENDENCY_ABSENT')
 # Cargo.lock accepts package records in any order. Preserve every original
 # byte and append only one local wrapper package with existing dependencies.
 block='\n[[package]]\nname = "'+NAME+'"\nversion = "0.0.0"\ndependencies = [\n'+''.join(' "'+name+'",\n' for name in dependencies)+']\n'
 return raw+block.encode()

def lock_subset(original,candidate):
 a=tomllib.loads(Path(original).read_text());b=tomllib.loads(Path(candidate).read_text());key=lambda p:(p['name'],p['version'],p.get('source'),p.get('checksum'))
 old={key(p):p for p in a['package']};extra=[]
 for p in b['package']:
  if p['name']==NAME:extra.append(p);continue
  need(key(p) in old and p==old[key(p)],'WRAPPER_LOCK_ADDED_OR_CHANGED_DEPENDENCY:'+p['name'])
 need(len(extra)==1 and extra[0]['version']=='0.0.0','WRAPPER_LOCK_ROOT_INVALID')
 return {'status':'DEPENDENCIES_SUBSET_ORIGINAL_PLUS_WRAPPER','original_lock_sha256':sha(original),'wrapper_lock_sha256':sha(candidate),'packages':len(b['package'])}
def prepare(root,destination):
 source=safe(root,SOURCE);destination=safe(root,destination);need(destination.parent==HERE,'DESTINATION_PARENT');need(not destination.exists(),'DESTINATION_EXISTS');need(sha(source/'SOURCE-CANDIDATE-MANIFEST.json')==SOURCE_SHA,'SOURCE_MANIFEST_CHANGED')
 manifest=json.loads((source/'SOURCE-CANDIDATE-MANIFEST.json').read_bytes());pins={r['path']:r['sha256'] for r in manifest['files']}
 for n in ('Cargo.toml','Cargo.lock','src/auxiliary.rs','src/lib.rs'):need(sha(source/n)==pins[n],'PRODUCTION_BYTES_CHANGED:'+n)
 cargo=tomllib.loads((source/'Cargo.toml').read_text());q=lambda v:json.dumps(str(v))
 text='[package]\nname = '+q(NAME)+'\nversion = "0.0.0"\nedition = "2021"\n\n[workspace]\n\n[dependencies]\n'
 text+='edinburgh-granular-v3 = { path = '+q(source)+', features = ["lambda"] }\n'
 for n in ('anyhow','datafusion','parquet','serde_json','tokio'):
  value=cargo['dependencies'][n]
  if isinstance(value,str):text+=n+' = '+q(value)+'\n'
  else:
   fields=[]
   for k,v in value.items():fields.append(k+' = '+(json.dumps(v) if not isinstance(v,bool) else str(v).lower()))
   text+=n+' = { '+', '.join(fields)+' }\n'
 text+='granular-trace = { path = '+q(source/'crates/granular-trace')+' }\n\n[patch.crates-io]\n'
 for n,value in cargo['patch']['crates-io'].items():text+=n+' = { path = '+q(source/value['path'])+' }\n'
 text+='\n[profile.release]\n'+''.join(k+' = '+json.dumps(v)+'\n' for k,v in cargo['profile']['release'].items())
 destination.mkdir();(destination/'src').mkdir();create(destination/'Cargo.toml',text.encode());create(destination/'src/main.rs',(HERE/'main.rs').read_bytes());create(destination/'Cargo.lock',wrapper_lock(source/'Cargo.lock'))
 proof={'status':'WRAPPER_PREPARED_NOT_BUILT','source_manifest_sha256':SOURCE_SHA,'production_source':str(source),'production_cargo_sha256':pins['Cargo.toml'],'original_lock_sha256':pins['Cargo.lock'],'wrapper_files':{n:sha(destination/n) for n in ('Cargo.toml','src/main.rs','Cargo.lock')},'aws_calls':0,'production_source_changed':False};create(destination/'preparation.json',(json.dumps(proof,indent=2,sort_keys=True)+'\n').encode());return proof

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--destination',type=Path);p.add_argument('--verify-lock',type=Path);a=p.parse_args();root=a.root.absolute()
 if a.verify_lock:result=lock_subset(safe(root,SOURCE)/'Cargo.lock',safe(root,a.verify_lock))
 else:need(a.destination is not None,'DESTINATION_REQUIRED');result=prepare(root,a.destination)
 print(json.dumps(result,sort_keys=True))
if __name__=='__main__':main()
