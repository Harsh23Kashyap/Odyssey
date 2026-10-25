"""Translate diagnostic PCs using captured mappings and ELF segments, offline only."""
from pathlib import Path
import argparse,hashlib,json,re,struct,subprocess

def loads(p):
 with p.open('rb') as f:
  h=f.read(64)
  if h[:6]!=b'\x7fELF\x02\x01':raise ValueError('expected ELF64 little-endian')
  off=struct.unpack_from('<Q',h,32)[0];size,count=struct.unpack_from('<HH',h,54)
  if count>128 or size<56:raise ValueError('invalid ELF program header bounds')
  out=[]
  for i in range(count):
   f.seek(off+i*size);b=f.read(56)
   if len(b)!=56:raise ValueError('truncated program header')
   kind,flags,offset,va,pa,filesz,memsz,align=struct.unpack('<IIQQQQQQ',b)
   if kind==1:out.append({'offset':offset,'virtual_address':va,'file_bytes':filesz,'memory_bytes':memsz,'flags':flags})
 return out

def translate(pc,maps,segments,mapped_path):
 matches=[m for m in maps if m['start']<=pc<m['end']]
 if len(matches)!=1:return {'status':'NO_UNIQUE_MAPPING'}
 m=matches[0];out={'mapping':m}
 if m['path']!=mapped_path:return {**out,'status':'OTHER_MAPPING_NOT_SYMBOLICATED'}
 # Linux ELF mappings align segments down to a page. Multiple segments can
 # share a file page; demand one unambiguous load bias across candidates.
 biases={m['start']-(s['virtual_address']//4096*4096) for s in segments if s['offset']//4096*4096==m['offset'] and bool(s['flags']&1)==('x' in m['permissions'])}
 if len(biases)!=1:return {**out,'status':'AMBIGUOUS_ELF_LOAD_BIAS','candidate_biases':sorted(biases)}
 bias=biases.pop();return {**out,'status':'ELF_ADDRESS_TRANSLATED','load_bias':bias,'elf_address':pc-bias}

def main():
 a=argparse.ArgumentParser(description=__doc__);a.add_argument('--binary',type=Path,required=True);a.add_argument('--log',type=Path,required=True);a.add_argument('--mapped-path',required=True);a.add_argument('--output',type=Path,required=True);x=a.parse_args()
 if x.output.exists():raise FileExistsError(x.output)
 if x.log.stat().st_size>8*1024*1024:raise ValueError('log exceeds bounded diagnostic input size')
 text=x.log.read_text(errors='replace');start=text.rfind('ALLOC_DIAGNOSTIC_MAPS_BEGIN');end=text.find('ALLOC_DIAGNOSTIC_MAPS_END',start)
 if start<0 or end<0:raise ValueError('complete maps snapshot absent')
 maps=[]
 for line in text[start:end].splitlines():
  m=re.match(r'^([0-9a-f]+)-([0-9a-f]+)\s+(\S+)\s+([0-9a-f]+)\s+\S+\s+\d+\s*(.*)$',line)
  if m:maps.append({'start':int(m[1],16),'end':int(m[2],16),'permissions':m[3],'offset':int(m[4],16),'path':m[5]})
 pcs=[(int(i),int(p,16)) for i,p in re.findall(r'^pc\[(\d+)\]=(0x[0-9a-f]+)$',text[:start],re.M)][-64:]
 if not pcs or not maps:raise ValueError('missing PCs or mappings')
 tool=subprocess.run(['xcrun','--find','llvm-nm'],capture_output=True,text=True,check=True,timeout=15).stdout.strip()
 raw=subprocess.run([tool,'--numeric-sort','--print-size','--defined-only','--demangle',str(x.binary)],capture_output=True,text=True,check=True,timeout=60).stdout
 if len(raw)>16*1024*1024:raise ValueError('symbol table output exceeds cap')
 symbols=[]
 for line in raw.splitlines():
  m=re.match(r'^([0-9a-fA-F]+)\s+([0-9a-fA-F]+)\s+([tTwW])\s+(.*)$',line)
  if m:symbols.append({'address':int(m[1],16),'bytes':int(m[2],16),'symbol':m[4]})
 seg=loads(x.binary);frames=[]
 for i,pc in pcs:
  row={'frame':i,'pc':pc,**translate(pc,maps,seg,x.mapped_path)}
  if row['status']=='ELF_ADDRESS_TRANSLATED':
   # Return addresses can lie one byte beyond a callsite. Preserve exact
   # address and use pc-1 for a separately labeled containing-symbol lookup.
   lookup=max(0,row['elf_address']-1);hits=[s for s in symbols if s['address']<=lookup<s['address']+s['bytes']]
   row['symbol_lookup_address']=lookup;row['containing_symbols']=hits
  frames.append(row)
 out={'status':'OFFLINE_DIAGNOSTIC_SYMBOLICATION','binary_sha256':hashlib.sha256(x.binary.read_bytes()).hexdigest(),'log_sha256':hashlib.sha256(x.log.read_bytes()).hexdigest(),'mapped_path':x.mapped_path,'elf_load_segments':seg,'frames':frames,'limitations':['Unqualified diagnostic binary; not production qualification or a model sample.','Other shared-library mappings are retained but not symbolicated with this binary.','A containing symbol is evidence for this diagnostic stack, not proof that the AWS failure has the same caller.','Truncated maps snapshots can leave frames unresolved.']}
 with x.output.open('x') as f:json.dump(out,f,indent=2);f.write('\n')
 print(json.dumps({'status':out['status'],'frames':len(frames),'translated':sum(f['status']=='ELF_ADDRESS_TRANSLATED' for f in frames)}))
if __name__=='__main__':main()
