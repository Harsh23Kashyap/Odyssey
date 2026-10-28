"""Offline-only create-once output worker zip; preserve canonical main and layer."""
from pathlib import Path
import argparse,copy,hashlib,json,os,stat,struct,zipfile
MAIN='evidence/build/artifacts/8bf792cf019c0f6ef69cb3b11340da30e84771b37acf43e1ab9683db86ec800c/worker.zip'
MAIN_SHA='8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea'
LAYER=MAIN.replace('worker.zip','telemetry-layer.zip');LAYER_SHA='613d82e995075e5712363269d3f56a577908a34fa0ee6edb7a8dbbe7faa29db7'
ELF='evidence/build/output-role-candidate/4e7b92ec8dc816613008daf1974e3e6b4888e90fc1b78fc3e18af58a789da35c/attempt-1/lambda/bootstrap/bootstrap';ELF_SHA='bb479bb7f7371d1d66f43f899026e89e4c2cfded760811515bc19c7e43fd822f';ELF_BYTES=86636472
FREEZE='evidence/qualification/output-only-deployment-v2/source-freezes/archived-r3/freeze.json';FREEZE_SHA='cc19b6fe4de1382a9128f1cbf022606fc3c707b6a5697b2c187f4e134b6b312f'
OLD_ELF='b896ea8a8b5aa13edafb8b93de9e26ce07d8bad3373201e6ecd58b1f8fbb8159'
LAYER_MEMBERS={'extensions/granular-telemetry':'13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb','granular-telemetry/telemetry-extension':'197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219','granular-telemetry/musl-COPYRIGHT.txt':'f9bc4423732350eb0b3f7ed7e91d530298476f8fec0c6c427a1c04ade22655af'}
def need(v,c):
 if not v:raise ValueError(c)
def digest(raw):return hashlib.sha256(raw).hexdigest()
def sha(p):return digest(Path(p).read_bytes())
def rooted(root,relative,exists=True):
 rel=Path(relative);need(not rel.is_absolute() and '..' not in rel.parts and not any('reserve' in x.lower() for x in rel.parts),'PATH_SCOPE');p=Path(root)
 for part in rel.parts:p=p/part;need(not p.is_symlink(),'SYMLINK_REFUSED')
 if exists:need(p.is_file(),'FILE_MISSING')
 return p
def canonical(v):return (json.dumps(v,sort_keys=True,separators=(',',':'))+'\n').encode()
def save(target,raw):
 with target.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
def metadata(info):
 return {k:(getattr(info,k).hex() if isinstance(getattr(info,k),bytes) else getattr(info,k)) for k in ('filename','date_time','compress_type','comment','extra','create_system','create_version','extract_version','reserved','flag_bits','volume','internal_attr','external_attr')}
def inspect_zip(path):
 with zipfile.ZipFile(path) as z:
  need(z.testzip() is None,'ZIP_CRC_FAILURE');infos=z.infolist();need(len({i.filename for i in infos})==len(infos),'ZIP_DUPLICATE_MEMBER');rows=[]
  for i in infos:
   need(not Path(i.filename).is_absolute() and '..' not in Path(i.filename).parts,'ZIP_MEMBER_PATH');data=z.read(i);rows.append({'name':i.filename,'bytes':len(data),'sha256':digest(data),'mode':oct(i.external_attr>>16),'metadata':metadata(i)})
  return rows
