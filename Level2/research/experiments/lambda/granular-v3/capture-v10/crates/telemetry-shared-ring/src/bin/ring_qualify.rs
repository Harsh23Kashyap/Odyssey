use std::{env, fs, io::Write, path::PathBuf, process, thread};
use telemetry_shared_ring::{publish, Pop, PublishError, Ring, MAX_PUBLISH_WAIT, RECORD_BYTES};

fn main() {
    if let Err(error) = run() {
        eprintln!("ring_qualify: {error}");
        process::exit(2);
    }
}

fn run() -> std::io::Result<()> {
    let mut args = env::args_os().skip(1);
    let mode = args
        .next()
        .and_then(|s| s.into_string().ok())
        .unwrap_or_default();
    let path = PathBuf::from(
        args.next()
            .ok_or_else(|| std::io::Error::other("missing path"))?,
    );
    match mode.as_str() {
        "create" => {
            let count = args
                .next()
                .and_then(|s| s.into_string().ok())
                .and_then(|s| s.parse().ok())
                .unwrap_or(128u32);
            // SAFETY: this CLI creates a fresh path and its users are required
            // to keep the backing file unchanged except through this protocol.
            let ring = unsafe { Ring::create(&path, count) }?;
            println!("created {:?}", ring.snapshot());
        }
        "write" => {
            // SAFETY: this qualification run assumes all participants use the
            // ring protocol and do not truncate or edit the backing file.
            let ring = unsafe { Ring::open(&path) }?;
            let count = args
                .next()
                .and_then(|s| s.into_string().ok())
                .and_then(|s| s.parse().ok())
                .unwrap_or(1usize);
            for n in 0..count {
                let reservation = ring
                    .try_reserve()
                    .map_err(|e| std::io::Error::other(format!("reserve: {e:?}")))?;
                let mut payload = [0u8; RECORD_BYTES];
                payload[..8].copy_from_slice(&(n as u64).to_le_bytes());
                reservation.commit(&payload);
            }
            println!("wrote {count}: {:?}", ring.snapshot());
        }
        "publish" => {
            // SAFETY: this qualification run assumes all participants use the
            // ring protocol and do not truncate or edit the backing file.
            let ring = unsafe { Ring::open(&path) }?;
            let count = next_u64(&mut args, "missing record count")?;
            let wait_ms = next_u64(&mut args, "missing wait budget milliseconds")?;
            let wait = std::time::Duration::from_millis(wait_ms);
            if wait > MAX_PUBLISH_WAIT {
                return Err(std::io::Error::other(format!(
                    "publish failed: invalid_wait; max_wait_ms={}",
                    MAX_PUBLISH_WAIT.as_millis()
                )));
            }
            let mut total_retries = 0u64;
            let mut total_elapsed_ns = 0u128;
            for ordinal in 0..count {
                let mut payload = [0u8; RECORD_BYTES];
                payload[..8].copy_from_slice(&ordinal.to_le_bytes());
                let receipt = publish(&ring, &payload, wait).map_err(|error| {
                    let detail = match error {
                        PublishError::InvalidWait => "invalid_wait".to_owned(),
                        PublishError::Full(receipt) => format!(
                            "full retries={} elapsed_ns={}",
                            receipt.retries,
                            receipt.elapsed.as_nanos()
                        ),
                        PublishError::Closed => "closed".to_owned(),
                        PublishError::CorruptSlot => "corrupt_slot".to_owned(),
                    };
                    std::io::Error::other(format!(
                        "publish failed at ordinal={ordinal}: {detail}; prior_retries={total_retries}; prior_elapsed_ns={total_elapsed_ns}"
                    ))
                })?;
                total_retries = total_retries.saturating_add(receipt.retries);
                total_elapsed_ns = total_elapsed_ns.saturating_add(receipt.elapsed.as_nanos());
                println!(
                    "published ordinal={ordinal} retries={} elapsed_ns={}",
                    receipt.retries,
                    receipt.elapsed.as_nanos()
                );
            }
            println!(
                "publish complete count={count} total_retries={total_retries} total_elapsed_ns={total_elapsed_ns}: {:?}",
                ring.snapshot()
            );
        }
        "write-tagged" => {
            // SAFETY: this qualification run assumes all participants use the
            // ring protocol and do not truncate or edit the backing file.
            let ring = unsafe { Ring::open(&path) }?;
            let producer = next_u64(&mut args, "missing producer id")?;
            let count = next_u64(&mut args, "missing record count")?;
            for ordinal in 0..count {
                let reservation = ring
                    .try_reserve()
                    .map_err(|e| std::io::Error::other(format!("reserve: {e:?}")))?;
                reservation.commit(&tagged(producer, ordinal));
            }
            println!("wrote producer={producer} count={count}: {:?}", ring.snapshot());
        }
        "close" => {
            // SAFETY: this qualification run assumes all participants use the
            // ring protocol and do not truncate or edit the backing file.
            let ring = unsafe { Ring::open(&path) }?;
            ring.close_producers();
            println!("closed: {:?}", ring.snapshot());
        }
        "crash" => {
            // SAFETY: this qualification run assumes all participants use the
            // ring protocol and do not truncate or edit the backing file.
            let ring = unsafe { Ring::open(&path) }?;
            let _reservation = ring
                .try_reserve()
                .map_err(|e| std::io::Error::other(format!("reserve: {e:?}")))?;
            println!("exiting with an unresolved reservation to simulate producer process death");
            process::exit(0);
        }
        "abandon" => {
            // SAFETY: this qualification run assumes all participants use the
            // ring protocol and do not truncate or edit the backing file.
            let ring = unsafe { Ring::open(&path) }?;
            drop(ring.try_reserve().map_err(|e| std::io::Error::other(format!("reserve: {e:?}")))?);
            println!("reservation explicitly abandoned: {:?}", ring.snapshot());
        }
        "hold-consumer" => {
            // SAFETY: this qualification run assumes all participants use the
            // ring protocol and do not truncate or edit the backing file.
            let ring = unsafe { Ring::open(&path) }?;
            let _consumer = ring.claim_consumer()?;
            let millis = next_u64(&mut args, "missing hold duration")?;
            println!("consumer claimed; holding for {millis}ms");
            std::io::stdout().flush()?;
            thread::sleep(std::time::Duration::from_millis(millis));
        }
        "read" | "slow-read" => {
            // SAFETY: this qualification run assumes all participants use the
            // ring protocol and do not truncate or edit the backing file.
            let ring = unsafe { Ring::open(&path) }?;
            let mut consumer = ring.claim_consumer()?;
            if mode == "slow-read" {
                let millis = args
                    .next()
                    .and_then(|s| s.into_string().ok())
                    .and_then(|s| s.parse().ok())
                    .unwrap_or(250u64);
                thread::sleep(std::time::Duration::from_millis(millis));
            }
            let mut records = 0usize;
            let mut abandoned = 0usize;
            loop {
                match consumer.try_pop() {
                    Pop::Record(_) => records += 1,
                    Pop::Abandoned => abandoned += 1,
                    Pop::Empty => thread::yield_now(),
                    Pop::PendingReservation => {
                        println!(
                            "reader observed pending reservation; stopping without claiming drain"
                        );
                        break;
                    }
                    Pop::Drained => break,
                }
            }
            println!(
                "read records={records} abandoned={abandoned}: {:?}",
                ring.snapshot()
            );
        }
        "verify-tagged-read" => {
            // SAFETY: this qualification run assumes all participants use the
            // ring protocol and do not truncate or edit the backing file.
            let ring = unsafe { Ring::open(&path) }?;
            let mut consumer = ring.claim_consumer()?;
            let writers = next_u64(&mut args, "missing writer count")? as usize;
            let each = next_u64(&mut args, "missing records per writer")? as usize;
            let expected = writers.checked_mul(each).ok_or_else(|| std::io::Error::other("expected record count overflow"))?;
            let mut seen = vec![false; expected];
            let mut records = 0usize;
            loop {
                match consumer.try_pop() {
                    Pop::Record(payload) => {
                        let (producer, ordinal, checksum) = untag(&payload);
                        let index = (producer as usize).checked_mul(each).and_then(|v| v.checked_add(ordinal as usize)).ok_or_else(|| std::io::Error::other("tag index overflow"))?;
                        if producer as usize >= writers || ordinal as usize >= each || index >= expected || checksum != tag_checksum(producer, ordinal) || seen[index] {
                            return Err(std::io::Error::other("tagged record invalid or duplicated"));
                        }
                        seen[index] = true;
                        records += 1;
                    }
                    Pop::Abandoned => return Err(std::io::Error::other("abandoned control slot in tagged stream")),
                    Pop::Empty => thread::yield_now(),
                    Pop::PendingReservation => return Err(std::io::Error::other("pending reservation; not drained")),
                    Pop::Drained => break,
                }
            }
            if records != expected || seen.iter().any(|value| !value) {
                return Err(std::io::Error::other(format!("tagged stream incomplete: got {records}, expected {expected}")));
            }
            println!("verified exact tagged records={records}: {:?}", ring.snapshot());
        }
        "remove" => fs::remove_file(path)?,
        _ => {
            return Err(std::io::Error::other(
                "usage: ring_qualify create|write|write-tagged|publish|close|abandon|abandon-orderly|hold-consumer|read|slow-read|verify-tagged-read|remove PATH [ARGS]",
            ))
        }
    }
    Ok(())
}

