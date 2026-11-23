"""Refresh evidence-only official price snapshots; preserve previous index bytes."""
from pathlib import Path
import sys,json,hashlib,datetime,urllib.request
CAP=Path(__file__).resolve().parents[2];sys.path.insert(0,str(CAP/'python'))
from actions import run_action,atomic_create,atomic_create_json,supersede_json,campaign_lock
OUT=CAP/'evidence/sources/pricing/refresh-20261123-auditor-transport-v1'
def body(action):
 OUT.mkdir(exist_ok=False);old=json.loads((CAP/'evidence/sources/pricing/regional-price-index.json').read_bytes());transfer=json.loads((CAP/'evidence/sources/pricing/data-transfer-index.json').read_bytes());sources={**old['prices'],'AWSDataTransfer':transfer};prices={};headers=[]
 for service,source in sources.items():
  req=urllib.request.Request(source['url'],headers={'Accept-Encoding':'identity','User-Agent':'lambda-granular-v3-price-refresh/1'});buf=bytearray()
  with urllib.request.urlopen(req,timeout=30) as response:
   assert response.status==200
   while data:=response.read(64*1024):
    buf.extend(data)
    if len(buf)>16*1024**2:raise ValueError('PRICE_INDEX_EXCEEDS_16_MIB_CAP')
   headers.append({'service':service,'url':source['url'],'headers':dict(response.headers),'bytes':len(buf)})
  raw=bytes(buf);h=hashlib.sha256(raw).hexdigest();p=OUT/(service+'-'+h+'.json');atomic_create(p,raw);doc=json.loads(raw);rows=[]
  for sku,product in doc['products'].items():
   for term in doc['terms'].get('OnDemand',{}).get(sku,{}).values():
    for dim in term['priceDimensions'].values():rows.append({'sku':sku,'attributes':product['attributes'],'unit':dim['unit'],'begin':dim['beginRange'],'end':dim['endRange'],'usd':dim['pricePerUnit'].get('USD'),'description':dim['description']})
  prices[service]={'url':source['url'],'path':str(p.relative_to(CAP)),'sha256':h,'publication_date':doc.get('publicationDate'),'dimensions':rows}
 regional={'schema_version':3,'retrieved_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'region':'us-west-1','prices':{k:v for k,v in prices.items() if k!='AWSDataTransfer'}}
 supersede_json(CAP/'evidence/sources/pricing/regional-price-index.json',regional,OUT/'history');supersede_json(CAP/'evidence/sources/pricing/data-transfer-index.json',prices['AWSDataTransfer'],OUT/'history');atomic_create_json(action/'retrievals.json',headers)
 return {'status':'CURRENT_OFFICIAL_PRICE_BYTES_ARCHIVED_NOT_A_FORECAST','artifact_paths':[action/'retrievals.json',CAP/'evidence/sources/pricing/regional-price-index.json',CAP/'evidence/sources/pricing/data-transfer-index.json',*[CAP/v['path'] for v in prices.values()]],'query_invoked':False}
if __name__=='__main__':
 with campaign_lock(CAP):
  r=run_action(CAP,'refresh-official-price-evidence',[sys.executable,str(Path(__file__).resolve())],body,inputs=[Path(__file__).resolve()],why='Refresh changed official AWS price snapshots before normal launch forecast; preserve previous evidence, no source or query change.')
 print(json.dumps({'action_id':r['action_id'],'status':r['status']}))
