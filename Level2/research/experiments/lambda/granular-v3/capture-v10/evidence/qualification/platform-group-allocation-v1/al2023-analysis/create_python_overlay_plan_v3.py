#!/usr/bin/env python3
"""Create a selected, immutable path plan for an AL2023 Python overlay."""
from __future__ import annotations
import argparse,json
from pathlib import Path,PurePosixPath

ROOT=Path(__file__).resolve().parent

def main():
 ap=argparse.ArgumentParser(description=__doc__)
 ap.add_argument('--base-inventory',type=Path,required=True);ap.add_argument('--donor-inventory',type=Path,required=True);ap.add_argument('--dependency-report',type=Path,required=True);ap.add_argument('--donor-recovery',type=Path,required=True);ap.add_argument('--base-recovery',type=Path,required=True);ap.add_argument('--output',type=Path,required=True)
 a=ap.parse_args();out=a.output.expanduser().absolute()
 if out.exists() or out.is_symlink():raise FileExistsError('refusing to overwrite '+str(out))
 base=json.loads(a.base_inventory.read_text());donor=json.loads(a.donor_inventory.read_text());deps=json.loads(a.dependency_report.read_text());dr=json.loads(a.donor_recovery.read_text());br=json.loads(a.base_recovery.read_text())
 if base.get('image_name')!='provided-al2023' or donor.get('image_name')!='python312':raise ValueError('wrong inventory roles')
 if deps.get('donor_archive_sha256')!=dr['verification']['archive_sha256'] or deps.get('base_image_reference')!=br['image_reference']:raise ValueError('dependency report does not bind both recovery inputs')
 if deps.get('missing_from_base_and_python_prefix'):raise ValueError('unresolved DT_NEEDED libraries; cannot prepare overlay')
 if any(x in deps.get('donor_python_prefix_dependencies_to_consider',[]) for x in ('libc.so.6','libm.so.6','libpthread.so.0','libdl.so.2','ld-linux-x86-64.so.2','libssl.so.3','libcrypto.so.3')):raise ValueError('core library would be supplied from donor; refusing overlay')
 rows=donor['selected_member_rows']; base_rows=base['selected_member_rows']
 if donor.get('legacy_layer_order_source')!='manifest.json Layers array' or base.get('legacy_layer_order_source')!='manifest.json Layers array':raise ValueError('manifest-ordered v3 inventories required')
 def effective_var_lang(all_rows):
  state={}
  for r in sorted(all_rows,key=lambda x:x['layer_index']):
   p=r['path']
   if p.startswith('!UNSAFE!'):raise ValueError('unsafe member path in image inventory')
   name=PurePosixPath(p).name;parent=str(PurePosixPath(p).parent)
   if name=='.wh..wh..opq' and (parent in ('.','var','var/lang') or parent.startswith('var/lang/')):
    prefix=('var/' if parent=='.' else parent+'/');state={k:v for k,v in state.items() if not k.startswith(prefix)};continue
   if name.startswith('.wh.') and (parent in ('.','var') or parent=='var/lang' or parent.startswith('var/lang/')):
    victim=(parent+'/' if parent!='.' else '')+name[4:];state={k:v for k,v in state.items() if k!=victim and not k.startswith(victim+'/')};continue
   if p=='var/lang' or p.startswith('var/lang/'):state[p]=r
  return state
 donor_effective=effective_var_lang(rows);base_effective=effective_var_lang(base_rows)
 if any(p.startswith('var/lang/') for p in base_effective):raise ValueError('base /var/lang contains entries; mount would obscure image data')
 by_path={}
 sonames=set(deps['donor_python_prefix_dependencies_to_consider'])|{'libpython3.12.so.1.0'}
 for p,r in donor_effective.items():
  if p=='var/lang/bin/python3.12':by_path[p]=r
  elif p.startswith('var/lang/lib/python3.12/'):
   rel=PurePosixPath(p).relative_to('var/lang/lib/python3.12')
   excluded_roots={'config-3.12-x86_64-linux-gnu','site-packages','test','idlelib','ensurepip','tkinter','turtle','turtledemo','pydoc_data','lib2to3','venv','distutils'}
   if ('__pycache__' not in rel.parts and not p.endswith('.pyc')
       and not any(part in excluded_roots or part.startswith('test_') for part in rel.parts)):
    by_path[p]=r
  elif p.startswith('var/lang/lib/') and p.count('/')==3:
   name=PurePosixPath(p).name
   if any(name==soname or name.startswith(soname+'.') for soname in sonames):by_path[p]=r
 # Validate each selected link target remains inside and resolves through selected entries.
 selected_paths=set(by_path)
 def target_path(path,link):
  if not link or link.startswith('/') or '\\' in link:raise ValueError('unsafe absolute or malformed symlink: '+path)
  parts=list(PurePosixPath(path).parent.parts)
  for part in PurePosixPath(link).parts:
   if part in ('','.'):continue
   if part=='..':
    if len(parts)<=2:raise ValueError('symlink escapes /var/lang: '+path)
    parts.pop()
   else:parts.append(part)
  if parts[:2]!=['var','lang']:raise ValueError('symlink target outside /var/lang: '+path)
  return '/'.join(parts)
 links={p:target_path(p,r.get('linkname')) for p,r in by_path.items() if r['type']=='symlink'}
 for path in links:
  seen=set();cur=path
  for _ in range(40):
   if cur in seen:raise ValueError('symlink cycle: '+path)
   seen.add(cur)
   if cur not in links:break
   cur=links[cur]
  else:raise ValueError('symlink chain exceeds 40: '+path)
  if cur not in selected_paths:raise ValueError('selected symlink target not in overlay: '+path+' -> '+cur)
 selected=[]
 for p,r in sorted(by_path.items()):
  if r['type'] not in ('file','directory','symlink'):raise ValueError('unsupported selected member type: '+p)
  selected.append({'source_path':p,'overlay_path':str(PurePosixPath(p).relative_to('var/lang')),'source_layer_index':r['layer_index'],'type':r['type'],'mode':r['mode'],'bytes':r['size'],'linkname':r.get('linkname')})
 required_paths=['var/lang/bin/python3.12','var/lang/lib/libpython3.12.so.1.0','var/lang/lib/python3.12/ssl.py','var/lang/lib/python3.12/lib-dynload/_ssl.cpython-312-x86_64-linux-gnu.so']
 missing=[p for p in required_paths if p not in by_path]
 if missing:raise ValueError('required runtime paths missing: '+repr(missing))
 if any(p.startswith('var/lang/') for p in base_effective):raise ValueError('base already has selected /var/lang content; overlay may obscure image data')
 total=sum(x['bytes'] for x in selected if x['type']=='file')
 if total>512*1024*1024:raise ValueError('selected overlay expanded bytes exceed 160 MiB')
 forbidden=['lib64/','usr/lib64/','lib/ld-linux','lib/libc','lib/libm','lib/libpthread','lib/libdl','libssl','libcrypto','etc/pki/','etc/ssl/','var/lang/include/','var/lang/share/','var/lang/bin/pip','__pycache__/','.pyc']
 data={'schema_version':1,'status':'SELECTED_OVERLAY_PLAN_READY_FOR_REVIEW','scope':'effective selected donor /var/lang Python runtime paths only; manifest order and OCI whiteout semantics applied; no extraction, image load, container, or VM execution','base_image_reference':br['image_reference'],'base_platform_manifest_digest':br['verification']['selected_platform_manifest_digest'],'base_config_sha256':br['verification']['config_sha256'],'base_archive_sha256':br['verification']['archive_sha256'],'donor_image_reference':dr['image_reference'],'donor_platform_manifest_digest':dr['verification']['selected_platform_manifest_digest'],'donor_config_sha256':dr['verification']['config_sha256'],'donor_archive_sha256':dr['verification']['archive_sha256'],'donor_layer_diff_ids':dr['verification']['layers'],'base_has_no_var_lang_entries':True,'mount_target':'/var/lang','python_executable':'/var/lang/bin/python3.12','runtime_environment':{'PYTHONHOME':'/var/lang','PYTHONPATH':'/sources/python','PYTHONDONTWRITEBYTECODE':'1','LD_LIBRARY_PATH':'/var/lang/lib','SSL_CERT_FILE':'<resolve and hash the base image CA bundle before fixture run>'},'selected_entry_count':len(selected),'selected_regular_file_count':sum(x['type']=='file' for x in selected),'selected_symlink_count':sum(x['type']=='symlink' for x in selected),'selected_directory_count':sum(x['type']=='directory' for x in selected),'declared_file_bytes':total,'legacy_layer_order_source':'manifest.json Layers array','selected_entries':selected,'dependency_evidence':{'needed_sonames':deps['needed_sonames'],'base_available_names':sorted(set(deps['needed_sonames'])-set(deps['donor_python_prefix_dependencies_to_consider'])),'donor_python_prefix_dependencies':deps['donor_python_prefix_dependencies_to_consider'],'unresolved':deps['missing_from_base_and_python_prefix']},'explicit_exclusions':forbidden+['var/lang/lib/python3.12/config-3.12-x86_64-linux-gnu/','var/lang/lib/python3.12/site-packages/','stdlib test/development-only roots: test, idlelib, ensurepip, tkinter, turtle, turtledemo, pydoc_data, lib2to3, venv, distutils','all __pycache__ directories and .pyc files'],'exclusion_policy':'For this stdlib-only harness, retain Python source modules and all lib-dynload extensions while omitting build config/object files, third-party site packages, development tools, and bytecode cache. Never include donor /lib64, /usr/lib64, /etc/pki, /etc/ssl, system loader, glibc, OpenSSL, CA material, headers, pip, or bytecode cache. Required missing non-core shared libraries must be drawn only from donor /var/lang/lib and remain separately listed.','post-extraction_requirements':['Hash every extracted regular file and record mode, size, source layer, and link targets against this plan.','Inspect symlink chains; no link may escape /var/lang.','Use a read-only bind mount at /var/lang over the base image only after confirming the base has no /var/lang entries.','In exact base image, check getconf GNU_LIBC_VERSION; Python -VV; ssl.OPENSSL_VERSION; ssl.get_default_verify_paths(); import every required fixture module; verify target CA bundle path/hash/certificate count and TLS hostname validation.','If any DT_NEEDED or symbol-version requirement fails, classify as incompatible; do not copy donor glibc/OpenSSL/CA.'], 'limitations':['ELF DT_NEEDED names are satisfied by name inventory, not yet runtime-loaded against AL2023.','No library symbol-version compatibility has been proven.','Python importer and TLS checks remain pending.']}
 out.parent.mkdir(parents=True,exist_ok=True)
 with out.open('x',encoding='utf-8') as f:json.dump(data,f,indent=2,sort_keys=True);f.write('\n')
 print(json.dumps({'status':data['status'],'entries':len(selected),'regular_files':data['selected_regular_file_count'],'declared_file_bytes':total,'legacy_layer_order_source':'manifest.json Layers array','output':str(out)},sort_keys=True))
if __name__=='__main__':main()
