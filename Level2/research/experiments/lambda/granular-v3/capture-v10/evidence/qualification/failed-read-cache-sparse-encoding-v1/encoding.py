"""Lossless map of a failed range spool to canonical bytes and zero gaps."""
import hashlib, json, os, re, stat
from pathlib import Path
READ = 1024 * 1024
CAP = 64 * 1024
MAX_ARCHIVE = 2 * 1024**3
MAX_RANGES = 64
MAX_RECEIPTS = 4096
MAX_ATTEMPTS = 3
RANGE = re.compile(r"range-(\d{4})-(finished|reused|failure)\.json\Z")
ATTEMPT = re.compile(r"range-(\d{4})-attempt-(\d+)-(started|failure)\.json\Z")

def stable(s):
    return tuple(getattr(s,k) for k in ('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns','st_mode','st_nlink'))

def regular(path, private=False):
    p=Path(path)
    if p.is_symlink() or not p.is_file(): raise ValueError('regular non-symlink file required: '+str(p))
    s=p.lstat()
    if s.st_nlink!=1 or (private and stat.S_IMODE(s.st_mode)!=0o600): raise ValueError('failed cache must be private mode 0600 and single-link')
    return p,stable(s)

def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(READ),b''): h.update(b)
    return h.hexdigest()

def receipt(path):
    p=Path(path)
    if p.is_symlink() or not p.is_file() or not 0<p.stat().st_size<=CAP: raise ValueError('unsafe/oversized receipt: '+str(p))
    b=p.read_bytes()
    if len(b)>CAP: raise ValueError('receipt changed or oversized')
    return json.loads(b),hashlib.sha256(b).hexdigest()

def bounds(i,total,width):
    s=i*width
    if s<0 or s>=total: raise ValueError('range index outside archive')
    return s,min(s+width,total)-1

def start_proof(root,i,attempt,s,e,ref):
    name=f'range-{i:04d}-attempt-{attempt}-started.json' if attempt else f'range-{i:04d}-started.json'
    obj,h=receipt(Path(root)/name); q=obj.get('request')
    if not isinstance(q,dict): raise ValueError('started receipt lacks request object')
    scope=(q.get('Bucket'),q.get('Key'),q.get('IfMatch'),q.get('Range'),q.get('VersionId'))
    expected=(ref['bucket'],ref['key'],ref['etag'],f'bytes={s}-{e}',ref['version_id'])
    if scope!=expected: raise ValueError('started request scope differs from canonical source')
    owner=q.get('ExpectedBucketOwner')
    if owner is not None and owner!='356764711652': raise ValueError('wrong ExpectedBucketOwner')
    return {'path':name,'sha256':h}

def region_sha(path,start,length):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        f.seek(start);left=length
        while left:
            b=f.read(min(READ,left))
            if not b: raise ValueError('canonical source truncated in proved range')
            h.update(b);left-=len(b)
    return h.hexdigest()

