//! Finite application wall interval. Completion publication is deliberately outside it.
use anyhow::{bail, Context, Result};
use serde_json::{json, Value};
use std::{sync::Mutex, time::Instant};
pub const CONTRACT: &str = "application-future-wall-v1";
fn ns(value: std::time::Duration) -> u64 {
    u64::try_from(value.as_nanos()).expect("monotonic interval exceeds u64 nanoseconds")
}
fn checkpoint(origin: Instant) -> Value {
    granular_trace::telemetry_allocations(|| checkpoint_inner(origin))
}
fn checkpoint_inner(origin: Instant) -> Value {
    let start = Instant::now();
    let raw = edinburgh_granular_v3::resources::snapshot();
    let end = Instant::now();
    let bytes = serde_json::to_vec(&raw)
        .map(|v| v.len())
        .unwrap_or(usize::MAX);
    json!({"sample_start_offset_ns":ns(start.duration_since(origin)),"sample_end_offset_ns":ns(end.duration_since(origin)),
        "duration_ns":ns(end.duration_since(start)),"availability":if bytes<=65536{"MEASURED"}else{"OVERSIZE_UNAVAILABLE"},
        "raw":if bytes<=65536{raw}else{Value::Null},"raw_size_bytes":bytes,
        "scope":"Process including recorder/internal collector; cgroup not assumed query-isolated. Sampling overhead is included in this sample window."})
}
pub struct ApplicationClock {
    origin: Instant,
    start: Instant,
    before: Value,
    prefix: Mutex<Option<(Instant, Value)>>,
}
impl ApplicationClock {
    pub fn start() -> Self {
        let origin = Instant::now();
        let before = checkpoint(origin);
        let prefix = Mutex::new(None);
        let start = Instant::now();
        Self {
            origin,
            start,
            before,
            prefix,
        }
    }
    pub fn start_instant(&self) -> Instant {
        self.start
    }
    /// The checkpoint Instant is shared by the saved prefix and direct suffix.
    pub fn prefix_checkpoint(&self) -> Result<u64> {
        let end = Instant::now();
        let mut slot = self
            .prefix
            .lock()
            .map_err(|_| anyhow::anyhow!("application clock poisoned"))?;
        if slot.is_some() {
            bail!("application prefix checkpoint repeated")
        }
        let duration = ns(end.duration_since(self.start));
        // This resource read occurs after the prefix and therefore inside finalization.
        *slot = Some((end, checkpoint(self.origin)));
        Ok(duration)
    }
    pub fn completion(&self, end: Instant, identity: &Value, ok: bool) -> Result<Value> {
        let slot = self
            .prefix
            .lock()
            .map_err(|_| anyhow::anyhow!("application clock poisoned"))?;
        let full = ns(end.duration_since(self.start));
        let prefix = slot.as_ref().map(|(p, _)| ns(p.duration_since(self.start)));
        let suffix = slot.as_ref().map(|(p, _)| ns(end.duration_since(*p)));
        if let (Some(p), Some(s)) = (prefix, suffix) {
            if p.checked_add(s) != Some(full) {
                bail!("application partition mismatch")
            }
        }
        let mut value = identity.clone();
        let object = value
            .as_object_mut()
            .context("application identity must be an object")?;
        object.insert("contract".into(), json!(CONTRACT));
        object.insert("boundary".into(), json!(CONTRACT));
        object.insert("application_result_ok".into(), json!(ok));
        object.insert(
            "application_stages_ns".into(),
            json!({"handler_ns":full,"handler_prefix_ns":prefix,"finalization_suffix_ns":suffix}),
        );
        object.insert("availability".into(),json!({"handler_ns":"MEASURED","handler_prefix_ns":if prefix.is_some(){"MEASURED"}else{"NOT_REACHED"},"finalization_suffix_ns":if suffix.is_some(){"MEASURED"}else{"NOT_REACHED"}}));
        object.insert(
            "clock".into(),
            json!("std::time::Instant; integer nanoseconds; invocation scoped"),
        );
        object.insert(
            "clock_domain".into(),
            json!(format!(
                "{}:{}",
                identity["process_uuid"].as_str().unwrap_or("unknown"),
                identity["request_id"].as_str().unwrap_or("unknown")
            )),
        );
        object.insert(
            "application_start_offset_ns".into(),
            json!(ns(self.start.duration_since(self.origin))),
        );
        object.insert(
            "application_prefix_offset_ns".into(),
            json!(slot
                .as_ref()
                .map(|(p, _)| ns(p.duration_since(self.origin)))),
        );
        object.insert(
            "application_end_offset_ns".into(),
            json!(ns(end.duration_since(self.origin))),
        );
        object.insert("resource_checkpoints".into(),json!({"observer_origin":"invocation-local monotonic origin before before-invoke sample","before_invoke":self.before,"after_prefix":slot.as_ref().map(|(_,v)|v),"after_invoke":checkpoint(self.origin),"sampler_scope":"Existing100ms sampler ends before finalization; these bounded checkpoints do not claim continuous finalizer sampling."}));
        object.insert(
            "outside_boundary".into(),
            json!([
                "after-invoke resource sample",
                "completion encoding/publication",
                "terminal marker publication",
                "Lambda runtime response serialization/transport",
                "AWS/controller boundaries"
            ]),
        );
        Ok(value)
    }
}
pub fn observer_destination(
    frozen: &Value,
    request: &Value,
    request_id: &str,
) -> Result<(String, String)> {
    let safe = |s: &str| {
        !s.is_empty()
            && s.len() <= 160
            && s.bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"_- .".contains(&b))
            && !s.contains(' ')
    };
    let campaign = frozen["campaign_id"]
        .as_str()
        .context("compiled campaign")?;
    if request["campaign_id"] != campaign
        || frozen["application_timing_contract"] != CONTRACT
        || request["application_timing_contract"] != CONTRACT
    {
        bail!("completion observer contract/campaign mismatch")
    }
    let block = request["block"].as_str().context("block")?;
    let cell = request["cell_id"].as_str().context("cell")?;
    let attempt = request["attempt_id"].as_str().context("attempt")?;
    if ![block, cell, attempt, request_id].iter().all(|s| safe(s))
        || frozen["blocks"].get(block).is_none()
    {
        bail!("completion observer identity invalid")
    }
    let prefix = format!(
        "{}/{}/{}/{}",
        frozen["aws"]["artifact_prefix"]
            .as_str()
            .context("compiled prefix")?,
        if block == "reserve" {
            "sealed-reserve"
        } else {
            block
        },
        cell,
        attempt
    );
    let bucket = frozen["aws"]["bucket"]
        .as_str()
        .context("compiled bucket")?;
    if request["artifact_prefix"] != prefix || request["artifact_bucket"] != bucket {
        bail!("completion observer destination mismatch")
    }
    Ok((
        bucket.into(),
        format!("{prefix}/application-completion/{request_id}.json"),
    ))
}
#[cfg(test)]
mod tests {
    use super::*;
    fn clock() -> ApplicationClock {
        let start = Instant::now();
        ApplicationClock {
            origin: start,
            start,
            before: Value::Null,
            prefix: Mutex::new(None),
        }
    }
    #[test]
    fn exact_partition_and_early_failure() {
        let c = clock();
        let prefix = c.start + std::time::Duration::from_nanos(41);
        *c.prefix.lock().unwrap() = Some((prefix, Value::Null));
        let v = c
            .completion(
                c.start + std::time::Duration::from_nanos(97),
                &json!({"request_id":"one","process_uuid":"p"}),
                true,
            )
            .unwrap();
        assert_eq!(
            v["application_stages_ns"],
            json!({"handler_ns":97,"handler_prefix_ns":41,"finalization_suffix_ns":56})
        );
        let other = clock();
        let failed = other
            .completion(
                other.start + std::time::Duration::from_nanos(19),
                &json!({"request_id":"two","process_uuid":"p"}),
                false,
            )
            .unwrap();
        assert_eq!(failed["application_stages_ns"]["handler_ns"], 19);
        assert!(failed["application_stages_ns"]["handler_prefix_ns"].is_null());
        assert!(failed["application_stages_ns"]["finalization_suffix_ns"].is_null());
        assert_eq!(
            failed["availability"]["finalization_suffix_ns"],
            "NOT_REACHED"
        );
        assert_eq!(failed["application_result_ok"], false);
        let failed_after = c
            .completion(
                c.start + std::time::Duration::from_nanos(97),
                &json!({"request_id":"one","process_uuid":"p"}),
                false,
            )
            .unwrap();
        assert_eq!(
            failed_after["application_stages_ns"],
            v["application_stages_ns"]
        );
    }
    #[test]
    fn actual_monotonic_clock_serializes_exact_contract_fixture() {
        let identity = json!({"request_id":"00000000-0000-0000-0000-000000000001","campaign_id":"lambda-granular-v3-capture-r9","block":"readiness","cell_id":"fixture","attempt_id":"00000000-0000-0000-0000-000000000002","process_uuid":"00000000-0000-0000-0000-000000000003","build_id":"1".repeat(64),"config_id":"2".repeat(64),"identities":{"build":"1".repeat(64),"config":"2".repeat(64),"data":"3".repeat(64),"sql":"4".repeat(64)}});
        let clock = ApplicationClock::start();
        let prefix = clock.prefix_checkpoint().unwrap();
        let end = Instant::now();
        let completion = clock.completion(end, &identity, true).unwrap();
        let stages = &completion["application_stages_ns"];
        assert_eq!(stages["handler_prefix_ns"], prefix);
        assert_eq!(
            completion["application_end_offset_ns"].as_u64().unwrap()
                - completion["application_start_offset_ns"].as_u64().unwrap(),
            stages["handler_ns"].as_u64().unwrap()
        );
        assert_eq!(
            completion["application_prefix_offset_ns"].as_u64().unwrap()
                - completion["application_start_offset_ns"].as_u64().unwrap(),
            prefix
        );
        let bytes = serde_json::to_vec(&completion).unwrap();
        let decoded: Value = serde_json::from_slice(&bytes).unwrap();
        assert_eq!(decoded, completion);
        if let Ok(path) = std::env::var("R9_COMPLETION_FIXTURE_PATH") {
            use std::io::Write;
            let envelope = json!({"scope":"SYNTHETIC_LOCAL_CONTRACT_FIXTURE_NO_QUERY_NO_LAMBDA","completion":completion,"serialized_json":String::from_utf8(bytes.clone()).unwrap(),"sha256":edinburgh_granular_v3::sha256(&bytes),"bytes":bytes.len()});
            let mut file = std::fs::OpenOptions::new()
                .create_new(true)
                .write(true)
                .open(path)
                .unwrap();
            file.write_all(&serde_json::to_vec_pretty(&envelope).unwrap())
                .unwrap();
            file.sync_all().unwrap();
        }
    }
    #[test]
    fn repeated_checkpoint_is_rejected() {
        let c = clock();
        assert!(c.prefix_checkpoint().is_ok());
        assert!(c.prefix_checkpoint().is_err());
    }
    #[test]
    fn observer_destination_is_frozen_and_sealed() {
        let f = json!({"campaign_id":"r9","application_timing_contract":CONTRACT,"blocks":{"reserve":{}},"aws":{"artifact_prefix":"campaigns/r9","bucket":"b"}});
        let mut r = json!({"campaign_id":"r9","application_timing_contract":CONTRACT,"block":"reserve","cell_id":"c","attempt_id":"a","artifact_prefix":"campaigns/r9/sealed-reserve/c/a","artifact_bucket":"b"});
        assert_eq!(
            observer_destination(&f, &r, "req").unwrap(),
            (
                "b".into(),
                "campaigns/r9/sealed-reserve/c/a/application-completion/req.json".into()
            )
        );
        r["artifact_prefix"] = json!("campaigns/r9/reserve/c/a");
        assert!(observer_destination(&f, &r, "req").is_err());
        r["artifact_prefix"] = json!("campaigns/r9/sealed-reserve/c/a");
        r["artifact_bucket"] = json!("other");
        assert!(observer_destination(&f, &r, "req").is_err());
        r["artifact_bucket"] = json!("b");
        r["application_timing_contract"] = Value::Null;
        assert!(observer_destination(&f, &r, "req").is_err());
    }
}
