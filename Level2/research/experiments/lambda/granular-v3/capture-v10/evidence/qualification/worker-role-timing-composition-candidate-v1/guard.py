"""Scoped proof writes and a narrow native campaign-lock acquisition window."""
import os,sys
from pathlib import Path
_LOCK_OPEN=False
_ROOT=None

def canonical_path(path):
 path=Path(path).absolute()
 if '..' in path.parts:raise RuntimeError('PROJECTION_TRAVERSAL_DENIED')
 current=Path(path.anchor)
 for part in path.parts[1:]:
  current/=part
  if current.is_symlink():raise RuntimeError('PROJECTION_SYMLINK_DENIED')
 return path

def install_guard(root,output):
 global _ROOT
 _ROOT=canonical_path(root);output=canonical_path(output);lock=_ROOT/'evidence/locks/campaign.lock'
 def guard(event,args):
  if event in ('socket.connect','subprocess.Popen','os.system'):raise RuntimeError('PROJECTION_EXTERNAL_BOUNDARY_DENIED')
  if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
   path=Path(os.fsdecode(args[0])).absolute()
   if path.is_relative_to(_ROOT):
    relative=path.relative_to(_ROOT)
    if set(relative.parts)&{'reserve','sealed-reserve','confirmation'} or str(relative) in ('evidence/raw/reserve.jsonl','evidence/raw/confirmation.jsonl'):raise RuntimeError('PROJECTION_PROTECTED_CONTENT_DENIED')
    mode,flags=args[1:3];writing=(isinstance(mode,str) and any(c in mode for c in ('w','a','+','x'))) or bool(flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC))
    if writing:
     canonical_path(path)
     if not path.is_relative_to(output) and not (_LOCK_OPEN and path==lock and flags&os.O_APPEND and not flags&os.O_TRUNC):raise RuntimeError('PROJECTION_ACTIVE_WRITE_DENIED')
 sys.addaudithook(guard)

def locked_entry(root,main):
 from actions import campaign_lock
 global _LOCK_OPEN
 root=canonical_path(root)
 if root!=_ROOT:raise RuntimeError('LOCK_ROOT_CHANGED')
 manager=campaign_lock(root)
 try:
  _LOCK_OPEN=True;manager.__enter__()
 finally:_LOCK_OPEN=False
 try:return main()
 finally:manager.__exit__(None,None,None)
