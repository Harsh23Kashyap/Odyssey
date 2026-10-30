import importlib.util,tempfile,unittest,json
from pathlib import Path
H=Path(__file__).resolve().parent
def load(name):
 s=importlib.util.spec_from_file_location('fixture_'+name,H/(name+'.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
p=load('prepare_runner');o=load('observer')
class Fixture(unittest.TestCase):
 def test_render_exact_source_no_binary_or_limit_rewrite(self):
  base=(p.ROOT/p.BASE).read_text();text=p.render(base);compile(text,'rendered','exec')
  for token in ['77c88b976c0a032bb0cc7386863eb18ac4a33b9ca18f08bb80f94b9791f65564','197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219','13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb']:
   self.assertIn(token,text)
  self.assertIn('for cycle in range(8)',text);self.assertIn("receipt.get('trace_complete') is not True",text);self.assertIn('owner=next',text)
  with self.assertRaisesRegex(ValueError,'BASE_RUNNER_DRIFT'):p.render(base+'\n')
 def test_fake_proc_identity_maps_and_bound(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp);proc=root/'proc';base=proc/'12';base.mkdir(parents=True);(base/'task/12').mkdir(parents=True)
   (base/'stat').write_text('12 (helper name) '+' '.join(['S']+['0']*18+['123']+['0']*5));(base/'status').write_text('VmSize: 100 kB\n');(base/'maps').write_text('mapping\n');out=root/'out';out.mkdir();observer=o.Observer(out,proc,maximum=3);observer.bind(12);observer.trace_put('warm-00-00');observer.trace_put('warm-00-00');observer.snapshot('AFTER_COMPLETE_RECEIPT','warm-00-00')
   rows=[json.loads(x)for x in (out/'checkpoints.jsonl').read_text().splitlines()];self.assertEqual(len(rows),3);self.assertTrue(all(x['task_ids']==[12]for x in rows));self.assertFalse(rows[1]['ready_witness_is_exact_begin_timestamp'])
   with self.assertRaisesRegex(RuntimeError,'CHECKPOINT_BOUND'):observer.snapshot('extra','extra')
 def test_pid_replacement_refuses_before_more_evidence(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp);base=root/'12';base.mkdir();(base/'task').mkdir();(base/'stat').write_text('12 (x) '+' '.join(['S']+['0']*18+['1']));(base/'status').write_text('');(base/'maps').write_text('');out=root/'out';out.mkdir();observer=o.Observer(out,root);observer.bind(12);(base/'stat').write_text('12 (x) '+' '.join(['S']+['0']*18+['2']))
   with self.assertRaisesRegex(RuntimeError,'PID_REUSED'):observer.snapshot('bad','bad')
if __name__=='__main__':unittest.main()