def verify_complete(root,obj,raw_sha,index,total,width,ref,canonical,depth=0,seen=()):
    if depth>3: raise ValueError('borrowed receipt chain exceeds depth 3')
    s,e=bounds(index,total,width); length=e-s+1
    valid=(obj.get('index')==index and obj.get('start')==s and obj.get('end')==e
      and obj.get('bytes')==length and obj.get('http_status')==206
      and obj.get('content_range')==f'bytes {s}-{e}/{total}'
      and obj.get('etag')==ref['etag'] and obj.get('version_id')==ref['version_id']
      and isinstance(obj.get('request_id'),str) and bool(obj['request_id'])
      and re.fullmatch(r'[0-9a-f]{64}',str(obj.get('sha256',''))))
    if not valid or obj['sha256']!=region_sha(canonical,s,length):
        raise ValueError('finished/reused receipt bytes or source identity invalid')
    if obj.get('reused_prior') is True:
        intent,_=receipt(Path(root)/'intent.json'); prior=intent.get('verified_prior')
        if not isinstance(prior,dict) or not isinstance(prior.get('path'),str):
            raise ValueError('reused receipt lacks verified_prior provenance')
        prior_path=Path(prior['path'])
        source_stat=None
        if prior_path.name=='fresh-object.tar.gz':
            source,source_stat=regular(prior_path,private=True)
            identity=prior.get('identity')
            if identity is not None:
                if not isinstance(identity,dict): raise ValueError('borrowed spool identity invalid')
                observed={'device':source_stat[0],'inode':source_stat[1],'size':source_stat[2],
                          'mode':source_stat[5],'nlink':source_stat[6]}
                for field,value in identity.items():
                    if field not in observed and field!='uid': raise ValueError('unknown borrowed spool identity field')
                    actual=os.stat(source,follow_symlinks=False).st_uid if field=='uid' else observed[field]
                    if actual!=value: raise ValueError('borrowed spool identity mismatch')
            prior_root=source.parent
        else:
            prior_root=prior_path
            if prior_root.is_symlink() or not prior_root.is_dir(): raise ValueError('borrowed receipt directory invalid')
        expected=prior.get('finished_receipt_sha256',{}).get(str(index))
        if not isinstance(expected,str) or expected!=obj.get('source_receipt_sha256'):
            raise ValueError('borrowed receipt hash is not bound by verified_prior intent')
        key=(str(prior_root.resolve()),index,expected)
        if key in seen: raise ValueError('borrowed receipt cycle')
        original=prior_root/f'range-{index:04d}-finished.json'
        old,old_hash=receipt(original)
        if old_hash!=expected: raise ValueError('borrowed original receipt SHA mismatch')
        chain=verify_complete(prior_root,old,old_hash,index,total,width,ref,canonical,depth+1,seen+(key,))
        if source_stat is not None and stable(prior_path.stat())!=source_stat:
            raise ValueError('borrowed spool changed during receipt verification')
        return [{'path':str(original),'sha256':old_hash}]+chain
    attempt=obj.get('attempts_used')
    if attempt is not None and (type(attempt)!=int or not 1<=attempt<=MAX_ATTEMPTS):
        raise ValueError('finished attempt outside bound')
    return [start_proof(root,index,attempt,s,e,ref)]

def collect(root,total,width,ref,canonical):
    root=Path(root)
    if root.is_symlink() or not root.is_dir(): raise ValueError('range receipt directory invalid')
    proof={}
    entries=sorted(root.iterdir())
    if len(entries)>MAX_RECEIPTS: raise ValueError('too many receipt directory entries')
    for p in entries:
        m=RANGE.fullmatch(p.name); a=ATTEMPT.fullmatch(p.name)
        if not m and not (a and a.group(3)=='failure'): continue
        i=int((m or a).group(1)); attempt=int(a.group(2)) if a else None
        if attempt is not None and not 1<=attempt<=MAX_ATTEMPTS: raise ValueError('attempt index outside bound')
        s,e=bounds(i,total,width); obj,h=receipt(p)
        if obj.get('index')!=i: raise ValueError('receipt index disagrees with filename')
        if m and m.group(2) in ('finished','reused'):
            chain=verify_complete(root,obj,h,i,total,width,ref,canonical)
            item={'kind':'complete','bytes':e-s+1,'proof_sha256':h,'receipt_chain':chain}
        else:
            n=obj.get('completed_prefix_bytes')
            if type(n)!=int or not 0<=n<=e-s+1: raise ValueError('failure prefix outside range')
            if not n: continue
            started=start_proof(root,i,attempt,s,e,ref)
            prefix_hash=obj.get('prefix_sha256')
            if prefix_hash is not None and (not re.fullmatch(r'[0-9a-f]{64}',str(prefix_hash)) or prefix_hash!=region_sha(canonical,s,n)):
                raise ValueError('failure prefix hash differs from canonical source')
            item={'kind':'prefix','bytes':n,'proof_sha256':h,'started':started}
        proof.setdefault(i,[]).append(item)
    return proof

def merge(spans):
    out=[]
    for s,e in sorted(spans):
        if out and s<=out[-1][1]: out[-1]=(out[-1][0],max(out[-1][1],e))
        else: out.append((s,e))
    return out

