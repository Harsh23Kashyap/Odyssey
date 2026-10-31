"""Exact reviewed native lease/data functions; no activation or alternate fixture API."""
import contextlib,contextvars,fcntl,os,sys
from actions import campaign_lock
_KEY=object();_LOCK=campaign_lock;_LOCK_BODY=_LOCK.__wrapped__.__code__
_IO_CAP=contextvars.ContextVar('native_lease_io',default=None)
_IO_OWNER=contextvars.ContextVar('native_lease_owner',default=None)
_IO_KEY=object()
def need(ok,code):
 if not ok:raise ValueError(code)


@contextlib.contextmanager
def io_capability(paths=(),*,write=False,flock_fds=(),compile_body=None,mkdir_existing=()):
    caller=sys._getframe(1).f_back;need(caller is not None and caller.f_code in _TRUSTED_IO_CALLERS,'CAPSULE_IO_CAPABILITY_ISSUER_DENIED')
    cap={'_key':_IO_KEY,'owner':_IO_OWNER.get(),'paths':frozenset(str(p)for p in paths),'write':write,'flock_fds':frozenset(flock_fds),'compile_body':compile_body,'code':None,'mkdir_existing':frozenset(str(p)for p in mkdir_existing)};token=_IO_CAP.set(cap)
    try:yield cap
    finally:_IO_CAP.reset(token)


def data_value(value,depth=0):
    need(depth<=16,'CAPSULE_DATA_DEPTH')
    if value is None or type(value)in(bool,int,float,str,bytes):return value
    if type(value)in(tuple,list):return type(value)(data_value(v,depth+1)for v in value)
    if type(value)is dict:return {data_value(k,depth+1):data_value(v,depth+1)for k,v in value.items()}
    raise ValueError('CAPSULE_NON_DATA_ARGUMENT_OR_RESULT')


def assert_native_lock(root):
 try:
  with io_capability((root/'evidence/locks/campaign.lock',),write=True,mkdir_existing=(root/'evidence/locks',)):
   with _LOCK(root):pass
 except RuntimeError as error:
  need(str(error)=='ANOTHER_OPERATION_IS_ACTIVE','NATIVE_LOCK_PROBE_ERROR');return
 raise ValueError('NATIVE_OWNED_LOCK_REQUIRED')


class NativeLease:
    def __init__(self,key,root,manager):
        need(key is _KEY,'OPAQUE_NATIVE_LEASE');frame=getattr(getattr(manager,'gen',None),'gi_frame',None);need(frame is not None and frame.f_code is _LOCK_BODY,'GENUINE_NATIVE_LOCK_FRAME_REQUIRED');self.manager=manager;self.root=root;self.file=frame.f_locals['lock'];self.fd=self.file.fileno();st=os.fstat(self.fd);self.identity=(st.st_dev,st.st_ino);self.pid=os.getpid()
    def check(self):
        frame=getattr(self.manager.gen,'gi_frame',None);need(os.getpid()==self.pid and frame is not None and frame.f_code is _LOCK_BODY and frame.f_locals.get('lock')is self.file and not self.file.closed,'NATIVE_LEASE_RELEASED')
        st=os.fstat(self.fd);need((st.st_dev,st.st_ino)==self.identity,'NATIVE_LEASE_FD_CHANGED');assert_native_lock(self.root)
        # If a different owner acquired the lock after an unsupported manual
        # unlock, the original descriptor cannot silently borrow that ownership.
        try:
            with io_capability(flock_fds=(self.fd,)):fcntl.flock(self.fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise ValueError('NATIVE_LEASE_NOT_OWNER') from None

_TRUSTED_IO_CALLERS=frozenset((assert_native_lock.__code__,NativeLease.check.__code__))