def verify_inputs(root):
 main=rooted(root,MAIN);layer=rooted(root,LAYER);elf=rooted(root,ELF);freeze=rooted(root,FREEZE)
 for p,h in ((main,MAIN_SHA),(layer,LAYER_SHA),(elf,ELF_SHA),(freeze,FREEZE_SHA)):need(sha(p)==h,'INPUT_SHA_CHANGED:'+p.name)
 need(elf.stat().st_size==ELF_BYTES,'ELF_SIZE_CHANGED');header=elf.read_bytes()[:64];need(header[:6]==b'\x7fELF\x02\x01' and struct.unpack('<H',header[18:20])[0]==62 and struct.unpack('<H',header[16:18])[0] in (2,3),'NOT_X86_64_ELF')
 f=json.loads(freeze.read_bytes());need(f['source_candidate_manifest_sha256']=='4e7b92ec8dc816613008daf1974e3e6b4888e90fc1b78fc3e18af58a789da35c','FREEZE_CANDIDATE_CHANGED');bundle=f['source_bundle'];tar=rooted(root,bundle['path']);need(tar.stat().st_size==bundle['bytes'] and sha(tar)==bundle['sha256'],'SOURCE_TAR_CHANGED')
 members=inspect_zip(main);need(len(members)==1 and members[0]['name']=='bootstrap' and members[0]['sha256']==OLD_ELF and members[0]['mode']=='0o100755','MAIN_PACKAGE_LAYOUT_CHANGED');lm=inspect_zip(layer);need({r['name']:r['sha256'] for r in lm}==LAYER_MEMBERS and all(r['mode']==('0o100644' if r['name'].endswith('.txt') else '0o100755') for r in lm),'LAYER_MEMBERS_CHANGED')
 return {'main_members':members,'layer_members':lm,'source_freeze_sha256':FREEZE_SHA,'source_bundle_sha256':bundle['sha256'],'elf_sha256':ELF_SHA,'elf_bytes':ELF_BYTES}
def prepare(root,output):
 root=Path(root).resolve();relative=Path(output);need(relative.parent==Path('evidence/build/output-role-package-r3') and relative.name not in ('','.','..'),'OUTPUT_STAGING_SCOPE');out=rooted(root,output,False);proof=verify_inputs(root);need(not out.exists(),'OUTPUT_EXISTS');out.mkdir(parents=True,exist_ok=False)
 with zipfile.ZipFile(root/MAIN) as source,zipfile.ZipFile(out/'worker.zip','x') as target:
  target.comment=source.comment
  for info in source.infolist():target.writestr(copy.copy(info),(root/ELF).read_bytes() if info.filename=='bootstrap' else source.read(info))
 save(out/'telemetry-layer.zip',(root/LAYER).read_bytes());members=inspect_zip(out/'worker.zip');need(len(members)==1 and members[0]['sha256']==ELF_SHA and members[0]['bytes']==ELF_BYTES,'PACKAGED_ELF_MISMATCH');need(members[0]['metadata']==proof['main_members'][0]['metadata'],'MEMBER_METADATA_CHANGED');need(sha(out/'telemetry-layer.zip')==LAYER_SHA,'LAYER_COPY_CHANGED');need(verify_inputs(root)==proof,'INPUT_CHANGED_DURING_PACKAGING')
 report={'schema_version':1,'status':'OFFLINE_OUTPUT_PACKAGE_PREPARED_NOT_DEPLOYED_OR_QUALIFIED','source_freeze':{'path':FREEZE,'sha256':FREEZE_SHA},'source_bundle_sha256':proof['source_bundle_sha256'],'candidate_elf':{'path':ELF,'sha256':ELF_SHA,'bytes':ELF_BYTES},'main_package':{'path':MAIN,'sha256':MAIN_SHA,'unchanged':True},'worker_package':{'path':str((out/'worker.zip').relative_to(root)),'sha256':sha(out/'worker.zip'),'bytes':(out/'worker.zip').stat().st_size,'members':members},'telemetry_layer':{'path':str((out/'telemetry-layer.zip').relative_to(root)),'sha256':LAYER_SHA,'byte_identical_to_main_layer':True,'members':proof['layer_members']},'replaced_members':['bootstrap'],'embedded_identity_metadata_members':[],'preserved_zip_member_metadata':True,'aws_calls':0,'lambda_invocations':0,'active_files_changed':False,'campaign_admission':False}
 save(out/'package-proof.json',canonical(report));return report
def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',required=True);p.add_argument('--apply',action='store_true');a=p.parse_args();root=a.root.resolve();result=prepare(root,a.output) if a.apply else verify_inputs(root);print(json.dumps(result,sort_keys=True))
if __name__=='__main__':main()
