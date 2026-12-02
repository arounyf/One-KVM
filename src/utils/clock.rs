//! Process-wide monotonic clock shared by video and audio.

use std::sync::OnceLock;
use std::time::Instant;

static START: OnceLock<Instant> = OnceLock::new();

pub fn start() -> Instant {
    *START.get_or_init(Instant::now)
}

pub fn elapsed_us() -> i64 {
    start().elapsed().as_micros() as i64
}

pub fn elapsed_ms() -> i64 {
    elapsed_us() / 1000
}
