//! AirFerry AF2 compression codecs (receiver-only subset).

#![forbid(unsafe_code)]

pub mod compress;

#[derive(Debug, thiserror::Error)]
pub enum Error {
    #[error("compression error: {0}")]
    Compress(String),
    #[error("buffer too short: need {need}, have {have}")]
    BufferTooShort { need: usize, have: usize },
}

pub(crate) type Result<T> = core::result::Result<T, Error>;
