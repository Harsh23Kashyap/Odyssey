"""Isolated fresh byte-pass primitive, not a native validator or reusable proof cache."""
import hashlib,os,stat
from collections import OrderedDict
from pathlib import Path

def need(ok,code):
    if not ok:raise ValueError(code)
def canonical(value):
    need(isinstance(value,str) and value and value==str(Path(value)) and not Path(value).is_absolute() and '..' not in Path(value).parts,'NONCANONICAL_RELATIVE_PATH')
    need(not any(p.casefold() in ('reserve','sealed-reserve','confirmation','confirmation_current','sealed-confirmation') for p in Path(value).parts),'PROTECTED_PATH')
    need(len(Path(value).parts)<=64,'PATH_DEPTH_BOUND');return value

def identity(s):return (s.st_dev,s.st_ino,s.st_mode,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
def directory_identity(s):return (s.st_dev,s.st_ino,s.st_mode,s.st_mtime_ns,s.st_ctime_ns)

class Walk:
    def __init__(self,root,maximum):
        need(type(maximum)is int and 1<=maximum<=64,'FD_CACHE_BOUND')
        need(hasattr(os,'O_NOFOLLOW') and hasattr(os,'O_DIRECTORY'),'NOFOLLOW_UNSUPPORTED')
        root=Path(root);need(root.is_absolute() and str(root)==os.path.normpath(str(root)),'ROOT_ABSOLUTE_LEXICAL_REQUIRED')
        self.root=root;self.maximum=maximum;self.cache=OrderedDict();self.directories={};self.stats={'opens':0,'content_hashes':0,'hashed_bytes':0,'peak_owned_fds':0};self.owned=set();self.rootfd=None
        try:self.rootfd,self.anchors=self.anchor()
        except BaseException:self.close();raise
        self.directories['']=directory_identity(os.fstat(self.rootfd))
    def opened(self,path,flags,**kw):
        fd=os.open(path,flags,**kw);self.owned.add(fd);self.stats['opens']+=1;self.stats['peak_owned_fds']=max(self.stats['peak_owned_fds'],len(self.owned));return fd
    def closed(self,fd):
        os.close(fd);self.owned.remove(fd)
    def anchor(self):
        fd=self.opened('/',os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW);anchors=[]
        try:
            for part in self.root.parts[1:]:
                nxt=self.opened(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd);self.closed(fd);fd=nxt;s=os.fstat(fd);anchors.append((s.st_dev,s.st_ino,s.st_mode))
            return fd,anchors
        except BaseException:self.closed(fd);raise
    def reanchor(self):
        fd,anchors=self.anchor()
        try:need(anchors==self.anchors and (os.fstat(fd).st_dev,os.fstat(fd).st_ino)==(os.fstat(self.rootfd).st_dev,os.fstat(self.rootfd).st_ino),'ROOT_NAMESPACE_CHANGED')
        finally:self.closed(fd)
    def directory(self,name):
        if not name:return self.rootfd
        if name in self.cache:
            self.cache.move_to_end(name);return self.cache[name]
        path=Path(name);parent=str(path.parent);parent='' if parent=='.' else parent
        fd=self.opened(path.name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=self.directory(parent));observed=directory_identity(os.fstat(fd))
        if name in self.directories and self.directories[name]!=observed:self.closed(fd);raise ValueError('DIRECTORY_IDENTITY_CHANGED:'+name)
        need(len(self.directories)<100000 or name in self.directories,'DIRECTORY_COUNT_BOUND');self.directories.setdefault(name,observed);self.cache[name]=fd
        while len(self.cache)>self.maximum:_,old=self.cache.popitem(last=False);self.closed(old)
        return fd
    def leaf(self,name):
        path=Path(name);parent=str(path.parent);parent='' if parent=='.' else parent
        return self.opened(path.name,os.O_RDONLY|os.O_NOFOLLOW,dir_fd=self.directory(parent))
    def flush(self):
        for fd in list(self.cache.values()):self.closed(fd)
        self.cache.clear()
    def namespace(self,prefix):
        files=set();directories=set()
        def scan(name):
            canonical(name);directories.add(name)
            entries=[]
            with os.scandir(self.directory(name))as listing:
                for item in listing:
                    entries.append(item.name);need(len(entries)<=100000,'DIRECTORY_ENTRY_BOUND')
            for entry in sorted(entries):
                child=canonical(name+'/'+entry);s=os.stat(entry,dir_fd=self.directory(name),follow_symlinks=False)
                need(not stat.S_ISLNK(s.st_mode),'NAMESPACE_SYMLINK:'+child)
                if stat.S_ISDIR(s.st_mode):scan(child)
                else:need(stat.S_ISREG(s.st_mode),'NAMESPACE_NONREGULAR:'+child);files.add(child)
        scan(prefix);return {'files':files,'directories':directories}
    def end_directories(self):
        self.reanchor();self.flush()
        for name,expected in sorted(self.directories.copy().items()):
            need(directory_identity(os.fstat(self.directory(name)))==expected,'DIRECTORY_IDENTITY_CHANGED:'+name)
    def close(self):
        for fd in list(self.owned):self.closed(fd)
        self.cache.clear()

def verify_fresh(root,requirements,namespaces,*,max_cached_dirs=16,coalesce=True,_test_hook=lambda stage,path:None,within_pass_finalizer=lambda:None):
    """Hash all unique names anew; never consume prior-pass results or native gates.

    Namespace expected_files must be the complete caller-derived automatic source
    membership. Every member must have a byte requirement. Logical refs outside
    those namespaces remain exact individually bound dependencies. Caller policy,
    source-map construction and real operation locking are separate, unimplemented.
    """
    need(type(coalesce)is bool,'COALESCE_BOOL');need(isinstance(requirements,(list,tuple)) and 0<len(requirements)<=200000 and isinstance(namespaces,(list,tuple)) and len(namespaces)<=64,'PASS_INPUT_BOUND');unique={};logical=[];ids=set()
    for row in requirements:
        need(set(row)=={'logical_id','path','bytes','sha256'},'REQUIREMENT_FIELDS');name=canonical(row['path']);h=row['sha256'];need(type(row['bytes'])is int and row['bytes']>=0 and isinstance(h,str) and len(h)==64 and all(c in '0123456789abcdef'for c in h),'REQUIREMENT_IDENTITY')
        need(isinstance(row['logical_id'],str) and row['logical_id'] not in ids,'LOGICAL_ID_DUPLICATE');ids.add(row['logical_id']);logical.append(dict(row));expected=(row['bytes'],h)
        need(name not in unique or unique[name]==expected,'CONFLICTING_EXPECTATIONS:'+name);unique[name]=expected
    need(unique and len(logical)<=200000,'REQUIREMENT_COUNT_BOUND');scopes=[]
    for ns in namespaces:
        need(set(ns)=={'prefix','expected_files'},'NAMESPACE_FIELDS');prefix=canonical(ns['prefix']);expected={canonical(p)for p in ns['expected_files']};need(len(expected)==len(ns['expected_files']) and expected<=set(unique) and all(Path(p).is_relative_to(prefix)for p in expected),'NAMESPACE_EXPECTED_MEMBERS');scopes.append((prefix,expected))
    walk=Walk(Path(root),max_cached_dirs);snapshots={};leaf_ids={}
    try:
        for prefix,expected in scopes:
            actual=walk.namespace(prefix);need(actual['files']==expected,'NAMESPACE_MEMBERSHIP_CHANGED:'+prefix);snapshots[prefix]=actual
        work=list(unique) if coalesce else [x['path']for x in logical]
        for name in work:
            fd=walk.leaf(name)
            try:
                before=os.fstat(fd);need(stat.S_ISREG(before.st_mode),'LEAF_NOT_REGULAR:'+name);need(before.st_size==unique[name][0],'BODY_SIZE_CHANGED:'+name);h=hashlib.sha256();size=0
                for block in iter(lambda:os.read(fd,1024*1024),b''):h.update(block);size+=len(block)
                walk.stats['content_hashes']+=1;walk.stats['hashed_bytes']+=size
                need(identity(os.fstat(fd))==identity(before),'BODY_CHANGED_DURING_READ:'+name);need((size,h.hexdigest())==unique[name],'BODY_HASH_CHANGED:'+name)
                need(name not in leaf_ids or leaf_ids[name]==identity(before),'LEAF_IDENTITY_CHANGED:'+name);leaf_ids[name]=identity(before)
            finally:walk.closed(fd)
            _test_hook('after_hash',name)
        _test_hook('before_finalize',None);walk.end_directories()
        for prefix,_ in scopes:need(walk.namespace(prefix)==snapshots[prefix],'NAMESPACE_CHANGED_DURING_PASS:'+prefix)
        _test_hook('after_namespace_final',None)
        within_pass_finalizer()
        for name,expected in leaf_ids.items():
            fd=walk.leaf(name)
            try:need(identity(os.fstat(fd))==expected,'LEAF_IDENTITY_CHANGED:'+name)
            finally:walk.closed(fd)
        walk.end_directories()
        return {'logical_requirements':logical,'unique_path_bindings':[{'path':n,'bytes':v[0],'sha256':v[1]}for n,v in sorted(unique.items())],'namespace_membership':{k:sorted(v['files'])for k,v in sorted(snapshots.items())},'counters':dict(walk.stats),'scope':'ISOLATED_FRESH_PASS_NOT_NATIVE_ADMISSION'}
    finally:walk.close()
