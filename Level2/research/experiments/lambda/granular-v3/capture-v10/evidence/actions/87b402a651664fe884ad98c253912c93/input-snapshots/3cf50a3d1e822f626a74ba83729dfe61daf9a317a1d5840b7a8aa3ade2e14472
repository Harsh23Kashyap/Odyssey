"""Explicit AWS layer metadata to canonical ARN boundary; no raw record mutation."""
import copy

def arns(value,allow_strings=False):
 if not isinstance(value,list) or len(value)!=1:raise ValueError('AUX_EXACT_ONE_LAYER_REQUIRED')
 result=[]
 for layer in value:
  arn=layer if allow_strings and isinstance(layer,str) else layer.get('Arn') if isinstance(layer,dict) else None
  if not isinstance(arn,str) or not arn or not arn.startswith('arn:aws:lambda:') or ':layer:' not in arn:raise ValueError('AWS_LAYER_ARN_INVALID')
  result.append(arn)
 if len(set(result))!=len(result):raise ValueError('DUPLICATE_LAYER_ARN')
 return result

def canonical(actual,expected_arns):
 expected=arns(expected_arns,allow_strings=True)
 if not isinstance(actual,dict):raise ValueError('AWS_CONFIGURATION_INVALID')
 observed=arns(actual.get('Layers'))
 if observed!=expected:raise ValueError('AWS_LAYER_ARN_MISMATCH')
 result=copy.deepcopy(actual);result['Layers']=observed
 return result

def selected_boundary(actual,selected):
 expected=selected['deployment']['configuration'];expected_arns=arns(expected.get('Layers'),allow_strings=True)
 copied=copy.deepcopy(selected);copied['deployment']['configuration']['Layers']=expected_arns
 return canonical(actual,expected_arns),copied
