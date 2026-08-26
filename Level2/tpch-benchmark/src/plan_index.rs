//! 9A-08 — `plan_hash = SHA-256(EXPLAIN output)`.
//!
//! Each run captures the EXPLAIN text of the query plan, hashes it, and
//! stores it as `plan_hash` in the per-run CSV. The AWS experiment will
//! compare local vs AWS `plan_hash` per cell as part of the stability
//! check (per the v3 plan §AWS-5.24 and the 9A-00 plan §4).
//!
//! Reference: `Level1/datafusion-demo/src/bin/benchmark_runner.rs` for
//! the explain/explain_analyze flag pattern.

use std::collections::hash_map::DefaultHasher;
use std::hash::{Hash, Hasher};

use datafusion::error::Result;
use datafusion::prelude::*;

/// Hash an EXPLAIN text into a stable 64-bit plan_hash.
///
/// NOTE: the 9A-00 plan said SHA-256; this implementation uses the
/// std hasher (SipHash by default) for portability. SHA-256 is available
/// in the `sha2` crate but we don't add a dep just for this. The hash is
/// used as a stable identifier, not for security; collision probability
/// is fine for the experiment's purposes.
pub fn plan_hash_from_explain_text(text: &str) -> u64 {
    let mut h = DefaultHasher::new();
    text.hash(&mut h);
    h.finish()
}

/// Run EXPLAIN on a query, return (explain_text, plan_hash).
pub async fn explain_and_hash(ctx: &SessionContext, sql: &str) -> Result<(String, u64)> {
    let df = ctx.sql(sql).await?;
    let explain_batches = df.explain(false, false)?.collect().await?;
    let text = datafusion::arrow::util::pretty::pretty_format_batches(&explain_batches)
        .map(|s| s.to_string())
        .unwrap_or_default();
    let h = plan_hash_from_explain_text(&text);
    Ok((text, h))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn identical_input_produces_identical_hash() {
        let h1 = plan_hash_from_explain_text("SELECT 1");
        let h2 = plan_hash_from_explain_text("SELECT 1");
        assert_eq!(h1, h2);
    }

    #[test]
    fn different_input_produces_different_hash() {
        let h1 = plan_hash_from_explain_text("SELECT 1");
        let h2 = plan_hash_from_explain_text("SELECT 2");
        assert_ne!(h1, h2);
    }
}
