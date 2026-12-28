use anyhow::{bail, Context, Result};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::{HashSet, VecDeque},
    fs::{self, OpenOptions},
    io::Write,
    path::{Path, PathBuf},
    time::{Instant, SystemTime, UNIX_EPOCH},
};
use transfer_engine::{
    ingest_status::{INGEST_ERROR, RELOCKED_BIT},
    ReceiverSession,
};

// AF2 Manifest entry kind 3 = DIRECTORY (SPEC §7).
const KIND_DIRECTORY: u8 = 3;
// ingest_status bit 2: this frame completed the Manifest.
const MANIFEST_READY_BIT: u64 = 1 << 2;

#[derive(Clone)]
struct EntryInfo {
    kind: u8,
    path: String,
    offset: u64,
    size: u64,
}

#[derive(Clone)]
struct SessionInfo {
    transfer_id: String,
    entries: Vec<EntryInfo>,
    total_raw_size: u64,
}

pub struct Receiver {
    session: ReceiverSession,
    output: PathBuf,
    max_size: u64,
    started: Option<Instant>,
    rates: VecDeque<(Instant, u64)>,
    info: Option<SessionInfo>,
    root_checked: bool,
    saved: bool,
}

impl Receiver {
    pub fn new(output: &Path, max_size: u64) -> Result<Self> {
        fs::create_dir_all(output)?;
        Ok(Self {
            session: ReceiverSession::new(),
            output: output.into(),
            max_size,
            started: None,
            rates: VecDeque::new(),
            info: None,
            root_checked: false,
            saved: false,
        })
    }

    pub fn progress(&self) -> Value {
        let p = self.session.progress();
        if !p.meta_confirmed {
            return Value::Null;
        }
        let file = self
            .info
            .as_ref()
            .and_then(|info| {
                info.entries
                    .iter()
                    .find(|entry| entry.kind != KIND_DIRECTORY)
                    .map(|entry| entry.path.clone())
            })
            .unwrap_or_default();
        json!({
            "file": file,
            "received_symbols": p.useful_symbols,
            "total_symbols": p.total_symbols,
            "symbol_size": p.symbol_size,
            "bytes_per_second": self.rate(p.useful_symbols, p.symbol_size),
            "decoded_fraction": p.decoded_fraction(),
            "meta_confirmed": p.meta_confirmed,
        })
    }

    fn refresh_info(&mut self) -> Result<()> {
        let snapshot: Value = serde_json::from_str(&self.session.snapshot_json())
            .context("Invalid AirFerry session snapshot")?;
        let transfer_id = snapshot
            .get("transfer_id_hex")
            .and_then(Value::as_str)
            .unwrap_or_default()
            .to_owned();
        if transfer_id.is_empty() {
            self.info = None;
            return Ok(());
        }
        let total_raw_size = snapshot
            .get("total_raw_size")
            .and_then(Value::as_u64)
            .unwrap_or(0);
        if total_raw_size > self.max_size {
            bail!("Transfer exceeds configured size budget");
        }
        let entries = snapshot
            .get("entries")
            .and_then(Value::as_array)
            .map(|entries| {
                entries
                    .iter()
                    .filter_map(|entry| {
                        Some(EntryInfo {
                            kind: u8::try_from(entry.get("kind")?.as_u64()?).ok()?,
                            path: entry.get("path")?.as_str()?.to_owned(),
                            offset: entry.get("offset")?.as_u64()?,
                            size: entry.get("size")?.as_u64()?,
                        })
                    })
                    .collect()
            })
            .unwrap_or_default();
        self.info = Some(SessionInfo {
            transfer_id,
            entries,
            total_raw_size,
        });
        Ok(())
    }

    #[cfg(test)]
    pub fn ingest(&mut self, bytes: &[u8]) -> Result<Option<Value>> {
        self.ingest_sequenced(bytes, 0)
    }

