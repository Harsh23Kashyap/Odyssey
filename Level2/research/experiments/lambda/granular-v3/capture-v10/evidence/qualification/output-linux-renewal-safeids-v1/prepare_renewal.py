"""Prepare bounded-source Linux qualification tools only; never launch/build/VM/AWS."""
import argparse,hashlib,json,os,re,zipfile
from pathlib import Path
NEW_SOURCE='a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482'
OLD_ELF='bb479bb7f7371d1d66f43f899026e89e4c2cfded760811515bc19c7e43fd822f'
OLD_PACKAGE='7a5b1e96463151f47b032975232bf8503f33c65dbebd2bf63c6c4da621a32268'
OLD_SOURCE='4e7b92ec8dc816613008daf1974e3e6b4888e90fc1b78fc3e18af58a789da35c'
OLD_FREEZE='cc19b6fe4de1382a9128f1cbf022606fc3c707b6a5697b2c187f4e134b6b312f'
OLD_BUILD='2136c0e1a2f83e2850027456039e833c3b48b34a48576b60ec8e19bc78b2f8fb'
PINS={'prepare_guest_run_v4.py':'a80b883a2cda4d9c1a3f466cacc107f057cac82d0ee1f609cea7a1a205769e61','al2023_output_fixture_runner_v3.py':'e97e3bb3b3b7910c637ca6e6229f7c86d25d0cb2b0fc5565b8c446d59cb06219','fixture-plan-r4.json':'06beed1540d212f067ca3b0f8faec8b7ce6b92ffc799fe18e6971a983a3b4ad2'}
def need(ok,code):
 if not ok:raise ValueError(code)
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def safe(root,p):
 p=Path(p);p=p if p.is_absolute() else root/p;need('..' not in p.parts,'TRAVERSAL');need(p.is_relative_to(root/'evidence/qualification') or p.is_relative_to(root/'evidence/build'),'PATH_SCOPE');q=Path(p.anchor)
 for part in p.parts[1:]:q/=part;need(not q.is_symlink(),'SYMLINK')
 return p
def create(p,data):
 with p.open('xb') as f:f.write(data);f.flush();os.fsync(f.fileno())
