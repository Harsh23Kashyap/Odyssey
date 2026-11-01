"""Archive public regional price lists and produce explicit scenario forecasts."""
import json,datetime,urllib.request,hashlib
from pathlib import Path
from actions import atomic_create,atomic_create_json

def fetch(root):
 root=Path(root);out=root/'evidence/sources/pricing';out.mkdir(parents=True,exist_ok=True);prices={}
 for service in ['AWSLambda','AmazonS3','AmazonCloudWatch']:
  url=f'https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/{service}/current/us-west-1/index.json'
  with urllib.request.urlopen(url,timeout=60) as response:data=response.read()
  identity=hashlib.sha256(data).hexdigest();path=out/f'{service}-{identity}.json';atomic_create(path,data);document=json.loads(data)
  rows=[]
  for sku,p in document['products'].items():
   for term in document['terms'].get('OnDemand',{}).get(sku,{}).values():
    for dim in term['priceDimensions'].values():rows.append({'sku':sku,'attributes':p['attributes'],'unit':dim['unit'],'begin':dim['beginRange'],'end':dim['endRange'],'usd':dim['pricePerUnit'].get('USD'),'description':dim['description']})
  prices[service]={'url':url,'path':str(path.relative_to(root)),'sha256':identity,'publication_date':document.get('publicationDate'),'dimensions':rows}
 result={'schema_version':3,'retrieved_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'region':'us-west-1','prices':prices}
 atomic_create_json(out/'regional-price-index.json',result);return result
if __name__=='__main__':
 from actions import run_action,render_journal
 root=Path(__file__).resolve().parents[1]
 r=run_action(root,'archive-current-regional-pricing',['python/pricing.py'],lambda _: {'result':fetch(root),'artifact_paths':[root/'evidence/sources/pricing/regional-price-index.json']},why='Forecast the authorized cloud campaign using current official regional price lists before launch.')
 render_journal(root);print(r['action_id'],r['status'])
