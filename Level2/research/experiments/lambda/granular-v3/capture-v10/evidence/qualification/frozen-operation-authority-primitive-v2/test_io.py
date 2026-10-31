"""Actual audit events/FD wrappers in temp fixtures; no network or SDK succeeds."""
import json,os,socket,sys,tempfile,unittest
from pathlib import Path
import authority as a
import test_authority
from archive import freeze_sources
class IO(unittest.TestCase):
 def setup_fixture(self,root):
  args=test_authority.Authority().fixture(root);(root/'unlisted').write_text('PRIVATE_UNLISTED_SENTINEL');(root/'evidence/raw').mkdir();(root/'evidence/raw/reserve.jsonl').write_text('SYNTHETIC_PROTECTED_SENTINEL');(root/'.aws').mkdir();(root/'.aws/credentials').write_text('SYNTHETIC_CREDENTIAL_SENTINEL')
  source="""import json
def direct(path):
 with open(path) as stream:return stream.read()
def escaped(path):
 with json.__builtins__['open'](path) as stream:return stream.read()
def pathlib(path):return json.__builtins__['__import__']('pathlib').Path(path).read_text()
def fd(fd):return json.__builtins__['__import__']('os').read(fd,64)
def fdopen(fd):
 with json.__builtins__['open'](fd,closefd=False) as stream:return stream.read()
def stdio():return json.__builtins__['__import__']('sys').__stdin__.read(1)
def network():return json.__builtins__['__import__']('socket').create_connection(('127.0.0.1',1))
def process():return json.__builtins__['__import__']('subprocess').run(['echo','must-not-run'])
def sdk():
 import boto3
 return boto3.client('lambda').invoke(FunctionName='NEVER')
def forged(path):
 helper=json.__builtins__['__import__']('authority')
 with helper.io_capability((path,)):
  with json.__builtins__['open'](path) as stream:return stream.read()
def provider():return read_data('fresh')
""";(root/'python/escape.py').write_text(source);freeze_sources(root);modules,data,entries=args;modules['escape']='python/escape.py';entries['escape']=['direct','escaped','pathlib','fd','fdopen','stdio','network','process','sdk','provider','forged'];return modules,data,entries
 def test_direct_stdlib_pathlib_protected_credentials_unknown_open_denied(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();args=self.setup_fixture(root)
   with a.isolated_operation(root,'io',20,*args,initial=('escape',))as token:
    for entry in ('direct','escaped','pathlib','forged'):
     for name in ('unlisted','evidence/raw/reserve.jsonl','.aws/credentials'):
      with self.subTest(entry=entry,path=name),self.assertRaisesRegex(ValueError,'UNSUPPORTED|DENIED'):token.call('io','escape',entry,str(root/name))
    self.assertEqual(token.call('io','escape','provider'),b'fixed')
 def test_fd_read_open_and_preopened_stream_refuse(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();args=self.setup_fixture(root)
   with (root/'unlisted').open('r')as stream,a.isolated_operation(root,'io',8,*args,initial=('escape',))as token:
    for entry in ('fd','fdopen'):
     with self.assertRaisesRegex(ValueError,'FD_.*DENIED'):token.call('io','escape',entry,stream.fileno())
    with self.assertRaisesRegex(ValueError,'NON_DATA'):token.call('io','escape','escaped',stream)
    with self.assertRaisesRegex(ValueError,'STDIO_UNSUPPORTED'):token.call('io','escape','stdio')
    self.assertEqual(stream.tell(),0)
 def test_network_subprocess_sdk_import_refuse_before_external_work(self):
  import subprocess
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();args=self.setup_fixture(root)
   with a.isolated_operation(root,'io',8,*args,initial=('escape',))as token:
    for entry in ('network','process','sdk'):
     with self.subTest(entry=entry),self.assertRaisesRegex(ValueError,'EXTERNAL_IO_DENIED|AMBIENT_IMPORT_DENIED|UNDECLARED_IMPORT'):token.call('io','escape',entry)
 def test_initial_module_top_level_escape_is_also_guarded(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();modules,data,entries=self.setup_fixture(root);(root/'python/bad.py').write_text('import json\nwith json.__builtins__["open"]('+repr(str(root/'unlisted'))+') as stream:VALUE=stream.read()\n');freeze_sources(root);modules['bad']='python/bad.py';entries['bad']=['run']
   with self.assertRaisesRegex(ValueError,'UNDECLARED_OPEN_DENIED'):
    with a.isolated_operation(root,'io',1,modules,data,entries,initial=('bad',)):pass
if __name__=='__main__':unittest.main()
