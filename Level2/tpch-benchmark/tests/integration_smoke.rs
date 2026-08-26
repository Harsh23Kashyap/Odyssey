//! 9A-11 — Integration smoke test.
//!
//! Verifies the 9A-02..9A-10 pipeline without needing a real TPC-H
//! Parquet dataset:
//!   1. `build_session_context` works.
//!   2. `tpch_queries::QUERY_IDS` has all 5 query IDs.
//!   3. Each query template is non-empty and contains SELECT.
//!   4. `validate::expected_output_rows(Q1) == Some(4)`, Q6 == Some(1),
//!      Q3 == Some(10) (canonical LIMIT 10, post-9A-16 fix).
//!   5. `validate::expected_output_rows(Q9|Q18) == None` (data-dependent).
//!
//! The EXPLAIN-on-each-query check is a separate test
//! (`tpch_benchmark_9a11_explain_with_data`) that requires a real
//! dataset at `<test_root>/lineitem.parquet` and is `#[ignore]` by
//! default so `cargo test` doesn't need a dataset.

use tpch_benchmark::config::build_session_context;
use tpch_benchmark::tpch_queries::{sql_for, QUERY_IDS};
use tpch_benchmark::validate::expected_output_rows;

#[tokio::test]
async fn tpch_benchmark_9a11_integration_smoke() {
    // 1. SessionContext builds
    let _ctx = build_session_context();

    // 2. All 5 query IDs present
    assert_eq!(QUERY_IDS.len(), 5);
    for q in QUERY_IDS {
        assert!(sql_for(q).is_some(), "missing SQL template for {q}");
    }

    // 3. Each query template is non-empty and starts with SELECT
    for q in QUERY_IDS {
        let s = sql_for(q).unwrap();
        assert!(!s.trim().is_empty(), "{q} is empty");
        assert!(s.to_ascii_uppercase().contains("SELECT"), "{q} is not a SELECT");
    }

    // 4. expected output rows for Q1 (4), Q6 (1), Q3 (10, canonical LIMIT 10)
    assert_eq!(expected_output_rows("Q1"), Some(4));
    assert_eq!(expected_output_rows("Q6"), Some(1));
    assert_eq!(expected_output_rows("Q3"), Some(10));
    assert_eq!(expected_output_rows("Q9"), None);
    assert_eq!(expected_output_rows("Q18"), None);
}

#[tokio::test]
#[ignore = "requires a real TPC-H Parquet dataset at <dataset_root>"]
async fn tpch_benchmark_9a11_explain_with_data() {
    // This test runs `cargo test tpch_benchmark_9a11_explain_with_data --
    // --ignored --nocapture <dataset_root>` once a real TPC-H dataset is
    // generated (9A-12+). It verifies the full EXPLAIN-and-hash pipeline
    // for all 5 queries.
    let dataset_root = std::env::var("TPCH_DATASET_ROOT")
        .unwrap_or_else(|_| "/Users/harshkashyap/data/tpch-sf1".to_string());
    let dataset_root = std::path::PathBuf::from(dataset_root);
    if !dataset_root.exists() {
        eprintln!(
            "tpch_benchmark_9a11_explain_with_data: dataset_root {} does not exist; skipping",
            dataset_root.display()
        );
        return;
    }
    let ctx = tpch_benchmark::config::build_session_context();
    let _registered = tpch_benchmark::tables::register_tpch_tables(&ctx, &dataset_root)
        .await
        .expect("register_tpch_tables");
    for q in QUERY_IDS {
        let sql = sql_for(q).unwrap();
        let (text, h) = tpch_benchmark::plan_index::explain_and_hash(&ctx, sql)
            .await
            .unwrap_or_else(|e| panic!("EXPLAIN failed for {q}: {e}"));
        assert!(!text.is_empty(), "EXPLAIN for {q} is empty");
        assert!(h != 0, "plan_hash for {q} is zero");
        println!("{q}: plan_hash={h:016x}");
    }
}
