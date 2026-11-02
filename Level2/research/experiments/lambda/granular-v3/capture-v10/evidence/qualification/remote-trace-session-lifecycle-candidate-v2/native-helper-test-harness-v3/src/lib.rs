extern crate self as edinburgh_granular_v3;

use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::time::Instant;

pub mod resources;
pub mod s3;

pub async fn traced<F: std::future::Future>(name: &'static str, future: F) -> F::Output {
    if let Some(context) = granular_trace::current() {
        context.instrument(name, future).await
    } else {
        future.await
    }
}
pub fn sha256(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
pub fn elapsed(start: Instant) -> u64 {
    start.elapsed().as_nanos().min(u64::MAX as u128) as u64
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct InputFile {
    pub table: String,
    pub size_bytes: u64,
    pub sha256: String,
    pub rows: u64,
    pub columns: usize,
    #[serde(default)]
    pub key: String,
    #[serde(default)]
    pub version_id: Option<String>,
}
