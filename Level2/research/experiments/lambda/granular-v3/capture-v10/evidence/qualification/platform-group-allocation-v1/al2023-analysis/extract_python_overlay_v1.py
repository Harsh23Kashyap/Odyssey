#!/usr/bin/env python3
"""Extract only the exact selected /var/lang overlay plan from a verified image archive."""
from __future__ import annotations
import argparse,hashlib,json,os,shutil,tarfile
from pathlib import Path,PurePosixPath
MAX_ARCHIVE=512*1024*1024;MAX_OVERLAY_BYTES=64*1024*1024;MAX_FILES=1000;MAX_MEMBER=64*1024*1024;MAX_MANIFEST=2*1024*1024

def sha_file(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def digest(data):return hashlib.sha256(data).hexdigest()
def ensure_relative(path):
 p=PurePosixPath(path)
 if p.is_absolute() or not p.parts or '..' in p.parts or '\\' in path:raise ValueError('unsafe overlay path '+path)
 return p
def safe_dirs(root,path):
 current=root
 for part in path.parts[:-1]:
  current=current/part
  if current.exists() or current.is_symlink():
   if current.is_symlink() or not current.is_dir():raise ValueError('unsafe non-directory path component')
  else:current.mkdir(mode=0o755)
 return current/path.name
def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--archive',type=Path,required=True);ap.add_argument('--recovery-receipt',type=Path,required=True);ap.add_argument('--overlay-plan',type=Path,required=True);ap.add_argument('--output-dir',type=Path,required=True);ap.add_argument('--image-name',choices=('python312',),required=True);a=ap.parse_args()
 archive=a.archive.expanduser().resolve();receipt=json.loads(a.recovery_receipt.read_text());plan=json.loads(a.overlay_plan.read_text())
 if archive.stat().st_size>MAX_ARCHIVE:raise ValueError('archive exceeds 512 MiB cap')
 rec=receipt['verification']
 if receipt.get('status')!='VERIFIED_DAEMONLESS_PINNED_IMAGE_ARCHIVE' or rec.get('archive_sha256')!=sha_file(archive) or rec.get('archive_bytes')!=archive.stat().st_size:raise ValueError('donor archive does not match verified receipt')
 if plan.get('status')!='SELECTED_OVERLAY_PLAN_READY_FOR_REVIEW' or plan.get('donor_archive_sha256')!=rec['archive_sha256'] or plan.get('donor_image_reference')!=receipt.get('image_reference'):raise ValueError('overlay plan does not bind donor archive')
 if plan.get('base_has_no_var_lang_entries') is not True or plan.get('mount_target')!='/var/lang':raise ValueError('overlay target safety precondition is absent')
 entries=plan.get('selected_entries');
 if not isinstance(entries,list) or len(entries)>MAX_FILES:raise ValueError('selected entry count exceeds cap')
 expected={}
 file_total=0
 for row in entries:
  rel=ensure_relative(row.get('overlay_path',''));src=row.get('source_path','')
  if not src.startswith('var/lang/') or str(PurePosixPath(src).relative_to('var/lang'))!=str(rel):raise ValueError('source/overlay path mismatch')
  if row.get('type') not in ('file','directory'):raise ValueError('v1 extractor accepts regular files/directories only')
  key=(row.get('source_layer_index'),src)
  if key in expected:raise ValueError('duplicate source entry in overlay plan')
  expected[key]=row
  if row['type']=='file':
   size=row.get('bytes')
   if type(size) is not int or size<0 or size>MAX_MEMBER:raise ValueError('invalid or oversized selected member')
   file_total+=size
 if file_total>MAX_OVERLAY_BYTES:raise ValueError('selected overlay exceeds 64 MiB cap')
 out=a.output_dir.expanduser().absolute()
 if out.exists() or out.is_symlink():raise FileExistsError('refusing to overwrite '+str(out))
 out.parent.mkdir(parents=True,exist_ok=True)
 plan_sha=sha_file(a.overlay_plan)
 # The recovery receipt already fixes the exact manifest layer list and order.
 layer_paths=[x['archive_member'] for x in rec['layers']]
 if plan.get('donor_layer_diff_ids')!=rec.get('layers'):raise ValueError('overlay plan diff-id binding differs from recovery receipt')
 if len(layer_paths)!=len(rec['legacy_archive_manifest']['Layers']) or layer_paths!=rec['legacy_archive_manifest']['Layers']:raise ValueError('recovery receipt layer order mismatch')
 stage=out.with_name('.'+out.name+'.partial-'+str(os.getpid()))
 if stage.exists() or stage.is_symlink():raise FileExistsError('temporary extraction path exists')
 stage.mkdir(mode=0o755)
 stage.chmod(0o755)
 actual=[];found=set();total=0
 try:
  with tarfile.open(archive,mode='r|*') as outer:
   # The layer lookup is by the ordered legacy manifest path, never by outer tar encounter index.
   layer_index_by_name={name:i for i,name in enumerate(layer_paths)}
   seen_layers=set()
   for outer_member in outer:
    if not outer_member.isfile() or not outer_member.name.endswith('/layer.tar'):continue
    if outer_member.name not in layer_index_by_name:raise ValueError('unlisted outer layer member')
    layer_index=layer_index_by_name[outer_member.name]
    if outer_member.name in seen_layers:raise ValueError('duplicate outer layer member')
    seen_layers.add(outer_member.name)
    stream=outer.extractfile(outer_member)
    if stream is None:raise ValueError('cannot read layer')
    with tarfile.open(fileobj=stream,mode='r|') as layer:
     for member in layer:
      src=member.name
      while src.startswith('./'):src=src[2:]
      key=(layer_index,src)
      row=expected.get(key)
      if row is None:continue
      if key in found:raise ValueError('duplicate selected member in source layer')
      kind=row['type']
      if kind=='file' and not member.isfile():raise ValueError('planned regular file is not regular in archive')
      if kind=='directory' and not member.isdir():raise ValueError('planned directory type mismatch')
      if member.size!=row['bytes']:raise ValueError('selected member size differs from plan')
      rel=ensure_relative(row['overlay_path']);dest=safe_dirs(stage,rel)
      if kind=='directory':
       if dest.exists() or dest.is_symlink():
        if not dest.is_dir() or dest.is_symlink():raise ValueError('directory collision')
       else:dest.mkdir(mode=int(row['mode'],8)&0o777)
       dest.chmod(int(row['mode'],8)&0o777)
       actual.append({'path':str(rel),'type':'directory','mode':oct(int(row['mode'],8)&0o777),'bytes':0,'sha256':None,'source_layer_index':layer_index})
      else:
       if dest.exists() or dest.is_symlink():raise ValueError('file collision')
       f=layer.extractfile(member)
       if f is None:raise ValueError('cannot read selected file payload')
       h=hashlib.sha256();written=0
       with dest.open('xb') as output:
        while True:
         block=f.read(1024*1024)
         if not block:break
         written+=len(block);total+=len(block)
         if written>row['bytes'] or total>MAX_OVERLAY_BYTES:raise ValueError('selected data exceeded planned bounds')
         h.update(block);output.write(block)
       if written!=row['bytes']:raise ValueError('selected payload length mismatch')
       dest.chmod(int(row['mode'],8)&0o777)
       actual.append({'path':str(rel),'type':'file','mode':oct(int(row['mode'],8)&0o777),'bytes':written,'sha256':h.hexdigest(),'source_layer_index':layer_index})
      found.add(key)
    while stream.read(1024*1024):pass
  if seen_layers!=set(layer_paths):raise ValueError('not all manifest layers were scanned')
  if found!=set(expected):raise ValueError('selected entry set incomplete')
  actual.sort(key=lambda x:x['path'])
  manifest={'schema_version':1,'status':'SELECTED_PYTHON_OVERLAY_EXTRACTED_HASHED','image_reference':receipt['image_reference'],'donor_archive_sha256':rec['archive_sha256'],'donor_platform_manifest_digest':rec['selected_platform_manifest_digest'],'donor_config_sha256':rec['config_sha256'],'overlay_plan_sha256':plan_sha,'mount_target':'/var/lang','entries':actual,'entry_count':len(actual),'regular_file_count':sum(x['type']=='file' for x in actual),'declared_and_written_file_bytes':total,'extraction_policy':'only manifest-ordered selected entries; files and directories only; no donor loader, glibc, OpenSSL, CA trust, /lib64, /usr/lib64, headers, site-packages, bytecode cache or excluded tools'}
  manifest_path=stage/'overlay-files.sha256.json'
  with manifest_path.open('x') as f:json.dump(manifest,f,indent=2,sort_keys=True);f.write('\n')
  manifest_path.chmod(0o644)
  os.rename(stage,out)
  print(json.dumps({'status':manifest['status'],'output_dir':str(out),'entry_count':len(actual),'file_bytes':total,'manifest_sha256':sha_file(out/'overlay-files.sha256.json')},sort_keys=True))
 except BaseException:
  if stage.exists():shutil.rmtree(stage)
  raise
if __name__=='__main__':main()
