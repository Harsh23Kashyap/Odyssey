"""Evidence-only minimal strict parser fixture; not an operational integration."""
import json
class StreamError(ValueError):pass
def json_docs(raw):
 def pairs(items):
  result={}
  for k,v in items:
   if k in result:raise StreamError('DUPLICATE_JSON_KEY')
   result[k]=v
  return result
 try:
  text=raw.decode('utf-8');decoder=json.JSONDecoder(object_pairs_hook=pairs);docs=[];at=0
  while at<len(text):
   while at<len(text)and text[at].isspace():at+=1
   if at==len(text):break
   doc,at=decoder.raw_decode(text,at)
   if not isinstance(doc,dict):raise StreamError('NONOBJECT_JSON_DOCUMENT')
   docs.append(doc)
  return docs
 except (UnicodeDecodeError,json.JSONDecodeError)as e:raise StreamError('INVALID_JSON_STREAM')from e

def exactly_one(docs,status):
 found=[x for x in docs if x.get('status')==status]
 if len(found)!=1:raise StreamError('EXPECTED_EXACTLY_ONE_RESULT')
 return found[0]