def renew(root,elf,package,freeze,destination):
 templates=root/'evidence/qualification/output-linux-functional-v1'
 config_path=root/'config/campaign.json';need(sha(config_path)=='68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da','AWS_CONFIG_CHANGED');config=json.loads(config_path.read_bytes());need(config['local_archive_cache']['min_free_bytes']==48*1024**3,'AWS_CACHE_FLOOR_CHANGED')
 for name,h in PINS.items():need(sha(templates/name)==h,'TEMPLATE_CHANGED:'+name)
 elf=safe(root,elf);package=safe(root,package);freeze=safe(root,freeze);destination=safe(root,destination);need(destination.parent==root/'evidence/qualification/output-linux-renewal-safeids-v1' and not destination.exists(),'DESTINATION_SCOPE_OR_EXISTS')
 f=json.loads(freeze.read_bytes());need(f['source_candidate_manifest_sha256']==NEW_SOURCE,'SOURCE_FREEZE_CHANGED');build_path=safe(root,package/'build-manifest.json');zip_path=safe(root,package/'worker.zip');build=json.loads(build_path.read_bytes());elf_sha=sha(elf);package_sha=sha(zip_path);build_sha=sha(build_path);freeze_sha=sha(freeze)
 need(build['source_freeze_sha256']==freeze_sha and build['package_sha256']==package_sha,'BUILD_CONTEXT_CHANGED');need(elf_sha!=OLD_ELF,'OLD_WORKER_FORBIDDEN')
 with elf.open('rb') as stream:header=stream.read(20)
 need(header[:5]==b'\x7fELF\x02' and header[18:20]==b'\x3e\x00','X86_ELF_REQUIRED')
 with zipfile.ZipFile(zip_path) as z:need(hashlib.sha256(z.read('bootstrap')).hexdigest()==elf_sha,'PACKAGE_ELF_CHANGED')
 mapping={OLD_ELF:elf_sha,OLD_PACKAGE:package_sha,OLD_SOURCE:NEW_SOURCE,OLD_FREEZE:freeze_sha,OLD_BUILD:build_sha}
 plan=(templates/'fixture-plan-r4.json').read_text()
 for a,b in mapping.items():plan=plan.replace(a,b)
 plan_obj=json.loads(plan);need(len(plan_obj['cases'])==6 and len(plan_obj['negative_cases'])==5,'CASE_SCOPE_CHANGED');plan_sha=hashlib.sha256(plan.encode()).hexdigest()
 runner=(templates/'al2023_output_fixture_runner_v3.py').read_text()
 for a,b in mapping.items():runner=runner.replace(a,b)
 runner=runner.replace("req['attempt_id']='linux-negative-'+name", "safe_id='linux-negative-'+name.replace('_','-')\n        req['attempt_id']=safe_id").replace("req['artifact_prefix'].rsplit('/',1)[0]+'/linux-negative-'+name", "req['artifact_prefix'].rsplit('/',1)[0]+'/'+safe_id").replace("'request_id':'linux-negative-'+name", "'request_id':safe_id")
 runner=runner.replace(PINS['fixture-plan-r4.json'],plan_sha).replace('from __future__ import annotations', 'from __future__ import annotations\nimport sys\nsys.dont_write_bytecode = True');runner_sha=hashlib.sha256(runner.encode()).hexdigest()
 prep=(templates/'prepare_guest_run_v4.py').read_text().replace('CAPTURE=HERE.parents[2]', 'CAPTURE=HERE.parents[3]')
 prep=prep.replace('MIN_FREE=48*1024**3', 'MIN_FREE=32*1024**3').replace('HOST_FREE_SPACE_BELOW_48_GIB', 'LOCAL_VM_FREE_SPACE_BELOW_32_GIB').replace('HOST_FREE_SPACE_DROPPED_BELOW_48_GIB', 'LOCAL_VM_FREE_SPACE_DROPPED_BELOW_32_GIB')
 for a,b in mapping.items():prep=prep.replace(a,b)
 prep=prep.replace(PINS['fixture-plan-r4.json'],plan_sha).replace(PINS['al2023_output_fixture_runner_v3.py'],runner_sha)
 # Source mounts remain readonly. Disable bytecode before compatibility imports.
 runner=runner.replace('import argparse, copy,', 'import argparse, copy,')
 need('readonly=on' in prep and '-nic none' in prep,'GUEST_ISOLATION_CHANGED')
 destination.mkdir()
 for name,data in [('fixture-plan-r6.json',plan.encode()),('al2023_output_fixture_runner_r6.py',runner.encode()),('prepare_guest_run_r6.py',prep.encode())]:create(destination/name,data)
 result={'status':'PREPARED_NOT_EXECUTED','source_manifest_sha256':NEW_SOURCE,'source_freeze_sha256':freeze_sha,'build_manifest_sha256':build_sha,'elf_sha256':elf_sha,'package_sha256':package_sha,'template_pins':PINS,'files':{p.name:sha(p) for p in destination.iterdir()},'local_vm_preparation_policy':{'status':'ROOT_ENGINEERING_DECISION_LOCAL_ONLY','min_free_bytes':32*1024**3,'aws_dispatch_allowed':False,'aws_archive_cache_floor_bytes':48*1024**3,'host_guard_changed':False},'local_t_witness':'NOT_RUN_SEPARATE_REQUIRED','aws_invocations':0,'vm_launches':0};create(destination/'renewal.json',(json.dumps(result,indent=2,sort_keys=True)+'\n').encode());return result
def main():
 p=argparse.ArgumentParser()
 for n in ('root','elf','package-root','source-freeze','destination'):p.add_argument('--'+n,type=Path,required=True)
 a=p.parse_args();print(json.dumps(renew(a.root.absolute(),a.elf,a.package_root,a.source_freeze,a.destination),sort_keys=True))
if __name__=='__main__':main()
