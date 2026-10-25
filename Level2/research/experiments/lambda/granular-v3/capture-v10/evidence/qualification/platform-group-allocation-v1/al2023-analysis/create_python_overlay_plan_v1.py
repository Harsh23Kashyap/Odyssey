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
 rows=donor['selected_member_rows']; by_path={}
 for r in rows:
  p=r['path']
  if not p.startswith('var/lang/'):continue
  if r['whiteout']:raise ValueError('whiteout in donor Python prefix requires explicit overlay semantics')
  if p.startswith('var/lang/bin/'):
   if p not in ('var/lang/bin/python3.12',):continue
  elif p.startswith('var/lang/lib/python3.12/'):
   if '/__pycache__/' in p or p.endswith('.pyc'):continue
  elif p.startswith('var/lang/lib/') and p.count('/')==3:
   name=PurePosixPath(p).name
   wanted={'libpython3.12.so.1.0','libgdbm.so.6','libgdbm_compat.so.4','libcrypt.so.2'}
   sonames=set(deps['donor_python_prefix_dependencies_to_consider'])|{'libpython3.12.so.1.0'}
   if not any(name==s or name.startswith(s+'.') for s in sonames):continue
  else: continue
  prev=by_path.get(p)
  if prev is not None and prev['layer_index']!=r['layer_index']:
   raise ValueError('duplicate selected path across layers; manual whiteout review needed: '+p)
  by_path[p]=r
 selected=[]
 for p,r in sorted(by_path.items()):
  if r['type'] not in ('file','directory','symlink'):raise ValueError('unsupported selected member type: '+p)
  target=r.get('linkname')
  if r['type']=='symlink':
   if not target or target.startswith('/') or '\\' in target:raise ValueError('unsafe selected symlink '+p)
   resolved=PurePosixPath('var/lang') / PurePosixPath(p).parent.relative_to('var/lang') / PurePosixPath(target)
   parts=[]
   for part in resolved.parts:
    if part in ('','.'):continue
    if part=='..':
     if not parts:raise ValueError('symlink escapes selected root: '+p)
     parts.pop()
    else:parts.append(part)
   if not parts or parts[0]!='var':raise ValueError('symlink resolves outside /var/lang: '+p)
  selected.append({'source_path':p,'overlay_path':str(PurePosixPath(p).relative_to('var/lang')),'source_layer_index':r['layer_index'],'type':r['type'],'mode':r['mode'],'bytes':r['size'],'linkname':target})
 required_paths=['var/lang/bin/python3.12','var/lang/lib/libpython3.12.so.1.0','var/lang/lib/python3.12/ssl.py','var/lang/lib/python3.12/lib-dynload/_ssl.cpython-312-x86_64-linux-gnu.so']
 missing=[p for p in required_paths if p not in by_path]
 if missing:raise ValueError('required runtime paths missing: '+repr(missing))
 if any(r['path'].startswith('var/lang/') for r in base['selected_member_rows']):raise ValueError('base already has selected /var/lang content; overlay may obscure image data')
 total=sum(x['bytes'] for x in selected if x['type']=='file')
 if total>160*1024*1024:raise ValueError('selected overlay expanded bytes exceed 160 MiB')
 forbidden=['lib64/','usr/lib64/','lib/ld-linux','lib/libc','lib/libm','lib/libpthread','lib/libdl','libssl','libcrypto','etc/pki/','etc/ssl/','var/lang/include/','var/lang/share/','var/lang/bin/pip','__pycache__/','.pyc']
 data={'schema_version':1,'status':'SELECTED_OVERLAY_PLAN_READY_FOR_REVIEW','scope':'selected donor /var/lang Python runtime paths only; no extraction, image load, container, or VM execution','base_image_reference':br['image_reference'],'base_platform_manifest_digest':br['verification']['selected_platform_manifest_digest'],'base_config_sha256':br['verification']['config_sha256'],'base_archive_sha256':br['verification']['archive_sha256'],'donor_image_reference':dr['image_reference'],'donor_platform_manifest_digest':dr['verification']['selected_platform_manifest_digest'],'donor_config_sha256':dr['verification']['config_sha256'],'donor_archive_sha256':dr['verification']['archive_sha256'],'donor_layer_diff_ids':dr['verification']['layers'],'base_has_no_var_lang_entries':True,'mount_target':'/var/lang','python_executable':'/var/lang/bin/python3.12','runtime_environment':{'PYTHONHOME':'/var/lang','PYTHONPATH':'/sources/python','PYTHONDONTWRITEBYTECODE':'1','LD_LIBRARY_PATH':'/var/lang/lib','SSL_CERT_FILE':'<resolve and hash the base image CA bundle before fixture run>'},'selected_entry_count':len(selected),'selected_regular_file_count':sum(x['type']=='file' for x in selected),'selected_symlink_count':sum(x['type']=='symlink' for x in selected),'selected_directory_count':sum(x['type']=='directory' for x in selected),'declared_file_bytes':total,'selected_entries':selected,'dependency_evidence':{'needed_sonames':deps['needed_sonames'],'base_available_names':sorted(set(deps['needed_sonames'])-set(deps['donor_python_prefix_dependencies_to_consider'])),'donor_python_prefix_dependencies':deps['donor_python_prefix_dependencies_to_consider'],'unresolved':deps['missing_from_base_and_python_prefix']},'explicit_exclusions':forbidden,'exclusion_policy':'Never include donor /lib64, /usr/lib64, /etc/pki, /etc/ssl, system loader, glibc, OpenSSL, CA material, headers, pip, or bytecode cache. Required missing non-core shared libraries must be drawn only from donor /var/lang/lib and remain separately listed.','post-extraction_requirements':['Hash every extracted regular file and record mode, size, source layer, and link targets against this plan.','Inspect symlink chains; no link may escape /var/lang.','Use a read-only bind mount at /var/lang over the base image only after confirming the base has no /var/lang entries.','In exact base image, check getconf GNU_LIBC_VERSION; Python -VV; ssl.OPENSSL_VERSION; ssl.get_default_verify_paths(); import every required fixture module; verify target CA bundle path/hash/certificate count and TLS hostname validation.','If any DT_NEEDED or symbol-version requirement fails, classify as incompatible; do not copy donor glibc/OpenSSL/CA.'], 'limitations':['ELF DT_NEEDED names are satisfied by name inventory, not yet runtime-loaded against AL2023.','No library symbol-version compatibility has been proven.','Python importer and TLS checks remain pending.']}
 out.parent.mkdir(parents=True,exist_ok=True)
 with out.open('x',encoding='utf-8') as f:json.dump(data,f,indent=2,sort_keys=True);f.write('\n')
 print(json.dumps({'status':data['status'],'entries':len(selected),'regular_files':data['selected_regular_file_count'],'declared_file_bytes':total,'output':str(out)},sort_keys=True))
if __name__=='__main__':main()
