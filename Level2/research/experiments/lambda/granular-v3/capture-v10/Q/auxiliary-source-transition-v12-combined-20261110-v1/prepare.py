"""Combine exact isolated candidates. Never install source or issue authority."""
import pathlib,json,hashlib,datetime,difflib
Q=pathlib.Path(__file__).resolve().parent
CAP=Q.parents[1]
def sha(raw):return hashlib.sha256(raw).hexdigest()
def write(path,raw):
 path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('xb') as f:f.write(raw)
def ref(path):
 raw=path.read_bytes();return {'path':str(path.relative_to(CAP)),'bytes':len(raw),'sha256':sha(raw)}
a=CAP/'Q/auxiliary-source-transition-v12-preparation-20261110-v1'
b=CAP/'Q/qualified-runtime99-controller-build-candidate-20261110-v3'
ar=json.loads((a/'result.json').read_text());br=json.loads((b/'result.json').read_text())
assert sha((b/'result.json').read_bytes())=='8993b3a35ab9b1b9ab8d51c11c33ee9fd98af96adaf0d27477cc0b1cbc00b8e4'
freeze=CAP/'evidence/source/freeze.json';build=CAP/'evidence/build/manifest.json'
assert sha(freeze.read_bytes())==ar['controller_parent_freeze_sha256']
assert sha(build.read_bytes())==ar['controller_parent_build_sha256']
frozen={x['path']:x for x in json.loads(freeze.read_text())['artifacts']}
sources={x['path']:(CAP/x['after']['path'],x['after']['sha256']) for x in ar['source_patch']}
sources['python/campaign.py']=(b/br['candidate']['path'],br['candidate']['sha256'])
sources['tests/test_campaign.py']=(b/br['tests']['path'],br['tests']['sha256'])
assert len(sources)==7
rows=[]
for rel,(src,expected) in sorted(sources.items()):
 old=(CAP/rel).read_bytes();new=src.read_bytes()
 assert sha(old)==frozen[rel]['sha256'] and len(old)==frozen[rel]['bytes'],rel
 assert sha(new)==expected,rel
 compile(new,rel,'exec')
 write(Q/'preimages'/rel,old);write(Q/'staged'/rel,new)
 delta=''.join(difflib.unified_diff(old.decode().splitlines(True),new.decode().splitlines(True),fromfile=rel,tofile=rel))
 write(Q/'diffs'/(rel.replace('/','__')+'.diff'),delta.encode())
 rows.append({'path':rel,'before':ref(CAP/rel),'candidate':ref(Q/'staged'/rel),'candidate_origin':ref(src)})
result={'schema_version':1,'campaign_id':'lambda-granular-v3-capture-r10','status':'SEVEN_SOURCE_CANDIDATES_COMBINED_NOT_INSTALLED','finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'parent_freeze':ref(freeze),'parent_build':ref(build),'source_patch':rows,'required_fixture_package':ref(b/'fixture-manifest.json'),'checks':{'seven_frozen_preimages_matched':True,'all_candidate_hashes_matched':True,'syntax_compilation':True},'not_performed':['installed changes','full installed tests','source freeze/build','authority issuance','deployment','dispatch','reserve access'],'next':['Prepare cumulative native-parent source map with these final bytes','Perform actual independent final-source review','After running action settles and pending guard passes, install and run ordinary full verification before freeze/build']}
write(Q/'result.json',(json.dumps(result,indent=2)+'\n').encode())
print(result['status'])