fn next_u64(
    args: &mut impl Iterator<Item = std::ffi::OsString>,
    message: &'static str,
) -> std::io::Result<u64> {
    args.next()
        .and_then(|s| s.into_string().ok())
        .and_then(|s| s.parse().ok())
        .ok_or_else(|| std::io::Error::other(message))
}

fn tag_checksum(producer: u64, ordinal: u64) -> u64 {
    producer.rotate_left(17) ^ ordinal.rotate_right(11) ^ 0x5445_4c45_4d45_5452
}

fn tagged(producer: u64, ordinal: u64) -> [u8; RECORD_BYTES] {
    let mut payload = [0u8; RECORD_BYTES];
    payload[0..8].copy_from_slice(&producer.to_le_bytes());
    payload[8..16].copy_from_slice(&ordinal.to_le_bytes());
    payload[16..24].copy_from_slice(&tag_checksum(producer, ordinal).to_le_bytes());
    payload
}

fn untag(payload: &[u8; RECORD_BYTES]) -> (u64, u64, u64) {
    (
        u64::from_le_bytes(payload[0..8].try_into().unwrap()),
        u64::from_le_bytes(payload[8..16].try_into().unwrap()),
        u64::from_le_bytes(payload[16..24].try_into().unwrap()),
    )
}
