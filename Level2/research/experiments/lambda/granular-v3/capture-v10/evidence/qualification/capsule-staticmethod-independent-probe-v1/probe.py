import json
from test_capsule import NativeCapsule
t=NativeCapsule()
with t.fixture() as (c,root):
 fn=vars(c.modules['controller'].ArtifactMirrorSession)['_identity'].__func__
 old=fn.__code__
 before=fn({'bucket':'expected'})
 try:
  fn.__code__=(lambda reference: ('tampered',)).__code__
  after=fn({'bucket':'expected'})
  try:
   c.check();detected=False
  except ValueError:
   detected=True
  print(json.dumps({'before':before,'after':after,'mutation_detected':detected,'scope':'SYNTHETIC_TEMP_NATIVE_LEASE_REAL_CONTROLLER_CLASS_NO_SDK'}))
 finally:fn.__code__=old