def encode_failed_cache(canonical_path,failed_path,receipt_dir,source_ref,*,range_bytes=32*1024**2):
    """Return a manifest only; never writes/modifies the canonical or failed file."""
    for k in ('bucket','key','bytes','sha256','etag','version_id'):
        if k not in source_ref: raise ValueError('source_ref missing '+k)
    n=source_ref['bytes']; expected=source_ref['sha256']
    if type(n)!=int or not 0<n<=MAX_ARCHIVE or type(range_bytes)!=int or not 0<range_bytes<=32*1024**2 or (n+range_bytes-1)//range_bytes>MAX_RANGES or not re.fullmatch(r'[0-9a-f]{64}',str(expected)):
        raise ValueError('invalid source size, range width, or SHA')
    src,ss=regular(canonical_path); bad,bs=regular(failed_path,True)
    if src.stat().st_size!=n or bad.stat().st_size!=n: raise ValueError('source/cache length mismatch')
    src_sha=digest(src); bad_sha=digest(bad)
    if src_sha!=expected: raise ValueError('canonical archive SHA mismatch')
    proofs=collect(receipt_dir,n,range_bytes,source_ref,src); kept=[]
    for i,items in proofs.items():
        s,e=bounds(i,n,range_bytes); full=any(x['kind']=='complete' for x in items)
        size=e-s+1 if full else max(x['bytes'] for x in items)
        if size: kept.append((s,s+size,i,items))
    spans=merge([(s,e) for s,e,_,_ in kept]); gaps=[]; cursor=0
    for s,e in spans:
        if s>cursor:gaps.append({'start':cursor,'end_exclusive':s,'bytes':s-cursor})
        cursor=e
    if cursor<n:gaps.append({'start':cursor,'end_exclusive':n,'bytes':n-cursor})
    h=hashlib.sha256(); zeros=bytes(READ); cursor=0
    with src.open('rb') as f:
        for s,e in spans:
            while cursor<s:
                k=min(READ,s-cursor);h.update(zeros[:k]);cursor+=k
            f.seek(s);pos=s
            while pos<e:
                b=f.read(min(READ,e-pos))
                if not b:raise ValueError('canonical source truncated during reconstruction')
                h.update(b);pos+=len(b)
            cursor=e
        while cursor<n:
            k=min(READ,n-cursor);h.update(zeros[:k]);cursor+=k
    reconstructed=h.hexdigest()
    if reconstructed!=bad_sha:raise ValueError('canonical spans plus zero gaps do not reproduce failed cache')
    if stable(src.stat())!=ss or stable(bad.stat())!=bs:raise ValueError('source/cache changed during encoding')
    rows=[]
    for s,e,i,items in kept:
        rows.extend({'range_index':i,'range_start':i*range_bytes,'kept_prefix_bytes':x['bytes'],
                     'receipt_kind':x['kind'],'receipt_sha256':x['proof_sha256'],'receipt_chain':x.get('receipt_chain'),
                     'started_request':x.get('started')} for x in items)
    st=bad.stat()
    return {'schema_version':1,'encoding':'COPY_SAME_OFFSETS_AND_ZERO_GAPS',
      'source_archive_s3_ref':{k:source_ref[k] for k in ('bucket','key','bytes','sha256','etag','version_id')},
      'canonical_local_path':str(src),'canonical_sha256_verified':src_sha,
      'failed_cache':{'path':str(bad),'bytes':n,'sha256':bad_sha,'mode':stat.S_IMODE(st.st_mode),
        'mtime_ns':st.st_mtime_ns,'physical_allocated_bytes':st.st_blocks*512,'device':st.st_dev,'inode':st.st_ino,'nlink':st.st_nlink},
      'range_bytes':range_bytes,'kept_spans':[{'start':s,'end_exclusive':e,'bytes':e-s} for s,e in spans],
      'zero_gaps':gaps,'proof_rows':rows,'reconstructed_sha256':reconstructed,
      'lossless_match':True,'source_files_unchanged_during_read':True}
