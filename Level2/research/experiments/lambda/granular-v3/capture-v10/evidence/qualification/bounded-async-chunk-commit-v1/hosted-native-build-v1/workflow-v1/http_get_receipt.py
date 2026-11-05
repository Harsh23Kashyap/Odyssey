#!/usr/bin/env python3
"""Write allowlisted full-GET header metadata; never persist redirect URL headers."""
import argparse, hashlib, json, os, re, stat
from pathlib import Path

MAX_HEADER_BYTES=65536
SAFE_ETAG=re.compile(r'"?[A-Za-z0-9._:-]{1,256}"?')
SAFE_VERSION=re.compile(r"[A-Za-z0-9_+=/-]{1,512}")

class HeaderError(RuntimeError): pass

def _read_raw(path):
    p=Path(path)
    try: before=p.lstat()
    except FileNotFoundError: raise HeaderError("HEADER_FILE_MISSING")
    if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode) or before.st_size>MAX_HEADER_BYTES:
        raise HeaderError("HEADER_FILE_TYPE_OR_SIZE")
    fd=os.open(p,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0))
    try:
        opened=os.fstat(fd)
        ident=lambda x:(x.st_dev,x.st_ino,x.st_size,x.st_mtime_ns)
        if ident(before)!=ident(opened): raise HeaderError("HEADER_CHANGED_BEFORE_READ")
        chunks=[]; size=0
        while True:
            b=os.read(fd,min(8192,MAX_HEADER_BYTES-size+1))
            if not b: break
            size+=len(b)
            if size>MAX_HEADER_BYTES: raise HeaderError("HEADER_FILE_TYPE_OR_SIZE")
            chunks.append(b)
        after=os.fstat(fd); path_after=p.lstat()
        if ident(opened)!=ident(after) or ident(opened)!=ident(path_after) or size!=opened.st_size:
            raise HeaderError("HEADER_CHANGED_DURING_READ")
    finally: os.close(fd)
    raw=b"".join(chunks)
    return raw,hashlib.sha256(raw).hexdigest(),len(raw)

def _blocks(raw):
    responses=[]
    for block in re.split(br"\r?\n\r?\n",raw):
        if not block: continue
        lines=block.splitlines()
        if not lines: continue
        match=re.fullmatch(rb"HTTP/\d(?:\.\d)?\s+(\d{3})(?:\s+.*)?",lines[0])
        if not match: raise HeaderError("HTTP_STATUS_LINE")
        headers={}
        for line in lines[1:]:
            if not line: continue
            if line[:1] in (b" ",b"\t") or b":" not in line: raise HeaderError("HTTP_HEADER_SYNTAX")
            key,value=line.split(b":",1)
            try: name=key.decode("ascii","strict").lower()
            except Exception as exc: raise HeaderError("HTTP_HEADER_SYNTAX") from exc
            if name in headers: raise HeaderError("HTTP_DUPLICATE_HEADER")
            headers[name]=value.strip().decode("latin1")
        responses.append((int(match.group(1)),headers))
    if not responses: raise HeaderError("HTTP_RESPONSE_MISSING")
    return responses

def _allowlisted(statuses,headers):
    safe={"schema":"hosted-native-http-header-summary-v1","HTTPStatus":statuses[-1],
          "http_statuses":statuses,"VersionId":None}
    etag=headers.get("etag")
    if etag and SAFE_ETAG.fullmatch(etag): safe["ETag"]=etag
    length=headers.get("content-length")
    if length and re.fullmatch(r"[0-9]{1,20}",length):
        try: safe["ContentLength"]=int(length)
        except ValueError: pass
    version=headers.get("x-amz-version-id")
    if version=="null": version=None
    if version and SAFE_VERSION.fullmatch(version): safe["VersionId"]=version
    return safe

def parse_headers(path, expected_bytes):
    raw,raw_sha,raw_size=_read_raw(path)
    responses=_blocks(raw)
    status,headers=responses[-1]
    safe=_allowlisted([x[0] for x in responses],headers)
    if status!=200: raise HeaderError("HTTP_FULL_GET_STATUS")
    if safe.get("ContentLength")!=expected_bytes or "ETag" not in safe:
        raise HeaderError("HTTP_RESPONSE_IDENTITY")
    safe.update({"status":"FULL_GET_HEADER_IDENTITY_VERIFIED","raw_header_bytes":raw_size,"raw_header_sha256":raw_sha})
    return safe

def summary_headers(path,expected_bytes):
    try: return parse_headers(path,expected_bytes)
    except Exception as exc:
        result={"schema":"hosted-native-http-header-summary-v1","status":"HEADER_VALIDATION_FAILED",
                "error":type(exc).__name__+":"+str(exc)[:160]}
        try:
            raw,raw_sha,raw_size=_read_raw(path)
            result["raw_header_bytes"]=raw_size
            result["raw_header_sha256"]=raw_sha
            try:
                responses=_blocks(raw)
                safe=_allowlisted([x[0] for x in responses],responses[-1][1])
                result.update(safe)
            except Exception as parse_exc:
                result["parse_error"]=type(parse_exc).__name__+":"+str(parse_exc)[:160]
        except Exception as read_exc:
            result["raw_header_bytes"]=None
            result["raw_header_sha256"]=None
            result["read_error"]=type(read_exc).__name__+":"+str(read_exc)[:160]
        return result

def write_receipt(output,result):
    path=Path(output)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0),0o600)
    with os.fdopen(fd,"wb") as f:
        f.write((json.dumps(result,sort_keys=True)+"\n").encode()); f.flush(); os.fsync(f.fileno())

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--headers",type=Path,required=True)
    parser.add_argument("--expected-bytes",type=int,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    result=summary_headers(args.headers,args.expected_bytes)
    write_receipt(args.output,result)
    if result["status"]!="FULL_GET_HEADER_IDENTITY_VERIFIED":
        raise SystemExit("http_get_receipt: "+result.get("error","HEADER_VALIDATION_FAILED"))
    print("PRESIGNED_GET_HEADERS_VERIFIED")
if __name__=="__main__": main()
