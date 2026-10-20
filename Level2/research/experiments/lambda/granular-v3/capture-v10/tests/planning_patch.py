"""Pinned additive planning probes; optimizer order and return values are unchanged."""
from pathlib import Path
import shutil
R=Path(__file__).resolve().parents[1]
REG=Path.home()/'.cargo/registry/src/index.crates.io-1949cf8c6b5b557f'
def patch(crate,file,old,new):
 p=R/'vendor'/crate/file;s=p.read_text()
 if new in s:return
 if s.count(old)!=1:raise RuntimeError(f'patch anchor mismatch {file}: {s.count(old)}')
 p.write_text(s.replace(old,new))
for crate in ['datafusion-50.3.0','datafusion-optimizer-50.3.0']:
 target=R/'vendor'/crate
 if not target.exists():shutil.copytree(REG/crate,target,ignore=shutil.ignore_patterns('.cargo-ok','.cargo-checksum.json'))
 manifest=target/'Cargo.toml';s=manifest.read_text()
 if '[dependencies.granular-trace]' not in s:s+='\n[dependencies.granular-trace]\npath = "../../crates/granular-trace"\n\n[dependencies.sha2]\nversion = "0.10"\n'
 if '[dependencies.serde_json]' not in s:s+='\n[dependencies.serde_json]\nversion = "1"\n'
 manifest.write_text(s)
 (target/'src/granular_planning.rs').write_text('pub(crate) fn plan_hash(text: String) -> String { use sha2::{Digest,Sha256}; format!("{:x}",Sha256::digest(text.as_bytes())) }\n')
 p=target/'src/lib.rs';s=p.read_text()
 if 'mod granular_planning;' not in s:s+='\nmod granular_planning;\n'
 p.write_text(s)
patch('datafusion-50.3.0','src/execution/session_state.rs','    ) -> datafusion_common::Result<Statement> {\n        let dialect =','    ) -> datafusion_common::Result<Statement> {\n        let _granular_parse = granular_trace::span("planning.sql_parse");\n        let dialect =')
patch('datafusion-optimizer-50.3.0','src/optimizer.rs','            for rule in &self.rules {\n                // If skipping','''            for rule in &self.rules {
                if granular_trace::current().is_some() { granular_trace::event("planning.logical_rule.before", serde_json::json!({"rule":rule.name(),"pass":i,"plan_sha256":crate::granular_planning::plan_hash(new_plan.display_indent_schema().to_string())})); }
                let mut granular_rule = granular_trace::span("planning.logical_optimizer.rule");
                // If skipping''')
patch('datafusion-optimizer-50.3.0','src/optimizer.rs','                // Handle results\n                match (result, prev_plan)','''                if result.is_err() { if let Some(timing)=granular_rule.as_mut(){timing.error();} }
                drop(granular_rule);
                if let Ok(transformed)=&result { if granular_trace::current().is_some() { granular_trace::event("planning.logical_rule.after", serde_json::json!({"rule":rule.name(),"pass":i,"plan_sha256":crate::granular_planning::plan_hash(transformed.data.display_indent_schema().to_string())})); } }
                // Handle results
                match (result, prev_plan)''')
patch('datafusion-50.3.0','src/physical_planner.rs','        for optimizer in optimizers {\n            let before_schema','''        for optimizer in optimizers {
            if granular_trace::current().is_some(){granular_trace::event("planning.physical_rule.before", serde_json::json!({"rule":optimizer.name(),"plan_sha256":crate::granular_planning::plan_hash(displayable(new_plan.as_ref()).indent(true).to_string())}));}
            let before_schema''')
patch('datafusion-50.3.0','src/physical_planner.rs','            new_plan = optimizer\n                .optimize(new_plan, session_state.config_options())','            new_plan = granular_trace::measure("planning.physical_optimizer.rule", || optimizer\n                .optimize(new_plan, session_state.config_options()))')
patch('datafusion-50.3.0','src/physical_planner.rs','            observer(new_plan.as_ref(), optimizer.as_ref())','''            if granular_trace::current().is_some(){granular_trace::event("planning.physical_rule.after", serde_json::json!({"rule":optimizer.name(),"plan_sha256":crate::granular_planning::plan_hash(displayable(new_plan.as_ref()).indent(true).to_string())}));}
            observer(new_plan.as_ref(), optimizer.as_ref())''')
p=R/'Cargo.toml';s=p.read_text();anchor='[patch.crates-io]\n';entry='datafusion = { path = "vendor/datafusion-50.3.0" }\ndatafusion-optimizer = { path = "vendor/datafusion-optimizer-50.3.0" }\n'
if entry not in s:s=s.replace(anchor,anchor+entry)
p.write_text(s)
print('Pinned planning patches applied; runtime qualification still required.')

patch('datafusion-optimizer-50.3.0','src/analyzer/mod.rs',"""        for rule in rules {
            new_plan = rule
                .analyze(new_plan, config)
                .map_err(|e| e.context(rule.name()))?;
            log_plan(rule.name(), &new_plan);""","""        for (rule_index, rule) in rules.enumerate() {
            if granular_trace::current().is_some(){granular_trace::event("planning.analyzer_rule.before",serde_json::json!({"rule":rule.name(),"rule_index":rule_index,"plan_sha256":crate::granular_planning::plan_hash(new_plan.display_indent_schema().to_string())}));}
            new_plan = granular_trace::measure("planning.analyzer.rule",||rule
                .analyze(new_plan, config))
                .map_err(|e| e.context(rule.name()))?;
            if granular_trace::current().is_some(){granular_trace::event("planning.analyzer_rule.after",serde_json::json!({"rule":rule.name(),"rule_index":rule_index,"plan_sha256":crate::granular_planning::plan_hash(new_plan.display_indent_schema().to_string())}));}
            log_plan(rule.name(), &new_plan);""")
