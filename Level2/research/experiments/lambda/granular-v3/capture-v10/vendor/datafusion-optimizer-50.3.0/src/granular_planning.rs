pub(crate) fn plan_hash(text: String) -> String { use sha2::{Digest,Sha256}; format!("{:x}",Sha256::digest(text.as_bytes())) }
