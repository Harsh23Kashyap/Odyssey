use datafusion::prelude::*;

#[tokio::main]
async fn main() -> datafusion::error::Result<()> {
    let ctx = SessionContext::new();

    ctx.register_parquet(
        "employees",
        concat!(env!("CARGO_MANIFEST_DIR"), "/data/employees.parquet"),
        ParquetReadOptions::default(),
    )
    .await?;

    let df = ctx
        .sql(
            "
            SELECT *
            FROM employees 
            ",
        )
        .await?;

    let explain = df.clone().explain(false, false)?.collect().await?;
    datafusion::arrow::util::pretty::print_batches(&explain)?;

    let results = df.collect().await?;
    datafusion::arrow::util::pretty::print_batches(&results)?;
    println!("Number of batches: {}", results.len());

    for batch in &results {
        println!("Rows: {}", batch.num_rows());
        println!("Columns: {}", batch.num_columns());
    }

    Ok(())
}