    pub fn ingest_sequenced(&mut self, bytes: &[u8], _sequence: u64) -> Result<Option<Value>> {
        if self.saved {
            return Ok(None);
        }
        let word = self.session.ingest(bytes);
        if word == INGEST_ERROR {
            return Ok(None);
        }
        if word & RELOCKED_BIT != 0 {
            self.info = None;
            self.root_checked = false;
            self.started = None;
            self.rates.clear();
        }

        let progress = self.session.progress();
        if progress.meta_confirmed {
            if self.started.is_none() {
                self.started = Some(Instant::now());
                self.rates.push_back((Instant::now(), 0));
            }
            if !self.root_checked || word & MANIFEST_READY_BIT != 0 {
                self.refresh_info()?;
                self.root_checked = true;
            }
            let now = Instant::now();
            let useful = u64::from(progress.useful_symbols);
            if self.rates.back().is_none_or(|(_, count)| *count != useful) {
                self.rates.push_back((now, useful));
            }
            while self.rates.len() > 1
                && (now.duration_since(self.rates[0].0).as_secs_f64() > 3.0
                    || self.rates.len() > 4096)
            {
                self.rates.pop_front();
            }
        }

        if !self.session.is_complete() {
            return Ok(None);
        }
        let Some(info) = self.info.as_ref().cloned() else {
            return Ok(None);
        };
        if info.entries.is_empty() {
            // Chunks may finish before the Manifest arrives; wait for it.
            return Ok(None);
        }
        if info.total_raw_size > self.max_size {
            bail!("Transfer exceeds configured size budget");
        }
        let stream = self
            .session
            .assemble_all()
            .context("Incomplete recovered payload")?;
        if stream.len() as u64 > self.max_size {
            bail!("Recovered payload exceeds configured size budget");
        }
        if !self.session.verify_final_stream(&stream) {
            bail!("Recovered stream verification failed");
        }

        let files: Vec<&EntryInfo> = info
            .entries
            .iter()
            .filter(|entry| entry.kind != KIND_DIRECTORY)
            .collect();
        if files.is_empty() {
            bail!("Manifest contains no files");
        }
        let multiple = files.len() > 1;
        let prefix: String = info.transfer_id.chars().take(32).collect();
        let mut used_names = HashSet::new();
        let mut saved_paths = Vec::new();
        let mut first_display = String::new();
        for (index, entry) in files.iter().enumerate() {
            let start = usize::try_from(entry.offset).context("Entry offset out of range")?;
            let size = usize::try_from(entry.size).context("Entry size out of range")?;
            let end = start.checked_add(size).context("Entry range overflow")?;
            let data = stream.get(start..end).context("Incomplete entry payload")?;
            let mut display = if multiple {
                safe_filename(&entry.path.replace('/', "_"))
            } else {
                safe_filename(&entry.path)
            };
            if multiple && !used_names.insert(display.clone()) {
                display = format!("{}-{}", display, index);
                used_names.insert(display.clone());
            }
            let destination = self.output.join(format!("{prefix}-{display}"));
            write_file_unique(&self.output, &destination, data)?;
            saved_paths.push(destination);
            if index == 0 {
                first_display = display;
            }
        }

        let bytes = stream.len() as u64;
        let hash = sha256_hex(&stream);
        let receive_seconds = self
            .started
            .take()
            .map(|start| start.elapsed().as_secs_f64())
            .unwrap_or(0.0);
        self.saved = true;
        let filename = if files.len() == 1 {
            first_display
        } else {
            format!("{} (+{} files)", first_display, files.len() - 1)
        };
        Ok(Some(json!({
            "state": "saved",
            "path": saved_paths[0],
            "filename": filename,
            "bytes": bytes,
            "sha256": hash,
            "receive_seconds": receive_seconds,
            "bytes_per_second": bytes as f64 / receive_seconds.max(0.001),
        })))
    }

    fn rate(&self, received: u32, symbol_size: u32) -> f64 {
        // Unique-symbol delta × symbol size / elapsed, over a three-second
        // sliding window. Repeated QR codes add no speed.
        let now = Instant::now();
        let Some(&(start, count)) = self
            .rates
            .iter()
            .find(|(t, _)| now.duration_since(*t).as_secs_f64() <= 3.0)
        else {
            return 0.0;
        };
        let elapsed = now.duration_since(start).as_secs_f64();
        if elapsed < 0.2 {
            return 0.0;
        }
        f64::from(received.saturating_sub(count.min(u64::from(u32::MAX)) as u32))
            * f64::from(symbol_size)
            / elapsed
    }
}

fn sha256_hex(data: &[u8]) -> String {
    format!("{:x}", Sha256::digest(data))
}

fn write_file_unique(output: &Path, destination: &Path, data: &[u8]) -> Result<()> {
    let name = destination
        .file_name()
        .and_then(|name| name.to_str())
        .context("Invalid destination file name")?;
    let nonce = SystemTime::now()
        .duration_since(UNIX_EPOCH)?
        .as_nanos();
    let temp = output.join(format!(
        ".airferry-{}-{nonce}-{}.part",
        std::process::id(),
        name.len()
    ));
    let hash = sha256_hex(data);
    let mut out = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&temp)?;
    let result = (|| -> Result<()> {
        out.write_all(data)?;
        out.sync_all()?;
        match fs::hard_link(&temp, destination) {
            Ok(()) => (),
            Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => {
                // A repeated optical transmission after a restart is harmless.
                // Verify the existing result; never replace a different file.
                if fs::metadata(destination)?.len() != data.len() as u64
                    || sha256_hex(&fs::read(destination)?) != hash
                {
                    bail!("A different file already exists at the destination");
                }
            }
            Err(error) => return Err(error.into()),
        }
        Ok(())
    })();
    drop(out);
    let _ = fs::remove_file(&temp);
    result
}

