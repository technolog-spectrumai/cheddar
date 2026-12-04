//! A document's version when it gives none: `sha256:` of its canonical JSON (keys sorted, no spaces), as the
//! Python's `json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False)`.
use serde_json::Value as J;
use sha2::{Digest, Sha256};

pub fn canonical(v: &J) -> String {
    serde_json::to_string(v).unwrap_or_default() // serde_json's maps are sorted
}

pub fn hex16(s: &str) -> String {
    let d = Sha256::digest(s.as_bytes());
    d.iter().take(8).map(|b| format!("{:02x}", b)).collect()
}
