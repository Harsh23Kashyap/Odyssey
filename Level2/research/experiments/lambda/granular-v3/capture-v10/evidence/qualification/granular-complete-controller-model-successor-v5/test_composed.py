"""Actual synthetic fit/freeze/validate/explain against the composed source modules."""
import copy,unittest
import test_holdouts as h
class Composed(unittest.TestCase):
 def test_each_rich_family_freeze_validate_predict_explain_and_resigned_tamper(self):
  rows,store=h.fixture();old=h.module('final_composed_closed_science',h.C.parent/'scientific_loader.py').load(h.R)
  for variant in ('C_W','C_R'):
   with self.subTest(variant=variant):
    bundle=h.m.freeze(rows,store,old,variants=(variant,));h.m.validate(bundle,old);row=rows[0];pred=h.m.predict(bundle,row,old);worked=h.m.explanation(bundle,row,old)
    for objective in ('handler_ns','query_collect_ns'):
     out=worked[objective];self.assertEqual(out['candidate'],variant);self.assertEqual(out['predicted_handler_ns'],pred[objective]['handler_ns']);self.assertEqual(out['query_prediction_ns'],pred[objective]['query_collect_ns']);self.assertEqual(sum(out['handler_sum_terms_ns'].values()),pred[objective]['handler_ns']);self.assertEqual(out['objective_prediction_ns'],pred[objective][objective])
     for name,stage in out['stages'].items():self.assertEqual(stage['predicted_ns'],pred[objective][name]);self.assertEqual(stage['output_unit'],'ns')
    bad=copy.deepcopy(bundle);fold=bad['dimension_holdout_diagnostics']['objectives']['handler_ns']['query']['folds'][0];fold['training_cell_ids'].append(fold['held_cell_ids'][0]);bad=h.m.signed({k:v for k,v in bad.items()if k!='model_sha256'},'model_sha256')
    with self.assertRaisesRegex(ValueError,'DIMENSION_TRAIN_HELD'):h.m.validate(bad,old)
if __name__=='__main__':unittest.main()