fn safe_filename(name: &str) -> String {
    let basename = name.rsplit(['/', '\\']).next().unwrap_or("");
    // Reserve 32 hex digits and '-' within the filesystem's 255-byte component limit.
    let mut bytes = 0;
    let cleaned: String = basename
        .chars()
        .filter(|c| !c.is_control())
        .take_while(|c| {
            bytes += c.len_utf8();
            bytes <= 255 - 33
        })
        .collect();
    if cleaned.is_empty() || cleaned == "." || cleaned == ".." {
        "received.bin".into()
    } else {
        cleaned
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use transfer_engine::{Af2Sender, SenderConfig};

    fn receive_file(filename: &str, data: &[u8], max: u64) -> (PathBuf, Value) {
        let directory =
            std::env::temp_dir().join(format!("airferry-test-{}", uuid_like()));
        let mut receiver = Receiver::new(&directory, max).unwrap();
        let sender = Af2Sender::new(
            vec![(1u8, filename.to_owned(), data.to_vec())],
            SenderConfig {
                symbol_size: 1024,
                chunk_raw_size: 1 << 20,
                redundancy_pct: 5,
            },
        )
        .unwrap();
        let mut sender = sender;
        let saved = (0..20_000)
            .find_map(|_| {
                let frame = sender.next_frame().unwrap();
                receiver.ingest(&frame).unwrap()
            })
            .expect("transfer should complete");
        let path = PathBuf::from(saved["path"].as_str().unwrap());
        (path, saved)
    }

    fn uuid_like() -> String {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        format!("{}-{nanos}", std::process::id())
    }

    #[test]
    fn paths_remain_in_output() {
        assert_eq!(safe_filename("../../a.txt"), "a.txt");
        assert_eq!(safe_filename("C:\\tmp\\x.bin"), "x.bin");
        assert_eq!(safe_filename(".."), "received.bin");
        assert_eq!(safe_filename(&"中".repeat(120)).len(), 222);
        assert_eq!(safe_filename(&"a".repeat(300)).len(), 222);
    }

    #[test]
    fn long_unicode_filename_can_be_saved() {
        let data = vec![42u8; 1024];
        let (path, saved) = receive_file(&("中".repeat(80) + ".bin"), &data, 65536);
        assert_eq!(fs::read(&path).unwrap(), data);
        assert!(path.file_name().unwrap().as_encoded_bytes().len() <= 255);
        assert_eq!(saved["state"], "saved");
        assert_eq!(saved["bytes"], 1024);
        fs::remove_dir_all(path.parent().unwrap()).unwrap();
    }

    #[test]
    fn compressed_multi_entry_transfer_is_saved() {
        let directory =
            std::env::temp_dir().join(format!("airferry-multi-{}", uuid_like()));
        let mut receiver = Receiver::new(&directory, 65536).unwrap();
        let mut sender = Af2Sender::new(
            vec![
                (
                    1u8,
                    "folder/a.txt".into(),
                    b"hello airferry v2\n".repeat(100),
                ),
                (1u8, "folder/b.txt".into(), vec![7u8; 512]),
            ],
            SenderConfig {
                symbol_size: 1024,
                chunk_raw_size: 1 << 20,
                redundancy_pct: 5,
            },
        )
        .unwrap();
        let saved = (0..20_000)
            .find_map(|_| {
                let frame = sender.next_frame().unwrap();
                receiver.ingest(&frame).unwrap()
            })
            .expect("multi-entry transfer should complete");
        assert_eq!(saved["state"], "saved");
        let entries: Vec<_> = fs::read_dir(&directory)
            .unwrap()
            .map(|e| e.unwrap().path())
            .collect();
        assert_eq!(entries.len(), 2);
        let a = entries
            .iter()
            .find(|p| p.file_name().unwrap().to_string_lossy().ends_with("folder_a.txt"))
            .unwrap();
        let b = entries
            .iter()
            .find(|p| p.file_name().unwrap().to_string_lossy().ends_with("folder_b.txt"))
            .unwrap();
        assert_eq!(fs::read(a).unwrap(), b"hello airferry v2\n".repeat(100));
        assert_eq!(fs::read(b).unwrap(), vec![7u8; 512]);
        fs::remove_dir_all(&directory).unwrap();
    }
}
