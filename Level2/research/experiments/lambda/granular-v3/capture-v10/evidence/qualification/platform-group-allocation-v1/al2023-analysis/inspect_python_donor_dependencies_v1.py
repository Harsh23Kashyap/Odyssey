#!/usr/bin/env python3
"""Inspect ELF dependencies of selected Python donor files via bounded temp copies."""
from __future__ import annotations
import argparse, hashlib, json, re, subprocess, tarfile, tempfile
from pathlib import Path, PurePosixPath
MAX_ARCHIVE=512*1024*1024; MAX_ONE=64*1024*1024; MAX_TOTAL=160*1024*1024
CORE={'libc.so.6','libm.so.6','libpthread.so.0','libdl.so.2','librt.so.1','ld-linux-x86-64.so.2','libssl.so.3','libcrypto.so.3'}
def norm(n):
 while n.startswith('./'): n=n[2:]
 return n

def sha(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()

def inspect(archive, receipt, donor_inventory, base_inventory, objdump):
 if archive.stat().st_size>MAX_ARCHIVE: raise ValueError('archive exceeds cap')
 if receipt.get('status')!='VERIFIED_DAEMONLESS_PINNED_IMAGE_ARCHIVE' or receipt['verification']['archive_sha256']!=sha(archive): raise ValueError('donor archive identity mismatch')
 if donor_inventory.get('archive_sha256')!=sha(archive) or base_inventory.get('image_name')!='provided-al2023': raise ValueError('member inventory does not bind archive/base')
 donor_rows=donor_inventory['selected_member_rows']; base_rows=base_inventory['selected_member_rows']
 base_system={Path(r['path']).name for r in base_rows if r['path'].startswith(('lib/','lib64/','usr/lib/','usr/lib64/')) and r['type'] in ('file','symlink')}
 base_system.update({'ld-linux-x86-64.so.2'})
 selected=[]
 for r in donor_rows:
  p=r['path']
  if r['type']!='file': continue
  if p=='var/lang/bin/python3.12' or p=='var/lang/lib/libpython3.12.so.1.0' or (p.startswith('var/lang/lib/') and (p.count('/')==3 and '.so' in Path(p).name or '/lib-dynload/' in p and p.endswith('.so'))):
   selected.append(p)
 selected=sorted(set(selected))
 total=0; results=[]
 with tempfile.TemporaryDirectory(prefix='al2023-python-elf-') as td:
  temp=Path(td); target={p:temp/f'{i:05d}.elf' for i,p in enumerate(selected)}; wanted=set(selected)
  with tarfile.open(archive,mode='r|*') as outer:
   for m in outer:
    if not m.isfile() or not m.name.endswith('/layer.tar'): continue
    f=outer.extractfile(m)
    if f is None: raise ValueError('cannot read donor layer stream')
    with tarfile.open(fileobj=f,mode='r|') as inner:
     for item in inner:
      path=norm(item.name)
      if path not in wanted or not item.isfile(): continue
      if item.size>MAX_ONE: raise ValueError('one selected ELF exceeds 64 MiB cap')
      total+=item.size
      if total>MAX_TOTAL: raise ValueError('selected ELF extraction exceeds 160 MiB temp cap')
      src=inner.extractfile(item)
      if src is None: raise ValueError('cannot read selected ELF')
      out=target[path]
      with out.open('xb') as w:
       while True:
        block=src.read(1024*1024)
        if not block:break
        w.write(block)
      wanted.remove(path)
     while f.read(1024*1024):pass
  if wanted: raise ValueError('selected donor ELF path missing from layers: '+','.join(sorted(wanted)[:10]))
  for path in selected:
   p=target[path]
   result=subprocess.run([objdump,'-p',str(p)],capture_output=True,text=True,timeout=30,check=False)
   if result.returncode: raise RuntimeError('objdump failed for '+path)
   needed=re.findall(r'^\s*NEEDED\s+(\S+)',result.stdout,re.M)
   soname=re.search(r'^\s*SONAME\s+(\S+)',result.stdout,re.M)
   results.append({'path':path,'bytes':p.stat().st_size,'sha256':sha(p),'needed':needed,'soname':soname.group(1) if soname else None})
 donor_lib_sonames={Path(r['path']).name for r in donor_rows if r['path'].startswith('var/lang/lib/') and r['path'].count('/')==3 and '.so' in Path(r['path']).name and r['type'] in ('file','symlink')}
 needed=sorted({n for r in results for n in r['needed']})
 missing=[n for n in needed if n not in base_system and n not in donor_lib_sonames]
 donor_fallback=[n for n in needed if n not in base_system and n in donor_lib_sonames and n not in CORE]
 core_from_donor=[n for n in needed if n not in base_system and n in donor_lib_sonames and n in CORE]
 return {'schema_version':1,'status':'DONOR_ELF_DEPENDENCIES_INVENTORIED','scope':'selected donor ELF files copied only to a bounded temporary directory for objdump metadata; no image rootfs extraction or execution','image_reference':receipt['image_reference'],'donor_archive_sha256':receipt['verification']['archive_sha256'],'base_image_reference':None,'selected_elf_files':results,'selected_elf_bytes_copied_to_temporary_directory':total,'base_available_library_filenames':sorted(base_system),'donor_var_lang_library_filenames':sorted(donor_lib_sonames),'needed_sonames':needed,'missing_from_base_and_python_prefix':missing,'donor_python_prefix_dependencies_to_consider':donor_fallback,'core_libs_not_to_replace':sorted(CORE),'core_dependencies_donor_would_supply_if_needed':core_from_donor,'interpretation':'Only donor libraries under /var/lang/lib may be considered for a Python overlay. Do not bring donor libc, loader, libssl, libcrypto, /usr/lib64, /lib64, or CA trust files into the target. Any unresolved NEEDED entry is a compatibility failure, not a reason to copy AL2023 system libraries from donor.'}

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--archive',type=Path,required=True);ap.add_argument('--recovery-receipt',type=Path,required=True);ap.add_argument('--donor-inventory',type=Path,required=True);ap.add_argument('--base-inventory',type=Path,required=True);ap.add_argument('--objdump',default='objdump');ap.add_argument('--output',type=Path,required=True);a=ap.parse_args()
 out=a.output.expanduser().absolute()
 if out.exists() or out.is_symlink():raise FileExistsError('refusing to overwrite '+str(out))
 data=inspect(a.archive,json.loads(a.recovery_receipt.read_text()),json.loads(a.donor_inventory.read_text()),json.loads(a.base_inventory.read_text()),a.objdump)
 data['base_image_reference']=json.loads(Path(__file__).with_name('images').joinpath('provided-al2023-linux-amd64-v1-recovery.json').read_text())['image_reference']
 out.parent.mkdir(parents=True,exist_ok=True)
 with out.open('x') as f:json.dump(data,f,indent=2,sort_keys=True);f.write('\n')
 print(json.dumps({'status':data['status'],'elf_count':len(data['selected_elf_files']),'needed_sonames':data['needed_sonames'],'unresolved':data['missing_from_base_and_python_prefix'],'donor_fallback':data['donor_python_prefix_dependencies_to_consider']},sort_keys=True))
if __name__=='__main__':main()
