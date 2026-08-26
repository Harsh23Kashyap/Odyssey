//! 9A-04 — TPC-H query SQL templates (Q1, Q3, Q6, Q9, Q18).
//!
//! The 5 representative queries selected for the cost-model experiment
//! (per `Level2/research/tpch/representative_queries/representative-queries.md`
//! and the mentor's July 2026 review).
//!
//! Q1: scan+agg. Q6: scan+filter. Q3: 3-join. Q9: 6-join. Q18: subquery.
//!
//! All queries are standard TPC-H SQL; they are NOT TPC-H spec parameters
//! (no `:1`, `:2` substitutions) so each runs at its declared scale factor.

use datafusion::error::Result;
use datafusion::prelude::*;

/// The 5 representative query IDs.
pub const QUERY_IDS: &[&str] = &["Q1", "Q3", "Q6", "Q9", "Q18"];

/// Return the SQL template for the given query id.
pub fn sql_for(query_id: &str) -> Option<&'static str> {
    match query_id {
        "Q1" => Some(Q1),
        "Q3" => Some(Q3),
        "Q6" => Some(Q6),
        "Q9" => Some(Q9),
        "Q18" => Some(Q18),
        _ => None,
    }
}

/// Q1 — Pricing Summary Report Query (scan + aggregate, 1 lineitem pass).
pub const Q1: &str = r#"
SELECT
    l_returnflag,
    l_linestatus,
    SUM(l_quantity)                                       AS sum_qty,
    SUM(l_extendedprice)                                  AS sum_base_price,
    SUM(l_extendedprice * (1 - l_discount))                AS sum_disc_price,
    SUM(l_extendedprice * (1 - l_discount) * (1 + l_tax))  AS sum_charge,
    AVG(l_quantity)                                       AS avg_qty,
    AVG(l_extendedprice)                                  AS avg_price,
    AVG(l_discount)                                       AS avg_disc,
    COUNT(*)                                              AS count_order
FROM
    lineitem
WHERE
    l_shipdate <= DATE '1998-12-01' - INTERVAL '90' DAY
GROUP BY
    l_returnflag, l_linestatus
ORDER BY
    l_returnflag, l_linestatus
"#;

/// Q3 — Shipping Priority Query (3-table join: customer, orders, lineitem).
pub const Q3: &str = r#"
SELECT
    l_orderkey,
    SUM(l_extendedprice * (1 - l_discount)) AS revenue,
    o_orderdate,
    o_shippriority
FROM
    customer,
    orders,
    lineitem
WHERE
    c_mktsegment = 'BUILDING'
    AND c_custkey = o_custkey
    AND l_orderkey = o_orderkey
    AND o_orderdate <  DATE '1995-03-15'
    AND l_shipdate  >  DATE '1995-03-15'
GROUP BY
    l_orderkey, o_orderdate, o_shippriority
ORDER BY
    revenue DESC, o_orderdate
LIMIT 10
"#;

/// Q6 — Forecasting Revenue Change Query (scan + filter, 1 lineitem pass).
pub const Q6: &str = r#"
SELECT
    SUM(l_extendedprice * l_discount) AS revenue
FROM
    lineitem
WHERE
    l_shipdate >= DATE '1994-01-01'
    AND l_shipdate <  DATE '1995-01-01'
    AND l_discount   BETWEEN 0.05 AND 0.07
    AND l_quantity   < 24
"#;

/// Q9 — Product Type Profit Measure Query (6-table join: lineitem, part,
/// supplier, nation, region, partsupp, orders).
pub const Q9: &str = r#"
SELECT
    nation,
    o_year,
    SUM(amount) AS sum_profit
FROM (
    SELECT
        n_name                                            AS nation,
        EXTRACT(YEAR FROM o_orderdate)                   AS o_year,
        l_extendedprice * (1 - l_discount) - ps_supplycost * l_quantity
                                                          AS amount
    FROM
        part,
        supplier,
        lineitem,
        partsupp,
        orders,
        nation
    WHERE
        s_suppkey   = l_suppkey
        AND ps_suppkey = l_suppkey
        AND ps_partkey = l_partkey
        AND p_partkey = l_partkey
        AND o_orderkey = l_orderkey
        AND s_nationkey = n_nationkey
        AND p_name LIKE '%green%'
) AS profit
GROUP BY
    nation, o_year
ORDER BY
    nation, o_year DESC
"#;

/// Q18 — Large Volume Customer Query (subquery + 3-join: customer, orders,
/// lineitem).
pub const Q18: &str = r#"
SELECT
    c_name,
    c_custkey,
    o_orderkey,
    o_orderdate,
    o_totalprice,
    SUM(l_quantity) AS sum_qty
FROM
    customer,
    orders,
    lineitem
WHERE
    o_orderkey IN (
        SELECT l_orderkey
        FROM lineitem
        GROUP BY l_orderkey
        HAVING SUM(l_quantity) > 312
    )
    AND c_custkey = o_custkey
    AND o_orderkey = l_orderkey
GROUP BY
    c_name, c_custkey, o_orderkey, o_orderdate, o_totalprice
ORDER BY
    o_totalprice DESC, o_orderdate
LIMIT 100
"#;

/// Build a logical plan for a query. Caller decides whether to `collect()`
/// or `explain()`. Returns Err if the query id is unknown or the parse fails.
pub async fn build_plan(ctx: &SessionContext, query_id: &str) -> Result<datafusion::dataframe::DataFrame> {
    let sql = sql_for(query_id)
        .ok_or_else(|| datafusion::error::DataFusionError::Plan(format!("unknown query id: {query_id}")))?;
    ctx.sql(sql).await
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_five_queries_present() {
        for q in QUERY_IDS {
            assert!(sql_for(q).is_some(), "{q} not in sql_for");
        }
    }

    #[test]
    fn queries_are_nonempty() {
        for q in QUERY_IDS {
            let s = sql_for(q).unwrap();
            assert!(!s.trim().is_empty(), "{q} is empty");
            assert!(s.to_uppercase().contains("SELECT"), "{q} is not a SELECT");
        }
    }
}
